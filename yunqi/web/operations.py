"""Synchronous dashboard transactions. Every world mutation checks the binding inside the write."""

from __future__ import annotations

from typing import Any

from ..domain import layers, presets
from ..domain.core import Conflict, Problem, Row, Target, digest, pack, unpack
from ..domain.policy import access, settings
from ..domain.settings import RoleDefaults, Rules, WorldConfig
from ..jobs import background
from ..services import (
    bindings,
    book,
    creative,
    learning,
    life,
    mapping,
    media,
    model_scope,
    outreach,
    people,
    platforms,
    preferences,
    primary,
    usage,
)
from ..storage.database import DB, audit, changed, need, rows, value
from . import forms as f
from . import persona_import, policy_editor, views


def configure(c: DB, w: str, p: f.Config, now: int) -> Row:
    """Save role-owned content. Route older single-instance editors to their platform."""
    previous, cfg = settings(c, w)
    if p.revision != previous["revision"]:
        raise Conflict()
    if p.delivery_inherit and p.delivery is not None:
        raise Problem("请选择沿用全局设置或单独设置主动消息。")
    if p.config is not None:
        previous_refs = {
            cfg.self_reference,
            *(ref for p in cfg.scene_presets for ref in p.references),
        } - {""}
        requested_refs = {
            p.config.self_reference,
            *(ref for preset in p.config.scene_presets for ref in preset.references),
        } - {""}
        for ident in requested_refs - previous_refs:
            if not media.self_reference_asset(c, w, ident):
                raise Problem("请选择当前角色允许用作绘图参考的作品。", 403)
        if (p.config.models and p.config.models != cfg.models) or (
            p.config.model_policy and p.config.model_policy != cfg.model_policy
        ):
            raise Problem("请在模型与用量中按平台或会话设置模型。")
        if cfg.creative.space_account != p.config.creative.space_account:
            c.execute("DELETE FROM space_scan WHERE world_id=?", (w,))
    proposed = p.config or cfg.model_copy(deep=True)
    if (
        p.pause is not None
        or not p.profile_only
        and (
            p.delivery is not None
            or p.delivery_inherit
            or layers.shared(proposed) != layers.shared(cfg)
        )
    ):
        endpoint = previous.get("adapter", "")
        if not endpoint:
            raise Problem("请选择全局、平台或会话后再修改互动设置。")
        snap = policy_editor.snapshot(c, w, 0, policy_editor.Scope(endpoint=endpoint))
        if p.delivery_inherit:
            proposed.proactive_delivery = snap["parent"]["proactive_delivery"]
        elif p.delivery is not None:
            proposed.proactive_delivery = p.delivery
        policy_editor.save(
            c,
            w,
            0,
            policy_editor.Change(
                endpoint=endpoint,
                revision=snap["revision"],
                config=proposed,
                confirm=p.confirm,
                pause=p.pause,
                pin_delivery=p.delivery is not None,
                inherit_delivery=p.delivery_inherit,
            ),
            now,
        )
    cfg = proposed
    follow = p.follow if p.follow is not None else previous["follow_rename"]
    pause = p.pause if p.pause is not None else previous["pause_until"]
    info = pack(layers.profile(cfg))
    changed(
        c.execute(
            "UPDATE world SET revision=revision+1,timezone=? WHERE id=? AND revision=?",
            (cfg.timezone, w, p.revision),
        )
    )
    c.execute(
        """UPDATE world_settings SET settings=?,follow_rename=?,security_version=security_version+1
             WHERE world_id=?""",
        (info, follow, w),
    )
    c.execute(
        "INSERT INTO config_version VALUES(?,'world',?,1,?,?)",
        (w, p.revision + 1, info, now),
    )
    if value(c, "SELECT 1 FROM dispatch_enabled WHERE world_id=?", (w,)):
        c.execute(
            """UPDATE job SET next_at=min(?,expires_at-1),state='ready',revision=revision+1,lease_until=NULL,worker_id=NULL
                  WHERE world_id=? AND state IN ('ready','waiting','running')""",
            (now, w),
        )
    if p.config:
        for scheduled in rows(
            c,
            "SELECT * FROM draft WHERE world_id=? AND target!='wall' AND state='scheduled'",
            (w,),
        ):
            try:
                creative.permitted_space(c, w, scheduled, now)
            except Problem:
                c.execute(
                    "UPDATE draft SET state='draft',revision=revision+1 WHERE world_id=? AND id=? AND state='scheduled'",
                    (w, scheduled["id"]),
                )
    if p.config:
        background.cycles(c, w, now)
    audit(
        c,
        w,
        "admin",
        "settings.change",
        delivery=int(cfg.proactive_delivery),
        pause=int(pause > now),
    )
    return views.world(c, w)


