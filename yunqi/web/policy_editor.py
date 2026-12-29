"""One editor contract for global, platform and conversation preferences."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from ..domain import layers, presets
from ..domain.core import Conflict, Problem, Row, digest, pack, unpack
from ..domain.policy import contact_row
from ..domain.scopes import platform_key, row_keys
from ..domain.settings import Form, RoleDefaults, Short, Stamp, WorldConfig
from ..services import bindings, people, primary
from ..storage.database import DB, audit, need, rows, value


class Scope(Form):
    """A session is resolved from its contact; the browser never supplies raw account IDs."""

    endpoint: str = Field(default="", max_length=256)
    contact: Short = ""

    def route(self, c: DB, w: str, epoch: int) -> tuple[list[str], Row]:
        """Reject ambiguous pairs instead of silently writing a broader setting."""
        if self.contact:
            if self.endpoint:
                raise Problem("请只选择一个设置范围。")
            bindings.binding(c, w, epoch)
            t = contact_row(c, w, self.contact)
            keys = row_keys(t)
            if len(keys) != 3:
                raise Problem("请选择私聊或群聊，群成员的单独设置请在成员档案调整。")
            return keys, t
        if self.endpoint:
            return ["global", platform_key(self.endpoint)], {"adapter": self.endpoint}
        return ["global"], {}


class Change(Scope):
    """Save only the settings explicitly edited in the selected panel."""

    revision: str = Field(min_length=1, max_length=128)
    config: WorldConfig | None = None
    primary_settings: primary.Options | None = None
    session: people.Edit | None = None
    confirm: bool = False
    reset: bool = False
    pin_delivery: bool = False
    pin_drawing: list[Literal["draw_auto_limit", "draw_requested_limit"]] = Field(
        default_factory=list, max_length=2
    )
    inherit_delivery: bool = False
    inherit: list[Short] = Field(default_factory=list, max_length=128)
    auto_plan: bool | None = None
    pause: Stamp | None = None


def snapshot(c: DB, w: str, epoch: int, scope: Scope) -> Row:
    """Resolve the preview and its immediate parent from the same read transaction."""
    keys, t = scope.route(c, w, epoch)
    g = need(c, "SELECT revision,permits,paused_until FROM control WHERE id=1")
    permits = unpack(g["permits"])
    catalog = presets.catalog(permits.get("role_defaults", {}))
    entries = layers.lookup(c, keys)
    base = WorldConfig().model_dump()
    base["primary"] = primary.Options().model_dump()
    current = base
    parent = base
    pauses = [g["paused_until"]]
    for key in keys:
        parent = current
        if key == "global":
            current = layers.apply(current, catalog["role_defaults"])
        current = layers.apply(current, entries.get(key, {}).get("patch", {}))
        if key != "global":
            pauses.append(current.pop("pause_until", 0))
    return {
        **catalog,
        "revision": digest(
            g["revision"],
            [(k, entries.get(k, {}).get("revision", 0)) for k in keys],
            t.get("revision", 0),
        ),
        "global_revision": g["revision"],
        "config": {k: v for k, v in current.items() if k != "primary"},
        "parent": {k: v for k, v in parent.items() if k != "primary"},
        "primary_settings": current["primary"],
        "primary_parent": parent["primary"],
        "overrides": entries.get(keys[-1], {}).get("patch", {}),
        "delivery": current["proactive_delivery"],
        "denied": permits.get("deny", []),
        "endpoint": t.get("adapter", ""),
        "pause": pauses[-1],
        "parent_pause": max(pauses[:-1], default=0),
    }


def withdraw(c: DB, blocked: set[str], endpoint: Row) -> None:
    """Apply an explicit withdrawal only to conversations that inherit this restriction.

    Args:
        c: Current settings transaction.
        blocked: Newly denied actions. Pausing a feature never erases its history.
        endpoint: Selected conversation, platform, or an empty installation scope.
    """
    evidence = bool(blocked & {"record", "reference"})
    if not evidence and not blocked & {"learn", "relation", "analysis"}:
        return
    adapter, umo = endpoint.get("adapter", ""), endpoint.get("umo", "")
    for t in rows(
        c,
        """SELECT d.world_id,d.audience_id FROM audience_endpoint d
        LEFT JOIN policy_layer s ON s.adapter=d.adapter AND s.platform=d.platform
        AND s.bot_account=d.bot_account AND s.umo=d.umo
        WHERE (?='' OR d.adapter=?) AND (?='' OR (d.platform=? AND d.bot_account=? AND d.umo=?))
        AND (?='' OR ?<>'' OR json_type(s.patch,'$.denied') IS NULL)
        AND (EXISTS (SELECT 1 FROM phrase p WHERE p.world_id=d.world_id AND p.audience_id=d.audience_id)
        OR EXISTS (SELECT 1 FROM contact t JOIN proposal i
            ON i.world_id=t.world_id AND i.contact_id=t.id
            WHERE t.world_id=d.world_id AND t.audience_id=d.audience_id))""",
        (
            adapter,
            adapter,
            umo,
            endpoint.get("platform", ""),
            endpoint.get("bot_account", ""),
            umo,
            adapter,
            umo,
        ),
    ):
        if evidence or "learn" in blocked:
            people.purge_learning(c, t["world_id"], {**t, "person_id": None})
        if evidence or blocked & {"relation", "analysis"}:
            c.execute(
                """DELETE FROM proposal WHERE world_id=? AND contact_id IN (
                SELECT id FROM contact WHERE world_id=? AND audience_id=?)
                AND (? OR (? AND kind='relation') OR (? AND json_type(body,'$.project_idea') IS NULL))""",
                (
                    t["world_id"],
                    t["world_id"],
                    t["audience_id"],
                    evidence,
                    "relation" in blocked,
                    "analysis" in blocked,
                ),
            )


def refresh(
    c: DB,
    now: int,
    adapter: str = "",
    *,
    delivery_changed: bool = False,
    memory_changed: bool = False,
) -> None:
    """Invalidate queued decisions without changing completed jobs.

    Args:
        c: Current configuration transaction.
        now: UTC epoch seconds.
        adapter: Affected instance, or empty for installation-wide edits.
        delivery_changed: Reconcile outgoing jobs and recurring arrangements.
        memory_changed: Refresh role facts after global or platform policy edits.
    """
    from ..jobs import background
    from ..services import outreach

    if memory_changed:
        # The legacy world_settings triggers do not see layered edits.
        c.execute(
            """UPDATE role_life_sync SET generation=generation+1,next_at=0
            WHERE suppressed=0 AND (?='' OR world_id IN (
                SELECT world_id FROM platform_enabled WHERE adapter=?))""",
            (adapter, adapter),
        )
    affected = rows(
        c,
        """SELECT DISTINCT h.world_id FROM binding_head h
        LEFT JOIN platform_enabled e USING(world_id)
        WHERE h.state='active' AND (?='' OR e.adapter=?)""",
        (adapter, adapter),
    )
    for record in affected:
        role = record["world_id"]
        c.execute(
            "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
            (role,),
        )
        if delivery_changed:
            if value(c, "SELECT 1 FROM dispatch_enabled WHERE world_id=?", (role,)):
                outreach.stop_delivery(c, role, now, closed_only=True)
                outreach.rituals(c, now, resume_world=role)
            else:
                outreach.stop_delivery(c, role, now)
        c.execute(
            """UPDATE job SET next_at=min(?,expires_at-1),state='ready',revision=revision+1,
            lease_until=NULL,worker_id=NULL WHERE world_id=? AND state IN ('ready','waiting','running')""",
            (now, role),
        )
        background.cycles(c, role, now)


def save(c: DB, w: str, epoch: int, change: Change, now: int) -> Row:
    """Validate the complete path before atomically writing one sparse difference."""
    before = snapshot(c, w, epoch, change)
    if change.revision != before["revision"]:
        raise Conflict("上层设置或当前会话已变化，请重新载入后再保存。")
    keys, t = change.route(c, w, epoch)
    if change.pin_drawing and (change.config is None or change.reset or len(keys) == 1):
        raise Problem("请在平台或会话范围单独设置绘图额度。")
    patch = dict(before["overrides"])
    adm = None
    delivery_changed = False
    memory_changed = False
    if change.config is not None or change.reset:
        current = WorldConfig.model_validate(before["config"])
        parent = WorldConfig.model_validate(before["parent"])
        updated = parent if change.reset else change.config
        assert updated is not None
        delivery_changed = updated.proactive_delivery != current.proactive_delivery
        newly_denied = set(updated.denied) - set(current.denied)
        if delivery_changed and updated.proactive_delivery and not change.confirm:
            raise Problem("请先确认开启主动消息。")
        if not change.reset and layers.shared(updated) != layers.shared(parent):
            presets.normalize(updated, current)
        previous_primary = patch.get("primary")
        previous_pause = patch.get("pause_until")
        patch = (
            {}
            if change.reset
            else layers.changed_leaves(
                layers.shared(parent),
                layers.shared(current),
                layers.shared(updated),
                patch,
                inherit=change.inherit,
            )
        )
        if change.inherit_delivery:
            patch.pop("proactive_delivery", None)
        if change.pin_delivery and len(keys) > 1:
            patch["proactive_delivery"] = updated.proactive_delivery
        # An explicit numeric cap can equal its parent today and still be
        # intended to stay fixed when that parent changes tomorrow.
        for key in change.pin_drawing:
            limit = getattr(updated.rules, key)
            if limit is None or f"rules.{key}" in change.inherit:
                raise Problem("请选择单独设置绘图额度或沿用上级。")
            patch.setdefault("rules", {})[key] = limit
        if previous_pause:
            patch["pause_until"] = previous_pause
        if previous_primary:
            patch["primary"] = previous_primary
        if len(keys) == 1:
            permits = unpack(value(c, "SELECT permits FROM control WHERE id=1"))
            defaults = updated.model_dump(include=set(RoleDefaults.model_fields))
            defaults["creative"] = {
                k: defaults["creative"][k] for k in ("auto_draw", "auto_space")
            }
            permits["role_defaults"] = RoleDefaults.model_validate(defaults).model_dump()
            c.execute("UPDATE control SET permits=? WHERE id=1", (pack(permits),))
            c.execute("UPDATE world_settings SET delivery=?", (updated.proactive_delivery,))
            patch = {
                k: v
                for k, v in patch.items()
                if k not in RoleDefaults.model_fields or k == "creative"
            }
            for key in ("auto_draw", "auto_space"):
                patch.get("creative", {}).pop(key, None)
    if change.primary_settings is not None:
        adm = change.primary_settings
        part = layers.changed_leaves(
            before["primary_parent"],
            before["primary_settings"],
            adm.model_dump(),
            patch.get("primary", {}),
            inherit=[
                p.removeprefix("primary.")
                for p in change.inherit
                if p.startswith("primary.")
            ],
        )
        if part:
            patch["primary"] = part
        else:
            patch.pop("primary", None)
    if change.session:
        if not change.contact or change.session.contact != change.contact:
            raise Conflict("会话已切换，请重新载入。")
    if change.pause is not None:
        if len(keys) == 1:
            raise Problem("请使用全局暂停。")
        if change.pause:
            patch["pause_until"] = change.pause
        else:
            patch.pop("pause_until", None)
        if change.pause > now:
            from ..services import outreach

            for job in rows(
                c,
                """SELECT j.id,j.world_id FROM job j
                       JOIN audience_endpoint d USING(world_id,audience_id)
                       WHERE j.origin='yunjian' AND j.state IN ('ready','waiting','running') AND d.adapter=?
                       AND (?='' OR (d.umo=? AND d.bot_account=? AND d.platform=?))""",
                (
                    t["adapter"],
                    change.contact,
                    t.get("umo", ""),
                    t.get("bot_account", ""),
                    t.get("platform", ""),
                ),
            ):
                outreach.retire_followups(c, now, job["world_id"], job["id"])
    if not (
        change.config
        or change.primary_settings
        or change.session
        or change.reset
        or change.pause is not None
    ):
        raise Problem("请选择要修改的设置。")
    adapter = t.get("adapter", "")
    layers.store(c, keys[-1], patch, adapter, t)
    if change.config is not None or change.reset:
        withdraw(c, newly_denied, t)
        memory_changed = len(keys) <= 2 and (
            ("memory" in current.features) != ("memory" in updated.features)
            or ("memory" in current.denied) != ("memory" in updated.denied)
        )
    if change.session:
        people.edit(c, w, change.session, now)
    if change.auto_plan is not None:
        if len(keys) != 1:
            raise Problem("日程总开关只能从全局设置调整。")
        from ..services import preferences

        preferences.set_plan_default(c, change.auto_plan, now)
    if len(keys) == 1:
        c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
    if adm and adm.inherit_admin and not before["primary_settings"]["inherit_admin"]:
        for r in rows(
            c,
            """SELECT x.world_id,x.contact_id FROM primary_access x
            JOIN contact t ON t.world_id=x.world_id AND t.id=x.contact_id
            JOIN audience_endpoint d ON d.world_id=t.world_id AND d.audience_id=t.audience_id
            WHERE x.is_primary=1 AND x.mode='' AND (?='' OR d.adapter=?)
              AND (?='' OR (d.umo=? AND d.bot_account=?))""",
            (adapter, adapter, change.contact, t.get("umo", ""), t.get("bot_account", "")),
        ):
            people.initialize_primary_relation(c, r["world_id"], r["contact_id"], now)
    refresh(
        c, now, adapter, delivery_changed=delivery_changed, memory_changed=memory_changed
    )
    audit(
        c,
        w or None,
        "admin",
        "policy.change",
        ("global", "adapter", "contact")[len(keys) - 1],
    )
    return snapshot(c, w, epoch, change)
