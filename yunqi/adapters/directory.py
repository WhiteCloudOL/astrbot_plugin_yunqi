"""Resolve only authorized, known OneBot contacts for the private dashboard."""

from __future__ import annotations

import asyncio
import base64
import contextvars
import io
import re
import time
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import aiohttp
from astrbot.api import logger
from PIL import Image

from ..domain.core import Incoming, Problem, Row, Scope, Target, clock, digest, uid
from ..domain.policy import Access, access
from ..host.identity import onebot_logins
from ..services import bindings
from ..storage.database import DB, value

_NUMBER = re.compile(r"[1-9][0-9]{0,19}")
_MAX_BYTES = 256 * 1024
_TTL = {"login": 2, "name": 1200, "group": 1200, "avatar": 3600, "owner": 300}


def profile_name(raw: Any, account: str) -> str:
    """Normalize a display name from a platform profile."""
    if not isinstance(raw, str):
        return ""
    text = " ".join(raw.split())[:100]
    if text == account or text.casefold() in {"n/a", "none", "null", "unknown"}:
        return ""
    return "".join(char for char in text if char.isprintable())


def _thumbnail(data: bytes) -> str:
    # Decode one bounded raster frame. Discard original metadata and any extra bytes.
    with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "GIF", "WEBP")) as image:
        if max(image.size) > 512 or min(image.size) < 1:
            return ""
        image.thumbnail((96, 96), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        image.convert("RGB").save(output, format="JPEG", quality=84)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")


@dataclass(frozen=True, slots=True)
class _Claim:
    world: str
    epoch: int
    target: Target
    policy: int
    contact: str
    audience: str
    group: str
    user: str
    umo: str

    def key(self, kind: str) -> tuple:
        """Share group titles across members, never their names or portraits."""
        subject = {"group": self.audience, "login": ""}.get(kind, self.contact)
        return self.world, self.epoch, self.target, self.policy, kind, subject


@dataclass(frozen=True, slots=True)
class _Login:
    adapter: str
    account: str
    instance: int

    def key(self, kind: str) -> tuple:
        """Never share bot images with contact or group caches."""
        return "", self.instance, self.adapter, self.account, kind, ""


def _resolve(c: DB, world: str, epoch: int, contact: str) -> tuple[_Claim, Access]:
    now = clock()
    ctx = access(c, world, contact, now)
    ctx.require("record")
    ctx.require("reference")
    t = ctx.contact
    audience = t["audience_id"]
    target = bindings.audience_target(c, world, audience, epoch, management=True)
    group = t["group_id"] or ""
    user = t["account_id"] or ""
    if (
        target.platform != "aiocqhttp"
        or not _NUMBER.fullmatch(target.bot_account)
        or (t["kind"] == "group" and not _NUMBER.fullmatch(group))
        or (t["person_id"] and (not t["active"] or not _NUMBER.fullmatch(user)))
        or not (group or user)
    ):
        raise Problem("没有可用的平台资料。", 404)
    if group and user:
        parent = access(c, world, audience, now)
        parent.require("record")
        parent.require("reference")
    umo = value(
        c,
        """SELECT umo FROM route WHERE world_id=? AND audience_id=? AND epoch=?
           AND (? IS NULL OR EXISTS (
              SELECT 1 FROM person_source WHERE world_id=? AND id=?
              AND platform=? AND adapter=? AND bot_account=? AND account_id=?
           ))
           ORDER BY seen_at DESC LIMIT 1""",
        (
            world,
            audience,
            epoch,
            t["person_id"],
            world,
            t["person_id"],
            target.platform,
            target.adapter,
            target.bot_account,
            user,
        ),
    )
    if not umo:
        raise Problem("此会话没有当前绑定的有效记录。", 409)
    return (
        _Claim(world, epoch, target, ctx.version, contact, audience, group, user, umo),
        ctx,
    )


class Directory:
    """Keep short-lived platform profiles in memory and coalesce concurrent lookups."""

    def __init__(self, runtime: Any):
        self.rt = runtime
        self._cache: OrderedDict[tuple, tuple[float, Row]] = OrderedDict()
        self._pending: dict[tuple, asyncio.Task[Row]] = {}
        self._owner_lookups: dict[tuple, set[str]] = {}
        self._gate = asyncio.Semaphore(3)
        self._pace = asyncio.Lock()
        self._last = 0.0
        self._session: aiohttp.ClientSession | None = None
        self._closed = False
        self._nonce = uid()

    def avatar_key(self, adapter: str, account: str) -> str:
        """Identify a bot portrait without exposing its account number.

        Args:
            adapter: Verified adapter instance identifier.
            account: The corresponding bot login.

        Returns:
            An opaque selection value scoped to this plugin lifetime.
        """
        return digest(self._nonce, adapter, account)

    def _current(self, subject: _Claim | _Login) -> bool:
        if self._closed or not self.rt.enabled:
            return False
        if isinstance(subject, _Claim):
            return self.rt.identity.current(subject.target)
        obj = self.rt.context.get_platform_inst(subject.adapter)
        pair = self.rt.identity.accounts.get(subject.adapter)
        if not obj or not pair or id(obj) != subject.instance or pair[0] is not obj:
            return False
        state = getattr(obj, "status", None)
        meta = obj.meta()
        accounts = onebot_logins(obj)
        return (
            pair[1] == subject.account
            and (accounts is None or subject.account in accounts)
            and meta.name == "aiocqhttp"
            and meta.id == subject.adapter
            and (state is None or getattr(state, "value", state) == "running")
        )

    async def own_avatar(self, account: str) -> Row:
        """Get the selected login's profile independently of any persona assignment.

        Args:
            account: Opaque value returned by avatar_key.

        Returns:
            A verified nickname and inline portrait, or an empty fallback.
        """
        for adapter, (instance, login) in tuple(self.rt.identity.accounts.items()):
            if self.avatar_key(adapter, login) != account or not _NUMBER.fullmatch(login):
                continue
            bot = _Login(adapter, login, id(instance))
            if not self._current(bot):
                break
            async with asyncio.timeout(8):
                info = await self._cached(bot, "login")
                if not info or not self._current(bot):
                    break
                image = await self._cached(bot, "avatar")
                if self._current(bot):
                    return {"nickname": info.get("nickname", ""), **image}
            break
        return {}

    def _remember(self, key: tuple, result: Row) -> None:
        ttl = _TTL[key[4]] if result else (12 if key[4] == "login" else 60)
        self._cache[key] = (time.monotonic() + ttl, result)
        self._cache.move_to_end(key)
        if len(self._cache) > 768:
            self._cache.popitem(last=False)

    def group_owner(self, adapter: str, bot: str, group: str) -> Row:
        """Read the recent OneBot owner of this exact adapter, bot and group."""
        key = ("", 0, adapter, bot, "owner", group)
        cached = self._cache.get(key)
        return dict(cached[1]) if cached and cached[0] > time.monotonic() else {}

    def observe_group_owner(self, event: Any) -> str:
        """Use the authenticated OneBot sender role from the current message."""
        if self._closed or event.get_platform_name() != "aiocqhttp":
            return ""
        message = getattr(event, "message_obj", None)
        raw = getattr(message, "raw_message", None)
        adapter, bot, group, user = map(
            str,
            (
                event.get_platform_id(),
                event.get_self_id(),
                event.get_group_id(),
                event.get_sender_id(),
            ),
        )
        if not all(_NUMBER.fullmatch(n) for n in (bot, group, user)):
            return ""
        if isinstance(raw, Mapping):
            raw_bot, raw_group, sender = (
                raw.get("self_id"),
                raw.get("group_id"),
                raw.get("sender"),
            )
        else:
            raw_bot, raw_group, sender = (
                getattr(raw, key, None) for key in ("self_id", "group_id", "sender")
            )
        if (
            str(raw_bot) != bot
            or str(raw_group) != group
            or not isinstance(sender, Mapping)
            or str(sender.get("user_id")) != user
        ):
            return ""
        role = sender.get("role")
        key = ("", 0, adapter, bot, "owner", group)
        if role == "owner":
            self._remember(
                key,
                {"user_id": user, "nickname": profile_name(event.get_sender_name(), user)},
            )
        elif role in ("admin", "member"):
            if (excluded := self._owner_lookups.get(key)) is not None:
                excluded.add(user)
            if self.group_owner(adapter, bot, group).get("user_id") == user:
                self._cache.pop(key, None)
        return role if role in ("owner", "admin", "member") else ""

    async def lookup_group_owner(self, event: Any) -> Row:
        """Resolve a cold owner lookup within the live group request budget."""
        if self._closed or not self.rt.enabled or event.get_platform_name() != "aiocqhttp":
            return {}
        adapter, bot, group = map(
            str, (event.get_platform_id(), event.get_self_id(), event.get_group_id())
        )
        if not _NUMBER.fullmatch(bot) or not _NUMBER.fullmatch(group):
            return {}
        role = self.observe_group_owner(event)
        key = ("", 0, adapter, bot, "owner", group)
        cached = self._cache.get(key)
        if cached and cached[0] > time.monotonic():
            return dict(cached[1])
        if key in self._owner_lookups or len(self._owner_lookups) >= 3:
            return {}
        excluded = {str(event.get_sender_id())} if role in ("member", "admin") else set()
        self._owner_lookups[key] = excluded
        found = {}
        try:
            async with asyncio.timeout(0.65), self._gate:
                data = await event.get_group()
            owner = str(getattr(data, "group_owner", ""))
            if str(getattr(data, "group_id", "")) == group and _NUMBER.fullmatch(owner):
                name = next(
                    (
                        member.nickname
                        for member in (getattr(data, "members", None) or ())
                        if str(member.user_id) == owner
                    ),
                    "",
                )
                found = {"user_id": owner, "nickname": profile_name(name, owner)}
        except Exception as exc:
            logger.debug("Yunqi OneBot owner unavailable (%s)", type(exc).__name__)
        finally:
            current = self._owner_lookups.get(key) is excluded
            if current:
                del self._owner_lookups[key]
        if not current or self._closed or not self.rt.enabled:
            return {}
        # A current sender's owner role may have arrived during the lookup.
        if self._cache.get(key) is not cached:
            return self.group_owner(adapter, bot, group)
        if found.get("user_id") in excluded:
            return {}
        self._remember(key, found)
        return dict(found)

    def observe(self, s: Scope, inc: Incoming, ctx: Access) -> None:
        """Refresh event-provided names without starting any I/O on the chat path.

        Args:
            s: Verified conversation and binding.
            inc: Current inbound event.
            ctx: Effective permissions for its sender.
        """
        if (
            self._closed
            or inc.target.platform != "aiocqhttp"
            or not ctx.allows("record")
            or not ctx.allows("reference")
            or not self.rt.identity.current(inc.target)
        ):
            return
        subject = _Claim(
            s.world,
            s.epoch,
            inc.target,
            ctx.version,
            s.subject,
            s.audience,
            inc.group,
            inc.user,
            inc.umo,
        )
        if inc.at >= ctx.audience["last_in"] and (
            name := profile_name(inc.group_name, inc.group)
        ):
            self._remember(subject.key("group"), {"group": name})
        if inc.at >= ctx.contact["last_in"] and (name := profile_name(inc.name, inc.user)):
            key = subject.key("name")
            if not inc.group:
                self._remember(key, {"nickname": name})
            else:
                # AstrBot collapses card and nickname on inbound group events.
                previous = self._cache.get(key, (0, {}))[1]
                if name != (previous.get("card") or previous.get("nickname")):
                    self._cache.pop(key, None)
                    if pending := self._pending.get(key):
                        # An old member-list response would otherwise be saved
                        # to the contact on the next dashboard refresh.
                        pending.cancel()

    def invalidate(self, world: str = "") -> None:
        """Drop data and stop outstanding lookups after binding or permission changes."""
        if not world:
            self._owner_lookups.clear()
        for key in list(self._cache):
            if not world or key[0] == world:
                del self._cache[key]
        for key, task in tuple(self._pending.items()):
            if not world or key[0] == world:
                task.cancel()

    async def close(self) -> None:
        """Wait for cancelled work before releasing the plugin's private HTTP client."""
        self._closed = True
        self.invalidate()
        await asyncio.gather(*self._pending.values(), return_exceptions=True)
        if self._session is not None:
            await self._session.close()

    async def _avatar(self, user: str, group: str) -> Row:
        # Never accept a URL from the browser or OneBot. Only fixed QQ hosts and
        # validated numeric identifiers can leave this process.
        url = (
            f"https://q1.qlogo.cn/g?b=qq&nk={user}&s=100"
            if user
            else f"https://p.qlogo.cn/gh/{group}/{group}/100/"
        )
        if self._session is None:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=2.5),
                cookie_jar=aiohttp.DummyCookieJar(),
                trust_env=False,
                auto_decompress=False,
                headers={"Accept-Encoding": "identity"},
            )
        async with self._session.get(url, allow_redirects=False) as response:
            if response.status != 200 or (response.content_length or 0) > _MAX_BYTES:
                return {}
            data = bytearray()
            async for chunk in response.content.iter_chunked(16384):
                if len(data) + len(chunk) > _MAX_BYTES:
                    return {}
                data.extend(chunk)
        avatar = await self.rt.files.run(_thumbnail, bytes(data))
        return {"avatar": avatar} if avatar else {}

    async def _authorize(self, subject: _Claim) -> None:
        target = subject.target
        if (
            self._closed
            or not self.rt.enabled
            or not self.rt.identity.current(target)
            or await self.rt.identity.selected(
                target.adapter, target.bot_account, subject.umo, subject.group
            )
            != target
            or await self.rt.db.read(
                lambda c: _resolve(c, subject.world, subject.epoch, subject.contact)[0]
            )
            != subject
            or not self.rt.identity.current(target)
        ):
            raise Problem("平台身份或授权已变化。", 403)

    async def _fetch(self, subject: _Claim | _Login, kind: str) -> Row:
        async with self._gate:
            async with self._pace:
                await asyncio.sleep(max(0, self._last + 0.1 - time.monotonic()))
                self._last = time.monotonic()
            # Queued requests must re-check policy and the real route after waiting.
            if isinstance(subject, _Claim):
                await self._authorize(subject)
                adapter = subject.target.adapter
                account = subject.target.bot_account
                user, group = subject.user, subject.group
            elif self._current(subject):
                adapter = subject.adapter
                account = user = subject.account
                group = ""
            else:
                return {}
            if kind == "avatar":
                return await self._avatar(user, group)
            client = self.rt.context.get_platform_inst(adapter).get_client()
            params: dict[str, str | int] = {"self_id": account}
            if kind == "login":
                action = "get_login_info"
            elif kind == "group":
                action = "get_group_info"
                params["group_id"] = int(group)
            elif group:
                action = "get_group_member_info"
                params.update(group_id=int(group), user_id=int(user))
            else:
                action = "get_stranger_info"
                params["user_id"] = int(user)
            async with asyncio.timeout(2):
                result = await client.call_action(action, **params)
            if not isinstance(result, dict):
                return {}
            if kind == "login":
                if str(result.get("user_id")) != account:
                    return {}
                return {
                    "ok": True,
                    "nickname": profile_name(result.get("nickname"), account),
                }
            if group and str(result.get("group_id")) != group:
                return {}
            if kind == "group":
                name = profile_name(result.get("group_name"), group)
                return {"group": name} if name else {}
            if str(result.get("user_id")) != user:
                return {}
            name = profile_name(result.get("nickname"), user)
            card = profile_name(result.get("card"), user) if group else ""
            return {"nickname": name, "card": card} if name or card else {}

    async def _cached(self, subject: _Claim | _Login, kind: str) -> Row:
        key = subject.key(kind)
        cached = self._cache.get(key)
        if cached and cached[0] > time.monotonic():
            self._cache.move_to_end(key)
            return cached[1]

        async def load() -> Row:
            try:
                async with asyncio.timeout(5):
                    data = await self._fetch(subject, kind)
            except Problem:
                return {}
            except Exception as exc:
                logger.debug(
                    "Yunqi directory %s unavailable (%s)", kind, type(exc).__name__
                )
                data = {}
            if (
                not self._current(subject)
                or self._pending.get(key) is not asyncio.current_task()
                or asyncio.current_task().cancelling()
            ):
                return {}
            if (new := self._cache.get(key)) and new is not cached:
                return new[1]
            self._remember(key, data)
            return data

        task = self._pending.get(key)
        if not task or task.done() or task.cancelling():
            if self._closed or (not task and len(self._pending) >= 24):
                return {}
            task = asyncio.create_task(load(), context=contextvars.Context())
            self._pending[key] = task

            def finished(done: asyncio.Task[Row]) -> None:
                if self._pending.get(key) is done:
                    del self._pending[key]

            task.add_done_callback(finished)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            return {}

    async def read(self, world: str, epoch: int, contact: str) -> Row:
        """Fetch presentation-only data behind the authenticated host bridge.

        Args:
            world: Selected role.
            epoch: Expected binding revision.
            contact: Opaque, local contact key. No platform ID is accepted.

        Returns:
            Scoped names and a small inline portrait, or an empty fallback.
        """
        if self._closed or not self.rt.enabled:
            return {}
        async with asyncio.timeout(8):
            subject, ctx = await self.rt.db.read(
                lambda c: _resolve(c, world, epoch, contact)
            )
            if not self.rt.identity.current(subject.target) or not await self._cached(
                subject, "login"
            ):
                return {}
            kinds = ["avatar"]
            if subject.user:
                kinds.append("name")
            if subject.group:
                kinds.append("group")
            parts = await asyncio.gather(*(self._cached(subject, kind) for kind in kinds))
            await self._authorize(subject)
            data = {key: item for part in parts for key, item in part.items()}
            changes = []
            for row, name in (
                (ctx.contact, data.get("card") or data.get("nickname")),
                (ctx.audience, data.get("group")),
            ):
                if name and name != row["name"]:
                    changes.append((name, world, row["id"], row["generation"], row["name"]))
            if changes:

                def save(c: DB) -> bool:
                    if _resolve(c, world, epoch, contact)[0] != subject:
                        return False
                    # Never touch management remarks, aliases or manual addresses.
                    c.executemany(
                        """UPDATE contact SET name=? WHERE world_id=? AND id=?
                           AND generation=? AND name=? AND hidden=0""",
                        changes,
                    )
                    return True

                if not await self.rt.db.write(save):
                    return {}
            return data if self._current(subject) else {}
