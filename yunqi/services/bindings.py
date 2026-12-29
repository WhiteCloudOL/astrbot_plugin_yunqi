"""Append-only persona binding, real route selection and isolated transfer staging."""

from __future__ import annotations

from dataclasses import astuple
from typing import TYPE_CHECKING

from ..domain import layers
from ..domain.core import (
    Conflict,
    Incoming,
    Problem,
    Row,
    Scope,
    Target,
    clock,
    digest,
    pack,
    uid,
    unpack,
)
from ..domain.policy import settings
from ..domain.settings import LearningOptions, PersonaData, RoleDefaults, WorldConfig
from ..storage.database import DB, audit, need, one, rows, value
from . import drawing_quota, model_scope, platforms

if TYPE_CHECKING:
    from ..host.identity import HostIdentity

SECTIONS = {
    "life",
    "interests",
    "book",
    "works",
    "models",
    "prompts",
    "profile",
    "relations",
    "addresses",
    "groups",
    "learning",
}

PERSONA = "astrbot.persona"


def restricted_study(source: LearningOptions, local: LearningOptions) -> LearningOptions:
    """Keep both sides' learning exclusions when moving or restoring a role.

    Args:
        source: Settings saved with the character or in its backup.
        local: Current controls on the receiving installation.

    Returns:
        A copy without new collection or model review privileges.
    """
    return source.model_copy(
        update={
            "expression": source.expression and local.expression,
            "jargon": source.jargon and local.jargon,
            "review": "model" if source.review == local.review == "model" else "manual",
            "lifetime": min(source.lifetime, local.lifetime),
        }
    )


def profile_target(host: str, key: str, name: str) -> Target:
    """Build a persona-only ownership key that cannot be used as a delivery address.

    Args:
        host: Verified identity of the host's persona store.
        key: Stable unique record key.
        name: Current persona name.

    Returns:
        A target shared by the inventory and role lifecycle operations.
    """
    return Target(host, PERSONA, "persona", key, key, name)


def audience_target(
    c: DB, w: str, aid: str, epoch: int | None = None, *, management: bool = False
) -> Target:
    """Resolve an active delivery endpoint without guessing a persona's login.

    Args:
        c: Current connection.
        w: Owner of the audience.
        aid: Audience, not member, ID.
        epoch: Expected binding version when known.
        management: Resolve stored presentation and editor settings without permitting delivery.

    Returns:
        Coordinates verified at intake for this audience.

    Raises:
        Conflict: The audience is no longer attached to the expected active role.
    """
    target = one(
        c,
        """SELECT d.* FROM routed_audience d WHERE d.world_id=? AND d.audience_id=?
        AND d.state='active' AND EXISTS (SELECT 1 FROM route r WHERE r.world_id=d.world_id
            AND r.audience_id=d.audience_id AND r.epoch=d.epoch)
        AND (? OR EXISTS (SELECT 1 FROM platform_enabled p WHERE p.world_id=d.world_id AND p.adapter=d.adapter))""",
        (w, aid, management),
    )
    if (
        not target
        or target["platform"] in ("webchat", PERSONA)
        or (epoch is not None and target["epoch"] != epoch)
    ):
        raise Conflict("这条会话的接入信息已变化，请重新选择用户或群聊。")
    return Target.from_row(target)


def has_route(c: DB, s: Scope) -> bool:
    """Match a verified origin, including a member-isolated group session.

    Args:
        c: Current database snapshot.
        s: Original message scope, after binding and platform checks.

    Returns:
        Whether this exact origin belongs to the audience in the given epoch.
        The representative UMO stored on a group profile may differ.
    """
    return bool(
        value(
            c,
            "SELECT 1 FROM route WHERE world_id=? AND epoch=? AND audience_id=? AND umo=?",
            (s.world, s.epoch, s.audience, s.umo),
        )
    )


def binding(c: DB, w: str, epoch: int | None = None, *, editable: bool = True) -> Row:
    """Require a current binding. A stale client may never follow a replacement automatically."""
    b = one(
        c,
        "SELECT b.*,s.group_key FROM current_binding b JOIN binding_scope s USING(world_id) WHERE b.world_id=?",
        (w,),
    )
    if b is None or (epoch is not None and epoch != b["epoch"]):
        raise Conflict("角色绑定已变化，请重新选择角色。")
    if editable and b["state"] != "active":
        raise Problem("角色未启用，请前往「平台与人设」启用。", 409)
    return b


def locate(c: DB, inc: Incoming) -> Row | None:
    """Select the group override before falling back to the default world, even if paused."""
    return lookup(c, inc.target, inc.group)


def lookup(c: DB, t: Target, group: str) -> Row | None:
    """Find the exact role before falling back to a persona home, without creating it."""
    if t.platform in ("webchat", PERSONA):
        return None
    exact = one(
        c,
        """SELECT b.*,s.group_key FROM current_binding b JOIN binding_scope s USING(world_id)
        WHERE host_key=? AND platform=? AND adapter=? AND bot_account=?
        AND persona_key=? AND persona_name=? AND group_key IN ('',?)
        ORDER BY (group_key!='') DESC, (state='retired'), changed_at DESC LIMIT 1""",
        (*astuple(t), group),
    )
    if exact:
        # An archived group must not silently fall through to a broader role.
        return None if exact["state"] == "retired" else exact
    home = one(
        c,
        """SELECT b.* FROM persona_home h JOIN live_target b USING(world_id,host_key,persona_key)
           WHERE h.host_key=? AND h.persona_key=? AND b.persona_name=? AND b.group_key=''""",
        (t.host_key, t.persona_key, t.persona_name),
    )
    if home:
        home.update(platform=t.platform, adapter=t.adapter, bot_account=t.bot_account)
    return home


