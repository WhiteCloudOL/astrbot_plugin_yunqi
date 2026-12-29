"""Contract 1 integration. All provider-issued receipts live only in this activation."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from astrbot.api import logger
from astrbot.api.message_components import Plain

from ..domain.core import Problem, Row, Scope, clock, uid, zone
from ..domain.policy import Access, access
from ..services import role_life_sync
from ..services.bindings import binding, has_route
from ..services.outreach import Plan, create_job, retire_followups
from ..storage.database import DB, Database, rows, value

NAME = "astrbot_plugin_yunjian_memory"
METHODS = {
    "query_memories",
    "resolve_refs",
    "poll_invalidations",
    "bind_followup",
    "resolve_followup",
    "cancel_followup",
}
CONFIRM = re.compile(r"同意跟进 [0-9a-f]{10}")
_CONTROL = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u00ad\u061c\u200b-\u200f"
    r"\u202a-\u202e\u2060-\u206f\ufeff\ud800-\udfff]"
)


def _text(value: object, limit: int = 2000) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= limit
        and bool(value.strip())
        and not _CONTROL.search(value)
    )


def _moment(value: object) -> bool:
    # Contract v1 accepts fractional Unix seconds. Compare before any conversion:
    # even math.isfinite() can overflow when handed an oversized Python integer.
    return type(value) in (int, float) and 0 <= value < 253402300800


def _permitted(ctx: Access) -> bool:
    return bool(
        ctx.contact["platform_enabled"]
        and "memory" in ctx.config.features
        and all(ctx.allows(k) for k in ("record", "memory", "reference"))
    )


def _blocked_sources(c: DB, s: Scope, owner: str, items: list[Row]) -> set[tuple[str, str]]:
    """Recheck known origins in one snapshot, once per distinct local contact."""
    origins = {(item["source_session_id"], item["user_id"]) for item in items}
    # _scope() already verified the current speaker and the current group.
    origins.discard((s.umo, owner))
    if not origins:
        return set()
    placeholders = ",".join("(?,?)" for _ in origins)
    known = rows(
        c,
        f"""WITH origins(umo,user_id) AS (VALUES {placeholders}),
            matched AS (
                SELECT o.*,d.world_id,d.audience_id FROM origins o
                JOIN audience_endpoint d ON d.umo=o.umo AND d.world_id=?
                UNION
                SELECT o.*,r.world_id,r.audience_id FROM origins o
                JOIN route r ON r.umo=o.umo AND r.world_id=?
            )
            SELECT d.umo,d.user_id,t.id FROM matched d
            JOIN contact t ON t.world_id=d.world_id AND t.audience_id=d.audience_id
            LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
            WHERE t.person_id IS NULL OR p.account_id=d.user_id""",
        (*[token for pair in origins for token in pair], s.world, s.world),
    )
    blocked = set()
    contacts: dict[str, bool] = {}
    now = clock()
    for row in known:
        cid = row["id"]
        if cid not in contacts:
            try:
                contacts[cid] = _permitted(access(c, s.world, cid, now))
            except Problem:
                # A departed member only invalidates their own origin.
                contacts[cid] = False
        if not contacts[cid]:
            blocked.add((row["umo"], row["user_id"]))
    return blocked


def _record(item: object, binding: str) -> bool:
    """Check the same reference and summary at initial lookup and at revalidation."""
    if not isinstance(item, dict) or not isinstance(ref := item.get("ref"), dict):
        return False
    return (
        ref.get("binding") == binding
        and all(
            type(ref.get(key)) is int
            and 1 <= ref[key] < 2**63
            and type(item.get(key)) is int
            and item[key] == ref[key]
            for key in ("id", "revision")
        )
        and _text(item.get("text"))
        and _moment(item.get("event_at"))
        and all(
            isinstance(item.get(key), str)
            for key in ("source_session_id", "user_id", "group_id")
        )
        and isinstance(item.get("subject", ""), str)
        and item.get("plan_status", "")
        in ("", "pending", "completed", "cancelled", "unknown")
    )


@dataclass(slots=True, repr=False)
class Challenge:
    world: str
    contact: str
    epoch: int
    policy: int
    params: Row
    expires: float
    first_message: str
    fingerprint: str = ""
    claimed: bool = False


@dataclass(slots=True, repr=False)
class Ticket:
    world: str
    contact: str
    epoch: int
    handle: str
    expires: float
    umo: str
    sources: tuple[str, ...] = ()
    saving: bool = False
    generated: bool = False


class Yunjian:
    """Scope-aware recall and private follow-ups through the public memory contract."""

    def __init__(
        self,
        owner: Any,
        db: Database,
        enabled: Callable[[], bool],
        scope: Callable[[], str] | None = None,
        *,
        recalled: Collection[str] = (),
    ):
        self._enabled = enabled
        self._recalled = recalled
        self._recall_scope = scope or (lambda: "persona")
        self._recall_gate = asyncio.Semaphore(4)
        self.owner = owner
        self.context = owner.context
        self.db = db
        self._instance = None
        self._lost: set[tuple[str, str]] = set()
        self._caps: Row = {}
        self._challenges: dict[tuple[str, str, str], Challenge] = {}
        self._tickets: dict[str, Ticket] = {}
        self.status: Row = {
            "status": "disabled",
            "message": "云笺记忆联动已关闭。",
        }

    def probe(self) -> Row:
        """Negotiate the advertised public contract on the current, enabled Star instance."""
        entry = None
        status, message = "disabled", "云笺记忆联动已关闭。"
        if self._enabled():
            status, message = (
                "missing",
                "如需查询记忆或跟进待办，可在 AstrBot 插件市场安装云笺记忆。",
            )
            try:
                entry = self.context.get_registered_star(NAME)
            except (AttributeError, LookupError):
                pass
            except Exception:
                status, message = "unavailable", "暂时无法检查云笺，请稍后重试。"
            if entry:
                status, message = "unavailable", "请在 AstrBot 插件管理中启用云笺记忆。"
        api = (
            getattr(entry, "star_cls", None) if getattr(entry, "activated", False) else None
        )
        version = str(getattr(entry, "version", "") or "")
        caps = {}
        if api:
            try:
                caps = api.capabilities(caller=self.owner)
                limits = caps["limits"]
                rule = caps["followup"]
                if (
                    type(caps["contract_version"]) is not int
                    or caps["contract_version"] != 1
                    or caps.get("time_unit", "unix_seconds") != "unix_seconds"
                    or not {"user_id", "source_session_id"}.issubset(caps["source"])
                    or "query" not in caps["filters"]
                    or not METHODS.issubset(caps["methods"])
                    or not all(callable(getattr(api, k, None)) for k in METHODS)
                    or not {"recall", "followup"}.issubset(caps["purposes"])
                    or caps.get("offline_recheck") is not True
                    or rule.get("max_sends") != 1
                    or rule.get("max_refs") != 1
                    or rule.get("audience") != "private"
                    or not {"generate", "send"}.issubset(rule["phases"])
                    or any(
                        type(limits.get(k)) is not int or limits[k] < 1
                        for k in (
                            "page",
                            "refs",
                            "confirmation_seconds",
                            "followup_seconds",
                            "reference_seconds",
                        )
                    )
                ):
                    raise ValueError
                status, message = (
                    "connected",
                    "云笺记忆已连接。",
                )
            except PermissionError:
                status, message = (
                    "unauthorized",
                    "云笺暂未允许连接。请检查它的运行状态和「记忆范围与联动」中的插件联动权限。",
                )
            except (ValueError, AttributeError, TypeError, KeyError):
                status, message = "incompatible", "需要云笺契约版本 1 和私聊单次跟进能力。"
            except Exception:
                status, message = "unavailable", "云笺暂不可用，请检查其运行状态。"
        new = api if status == "connected" else None
        if new is not self._instance:
            self._challenges.clear()
            self._lost.update((t.world, jid) for jid, t in self._tickets.items())
            self._tickets.clear()
        self._instance = new
        self._caps = caps if new else {}
        features = caps.get("features", {}) if new else {}
        if not isinstance(features, dict):
            features = {}
        life_feature = features.get("role_life_memory")
        life_methods = {"write_role_life_fact", "revoke_role_life_fact"}
        life_supported = bool(
            new
            and isinstance(life_feature, dict)
            and type(life_feature.get("version")) is int
            and life_feature["version"] == 1
            and life_feature.get("idempotent") is True
            and life_feature.get("owner") == "role"
            and isinstance(life_feature.get("methods"), list)
            and all(isinstance(method, str) for method in life_feature["methods"])
            and (
                life_feature.get("enabled") is False
                or (
                    life_feature.get("enabled") is True
                    and life_methods.issubset(life_feature["methods"])
                    and life_methods.issubset(caps["methods"])
                    and all(callable(getattr(new, method, None)) for method in life_methods)
                )
            )
        )
        cross_feature = features.get("same_user_cross_session")
        cross_supported = bool(
            new
            and isinstance(cross_feature, dict)
            and type(cross_feature.get("version")) is int
            and cross_feature["version"] == 1
            and cross_feature.get("parameter") == "same_user_sessions"
        )
        cross_enabled = bool(cross_supported and cross_feature.get("enabled") is True)
        self.status = {
            "status": status,
            "version": version,
            "message": message,
            "contract": 1 if new else None,
            "timing": bool(new and "include_timing" in caps["filters"]),
            "participation": bool(new and "include_participation" in caps["filters"]),
            "group": bool(new and "group_id" in caps["source"]),
            "persona": bool(new and "user_id" in caps["source"]),
            "role_life_memory": (
                "available" if life_feature.get("enabled") is True else "disabled"
            )
            if life_supported
            else "unsupported",
            "same_user_cross_session": cross_enabled,
            "cross_session_supported": cross_supported,
            "pending": bool(
                new
                and "plan_status" in caps["filters"]
                and isinstance(caps.get("plan_status"), (list, tuple))
                and "pending" in caps["plan_status"]
            ),
            "window": min(604800, caps["limits"]["followup_seconds"]) if new else None,
            "confirmation": min(300, caps["limits"]["confirmation_seconds"])
            if new
            else None,
        }
        return self.status

    def _api(self):
        self.probe()
        if self._instance is None:
            raise Problem(self.status["message"], 409)
        return self._instance

    def _check_active(self, api: Any) -> None:
        """Stop continuations that lost their integration while awaiting the provider."""
        if not self._enabled() or api is not self._instance:
            raise Problem("云笺连接已变化，请重新申请。", 409)

    def _live(self, jid: str, ticket: Ticket) -> bool:
        if self._tickets.get(jid) is not ticket:
            return False
        key = (ticket.world, jid)
        if ticket.expires <= clock() or any(
            src in self._recalled for src in ticket.sources
        ):
            self._lost.add(key)
        return key not in self._lost

    def _prune(self) -> None:
        now = clock()
        for key, ch in list(self._challenges.items()):
            if ch.expires <= now or ch.fingerprint in self._recalled:
                del self._challenges[key]
        for jid, ticket in self._tickets.items():
            self._live(jid, ticket)

    def accepts(self, event: Any) -> bool:
        """Match only the exact single-component response to one of this instance's challenges."""
        if not self._enabled():
            return False
        self._prune()
        parts = event.get_messages()
        if event.get_group_id() or len(parts) != 1 or not isinstance(parts[0], Plain):
            return False
        ch = self._challenges.get(
            (
                str(event.unified_msg_origin),
                str(event.get_sender_id()),
                parts[0].text.strip(),
            )
        )
        return bool(ch and not ch.claimed)

    @staticmethod
    def _scope(c: DB, s: Scope, *, follow: bool = True) -> str:
        if not value(
            c,
            """SELECT json_extract(settings,'$.yunjian_enabled')=1
                AND json_extract(settings,'$.enabled')=1 FROM install_preferences
                ORDER BY revision DESC LIMIT 1""",
        ):
            raise Problem("云笺记忆联动已关闭。", 403)
        binding(c, s.world, s.epoch)
        ctx = access(c, s.world, s.subject, clock())
        if (
            (follow and s.group)
            or (not s.group and ctx.contact["umo"] != s.umo)
            or ctx.contact["audience_id"] != s.audience
            or (ctx.contact["group_id"] or "") != s.group
            or ctx.version != s.policy
            or not _permitted(ctx)
        ):
            raise Problem("当前会话未开启记忆能力或没有相应权限。", 403)
        if s.group:
            if not has_route(c, s):
                raise Problem("当前群聊会话已变化。", 409)
            group = access(c, s.world, s.contact, clock())
            if not _permitted(group):
                raise Problem("此群聊未允许使用记忆。", 403)
        return ctx.contact["account_id"]

    async def recall(
        self,
        event: Any,
        s: Scope,
        query: str,
        *,
        pending: bool = False,
        automatic: bool = False,
    ) -> list[Row]:
        """Return a small revalidated page for the original event, without receipts.

        The optional chat lookup uses a short timeout and never persists the
        returned summaries. The provider performs its own visibility checks.
        """
        if not self._enabled() or (automatic and self._recall_gate.locked()):
            return []
        query = query.strip()
        if (not query and not pending) or len(query) > 256:
            return []
        try:
            async with asyncio.timeout(1.2 if automatic else 10), self._recall_gate:
                if self.probe()["status"] != "connected":
                    return []
                api = self._instance
                owner = await self.db.read(lambda c: self._scope(c, s, follow=False))
                if (
                    not owner
                    or str(event.get_sender_id()) != owner
                    or str(event.unified_msg_origin) != s.umo
                    or str(event.get_group_id() or "") != s.group
                ):
                    return []
                cross = (
                    self._recall_scope() == "persona"
                    and self.status["same_user_cross_session"]
                )
                wider = self._recall_scope() == "persona" and (not s.group or cross)
                if s.group and not cross:
                    if not self.status["group"]:
                        return []
                    source = {"group_id": s.group, "source_session_id": s.umo}
                    if automatic:
                        # A keyword match in someone else's group message cannot
                        # establish a fact about the current speaker.
                        source["user_id"] = owner
                elif wider:
                    source = {"user_id": owner}
                else:
                    source = {"user_id": owner, "source_session_id": s.umo}
                filters: Row = {"query": query}
                if pending:
                    if not self.status["pending"]:
                        return []
                    filters["plan_status"] = "pending"
                for name in ("include_timing", "include_participation"):
                    if name in self._caps["filters"]:
                        filters[name] = True
                limit = min(
                    4 if automatic else 8,
                    self._caps["limits"]["page"],
                    self._caps["limits"]["refs"],
                )
                page = await api.query_memories(
                    event,
                    caller=self.owner,
                    source=source,
                    filters=filters,
                    purpose="recall",
                    limit=limit,
                    **(
                        {"same_user_sessions": cross}
                        if self.status.get("cross_session_supported")
                        else {}
                    ),
                )
                if (
                    not isinstance(page, dict)
                    or page.get("status") != "ok"
                    or not _text(receipt := page.get("binding"), 64)
                    or not isinstance(page.get("items"), list)
                ):
                    return []

                def eligible(item: Row) -> bool:
                    if not _record(item, receipt):
                        return False
                    disclosure = item.get("disclosure")
                    return (
                        all(item.get(k) == v for k, v in source.items())
                        and (
                            item["source_session_id"] != s.umo
                            or item["group_id"] == s.group
                        )
                        and (bool(s.group) or wider or not item.get("group_id"))
                        and (
                            not s.group
                            or not cross
                            or (
                                isinstance(disclosure, dict)
                                and disclosure.get("group_id") == s.group
                                and disclosure.get("allowed") is True
                            )
                        )
                        and (not pending or item.get("plan_status") == "pending")
                    )

                refs = [item["ref"] for item in page["items"][:limit] if eligible(item)]
                if not refs or self._instance is not api or not self._enabled():
                    return []
                fresh = await api.resolve_refs(
                    event, caller=self.owner, refs=refs, purpose="recall"
                )
                if (
                    self.probe()["status"] != "connected"
                    or self._instance is not api
                    or (cross and not self.status["same_user_cross_session"])
                    or not isinstance(fresh, dict)
                    or fresh.get("status", "ok") != "ok"
                    or not isinstance(fresh.get("items"), list)
                ):
                    return []
                items = [
                    item
                    for item in fresh["items"][:limit]
                    if eligible(item) and item["ref"] in refs
                ]

                def permitted(c: DB):
                    self._scope(c, s, follow=False)
                    accepted = []
                    blocked = _blocked_sources(c, s, owner, items)
                    # Spend the existing automatic page allowance on whole facts.
                    # Never fall through to an older plan if its revision won't fit.
                    remaining = 4 * 360
                    for item in items:
                        origin = item["source_session_id"]
                        if not origin or (origin, item["user_id"]) in blocked:
                            continue
                        summary = {
                            "text": item["text"],
                            "subject": item.get("subject", ""),
                            "plan_status": item.get("plan_status", ""),
                        }
                        # Yunqi's self denotes the bot. In a memory, self means
                        # the original speaker, possibly another group member.
                        summary["subject" if automatic else "label"] = {
                            "self": ("当前发言者本人" if automatic else "你的自述")
                            if item.get("user_id") == owner
                            else "其他群友自述",
                            "assistant": "角色当时的发言",
                            "reported": "转述，未经本人确认",
                            "dialogue": "对话摘要",
                            "interaction": "互动经过",
                            "image": "图片说明",
                            "context": "情境资料",
                        }.get(summary["subject"], "历史资料")
                        summary["event_at"] = int(item["event_at"])
                        target = item.get("target_time")
                        if (
                            isinstance(target, dict)
                            and _moment(target.get("at"))
                            and target.get("precision") in ("day", "minute")
                            and item.get("time_precision", target["precision"])
                            == target["precision"]
                            and ("timezone" not in target or _text(target["timezone"], 80))
                        ):
                            summary["target_time"] = {
                                "at": int(target["at"]),
                                "precision": target["precision"],
                            }
                            if isinstance(tz := target.get("timezone"), str) and tz:
                                try:
                                    zone(tz)
                                except Problem:
                                    summary.pop("target_time")
                                else:
                                    summary["target_time"]["timezone"] = tz
                        if summary not in accepted:
                            if automatic and len(summary["text"]) > remaining:
                                break
                            accepted.append(summary)
                            remaining -= len(summary["text"])
                    return accepted

                result = await self.db.read(permitted)
                if (
                    self.probe()["status"] != "connected"
                    or self._instance is not api
                    or (cross and not self.status["same_user_cross_session"])
                    or not self._enabled()
                    or (wider and self._recall_scope() != "persona")
                ):
                    return []
                return result
        except (TimeoutError, PermissionError, ValueError, Problem, LookupError):
            return []
        except Exception as exc:
            logger.debug("Yunqi memory recall unavailable: %s", type(exc).__name__)
            return []

    async def lookup(
        self,
        event: Any,
        s: Scope,
        query: str,
        *,
        purpose: str = "recall",
        start: int = 0,
        end: int = 0,
        pending: bool = False,
        specified: bool = False,
        fingerprint: str = "",
    ) -> str:
        """Search permitted memory, or initiate an exact private follow-up.

        Args:
            event: Verified AstrBot dispatch.
            s: Current conversation and role binding.
            query: Literal keywords supplied by the speaker.
            purpose: Recall or a one-off follow-up request.
            start: Earliest permitted contact time in Unix seconds.
            end: Exclusive contact deadline in Unix seconds.
            pending: Limit recall to pending plans.
            specified: The speaker supplied an explicit contact time.
            fingerprint: Request message key used to detect withdrawals.

        Returns:
            A bounded summary, clarification or one-time confirmation prompt.

        Raises:
            Problem: The binding, request or partner response is invalid.
        """
        if (
            purpose not in ("recall", "followup")
            or (not query.strip() and not pending)
            or len(query) > 256
        ):
            raise Problem("请输入要查找的事项关键词。")
        if purpose == "recall":
            self._api()
            results = await self.recall(event, s, query, pending=pending)
            if not results:
                return "当前范围没有可用的相关记忆。"
            lines = ["相关记忆"]
            remaining = 8 * 360
            for row in results:
                labels = [row["label"]]
                if status := {
                    "pending": "计划中",
                    "completed": "已完成",
                    "cancelled": "已取消",
                    "unknown": "进度未知",
                }.get(row["plan_status"]):
                    labels.append(status)
                target = row.get("target_time")
                if row["plan_status"] == "pending" and target and target.get("timezone"):
                    try:
                        at = datetime.fromtimestamp(target["at"], zone(target["timezone"]))
                    except (ValueError, OverflowError, OSError, Problem):
                        pass
                    else:
                        labels.append(
                            at.strftime(
                                "%Y-%m-%d（仅日期）"
                                if target["precision"] == "day"
                                else "%Y-%m-%d %H:%M %z"
                            )
                        )
                line = "· 【" + " · ".join(labels) + "】" + row["text"]
                if len(line) > remaining:
                    lines.append("还有记录未显示，请缩小查找范围。")
                    break
                lines.append(line)
                remaining -= len(line) + 1
            return "\n".join(lines)
        if fingerprint in self._recalled:
            raise Problem("跟进申请已撤回。")
        owner_id = await self.db.read(lambda c: self._scope(c, s))
        api = self._api()
        limits = self._caps["limits"]
        self._prune()

        def authorized(c: DB):
            ctx = access(c, s.world, s.contact, clock())
            ctx.require("private")
            ctx.require("care")
            if not ctx.settings["delivery"]:
                raise Problem("请先为当前角色开启主动消息。")
            if ctx.paused_until > clock() or "care" not in ctx.rules.types:
                raise Problem("此会话已暂停主动关心，可在联系策略中调整。")

        await self.db.read(authorized)
        self._check_active(api)
        if not (
            _moment(start)
            and _moment(end)
            and clock() <= start < end <= clock() + min(604800, limits["followup_seconds"])
        ):
            raise Problem("请选择未来七天内的明确时段。")
        user = str(event.get_sender_id())
        if (
            user != owner_id
            or event.get_group_id()
            or str(event.unified_msg_origin) != s.umo
        ):
            raise Problem("只能在原私聊中操作。", 403)
        source = {"user_id": user, "source_session_id": s.umo}
        filters: Row = {"query": query}
        advertised = set(self._caps["filters"])
        if "subjects" in advertised:
            filters["subjects"] = ["self"]
        for key in ("include_timing", "include_participation", "include_dormant"):
            if key in advertised:
                filters[key] = key != "include_dormant"
        if not self.status["pending"]:
            raise Problem("当前云笺未提供待办筛选能力，未扩大查询范围。", 409)
        filters["plan_status"] = "pending"

        def allowed(item: Row, receipt: str) -> bool:
            return (
                _record(item, receipt)
                and item.get("user_id") == user
                and item.get("source_session_id") == s.umo
                and item.get("group_id") == ""
                and item.get("plan_status") == "pending"
                and item.get("subject") == "self"
                and (
                    "include_participation" not in advertised
                    or isinstance(item.get("participation"), dict)
                    and item["participation"].get("is_owner") is True
                )
            )

        def timing(item: Row) -> tuple[str, bool]:
            target = item.get("target_time")
            if not self.status["timing"] or not isinstance(target, dict):
                return "尚无精确时间", False
            stamp, precision = target.get("at"), target.get("precision")
            if (
                precision not in ("day", "minute")
                or precision != item.get("time_precision")
                or not _moment(stamp)
                or stamp >= 253402214400
                or not _text(target.get("timezone"), 80)
            ):
                return "尚无精确时间", False
            try:
                at = datetime.fromtimestamp(stamp, zone(target["timezone"]))
                return at.strftime(
                    "%Y-%m-%d %H:%M" if precision == "minute" else "%Y-%m-%d（仅日期）"
                ) + " " + target["timezone"], precision == "minute"
            except (KeyError, ValueError, OverflowError, OSError, Problem):
                return "尚无精确时间", False

        limit = min(5, limits["page"], limits["refs"])
        cursor = None
        matches = []
        async with asyncio.timeout(12):
            for _ in range(4):
                page = await api.query_memories(
                    event,
                    caller=self.owner,
                    purpose=purpose,
                    source=source,
                    filters=filters,
                    limit=limit,
                    cursor=cursor,
                )
                self._check_active(api)
                if (
                    not isinstance(page, dict)
                    or page.get("status") != "ok"
                    or not isinstance(page.get("items"), list)
                    or len(page["items"]) > limit
                    or (
                        page.get("next_cursor") is not None
                        and not _text(page["next_cursor"], 64)
                    )
                ):
                    raise Problem("云笺本次查询不可用，未安排任何跟进。")
                receipt = page.get("binding")
                if page["items"] and not _text(receipt, 64):
                    raise Problem("云笺未返回有效的引用，已停止。")
                eligible = [i for i in page["items"] if allowed(i, receipt)]
                if len(eligible) != len(page["items"]):
                    return "对应记录已有变化或涉及其他人，请在原私聊说明自己的具体事项后重新申请。"
                refs = [i["ref"] for i in eligible]
                if refs:
                    fresh = await api.resolve_refs(
                        event, caller=self.owner, refs=refs, purpose=purpose
                    )
                    if (
                        not isinstance(fresh, dict)
                        or fresh.get("status", "ok") != "ok"
                        or not isinstance(fresh.get("items"), list)
                        or len(fresh["items"]) > limit
                        or api is not self._api()
                    ):
                        raise Problem("云笺本次复核不可用，未取得许可。")
                    resolved = [
                        x
                        for x in fresh["items"]
                        if allowed(x, receipt) and x["ref"] in refs
                    ]
                    if len(resolved) != len(refs):
                        return "对应记录已有变化或涉及其他人，请在原私聊说明自己的具体事项后重新申请。"
                    matches.extend(resolved)
                cursor = page.get("next_cursor")
                if not cursor or len(matches) >= 2:
                    break
            await self.db.read(lambda c: self._scope(c, s))
            self._check_active(api)
            if not matches:
                return "当前私聊没有可用记录。"
            if len(matches) != 1 or cursor:
                return "可能有多条相关事项，请缩小关键词后重新申请。"
            description, precise = timing(matches[0])
            if not precise and not specified:
                return f"这条待办{description}。请确认具体场次和希望被联系的时间，再发送「/云栖 指定跟进 年-月-日 时:分 关键词」。指定的是联系窗口，仍需单独确认授权。"
            if len(self._challenges) >= 128 or len(self._tickets) >= 128:
                raise Problem("待确认请求已满，请稍后再试。")
            if fingerprint in self._recalled:
                raise Problem("跟进申请已撤回。")
            params = {
                "refs": [matches[0]["ref"]],
                "purpose": "followup",
                "audience": "private",
                "due_window": {"start": start, "end": end},
            }
            result = await api.bind_followup(event, caller=self.owner, **params)
            if (
                not isinstance(result, dict)
                or result.get("status") != "consent_required"
                or not isinstance(result.get("confirmation"), str)
                or not CONFIRM.fullmatch(result["confirmation"])
                or not _text(result.get("prompt"), 4096)
                or not _moment(result.get("expires_at"))
                or result["expires_at"] <= clock()
            ):
                raise Problem("本次单次跟进不可用，未创建安排。")
            await self.db.read(lambda c: self._scope(c, s))
            if self._api() is not api:
                raise Problem("云笺实例已变化，请重新申请。", 409)
            if fingerprint in self._recalled:
                raise Problem("跟进申请已撤回。")
            key = (s.umo, user, result["confirmation"])
            self._challenges[key] = Challenge(
                s.world,
                s.contact,
                s.epoch,
                s.policy,
                params,
                min(
                    result["expires_at"],
                    end,
                    clock() + min(300, limits["confirmation_seconds"]),
                ),
                str(event.message_obj.message_id),
                fingerprint,
            )
            return result["prompt"]

    async def confirm(self, event: Any, s: Scope, *, fingerprint: str = "") -> str:
        """Redeem a fresh confirmation in the original private chat.

        Args:
            event: Verified AstrBot dispatch of the confirmation.
            s: Current conversation and role binding.
            fingerprint: Confirmation message key used to detect withdrawals.

        Returns:
            An acknowledgement and the cancellation code for the new job.

        Raises:
            Problem: Either message, the binding or the ticket is no longer valid.
        """
        if fingerprint in self._recalled or not self.accepts(event):
            raise Problem("该申请已过期或与当前会话不符。")
        key = (s.umo, str(event.get_sender_id()), event.get_messages()[0].text.strip())
        ch = self._challenges.get(key)
        if (
            not ch
            or (ch.world, ch.contact, ch.epoch, ch.policy)
            != (s.world, s.contact, s.epoch, s.policy)
            or ch.first_message == str(event.message_obj.message_id)
            or ch.expires <= clock()
        ):
            self._challenges.pop(key, None)
            raise Problem("本次申请已变化，请在原私聊重新发起。")
        # Keep the claim visible to revoke() until its replacement ticket is
        # installed. A second confirmation cannot redeem the same code.
        ch.claimed = True
        try:
            await self.db.read(lambda c: self._scope(c, s))
            api = self._api()
            if (
                self._challenges.get(key) is not ch
                or ch.expires <= clock()
                or ch.fingerprint in self._recalled
                or fingerprint in self._recalled
                or ch.params["due_window"]["end"]
                > clock() + min(604800, self._caps["limits"]["followup_seconds"])
            ):
                raise Problem("确认窗口已经变化，请重新申请。")
            async with asyncio.timeout(8):
                result = await api.bind_followup(event, caller=self.owner, **ch.params)
        finally:
            current = self._challenges.get(key) is ch
            if current:
                del self._challenges[key]
        if (
            self._api() is not api
            or not isinstance(result, dict)
            or result.get("status") != "ok"
            or not _text(result.get("handle"), 64)
            or not _moment(result.get("expires_at"))
            or result["expires_at"] <= max(clock(), ch.params["due_window"]["start"])
        ):
            raise Problem("云笺未授权本次跟进。")
        window = ch.params["due_window"]
        plan = Plan(
            contact=s.contact,
            kind="care",
            topic="单次私聊跟进",
            start=window["start"],
            end=window["end"],
        )
        jid = uid()
        self._tickets[jid] = ticket = Ticket(
            s.world,
            s.contact,
            s.epoch,
            result["handle"],
            min(window["end"], result["expires_at"]),
            s.umo,
            sources=(ch.fingerprint, fingerprint),
            saving=True,
        )
        if not current or ch.expires <= clock() or not self._live(jid, ticket):
            await self.cancel(jid)
            raise Problem("本次申请已变化，请在原私聊重新发起。")

        def save(c: DB):
            self._scope(c, s)
            ctx = access(c, s.world, s.contact, clock())
            ctx.require("care")
            ctx.require("private")
            if not ctx.settings["delivery"] or ctx.paused_until > clock():
                raise Problem("当前已暂停主动，未继续安排。")
            create_job(
                c,
                s.world,
                plan,
                clock(),
                origin="yunjian",
                source=jid,
                jid=jid,
                reason="promised",
            )

        try:
            await self.db.write(save)
            ticket.saving = False
            if self._api() is not api or not self._live(jid, ticket):
                raise Problem("本次申请已变化，请在原私聊重新发起。")
        except BaseException:
            # A canceled writer still finishes its transaction. Do not leave a
            # ready job without a live ticket even if the provider is offline.
            self._lost.add((s.world, jid))
            try:
                await self.cancel(jid)
            finally:
                await self.db.write(lambda c: retire_followups(c, clock(), s.world, jid))
                self._lost.discard((s.world, jid))
            raise
        return f"已登记一次跟进。可在原私聊发送「/云栖 取消跟进 {jid[:8]}」撤销。"

    async def resolve(self, j: Row, phase: str) -> Row | None:
        """Obtain minimal generation fields or a single exact-audience permit, never both."""
        jid = j["id"]
        api = self._api()
        ticket = self._tickets.get(jid)
        if (
            not ticket
            or phase not in ("generate", "send")
            or (phase == "send" and not ticket.generated)
            or not self._live(jid, ticket)
            or ticket.umo != j["umo"]
            or clock() < j["starts_at"]
            or (ticket.world, ticket.contact, ticket.epoch)
            != (j["world_id"], j["contact_id"], j["epoch"])
        ):
            return None
        async with asyncio.timeout(8):
            result = await api.resolve_followup(
                ticket.handle, caller=self.owner, phase=phase, job_id=jid
            )
        if (
            not self._live(jid, ticket)
            or self._api() is not api
            or (isinstance(result, dict) and result.get("status") == "unavailable")
        ):
            return None
        if phase == "send":
            self._tickets.pop(jid, None)
            if (
                isinstance(result, dict)
                and result.get("status") == "ok"
                and result.get("send") is True
                and result.get("audience") == j["umo"]
                and "item" not in result
            ):
                return {"send": True}
            return None
        if (
            not isinstance(result, dict)
            or result.get("status") != "ok"
            or "send" in result
            or not isinstance(item := result.get("item"), dict)
            or item.keys() != {"text", "plan_status", "event_at"}
            or not _text(item["text"])
            or not _moment(item["event_at"])
            or item["plan_status"] != "pending"
        ):
            # The provider may already have registered the generation job.
            # Retire its receipt so a malformed item cannot later authorize a send.
            await self.cancel(jid)
            return None
        ticket.generated = True
        return item.copy()

    async def _cancel_many(self, jobs: list[str]) -> None:
        # Drop all local tickets before yielding, even when the partner is unavailable.
        held = [self._tickets.pop(jid) for jid in jobs if jid in self._tickets]
        api = self._instance
        if not held or not api:
            return
        pending = iter(held)

        async def worker():
            for ticket in pending:
                try:
                    # On opt-out, cancellation is the only remaining permitted operation.
                    if self._instance is not api or (
                        self._enabled() and self._api() is not api
                    ):
                        return
                    async with asyncio.timeout(4):
                        await api.cancel_followup(ticket.handle, caller=self.owner)
                except (Exception, asyncio.CancelledError) as exc:
                    if (
                        isinstance(exc, asyncio.CancelledError)
                        and asyncio.current_task().cancelling()
                    ):
                        raise
                    logger.warning(
                        "Yunqi follow-up cancellation unavailable (%s)", type(exc).__name__
                    )

        try:
            async with asyncio.timeout(5):
                await asyncio.gather(*(worker() for _ in range(min(4, len(held)))))
        except TimeoutError:
            logger.warning(
                "Yunqi follow-ups were invalidated locally; remote cancellation timed out"
            )

    async def cancel(self, jid: str) -> None:
        """Drop local access first. Provider-side revocation is idempotent."""
        await self._cancel_many([jid])

    async def revoke(self, world: str = "", contact: str = "") -> None:
        """Release runtime authorizations when a scope changes or the plugin unloads."""
        for k, ch in list(self._challenges.items()):
            if (not world or ch.world == world) and (not contact or ch.contact == contact):
                del self._challenges[k]
        await self._cancel_many(
            [
                jid
                for jid, t in self._tickets.items()
                if (not world or world == t.world) and (not contact or contact == t.contact)
            ]
        )

    async def maintain(self) -> None:
        """Retire expired or disconnected follow-ups without polling chat history."""
        self._prune()
        if not self._tickets and not self._lost and not self._challenges:
            return
        self.probe()
        if self._lost:
            expired = set(self._lost)
            # Withdraw local access immediately, then release the partner's
            # receipt and move only the matching unsubmitted jobs to reconfirm.
            await self._cancel_many([jid for _, jid in expired])

            def retire(c: DB):
                now = clock()
                for world, jid in expired:
                    retire_followups(c, now, world, jid)

            await self.db.write(retire)
            self._lost.difference_update(expired)
        api = self._instance
        if not api:
            return
        held = [(t.world, k) for k, t in self._tickets.items() if not t.saving]
        if held:

            def active(c: DB):
                # Pair the world with the local ID so SQLite can use the primary key.
                placeholders = ",".join("(?,?)" for _ in held)
                return {
                    (r["world_id"], r["id"])
                    for r in rows(
                        c,
                        f"""WITH held(w,k) AS (VALUES {placeholders})
                        SELECT j.world_id,j.id FROM held h JOIN job j ON j.world_id=h.w AND j.id=h.k
                        WHERE j.origin='yunjian' AND j.state IN ('waiting','ready','running','prepared')""",
                        tuple(v for pair in held for v in pair),
                    )
                }

            valid = await self.db.read(active)
            await self._cancel_many([jid for w, jid in held if (w, jid) not in valid])

    async def sync_role_life(self, identity: Any) -> None:
        """Submit a small idempotent batch only to an explicitly supported partner."""
        if (
            not self._enabled()
            or self.probe()["role_life_memory"] != "available"
            or not await self.db.read(role_life_sync.enabled)
        ):
            return
        api = self._instance
        await self.db.write(lambda c: role_life_sync.discover(c, clock()))
        submitted = 0
        for _ in range(8):
            if (
                submitted >= 2
                or not self._enabled()
                or self.probe()["role_life_memory"] != "available"
                or self._instance is not api
            ):
                return
            item = await self.db.write(
                lambda c: role_life_sync.prepare(c, identity, clock())
            )
            if not item:
                return
            if item.get("skip"):
                continue
            if (
                not self._enabled()
                or self.probe()["role_life_memory"] != "available"
                or self._instance is not api
                or not await self.db.read(
                    lambda c, item=item: role_life_sync.current(c, item)
                )
            ):
                return
            submitted += 1
            result = {}
            try:
                async with asyncio.timeout(8):
                    if item["action"] == "write":
                        result = await api.write_role_life_fact(
                            caller=self.owner, role=item["role"], fact=item["fact"]
                        )
                    else:
                        result = await api.revoke_role_life_fact(
                            caller=self.owner,
                            role=item["role"],
                            source_id=item["source_id"],
                            revision=item["revision"],
                        )
                if (
                    not isinstance(result, dict)
                    or self.probe()["role_life_memory"] != "available"
                    or self._instance is not api
                ):
                    result = {}
            except ValueError:
                # Contract v1 rejects malformed inputs with ValueError. Wait
                # for a new fingerprint instead of retrying unchanged data.
                result = {"status": "invalid"}
            except Exception as exc:
                logger.debug("Yunqi role life sync deferred: %s", type(exc).__name__)
            await self.db.write(
                lambda c, item=item, result=result: role_life_sync.settle(
                    c, item, result, clock()
                )
            )
