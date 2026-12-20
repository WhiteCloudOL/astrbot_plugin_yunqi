"""Positive identity and intersected consent. Relationship never grants access."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import chinese_calendar as cn

from ..storage.database import DB, need, one, rows, value
from .core import Problem, Row, normalize, unpack, zone
from .settings import ACTIONS, DEFAULT_ACTIONS, Relation, Rules, WorldConfig

# Filter before LIMIT or ranking, preserving existing records without exposing
# retired platform identities to readers or proactive audience selection.
SUPPORTED_CONTACTS = """(SELECT t.* FROM contact t WHERE NOT EXISTS (
    SELECT 1 FROM audience_endpoint d WHERE d.world_id=t.world_id
    AND d.audience_id=t.audience_id AND d.platform='webchat'))"""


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
        """Resolve authorization including the user's own refusal."""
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
        """SELECT t.*,a.kind,a.group_id,a.private_person,coalesce(d.umo,a.umo) AS umo,d.platform,d.adapter,p.account_id,m.active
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


def settings(c: DB, w: str) -> tuple[Row, WorldConfig]:
    """Load a validated snapshot of a single world."""
    s = need(
        c,
        "SELECT s.*,w.revision,w.timezone FROM world_settings s JOIN world w ON w.id=s.world_id WHERE world_id=?",
        (w,),
    )
    return s, WorldConfig.model_validate(
        {"timezone": s["timezone"], **unpack(s["settings"])}
    )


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
    s, cfg = settings(c, w)
    world_denied = set(unpack(controls["permits"]).get("deny", []))
    effects = {
        action: {
            "allowed": cfg.rules.contacts.get(action, action in DEFAULT_ACTIONS),
            "source": "角色默认",
            "hard": False,
        }
        for action in ACTIONS
    }
    primary = (
        one(
            c,
            """SELECT x.*,coalesce(p.proactive,1) AS proactive FROM primary_access x
               LEFT JOIN primary_policy p ON p.world_id=x.world_id
               WHERE x.world_id=? AND x.contact_id=?""",
            (w, contact),
        )
        if t["person_id"]
        else None
    )
    if primary and primary["is_primary"]:
        for key, flag in (
            ("relay_send", "relay"),
            ("relay_receive", "receive"),
            ("voice", "voice"),
            ("vision", "vision"),
        ):
            if primary[flag] and (key != "relay_receive" or t["kind"] == "private"):
                effects[key] = {"allowed": True, "source": "主要用户", "hard": False}
    local = {}
    for action in ACTIONS:
        if action in world_denied or action in cfg.denied:
            effects[action] = {
                "allowed": False,
                "source": "全局限制" if action in world_denied else "角色限制",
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
        scope = "角色"
        if r["audience_id"]:
            scope = (
                "当前成员"
                if r["person_id"]
                else ("本群" if t["kind"] == "group" else "本次私聊")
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
                "expires_at": r["expires_at"],
            }
    grants = {}
    for r in rows(
        c,
        """SELECT purpose,effect,source,changed_at,expires_at FROM consent
        WHERE world_id=? AND contact_id=? AND (expires_at IS NULL OR expires_at>?) ORDER BY effect""",
        (w, t["id"], now),
    ):
        key = r["purpose"]
        if key not in effects and key != "all":
            continue
        grants[key] = r
        if r["effect"] == "deny":
            affected = ACTIONS if key == "all" else [key]
            for action in affected:
                effects[action] = {"allowed": False, "source": "本人拒绝", "hard": True}
        elif (
            key in effects
            and not effects[key]["hard"]
            and r["source"] == "self"
            and (key not in cfg.rules.contacts or effects[key]["allowed"])
        ):
            # A user can opt into personal processing, never grant group or publication authority.
            if (
                (key == "voice" and t["kind"] == "private")
                or (
                    key == "relay_receive"
                    and (t["kind"] == "private" or not t["person_id"])
                )
                or key
                in {
                    "mention",
                    "merge",
                    "fingerprints",
                    "private",
                    "memory",
                    "care",
                    "ritual",
                    "interest",
                    "daily",
                    "reconnect",
                    "promise",
                }
            ):
                effects[key] = {"allowed": True, "source": "本人同意", "hard": False}
    inherited = cfg.rules.model_dump()
    windows = [cfg.rules]
    for item in [a] if a is t else [a, t]:
        overrides = unpack(item["overrides"])
        # Per-contact capabilities live in the permission table, with expiry and
        # consent checks. They never shadow the role's defaults as a nested map.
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
        # follow that choice; stored overrides and refusals still take priority.
        for key, default in (
            ("group_reply", model_air),
            ("observe", result["air"] != "off" or effects["group_reply"]["allowed"]),
            ("air_model", model_air),
        ):
            if (
                default
                and key not in cfg.rules.contacts
                and effects[key]["source"] == "角色默认"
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
        tomorrow = int(
            (local + timedelta(days=1))
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .timestamp()
        )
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
            return "calendar", tomorrow
        for start, end, code in (
            (rule.quiet_start, rule.quiet_end, "quiet"),
            (rule.from_time, rule.to_time, "window"),
        ):
            if start == end or _inside(hm, start, end) != (code == "quiet"):
                continue
            h, m = map(int, (end if code == "quiet" else start).split(":"))
            candidate = local.replace(hour=h, minute=m, second=0, microsecond=0)
            if candidate <= local:
                candidate += timedelta(days=1)
            return code, max(now + 1, int(candidate.timestamp()))
    return "eligible", now