def provision(c: DB, host: HostIdentity, tz: str, now: int) -> int:
    """Make reliable host personas editable without fabricating a conversation.

    Args:
        c: Writer in the inventory reconciliation transaction.
        host: A complete, current host snapshot.
        tz: Time zone for newly observed personas.
        now: Inventory refresh time.

    Returns:
        Number of new primary roles.
    """
    if not host.inventoried or not host.source:
        return 0
    existing = rows(
        c,
        """SELECT b.persona_key,b.persona_name,b.state FROM current_binding b
        JOIN binding_scope s USING(world_id) WHERE b.host_key=? AND s.group_key=''""",
        (host.source,),
    )
    # A transfer retires its source. A catalog refresh must not recreate that role.
    known = {b["persona_key"] for b in existing}
    names = {b["persona_name"] for b in existing if b["state"] != "retired"}
    c.execute("""DELETE FROM persona_home WHERE NOT EXISTS(
        SELECT 1 FROM current_binding b WHERE b.world_id=persona_home.world_id
        AND b.host_key=persona_home.host_key AND b.persona_key=persona_home.persona_key)""")
    count = 0
    for p in host.personas.values():
        if (
            not p.reliable
            or p.name == "_chatui_default_"
            or p.key.startswith("reserved:")
            or p.key in known
            or p.name in names
        ):
            continue
        # A profile revision has no platform address. Only routed_audience may be sent to.
        create(c, profile_target(host.source, p.key, p.name), "", tz, now)
        count += 1
    return count


def discover(c: DB, inc: Incoming, tz: str) -> Row | None:
    """Join or create one real conversation in the intake writer transaction.

    An isolated or retired source remains unavailable until an explicit recovery.
    A reused display name alone never links two different persona records.
    """
    if inc.bot or not inc.wake or not inc.addressable:
        return None
    return discover_scope(c, inc.target, inc.group, tz, inc.at)


def discover_scope(c: DB, t: Target, group: str, tz: str, at: int) -> Row | None:
    """Register only confirmed host coordinates without inferring contacts or consent.

    Args:
        c: Current writer transaction.
        t: Independently verified current persona and login.
        group: Actual group or an empty string for private conversations.
        tz: Installation default for newly created worlds.
        at: Time of the authenticated observation.

    Returns:
        A verified binding or None when historical ownership requires manual review.
    """
    if t.platform in ("webchat", PERSONA):
        return None
    if observed := lookup(c, t, group):
        return observed
    if value(
        c,
        """SELECT 1 FROM current_binding b JOIN binding_scope s USING(world_id)
            WHERE host_key=? AND ((platform=? AND adapter=? AND bot_account=?)
                OR platform=? OR EXISTS(SELECT 1 FROM persona_home h WHERE h.world_id=b.world_id))
            AND (persona_key=? OR (persona_name=? AND state IN ('active','paused')))
            AND group_key IN ('',?) LIMIT 1""",
        (*t.identity[:4], PERSONA, t.persona_key, t.persona_name, group),
    ):
        return None
    create(c, t, "", tz, at)
    return lookup(c, t, group)


def _append(
    c: DB, w: str, t: Target, reason: str, now: int, state: str, previous: Row | None = None
) -> int:
    if not all(x.strip() for x in astuple(t)):
        raise Problem("未确认完整的平台身份。")
    epoch = value(
        c, "SELECT coalesce(max(epoch),0)+1 FROM binding_revision WHERE world_id=?", (w,)
    )
    prior = (previous["world_id"], previous["epoch"]) if previous else (None, None)
    c.execute(
        "INSERT INTO binding_revision VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (w, epoch, *astuple(t), reason, *prior, now),
    )
    c.execute(
        """INSERT INTO binding_head VALUES(?,?,?) ON CONFLICT(world_id)
                 DO UPDATE SET epoch=excluded.epoch,state=excluded.state""",
        (w, epoch, state),
    )
    c.execute(
        "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
        (w,),
    )
    audit(
        c,
        w,
        "host" if reason in ("initial", "rename") else "admin",
        "binding." + reason,
        epoch=epoch,
    )
    return epoch


