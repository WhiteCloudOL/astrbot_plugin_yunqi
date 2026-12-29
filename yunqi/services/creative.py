"""Role-owned creation and explicitly requested creative actions."""

from __future__ import annotations

from dataclasses import replace

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Image

from ..adapters.images import config as drawing_config
from ..domain.core import Problem, Row, Scope, Target, clock
from ..domain.policy import access
from ..storage.database import DB, changed, need, one
from . import bindings, media, people, platforms


async def event_scope(rt, event) -> Scope:
    """Resolve the tool caller from the actual host event, including after a reload."""
    cfg = rt.context.get_config(event.unified_msg_origin)
    arrival = rt.identity.capture(event, cfg, text_allowed=False)
    if not arrival or arrival.bot:
        raise Problem("无法确认当前会话身份，请刷新机器人会话后重试。", 409)
    inc = await rt.identity.resolve(arrival)
    if not inc:
        raise Problem("当前会话尚未关联可用角色。", 409)
    await rt.refresh_routes()
    if not rt.identity.current(inc.target):
        raise Problem("会话或角色已经切换，请重新发起创作。", 409)
    selected = event.get_extra("_trace_persona_id")
    if isinstance(selected, str) and selected and selected != inc.target.persona_name:
        raise Problem("当前角色已经切换，请重新发起创作。", 409)
    incoming = replace(inc, text="", command=True, wake=True)

    def resolve(c: DB):
        bound = bindings.locate(c, incoming)
        if (
            not bound
            or bound["state"] != "active"
            or not platforms.enabled(c, bound["world_id"], inc.target.adapter)
        ):
            raise Problem("当前角色尚未启用或会话身份已变化。", 409)
        w, epoch = bound["world_id"], bound["epoch"]
        scope = people.ingest(c, incoming)
        if scope:
            return scope
        subject = one(
            c,
            """SELECT t.id,t.person_id,t.audience_id FROM route r
               JOIN audience a ON a.world_id=r.world_id AND a.id=r.audience_id
               JOIN audience_endpoint d ON d.world_id=r.world_id AND d.audience_id=r.audience_id
               JOIN contact t ON t.world_id=r.world_id AND t.audience_id=r.audience_id
               JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
               WHERE r.world_id=? AND r.epoch=? AND r.umo=?
                 AND a.kind=? AND coalesce(a.group_id,'')=?
                 AND d.platform=? AND d.adapter=? AND d.bot_account=?
                 AND p.platform=d.platform AND p.adapter=d.adapter AND p.bot_account=d.bot_account
                 AND p.account_id=?""",
            (
                w,
                epoch,
                inc.umo,
                "group" if inc.group else "private",
                inc.group,
                inc.target.platform,
                inc.target.adapter,
                inc.target.bot_account,
                inc.user,
            ),
        )
        if not subject:
            raise Problem("当前用户与会话无法使用创作能力。", 403)
        ctx = access(c, w, subject["id"], clock())
        room = access(c, w, subject["audience_id"], clock()) if inc.group else ctx
        return Scope(
            w,
            epoch,
            subject["audience_id"],
            room.contact["id"],
            subject["id"] if inc.group else "",
            subject["person_id"],
            inc.group,
            inc.umo,
            room.contact["generation"],
            ctx.version,
            inc.at,
        )

    scope = await rt.db.write(resolve)
    await rt.refresh_routes()
    return scope


