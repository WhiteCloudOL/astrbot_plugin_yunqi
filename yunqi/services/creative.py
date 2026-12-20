"""Role-owned creation and explicitly requested creative actions."""

from __future__ import annotations

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Image

from ..adapters.images import config as drawing_config
from ..domain.core import Problem, Scope, Target, clock
from ..domain.policy import access
from ..storage.database import DB, need, one
from . import bindings, media


def permitted_space(c: DB, w: str, row: dict, now: int) -> None:
    origin = one(
        c, "SELECT * FROM creative_post WHERE world_id=? AND draft_id=?", (w, row["id"])
    )
    if not origin:
        return
    cfg = media.allowed(c, w, "publish")
    policy = cfg.creative
    allowed = policy.auto_space if origin["automatic"] else policy.requested_space
    if (
        not allowed
        or row["publisher_key"] != policy.space_account
        or row["visibility"] != policy.space_visibility
    ):
        raise Problem("空间发布设置已变化。", 409)
    if origin["contact_id"]:
        access(c, w, origin["contact_id"], now).require("publish")


async def schedule(
    rt, w: str, epoch: int, ident: str, *, automatic=False, contact=""
) -> bool:
    """Approve and schedule a verified explicit or enabled automatic publication."""

    def approve(c: DB):
        c.execute(
            "INSERT INTO creative_post VALUES(?,?,?,?)",
            (w, ident, contact or None, int(automatic)),
        )
        row = need(c, "SELECT * FROM draft WHERE world_id=? AND id=?", (w, ident))
        permitted_space(c, w, row, clock())
        media.change_moment(c, w, epoch, ident, row["revision"], "approve", clock())
        return row["revision"] + 1

    revision = await rt.db.write(approve)
    if not await rt.publisher.can_schedule(w, epoch, ident, revision):
        return False

    def commit(c: DB):
        row = need(c, "SELECT * FROM draft WHERE world_id=? AND id=?", (w, ident))
        permitted_space(c, w, row, clock())
        media.change_moment(c, w, epoch, ident, revision, "schedule", clock(), enabled=True)

    await rt.db.write(commit)
    rt.wake.set()
    return True


async def request(rt, s: Scope, op: str, arg: str, *, asset: str = "") -> str:
    from ..jobs.background import Task, enqueue

    if not arg or len(arg) > (3000 if op == "绘图" else 1500):
        raise Problem("请提供合适长度的画面描述或动态正文。")

    def prepare(c: DB):
        now = clock()
        bindings.binding(c, s.world, s.epoch)
        ctx = access(c, s.world, s.subject, now)
        purpose = "draw" if op == "绘图" else "publish"
        purposes = ("record", "reference") if op == "绘图" else (purpose,)
        for required in purposes:
            ctx.require(required)
            if s.group:
                access(c, s.world, s.contact, now).require(required)
        cfg = media.allowed(c, s.world, purpose)
        policy = cfg.creative
        if op == "绘图":
            if not policy.requested_draw:
                raise Problem("当前角色未开启按要求绘图。")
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
                        contact=s.subject,
                        revision=rev,
                    ),
                ),
                now,
                request={"umo": s.umo, "audience": s.audience, "group": s.group},
            )
        if not (
            policy.requested_space
            and "public_wall" in cfg.features
            and policy.space_account
        ):
            raise Problem("当前角色未开启按要求发布空间，或尚未选择账号。")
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
        return "已加入绘图队列，画好后会发到当前会话。"
    if await schedule(rt, s.world, s.epoch, ident, contact=s.subject):
        return "已加入空间发布队列。"
    return "动态已保存，发布账号暂不可用，请在创作空间查看。"


async def deliver_images(rt, w: str, epoch: int, data: dict, result: dict) -> None:
    """Deliver the requested result only to its original conversation."""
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
            """SELECT d.* FROM route r JOIN routed_audience d USING(world_id,audience_id,epoch)
            WHERE r.world_id=? AND r.epoch=? AND r.audience_id=? AND r.umo=? AND d.state='active'""",
            (w, epoch, request["audience"], umo),
        )
        return Target.from_row(route), [
            media.asset(c, w, ident, clock())["hash"] for ident in result["ids"]
        ]

    target, hashes = await rt.db.read(load)
    if (
        rt.guard()
        or not await rt.identity.can_send(target, umo, group)
        or await rt.db.read(load) != (target, hashes)
    ):
        return
    parts = [Image.fromFileSystem(str(media.image_path(rt.db.root, h))) for h in hashes]
    if parts and await rt.context.send_message(umo, MessageChain(chain=parts)):
        logger.info("Yunqi requested drawing delivered images=%d", len(parts))