def create(
    c: DB,
    t: Target,
    group: str,
    tz: str,
    now: int,
    *,
    previous: Row | None = None,
    world_id: str = "",
) -> str:
    """Create an empty world linked only to an observed host target."""
    if t.platform == "webchat" or (
        t.platform == PERSONA
        and (
            group
            or t != profile_target(t.host_key, t.persona_key, t.persona_name)
            or t.persona_key.startswith("reserved:")
            or t.persona_name == "_chatui_default_"
        )
    ):
        raise Problem("请选择可用人设。独立群聊须选择真实平台会话。", 409)
    conflict = one(
        c,
        """SELECT world_id FROM live_target WHERE host_key=? AND platform=? AND adapter=? AND bot_account=?
        AND (persona_key=? OR (persona_name=? AND state<>'review')) AND group_key=?""",
        (*astuple(t), group),
    )
    if conflict:
        raise Conflict("该目标已有角色，请直接切换到现有绑定。")
    if t.platform == PERSONA and value(
        c,
        "SELECT 1 FROM persona_home WHERE host_key=? AND persona_key=?",
        (t.host_key, t.persona_key),
    ):
        raise Conflict("此人设已有关联角色，不能重复绑定。")
    w = world_id or uid()
    inherited = unpack(value(c, "SELECT permits FROM control WHERE id=1")).get(
        "role_defaults", {}
    )
    cfg = WorldConfig(
        timezone=tz, **RoleDefaults.model_validate(inherited).model_dump(exclude={"custom"})
    )
    if t.platform != PERSONA:
        # A scope split supersedes the old home only for this login and group.
        # Never turn a stopped role back on via the independent-scope shortcut.
        owner = lookup(c, t, "")
        if not owner and not previous:
            owner = one(
                c,
                """SELECT b.world_id,b.state FROM current_binding b
                JOIN binding_scope s USING(world_id) LEFT JOIN persona_home h USING(world_id)
                WHERE b.host_key=? AND b.persona_key=? AND s.group_key=''
                  AND (h.world_id IS NOT NULL OR (b.platform,b.adapter,b.bot_account)=(?,?,?))
                ORDER BY b.state='retired',b.changed_at DESC LIMIT 1""",
                (t.host_key, t.persona_key, t.platform, t.adapter, t.bot_account),
            )
        if owner and owner["state"] != "active":
            raise Conflict("请先处理原角色的停用或迁移状态。")
        if owner:
            old = owner["world_id"]
            if value(
                c,
                "SELECT 1 FROM outbox WHERE world_id=? AND phase='intent' LIMIT 1",
                (old,),
            ):
                raise Conflict("有消息正在提交，请在完成后再建立独立范围。")
            detached = c.execute(
                """DELETE FROM route WHERE world_id=? AND audience_id IN (
                SELECT d.audience_id FROM audience_endpoint d JOIN audience a
                ON d.world_id=a.world_id AND d.audience_id=a.id WHERE d.world_id=?
                AND d.platform=? AND d.adapter=? AND d.bot_account=?
                AND (?='' OR a.group_id=?))""",
                (old, old, t.platform, t.adapter, t.bot_account, group, group),
            )
            if detached.rowcount:
                c.execute(
                    "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
                    (old,),
                )
                platforms.retire(c, old, now, reason="binding_changed")
    c.execute(
        "INSERT INTO world VALUES(?,?,?,?,?,?,?,1)",
        (w, t.platform, t.adapter, t.bot_account, t.persona_key, w, tz),
    )
    c.execute("INSERT INTO binding_scope VALUES(?,?)", (w, group))
    if previous:
        cfg.delivery_override = cfg.proactive_delivery = False
    c.execute(
        "INSERT INTO world_settings(world_id,settings,last_seen,delivery) VALUES(?,?,?,?)",
        (w, pack(layers.profile(cfg)), now, cfg.proactive_delivery),
    )
    _append(
        c,
        w,
        t,
        "manual" if previous else "initial",
        now,
        "paused" if previous else "active",
        previous,
    )
    if t.platform == PERSONA:
        c.execute("INSERT INTO persona_home VALUES(?,?,?)", (w, t.host_key, t.persona_key))
    return w


def suspend(c: DB, w: str, now: int, *, reason: str = "binding_changed") -> None:
    """Stop new submissions without changing completed or uncertain send results."""
    if value(
        c, "SELECT 1 FROM outbox WHERE world_id=? AND phase='intent' LIMIT 1", (w,)
    ) or value(c, "SELECT 1 FROM draft WHERE world_id=? AND state='publishing'", (w,)):
        raise Conflict("有一条消息正在提交，待结果确定后再切换。")
    c.execute(
        "UPDATE world_settings SET delivery=0,security_version=security_version+1 WHERE world_id=?",
        (w,),
    )
    for j in rows(
        c,
        """SELECT id,origin FROM job WHERE world_id=? AND state IN ('ready','waiting','running','prepared')""",
        (w,),
    ):
        code = "reconfirm" if j["origin"] == "yunjian" else "binding_changed"
        c.execute(
            "UPDATE candidate SET reason=? WHERE world_id=? AND job_id=?",
            (code, w, j["id"]),
        )
        c.execute(
            "INSERT INTO decision_log VALUES(?,?,?,?,?,(SELECT security_version FROM world_settings WHERE world_id=?))",
            (w, uid(), j["id"], now, code, w),
        )
    c.execute(
        """UPDATE job SET state=CASE WHEN origin='yunjian' THEN 'reconfirm' ELSE 'cancelled' END,
        worker_id=NULL,lease_until=NULL,revision=revision+1 WHERE world_id=? AND state IN ('ready','waiting','running','prepared')""",
        (w,),
    )
    c.execute(
        """UPDATE share_intent SET decision='drop',next_at=NULL,reason='binding_changed'
        WHERE world_id=? AND decision IN ('wait','consider','next_chat')""",
        (w,),
    )
    c.execute(
        "UPDATE commitment SET state='paused',schedule_at=NULL,revision=revision+1 WHERE world_id=? AND state IN ('active','proposed')",
        (w,),
    )
    with drawing_quota.release_cancelled(c, w):
        c.execute(
            """UPDATE background_task SET state='cancelled',reason=?,payload='{}',updated_at=?,revision=revision+1
            WHERE world_id=? AND state IN ('ready','running')""",
            (reason, now, w),
        )
    c.execute("DELETE FROM approval WHERE world_id=?", (w,))
    c.execute(
        "UPDATE draft SET state='draft',revision=revision+1 WHERE world_id=? AND state IN ('approved','scheduled')",
        (w,),
    )
    audit(c, w, "host", reason)