def permitted_space(c: DB, w: str, row: Row, now: int) -> Row:
    """Recheck the destination and requesting conversation before scheduling.

    Args:
        c: Current write or review transaction.
        w: Owner of the draft.
        row: Stored draft with its chosen publisher.
        now: Epoch seconds for temporary conversation overrides.

    Returns:
        Runtime controls for the actual publishing platform, including its pause.

    Raises:
        Problem: The account, source or posting policy has changed.
    """
    scope, cfg = media.space_settings(c, w, row["publisher_key"])
    media.allowed(c, w, "publish", cfg=cfg)
    if "public_wall" not in cfg.features:
        raise Problem("发布账号所在平台未开启空间发布。", 409)
    origin = one(
        c, "SELECT * FROM creative_post WHERE world_id=? AND draft_id=?", (w, row["id"])
    )
    if not origin:
        return scope
    policy = cfg.creative
    allowed = policy.auto_space if origin["automatic"] else False
    if origin["contact_id"]:
        ctx = access(c, w, origin["contact_id"], now)
        ctx.require("publish")
        if not ctx.contact["platform_enabled"]:
            raise Problem("发起请求的平台已关闭。", 409)
        if not origin["automatic"]:
            allowed = ctx.config.creative.requested_space
    slot = one(
        c, "SELECT day FROM space_slot WHERE world_id=? AND draft_id=?", (w, row["id"])
    )
    if slot:
        from .space import require_slot

        require_slot(c, w, slot["day"], now)
        allowed = bool(origin["automatic"])
    if (
        not allowed
        or row["publisher_key"] != policy.space_account
        or row["visibility"] != policy.space_visibility
    ):
        raise Problem("空间发布设置已变化。", 409)
    return scope


async def schedule(
    rt, w: str, epoch: int, ident: str, *, automatic=False, contact="", task_id=""
) -> bool:
    """Approve and schedule a verified explicit or enabled automatic publication."""

    def approve(c: DB):
        if task_id:
            # Persist the link before releasing the writer for platform checks.
            # Cancellation can then revoke this specific approval atomically.
            changed(
                c.execute(
                    """UPDATE background_task SET result=json_object('id',?)
                WHERE world_id=? AND epoch=? AND id=? AND kind='moment' AND state='running'""",
                    (ident, w, epoch, task_id),
                )
            )
        c.execute(
            "INSERT INTO creative_post VALUES(?,?,?,?)",
            (w, ident, contact or None, int(automatic)),
        )
        row = need(
            c,
            "SELECT * FROM draft WHERE world_id=? AND id=? AND state='draft' AND revision=1",
            (w, ident),
        )
        permitted_space(c, w, row, clock())
        media.change_moment(c, w, epoch, ident, row["revision"], "approve", clock())
        return row["revision"] + 1

    revision = await rt.db.write(approve)
    if not await rt.publisher.can_schedule(w, epoch, ident, revision):
        return False

    def commit(c: DB):
        if task_id:
            need(
                c,
                "SELECT 1 FROM background_task WHERE world_id=? AND id=? AND state='running'",
                (w, task_id),
            )
        media.change_moment(c, w, epoch, ident, revision, "schedule", clock(), enabled=True)

    await rt.db.write(commit)
    rt.wake.set()
    return True


