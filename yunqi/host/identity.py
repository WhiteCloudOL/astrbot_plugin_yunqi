"""Resolve sessions through the host, never through labels or model output."""

from __future__ import annotations

import asyncio
import time
from collections import Counter, OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.message_components import At, Reply
from astrbot.core.agent_input import matches_provider_wake_prefix
from astrbot.core.platform.agent_wakeup_event import AgentWakeupEvent
from astrbot.core.platform.platform import Platform

from ..domain.core import Incoming, Problem, Row, Target, clock, digest, uid
from ..services.bindings import PERSONA, profile_target
from . import plugin_allowed, provider_trigger, supported_event

NO_PUSH = {"weixin_official_account", "wecom_ai_bot", "webchat", PERSONA}
QQ_OFFICIAL = {"qq_official", "qq_official_webhook"}
LOGIN_FIELD = {
    "weixin_oc": "account_id",
    "line": "destination",
    **dict.fromkeys(QQ_OFFICIAL, "appid"),
}
UNKNOWN = {"", "none", "unknown_selfid", "unknown", "qq_official", "0"}


def _account(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return ""
    token = str(value).strip()
    return token if token.casefold() not in UNKNOWN else ""


def _running(adapter: Any) -> bool:
    status = getattr(adapter, "status", None)
    return status is None or getattr(status, "value", status) == "running"


def onebot_logins(adapter: Any) -> frozenset[str] | None:
    """Read the reverse WebSocket routes without making a platform request.

    Args:
        adapter: An aiocqhttp platform instance.

    Returns:
        The live account IDs, an empty set on disconnect, or None if the
        adapter does not expose its connection inventory.
    """
    clients = getattr(getattr(adapter, "bot", None), "_wsr_api_clients", None)
    if isinstance(clients, Mapping):
        return frozenset(_account(key) for key in clients)
    return None


def login(adapter: Any) -> str:
    """Read an already established adapter identity without triggering a network request."""
    if not _running(adapter):
        return ""
    meta = adapter.meta()
    platform = meta.name
    if platform == "webchat":
        return ""
    if platform == "aiocqhttp" and (accounts := onebot_logins(adapter)) is not None:
        return next(iter(accounts)) if len(accounts) == 1 else ""
    if platform == "satori":
        active = getattr(adapter, "logins", None) or []
        if len(active) != 1:
            return ""
        return _account((active[0].get("user") or {}).get("id"))
    field = LOGIN_FIELD.get(platform)
    for attr in (field,) if field else ("bot_self_id", "self_id", "bot_open_id"):
        if token := _account(getattr(adapter, attr, None)):
            return token
    return ""


def directed(event: Any, cfg: Any) -> bool:
    """Recognize a direct request independently of other plugins' wake filters.

    Args:
        event: Incoming message at the host's dispatch stage.
        cfg: Effective configuration for this conversation.

    Returns:
        Whether the host or the original message identifies an explicit wakeup.
    """
    if isinstance(event, AgentWakeupEvent) or not supported_event(event):
        return False
    group = bool(event.get_group_id())
    direct = bool(event.is_at_or_wake_command)
    if direct and not group:
        return True
    messages = event.get_messages() or []
    own = str(event.get_self_id() or "").strip()
    # QQ's official adapter can supply a mention alias distinct from its app ID.
    if _account(own) or (own == "qq_official" and event.get_platform_name() in QQ_OFFICIAL):
        if any(
            (isinstance(part, At) and str(part.qq) == own)
            or (isinstance(part, Reply) and str(part.sender_id) == own)
            for part in messages
        ):
            return True
    prefixes = cfg.get("wake_prefix") or ()
    consumed = event.get_extra("_consumed_wake_prefix")
    if consumed and str(consumed).strip() and consumed in prefixes:
        return True
    if group and messages and isinstance(messages[0], At) and str(messages[0].qq) != "all":
        return False
    text = event.message_str.lstrip()
    if any(prefix.strip() and text.startswith(prefix) for prefix in prefixes):
        return True
    # The host also sets its command bit for an empty prefix and AtAll.
    return direct and not (
        group
        and (
            "" in prefixes
            or any(isinstance(part, At) and str(part.qq) == "all" for part in messages)
        )
    )


def admitted(
    cfg: Any, umo: str, platform: str, group: str, *, host_admin: bool = False
) -> bool:
    """Apply effective host access before observation and again before submission."""
    if platform == "webchat" or not plugin_allowed(cfg):
        return False
    prefs = cfg.get("platform_settings", {})
    blocked = prefs.get("id_blacklist")
    if blocked:
        denied = {str(item).strip() for item in blocked}
        denied.discard("")
        if umo in denied or group.strip() in denied:
            return False
    if prefs.get("enable_id_white_list"):
        entries = {str(k).strip() for k in prefs.get("id_whitelist", []) if str(k).strip()}
        if entries and umo not in entries and group not in entries:
            return host_admin and bool(
                prefs.get(
                    "wl_ignore_admin_on_group" if group else "wl_ignore_admin_on_friend"
                )
            )
    return True


def _source_key(path: str) -> str:
    # Only filesystem identity is read. No host tables are opened.
    p = Path(path).resolve()
    s = p.stat()
    if not s.st_ino:
        raise OSError("Storage identity unavailable")
    return digest(str(p), s.st_dev, s.st_ino, getattr(s, "st_birthtime_ns", 0))


@dataclass(frozen=True, slots=True)
class Persona:
    key: str
    name: str
    prompt: str
    reliable: bool


@dataclass(frozen=True, slots=True)
class Arrival:
    """Identity and minimal message information captured at dispatch, without an event reference."""

    adapter: str
    platform: str
    account: str
    umo: str
    user: str
    group: str
    group_name: str
    name: str
    fingerprint: str
    at: int
    text: str
    wake: bool
    reply_to: str
    mentions: tuple[str, ...]
    quoted: bool
    command: bool
    bot: bool
    group_admin: bool
    configured_persona: str
    reply_key: str
    host_admin: bool = False
    primary_admin: bool | None = None
    native_reply: bool = False
    login_epoch: int = 0
    host_key: str = ""


@dataclass(slots=True)
class _Selection:
    """Order overlapping host lookups without serializing a busy group."""

    active: int = 0
    started: int = 0
    completed: int = 0


class HostIdentity:
    """Coalesce host inventory reads and pin a real adapter instance to each login."""

    def __init__(self, context: Any):
        self.context = context
        self.source = ""
        self._inventory_version: Any = None
        self.personas: dict[str, Persona] = {}
        self.inventoried = False
        self.accounts: dict[str, tuple[Any, str]] = {}
        self._login_epochs: dict[str, int] = {}
        self._selecting: dict[str, _Selection] = {}
        self._live_login: set[str] = set()
        self._probes: dict[str, tuple[Any, float]] = {}
        self.pending_renames: frozenset[tuple[Target, str]] = frozenset()
        self.selections: OrderedDict[str, tuple[Target, str]] = OrderedDict()
        self._refresh = asyncio.Lock()
        self._refresh_id = 0
        self._last = 0.0
        self._recent_page = 1
        self._recent_scope: tuple[str, tuple[tuple[str, str, int], ...]] | None = None
        self.changed = False
        self._missing: set[str] = set()

    async def refresh(self, force: bool = False) -> bool:
        """Refresh the shared catalog at most once per interval and preserve offline ambiguity."""
        observed = self._refresh_id
        async with self._refresh:
            version = getattr(self.context.persona_manager, "personas_v3", None)
            if version is self._inventory_version and (
                observed != self._refresh_id
                or (
                    not force
                    and time.monotonic() - self._last < (90 if self.inventoried else 5)
                )
            ):
                return False
            self._refresh_id += 1
            try:
                db = self.context.get_db()
                source_id = getattr(db, "source_id", None)
                source = (
                    digest("host-source", str(source_id))
                    if source_id
                    else await asyncio.to_thread(_source_key, db.db_path)
                )
            except (AttributeError, OSError, TypeError) as exc:
                logger.warning(
                    "Yunqi host storage identity unavailable (%s)", type(exc).__name__
                )
                self.inventoried = False
                self._last = time.monotonic()
                return False
            try:
                async with asyncio.timeout(6):
                    records = list(await self.context.persona_manager.get_all_personas())
            except Exception as exc:
                logger.warning(
                    "Yunqi persona inventory unavailable (%s)", type(exc).__name__
                )
                self.inventoried = False
                self._last = time.monotonic()
                return False
            names = Counter(str(p.persona_id) for p in records)
            ids = Counter(str(getattr(p, "id", "")) for p in records)
            catalog: dict[str, Persona] = {}
            for p in records:
                name = str(p.persona_id)
                if names[name] != 1 or not name or name in ("_chatui_default_", "[%None]"):
                    continue
                stable = getattr(p, "stable_id", None)
                row_id = getattr(p, "id", None)
                created = getattr(p, "created_at", None)
                if stable:
                    key = "stable:" + digest(str(stable))
                elif row_id is not None and created is not None and ids[str(row_id)] == 1:
                    key = "row:" + digest(str(row_id), created.isoformat())
                elif name == "default":
                    key = "reserved:default"
                else:
                    continue
                # A stored timestamp may be second-precision. The row key and source
                # still disambiguate it; a key observed disappearing cannot be reused.
                reliable = key not in self._missing or self.source != source
                catalog[name] = Persona(
                    key, name, str(getattr(p, "system_prompt", "") or ""), reliable
                )
            if "default" not in names:
                catalog["default"] = Persona("reserved:default", "default", "", True)
            duplicate = Counter(x.key for x in catalog.values())
            catalog = {k: v for k, v in catalog.items() if duplicate[v.key] == 1}
            if self.source == source:
                self._missing.update(
                    {p.key for p in self.personas.values()}
                    - {p.key for p in catalog.values()}
                )
            else:
                self._missing.clear()
                self.selections.clear()
            self.changed = self.changed or self.source != source or self.personas != catalog
            self._inventory_version = version
            self.personas = catalog
            self.source = source
            self.inventoried = version is getattr(
                self.context.persona_manager, "personas_v3", None
            )
            self._last = time.monotonic()
            for adapter, (obj, account) in list(self.accounts.items()):
                if (
                    self.context.get_platform_inst(adapter) is not obj
                    or not _running(obj)
                    or obj.meta().name == "webchat"
                    or (
                        obj.meta().name == "aiocqhttp"
                        and (active := onebot_logins(obj)) is not None
                        and account not in active
                    )
                ):
                    self.accounts.pop(adapter, None)
                    self._live_login.discard(adapter)
                    self.changed = True
            manager = getattr(self.context, "platform_manager", None)
            checks = []
            self._probes = {
                key: item
                for key, item in self._probes.items()
                if item[1] > self._last and self.context.get_platform_inst(key) is item[0]
            }
            for obj in getattr(manager, "platform_insts", ()):
                meta = obj.meta()
                if (
                    not meta.id
                    or meta.name == "webchat"
                    or not _running(obj)
                    or self.context.get_platform_inst(meta.id) is not obj
                ):
                    continue
                if account := login(obj):
                    self._observe_login(meta.id, obj, account)
                elif (
                    meta.name == "aiocqhttp"
                    and meta.id not in self._probes
                    and onebot_logins(obj) is None
                ):
                    checks.append(self._probe_onebot(meta.id, obj))
            if checks:
                await asyncio.gather(*checks)
            return True

    async def _probe_onebot(self, adapter: str, obj: Any) -> None:
        # OneBot's adapter has no account field. Use the read-only action only on
        # inventory refresh. A concurrent real event takes precedence over the probe.
        if adapter in self._probes:
            return
        previous = self.accounts.get(adapter)
        self._probes[adapter] = (obj, time.monotonic() + 15)
        try:
            async with asyncio.timeout(1.5):
                info = await obj.get_client().get_login_info()
            account = _account(info.get("user_id"))
        except Exception:
            account = ""
        if (
            self.accounts.get(adapter) is not previous
            or self.context.get_platform_inst(adapter) is not obj
            or not _running(obj)
        ):
            return
        if account:
            self._observe_login(adapter, obj, account)
        elif previous is not None:
            self.accounts.pop(adapter, None)
            self.changed = True

    def _observe_login(self, adapter: str, obj: Any, account: str) -> None:
        if login(obj):
            self._live_login.add(adapter)
        elif self.accounts.get(adapter, (None,))[0] is not obj:
            self._live_login.discard(adapter)
        previous = self.accounts.get(adapter)
        self.accounts[adapter] = (obj, account)
        if not previous or previous[0] is not obj or previous[1] != account:
            self._login_epochs[adapter] = self._login_epochs.get(adapter, 0) + 1
            self.selections = OrderedDict(
                (k, v) for k, v in self.selections.items() if v[0].adapter != adapter
            )
            self.changed = True

    def _matches_login(self, adapter: str, obj: Any, account: str) -> bool:
        # Some adapters only report self_id on real events. Once a live login is
        # available, losing it is a disconnect, never a reason to use stale data.
        if not _running(obj):
            return False
        if obj.meta().name == "aiocqhttp" and (accounts := onebot_logins(obj)) is not None:
            return bool(account and account in accounts)
        active = login(obj)
        if active:
            return active == account
        if obj.meta().name in LOGIN_FIELD or obj.meta().name in ("satori", "webchat"):
            return False
        return (
            adapter not in self._live_login
            or self.accounts.get(adapter, (None,))[0] is not obj
        )

    def current(self, t: Target) -> bool:
        """Reject stale queued events after an account, adapter or persona replacement."""
        pair = self.accounts.get(t.adapter)
        persona = self.personas.get(t.persona_name)
        return bool(
            self.inventoried
            and t.platform not in ("webchat", PERSONA)
            and t.host_key == self.source
            and pair
            and self.context.get_platform_inst(t.adapter) is pair[0]
            and pair[0].meta().name == t.platform
            and getattr(pair[0].meta(), "id", t.adapter) == t.adapter
            and pair[1] == t.bot_account
            and self._matches_login(t.adapter, pair[0], t.bot_account)
            and persona
            and persona.key == t.persona_key
            and persona.reliable
            and self._inventory_version
            is getattr(self.context.persona_manager, "personas_v3", None)
        )

    def event_account(self, event: Any) -> str:
        """Separate the live bot identity from adapter aliases used in message mentions."""
        platform = event.get_platform_name()
        if platform == "webchat":
            return ""
        if platform in QQ_OFFICIAL or platform == "weixin_oc":
            obj = self.context.get_platform_inst(event.get_platform_id())
            if not obj or obj.meta().name != platform:
                return ""
            return login(obj)
        return _account(event.get_self_id())

    def capture(self, event: Any, cfg: Any, *, text_allowed: bool = True) -> Arrival | None:
        """Capture dispatch metadata. Calling this never wakes a sleeping group."""
        if isinstance(event, AgentWakeupEvent) or not supported_event(event):
            return None
        platform = str(event.get_platform_name() or "")
        adapter = str(event.get_platform_id() or "")
        account = self.event_account(event)
        mention_id = str(event.get_self_id() or "")
        if mention_id.strip().casefold() in UNKNOWN:
            mention_id = account
        user = str(event.get_sender_id() or "")
        group = str(event.get_group_id() or "")
        umo = str(event.unified_msg_origin)
        parts = umo.split(":", 2)
        if (
            len(parts) != 3
            or parts[0] != adapter
            or not parts[-1]
            or parts[1] != ("GroupMessage" if group else "FriendMessage")
            or not all((account, user, platform, adapter))
            or account.strip().casefold() in UNKNOWN
            or user.strip().casefold() in UNKNOWN
            or account == user
            or mention_id == user
            or not admitted(
                cfg,
                umo,
                platform,
                group,
                host_admin=getattr(event, "role", None) == "admin" and directed(event, cfg),
            )
        ):
            return None
        obj = self.context.get_platform_inst(adapter)
        if not obj or obj.meta().name != platform or obj.meta().id != adapter:
            return None
        if not self._matches_login(adapter, obj, account) or (
            platform == "lark" and account == getattr(obj, "bot_name", None)
        ):
            return None
        runner = cfg.get("agent", {})
        active = runner.get("config", {})
        if runner.get("runtime") == "astrbot":
            active = active.get("persona", {})
        raw = event.message_obj.raw_message
        if not isinstance(raw, dict):
            raw = {}
        if platform == "aiocqhttp" and (
            raw.get("post_type", "message") != "message"
            or ("self_id" in raw and _account(raw["self_id"]) != account)
        ):
            return None
        sender = raw.get("sender") or {}
        if not isinstance(sender, dict):
            sender = {}
        if (
            sender.get("is_bot")
            or raw.get("is_bot")
            or getattr(event.message_obj.sender, "is_bot", False)
        ):
            return None
        self._observe_login(adapter, obj, account)
        if platform == "aiocqhttp":
            self._probes[adapter] = (obj, time.monotonic() + 90)
        messages = event.get_messages()
        reply = next((m for m in messages if isinstance(m, Reply)), None)
        mentions = tuple(str(m.qq) for m in messages if isinstance(m, At))
        text = event.message_str.strip() if text_allowed else ""
        if text_allowed and group and platform == "aiocqhttp" and mentions:
            # The adapter renders structured At segments as @name(account).
            # Keep only the verified segment IDs so the text privacy filter
            # can still reject unrelated numbers in the actual message.
            for part in messages:
                if isinstance(part, At):
                    text = text.replace(f"@{part.name or ''}({part.qq})", "", 1).strip()
            if not text and any(user_id not in (mention_id, "all") for user_id in mentions):
                text = "（提及群友）"
        key = str(event.message_obj.message_id or "")
        fingerprint = digest(
            adapter, account, umo, user, key if key and key != "0" else uid()
        )
        wake = directed(event, cfg)
        prefix = str(event.get_extra("_consumed_wake_prefix") or "").strip()
        command = bool(
            event.message_str.startswith(("/", "云栖 ", "云笺 "))
            or event.get_extra("parsed_params")
            or event.get_extra("handlers_parsed_params")
            or prefix.startswith(("/", "!", "！", "#"))
        )
        # An empty wake prefix or @all can start a native turn without
        # explicitly addressing the bot. Keep observation separate from reply ownership.
        native_reply = bool(
            group
            and not wake
            and event.is_at_or_wake_command
            and cfg.get("provider_settings", {}).get("enable", True)
            and not getattr(event, "call_llm", False)
            and matches_provider_wake_prefix(event, provider_trigger(cfg))
        )
        return Arrival(
            adapter,
            platform,
            account,
            umo,
            user,
            group,
            str(
                raw.get("group_name")
                or getattr(getattr(event.message_obj, "group", None), "group_name", "")
                or getattr(event.message_obj, "group_name", "")
                or ""
            )[:100],
            str(event.get_sender_name() or "")[:100],
            fingerprint,
            clock(),
            text[:1600],
            wake,
            str(reply.sender_id or "") if reply else "",
            mentions,
            reply is not None,
            command,
            False,
            bool(
                event.is_admin()
                or (
                    platform == "aiocqhttp"
                    and group
                    and sender.get("role") in ("admin", "owner")
                    and str(sender.get("user_id") or "") == user
                    and str(raw.get("group_id") or "") == group
                )
            ),
            str(active.get("persona_id") or ""),
            digest(adapter, account, umo, str(reply.sender_id), str(reply.id))
            if reply and reply.id and reply.sender_id
            else "",
            getattr(event, "role", None) == "admin" and wake,
            bool(
                event.is_admin()
                and isinstance(cfg.get("admins_id"), list)
                and user in cfg.get("admins_id")
            ),
            native_reply=native_reply,
            login_epoch=self._login_epochs.get(adapter, 0),
            host_key=self.source,
        )

    async def selected(
        self,
        adapter: str,
        account: str,
        umo: str,
        group: str,
        *,
        arrival: Arrival | None = None,
    ) -> Target | None:
        """Resolve and remember a verified conversation selection.

        Args:
            adapter: Platform instance ID embedded in the session origin.
            account: Independently observed login for that instance.
            umo: Host session origin, including its actual conversation ID.
            group: Group ID, or an empty string for private messages.
            arrival: Original dispatch evidence when processing a new message.

        Returns:
            The current target, or None for an unverified or changed selection.
        """
        parts = umo.split(":", 2)
        if (
            adapter == "webchat"
            or len(parts) != 3
            or parts[0] != adapter
            or parts[1] != ("GroupMessage" if group else "FriendMessage")
            or not parts[2]
        ):
            return None
        if not self.inventoried or self._inventory_version is not getattr(
            self.context.persona_manager, "personas_v3", None
        ):
            await self.refresh()
        obs = self.accounts.get(adapter)
        epoch = self._login_epochs.get(adapter, 0)
        if (
            not obs
            or obs[1] != account
            or (arrival and arrival.login_epoch and arrival.login_epoch != epoch)
            or (arrival and arrival.host_key and arrival.host_key != self.source)
            or not self._matches_login(adapter, obs[0], account)
            or self.context.get_platform_inst(adapter) is not obs[0]
        ):
            return None
        platform = obs[0].meta().name
        host_admin = bool(arrival and arrival.host_admin and arrival.umo == umo)
        if not admitted(
            self.context.get_config(umo),
            umo,
            platform,
            group,
            host_admin=host_admin,
        ):
            self.selections.pop(umo, None)
            return None
        source, catalog = self.source, self.personas
        state = self._selecting.setdefault(umo, _Selection())
        state.active += 1
        state.started += 1
        order = state.started
        try:
            async with asyncio.timeout(4):
                (
                    selected,
                    record,
                    _,
                ) = await self.context.persona_manager.resolve_selected_persona(
                    umo=umo, platform_name=platform
                )
            if (
                isinstance(selected, str)
                and selected
                and selected not in self.personas
                and time.monotonic() - self._last > 3
            ):
                await self.refresh(True)
        finally:
            state.active -= 1
            if not state.active:
                self._selecting.pop(umo, None)
        p = self.personas.get(selected) if isinstance(selected, str) and selected else None
        target = Target(source, platform, adapter, account, p.key, p.name) if p else None
        valid = (
            target
            and (
                target.persona_name not in catalog
                or catalog[target.persona_name].key == target.persona_key
            )
            and (
                (
                    selected == "default"
                    and not record
                    and target.persona_key == "reserved:default"
                )
                or (isinstance(record, Mapping) and record.get("name") == selected)
            )
            and (
                not arrival
                or (
                    arrival.platform == platform
                    and (
                        not arrival.configured_persona
                        or arrival.configured_persona == selected
                    )
                )
            )
            and self._login_epochs.get(adapter, 0) == epoch
            and self.context.get_platform_inst(adapter) is obs[0]
            and self.current(target)
            and admitted(
                self.context.get_config(umo), umo, platform, group, host_admin=host_admin
            )
        )
        if order < state.completed:
            # Do not drop two valid simultaneous messages from the same
            # route. A newer, different decision must take precedence.
            return target if valid and self.selections.get(umo) == (target, group) else None
        state.completed = order
        if not valid or target is None:
            self.selections.pop(umo, None)
            return None
        if (target, "") in self.pending_renames or (target, group) in self.pending_renames:
            self.changed = True
        self.selections[umo] = (target, group)
        self.selections.move_to_end(umo)
        if len(self.selections) > 2048:
            self.selections.popitem(last=False)
        return target

    async def recent(
        self, enabled: frozenset[str] | None = None
    ) -> list[tuple[Target, str, str, str, int]]:
        """Read a bounded list of current, attributable host sessions.

        Args:
            enabled: Selected adapter IDs, including an explicitly empty selection.

        Returns:
            Current targets, origins, group or private user IDs, and last activity.
            No event is synthesized and no title or message content is requested.
        """
        host = self.context
        adapters = {
            key: (obj, login_id)
            for key, (obj, login_id) in self.accounts.items()
            if login_id
            and (enabled is None or key in enabled)
            and obj.meta().name != "webchat"
            and _running(obj)
            and (obj.meta().name != "aiocqhttp" or onebot_logins(obj) in (None, {login_id}))
        }
        scope = (
            self.source,
            tuple(
                sorted(
                    (key, pair[1], self._login_epochs.get(key, 0))
                    for key, pair in adapters.items()
                )
            ),
        )
        if self._recent_scope != scope:
            self._recent_scope, self._recent_page = scope, 1
        if not adapters:
            return []
        # Older conversations can occupy an entire page for a single origin.
        # Rotate one bounded page per refresh without loading history or all sessions.
        page, size = self._recent_page, 48
        batch, total = await host.conversations.get_filtered_conversations(
            page=page,
            page_size=size,
            platform_ids=list(adapters),
            include_history=False,
            sort_by="updated_at",
            sort_order="desc",
        )
        self._recent_page = page + 1 if batch and page * size < total else 1
        origins = {
            row.user_id for row in batch if row.user_id and row.platform_id in adapters
        }
        if not origins:
            return []
        metadata = {
            row.umo: row for row in await host.get_db().get_umo_aliases(umos=list(origins))
        }
        results = []
        seen = set()
        current_ids: dict[str, str | None] = {}
        for row in batch:
            umo = row.user_id
            if umo in seen or umo not in metadata or not row.cid:
                continue
            parts = umo.split(":", 2)
            if len(parts) != 3 or parts[0] != row.platform_id or parts[0] not in adapters:
                continue
            adapter, kind, subject = parts
            obj, account = adapters[adapter]
            current = self.accounts.get(adapter)
            if not current or current[0] is not obj or current[1] != account:
                continue
            platform = obj.meta().name
            if (
                not subject
                or subject == account
                or platform == "webchat"
                or kind not in ("FriendMessage", "GroupMessage")
            ):
                continue
            if platform == "aiocqhttp" and (not subject.isdecimal() or len(subject) > 20):
                continue
            group = subject if kind == "GroupMessage" else ""
            sender = str(metadata[umo].creator_sender_id or "")
            if not group and sender != subject:
                continue
            if group and platform not in ("aiocqhttp", *QQ_OFFICIAL):
                # Group origins on other adapters can embed a member or a thread.
                continue
            if not admitted(host.get_config(umo), umo, platform, group):
                continue
            if umo not in current_ids:
                current_ids[umo] = await host.conversations.get_curr_conversation_id(umo)
            if current_ids[umo] != row.cid:
                continue
            target = await self.selected(adapter, account, umo, group)
            if target and self.current(target):
                seen.add(umo)
                results.append(
                    (
                        target,
                        umo,
                        group,
                        "" if group else sender,
                        min(clock(), int(row.updated_at or 0)),
                    )
                )
        if scope[0] != self.source:
            return []
        return [
            item
            for item in results
            if self.current(item[0])
            and self.context.get_platform_inst(item[0].adapter)
            is adapters[item[0].adapter][0]
            and self.selections.get(item[1]) == (item[0], item[2])
        ]

    async def resolve(self, arrival: Arrival) -> Incoming | None:
        """Discard events whose login was replaced during asynchronous processing."""
        a = arrival
        target = await self.selected(a.adapter, a.account, a.umo, a.group, arrival=a)
        if not target:
            return None
        return Incoming(
            target,
            a.umo,
            a.user,
            a.name,
            a.group,
            a.group_name,
            a.fingerprint,
            a.at,
            a.text,
            a.wake,
            a.reply_to,
            a.mentions,
            a.quoted,
            a.command,
            a.bot,
            reply_key=a.reply_key,
            host_admin=a.primary_admin,
            native_reply=a.native_reply,
        )

    def targets(self) -> dict[str, Target]:
        """Enumerate selectable targets only on real, observed platform instances."""
        result = {}
        if not self.inventoried:
            return result
        for t, _ in self.selections.values():
            if self.current(t):
                result[t.key] = t
        return result

    def _profiles(self) -> dict[str, Target]:
        """Keep verified inventory keys separate from addressable session targets."""
        if (
            not self.inventoried
            or not self.source
            or self._inventory_version
            is not getattr(self.context.persona_manager, "personas_v3", None)
        ):
            return {}
        profiles = {}
        for p in self.personas.values():
            if (
                not p.reliable
                or p.name == "_chatui_default_"
                or p.key.startswith("reserved:")
            ):
                continue
            target = profile_target(self.source, p.key, p.name)
            profiles[target.key] = target
        return profiles

    def choice(self, key: str) -> Target:
        """Validate a dashboard choice against the current catalog, never a submitted identity."""
        target = self._profiles().get(key) or self.targets().get(key)
        if not target:
            raise Problem("人设或会话已变化，请刷新后重新选择。", 409)
        return target

    async def require_selected(self, target: Target, group: str) -> None:
        """Validate an observed selection again before binding or activating a world."""
        if target.platform == PERSONA:
            if group or self._profiles().get(target.key) != target:
                raise Problem("该人设已变化，独立群聊还需要已验证的会话。", 409)
            return
        candidates = [
            (umo, g)
            for umo, (t, g) in reversed(self.selections.items())
            if t == target and (not group or g == group)
        ]
        try:
            async with asyncio.timeout(6):
                for umo, g in candidates[:8]:
                    if (
                        await self.selected(target.adapter, target.bot_account, umo, g)
                        == target
                    ):
                        return
                    if self.selections.get(umo) == (target, g):
                        self.selections.pop(umo, None)
        except (TimeoutError, LookupError):
            pass
        raise Problem("实际会话尚未选中这个人设。请在目标会话正常聊天后刷新。", 409)

    def options(self) -> list[Row]:
        """Separate profile-only choices from observed, masked platform logins."""
        result = [
            {
                "id": t.key,
                "platform": PERSONA,
                "adapter": "AstrBot",
                "account": "",
                "persona": t.persona_name,
                "profile": True,
                "current": True,
                "groups": [],
            }
            for t in self._profiles().values()
        ]
        for t in self.targets().values():
            observed = [g for selected, g in self.selections.values() if selected == t]
            result.append(
                {
                    "id": t.key,
                    "platform": t.platform,
                    "adapter": t.adapter,
                    "account": "••" + t.bot_account[-4:],
                    "persona": t.persona_name,
                    "profile": False,
                    "current": bool(observed),
                    "groups": sorted(set(g for g in observed if g)),
                }
            )
        return sorted(
            result,
            key=lambda x: (not x["profile"], not x["current"], x["adapter"], x["persona"]),
        )

    def same_record(self, old: Target, target: Target) -> bool:
        """Verify a genuine rename in a continuous, unique data source."""
        p = self.personas.get(target.persona_name)
        return bool(
            p
            and p.reliable
            and p.key not in self._missing
            and old.identity == target.identity
            and old.persona_name not in self.personas
            and p.key == old.persona_key
        )

    def persona(self, target: Target) -> str:
        """Return the current host personality for independent generation only."""
        p = self.personas.get(target.persona_name)
        if (
            not self.inventoried
            or self._inventory_version
            is not getattr(self.context.persona_manager, "personas_v3", None)
            or not p
            or not p.reliable
            or p.key != target.persona_key
            or self.source != target.host_key
        ):
            return ""
        return p.prompt[:4000]

    async def can_send(
        self, t: Target, umo: str, group: str, *, verify_login: bool = False
    ) -> bool:
        """Check platform support, live login and the original effective session."""
        if t.platform in NO_PUSH or not umo.startswith(t.adapter + ":"):
            return False
        try:
            if await self.selected(t.adapter, t.bot_account, umo, group) != t:
                return False
            adapter = self.context.get_platform_inst(t.adapter)
            if t.platform == "aiocqhttp":
                # send_by_session has no inbound self_id. A multi-login
                # connection cannot unambiguously target this account.
                if onebot_logins(adapter) not in (None, {t.bot_account}):
                    return False
                if group and umo.split(":", 2)[-1].rsplit("_", 1)[-1] != group:
                    return False
            if t.platform in QQ_OFFICIAL:
                session = umo.split(":", 2)
                if (
                    len(session) != 3
                    or not session[2]
                    or not getattr(adapter, "client", None)
                ):
                    return False
                if group:
                    # The host silently skips non-friend sends without a confirmed group scene.
                    sid = session[2].rsplit("_", 1)[-1]
                    if (
                        session[1] != "GroupMessage"
                        or sid != group
                        or not getattr(adapter, "_allow_group_proactive_send", False)
                        or getattr(adapter, "_session_scene", {}).get(sid) != "group"
                    ):
                        return False
                elif session[1] != "FriendMessage":
                    return False
            method = getattr(adapter, "send_by_session", None)
            if (
                not getattr(adapter.meta(), "support_proactive_message", True)
                or not callable(method)
                or getattr(method, "__func__", None) is Platform.send_by_session
            ):
                return False
            if verify_login and t.platform == "aiocqhttp":
                async with asyncio.timeout(4):
                    login = await adapter.get_client().get_login_info()
                return (
                    _account(login.get("user_id")) == t.bot_account
                    and onebot_logins(adapter) in (None, {t.bot_account})
                    and self.context.get_platform_inst(t.adapter) is adapter
                    and self.current(t)
                )
            return self.current(t)
        except Exception:
            return False