def reconcile(c: DB, host: HostIdentity, now: int) -> list[str]:
    """Freeze conflicts and update a uniquely verified, synchronized rename in place."""
    changed_worlds = []
    if not host.inventoried:
        return changed_worlds
    catalog = {v.key: v for v in host.personas.values()}
    waiting = set()
    for b in rows(
        c,
        """SELECT b.*,s.follow_rename,h.world_id AS home FROM live_target b
           JOIN world_settings s USING(world_id) LEFT JOIN persona_home h USING(world_id,host_key,persona_key)
           WHERE state='active'""",
    ):
        old = Target.from_row(b)
        w = b["world_id"]
        obs = host.accounts.get(old.adapter)
        p = catalog.get(old.persona_key)
        identity_ok = old.host_key == host.source and (
            b["home"]
            or not obs
            or (obs[1] == old.bot_account and obs[0].meta().name == old.platform)
        )
        if identity_ok and p and p.reliable and p.name == old.persona_name:
            continue
        if value(
            c, "SELECT 1 FROM outbox WHERE world_id=? AND phase='intent'", (w,)
        ) or value(c, "SELECT 1 FROM draft WHERE world_id=? AND state='publishing'", (w,)):
            host.changed = True
            continue
        t = Target(*old.identity, p.name) if p else None
        matched = b["home"] or (
            t
            and any(
                x == t and (not b["group_key"] or b["group_key"] == g)
                for x, g in list(host.selections.values())
            )
        )
        if (
            identity_ok
            and t
            and host.same_record(old, t)
            and b["follow_rename"]
            and not matched
        ):
            # A new selection can arrive after a catalog refresh. Wait for evidence.
            waiting.add((t, b["group_key"]))
            continue
        if (
            identity_ok
            and t
            and matched
            and b["follow_rename"]
            and host.same_record(old, t)
        ):
            rename(c, b, t, now)
        else:
            c.execute("UPDATE binding_head SET state='review' WHERE world_id=?", (w,))
            c.execute(
                "UPDATE world_settings SET delivery=0,security_version=security_version+1 WHERE world_id=?",
                (w,),
            )
            c.execute(
                "UPDATE job SET state='reconfirm',revision=revision+1 WHERE world_id=? AND origin='yunjian' AND state IN ('ready','waiting','running','prepared')",
                (w,),
            )
            audit(c, w, "host", "review")
        changed_worlds.append(w)
    host.pending_renames = frozenset(waiting)
    return changed_worlds


def rename(c: DB, b: Row, t: Target, now: int) -> None:
    """Re-evaluate independent promises on the new epoch. No authorization is moved."""
    w = b["world_id"]
    if value(c, "SELECT 1 FROM outbox WHERE world_id=? AND phase='intent'", (w,)) or value(
        c, "SELECT 1 FROM draft WHERE world_id=? AND state='publishing'", (w,)
    ):
        raise Conflict("正在提交，暂不能改名。")
    if b["state"] == "retired" or Target.from_row(b).identity != t.identity:
        raise Conflict("角色身份已变化，请重新选择绑定。")
    if b["state"] == "review":
        suspend(c, w, now)
        c.execute("DELETE FROM route WHERE world_id=?", (w,))
    epoch = _append(
        c, w, t, "rename", now, "active" if b["state"] == "active" else "paused", b
    )
    c.execute(
        """UPDATE job SET state=CASE WHEN origin='yunjian' THEN 'reconfirm' ELSE 'ready' END,
       worker_id=NULL,lease_until=NULL,revision=revision+1 WHERE world_id=? AND state IN ('ready','waiting','running','prepared')
       AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=job.world_id AND o.job_id=job.id)""",
        (w,),
    )
    c.execute(
        """UPDATE job_binding SET epoch=? WHERE world_id=? AND epoch=? AND job_id IN
        (SELECT id FROM job WHERE world_id=? AND state='ready' AND origin<>'yunjian')""",
        (epoch, w, b["epoch"], w),
    )
    c.execute(
        "UPDATE route SET epoch=? WHERE world_id=? AND epoch=?", (epoch, w, b["epoch"])
    )
    with drawing_quota.release_cancelled(c, w):
        c.execute(
            """UPDATE background_task SET state='cancelled',reason='binding_changed',payload='{}',updated_at=?,revision=revision+1
            WHERE world_id=? AND epoch<>? AND state='ready'""",
            (now, w, epoch),
        )


