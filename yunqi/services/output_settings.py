"""Sparse output configuration and versioned inheritance for one real destination."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import Field

from ..domain.core import Conflict, Problem, Row, Target, digest, pack, unpack
from ..domain.delivery import CHANCES, CHANNELS, Channel, Level, Output
from ..domain.policy import Access, access
from ..domain.settings import Form, Short
from ..storage.database import DB, audit, rows
from .bindings import PERSONA, audience_target, binding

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


class Selection(Form):
    level: Level = "global"
    channel: Channel = "all"
    contact: Short = ""
    endpoint: Short = ""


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
        output.validate_range()
        return output


def resolve(
    c: DB,
    channel: str,
    *,
    level: str = "contact",
    w: str = "",
    target: Target | None = None,
    ctx: Access | None = None,
) -> Resolved:
    """Select instance, role, group and member overrides in order, preserving false and zero.

    Args:
        c: Current repository transaction.
        channel: A known delivery route, or the editor's common defaults.
        level: Highest scope to read, with the selected row always applied last.
        w: Actual world, absent when editing installation defaults before first chat.
        target: Original resolved platform, adapter and login.
        ctx: The member, private contact or group in this world.

    Returns:
        Version and sources of the effective values without exposing account details.
    """
    levels = {"global": "全局"}
    if level != "global":
        if not target or not w:
            raise Problem("请先选择一个已识别的角色。")
        if target.platform != PERSONA:
            levels["adapter:" + digest(*target.identity[:4])] = "平台实例"
        elif level == "adapter":
            raise Problem("请选择已接入的平台。")
        if level != "adapter":
            levels["world:" + w] = "角色"
            if level == "contact":
                if not ctx or ctx.world != w:
                    raise Problem("请先选择对象。")
                key = "contact:" + w + ":"
                if ctx.contact["kind"] == "group":
                    levels[key + ctx.audience["id"]] = "本群"
                    if ctx.contact["person_id"]:
                        levels[key + ctx.contact["id"]] = "群成员"
                else:
                    levels[key + ctx.contact["id"]] = "本次私聊"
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
    """Resolve the editor scope using a real audience for each platform.

    Args:
        c: Current database connection.
        w: Selected role or empty for global settings.
        epoch: Expected role revision.
        p: Administrator's scope selection.
        ctx: Actual contact, when editing a contact.

    Returns:
        An unambiguous platform or the role-only parent of multiple channels.
    """
    if not w or p.level == "global":
        return None
    parent = Target.from_row(binding(c, w, epoch))
    if ctx or (p.level == "adapter" and p.endpoint):
        return audience_target(
            c, w, ctx.contact["audience_id"] if ctx else p.endpoint, epoch
        )
    active = rows(
        c,
        """SELECT d.* FROM routed_audience d JOIN route r USING(world_id,audience_id,epoch)
        WHERE d.world_id=? AND d.epoch=? AND d.state='active' AND d.platform!='webchat'
        GROUP BY d.platform,d.adapter,d.bot_account LIMIT 2""",
        (w, epoch),
    )
    if len(active) == 1:
        return Target.from_row(active[0])
    if len(active) > 1 and p.level == "adapter":
        raise Problem("请选择平台。")
    if len(active) > 1 or parent.platform == "webchat":
        return Target(
            parent.host_key,
            PERSONA,
            "persona",
            parent.persona_key,
            parent.persona_key,
            parent.persona_name,
        )
    return parent


def inspect(
    c: DB, w: str, epoch: int, p: Selection, now: int
) -> tuple[Resolved, Access | None]:
    """Read only a scoped host selection or the installation-wide profile."""
    ctx = access(c, w, p.contact, now) if p.level == "contact" and w and p.contact else None
    target = endpoint(c, w, epoch, p, ctx)
    result = resolve(c, p.channel, level=p.level, w=w, target=target, ctx=ctx)
    if isinstance(p, Change) and p.revision != result.version:
        raise Conflict()
    return result, ctx


def save(c: DB, w: str, epoch: int, p: Change, now: int) -> Row:
    """Save one editor's sparse projection after checking every inherited revision."""
    resolved, ctx = inspect(c, w, epoch, p, now)
    output = resolved.edited(p.overrides)
    clean = output.model_dump(include=set(scoped_values(p.channel, p.overrides)))
    if output.source == "provider" and not output.provider:
        raise Problem("请指定语音服务商。")
    if output.voice and not resolved.options.voice and not p.confirm:
        raise Problem("开启合成可能产生费用，请确认后保存。")
    stored_world = w if p.level in ("world", "contact") else None
    if clean != resolved.overrides:
        c.execute(
            """INSERT INTO delivery_settings(scope_key,channel,world_id,contact_id,revision,profile)
            VALUES(?,?,?,?,1,?) ON CONFLICT(scope_key,channel)
            DO UPDATE SET revision=revision+1,profile=excluded.profile""",
            (
                resolved.key,
                p.channel,
                stored_world,
                ctx.contact["id"] if ctx else None,
                pack(clean),
            ),
        )
        audit(c, stored_world, "admin", "delivery.settings", p.level, fields=len(clean))
    updated = resolve(
        c,
        p.channel,
        level=p.level,
        w=w,
        target=endpoint(c, w, epoch, p, ctx),
        ctx=ctx,
    )
    return {"revision": updated.version}