def _bulk(c: DB, w: str, p: f.Bulk, now: int) -> Row:
    if len({x.id for x in p.targets}) != len(p.targets) or (
        not p.rules and not p.permissions
    ):
        raise Problem("请指定不重复的对象及需要调整的项目。")
    changes = []
    edits = []
    patch = p.rules.model_dump(exclude_unset=True) if p.rules else {}
    for row in p.targets:
        current = access(c, w, row.id, now)
        info = current.contact
        if info["revision"] != row.revision:
            raise Conflict()
        overrides = unpack(info["overrides"])
        if overrides.get("expires_at") and overrides["expires_at"] <= now:
            # Only the edited values should become active again.
            overrides = {}
        before_expiry = overrides.get("expires_at")
        diffs = [
            {
                "key": key,
                "before": overrides.get(key),
                "after": val,
                "before_expires_at": before_expiry if key in overrides else None,
                "after_expires_at": patch.get("expires_at", before_expiry),
            }
            for key, val in patch.items()
            if overrides.get(key) != val
        ]
        rules_changed = bool(diffs)
        for key, perm in p.permissions.items():
            local = current.local.get(key, {})
            current_mode = local.get("effect", "inherit")
            expiry = perm.expires_at if perm.effect != "inherit" else None
            if current_mode != perm.effect or local.get("expires_at") != expiry:
                effect = current.effects[key]
                diffs.append(
                    {
                        "key": key,
                        "before": current_mode,
                        "after": perm.effect,
                        "before_expires_at": local.get("expires_at"),
                        "after_expires_at": expiry,
                        "restriction": effect["source"]
                        if effect["hard"] and not effect.get("local")
                        else "",
                    }
                )
        changes.append(
            {
                "contact": row.id,
                "label": people.display(info),
                "revision": row.revision,
                "changes": diffs,
            }
        )
        if diffs:
            edits.append(
                people.Edit(
                    contact=row.id,
                    revision=row.revision,
                    rules=Rules.model_validate({**overrides, **patch})
                    if rules_changed
                    else None,
                    # The displayed per-kind limits include inherited values.
                    # Preserve the sparse map when adjusting an unrelated rule.
                    kind_pins=list(current.settings["session_rules"]["per_kind"])
                    if rules_changed
                    and "per_kind" not in patch
                    and "per_kind" in overrides
                    and "per_kind" in current.settings.get("session_rules", {})
                    else None,
                    permissions=p.permissions,
                )
            )
    stamp = digest(
        w, changes, p.model_dump(exclude={"stamp"}), settings(c, w)[0]["security_version"]
    )
    if p.stamp:
        if p.stamp != stamp:
            raise Conflict()
        for edit in edits:
            people.edit(c, w, edit, now)
        audit(c, w, "admin", "bulk", count=len(edits))
    return {"items": changes, "stamp": stamp, "applied": len(edits) if p.stamp else 0}