def destination(
    c: DB, t: Target, group: str, *, source: str = ""
) -> tuple[str | None, str | None]:
    """Distinguish an occupied destination from an untouched auto-created profile.

    Args:
        c: Preview snapshot or final writer transaction.
        t: Selected host identity, never a client-supplied set of coordinates.
        group: Explicit group scope, unavailable on persona-only targets.
        source: Active source of a same-installation transfer.

    Returns:
        Blocking world ID and replaceable inventory-only role ID, mutually exclusive.
    """
    if t.platform == "webchat" or (t.platform == PERSONA and group):
        raise Problem("该范围需要真实平台会话。", 409)
    exact = value(
        c,
        """SELECT world_id FROM live_target WHERE host_key=? AND platform=? AND adapter=? AND bot_account=?
        AND (persona_key=? OR (persona_name=? AND state<>'review')) AND group_key=?""",
        (*astuple(t), group),
    )
    home = value(
        c,
        "SELECT world_id FROM persona_home WHERE host_key=? AND persona_key=?",
        (t.host_key, t.persona_key),
    )
    if t.platform == PERSONA and not home:
        # Older accounts can have more than one explicit owner and no shared home.
        # Selecting the persona alone cannot resolve those accounts unambiguously.
        return value(
            c,
            """SELECT world_id FROM live_target WHERE host_key=? AND persona_key=?
            AND group_key='' ORDER BY changed_at DESC LIMIT 1""",
            (t.host_key, t.persona_key),
        ) or exact, None
    if group:
        if (
            home
            and home != source
            and value(c, "SELECT state FROM binding_head WHERE world_id=?", (home,))
            != "active"
        ):
            return home, None
        return exact, None
    if not home or t.platform != PERSONA or exact != home or source == home:
        return exact or home, None
    # Directory-only contacts have no messages, preferences or consent. They are
    # never copied. Migration 019 can advance the initial security version by one.
    pristine = value(
        c,
        """SELECT 1 FROM live_target b JOIN world w ON w.id=b.world_id
        JOIN world_settings s ON s.world_id=w.id
        WHERE w.id=? AND w.revision=1 AND b.epoch=1 AND b.reason='initial'
        AND b.persona_name=? AND b.state='active' AND s.pause_until=0
        AND s.delivery=coalesce((SELECT json_extract(permits,'$.role_defaults.proactive_delivery') FROM control WHERE id=1),0)
        AND s.security_version IN (2,3) AND s.export_version=1
        AND NOT EXISTS (SELECT 1 FROM contact WHERE world_id=w.id AND (
            generation!=0 OR last_in!=0 OR last_out!=0 OR hidden OR revision!=1 OR name!=''
            OR profile!='{}' OR overrides!='{}' OR busy_until!=0 OR mute_until!=0))
        AND NOT EXISTS (SELECT 1 FROM audit WHERE world_id=w.id AND action!='binding.initial')
        AND NOT EXISTS (SELECT 1 FROM transfer WHERE source=w.id OR target=w.id)
        AND NOT EXISTS (SELECT 1 FROM policy WHERE world_id=w.id)
        AND NOT EXISTS (SELECT 1 FROM consent WHERE world_id=w.id)
        AND NOT EXISTS (SELECT 1 FROM job WHERE world_id=w.id)
        AND NOT EXISTS (SELECT 1 FROM background_task WHERE world_id=w.id)
        AND NOT EXISTS (SELECT 1 FROM usage_request WHERE world_id=w.id)
        AND NOT EXISTS (SELECT 1 FROM delivery_settings WHERE world_id=w.id)
        AND NOT EXISTS (SELECT 1 FROM service_setting WHERE world_id=w.id)
        AND NOT EXISTS (SELECT 1 FROM quota_rule WHERE world_id=w.id)""",
        (home, t.persona_name),
    )
    if pristine:
        _, config = settings(c, home)
        inherited = unpack(value(c, "SELECT permits FROM control WHERE id=1")).get(
            "role_defaults", {}
        )
        defaults = WorldConfig(
            timezone=config.timezone,
            **RoleDefaults.model_validate(inherited).model_dump(exclude={"custom"}),
        )
        if layers.profile(config) == layers.profile(defaults):
            return None, home
    return home, None


def retire_placeholder(c: DB, w: str) -> None:
    """Archive the untouched placeholder identified in this same write transaction.

    Args:
        c: Current writer, after a fresh destination check.
        w: Auto-created profile, never an imported or user-managed world.
    """
    c.execute("DELETE FROM persona_home WHERE world_id=?", (w,))
    c.execute("UPDATE binding_head SET state='retired' WHERE world_id=?", (w,))
    audit(c, w, "admin", "binding.replaced")


def preview(c: DB, w: str, t: Target, epoch: int, group: str) -> Row:
    """Produce counts and conflict information from real source and destination data."""
    b = one(c, "SELECT * FROM live_target WHERE world_id=?", (w,))
    if not b and not epoch:
        need(
            c,
            "SELECT id FROM world WHERE id=? AND NOT EXISTS(SELECT 1 FROM binding_head WHERE world_id=?)",
            (w, w),
        )
    elif not b or b["epoch"] != epoch:
        raise Conflict()
    taken, placeholder = destination(c, t, group, source=w)
    counts = {
        name: value(c, f"SELECT count(*) FROM {table} WHERE world_id=?", (w,))
        for name, table in (
            ("life", "life_event"),
            ("interests", "project"),
            ("addresses", "address_preference"),
            ("relations", "relationship"),
            ("book", "book"),
            ("learning", "phrase"),
            ("works", "asset"),
            ("contacts", "contact"),
        )
    }
    counts["prompts"] = len(model_scope.transferable(c, w, t.adapter).get("prompts", []))
    counts["groups"] = value(
        c, "SELECT count(*) FROM audience WHERE world_id=? AND kind='group'", (w,)
    )
    counts["pending"] = value(
        c,
        "SELECT count(*) FROM job WHERE world_id=? AND state IN ('waiting','ready','running','prepared')",
        (w,),
    )
    same = bool(b and Target.from_row(b).identity == t.identity and b["group_key"] == group)
    cross = not b or Target.from_row(b).identity[:4] != t.identity[:4]
    return {
        "counts": counts,
        "occupied": taken,
        "placeholder": placeholder,
        "same": same,
        "cross": cross,
        "stamp": digest(
            w,
            epoch,
            t.key,
            group,
            taken,
            placeholder,
            b["state"] if b else "",
            counts,
            value(c, "SELECT revision FROM world WHERE id=?", (w,)),
            value(c, "SELECT export_version FROM world_settings WHERE world_id=?", (w,)),
        ),
    }


