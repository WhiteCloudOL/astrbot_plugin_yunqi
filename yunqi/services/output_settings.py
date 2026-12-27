"""Sparse output configuration and versioned inheritance for one real destination."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import Field

from ..domain.core import Conflict, Problem, Row, Target, digest, pack, unpack
from ..domain.delivery import CHANCES, CHANNELS, Channel, Level, Output
from ..domain.policy import Access, access
from ..domain.scopes import migration_routes, platform_key, row_keys
from ..domain.settings import Form, Short
from ..storage.database import DB, audit, one, rows
from .bindings import PERSONA

BOUNDS = (("low", "high"), ("voice_min", "voice_max"))
VOICE_FIELDS = frozenset(
    {
        "voice",
        "source",
        "provider",
        "chance",
        "by_stage",
        "by_kind",
        "narration",
        "transcript",
        "max_voices",
        "voice_min",
        "voice_max",
        "seconds",
        "cooldown",
        "daily",
        "quiet",
        "quiet_start",
        "quiet_end",
        "dynamic",
        "native_style",
        "voice_guidance",
        "voice_rule",
        "timeout",
        "fallback",
    }
)


def scoped_values(channel: str, values: Row) -> Row:
    """Accept common message rules and keep scene overrides for speech only."""
    return {
        k: v
        for k, v in values.items()
        if k != "prompts" and (channel == "all" or k in VOICE_FIELDS)
    }


def migrate(c: DB) -> None:
    """Move sparse legacy profiles to their actual platforms and conversations.

    Args:
        c: Migration or binding transaction. Unassigned roles stay pending until
            their first binding provides a real adapter. Repeating the migration
            never overwrites an already chosen value or bumps an unchanged row.
    """
    legacy = rows(
        c,
        """SELECT scope_key, channel, profile FROM delivery_settings
        WHERE scope_key GLOB 'world:*' OR scope_key GLOB 'adapter:*'
        OR scope_key GLOB 'contact:*'""",
    )
    if not legacy:
        return
    previous: dict[str, dict[str, Row]] = {}
    for row in legacy:
        channel = row["channel"]
        previous.setdefault(row["scope_key"], {})[channel] = scoped_values(
            channel, unpack(row["profile"])
        )

    routes = migration_routes(c)
    priority = {(r["world_id"], r["adapter"]): i for i, r in enumerate(routes)}
    destinations = (
        rows(
            c,
            """SELECT t.world_id, t.id, t.person_id, b.host_key, a.kind,
                 e.platform, e.adapter, e.bot_account, e.umo, p.account_id
        FROM contact t JOIN current_binding b USING(world_id)
        JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
        JOIN audience_endpoint e ON e.world_id=t.world_id AND e.audience_id=t.audience_id
        LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
        WHERE e.platform NOT IN ('webchat', ?) ORDER BY t.seen_at DESC, t.world_id, t.id""",
            (PERSONA,),
        )
        if any(s.startswith(("adapter:", "contact:")) for s in previous)
        else []
    )
    destinations.sort(
        key=lambda r: priority.get((r["world_id"], r["adapter"]), len(routes))
    )
    logins = (
        rows(
            c,
            """SELECT world_id, host_key, platform, adapter, bot_account FROM binding_revision
        WHERE platform NOT IN ('webchat', ?) ORDER BY changed_at DESC, world_id, epoch DESC""",
            (PERSONA,),
        )
        if any(s.startswith("adapter:") for s in previous)
        else []
    )
    logins = destinations + logins
    logins.sort(key=lambda r: priority.get((r["world_id"], r["adapter"]), len(routes)))
    chosen: dict[str, dict[str, Row]] = {}
    consumed: set[str] = set()

    def merge(key: str, source: str, *, preserve: str = "") -> None:
        if source not in previous:
            return
        for channel, profile in previous[source].items():
            inherited = chosen.get(preserve, {}).get(channel, {})
            for name, item in profile.items():
                if preserve and inherited.get(name) == item:
                    continue
                if key not in chosen:
                    chosen[key] = {
                        r["channel"]: unpack(r["profile"])
                        for r in rows(
                            c, "SELECT * FROM delivery_settings WHERE scope_key=?", (key,)
                        )
                    }
                chosen[key].setdefault(channel, {}).setdefault(name, item)
        consumed.add(source)

    # Old platform profiles were scoped to logins. Explicit settings precede
    # migrated role defaults, then active and recent roles fill missing fields.
    accounts = {}
    for r in logins:
        key = (r["host_key"], r["platform"], r["adapter"], r["bot_account"])
        if key not in accounts:
            accounts[key] = "adapter:" + digest(*key)
            merge(platform_key(r["adapter"]), accounts[key])
    for r in routes:
        merge(platform_key(r["adapter"]), "world:" + r["world_id"])

    # Keep an existing session's explicit fields over any login-level conflict.
    # Members inherit the group layer, so a login is projected only once per chat.
    for r in destinations:
        if r["kind"] == "group" and r["person_id"] and not r["account_id"]:
            continue
        path = row_keys(r)
        if len(path) >= 3:
            merge(path[-1], "contact:" + r["world_id"] + ":" + r["id"])
    for r in destinations:
        if r["kind"] == "group" and r["person_id"]:
            continue
        path = row_keys(r)
        if len(path) == 3:
            old = accounts[r["host_key"], r["platform"], r["adapter"], r["bot_account"]]
            merge(path[-1], old, preserve=path[1])

    for key, profiles in chosen.items():
        for channel, profile in profiles.items():
            if profile:
                c.execute(
                    """INSERT INTO delivery_settings(scope_key,channel,revision,profile)
                    VALUES(?,?,1,?) ON CONFLICT(scope_key,channel)
                    DO UPDATE SET revision=revision+1,profile=excluded.profile
                    WHERE profile<>excluded.profile""",
                    (key, channel, pack(profile)),
                )
    c.executemany(
        "DELETE FROM delivery_settings WHERE scope_key=?", ((s,) for s in consumed)
    )


def erase(c: DB, w: str, contact: Row) -> None:
    """Forget a private or member profile without deleting its parent group."""
    c.execute(
        "DELETE FROM delivery_settings WHERE world_id=? AND contact_id=?",
        (w, contact["id"]),
    )
    path = row_keys(contact)
    if len(path) == (4 if contact["kind"] == "group" else 3):
        c.execute("DELETE FROM delivery_settings WHERE scope_key=?", (path[-1],))


class Selection(Form):
    level: Level = "global"
    channel: Channel = "all"
    contact: Short = ""
    endpoint: str = Field(default="", max_length=256)


class Change(Selection):
    revision: Short
    overrides: dict = Field(max_length=64)
    confirm: bool = False


class Audition(Change):
    sample: str = Field(min_length=1, max_length=160)


@dataclass(frozen=True, slots=True)
class Resolved:
    """One snapshot used by both the authenticated editor and run-time decisions."""

    version: str
    options: Output
    inherited: Row
    origins: Row
    parents: Row
    overrides: Row
    key: str
    channel: str
    layers: tuple[str, ...]

    def edited(self, overrides: dict) -> Output:
        """Validate sparse fields against their actual parent before accepting a draft."""
        output = Output.model_validate(
            {**self.inherited, **scoped_values(self.channel, overrides)}
        )
        # A parent may have tightened its cap after this profile was saved.
        # An unrelated edit or audition must use the same limits as delivery;
        # a newly inconsistent pair must still fail validation.
        for lower, upper in BOUNDS:
            if getattr(output, lower) > getattr(output, upper) and all(
                overrides.get(k) == self.overrides.get(k) for k in (lower, upper)
            ):
                setattr(output, lower, getattr(output, upper))
        output.validate_range()
        return output


def resolve(
    c: DB,
    channel: str,
    *,
    level: str = "contact",
    w: str = "",
    endpoint: str = "",
    target: Target | None = None,
    ctx: Access | None = None,
) -> Resolved:
    """Resolve platform and session overrides in order, preserving false and zero.

    Args:
        c: Current repository transaction.
        channel: A known delivery route, or the editor's common defaults.
        level: Highest scope to read, with the selected row always applied last.
        w: Identity used to verify a selected contact, never a settings layer.
        endpoint: Adapter instance ID for the platform editor, even before first chat.
        target: Original resolved platform, adapter and login.
        ctx: The member, private contact or group in this world.

    Returns:
        Version and sources of the effective values without exposing account details.
    """
    levels = {"global": "全局"}
    if level == "adapter":
        if not endpoint:
            raise Problem("请选择平台实例。")
        levels[platform_key(endpoint)] = "平台"
    elif level == "contact":
        if not ctx or ctx.world != w or not target:
            raise Problem("请先选择会话。")
        t = ctx.contact
        path = row_keys(t)
        group = t["kind"] == "group"
        if len(path) != (4 if group and t["person_id"] else 3) or (
            target.platform,
            target.adapter,
            target.bot_account,
        ) != (t["platform"], t["adapter"], t["bot_account"]):
            raise Conflict("会话的接入信息已变化，请重新选择。")
        levels[path[1]] = "平台"
        levels[path[2]] = "本群" if group else "本次私聊"
        if len(path) == 4:
            levels[path[3]] = "群成员"
    elif level != "global":
        raise Problem("请选择全局、平台或会话。")
    channels = ["all"] if channel == "all" else ["all", channel]
    layers = [(key, route) for key in levels for route in channels]
    records = {
        (row["scope_key"], row["channel"]): row
        for row in rows(
            c,
            "SELECT * FROM delivery_settings WHERE channel IN ('all',?) AND scope_key IN ("
            + ",".join("?" for _ in levels)
            + ")",
            (channel, *levels),
        )
    }
    output = Output(chance=CHANCES[channel]).model_dump()
    origins = dict.fromkeys(output, "默认")
    parents = origins.copy()
    versions = []
    inherited = output.copy()
    values = {}
    for key, route in layers:
        record = records.get((key, route), {})
        versions.append((key, route, record.get("revision", 0)))
        inherited = output.copy()
        parents = origins.copy()
        values = scoped_values(route, unpack(record.get("profile")))
        output.update(values)
        # Keep the upper bound authoritative without rewriting a stored lower
        # bound. It takes effect again if a parent later relaxes that limit.
        for lower, upper in BOUNDS:
            if output[lower] > output[upper]:
                output[lower] = output[upper]
        origins.update(dict.fromkeys(values, levels[key] + " · " + CHANNELS[route]))
    return Resolved(
        digest(versions),
        Output.model_validate(output),
        inherited,
        origins,
        parents,
        values,
        layers[-1][0],
        channel,
        tuple(levels),
    )


def endpoint(c: DB, w: str, epoch: int, p: Selection, ctx: Access | None) -> Target | None:
    """Require a verified destination only for a conversation, never for a platform."""
    if p.level != "contact":
        return None
    if not ctx or not w:
        raise Problem("请先选择会话。")
    # The route table only identifies the currently logged-in account. Settings
    # remain editable on previous logins, but auditions re-check the live session.
    row = one(
        c,
        """SELECT * FROM routed_audience
        WHERE world_id=? AND audience_id=? AND epoch=? AND state='active'""",
        (w, ctx.contact["audience_id"], epoch),
    )
    if not row or row["platform"] in ("webchat", PERSONA):
        raise Conflict("会话的接入信息已变化，请重新选择。")
    return Target.from_row(row)


def inspect(
    c: DB, w: str, epoch: int, p: Selection, now: int
) -> tuple[Resolved, Access | None]:
    """Read only a scoped host selection or the installation-wide profile."""
    ctx = access(c, w, p.contact, now) if p.level == "contact" and w and p.contact else None
    target = endpoint(c, w, epoch, p, ctx)
    result = resolve(
        c, p.channel, level=p.level, w=w, endpoint=p.endpoint, target=target, ctx=ctx
    )
    if isinstance(p, Change) and p.revision != result.version:
        raise Conflict()
    return result, ctx


def save(c: DB, w: str, epoch: int, p: Change, now: int) -> Row:
    """Save one editor's sparse projection after checking every inherited revision."""
    resolved, ctx = inspect(c, w, epoch, p, now)
    output = resolved.edited(p.overrides)
    clean = output.model_dump(include=set(scoped_values(p.channel, p.overrides)))
    for lower, upper in BOUNDS:
        if lower in clean and all(
            p.overrides.get(k) == resolved.overrides.get(k) for k in (lower, upper)
        ):
            clean[lower] = resolved.overrides[lower]
    if output.source == "provider" and not output.provider:
        raise Problem("请指定语音服务商。")
    if output.voice and not resolved.options.voice and not p.confirm:
        raise Problem("开启合成可能产生费用，请确认后保存。")
    if clean != resolved.overrides:
        c.execute(
            """INSERT INTO delivery_settings(scope_key,channel,revision,profile)
            VALUES(?,?,1,?) ON CONFLICT(scope_key,channel)
            DO UPDATE SET revision=revision+1,profile=excluded.profile""",
            (resolved.key, p.channel, pack(clean)),
        )
        audit(
            c, w if ctx else None, "admin", "delivery.settings", p.level, fields=len(clean)
        )
    updated = resolve(
        c,
        p.channel,
        level=p.level,
        w=w,
        endpoint=p.endpoint,
        target=endpoint(c, w, epoch, p, ctx),
        ctx=ctx,
    )
    return {"revision": updated.version}
