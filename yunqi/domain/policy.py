"""Positive identity and intersected consent. Relationship never grants access."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import chinese_calendar as cn

from ..storage.database import DB, need, one, rows, value
from . import layers
from .core import Problem, Row, normalize, pack, unpack, zone
from .scopes import platform_key, row_keys
from .settings import ACTIONS, DEFAULT_ACTIONS, Relation, Rules, WorldConfig

# Filter before LIMIT or ranking, preserving existing records without exposing
# retired platform identities to readers or proactive audience selection.
SUPPORTED_CONTACTS = """(SELECT t.* FROM contact t WHERE NOT EXISTS (
    SELECT 1 FROM audience_endpoint d WHERE d.world_id=t.world_id
    AND d.audience_id=t.audience_id AND d.platform='webchat'))"""

ENABLED_CONTACTS = (
    """(SELECT t.* FROM contact t JOIN enabled_audience d USING(world_id,audience_id))"""
)


@dataclass(frozen=True)
class Access:
    world: str
    contact: Row
    audience: Row
    config: WorldConfig
    controls: Row
    settings: Row
    rules: Rules
    windows: list[Rules]
    effects: dict[str, Row]
    grants: dict[str, Row]
    local: Row
    version: int
    primary: bool = False
    initiative_weight: int = 100
    primary_proactive: bool = False

    def allows(self, action: str) -> bool:
        """Resolve the effective hierarchical settings."""
        return bool(self.effects.get(action, {}).get("allowed"))

    def require(self, action: str) -> None:
        """Apply an effective hard limit in the service, independent of dashboard visibility."""
        if not self.allows(action):
            raise Problem("该用途未获许可或已被上级策略限制。", 403)

    @property
    def tz(self) -> str:
        """Use the target's explicit time zone, or its world's zone."""
        return self.rules.zone or self.config.timezone

    @property
    def paused_until(self) -> int:
        """Do not release a narrower pause when a wider scope resumes."""
        return max(
            self.controls["paused_until"],
            self.settings["pause_until"],
            self.contact["mute_until"],
            self.audience["mute_until"],
        )


def contact_row(c: DB, w: str, contact: str, *, hidden: bool = False) -> Row:
    """Look up a contact inside its owning world, including group and membership context."""
    result = need(
        c,
        """SELECT t.*,a.kind,a.group_id,a.private_person,coalesce(d.umo,a.umo) AS umo,d.platform,d.adapter,d.bot_account,p.account_id,m.active,
        EXISTS (SELECT 1 FROM platform_enabled e JOIN binding_head b USING(world_id)
            JOIN route r USING(world_id,epoch) WHERE e.world_id=t.world_id AND e.adapter=d.adapter
            AND b.state='active' AND r.audience_id=t.audience_id) AS platform_enabled
        FROM contact t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
        LEFT JOIN audience_endpoint d ON d.world_id=t.world_id AND d.audience_id=t.audience_id
        LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
        LEFT JOIN membership m ON m.world_id=t.world_id AND m.audience_id=t.audience_id AND m.person_id=t.person_id
        WHERE t.world_id=? AND t.id=? AND d.platform IS NOT 'webchat'""",
        (w, contact),
    )
    if not hidden and (result["hidden"] or result["active"] == 0):
        raise Problem("对象已退出或已停止使用。", 403)
    return result


def settings(
    c: DB, w: str, *, adapter: str = "", contact: Row | None = None, now: int | None = None
) -> tuple[Row, WorldConfig]:
    """Resolve interaction values by route, independently of role content.

    Args:
        c: Current repository transaction.
        w: Identity owning the profile, empty for an unbound editor.
        adapter: A verified adapter instance when no conversation is available.
        contact: Resolved private chat, group or member, preferred over the adapter.
        now: Event time for temporary conversation overrides.

    Returns:
        Runtime state and a request-local configuration. A background task with
        multiple possible routes uses installation values, never a sibling's settings.
    """
    from ..services import model_scope

    if w:
        s = need(
            c,
            """SELECT s.*,w.revision,w.timezone,g.permits,
            (SELECT config_json FROM config_version v WHERE v.world_id=s.world_id
             AND v.namespace='staging' AND v.revision=1) AS staging
               FROM world_settings s JOIN world w ON w.id=s.world_id
               JOIN control g ON g.id=1 WHERE world_id=?""",
            (w,),
        )
        if not adapter and contact is None:
            choices = rows(
                c, "SELECT adapter FROM platform_enabled WHERE world_id=? LIMIT 2", (w,)
            )
            if len(choices) == 1:
                adapter = choices[0]["adapter"]
    else:
        s = {
            "settings": "{}",
            "timezone": "Asia/Shanghai",
            "delivery": 0,
            **need(c, "SELECT permits,revision FROM control WHERE id=1"),
        }
    keys = row_keys(contact) if contact else ["global"]
    if contact is None and adapter:
        keys.append(platform_key(adapter))
    permits = unpack(s.pop("permits"))
    common = permits.get("role_defaults", {})
    raw = unpack(s["settings"])
    data = layers.apply({"timezone": s["timezone"], **raw}, common)
    data["proactive_delivery"] = (
        bool(s["delivery"]) if w else bool(common.get("proactive_delivery"))
    )
    prefs = layers.lookup(c, keys)
    if prefs:
        data.setdefault("features", list(layers.DEFAULT_FEATURES))
    sources: dict[str, str] = {}
    pause = s.get("pause_until", 0)
    for i, key in enumerate(keys):
        if key not in prefs:
            continue
        changes = prefs[key]["patch"]
        if i == 2 and changes.get("rules"):
            before = Rules.model_validate(data.get("rules", {}))
            local = dict(changes["rules"])
            local.pop("contacts", None)
            s["session_rules"] = local
            s["parent_rules"] = before
            if now is not None and local.get("expires_at") and local["expires_at"] <= now:
                changes = {
                    **changes,
                    "rules": {"contacts": changes["rules"].get("contacts", {})},
                }
                s["expired"] = True
        pause = max(pause, changes.get("pause_until", 0))
        data = layers.apply(data, changes)
        for action in changes.get("rules", {}).get("contacts", {}):
            sources[action] = ("全局默认", "平台设置", "会话设置", "成员设置")[i]
    data.pop("primary", None)
    data.pop("pause_until", None)
    s["pause_until"] = pause
    if staged := s.pop("staging", None):
        # The receipt only applies during unclaimed transfer review. Activation
        # archives it so runtime settings return to the destination's scope.
        data.update(unpack(staged))
    cfg = WorldConfig.model_validate(data)
    s["delivery"] = int(cfg.proactive_delivery)
    s["sources"] = sources
    s["adapter"] = contact.get("adapter", "") if contact else adapter
    return s, model_scope.apply(c, cfg, keys)


def policy_version(s: Row, controls: Row) -> int:
    """Invalidate decisions when either global restrictions or world policy changes."""
    return (s["security_version"] << 30) + controls["revision"]


def relation(c: DB, t: Row) -> Row:
    """Keep a stage across short fluctuations until there is independent evidence."""
    w = t["world_id"]
    _, cfg = settings(c, w)
    row = one(
        c,
        """SELECT template,familiarity,trust,shared,stage,locked,revision FROM relationship
          WHERE world_id=? AND audience_id=? AND person_id=?""",
        (w, t["audience_id"], t["person_id"]),
    )
    record = row or {**Relation().model_dump(), "stage": cfg.stages[0].key, "revision": 0}
    record["locked"] = bool(record["locked"])
    score = (9 * record["familiarity"] + 7 * record["trust"] + 4 * record["shared"]) / 20
    profile = unpack(t.get("profile"))
    lower, upper = profile.get("relation_min", 0), profile.get("relation_max", 100)
    score = max(lower, min(upper, score))
    stage = next(
        (
            s
            for s in cfg.stages
            if s.key == record["stage"] and s.end >= lower and s.start <= upper
        ),
        None,
    )
    if stage is None:
        stage = next(s for s in cfg.stages if s.start <= int(score) <= s.end)
    return {**record, "stage": stage.key, "score": score, "attitude": stage.model_dump()}


def access(c: DB, w: str, contact: str, now: int) -> Access:
    """Resolve policy for an authenticated route in one read transaction.

    Args:
        c: Current unit of work.
        w: Stable world identifier.
        contact: Scoped private, group or member identity.
        now: UTC seconds, injectable for rule previews.

    Returns:
        Immutable decision inputs and the effective source for each action.
    """
    t = contact_row(c, w, contact)
    a = t
    if t["kind"] == "group" and t["person_id"]:
        a = contact_row(c, w, t["audience_id"])
    controls = need(c, "SELECT * FROM control WHERE id=1")
    s, cfg = settings(c, w, contact=t, now=now)
    world_denied = set(unpack(controls["permits"]).get("deny", []))
    effects = {
        action: {
            "allowed": cfg.rules.contacts.get(action, action in DEFAULT_ACTIONS),
            "source": s["sources"].get(action, "全局默认"),
            "hard": False,
        }
        for action in ACTIONS
    }
    primary = (
        one(
            c,
            "SELECT * FROM primary_access WHERE world_id=? AND contact_id=?",
            (w, contact),
        )
        if t["person_id"]
        else None
    )
    if primary and primary["is_primary"]:
        effects["publish"] = {"allowed": True, "source": "主要用户", "hard": False}
        for key, flag in (
            ("relay_send", "relay"),
            ("relay_receive", "receive"),
            ("voice", "voice"),
            ("vision", "vision"),
        ):
            if primary[flag] and (key != "relay_receive" or t["kind"] == "private"):
                effects[key] = {"allowed": True, "source": "主要用户", "hard": False}
    local = {}
    if a is t:
        for k, source in s["sources"].items():
            if source == "会话设置" and k in cfg.rules.contacts:
                local[k] = {
                    "effect": "allow" if cfg.rules.contacts[k] else "deny",
                    "expires_at": None,
                }
    for action in ACTIONS:
        if action in world_denied or action in cfg.denied:
            effects[action] = {
                "allowed": False,
                "source": "全局限制" if action in world_denied else "平台或会话限制",
                "hard": True,
            }
    args = (w, now, t["audience_id"], t["person_id"])
    records = rows(
        c,
        """SELECT action,effect,expires_at,audience_id,person_id FROM policy WHERE world_id=?
       AND (expires_at IS NULL OR expires_at>?) AND (audience_id IS NULL OR audience_id=?)
       AND (person_id IS NULL OR person_id=?) ORDER BY (audience_id IS NOT NULL)*2+(person_id IS NOT NULL)""",
        args,
    )
    for r in records:
        key = r["action"]
        if key not in effects:
            continue
        scope = "平台设置"
        if r["audience_id"]:
            scope = (
                "本次私聊"
                if t["kind"] != "group"
                else ("当前成员" if r["person_id"] else "本群")
            )
        elif r["person_id"]:
            scope = "账号限制"
        is_local = r["audience_id"] == t["audience_id"] and r["person_id"] == t["person_id"]
        if is_local:
            local[key] = {"effect": r["effect"], "expires_at": r["expires_at"]}
        if not effects[key]["hard"]:
            effects[key] = {
                "allowed": r["effect"] == "allow",
                "source": scope,
                "hard": r["effect"] == "deny",
                "local": is_local,
                "expires_at": r["expires_at"],
            }
    grants = {}  # Legacy response field; effective permissions are stored in policy.
    inherited = cfg.rules.model_dump()
    windows = [cfg.rules]
    if local_rules := s.get("session_rules"):
        # The same session values are visible when a different persona handles the conversation.
        compact = dict(local_rules)
        if "per_kind" in compact:
            # Expired values remain available for an explicit restoration.
            # The effective map already reflects only the active parent.
            compact["per_kind"] = (
                {k: v for k, v in compact["per_kind"].items() if v is not None}
                if s.get("expired")
                else cfg.rules.per_kind
            )
        a["overrides"] = pack(compact)
        if not s.get("expired"):
            windows.insert(0, s["parent_rules"])
    for item in [t] if a is not t or not s.get("session_rules") else []:
        overrides = unpack(item["overrides"])
        # Per-contact capabilities live in the permission table, with expiry. They never shadow the role's defaults as a nested map.
        overrides.pop("contacts", None)
        if overrides and (not overrides.get("expires_at") or overrides["expires_at"] > now):
            inherited.update(overrides)
            windows.append(Rules.model_validate(inherited))
    result = windows[-1].model_dump()
    result["daily_cap"] = min(p.daily_cap for p in windows)
    result["air_daily"] = min(
        (p.air_daily for p in windows if p.air_daily >= 0), default=-1
    )
    result["use_recent_dialogue"] = all(p.use_recent_dialogue for p in windows)
    result["recent_dialogue_limit"] = min(p.recent_dialogue_limit for p in windows)
    for key in ("interval", "recent", "topic_gap"):
        result[key] = max(getattr(p, key) for p in windows)
    for key in ("types", "weekdays"):
        result[key] = [v for v in result[key] if all(v in getattr(p, key) for p in windows)]
    result["blocked"] = list(dict.fromkeys(k for p in windows for k in p.blocked))[:48]
    result["per_kind"] = {
        k: min(p.per_kind[k] for p in windows if k in p.per_kind)
        for k in {k for p in windows for k in p.per_kind}
    }
    if t["kind"] == "group" and s["delivery"]:
        model_air = result["air"] in ("quiet", "natural", "active")
        # The setting selects group participation. Missing capability entries
        # follow that choice; stored overrides still take priority.
        for key, default in (
            ("group_reply", model_air),
            ("observe", result["air"] != "off" or effects["group_reply"]["allowed"]),
            ("air_model", model_air),
        ):
            if (
                default
                and key not in cfg.rules.contacts
                and not effects[key]["hard"]
                and effects[key]["source"] in ("全局默认", "平台设置", "会话设置")
            ):
                effects[key] = {"allowed": True, "source": "参与方式", "hard": False}
    return Access(
        w,
        t,
        a,
        cfg,
        controls,
        s,
        Rules.model_validate(result),
        windows,
        effects,
        grants,
        local,
        policy_version(s, controls),
        bool(primary and primary["is_primary"]),
        primary["weight"] if primary else 100,
        bool(primary and primary["is_primary"] and primary["proactive"]),
    )


def address(c: DB, ctx: Access) -> Row:
    """Select one name exclusively from the current membership."""
    t = ctx.contact
    if not t["person_id"] or not ctx.allows("reference") or not ctx.allows("record"):
        return {"mode": "omit", "name": "", "source": "不引用个人资料", "locked": False}
    key = (ctx.world, t["audience_id"], t["person_id"])
    rule = one(
        c,
        "SELECT mode,preferred,source FROM address_preference WHERE world_id=? AND audience_id=? AND person_id=?",
        key,
    )
    rule = rule or {
        "mode": "inherit",
        "source": "当前群名片" if t["group_id"] else "当前私聊显示名",
    }
    name = {"custom": rule.get("preferred"), "inherit": t["name"], "omit": ""}[
        rule["mode"]
    ] or ""
    if name and value(
        c,
        "SELECT 1 FROM person_alias WHERE world_id=? AND audience_id=? AND person_id=? AND normalized=? AND role='forbid_address'",
        (*key, normalize(name)),
    ):
        name = ""
    if (
        not name
        or name == t.get("account_id")
        or any(ch in name for ch in ("@", "\n", "\r", "[CQ:", "<", ">"))
    ):
        return {"mode": "omit", "name": "", "source": rule["source"], "locked": False}
    return {
        "mode": rule["mode"],
        "name": name,
        "source": rule["source"],
        "locked": bool(unpack(t["profile"]).get("address_lock")),
    }


def _inside(at: str, start: str, end: str) -> bool:
    return (start <= at < end) if start <= end else (at >= start or at < end)


def _next_boundary(local: datetime, hour: str) -> int:
    """Wake at the next wall-clock boundary or an earlier UTC-offset change."""
    h, m = map(int, hour.split(":"))
    candidate = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    end = int(candidate.timestamp())
    offset = local.utcoffset()
    # A skipped hour can make a window eligible immediately. A repeated
    # hour can place the clock back inside one. Re-evaluate at the jump.
    if datetime.fromtimestamp(end, local.tzinfo).utcoffset() != offset:
        start = int(local.timestamp())
        while end - start > 1:
            mid = (start + end) // 2
            if datetime.fromtimestamp(mid, local.tzinfo).utcoffset() == offset:
                start = mid
            else:
                end = mid
    return end


def rest_until(config: WorldConfig, now: int) -> int:
    """Return the next sleep schedule check or zero while the role is awake.

    Args:
        config: Role schedule in its own time zone.
        now: Current Unix timestamp.
    """
    local = datetime.fromtimestamp(now, zone(config.timezone))
    if not _inside(local.strftime("%H:%M"), config.sleep, config.wake):
        return 0
    return _next_boundary(local, config.wake)


def allowed_time(ctx: Access, now: int) -> tuple[str, int]:
    """Compute the next applicable boundary. An exception never overrides another layer."""
    if ctx.paused_until > now:
        return "paused", ctx.paused_until
    if ctx.contact["busy_until"] > now or ctx.audience["busy_until"] > now:
        return "busy", max(ctx.contact["busy_until"], ctx.audience["busy_until"])
    return calendar_window(ctx.windows, ctx.tz, now)


def calendar_window(windows: list[Rules], timezone: str, now: int) -> tuple[str, int]:
    """Check local hours and calendar exceptions without needing a recipient or a job."""
    for rule in windows:
        tz = zone(rule.zone or timezone)
        local = datetime.fromtimestamp(now, tz)
        today = local.date().isoformat()
        hm = local.strftime("%H:%M")
        if today in rule.exceptions:
            continue
        holiday = today in rule.holidays
        if not holiday and rule.holiday_mode.endswith("_cn"):
            try:
                off, name = cn.get_holiday_detail(local.date())
            except (ValueError, NotImplementedError):
                # Outside the published range, keep explicit dates only.
                pass
            else:
                holiday = bool(off and name)
        if (
            local.isoweekday() not in rule.weekdays
            or (rule.holiday_mode in ("skip", "skip_cn") and holiday)
            or (rule.holiday_mode in ("only", "only_cn") and not holiday)
        ):
            return "calendar", _next_boundary(local, "00:00")
        for start, end, code in (
            (rule.quiet_start, rule.quiet_end, "quiet"),
            (rule.from_time, rule.to_time, "window"),
        ):
            if start == end or _inside(hm, start, end) != (code == "quiet"):
                continue
            due = _next_boundary(local, end if code == "quiet" else start)
            if (
                rule.exceptions
                and (local.date() + timedelta(days=1)).isoformat() in rule.exceptions
            ):
                due = min(due, _next_boundary(local, "00:00"))
            return code, due
    return "eligible", now