def finish_setup(c: DB, patch: f.FinishSetup, inventory: list[Row], now: int) -> set[str]:
    """Check each draft against its original scope before applying inherited defaults."""
    if value(c, "SELECT revision FROM control WHERE id=1") != patch.global_revision:
        raise Conflict("全局设置已变更，请重新载入配置向导。")
    seen = set()
    for profile in patch.profiles:
        w = profile.world
        if w in seen:
            raise Problem("同一角色只能提交一份档案。")
        seen.add(w)
        bindings.binding(c, w, profile.epoch)
        before, current = settings(c, w)
        if before["revision"] != profile.revision:
            raise Conflict("角色档案已变更，请重新载入配置向导。")
        if profile.books:
            imported = persona_import.save_books(c, w, profile.epoch, profile.books)
            if imported["skipped"]:
                raise Conflict("世界书中有重名或重复内容，请检查本次选中的条目。")
        fields = profile.fields.model_dump(exclude_unset=True)
        updated = WorldConfig.model_validate({**current.model_dump(), **fields})
        if current != updated:
            configure(
                c,
                w,
                f.Config(revision=profile.revision, config=updated, profile_only=True),
                now,
            )
    if patch.role_defaults is not None:
        execute(
            c,
            "global_save",
            "",
            0,
            f.Global(revision=patch.global_revision, role_defaults=patch.role_defaults),
            now,
            prompts=None,
        )
    if patch.primary_settings is not None or patch.interactions is not None:
        source = policy_editor.snapshot(c, "", 0, policy_editor.Scope())
        config = None
        if patch.interactions:
            config = WorldConfig.model_validate(
                {**source["config"], **patch.interactions.model_dump(exclude_unset=True)}
            )
        policy_editor.save(
            c,
            "",
            0,
            policy_editor.Change(
                revision=source["revision"],
                config=config,
                primary_settings=patch.primary_settings,
            ),
            now,
        )
    changed_roles = platforms.save(c, patch.platforms, inventory, now)
    scopes = set()
    available = {item["id"] for item in inventory}
    for budget in patch.budgets:
        if (budget.dimension, budget.period, budget.metric) != ("global", "day", "total"):
            raise Problem("向导只调整对应范围的每日总额。")
        if budget.level == "contact":
            bindings.binding(c, budget.world, budget.epoch)
        elif budget.level == "adapter" and budget.endpoint not in available:
            raise Conflict("平台列表已变化，请刷新后重试。")
        key = budget.keys(c, budget.world)[-1]
        if key in scopes:
            raise Problem("同一范围只能提交一次每日总额。")
        scopes.add(key)
        existing = rows(
            c,
            """SELECT id FROM quota_rule WHERE scope=? AND dimension='global'
                         AND period='day' AND metric='total'""",
            (key,),
        )
        if [r["id"] for r in existing] != ([budget.id] if budget.id else []):
            raise Conflict("每日总额已变化，请重新载入。")
        usage.save_quota(c, budget.world, budget, now)
    return changed_roles


