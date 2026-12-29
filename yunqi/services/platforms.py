"""Explicit per-role opt-in for AstrBot adapter instances."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import Field

from ..domain.core import Conflict, Problem, Row, Target, pack
from ..domain.settings import Form
from ..storage.database import DB, audit, rows, value

if TYPE_CHECKING:
    from ..host.identity import HostIdentity
    from ..runtime import Runtime


class RoleSelection(Form):
    """A complete selection for one binding epoch, including an explicit empty set."""

    world: str = Field(min_length=1, max_length=120)
    epoch: int = Field(ge=1)
    revision: int = Field(ge=0)
    adapter: str = Field(default="", max_length=256)
    enabled: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        max_length=2048
    )


class PlatformSave(Form):
    """Only edited roles are sent. Changes are checked and committed together."""

    roles: list[RoleSelection] = Field(min_length=1, max_length=2048)


def inventory(identity: HostIdentity) -> list[Row]:
    """List configured and running adapter instances without reading conversations."""
    ctx = identity.context
    manager = getattr(ctx, "platform_manager", None)
    configured = getattr(manager, "platforms_config", None)
    if configured is None:
        configured = ctx.get_config().get("platform", [])
    result: dict[str, Row] = {}
    for item in configured or ():
        if not isinstance(item, dict):
            continue
        key = str(item.get("id") or "")
        kind = str(item.get("type") or "")
        if not key or not kind or kind == "webchat":
            continue
        result[key] = {
            "id": key,
            "platform": kind,
            "account": "",
            "online": False,
            "configured": True,
        }
    for inst in getattr(manager, "platform_insts", ()):
        meta = inst.meta()
        if not meta.id or meta.name == "webchat":
            continue
        obj, account = identity.accounts.get(meta.id, (None, ""))
        current = bool(obj is inst and account)
        result[meta.id] = {
            "id": meta.id,
            "platform": meta.name,
            "account": "••" + str(account)[-4:] if current else "",
            "online": current,
            "configured": True,
        }
    return list(result.values())


def enabled(c: DB, w: str, adapter: str | None = None) -> bool:
    """Check a named instance, or any enabled instance for role-wide automation."""
    if adapter is not None:
        return bool(
            value(
                c,
                "SELECT 1 FROM platform_enabled WHERE world_id=? AND adapter=?",
                (w, adapter),
            )
        )
    return bool(value(c, "SELECT 1 FROM platform_enabled WHERE world_id=? LIMIT 1", (w,)))


def snapshot(c: DB, inventory: list[Row]) -> Row:
    """Return one consistent batch of editable scopes and known adapter IDs."""
    catalog = {item["id"]: item for item in inventory}
    roles = rows(
        c,
        """SELECT b.world_id AS world, b.epoch, coalesce(p.revision,0) AS revision,
                  b.bound_adapter AS adapter
        FROM instance_binding b LEFT JOIN platform_scope p USING(world_id)
        WHERE b.state IN ('active','paused') AND b.persona_name!='_chatui_default_'
        AND (b.platform!='webchat' OR b.bound_adapter='')
        ORDER BY b.world_id""",
    )
    selections = {row["world"]: [] for row in roles}
    for item in rows(c, "SELECT world_id,adapter FROM platform_enabled ORDER BY adapter"):
        w, adapter = item["world_id"], item["adapter"]
        if w not in selections:
            continue
        selections[w].append(adapter)
        catalog.setdefault(
            adapter,
            {
                "id": adapter,
                "platform": "",
                "account": "",
                "configured": False,
                "online": False,
            },
        )
    for row in roles:
        row["enabled"] = selections[row["world"]]
    return {"platforms": list(catalog.values()), "roles": roles}


def retire(c: DB, w: str, now: int, *, reason: str = "platform_off") -> None:
    """Close work for disabled or detached routes without deleting contact history."""
    from . import drawing_quota, outreach

    for job in rows(
        c,
        """UPDATE job SET state=CASE WHEN origin='yunjian' THEN 'reconfirm' ELSE 'cancelled' END,
           worker_id=NULL,lease_until=NULL,revision=revision+1
           WHERE world_id=? AND state IN ('ready','waiting','running','prepared')
           AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=job.world_id AND o.job_id=job.id)
           AND NOT EXISTS(SELECT 1 FROM enabled_audience d
                 WHERE d.world_id=job.world_id AND d.audience_id=job.audience_id)
           RETURNING id,origin""",
        (w,),
    ):
        outreach.log(
            c,
            w,
            job["id"],
            "reconfirm" if job["origin"] == "yunjian" else reason,
            now,
        )
        c.execute(
            """UPDATE share_intent SET decision='drop',reason=?,next_at=NULL
                    WHERE world_id=? AND job_id=?""",
            (reason, w, job["id"]),
        )
    c.execute(
        """UPDATE commitment SET state='cancelled',schedule_at=NULL,revision=revision+1
        WHERE world_id=? AND state IN ('active','proposed') AND NOT EXISTS (
          SELECT 1 FROM contact t JOIN enabled_audience d USING(world_id,audience_id)
          WHERE t.world_id=commitment.world_id AND t.id=commitment.contact_id)""",
        (w,),
    )
    active = enabled(c, w)
    if not active:
        c.execute(
            """UPDATE share_intent SET decision='drop',reason='platform_off',next_at=NULL
            WHERE world_id=? AND decision IN ('consider','wait','next_chat')""",
            (w,),
        )
        c.execute("DELETE FROM cycle WHERE world_id=?", (w,))
    # Publishing IDs are opaque target keys. Never infer a login from provider type.
    publishers = {
        Target.from_row(row).key
        for row in rows(
            c,
            """SELECT DISTINCT host_key,platform,adapter,bot_account,persona_key,persona_name
               FROM enabled_audience WHERE world_id=? AND platform='aiocqhttp'""",
            (w,),
        )
    }
    for draft in rows(
        c,
        """SELECT id,state,publisher_key FROM draft
          WHERE world_id=? AND target!='wall' AND state IN ('approved','scheduled','publishing')""",
        (w,),
    ):
        if draft["publisher_key"] in publishers:
            continue
        if draft["state"] == "publishing":
            raise Conflict("空间动态正在发布，请等待发送结果后再关闭该平台。")
        c.execute("DELETE FROM approval WHERE world_id=? AND draft_id=?", (w, draft["id"]))
        c.execute(
            """UPDATE draft SET state='draft',schedule_at=NULL,revision=revision+1
                  WHERE world_id=? AND id=?""",
            (w, draft["id"]),
        )
    account = value(
        c,
        "SELECT json_extract(settings,'$.creative.space_account') FROM world_settings WHERE world_id=?",
        (w,),
    )
    if account not in publishers:
        c.execute(
            """UPDATE space_slot SET state='cancelled' WHERE world_id=?
                  AND state IN ('waiting','running')""",
            (w,),
        )
        c.execute("DELETE FROM space_scan WHERE world_id=?", (w,))
    with drawing_quota.release_cancelled(c, w):
        c.execute(
            """UPDATE background_task SET state='cancelled',reason=?,
                    payload='{}',updated_at=?,revision=revision+1
              WHERE world_id=? AND state IN ('ready','running') AND (
                  (json_extract(payload,'$.auto')=1 AND
                    (NOT ? OR (NOT ? AND (json_extract(payload,'$.slot') IS NOT NULL
                     OR json_extract(payload,'$.cover')=1 OR kind='moment'))))
                  OR (json_extract(payload,'$.request.audience') IS NOT NULL AND NOT EXISTS (
                     SELECT 1 FROM enabled_audience d WHERE d.world_id=background_task.world_id
                     AND d.audience_id=json_extract(background_task.payload,'$.request.audience'))))""",
            (reason, now, w, active, account in publishers),
        )


def save(c: DB, roles: list[RoleSelection], inventory: list[Row], now: int) -> set[str]:
    """Validate every edited role before applying changes in the caller's transaction.

    Args:
        c: Current installation writer.
        roles: Edited roles, never an implicit list of all roles.
        inventory: Snapshot of configured adapters from the host.
        now: UTC transaction time.

    Returns:
        Changed role IDs to pass to applied after commit.
    """
    from ..domain import layers
    from ..jobs.background import cycles
    from . import model_scope, output_settings

    if not roles:
        return set()
    available = {row["id"] for row in inventory if row["configured"]}
    existing = {row["world"]: row for row in snapshot(c, inventory)["roles"]}
    pending = {}
    seen = set()
    for item in roles:
        w = item.world
        current = existing.get(w)
        if w in seen or len(set(item.enabled)) != len(item.enabled):
            raise Problem("请勿重复选择角色或平台实例。")
        seen.add(w)
        if (
            not current
            or current["epoch"] != item.epoch
            or current["revision"] != item.revision
        ):
            raise Conflict("角色或启用平台已变化，请刷新后重试。")
        old, new = set(current["enabled"]), set(item.enabled)
        if current["adapter"] and new - {current["adapter"]}:
            raise Conflict("独立群聊或账号只能启用绑定的平台实例，请刷新后重试。")
        if new - old - available:
            raise Conflict("所选平台实例已不存在，请刷新后重新选择。")
        if old != new:
            pending[w] = old, new
    for w, (old, new) in pending.items():
        if old - new and value(
            c,
            """SELECT 1 FROM outbox o JOIN job j ON j.world_id=o.world_id AND j.id=o.job_id
          JOIN audience_endpoint d ON d.world_id=j.world_id AND d.audience_id=j.audience_id
          WHERE o.world_id=? AND o.phase='intent' AND d.adapter IN (SELECT value FROM json_each(?)) LIMIT 1""",
            (w, pack(sorted(old - new))),
        ):
            raise Conflict("该平台有消息正在提交，请等发送结果确定后再关闭。")
        c.execute(
            """INSERT INTO platform_scope VALUES(?,1)
                   ON CONFLICT(world_id) DO UPDATE SET revision=revision+1""",
            (w,),
        )
        c.executemany(
            "DELETE FROM platform_enabled WHERE world_id=? AND adapter=?",
            ((w, key) for key in old - new),
        )
        if old - new:
            c.execute(
                "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
                (w,),
            )
            retire(c, w, now)
        c.executemany(
            "INSERT INTO platform_enabled VALUES(?,?)", ((w, key) for key in new - old)
        )
        if added := new - old:
            layers.bind_pending(c, w, added)
            model_scope.bind_pending(c, w, min(added))
            output_settings.migrate(c)
        if (
            new
            and value(c, "SELECT state FROM binding_head WHERE world_id=?", (w,))
            == "active"
        ):
            cycles(c, w, now)
        audit(c, w, "admin", "platforms.save", enabled=len(new), disabled=len(old - new))
    return set(pending)


async def applied(rt: Runtime, changed: set[str], *, global_update: bool = False) -> None:
    """Refresh shared runtime state only once after the entire write has committed."""
    if changed:
        rt._routing_generation += 1
    if global_update:
        await rt.invalidate()
    elif changed:
        await rt.invalidate(changed)
    if not changed:
        return
    if rt.work.active:
        candidates = pack(list(rt.work.active))
        retired = await rt.db.read(
            lambda c: {
                item["id"]
                for item in rows(
                    c,
                    """SELECT id FROM background_task WHERE reason IN ('platform_off','binding_changed') AND state='cancelled'
                AND id IN (SELECT value FROM json_each(?))""",
                    (candidates,),
                )
            }
        )
        for key, task in list(rt.work.active.items()):
            if key in retired:
                task.cancel()
    await rt.memory.maintain()
