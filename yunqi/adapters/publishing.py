"""Publish only reviewed wall drafts using an authenticated native platform client."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from aiocqhttp.exceptions import ActionFailed
from astrbot.api import logger

from ..domain.core import Problem, Row, Target, clock
from ..domain.policy import settings
from ..services import media
from ..services.bindings import binding
from ..storage.database import DB, Database, audit, changed, need, one, rows, value
from . import qzone


class Publisher:
    """Publish approved material to a local wall or SnowLuma QQ Zone."""

    def __init__(self, db: Database, identity: Any, guard: Callable[[], bool]):
        self.db = db
        self.identity = identity
        self.guard = guard
        self._recent: dict[str, tuple[Any, float, str, str]] = {}
        self._slots = asyncio.Semaphore(4)

    def _current(self, target: Target, client: Any) -> bool:
        pair = self.identity.accounts.get(target.adapter)
        return bool(
            pair
            and pair[1] == target.bot_account
            and self.identity.current(target)
            and self.identity.context.get_platform_inst(target.adapter) is pair[0]
            and pair[0].get_client() is client
        )

    async def _verify(
        self, target: Target, routes: list[Row], *, fresh: bool
    ) -> tuple[Any, str, str] | None:
        """Reconfirm a real session for exactly one persona, adapter and login."""
        if not self.identity.current(target):
            return None
        obj = self.identity.accounts[target.adapter][0]
        client = obj.get_client()
        if not self._current(target, client):
            return None
        now = time.monotonic()
        cached = self._recent.get(target.key)
        if not fresh and cached and cached[0] is client and cached[1] > now:
            if any(
                self.identity.selections.get(row["umo"]) == (target, row["group_id"])
                for row in routes
            ):
                return client, cached[2], cached[3]
        async with self._slots, asyncio.timeout(5):
            for route in routes:
                if (
                    await self.identity.selected(
                        target.adapter, target.bot_account, route["umo"], route["group_id"]
                    )
                    == target
                ):
                    break
            else:
                return None
            if target.platform == "aiocqhttp":
                info = await qzone.identify(client, target.bot_account)
                if not info:
                    return None
                version, nickname = info
            else:
                return None
            if not self._current(target, client):
                return None
            if len(self._recent) >= 64:
                self._recent.clear()
            self._recent[target.key] = (client, now + 60, version, nickname)
            return client, version, nickname

    async def capabilities(
        self,
        w: str,
        epoch: int,
        avatar_key: Callable[[str, str], str] | None = None,
    ) -> Row:
        """Advertise only real role routes with a verified publishing contract.

        Args:
            w: Current role.
            epoch: Required binding revision.
            avatar_key: Session-scoped portrait selector for a validated QQ login.

        Returns:
            Verified account titles and the default local destination for the admin dashboard.
        """

        def inspect(c: DB):
            routes = media.publication_routes(c, w, epoch)
            flags = {}
            for adapter in {"", *(route["adapter"] for route in routes)}:
                scope, cfg = settings(c, w, adapter=adapter)
                try:
                    media.allowed(c, w, "publish", cfg=cfg)
                    flags[adapter] = (
                        True,
                        "public_wall" in cfg.features,
                        scope["pause_until"],
                        cfg.creative.space_watch,
                    )
                except Problem:
                    flags[adapter] = (
                        False,
                        False,
                        scope["pause_until"],
                        cfg.creative.space_watch,
                    )
            return routes, flags

        routes, flags = await self.db.read(inspect)
        grouped: dict[Target, list[Row]] = {}
        for row in routes:
            target = Target.from_row(row)
            if self.identity.current(target):
                grouped.setdefault(target, []).append(row)

        async def choice(target: Target, candidates: list[Row]) -> Row | None:
            try:
                info = await self._verify(target, candidates, fresh=False)
            except Exception:
                return None
            if not info:
                return None
            return {
                "key": target.key,
                "target": "qzone",
                "adapter": target.adapter,
                "qq": target.bot_account,
                "permitted": flags[target.adapter][0],
                "enabled": flags[target.adapter][1],
                "pause_until": flags[target.adapter][2],
                "watch": flags[target.adapter][3],
                "title": f"{target.adapter} · {target.bot_account}",
                "nickname": info[2],
                "version": info[1],
                "avatar_key": avatar_key(target.adapter, target.bot_account)
                if avatar_key
                else "",
            }

        accounts = [
            item
            for item in await asyncio.gather(
                *(choice(target, candidates) for target, candidates in grouped.items())
            )
            if item
        ]
        return {
            "target": accounts[0]["target"] if len(accounts) == 1 else "wall",
            "available": bool(accounts),
            "permitted": any(a["permitted"] for a in accounts)
            if accounts
            else flags[""][0],
            "enabled": any(a["enabled"] for a in accounts) if accounts else flags[""][1],
            "accounts": accounts,
            "message": "可发布到 QQ 空间"
            if accounts
            else "暂时只可保存到本地。请通过当前角色的 AiocqHttp（SnowLuma 2.4.2+）账号完成一次对话后刷新。",
        }

    async def connect(self, w: str, epoch: int, key: str) -> tuple[Target, Any]:
        """Verify the configured OneBot login immediately before a Space operation."""
        t, routes = await self.db.read(
            lambda c: self._routes(c, w, epoch, {"target": "qzone", "publisher_key": key})
        )
        result = await self._verify(t, routes, fresh=True)
        if not result:
            raise Problem("QQ 空间账号不可用，请检查 AiocqHttp 与 SnowLuma 连接。")
        return t, result[0]

    async def can_schedule(self, w: str, epoch: int, ident: str, revision: int) -> bool:
        """Recheck the chosen account independently of a browser's earlier capability list.

        Args:
            w: Role owning the draft.
            epoch: Expected binding revision.
            ident: Draft identifier.
            revision: The approved document revision.

        Returns:
            Whether this exact approval can be scheduled.
        """

        def load(c: DB):
            draft = need(
                c,
                """SELECT target,publisher_key FROM draft
                WHERE world_id=? AND id=? AND revision=? AND state='approved'""",
                (w, ident, revision),
            )
            if draft["target"] == "wall":
                return None
            return self._routes(c, w, epoch, draft)

        try:
            selected = await self.db.read(load)
            return selected is None or bool(
                not self.guard() and await self._verify(*selected, fresh=True)
            )
        except Exception:
            return False

    @staticmethod
    def _routes(c: DB, w: str, epoch: int, draft: Row) -> tuple[Target, list[Row]]:
        """Pin a draft to its approved account even if another login is available."""
        if draft["target"] != "qzone":
            raise Problem("空间功能仅支持 AiocqHttp。")
        candidates = [
            row
            for row in media.publication_routes(c, w, epoch)
            if row["platform"] == "aiocqhttp"
            and Target.from_row(row).key == draft["publisher_key"]
        ]
        if not candidates:
            raise Problem("发布账号或角色绑定已更改，请重新选择。")
        return Target.from_row(candidates[0]), candidates

    def _check(
        self, c: DB, w: str, ident: str, now: int, *, publishing: bool = False
    ) -> Row:
        b = binding(c, w)
        a = need(
            c,
            """SELECT d.*,p.epoch,p.asset_version,p.event_version FROM draft d JOIN approval p
             ON d.world_id=p.world_id AND d.id=p.draft_id AND p.version=d.revision
             WHERE d.world_id=? AND d.id=? AND d.state=? AND p.epoch=? AND d.schedule_at<=?""",
            (w, ident, "publishing" if publishing else "scheduled", b["epoch"], now),
        )
        if a["visibility"] != "private" or a["target"] != "wall":
            src = media.publication_material(c, w, a, now)
            a["hashes"] = src["hashes"]
            if (a["asset_version"], a["event_version"]) != (src["asset"], src["event"]):
                raise Problem("引用已变化，需重新审核。")
        if a["target"] == "wall":
            if a["asset_id"]:
                media.asset(c, w, a["asset_id"], now)
            return a
        from ..services.creative import permitted_space

        scope = permitted_space(c, w, a, now)
        if (
            a["target"] != "qzone"
            or self.guard()
            or scope["pause_until"] > now
            or value(c, "SELECT paused_until FROM control") > now
        ):
            raise Problem("外发未开启或已暂停。")
        a["binding"], a["routes"] = self._routes(c, w, b["epoch"], a)
        return a

    async def due(self) -> None:
        """Process at most four due posts at a time. Ambiguous remote calls never retry."""
        pending = await self.db.read(
            lambda c: rows(
                c,
                "SELECT world_id,id FROM draft WHERE state='scheduled' AND schedule_at<=? ORDER BY schedule_at LIMIT 4",
                (clock(),),
            )
        )
        for item in pending:
            try:
                await self.publish(item["world_id"], item["id"])
            except (Exception, asyncio.CancelledError) as exc:
                if (
                    isinstance(exc, asyncio.CancelledError)
                    and asyncio.current_task().cancelling()
                ):
                    raise
                logger.warning("Yunqi publication was interrupted (%s)", type(exc).__name__)

    async def publish(self, w: str, ident: str) -> None:
        """Seal an intent, recheck the login and source, then make one external call."""

        def claim(c: DB):
            timed = one(
                c,
                """SELECT s.expires,d.publisher_key FROM space_slot s
                JOIN draft d ON d.world_id=s.world_id AND d.id=s.draft_id
                WHERE s.world_id=? AND s.draft_id=? AND s.state='running' AND s.expires>?""",
                (w, ident, clock()),
            )
            try:
                if timed and (
                    self.guard()
                    or value(c, "SELECT paused_until FROM control") > clock()
                    or media.space_settings(c, w, timed["publisher_key"])[0]["pause_until"]
                    > clock()
                ):
                    c.execute(
                        "UPDATE draft SET schedule_at=? WHERE world_id=? AND id=? AND state='scheduled'",
                        (min(timed["expires"], clock() + 60), w, ident),
                    )
                    return None
                r = self._check(c, w, ident, clock())
            except Problem:
                c.execute(
                    "UPDATE draft SET state='draft',revision=revision+1 WHERE world_id=? AND id=? AND state='scheduled'",
                    (w, ident),
                )
                audit(c, w, "system", "wall.review", ident)
                return None
            if r["target"] == "wall":
                changed(
                    c.execute(
                        "UPDATE draft SET state='local',revision=revision+1 WHERE world_id=? AND id=? AND state='scheduled'",
                        (w, ident),
                    )
                )
                audit(c, w, "system", "wall.local", ident)
                return None
            changed(
                c.execute(
                    "UPDATE draft SET state='publishing' WHERE world_id=? AND id=? AND state='scheduled'",
                    (w, ident),
                )
            )
            return r

        r = await self.db.write(claim)
        if not r:
            return
        t = r["binding"]
        status, receipt = "failed", None
        try:
            async with asyncio.timeout(65):
                images = (
                    await asyncio.to_thread(qzone.encode_images, self.db.root, r["hashes"])
                    if r["hashes"]
                    else []
                )
                verified = await self._verify(t, r["routes"], fresh=True)
                if not verified:
                    return
                client = verified[0]
                current = await self.db.read(
                    lambda c: self._check(c, w, ident, clock(), publishing=True)
                )
                if (
                    self.guard()
                    or not self._current(t, client)
                    or current["binding"] != t
                    or current["hashes"] != r["hashes"]
                    or current["revision"] != r["revision"]
                    or not any(
                        self.identity.selections.get(route["umo"]) == (t, route["group_id"])
                        for route in current["routes"]
                    )
                ):
                    return
                # A timeout after submission can hide a successful post.
                status = "unknown"
                rid = await qzone.publish(client, t.bot_account, current, images)
                if rid:
                    receipt = rid
                    status = "published"
        except ActionFailed as exc:
            status = "failed"
            logger.warning(
                "Yunqi QQ Space action failed code=%s", exc.result.get("retcode")
            )
        except Exception as exc:
            logger.warning(
                "Yunqi platform did not confirm a publication (%s)", type(exc).__name__
            )
        finally:

            def finish(c: DB):
                changed(
                    c.execute(
                        "UPDATE draft SET state=?,receipt=?,revision=revision+1 WHERE world_id=? AND id=? AND state='publishing'",
                        (status, receipt, w, ident),
                    )
                )
                if status in ("published", "unknown"):
                    c.execute(
                        "UPDATE space_slot SET state=? WHERE world_id=? AND draft_id=?",
                        (status, w, ident),
                    )
                audit(c, w, "system", "wall." + status, ident)

            await self.db.write(finish)
