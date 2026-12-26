"""Synchronous dashboard transactions. Every world mutation checks the binding inside the write."""

from __future__ import annotations

from typing import Any

from ..adapters.providers import SLOTS
from ..domain import presets
from ..domain.core import Conflict, Problem, Row, Target, digest, pack, unpack
from ..domain.policy import access, settings
from ..domain.settings import RoleDefaults, Rules
from ..jobs import background
from ..services import (
    bindings,
    book,
    learning,
    life,
    mapping,
    media,
    outreach,
    people,
    preferences,
    primary,
    usage,
)
from ..storage.database import DB, audit, changed, need, rows, value
from . import forms as f
from . import views


def configure(
    c: DB, w: str, p: f.Config, now: int, *, inherited_delivery: bool | None = None
) -> Row:
    """Persist a complete versioned configuration snapshot under optimistic concurrency."""
    previous, cfg = settings(c, w)
    if p.revision != previous["revision"]:
        raise Conflict()
    global_update = inherited_delivery is not None
    override = cfg.delivery_override
    if "delivery_override" not in unpack(previous["settings"]) and (
        bool(previous["delivery"]) != cfg.proactive_delivery
        or value(
            c,
            "SELECT 1 FROM audit WHERE world_id=? AND action='settings.change' AND json_extract(details,'$.delivery')=1 LIMIT 1",
            (w,),
        )
    ):
        override = bool(previous["delivery"])
    if p.delivery_inherit:
        if p.delivery is not None:
            raise Problem("请选择继承全局设置或单独设置主动消息。")
        override = None
        inherited_delivery = RoleDefaults.model_validate(
            unpack(need(c, "SELECT permits FROM control WHERE id=1")["permits"]).get(
                "role_defaults", {}
            )
        ).proactive_delivery
    elif p.delivery is not None:
        override = p.delivery
    delivery = bool(previous["delivery"])
    if p.delivery is not None:
        delivery = p.delivery
    elif inherited_delivery is not None and override is None:
        delivery = inherited_delivery
    if (
        delivery
        and not previous["delivery"]
        and not p.confirm
        and inherited_delivery is None
    ):
        raise Problem("请先确认开启主动消息。")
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
        if not global_update:
            p.config.creative_overrides = dict(cfg.creative_overrides)
            for key in ("auto_draw", "auto_space"):
                if getattr(p.config.creative, key) != getattr(cfg.creative, key):
                    p.config.creative_overrides[key] = getattr(p.config.creative, key)
            if ("public_wall" in p.config.features) != ("public_wall" in cfg.features):
                p.config.creative_overrides["public_wall"] = (
                    "public_wall" in p.config.features
                )
        p.config.delivery_override = override
        p.config.proactive_delivery = delivery
        if (
            ("public_wall" in cfg.features) != ("public_wall" in p.config.features)
            or cfg.creative.space_account != p.config.creative.space_account
            or cfg.creative.space_reply_mode != p.config.creative.space_reply_mode
        ):
            c.execute("DELETE FROM space_scan WHERE world_id=?", (w,))
        presets.normalize(p.config, cfg)
        cfg = p.config
        if any(slot not in SLOTS for slot in cfg.models):
            raise Problem("请按服务商能力选择模型。")
        if {"learn", "record", "reference"} & set(cfg.denied):
            c.execute(
                "DELETE FROM phrase WHERE world_id=? AND id IN (SELECT phrase_id FROM evidence_link WHERE world_id=?)",
                (w, w),
            )
        if {"record", "reference"} & set(cfg.denied):
            c.execute("DELETE FROM proposal WHERE world_id=?", (w,))
        else:
            if "relation" in cfg.denied:
                c.execute("DELETE FROM proposal WHERE world_id=? AND kind='relation'", (w,))
            if "analysis" not in cfg.features or "analysis" in cfg.denied:
                c.execute(
                    "DELETE FROM proposal WHERE world_id=? AND json_type(body,'$.project_idea') IS NULL",
                    (w,),
                )
    else:
        before = cfg.model_copy(deep=True)
        cfg.delivery_override = override
        cfg.proactive_delivery = delivery
        if cfg.proactive_delivery != before.proactive_delivery:
            presets.normalize(cfg, before)
    follow = p.follow if p.follow is not None else previous["follow_rename"]
    pause = p.pause if p.pause is not None else previous["pause_until"]
    info = pack(cfg.model_dump())
    changed(
        c.execute(
            "UPDATE world SET revision=revision+1,timezone=? WHERE id=? AND revision=?",
            (cfg.timezone, w, p.revision),
        )
    )
    c.execute(
        """UPDATE world_settings SET settings=?,delivery=?,follow_rename=?,pause_until=?,security_version=security_version+1
             WHERE world_id=?""",
        (info, delivery, follow, pause, w),
    )
    c.execute(
        "INSERT INTO config_version VALUES(?,'world',?,1,?,?)",
        (w, p.revision + 1, info, now),
    )
    if bool(delivery) != bool(previous["delivery"]):
        # Retire dormant work from earlier installations before enabling the next cycle.
        outreach.stop_delivery(c, w, now)
        if delivery:
            outreach.rituals(c, now, resume_world=w)
    elif delivery:
        c.execute(
            """UPDATE job SET next_at=min(?,expires_at-1),state='ready',revision=revision+1,lease_until=NULL,worker_id=NULL
                  WHERE world_id=? AND state IN ('ready','waiting','running')""",
            (now, w),
        )
    if "public_wall" not in cfg.features or "publish" in cfg.denied:
        c.execute(
            "UPDATE draft SET state='draft',revision=revision+1 WHERE world_id=? AND target!='wall' AND state='scheduled'",
            (w,),
        )
    if delivery and f.revokes_followups(p, now):
        outreach.retire_followups(c, now, w)
    if p.config:
        background.cycles(c, w, now)
    audit(c, w, "admin", "settings.change", delivery=int(delivery), pause=int(pause > now))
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
        diffs = [
            {"key": key, "before": overrides.get(key), "after": val}
            for key, val in patch.items()
            if overrides.get(key) != val
        ]
        for key, perm in p.permissions.items():
            current_mode = current.local.get(key, {}).get("effect", "inherit")
            if current_mode != perm.effect or perm.expires_at:
                diffs.append(
                    {
                        "key": key,
                        "before": current_mode,
                        "after": perm.effect,
                        "restriction": current.effects[key]["source"]
                        if current.effects[key]["hard"]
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
                    rules=Rules.model_validate({**overrides, **patch}),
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
            permits["deny"] = p.denied
        if p.auto_plan is not None:
            preferences.set_plan_default(c, p.auto_plan, now)
        if p.role_defaults is not None:
            new = p.role_defaults
            old = RoleDefaults.model_validate(permits.get("role_defaults", {}))
            presets.normalize(new, old)
            permits["role_defaults"] = new.model_dump()
            for item in rows(c, "SELECT world_id FROM binding_head WHERE state='active'"):
                role = item["world_id"]
                saved, existing = settings(c, role)
                updated = presets.inherit(existing, old, new)
                if updated != existing or old.proactive_delivery != new.proactive_delivery:
                    configure(
                        c,
                        role,
                        f.Config(revision=saved["revision"], config=updated),
                        now,
                        inherited_delivery=new.proactive_delivery,
                    )
        limits = pack(permits)
        if {"learn", "record", "reference"} & set(p.denied or []):
            c.execute(
                "DELETE FROM phrase WHERE EXISTS(SELECT 1 FROM evidence_link e WHERE e.world_id=phrase.world_id AND e.phrase_id=phrase.id)"
            )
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
        if f.revokes_followups(p, now):
            outreach.retire_followups(c, now)
        audit(c, None, "admin", "global.change", paused=int(pause > now))
        return {"revision": p.revision + 1, "pause": pause}
    if op == "windows":
        return views.compare_windows(c, w, p.id, now)
    if op == "today":
        return views.today(c, w, now)
    if op == "jobs":
        return views.jobs(c, w, p)
    if op == "outreach_sessions":
        return views.outreach_sessions(c, w, p)
    if op == "initiative_status":
        return views.initiative_status(c, w, now)
    if op == "job":
        return views.job(c, w, p.id, now, available=available)
    if op == "arrange":
        return {"id": outreach.arrange(c, w, p, now)}
    if op == "job_change":
        outreach.change(
            c, w, p.id, p.revision, p.action, now, start=p.start, end=p.end, asset=p.asset
        )
        return {"id": p.id}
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
        s, cfg = settings(c, w)
        enabled = bool(verified and p.confirm and "public_wall" in cfg.features)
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
    if op == "prompts":
        return {
            "slots": [
                {"id": k, "name": title, "background": k in prompts.templates}
                for k, title in prompts.titles.items()
            ],
        }
    if op == "prompt":
        return prompts.preview(c, w, p.slot, p.scope)
    if op == "prompt_reset":
        prompts.reset(c, w, p.scope, p.guard, now)
        return {}
    if op == "prompt_save":
        return prompts.save(c, w, p.scope, p.slot, p.revision, p.draft or "", now)
    if op == "quotas":
        return {"items": usage.quotas(c, w, now)}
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