async def request(
    rt, s: Scope, op: str, arg: str, *, asset: str = "", self_portrait: bool = False
) -> str:
    from ..jobs.background import Task, enqueue

    arg = arg.strip()
    if not arg or len(arg) > (3000 if op == "绘图" else 1500):
        raise Problem("请提供合适长度的画面描述或动态正文。")

    def prepare(c: DB):
        now = clock()
        bindings.binding(c, s.world, s.epoch)
        ctx = access(c, s.world, s.subject, now)
        if not ctx.contact["platform_enabled"]:
            raise Problem("当前角色未在此平台启用。", 409)
        if op == "绘图":
            for required in ("record", "reference"):
                ctx.require(required)
                if s.group:
                    access(c, s.world, s.contact, now).require(required)
        elif ctx.contact["platform"] != "aiocqhttp" or not bindings.has_route(c, s):
            raise Problem("空间功能仅支持 AiocqHttp（OneBot）会话。")
        elif not ctx.allows("publish"):
            # The member's effective permissions include the group's explicit
            # restrictions. A group's default is not a second user permission.
            raise Problem("当前用户没有空间发布权限。", 403)
        if op == "绘图":
            if not ctx.config.creative.requested_draw:
                raise Problem("当前会话未开启按要求绘图。")
            rev, service = drawing_config(c, s.world)
            if not service.base or not service.model:
                raise Problem("请先配置绘图服务。")
            return enqueue(
                c,
                s.world,
                s.epoch,
                Task(
                    kind="images",
                    draw=media.Drawing(
                        title=arg[:80],
                        scene=arg,
                        mode="角色肖像" if self_portrait else "自由创作",
                        contact=s.subject,
                        revision=rev,
                    ),
                ),
                now,
                request={"umo": s.umo, "audience": s.audience, "group": s.group},
            )
        if not ctx.config.creative.requested_space:
            raise Problem("当前会话未开启按要求发布空间。")
        _, cfg = media.space_settings(c, s.world)
        if "public_wall" not in cfg.features:
            raise Problem("发布账号所在平台未开启空间发布。")
        policy = cfg.creative
        return media.draft(
            c,
            s.world,
            media.Moment(
                body=arg,
                asset=asset,
                target="qzone",
                publisher_key=policy.space_account,
                visibility=policy.space_visibility,
            ),
            now,
        )

    ident = await rt.db.write(prepare)
    rt.wake.set()
    if op == "绘图":
        logger.info("Yunqi requested drawing queued task=%s", ident[:8])
        return "已加入绘图队列，画好后会发到当前会话。"
    if await schedule(rt, s.world, s.epoch, ident, contact=s.subject):
        logger.info("Yunqi requested space publication queued draft=%s", ident[:8])
        return "已加入空间发布队列。"
    return "动态已保存，发布账号暂不可用，请在创作空间查看。"


async def deliver_images(rt, w: str, epoch: int, data: dict, result: dict) -> bool:
    """Deliver artwork only while it still belongs to the requesting contact.

    Args:
        rt: Current plugin runtime.
        w: Owning role.
        epoch: Binding revision that accepted the request.
        data: Request payload with its original route and contact.
        result: Saved drawing IDs.

    Returns:
        Whether the host accepted the message for submission.
    """
    request = data["request"]
    contact = data["draw"]["contact"]
    umo = request["umo"]
    group = request["group"]

    def load(c: DB):
        ctx = access(c, w, contact, clock())
        ctx.require("record")
        ctx.require("reference")
        if (
            not ctx.config.creative.requested_draw
            or ctx.contact["audience_id"] != request["audience"]
        ):
            raise Problem("绘图会话授权已经变化。")
        if group:
            root = need(
                c,
                "SELECT id FROM contact WHERE world_id=? AND audience_id=? AND person_id IS NULL",
                (w, request["audience"]),
            )
            room = access(c, w, root["id"], clock())
            room.require("record")
            room.require("reference")
        route = need(
            c,
            """SELECT d.* FROM route r JOIN enabled_audience d USING(world_id,audience_id,epoch)
            WHERE r.world_id=? AND r.epoch=? AND r.audience_id=? AND r.umo=? AND d.state='active'""",
            (w, epoch, request["audience"], umo),
        )
        images = [media.asset(c, w, ident, clock()) for ident in result["ids"]]
        if any(a["contact_id"] != contact or a["visibility"] != "contact" for a in images):
            raise Problem("作品的可见范围已变化。", 409)
        return Target.from_row(route), [a["hash"] for a in images]

    target, hashes = await rt.db.read(load)
    if (
        rt.guard()
        or not await rt.identity.can_send(target, umo, group, verify_login=True)
        or await rt.db.read(load) != (target, hashes)
        or rt.guard()
    ):
        return False
    parts = [Image.fromFileSystem(str(media.image_path(rt.db.root, h))) for h in hashes]
    if parts and await rt.context.send_message(umo, MessageChain(chain=parts)):
        logger.info("Yunqi requested drawing delivered images=%d", len(parts))
        return True
    return False
