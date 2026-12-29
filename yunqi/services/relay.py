"""Relay a user's own plain text once, on a fresh confirmation in the original chat."""

from __future__ import annotations

import asyncio
import contextvars
import re
from dataclasses import dataclass, replace
from typing import Any

from astrbot.api.event import MessageChain
from astrbot.api.message_components import At, Plain

from ..domain.core import Incoming, Problem, Scope, clock, digest, normalize, uid
from ..domain.policy import access, allowed_time
from ..host.identity import admitted
from ..jobs.sender import check_text
from ..storage.database import DB, audit, rows, value
from . import bindings
from .delivery import Halt

COMMANDS = frozenset(("转述", "确认转述", "取消转述"))
_UNAVAILABLE = "目前无法转述。请确认目标唯一、双方已获许可且在可联系时段内。"
_EXPIRED = "没有可用的转述确认。请在原会话重新发起。"
_TARGET = (
    r"""(?:(群|用户)[:：] *)?"""
    r"""(?:"([^"\r\n]{1,100})"|“([^”\r\n]{1,100})”|'([^'\r\n]{1,100})'|([^\s"'“”：:]{1,100}))"""
)
_REQUEST = re.compile(_TARGET + r" +(\S[^\r\n]{0,299})")
_NATURAL = re.compile(
    r"(?:请)?帮我(?:转告|转述给?) *(" + _TARGET + r") *[:：] *(\S[^\r\n]*)"
)
_MARKUP = re.compile(r"@|<|>|\[cq\s*:|^[/#!]|(?:^|\s)(?:云栖|yunqi)\s+(?:确认)?转述", re.I)
type _Key = tuple[str, int, str, str]


def natural(text: str) -> str:
    """Return a draft command only for an explicitly addressed whole utterance.

    Args:
        text: Plain text of a directly addressed event.

    Returns:
        A draft command requiring confirmation, or an empty string.
    """
    match = _NATURAL.fullmatch(text.strip())
    return f"转述 {match[1]} {match.groups()[-1]}" if match else ""


@dataclass(frozen=True, slots=True, repr=False)
class _Destination:
    contact: str
    umo: str
    group: str
    policy: int


@dataclass(slots=True, repr=False)
class _Pending:
    kind: str
    recipient: str
    text: str
    source: str
    destination: _Destination | None = None
    code: str = ""
    deadline: float = 0.0
    timer: asyncio.TimerHandle | None = None
    claimed: bool = False
    submitting: bool = False


def _text(event: Any, inc: Incoming, body: str) -> str:
    if not body.isprintable() or _MARKUP.search(normalize(body)) or natural(body):
        raise Problem("请仅填写一行普通文字，不含点名、指令或转述请求。")
    # OneBot's displayed group sender is often a local card. Never carry that
    # alias, a dashboard note or an account-number fallback into another chat.
    raw = getattr(event.message_obj, "raw_message", None)
    sender = raw.get("sender") if isinstance(raw, dict) else None
    name = "" if inc.group else inc.name
    if isinstance(sender, dict) and str(sender.get("user_id") or "") == inc.user:
        name = sender.get("nickname") or ""
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[\w· ]{1,24}", name)
        or not any(ch.isalpha() for ch in name)
        or normalize(name) in {"none", "null", "unknown", "bot", "群成员"}
        or normalize(name).startswith(("帮我转", "请帮我转", "云栖", "yunqi"))
        or re.search(r"\d{4,}", normalize(name))
        or any(
            k and k in name
            for k in (inc.user, inc.group, inc.group_name, inc.target.bot_account)
        )
    ):
        name = "有位朋友"
    return f"{name.strip()}托我转告：{body}"


