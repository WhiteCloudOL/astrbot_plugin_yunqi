"""Read bounded Space windows and reserve individual interactions before submission."""

import asyncio
import re
from secrets import randbelow

from astrbot.api import logger

from ..adapters import qzone
from ..domain.core import Problem, clock, day_bounds, digest
from ..services import media
from ..services.bindings import binding
from ..services.prompts import public_voice
from ..storage.database import DB, one, rows, value


def _stamp(p, epoch):
    return digest(
        epoch,
        p.space_account,
        p.space_read_own,
        p.space_read_friends,
        sorted(p.space_watch),
        p.space_reply_mode,
        p.space_interval,
    )


def _claim(c: DB, now: int):
    c.execute("DELETE FROM space_interaction WHERE at<?", (now - 30 * 86400,))
    work = []
    for row in rows(
        c,
        """SELECT s.world_id,h.epoch,json_extract(s.settings,'$.creative.space_account') AS account
           FROM world_settings s JOIN enabled_binding h USING(world_id)
           WHERE h.state='active' AND (account!='' OR EXISTS
           (SELECT 1 FROM space_scan x WHERE x.world_id=s.world_id))""",
    ):
        w, epoch = row["world_id"], row["epoch"]
        try:
            p = media.space_settings(c, w, row["account"] or "")[1].creative
        except Problem:
            p = None
        if not p or not (p.space_read_own or p.space_read_friends or p.space_watch):
            c.execute("DELETE FROM space_scan WHERE world_id=?", (w,))
            continue
        stamp = _stamp(p, epoch)
        scan = one(c, "SELECT * FROM space_scan WHERE world_id=?", (w,))
        if not scan or scan["stamp"] != stamp:
            c.execute(
                "INSERT OR REPLACE INTO space_scan(world_id,stamp,since,next_at) VALUES(?,?,?,?)",
                (w, stamp, now, now),
            )
            since = now
        elif scan["next_at"] > now:
            continue
        else:
            since = max(scan["since"], now - 86400)
        c.execute(
            "UPDATE space_scan SET next_at=? WHERE world_id=?",
            (now + p.space_interval * 60, w),
        )
        work.append((w, epoch, p, since))
    return work


async def poll(rt) -> None:
    """Isolate unsupported actions and inaccessible feeds from other roles."""
    for w, epoch, p, since in await rt.db.write(lambda c: _claim(c, clock())):
        stats = {"posts": 0, "comments": 0, "status": "ok"}
        try:
            async with asyncio.timeout(180):
                await _scan(rt, w, epoch, p, since, stats)
        except (Exception, asyncio.CancelledError) as exc:
            if (
                isinstance(exc, asyncio.CancelledError)
                and asyncio.current_task().cancelling()
            ):
                raise
            stats["status"] = "error"
            logger.warning(
                "Yunqi Space scan failed role=%s reason=%s", w[:8], type(exc).__name__
            )
        await rt.db.write(
            lambda c, stats=stats, w=w, p=p, epoch=epoch: (
                c.execute(
                    """UPDATE space_scan SET checked=?,posts=?,comments=?,status=?
            WHERE world_id=? AND stamp=?""",
                    (
                        clock(),
                        stats["posts"],
                        stats["comments"],
                        stats["status"],
                        w,
                        _stamp(p, epoch),
                    ),
                ).rowcount
            )
        )