def stage(
    c: DB,
    w: str,
    t: Target,
    epoch: int,
    group: str,
    selection: list[str],
    stamp: str,
    now: int,
) -> str:
    """Stage explicitly selected character material, excluding recipients, credentials and pending sends."""
    impact = preview(c, w, t, epoch, group)
    if impact["stamp"] != stamp or not set(selection) <= SECTIONS:
        raise Conflict()
    if impact["occupied"]:
        raise Conflict("目标已有角色，不能覆盖。")
    old = binding(c, w, epoch, editable=False) if epoch else None
    if old and old["state"] == "retired":
        raise Conflict()
    if not epoch and (
        set(selection) & {"addresses", "groups", "relations", "learning"}
        or value(
            c,
            "SELECT 1 FROM transfer WHERE source=? AND status IN ('staged','activated')",
            (w,),
        )
    ):
        raise Problem("无可靠身份的旧库只能认领角色资料一次，个人资料继续隔离。")
    _, cfg = settings(c, w)
    inherited = model_scope.transferable(c, w, t.adapter)
    suspend(c, w, now)
    c.execute("UPDATE binding_head SET state='retired' WHERE world_id=?", (w,))
    if impact["placeholder"]:
        retire_placeholder(c, impact["placeholder"])
    new = create(c, t, group, cfg.timezone, now, previous=old)
    if not epoch:
        c.execute("UPDATE binding_head SET state='paused' WHERE world_id=?", (new,))
    fields = set()
    if "profile" in selection:
        fields.update(
            {*PersonaData.model_fields, "profile_preference", "templates", "stages"}
            - {"label"}
        )
    if "interests" in selection:
        c.execute(
            "INSERT INTO project SELECT ?,id,title,goal,state,detail,updated_at,revision FROM project WHERE world_id=?",
            (new, w),
        )
    if "life" in selection:
        fields.update(
            (
                "sleep",
                "wake",
                "travel_minutes",
                "anchors",
                "constraints",
                "plan_preference",
                "plan_density",
                "calendar_mode",
                "weather_city",
            )
        )
        c.execute(
            """INSERT INTO life_event SELECT ?,id,CASE WHEN ? THEN project_id END,milestone,starts_at,ends_at,
             status,visibility,revision,facts,locked,detail,payload_version,next_tick,generated FROM life_event
             WHERE world_id=? AND visibility IN ('public','character')""",
            (new, "interests" in selection, w),
        )
        c.execute(
            """UPDATE life_event SET detail=json_remove(detail,'$.depends_on'),
              status=CASE WHEN status IN ('planned','ongoing') THEN 'blocked' ELSE status END,next_tick=NULL
              WHERE world_id=? AND json_extract(detail,'$.depends_on')!=''
              AND NOT EXISTS (SELECT 1 FROM life_event parent WHERE parent.world_id=?
                AND parent.id=json_extract(life_event.detail,'$.depends_on'))""",
            (new, new),
        )
        c.execute(
            """INSERT INTO life_step SELECT ?,s.event_id,s.proposal,s.phase FROM life_step s
            JOIN life_event e ON e.world_id=? AND e.id=s.event_id WHERE s.world_id=?
            AND (s.phase!='future' OR NOT EXISTS (
              SELECT 1 FROM event_dependency d WHERE d.world_id=s.world_id AND d.event_id=s.event_id
              AND NOT EXISTS (SELECT 1 FROM life_event parent WHERE parent.world_id=e.world_id AND parent.id=d.depends_on)))""",
            (new, new, w),
        )
        c.execute(
            """INSERT INTO event_dependency SELECT ?,event_id,depends_on FROM event_dependency
             WHERE world_id=? AND event_id IN (SELECT id FROM life_event WHERE world_id=?)
             AND depends_on IN (SELECT id FROM life_event WHERE world_id=?)""",
            (new, w, new, new),
        )
        c.execute(
            """INSERT INTO life_note SELECT ?,id,kind,title,body,ref,detail,at,expires_at,revision
           FROM life_note AS n WHERE world_id=? AND coalesce(ref,'')='' AND kind IN ('item','habit','anniversary','outfit','diary','mood','idea')
           AND NOT EXISTS(SELECT 1 FROM diary_fact d LEFT JOIN life_event e ON d.world_id=e.world_id AND d.event_id=e.id
               WHERE d.world_id=n.world_id AND d.note_id=n.id AND (e.id IS NULL OR e.visibility='private' OR e.revision<>d.event_version))""",
            (new, w),
        )
        c.execute(
            """INSERT INTO diary_fact SELECT ?,d.note_id,d.event_id,d.event_version FROM diary_fact d
            JOIN life_event e ON e.world_id=? AND e.id=d.event_id
            JOIN life_note n ON n.world_id=e.world_id AND n.id=d.note_id WHERE d.world_id=?""",
            (new, new, w),
        )
    model_scope.stage(
        c,
        new,
        {
            "settings": inherited.get("settings", {}) if "models" in selection else {},
            "prompts": inherited.get("prompts", []) if "prompts" in selection else [],
        },
        t.adapter if t.platform != PERSONA else "",
    )
    if "book" in selection:
        fields.add("book_preference")
        c.execute(
            "INSERT INTO book SELECT ?,id,NULL,title,body,rules,priority,enabled,expires_at,revision FROM book WHERE world_id=? AND audience_id IS NULL",
            (new, w),
        )
    if "works" in selection:
        c.execute(
            """INSERT INTO asset SELECT ?,id,title,visibility,NULL,
            event_id,hash,created_at,source,detail,revision FROM asset
            WHERE (event_id IS NULL OR event_id IN (SELECT id FROM life_event WHERE world_id=? AND visibility='public' AND status='finished'))
            AND world_id=? AND visibility='public' AND contact_id IS NULL""",
            (new, new, w),
        )
    local = settings(c, new, adapter=t.adapter if t.platform != PERSONA else "")[1]
    stage_profile(c, new, cfg, local, now, fields=fields)
    c.execute(
        "INSERT INTO transfer VALUES(?,?,?,?,?,?,NULL)",
        (uid(), w, new, pack(selection), "staged", now),
    )
    audit(c, w, "admin", "transfer.staged", new)
    return new