def _resolve(
    c: DB, s: Scope, inc: Incoming, kind: str, recipient: str, text: str
) -> _Destination:
    now, w = clock(), s.world
    source = access(c, w, s.subject, now)
    source.require("record")
    source.require("relay_send")
    if (
        source.contact["account_id"] != inc.user
        or inc.umo != s.umo
        or source.contact["audience_id"] != s.audience
        or bindings.audience_target(c, w, s.audience, s.epoch) != inc.target
        or not bindings.has_route(c, s)
    ):
        raise Problem(_UNAVAILABLE)
    # Match the exact platform name or id. Never consult an alias, card from
    # a group membership, private note, message text, or another login.
    candidates = rows(
        c,
        """SELECT t.id,t.audience_id,a.group_id,t.generation
        FROM contact t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
        JOIN enabled_audience d ON d.world_id=t.world_id AND d.audience_id=t.audience_id
        LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
        WHERE t.world_id=? AND d.epoch=? AND d.state='active' AND t.hidden=0
          AND d.platform=? AND d.adapter=? AND d.bot_account=? AND (?='' OR a.kind=?)
          AND ((a.kind='private' AND a.private_person=t.person_id AND p.platform=d.platform
                AND p.adapter=d.adapter AND p.bot_account=d.bot_account)
            OR (a.kind='group' AND t.person_id IS NULL))
          AND (a.group_id=? OR p.account_id=? OR (? AND t.name=?))
        LIMIT 2""",
        (
            w,
            s.epoch,
            inc.target.platform,
            inc.target.adapter,
            inc.target.bot_account,
            kind,
            kind,
            recipient,
            recipient,
            not recipient.isdecimal()
            and normalize(recipient) not in {"n/a", "群聊", "用户", "unknown"},
            recipient,
        ),
    )
    if len(candidates) != 1:
        raise Problem(_UNAVAILABLE)
    t = candidates[0]
    aid, group = t["audience_id"], t["group_id"] or ""
    if (
        not t["generation"]
        or aid == s.audience
        or bindings.audience_target(c, w, aid, s.epoch) != inc.target
    ):
        raise Problem(_UNAVAILABLE)
    umo = value(
        c,
        """SELECT umo FROM route WHERE world_id=? AND audience_id=? AND epoch=?
            ORDER BY seen_at DESC,umo LIMIT 1""",
        (w, aid, s.epoch),
    )
    # A later split may now own this group, even when its old audience survives.
    owner = bindings.locate(c, replace(inc, group=group, umo=umo or ""))
    if not umo or not owner or owner["world_id"] != w or owner["state"] != "active":
        raise Problem(_UNAVAILABLE)
    recipient_ctx = access(c, w, t["id"], now)
    recipient_ctx.require("record")
    recipient_ctx.require("relay_receive")
    key = normalize(text)
    for ctx in (source, recipient_ctx):
        if (
            allowed_time(ctx, now)[0] != "eligible"
            or not ctx.rules.daily_cap
            or not ctx.config.account_cap
            or any(normalize(word) in key for rule in ctx.windows for word in rule.blocked)
        ):
            raise Problem(_UNAVAILABLE)
    return _Destination(t["id"], umo, group, source.version)


def _pace(
    c: DB,
    s: Scope,
    destination: _Destination,
    limits: list[tuple[int, int]],
    *,
    reserve: bool,
) -> None:
    # Private and group activity of one sender share a limit. Recipient limits
    # are independent of who initiated each relay. Never retain message hashes.
    now = clock()
    for subject, (count, seconds) in zip(
        (digest("relay.sender", s.person), digest("relay.recipient", destination.contact)),
        limits,
        strict=True,
    ):
        limited = value(
            c,
            """SELECT max(at)>? OR sum(at>?)>=3 OR (? > 0 AND sum(at>?)>=?)
            FROM audit WHERE world_id=? AND action='relay.intent' AND subject=? AND at>?""",
            (
                now - 30,
                now - 600,
                count,
                now - seconds,
                count,
                s.world,
                subject,
                now - max(600, seconds),
            ),
        )
        if limited:
            raise Problem("转述过于频繁，请稍后再试。")
        if reserve:
            audit(c, s.world, "self", "relay.intent", subject)


