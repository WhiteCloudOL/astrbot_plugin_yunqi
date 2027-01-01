"""Account-bound Space interactions for the dashboard."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from ..adapters import qzone
from ..domain.core import Problem, Row, clock, digest
from ..services import bindings, media
from ..storage.database import DB, one, value
from .forms import SpaceInteract, SpaceRead

if TYPE_CHECKING:
    from ..runtime import Runtime


async def read(rt: Runtime, w: str, epoch: int, p: SpaceRead) -> Row:
    """Read one page with locally confirmed reactions for the selected login.

    Args:
        rt: Active plugin runtime.
        w: Role owning this session.
        epoch: Expected binding revision.
        p: Validated feed or thread selection.

    Returns:
        Sanitized posts or a single thread with visible replies.
    """
    target, client = await rt.publisher.connect(w, epoch, p.account)
    account = target.bot_account
    if p.tid:
        if not p.qq:
            raise Problem("缺少动态作者 QQ 号。")
        return await qzone.detail(client, account, p.qq, p.tid, p.page)
    page = await qzone.timeline(client, account, p.scope, p.qq, p.page, p.cursor)

    def reactions(c: DB):
        nickname = None
        if p.scope == "qq":
            nickname = value(
                c,
                """SELECT t.name FROM person_source s
                JOIN contact t ON t.world_id=s.world_id AND t.person_id=s.id
                JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
                WHERE s.world_id=? AND s.platform=? AND s.adapter=? AND s.bot_account=?
                AND s.account_id=? AND a.kind='private' AND t.hidden=0 AND t.name!=''
                ORDER BY t.seen_at DESC LIMIT 1""",
                (w, target.platform, target.adapter, account, p.qq),
            )
        return nickname, [
            value(
                c,
                "SELECT state FROM space_interaction WHERE token=?",
                (digest("space_like", account, item["owner"], item["tid"]),),
            )
            for item in page["items"]
        ]

    nickname, statuses = await rt.db.read(reactions)
    for item, state in zip(page["items"], statuses, strict=True):
        if nickname and item["name"] == item["owner"]:
            item["name"] = nickname
        item["liked"] = state == "liked"
        item["like_unknown"] = state in ("like_unknown", "like_pending")
    return page


async def interact(rt: Runtime, w: str, epoch: int, p: SpaceInteract) -> Row:
    """Submit one direct action without inferring recipients from the open tab.

    Args:
        rt: Active plugin runtime.
        w: Role owning this session.
        epoch: Expected binding revision.
        p: Validated manual interaction.

    Returns:
        Confirmed submission state for the card.

    Raises:
        Problem: The account, thread or policy changed, or delivery is uncertain.
    """
    target, client = await rt.publisher.connect(w, epoch, p.account)
    account = target.bot_account
    post = {"owner": p.qq, "tid": p.tid, "time": p.at}
    parent = reply = None
    if p.action == "reply":
        detail = await qzone.detail(client, account, p.qq, p.tid, p.page)
        parent = next(
            (
                x
                for x in detail["items"]
                if x["id"] == p.parent_id and x["author"] == p.parent_author
            ),
            None,
        )
        if parent and p.reply_id:
            reply = next(
                (
                    r
                    for r in parent["replies"]
                    if r["id"] == p.reply_id and r["author"] == p.reply_author and r["name"]
                ),
                None,
            )
        if not parent or (p.reply_id and not reply):
            raise Problem("这条评论已变化，请刷新后重新选择回复对象。", 409)
        current, verified = await rt.publisher.connect(w, epoch, p.account)
        if target != current or client is not verified:
            raise Problem("空间账号已变更，请刷新后再试。", 409)

    reaction = p.action in ("like", "unlike")
    liked = p.action == "like"
    thread = digest("space", account, p.qq, p.tid, p.parent_id or None, p.reply_id or None)
    token = (
        digest("space_like", account, p.qq, p.tid)
        if reaction
        else digest("space_manual", thread, p.parent_author, p.reply_author, p.text)
    )
    success = ("liked" if liked else "unliked") if reaction else "manual_sent"

    def reserve(c: DB):
        bindings.binding(c, w, epoch)
        scope, cfg = media.space_settings(c, w, p.account)
        media.allowed(c, w, "publish", cfg=cfg)
        now = clock()
        if (
            rt.guard()
            or scope["adapter"] != target.adapter
            or "public_wall" not in cfg.features
            or scope["pause_until"] > now
            or value(c, "SELECT paused_until FROM control") > now
        ):
            raise Problem("当前账号已暂停对外互动，请检查空间发布设置和暂停状态。")
        previous = one(c, "SELECT state,at FROM space_interaction WHERE token=?", (token,))
        if previous:
            if reaction and previous["state"] == success:
                return False
            if previous["at"] > now - 60 and (
                not reaction or previous["state"] in ("like_pending", "like_unknown")
            ):
                raise Problem("刚刚已提交过这次操作，请先在空间核对结果。", 409)
        # Supersede a pending model decision, preserving any completed daily charge.
        auto = one(c, "SELECT state,at FROM space_interaction WHERE token=?", (thread,))
        if auto and auto["state"] == "sending" and auto["at"] > now - 60:
            raise Problem("角色正在回应这条动态，请稍后刷新。", 409)
        if not auto or auto["state"] == "seen":
            c.execute(
                "INSERT OR REPLACE INTO space_interaction VALUES(?,?,?,'manual')",
                (thread, w, now),
            )
        c.execute(
            "INSERT OR REPLACE INTO space_interaction VALUES(?,?,?,?)",
            (token, w, now, "like_pending" if reaction else "manual_pending"),
        )
        return True

    if await rt.db.write(reserve):
        confirmed = False
        try:
            async with asyncio.timeout(15):
                confirmed = (
                    await qzone.like(client, account, post, liked)
                    if reaction
                    else await qzone.comment(client, account, post, p.text, parent, reply)
                )
        except (Exception, asyncio.CancelledError) as exc:
            if (
                isinstance(exc, asyncio.CancelledError)
                and asyncio.current_task().cancelling()
            ):
                raise
            raise Problem("未收到空间确认，请先核对动态。云栖不会自动重发。") from exc
        finally:
            state = (
                success if confirmed else ("like_unknown" if reaction else "manual_unknown")
            )
            await rt.db.write(
                lambda c: (
                    c.execute(
                        "UPDATE space_interaction SET state=?,at=? WHERE token=?",
                        (state, clock(), token),
                    ).rowcount
                )
            )
        if not confirmed:
            raise Problem("未收到空间确认，请先核对动态。云栖不会自动重发。")
    return {"confirmed": True, "liked": liked} if reaction else {"confirmed": True}