def stage_profile(
    c: DB,
    w: str,
    source: WorldConfig,
    local: WorldConfig,
    now: int,
    *,
    fields: set[str] | None = None,
) -> None:
    """Store character content separately from its temporary review restrictions.

    Args:
        c: The import or transfer transaction.
        w: Newly created destination.
        source: Validated source data with grants removed.
        local: Destination defaults, including any applicable platform restrictions.
        now: Transfer timestamp.
        fields: Explicit transfer selection, or all portable profile fields.
    """
    profile = layers.profile(source)
    profile.pop("creative", None)
    if fields is not None:
        profile = {k: v for k, v in profile.items() if k == "timezone" or k in fields}
    review = {
        "denied": sorted(set(source.denied).union(local.denied)),
        "features": [],
        "creative": {},
        "proactive_delivery": False,
        "study": restricted_study(source.study, local.study).model_dump(),
        "rules": {
            "contacts": {
                k: False
                for rules in (source.rules, local.rules)
                for k, allowed in rules.contacts.items()
                if not allowed
            },
            "air": "off",
            "voice": False,
            "use_timing": False,
        },
    }
    c.execute(
        "UPDATE world_settings SET settings=?,delivery=0 WHERE world_id=?",
        (pack(profile), w),
    )
    c.execute(
        "INSERT INTO config_version VALUES(?, 'staging', 1, 1, ?, ?)",
        (w, pack(review), now),
    )


def restore(c: DB, w: str, epoch: int, now: int) -> str:
    """Roll back an unactivated transfer by appending a new paused epoch."""
    b = binding(c, w, epoch, editable=False)
    transfer = one(c, "SELECT * FROM transfer WHERE target=? AND status='staged'", (w,))
    if not transfer or b["state"] != "paused":
        raise Conflict("该角色已启用或已有新数据，请从当前角色发起新迁移。")
    source = transfer["source"]
    previous = value(
        c,
        """SELECT previous_epoch FROM binding_revision
        WHERE world_id=? AND previous_world=? ORDER BY epoch LIMIT 1""",
        (w, source),
    )
    if not previous:
        suspend(c, w, now)
        c.execute("UPDATE binding_head SET state='retired' WHERE world_id=?", (w,))
        c.execute("DELETE FROM persona_home WHERE world_id=?", (w,))
        c.execute("UPDATE transfer SET status='restored' WHERE id=?", (transfer["id"],))
        return source
    old = binding(c, source, previous, editable=False)
    if old["state"] != "retired":
        raise Conflict()
    suspend(c, w, now)
    c.execute("UPDATE binding_head SET state='retired' WHERE world_id=?", (w,))
    c.execute("DELETE FROM persona_home WHERE world_id=?", (w,))
    _append(c, source, Target.from_row(old), "restore", now, "paused", b)
    if old["platform"] == PERSONA:
        c.execute(
            "INSERT INTO persona_home VALUES(?,?,?) ON CONFLICT(world_id) DO NOTHING",
            (source, old["host_key"], old["persona_key"]),
        )
    c.execute("UPDATE transfer SET status='restored' WHERE id=?", (transfer["id"],))
    return source


def activate(c: DB, w: str, epoch: int, t: Target, now: int) -> None:
    """Activate the verified profile under the destination's existing contact policy."""
    b = binding(c, w, epoch, editable=False)
    if b["state"] not in ("paused", "review") or Target.from_row(b) != t:
        raise Conflict("请核实当前账号及人设，身份变化请使用重新绑定。")
    if value(
        c,
        "SELECT 1 FROM mapping m JOIN transfer t ON t.id=m.transfer_id WHERE t.target=? AND t.status='staged' AND m.applied=0",
        (w,),
    ):
        raise Conflict("仍有映射待双方确认，请完成确认或移除该映射。")
    if b["state"] == "review":
        suspend(c, w, now)
    current = _append(c, w, t, "restore", now, "active", b)
    if b["state"] == "paused":
        # Only routes actually registered in this isolated staging epoch may follow.
        c.execute(
            "UPDATE route SET epoch=? WHERE world_id=? AND epoch=?", (current, w, epoch)
        )
    c.execute(
        "UPDATE transfer SET status='activated',activated_at=? WHERE target=? AND status='staged'",
        (now, w),
    )
    c.execute(
        "UPDATE world_settings SET delivery=?,security_version=security_version+1 WHERE world_id=?",
        (layers.defaults(c)["proactive_delivery"], w),
    )
    c.execute(
        "UPDATE config_version SET namespace='staging_audit' WHERE world_id=? AND namespace='staging'",
        (w,),
    )
    audit(c, w, "admin", "binding.activate")