class Relay:
    """Own only short-lived drafts; never retain events, service handles or history."""

    def __init__(self, runtime: Any):
        self.rt = runtime
        self._pending: dict[_Key, _Pending] = {}

    def _drop(self, key: _Key) -> None:
        if (item := self._pending.pop(key, None)) and item.timer:
            item.timer.cancel()

    def _limits(self, s: Scope, dst: _Destination) -> list[tuple[int, int]]:
        limits = []
        for origin in (s.umo, dst.umo):
            rule = (
                self.rt.context.get_config(origin)
                .get("platform_settings", {})
                .get("rate_limit", {})
            )
            limits.append((int(rule.get("count", 0)), int(rule.get("time", 0))))
        return limits

    def invalidate(self, world: str = "") -> None:
        """Discard confirmation rights on permission changes or plugin shutdown.

        Args:
            world: Affected world, or empty to discard every pending request.
        """
        for key in list(self._pending):
            if not world or key[0] == world:
                self._drop(key)

    async def execute(self, event: Any, inc: Incoming, s: Scope, op: str, arg: str) -> str:
        """Prepare, cancel or claim a single request from a verified user event.

        Args:
            event: Current message, inspected only for components and caller nickname.
            inc: Fresh, verified routing coordinates with no conversation text.
            s: Scope returned by authenticated intake for this dispatch.
            op: Explicit command or the draft-only natural shortcut.
            arg: User-supplied addressee and body, or the one-time code.

        Returns:
            An acknowledgement without contact directory or message history data.

        Raises:
            Problem: Invalid syntax, mixed content, insufficient consent, or stale target.
        """
        key = (s.world, s.epoch, s.subject, s.umo)
        if op == "取消转述":
            if (item := self._pending.get(key)) and item.submitting:
                return "转述已交给平台处理，无法取消。"
            self._drop(key)
            return "已取消本会话中待确认的转述。"
        parts = event.get_messages()
        if not any(isinstance(item, Plain) and item.text.strip() for item in parts) or any(
            not isinstance(item, Plain)
            and not (isinstance(item, At) and str(item.qq) == str(event.get_self_id()))
            for item in parts
        ):
            raise Problem("转述只接受普通文字，请去掉引用、附件和点名。")
        if self.rt.guard():
            raise Problem("当前已暂停外发。")
        loop = asyncio.get_running_loop()
        if op == "转述":
            match = _REQUEST.fullmatch(arg)
            if not match:
                raise Problem(
                    '请填写目标和 1 至 300 字的内容，例如 /云栖 转述 群:"读书 小组" 明天见。'
                )
            prefix, *names, body = match.groups()
            kind = {"群": "group", "用户": "private"}.get(prefix, "")
            recipient = next(name for name in names if name).strip()
            if (
                not recipient
                or not recipient.isprintable()
                or _MARKUP.search(normalize(recipient))
            ):
                raise Problem("请填写准确的昵称、群名或账号。")
            text = _text(event, inc, body)
            if inc.fingerprint in self.rt.recalled:
                raise Problem(_EXPIRED)
            if (item := self._pending.get(key)) and item.submitting:
                raise Problem("上一条转述正在提交，请稍后再试。")
            # Reserve the slot before yielding. A cancellation, another draft or
            # a world change must win over a late reachability response.
            self._drop(key)
            if len(self._pending) >= 128:
                raise Problem("待确认的转述较多，请稍后再试。")
            item = self._pending[key] = _Pending(kind, recipient, text, inc.fingerprint)
            try:
                await self.rt.refresh_admins(s.world, force=True)
                try:
                    destination = await self.rt.db.read(
                        lambda c: _resolve(c, s, inc, kind, recipient, text)
                    )
                except Problem:
                    raise Problem(_UNAVAILABLE, 403) from None
                async with asyncio.timeout(5):
                    if not await self.rt.identity.can_send(
                        inc.target, destination.umo, destination.group
                    ):
                        raise Problem(_UNAVAILABLE, 403)
                limits = self._limits(s, destination)
                await self.rt.db.read(
                    lambda c: _pace(c, s, destination, limits, reserve=False)
                )
                if self._pending.get(key) is not item or item.source in self.rt.recalled:
                    raise Problem(_EXPIRED)
                if self.rt.guard() or not self.rt.identity.current(inc.target):
                    raise Problem(_UNAVAILABLE)
                item.destination = destination
                item.code = uid()[:8]
                item.deadline = loop.time() + 120
                item.timer = loop.call_later(
                    120, self._drop, key, context=contextvars.Context()
                )
            except BaseException:
                if self._pending.get(key) is item:
                    self._drop(key)
                raise
            audience = "群聊" if destination.group else "私聊"
            shown = f"尾号 {recipient[-3:]}" if recipient.isdecimal() else recipient
            return f"将发往{audience}「{shown}」\n{text}\n请在 2 分钟内由本人发送 /云栖 确认转述 {item.code}，或发送 /云栖 取消转述。"
        item = self._pending.get(key)
        if (
            op != "确认转述"
            or not item
            or item.code != arg
            or item.claimed
            or loop.time() >= item.deadline
        ):
            raise Problem(_EXPIRED)
        item.claimed = True
        try:
            # The host traces send_message in the active event. Keep the two
            # sessions separate and resolve the current configuration, not the
            # stale message snapshot inherited from the caller's pipeline.
            return await asyncio.create_task(
                self._confirm(key, item, s, inc), context=contextvars.Context()
            )
        except (Problem, Halt, TimeoutError):
            raise Problem(_UNAVAILABLE, 403) from None
        finally:
            if self._pending.get(key) is item:
                self._drop(key)

    async def _confirm(self, key: _Key, item: _Pending, s: Scope, inc: Incoming) -> str:
        rt, dst, target = self.rt, item.destination, inc.target
        if dst is None:
            raise Halt()

        def verify(c: DB) -> None:
            if _resolve(c, s, inc, item.kind, item.recipient, item.text) != dst:
                raise Halt()

        def current() -> bool:
            return (
                self._pending.get(key) is item
                and item.source not in rt.recalled
                and inc.fingerprint not in rt.recalled
                and asyncio.get_running_loop().time() < item.deadline
                and not rt.guard()
                and rt.identity.current(target)
            )

        async with asyncio.timeout(20):
            await rt.refresh_admins(s.world, force=True)
            await rt.db.read(verify)
            if not current() or not await rt.identity.can_send(target, dst.umo, dst.group):
                raise Halt()
            stamp = await check_text(rt.context, dst.umo, item.text, relay=True)
            if (
                not current()
                or await rt.identity.selected(
                    target.adapter, target.bot_account, s.umo, s.group
                )
                != target
                or not await rt.identity.can_send(
                    target, dst.umo, dst.group, verify_login=True
                )
            ):
                raise Halt()
            await rt.refresh_admins(s.world, force=True)
            limits = self._limits(s, dst)

            def reserve(c: DB):
                verify(c)
                _pace(c, s, dst, limits, reserve=True)

            if not current():
                raise Halt()
            await rt.db.write(reserve)
            destination_cfg = rt.context.get_config(dst.umo)
            if (
                not current()
                or not admitted(
                    rt.context.get_config(s.umo), s.umo, target.platform, s.group
                )
                or not admitted(destination_cfg, dst.umo, target.platform, dst.group)
                or digest(destination_cfg.get("content_safety", {})) != stamp
            ):
                raise Halt()

        result = "unknown"
        item.submitting = True
        try:
            async with asyncio.timeout(25):
                ok = await rt.context.send_message(
                    dst.umo, MessageChain().message(item.text)
                )
            if ok is True:
                result = "submitted"
                return "已提交给目标平台。"
            if ok is False:
                result = "failed"
                return "平台未接受这条转述，未自动重试。"
        except Exception as exc:
            rt._warn(exc, "relay_submit")
        finally:
            try:
                await rt.db.write(lambda c: audit(c, s.world, "self", "relay." + result))
            except Exception as exc:
                rt._warn(exc, "relay_receipt")
        return "无法确认平台是否接受，未自动重试。"