def execute(
    c: DB,
    op: str,
    w: str,
    epoch: int,
    p: Any,
    now: int,
    *,
    prompts: Any,
    target: Target | None = None,
    timezone: str = "Asia/Shanghai",
    available: bool = True,
    verified: bool = False,
) -> Row:
    """Process a verified dashboard action with a consistent local snapshot."""
    b = None
    if op not in f.GLOBAL:
        if not epoch and op in ("binding", "impact", "transfer"):
            need(
                c,
                "SELECT id FROM world WHERE id=? AND NOT EXISTS(SELECT 1 FROM binding_head WHERE world_id=?)",
                (w, w),
            )
        else:
            b = bindings.binding(c, w, epoch, editable=op not in f.OFFLINE)
    if op == "bootstrap":
        control = need(c, "SELECT paused_until,revision,permits FROM control WHERE id=1")
        return {
            "worlds": bindings.catalog(c),
            "now": now,
            "global_pause": control["paused_until"],
            "denied": unpack(control["permits"]).get("deny", []),
            "global_revision": control["revision"],
        }
    if op == "bind":
        if target.platform == bindings.PERSONA:
            raise Problem("独立范围需要选择实际平台与会话。", 409)
        return {"id": bindings.create(c, target, p.group, timezone, now)}
    if op == "binding":
        changes = rows(
            c,
            """SELECT epoch,reason,platform,adapter,persona_name,changed_at FROM binding_revision
            WHERE world_id=? AND platform!='webchat' ORDER BY epoch DESC LIMIT 30""",
            (w,),
        )
        return {
            "changes": changes,
            "migration": mapping.listing(c, w),
            "target": Target.from_row(b).key if b else "",
            "profile": bool(b and b["platform"] == bindings.PERSONA),
            "group": b["group_key"] if b else "",
            "follow": bool(settings(c, w)[0]["follow_rename"]),
        }
    if op == "impact":
        return bindings.preview(c, w, target, epoch, p.group)
    if op == "transfer":
        return {
            "id": bindings.stage(c, w, target, epoch, p.group, p.selection, p.stamp, now)
        }
    if op == "activate":
        bindings.activate(c, w, epoch, target, now)
        return {"id": w}
    if op == "follow_rename":
        if (
            not verified
            or not b
            or b["state"] == "retired"
            or b["group_key"] != p.group
            or Target.from_row(b).identity != target.identity
        ):
            raise Problem("没有可核实的唯一改名证据，请改用重新绑定。", 409)
        bindings.rename(c, b, target, now)
        return {"id": w}
    if op == "rollback":
        return {"id": bindings.restore(c, w, epoch, now)}
    if op == "mapping":
        return {"code": mapping.propose(c, w, p.source, p.target, now)}
    if op == "mapping_remove":
        changed(
            c.execute(
                """DELETE FROM mapping WHERE code=? AND revision=? AND applied=0 AND transfer_id IN
            (SELECT id FROM transfer WHERE target=? AND status='staged')""",
                (p.id, p.revision, w),
            )
        )
        return {}
    if op in ("people", "mapping_people"):
        if op == "mapping_people":
            require = need(
                c, "SELECT source FROM transfer WHERE target=? AND status='staged'", (w,)
            )
            w = require["source"]
        return people.list_people(
            c, w, p.q, p.kind, p.after, p.group, p.limit, p.modified, p.adapter, p.contact
        )
    if op == "person":
        return people.detail(c, w, p.id, now)
    if op == "primary":
        return primary.roster(c, w, p)
    if op == "primary_save":
        return primary.change(c, w, p)
    if op == "person_save":
        return people.edit(c, w, p, now)
    if op == "person_change":
        ctx = access(c, w, p.id, now)
        if ctx.contact["revision"] != p.revision or p.action not in (
            "pause",
            "resume",
            "busy",
            "free",
        ):
            raise Conflict()
        until = p.end if p.action not in ("resume", "free") else 0
        if p.action not in ("resume", "free") and until <= now:
            raise Problem("请设置未来的恢复时间。")
        attr = "busy_until" if p.action in ("busy", "free") else "mute_until"
        c.execute(
            f"UPDATE contact SET {attr}=? WHERE world_id=? AND id=?", (until, w, p.id)
        )
        people.invalidate(c, w, p.id, now)
        audit(c, w, "admin", "contact." + p.action, p.id)
        return people.detail(c, w, p.id, now)
    if op == "person_undo":
        return people.undo(c, w, p.id, p.revision, now)
    if op == "forget":
        people.erase(c, w, p.id, p.revision, now, actor="admin")
        return {}
    if op == "bulk":
        return _bulk(c, w, p, now)
    if op == "platform_policy":
        return policy_editor.snapshot(c, w, epoch, p)
    if op == "platform_policy_save":
        return policy_editor.save(c, w, epoch, p, now)
    if op == "world":
        return views.world(c, w)
    if op == "world_save":
        return configure(c, w, p, now)
    if op == "global_save":
        g = need(c, "SELECT * FROM control WHERE id=1")
        pause = g["paused_until"] if p.pause is None else p.pause
        if p.revision != g["revision"]:
            raise Conflict()
        permits = unpack(g["permits"])
        if p.denied is not None:
            policy_editor.withdraw(c, set(p.denied) - set(permits.get("deny", [])), {})
            permits["deny"] = p.denied
        if p.auto_plan is not None:
            preferences.set_plan_default(c, p.auto_plan, now)
        if p.role_defaults is not None:
            new = p.role_defaults
            old = RoleDefaults.model_validate(permits.get("role_defaults", {}))
            presets.normalize(new, old)
            permits["role_defaults"] = new.model_dump()
            c.execute("UPDATE world_settings SET delivery=?", (new.proactive_delivery,))
        limits = pack(permits)
        changed(
            c.execute(
                "UPDATE control SET revision=revision+1,paused_until=?,permits=? WHERE id=1 AND revision=?",
                (pause, limits, p.revision),
            )
        )
        c.execute(
            """UPDATE job SET state='ready',revision=revision+1,worker_id=NULL,lease_until=NULL,next_at=min(?,expires_at-1)
               WHERE state IN ('running','ready','waiting')""",
            (now,),
        )
        if p.role_defaults is not None:
            policy_editor.refresh(
                c,
                now,
                delivery_changed=old.proactive_delivery != new.proactive_delivery,
                memory_changed=("memory" in old.features) != ("memory" in new.features),
            )
        if f.revokes_followups(p, now):
            outreach.retire_followups(c, now)
        audit(c, None, "admin", "global.change", paused=int(pause > now))
        return {"revision": p.revision + 1, "pause": pause}
    if op == "windows":
        return views.compare_windows(c, w, p.id, now)
    if op == "today":
        return views.today(c, w, now)
    if op == "jobs":
        return views.jobs(c, w, p, now=now)
    if op == "outreach_sessions":
        return views.outreach_sessions(c, w, p)
    if op == "initiative_status":
        return views.initiative_status(c, w, now)
    if op == "job":
        return views.job(c, w, p.id, now, available=available)
    if op == "arrange":
        jid = outreach.arrange(c, w, p, now)
        return {"id": jid, "pending": views.pending_count(c, w)}
    if op == "job_change":
        outreach.change(
            c,
            w,
            p.id,
            p.revision,
            p.action,
            now,
            start=p.start,
            end=p.end,
            asset=p.asset,
            kind=p.kind,
            topic=p.topic,
            approved_text=p.approved_text,
            confirm=p.confirm,
        )
        return {"id": p.id, "pending": views.pending_count(c, w)}
    if op == "decisions":
        return views.decisions(c, w, p)
    if op == "observation_feedback":
        record = need(
            c, "SELECT contact_id,at FROM observation WHERE world_id=? AND id=?", (w, p.id)
        )
        group = access(c, w, record["contact_id"], now)
        if (
            group.contact["kind"] != "group"
            or group.contact["person_id"]
            or record["at"] < now - 7 * 86400
        ):
            raise Conflict("仅能标注近七天内的本群观察。")
        group.require("observe")
        group.require("record")
        changed(
            c.execute(
                "UPDATE observation SET feedback=? WHERE world_id=? AND id=? AND feedback IS ?",
                (p.feedback, w, p.id, p.previous),
            )
        )
        audit(c, w, "admin", "air.feedback", p.id)
        return {"feedback": p.feedback}
    if op == "calendar":
        return life.timeline(c, w, p.start, p.end, 60, p.after)
    if op in views.COLLECTIONS:
        return views.library(c, w, op, p)
    if op == "event_save":
        return {"id": life.event(c, w, p, now)}
    if op == "project_save":
        return {"id": life.project(c, w, p, now)}
    if op == "note_save":
        return {"id": life.note(c, w, p)}
    if op == "phrase_review":
        return learning.review(c, w, p, now)
    if op == "phrase_save":
        ident = learning.save(c, w, p, now)
        audit(c, w, "admin", "phrase.edit" if p.id else "phrase.create", ident)
        return {"id": ident}
    if op == "book_save":
        return {"id": book.save(c, w, p)}
    if op == "book_enable":
        result = book.set_enabled(c, w, p.id, p.revision, p.enabled)
        audit(c, w, "admin", "book.enable" if p.enabled else "book.disable", p.id)
        return result
    if op == "book_export":
        return book.export_json(c, w, p.q, p.group, p.ids)
    if op == "book_import":
        data = book.import_preview(p.data)
        for item in data["items"]:
            book.validate(c, w, book.Book.model_validate(item))
        stamp = digest(data, w, settings(c, w)[0]["security_version"])
        if p.stamp:
            if stamp != p.stamp:
                raise Conflict()
            for r in data["items"]:
                book.save(c, w, book.Book.model_validate(r))
            audit(c, w, "admin", "book.import", count=len(data["items"]))
        return {**data, "stamp": stamp}
    if op in ("book_remove", "batch_remove"):
        collection = "books" if op == "book_remove" else p.collection
        if len({item.id for item in p.items}) != len(p.items):
            raise Problem(
                "请选择不重复的世界书条目。"
                if collection == "books"
                else "请选择不重复的记录。"
            )
        for item in p.items:
            if collection == "works":
                a = media.asset(c, w, item.id, now)
                if a["revision"] != item.revision:
                    raise Conflict()
                detail = unpack(a["detail"])
                media.save_asset(
                    c,
                    w,
                    media.Asset(
                        id=item.id,
                        revision=item.revision,
                        title=a["title"],
                        event=a["event_id"] or "",
                        contact=a["contact_id"] or "",
                        visibility="removed",
                        description=detail.get("description", ""),
                        favorite=bool(detail.get("favorite")),
                        reference=False,
                    ),
                    now,
                )
            elif collection == "moments":
                media.remove_moment(c, w, item.id, item.revision, now)
            else:
                table = views.COLLECTIONS[collection][0]
                changed(
                    c.execute(
                        f"DELETE FROM {table} WHERE world_id=? AND id=? AND revision=?",
                        (w, item.id, item.revision),
                    )
                )
        c.execute(
            "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
            (w,),
        )
        audit(
            c,
            w,
            "admin",
            ("book" if collection == "books" else collection) + ".batch_delete",
            count=len(p.items),
        )
        return {"removed": len(p.items)}
    if op == "remove":
        if not p.confirm:
            raise Problem("请先确认删除。")
        table = views.COLLECTIONS[p.collection][0]
        changed(
            c.execute(
                f"DELETE FROM {table} WHERE world_id=? AND id=? AND revision=?",
                (w, p.id, p.revision),
            )
        )
        c.execute(
            "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
            (w,),
        )
        audit(c, w, "admin", p.collection + ".delete", p.id)
        return {}
    if op == "asset_save":
        return {"id": media.save_asset(c, w, p, now)}
    if op == "moment_save":
        return {"id": media.draft(c, w, p, now)}
    if op == "moment_change":
        enabled = bool(verified and p.confirm)
        media.change_moment(c, w, epoch, p.id, p.revision, p.action, now, enabled=enabled)
        return {}
    if op == "scene":
        info = media.scene(c, w, p, now)
        info["stamp"] = digest(info)
        info["reference_count"] = len(info.pop("references")) - int(bool(p.mask))
        info["self_reference"] = bool(info["self_reference"])
        info.pop("locked")
        return info
    if op == "enqueue":
        return {"id": background.enqueue(c, w, epoch, p, now)}
    if op == "task_cancel":
        background.cancel(c, w, p.id, p.revision, now)
        return {}
    if isinstance(p, f.ModelScope) and p.level == "contact":
        bindings.binding(c, w, epoch)
    if op == "model_scope":
        return model_scope.snapshot(c, w, p)
    if op == "model_scope_save":
        return model_scope.save(c, w, p)
    if op == "prompts":
        return {
            "slots": [
                {"id": k, "name": title, "background": k in prompts.templates}
                for k, title in prompts.titles.items()
            ],
        }
    if op == "prompt":
        return prompts.preview(c, w, p.slot, p.keys(c, w))
    if op == "prompt_reset":
        prompts.reset(c, w, p.keys(c, w), p.guard, now)
        return {}
    if op == "prompt_save":
        return prompts.save(c, w, p.keys(c, w), p.slot, p.revision, p.draft or "", now)
    if op == "quotas":
        key = p.keys(c, w)[-1]
        return {
            "items": usage.quotas(c, w, now, p),
            "key": key,
            "person": p.level == "contact"
            and bool(model_scope.ledger_keys(c, w, p.contact)["person_scope"]),
        }
    if op in ("quota_save", "quota_remove"):
        return {"id": usage.save_quota(c, w, p, now, remove=op == "quota_remove")}
    if op == "usage":
        result = usage.report(
            c, w, p.start, p.end, p.filters.model_dump(), after=p.after, limit=p.limit
        )
        if not p.after:
            result["quotas"] = usage.quotas(c, w, now)
        return result
    if op == "reconcile":
        row = need(
            c,
            "SELECT * FROM usage_request WHERE id=? AND world_id=? AND state='unknown'",
            (p.id, w),
        )
        if p.cached is not None and p.cached > p.input:
            raise Problem("缓存数量不能超过输入。")
        actual = usage.Usage(
            p.input,
            p.output,
            p.cached,
            "reported" if p.cached is not None else "unknown",
            units=row["units"],
        )
        usage.settle(
            c,
            p.id,
            None if p.release else actual,
            row["latency"] or 0,
            row["error"] or "",
            reconcile=True,
            release=p.release,
        )
        return {}
    raise Problem("该操作不可用。", 404)