async def _scan(rt, w, epoch, p, since, stats):
    target, client = await rt.publisher.connect(w, epoch, p.space_account)
    account = target.bot_account
    sources = []
    if p.space_read_own:
        sources.append(("own", ""))
    if p.space_read_friends:
        sources.append(("friends", ""))
    sources.extend(("qq", qq) for qq in p.space_watch)
    seen = set()
    candidates = []
    for scope, qq in sources:
        try:
            async with asyncio.timeout(12):
                page = await qzone.timeline(client, account, scope, qq)
        except Exception:
            stats["status"] = "partial"
            continue
        for post in page["items"][:5]:
            key = (post["owner"], post["tid"])
            if key in seen or post["private"]:
                continue
            seen.add(key)
            stats["posts"] += 1
            own = post["owner"] == account
            try:
                async with asyncio.timeout(10):
                    detail = await qzone.detail(client, account, *key)
            except Exception:
                stats["status"] = "partial"
                continue
            post["text"] = detail["text"] or post["text"]
            comments = detail["items"]
            stats["comments"] += sum(1 + len(r["replies"]) for r in comments)
            if not post["text"] or media.SENSITIVE.search(post["text"]):
                continue
            post["discussion"] = [
                r["text"][:90]
                for r in comments
                if r["text"]
                and r["author"] != account
                and not media.SENSITIVE.search(r["text"])
            ][:3]
            if not own and not any(r["author"] == account for r in comments):
                candidates.append((post["time"], post, None, None))
            for root in comments:
                if not root["id"] or root["author"] == "0":
                    continue
                if (
                    own
                    and root["author"] != account
                    and not any(r["author"] == account for r in root["replies"])
                ):
                    candidates.append((root["time"], post, root, None))
                if root["author"] == account and root["replies"]:
                    reply = max(root["replies"], key=lambda x: x["time"])
                    if (
                        reply["author"] not in (account, "0")
                        and reply["id"]
                        and reply["name"]
                    ):
                        candidates.append((reply["time"], post, root, reply))
    if p.space_reply_mode == "off" or rt.guard() or rt.model_guard():
        return

    def check(c: DB):
        binding(c, w, epoch)
        s, cfg = media.space_settings(c, w)
        media.allowed(c, w, "publish", cfg=cfg)
        if (
            rt.guard()
            or rt.model_guard()
            or cfg.creative != p
            or s["adapter"] != target.adapter
            or "public_wall" not in cfg.features
            or s["pause_until"] > clock()
            or value(c, "SELECT paused_until FROM control") > clock()
        ):
            raise Problem("自主互动已关闭或设置已变更。")
        start, end = day_bounds(clock(), cfg.timezone)
        if (
            value(
                c,
                "SELECT COUNT(*) FROM space_interaction WHERE world_id=? AND at>=? AND at<? AND state IN ('sending','submitted','unknown')",
                (w, start, end),
            )
            >= p.space_reply_daily
        ):
            raise Problem("今天的空间互动已达上限。")

    if not candidates:
        return
    try:
        await rt.db.read(check)
    except Problem:
        return
    profile = await rt.db.read(
        lambda c: media.public_source(c, w, "", "", clock(), adapter=target.adapter)[
            "fields"
        ]["public_voice"]
    )
    voice = (
        profile
        + "\n"
        + public_voice(target.persona_name, rt.identity.persona(target), brief=True)
    )
    calls = 0
    interacted = set()
    for at, post, parent, reply in sorted(candidates, key=lambda x: x[0], reverse=True):
        if (
            calls >= 3
            or at <= since
            or at > clock()
            or (post["owner"], post["tid"]) in interacted
        ):
            continue
        latest = reply or parent
        if latest and (not latest["text"] or media.SENSITIVE.search(latest["text"])):
            continue
        token = digest(
            "space",
            account,
            post["owner"],
            post["tid"],
            parent and parent["id"],
            reply and reply["id"],
        )

        def reserve(c: DB, token=token):
            check(c)
            return c.execute(
                "INSERT OR IGNORE INTO space_interaction VALUES(?,?,?,'seen')",
                (token, w, clock()),
            ).rowcount

        try:
            if not await rt.db.write(reserve):
                continue
        except Problem:
            return
        if (
            p.space_reply_mode == "probability"
            and randbelow(100) >= p.space_reply_probability
        ):
            continue
        calls += 1
        thread = {
            "mode": "自主判断" if p.space_reply_mode == "model" else "概率抽中",
            "post": post["text"][:600],
            "author": "自己" if post["owner"] == account else "对方",
            "target": "回复对方评论" if latest else "评论好友动态",
            "discussion": post["discussion"] if not latest else [],
            "my_comment": parent["text"][:160]
            if reply and not media.SENSITIVE.search(parent["text"])
            else "",
            "comment": latest["text"][:240] if latest else "",
        }
        try:
            out = await rt.providers.run(
                w,
                "space_comment",
                {"public_voice": voice, "thread": thread},
                epoch=epoch,
                endpoint=target.adapter,
                check=check,
            )
            text = out["text"].strip()
            if (
                not text
                or len(text) > 180
                or media.SENSITIVE.search(text)
                or re.search(r"@|\[CQ:|<at|https?://", text, re.I)
            ):
                continue
            current, verified = await rt.publisher.connect(w, epoch, p.space_account)
            if current != target or verified is not client:
                return

            def commit(c: DB, token=token):
                check(c)
                return c.execute(
                    "UPDATE space_interaction SET state='sending',at=? WHERE token=? AND state='seen'",
                    (clock(), token),
                ).rowcount

            if not await rt.db.write(commit):
                continue
            confirmed = False
            interacted.add((post["owner"], post["tid"]))
            try:
                async with asyncio.timeout(15):
                    confirmed = await qzone.comment(
                        client, account, post, text, parent, reply
                    )
            finally:
                await rt.db.write(
                    lambda c, confirmed=confirmed, token=token: (
                        c.execute(
                            "UPDATE space_interaction SET state=? WHERE token=?",
                            ("submitted" if confirmed else "unknown", token),
                        ).rowcount
                    )
                )
            if not confirmed:
                stats["status"] = "partial"
        except Exception as exc:
            stats["status"] = "partial"
            logger.warning(
                "Yunqi Space interaction failed role=%s reason=%s",
                w[:8],
                type(exc).__name__,
            )