def delivery_states(c: DB, world: str = "", *, now: int | None = None) -> dict[str, Row]:
    """Summarize dispatch across connected conversations, including opt-in exceptions.

    Args:
        c: Current read transaction.
        world: Restrict the projection to one identity, or include all for bootstrap.
        now: Current time used to choose a live pause to manage in the dashboard.

    Returns:
        Per-role status and editor destinations without raw chat addresses. Contact
        mutes remain separate from the pauses managed by the scheduling panel.
    """
    at = clock() if now is None else now
    platforms: dict[str, list[Row]] = {}
    for item in rows(
        c,
        f"""WITH chats AS (
            SELECT d.world_id,d.adapter,count(*) AS total,sum(l.delivery) AS active,
              min(t.id) FILTER (WHERE l.delivery) AS recipient,
              min(t.id) FILTER (WHERE l.delivery AND json_extract(l.local,'$.pause_until')>?) AS held,
              min(coalesce(json_extract(l.local,'$.pause_until'),0)) FILTER (WHERE l.delivery) AS first_pause,
              max(coalesce(json_extract(l.local,'$.pause_until'),0)) FILTER (WHERE l.delivery) AS last_pause
            FROM enabled_audience d JOIN conversation_layers l USING(world_id,audience_id)
            JOIN audience a ON a.world_id=d.world_id AND a.id=d.audience_id
            JOIN contact t ON t.world_id=d.world_id AND t.audience_id=d.audience_id
                AND t.person_id IS a.private_person AND t.hidden=0
            {"WHERE d.world_id=?" if world else ""}
            GROUP BY d.world_id,d.adapter
        )
        SELECT e.world_id,e.adapter,s.pause_until,s.delivery AS global_on,
          coalesce(json_extract(p.patch,'$.proactive_delivery'),s.delivery) AS default_on,
          coalesce(json_extract(p.patch,'$.pause_until'),0) AS pause,
          a.active,a.total,a.recipient,a.held,a.first_pause,a.last_pause
        FROM platform_enabled e JOIN world_settings s USING(world_id)
        LEFT JOIN policy_layer p ON p.adapter=e.adapter AND p.platform='' AND p.bot_account='' AND p.umo=''
        LEFT JOIN chats a ON a.world_id=e.world_id AND a.adapter=e.adapter
        {"WHERE e.world_id=?" if world else ""}
        ORDER BY e.world_id,e.adapter""",
        (at, world, world) if world else (at,),
    ):
        platforms.setdefault(item["world_id"], []).append(item)
    result = {}
    for ident, items in platforms.items():
        # A newly enabled adapter without any chat still has an editable default.
        live = [i for i in items if i["active"] or (not i["total"] and i["default_on"])]
        target = {}
        if live and (len(live) == 1 or not items[0]["global_on"]):
            item = next((i for i in live if i["default_on"]), live[0])
            target = (
                {"contact": item["recipient"]}
                if not item["default_on"] and item["recipient"]
                else {"endpoint": item["adapter"]}
            )
        held = next((i for i in live if i["pause"] > at or i["held"]), None)
        result[ident] = {
            "enabled_platforms": [i["adapter"] for i in items],
            "delivery": int(bool(live)),
            "delivery_target": target,
            "partial_delivery": bool(live)
            and (
                len(live) != len(items)
                or any(
                    not i["default_on"] or (i["total"] and i["active"] < i["total"])
                    for i in live
                )
            ),
            "pause_until": max(
                items[0]["pause_until"],
                min((max(i["pause"], i["first_pause"] or 0) for i in live), default=0),
            ),
            "latest_pause": max(
                (max(i["pause"], i["last_pause"] or 0) for i in live), default=0
            ),
            "pause_target": (
                {"endpoint": held["adapter"]}
                if held and held["pause"] > at
                else {"contact": held["held"]}
                if held
                else {}
            ),
        }
    return result


def catalog(c: DB) -> list[Row]:
    """List live and archived worlds without returning private routing data."""
    result = []
    availability = delivery_states(c)
    channels: dict[str, list[Row]] = {}
    for item in rows(
        c,
        """SELECT d.world_id,d.platform,d.adapter,d.bot_account,min(d.audience_id) AS endpoint,
        count(DISTINCT d.audience_id) AS sessions,max(r.seen_at) AS seen_at,
        sum(a.kind='group') AS groups,sum(a.kind='private') AS users
        FROM routed_audience d JOIN route r USING(world_id,epoch,audience_id)
        JOIN audience a ON a.world_id=d.world_id AND a.id=d.audience_id
        WHERE d.platform != 'webchat' AND EXISTS(SELECT 1 FROM contact t WHERE t.world_id=d.world_id AND t.audience_id=d.audience_id AND t.hidden=0
                     AND (a.kind='private' OR t.person_id IS NULL))
        GROUP BY d.world_id,d.platform,d.adapter,d.bot_account ORDER BY max(r.seen_at) DESC""",
    ):
        item["login_key"] = digest(item["adapter"], item["bot_account"])
        item["account"] = "••" + item.pop("bot_account")[-4:]
        channels.setdefault(item.pop("world_id"), []).append(item)
    for r in rows(
        c,
        """SELECT w.id,w.timezone,w.revision,s.settings,s.last_seen,s.pause_until,s.follow_rename,
        b.adapter,b.platform,b.bot_account,b.persona_name,b.epoch,b.state,b.reason,b.changed_at,
        coalesce(b.bound_adapter,'') AS bound_adapter,
        b.previous_world,k.group_key,w.adapter AS legacy_adapter,w.persona_slot AS legacy_slot
        FROM world w JOIN world_settings s ON w.id=s.world_id JOIN binding_scope k ON k.world_id=w.id
        LEFT JOIN instance_binding b ON w.id=b.world_id
        WHERE NOT (b.state='retired' AND EXISTS (
            SELECT 1 FROM audit a WHERE a.world_id=w.id AND a.action='binding.replaced'))
        ORDER BY s.last_seen DESC,w.id""",
    ):
        if not r["bound_adapter"] and r["platform"] == "webchat":
            r["platform"] = PERSONA
        if r["platform"] == "webchat" or r["persona_name"] == "_chatui_default_":
            continue
        r["label"] = unpack(r.pop("settings")).get("label", "")
        r["account"] = "••" + (r.pop("bot_account") or "")[-4:]
        r["channels"] = channels.get(r["id"], [])
        r.update(availability.get(r["id"], {"enabled_platforms": [], "delivery": 0}))
        r["sessions"] = sum(x["sessions"] for x in r["channels"])
        r["recent"] = max((x["seen_at"] for x in r["channels"]), default=0)
        r["epoch"] = r["epoch"] or 0
        r["state"] = r["state"] or "legacy"
        r["adapter"] = r["adapter"] or r["legacy_adapter"]
        r["persona_name"] = r["persona_name"] or r["legacy_slot"]
        if r["platform"] == PERSONA:
            main = r["channels"][0] if r["channels"] else {}
            for attr in ("account", "platform", "adapter"):
                r[attr] = main.get(attr, "")
        r.pop("legacy_adapter")
        r.pop("legacy_slot")
        result.append(r)
    result.sort(key=lambda r: (r["state"] != "active", -r["recent"], r["persona_name"]))
    return result
