"""Host-facing orchestration for authenticated dashboard requests."""

from __future__ import annotations

import asyncio
import base64
import sqlite3

from astrbot import __version__ as HOST_VERSION
from astrbot.api import logger
from astrbot.api.message_components import Plain

from .. import VERSION
from ..domain import segments
from ..domain.core import Conflict, Problem, Row, Target, clock, digest, uid
from ..domain.policy import access, calendar_window, settings
from ..domain.regions import cities
from ..domain.settings import WorldConfig
from ..runtime import Runtime
from ..services import (
    bindings,
    media,
    model_scope,
    platforms,
    preferences,
    usage,
)
from ..services.semantic_output import SemanticOutput
from ..storage.database import DB, one, rows, value
from . import delivery, discovery, operations, persona_import, policy_editor
from . import forms as f

INVALIDATE = {
    "primary_save",
    "world_save",
    "platform_policy_save",
    "global_save",
    "person_save",
    "person_change",
    "bulk",
    "person_undo",
    "forget",
    "book_save",
    "book_enable",
    "book_import",
    "book_remove",
    "batch_remove",
    "remove",
    "prompt_save",
    "model_scope_save",
    "prompt_reset",
    "binding",
    "quota_save",
    "quota_remove",
}


async def diagnostics(rt: Runtime) -> Row:
    """Expose versions, bounded queues and audit actions without message or account material."""

    def data(c: DB):
        return {
            "schema": value(c, "SELECT max(version) FROM schema_migration"),
            "journal": value(c, "PRAGMA journal_mode"),
            "sqlite": sqlite3.sqlite_version,
            "recent": rows(
                c, "SELECT actor,action,at FROM audit ORDER BY id DESC LIMIT 20"
            ),
            "pending": value(
                c, "SELECT count(*) FROM job WHERE state IN ('ready','running','waiting')"
            ),
            "unknown": value(c, "SELECT count(*) FROM outbox WHERE phase='unknown'"),
        }

    def snapshots():
        directory = rt.root / "backups"
        return [
            {"name": p.name, "size": p.stat().st_size, "at": int(p.stat().st_mtime)}
            for p in sorted(
                directory.glob("*.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True
            )[:20]
            if p.is_file() and not p.is_symlink()
        ]

    return {
        **await rt.db.read(data),
        "plugin": VERSION,
        "host": HOST_VERSION,
        "memory": rt.memory.probe(),
        "workers": sum(not x.done() for x in rt._workers),
        "waiting": rt.dispatch.queue.qsize(),
        "intake": dict(rt.stats),
        "errors": rt.errors,
        "dropped": rt.dropped,
        "backups": await rt.files.run(snapshots),
        "enabled": rt.enabled,
        "guard": rt.guard(),
        "models_blocked": rt.model_guard(),
        "personas": rt.identity.inventoried,
    }


async def _trial(rt: Runtime, w: str, epoch: int, p: f.Trial) -> Row:
    if p.slot == "tts":
        raise Problem("请从语音模型旁的「试听」进入，选择会话和服务后再合成。", 409)
    umo = await rt.session(w, epoch, p.contact) if p.contact or not p.endpoint else ""
    if p.contact and not umo:
        raise Conflict("会话的登录账号或人设已变更，请选择当前会话。")

    def snapshot(c: DB):
        bindings.binding(c, w, epoch)
        if p.contact:
            ctx = access(c, w, p.contact, clock())
            if p.endpoint and ctx.contact["adapter"] != p.endpoint:
                raise Problem("请选择此平台上的会话。")
            cfg = ctx.config
            ctx.require("reference")
            if ctx.contact["umo"] != umo:
                raise Conflict("会话已变化，请重新检查。")
        else:
            _, cfg = settings(c, w if p.endpoint else "", adapter=p.endpoint)
        asset = None
        if p.slot == "vision" and p.asset:
            media.allowed(c, w, "vision", cfg=cfg)
            r = media.asset(c, w, p.asset, clock())
            if r["visibility"] != "public":
                raise Problem("试用视觉模型时请选择已确认的公开素材。")
            media.public_source(c, w, "", p.asset, clock())
            asset = (r["hash"], r["revision"])
        return cfg, (
            *model_scope.generation_version(c, w),
            asset,
        )

    cfg, version = await rt.db.read(snapshot)
    spec = await rt.providers.select(cfg, p.slot, umo, override=p.provider)
    stamp = digest(
        rt.activation,
        rt.preferences.revision,
        w,
        epoch,
        umo,
        version,
        p.model_dump(exclude={"confirm", "stamp"}),
        spec["id"],
        spec["model"],
    )
    if not p.confirm:
        return {
            "selection": spec,
            "stamp": stamp,
            "message": "已核实本地服务商与能力，没有发起模型请求。",
        }
    if stamp != p.stamp:
        raise Conflict("服务商、会话或素材已变化，请重新检查选择后再试跑。")

    def check(c: DB):
        if snapshot(c)[1] != version:
            raise Conflict("设置或素材已变化，请重新检查。")

    if p.slot == "stt":
        raise Problem("请在 AstrBot 中上传录音，测试语音识别。")
    report = {}
    if p.slot in ("embedding", "rerank"):
        checks = SemanticOutput()

        async def trial(selected: Row):
            obj = rt.context.get_provider_by_id(selected["id"])

            async def operation():
                if p.slot == "embedding":
                    return await obj.get_embeddings(["春天的微风"])
                return await obj.rerank("春天", ["花开了", "下雪了"], top_n=1)

            def validate(out):
                if p.slot == "embedding":
                    checks.embeddings(selected["id"], out, 1)
                else:
                    checks.ranking(selected["id"], out, 2)

            return await rt.providers.metered(
                usage.Call(
                    w,
                    p.slot,
                    selected["id"],
                    selected["model"],
                    clock(),
                    20,
                    category="trial",
                    contact=p.contact,
                    endpoint=p.endpoint,
                ),
                operation,
                lambda _: usage.Usage(),
                before=check,
                validate=validate,
            )

        await rt.providers.request(
            cfg, p.slot, trial, umo=umo, override=p.provider, report=report
        )
        return {**report, "message": "服务响应正常。"}
    slot = "timing" if p.slot in ("text", "background") else p.slot
    if slot not in rt.prompts.templates or slot == "memory_followup":
        raise Problem("该用途仅支持本地模板预览。")
    fields = rt.prompts.examples[slot]["input"].copy()
    images = None
    if slot == "vision":
        if not version[2]:
            raise Problem("试用视觉模型时请选择已确认的公开素材。")
        images = [str(media.image_path(rt.root, version[2][0]))]
        fields = {"task": "描述可见物品并保留不确定性", "media_refs": ["image1"]}
    result = await rt.providers.run(
        w,
        slot,
        fields,
        umo=umo,
        epoch=epoch,
        trial=True,
        contact=p.contact,
        endpoint=p.endpoint,
        images=images,
        provider_id=p.provider,
        policy_slot=p.slot,
        report=report,
        instruction=p.instruction,
        check=check,
    )
    return {
        **report,
        "result": result,
        "message": "测试完成，没有发送到会话或发布动态。",
    }


async def call(rt: Runtime, op: str, env: f.Envelope) -> Row:
    """Execute an administrator command. Only the authenticated transport calls this interface."""
    now = clock()
    p = f.SCHEMAS[op].model_validate(env.params)
    w, epoch = env.world, env.epoch
    if (isinstance(p, f.ModelScope) and p.level == "adapter") or (
        op == "trial" and p.endpoint
    ):
        if p.endpoint not in {x["id"] for x in platforms.inventory(rt.identity)}:
            raise Conflict("请选择已配置的平台实例。")
    if op == "model_scope_save":
        before = await rt.db.read(lambda c: model_scope.snapshot(c, w, p))
        old = model_scope.Choices.model_validate(before["config"])
        rt.providers.validate(old.models, p.config.models)
        rt.providers.validate_policy(
            old.model_policy, p.config.model_policy, p.config.models
        )
    if op in ("platform_policy", "platform_policy_save") and p.endpoint:
        inventory = platforms.inventory(rt.identity)
        if p.endpoint not in {r["id"] for r in inventory} and not await rt.db.read(
            lambda c: value(
                c, "SELECT 1 FROM platform_enabled WHERE adapter=? LIMIT 1", (p.endpoint,)
            )
        ):
            raise Conflict("平台实例已变化，请重新选择。")
    if op in ("platforms", "platforms_save"):
        inventory = platforms.inventory(rt.identity)
        if op == "platforms_save":
            changed = await rt.db.write(
                lambda c: platforms.save(c, p.roles, inventory, now)
            )
            await platforms.applied(rt, changed)
        return await rt.db.read(lambda c: platforms.snapshot(c, inventory))
    if w and op in ("primary", "primary_save", "person"):
        await rt.refresh_admins(w, force=op == "primary_save")
    if op in ("output", "output_save", "output_audition"):
        return await delivery.call(rt, w, epoch, p, now)
    if op == "persona_cancel":
        pending = rt.persona_drafts.get((w, epoch, p.id))
        return {
            "cancelled": bool(pending and not pending.cancelling() and pending.cancel())
        }
    if op == "persona_generate":
        key = (w, epoch, p.request_id or uid())
        if key in rt.persona_drafts:
            raise Conflict("这次生成已在进行中，请等待结果。")
        if not rt.running or len(rt.persona_drafts) >= 4:
            raise Problem("正在处理其他生成请求，请稍后再试。", 503)
        task = asyncio.create_task(
            persona_import.generate(rt, w, epoch, p), name="yunqi:persona"
        )
        rt.persona_drafts[key] = task
        try:
            return await task
        except asyncio.CancelledError:
            # A draft cancelled from the view must not cancel its HTTP worker.
            caller = asyncio.current_task()
            if caller and caller.cancelling():
                raise
            return {"cancelled": True}
        finally:
            rt.persona_drafts.pop(key, None)
    if op == "persona_book_import":
        result = await rt.db.write(lambda c: persona_import.save_books(c, w, epoch, p))
        if result["imported"]:
            await rt.invalidate(w)
        return result
    if op == "bootstrap" and p.refresh:
        await rt.refresh_routes(force=True)
        await rt.sync_sessions()
    if op == "regions":
        return {
            "items": [
                {"code": k, "province": v["province"], "city": v["city"]}
                for k, v in cities().items()
            ]
        }
    if op == "setup":
        control = await rt.db.read(
            lambda c: policy_editor.snapshot(c, "", 0, policy_editor.Scope())
        )
        return {
            "settings": rt.preferences.public(),
            **{
                k: control[k]
                for k in (
                    "global_revision",
                    "factory_defaults",
                    "role_defaults",
                    "presets",
                    "preset_fields",
                    "preset_features",
                    "primary_settings",
                )
            },
            "interactions": {
                k: control["config"][k] for k in f.GuideInteractions.model_fields
            },
            "memory": rt.memory.probe(),
            "memory_feature": bool(
                w
                and epoch
                and await rt.db.read(lambda c: "memory" in settings(c, w)[1].features)
            ),
            **rt.providers.choices(integrated=True),
            "resolved": await rt.model_context(w, epoch) if w and epoch else {},
        }
    if op == "output_preview":
        p.policy.validate_range()
        # Use the middle of the configured interval to make slider comparisons repeatable.
        midpoint = (p.policy.low + p.policy.high) / 2
        options = p.policy.model_copy(update={"low": midpoint, "high": midpoint})
        parts = segments.compose([Plain(p.sample)], options, energy=p.energy)
        return {
            "parts": [
                {"text": part.visible, "delay": part.delay, "note": part.note}
                for part in parts
            ]
        }
    if op == "availability":
        base = WorldConfig(timezone=rt.timezone)
        rules = p.rules or [base.rules]
        at = now
        code, boundary = calendar_window(rules, base.timezone, at)
        first = code
        for _ in range(40):
            if code == "eligible" or boundary > at + 14 * 86400:
                break
            code, boundary = calendar_window(rules, base.timezone, boundary)
        return {
            "status": first,
            "at": at,
            "next": boundary if code == "eligible" else None,
            "sleep": base.sleep,
            "wake": base.wake,
            "zone": base.timezone,
            "quiet": [base.rules.quiet_start, base.rules.quiet_end],
        }
    if op in ("preferences_save", "setup_finish"):
        if p.models is not None:
            rt.providers.validate(rt.preferences.current.models, p.models)
        if p.model_policy is not None or p.models is not None:
            existing = rt.preferences.current
            rt.providers.validate_policy(
                existing.model_policy,
                p.model_policy if p.model_policy is not None else existing.model_policy,
                p.models if p.models is not None else existing.models,
            )
        previous_memory = rt.preferences.current.yunjian_enabled
        if op == "setup_finish":
            inventory = platforms.inventory(rt.identity)
            changed_roles: set[str] = set()
            voices = rt.providers.choices()["rules"]["tts"]["ids"] if p.output else []

            def finish(c: DB, at: int) -> None:
                if p.output:
                    if (
                        p.output.level != "global"
                        or p.output.channel != "all"
                        or p.output.contact
                        or p.output.endpoint
                    ):
                        raise Problem("向导只调整全局通用消息和语音。")
                    delivery.save(c, "", 0, p.output, at, voices)
                changed_roles.update(operations.finish_setup(c, p, inventory, at))

            change = preferences.Change(
                revision=p.revision,
                models=p.models,
                model_policy=p.model_policy,
                auto_plan=p.auto_plan,
                yunjian_enabled=p.yunjian_enabled,
                memory_scope=p.memory_scope,
                role_life_memory=p.role_life_memory,
            )
            updated = await rt.preferences.save(change, finish_setup=finish)
            await platforms.applied(rt, changed_roles, global_update=True)
            if p.role_defaults is not None and f.revokes_followups(
                f.Global(revision=p.global_revision, role_defaults=p.role_defaults), now
            ):
                await rt.memory.revoke()
        else:
            updated = await rt.preferences.save(p)
        if previous_memory and not rt.preferences.current.yunjian_enabled:
            await rt.memory.revoke()
        logger.info(
            "Yunqi settings saved enabled=%s memory=%s model_changes=%s",
            rt.enabled,
            rt.preferences.current.yunjian_enabled,
            p.models is not None,
        )
        if op != "setup_finish":
            await rt.invalidate()
        if not rt.enabled or rt.guard() or rt.model_guard():
            await rt.memory.revoke()
        return updated
    if op == "diagnostics":
        return await diagnostics(rt)
    if op == "backup":
        return {"name": (await rt.db.backup()).name}
    if op == "restore":
        if not p.confirm:
            raise Problem("恢复会暂停主动消息和动态发布，请确认。")
        await rt.owner.restore(p.name)
        return {"restored": True}
    target = None
    verified = False
    available = True
    gate = None
    if op in ("bind", "impact", "transfer", "follow_rename", "activate"):
        if op != "impact":
            await rt.identity.refresh(True)
        target = rt.identity.choice(p.target)
        if target.platform == bindings.PERSONA and p.group:
            raise Conflict("人设绑定不指定群聊，请选择已接入的平台会话。")
        if p.group or op in ("bind", "activate", "follow_rename", "transfer"):
            await rt.identity.require_selected(target, p.group)
        if op == "activate":
            old = await rt.db.read(lambda c: bindings.binding(c, w, epoch, editable=False))
            if old["group_key"] != p.group:
                raise Conflict("请选择与原绑定相同的群范围。")
        if op == "follow_rename":
            old = await rt.db.read(lambda c: bindings.binding(c, w, epoch, editable=False))
            verified = rt.identity.same_record(Target.from_row(old), target)
    if op in (
        "models",
        "space_read",
        "drawing",
        "drawing_check",
        "drawing_save",
        "trial",
        "thumbnail",
        "job",
        "moment_change",
        "enqueue",
    ):
        await rt.db.read(lambda c: bindings.binding(c, w, epoch))
        if op == "space_read":
            from ..adapters import qzone

            try:
                async with asyncio.timeout(25):
                    target, client = await rt.publisher.connect(w, epoch, p.account)
                    if p.tid:
                        if not p.qq:
                            raise Problem("缺少动态作者 QQ 号。")
                        return await qzone.detail(
                            client, target.bot_account, p.qq, p.tid, p.page
                        )
                    return await qzone.timeline(
                        client, target.bot_account, p.scope, p.qq, p.page
                    )
            except Problem:
                raise
            except Exception as exc:
                raise Problem(
                    "空间读取失败，请检查账号访问权限和 SnowLuma 扩展接口。"
                ) from exc
        if op == "models":
            return {
                "space_status": await rt.db.read(
                    lambda c: {
                        "account": settings(c, w)[1].creative.space_account,
                        "slot": one(
                            c,
                            "SELECT due,next_at,state,attempts FROM space_slot WHERE world_id=? ORDER BY day DESC LIMIT 1",
                            (w,),
                        ),
                        "scan": one(
                            c,
                            "SELECT checked,posts,comments,status FROM space_scan WHERE world_id=?",
                            (w,),
                        ),
                    }
                ),
                "defaults": rt.preferences.current.models,
                "default_policy": {
                    key: item.model_dump(exclude_none=True)
                    for key, item in rt.preferences.current.model_policy.items()
                },
                "resolved": await rt.model_context(w, epoch),
                **rt.providers.choices(integrated=True),
                "memory": rt.memory.probe(),
                "publisher": await rt.publisher.capabilities(
                    w, epoch, rt.directory.avatar_key
                ),
                "guard": rt.guard(),
                "models_blocked": rt.model_guard(),
                "drawing": await rt.images.info(w),
            }
        if op == "drawing":
            from ..services import drawing_quota

            info = await rt.images.info(w)
            info["quota_usage"] = await rt.db.read(
                lambda c: drawing_quota.snapshot(c, clock())
            )
            return info
        if op == "drawing_check":
            return await rt.images.check(w)
        if op == "drawing_save":
            return await rt.images.save(w, epoch, p.revision, p.settings, p.secret)
        if op == "trial":
            return await _trial(rt, w, epoch, p)
        if op == "enqueue" and rt.model_guard():
            raise Problem("云栖运行设置已暂停额外模型调用。", 403)
        if op == "moment_change":
            verified = (
                not rt.guard()
                and p.action == "schedule"
                and await rt.publisher.can_schedule(w, epoch, p.id, p.revision)
            )
        if op == "thumbnail":

            def path(c: DB):
                bindings.binding(c, w, epoch)
                a = media.asset(c, w, p.id, clock())
                if a["revision"] != p.revision:
                    raise Conflict()
                return media.image_path(rt.root, a["hash"], True)

            file = await rt.db.read(path)
            data = await rt.files.run(lambda: base64.b64encode(file.read_bytes()).decode())
            return {"src": "data:image/png;base64," + data}
        if op == "job":
            available, gate = await rt.dispatch.preflight(w, p.id, now)
    if op == "job_change" and p.action == "advance":
        if rt.guard() or not rt.enabled:
            raise Problem("当前已暂停外发，请恢复后再提前发送。", 409)

    def action(c: DB):
        return operations.execute(
            c,
            op,
            w,
            epoch,
            p,
            now,
            prompts=rt.prompts,
            target=target,
            timezone=rt.timezone,
            available=available,
            verified=verified,
        )

    if op in f.READ:
        result = await rt.db.read(action)
        if op == "bootstrap":
            discovery.present(rt, result)
            result.update(
                options=rt.identity.options(),
                discovery=discovery.status(rt),
                enabled=rt.enabled,
                timezone=rt.timezone,
                guard=rt.guard(),
                model_guard=rt.model_guard(),
                version=VERSION,
                memory=rt.memory.probe()["status"],
                guide=rt.preferences.current.guide,
                preferences=rt.preferences.public(),
            )
        if op == "model_scope":
            result.update(
                **rt.providers.choices(integrated=True),
                defaults=rt.preferences.current.models,
                default_policy={
                    k: v.model_dump(exclude_none=True)
                    for k, v in rt.preferences.current.model_policy.items()
                },
                models_blocked=rt.model_guard(),
            )
        if op == "usage" and not p.after:
            result["prefix"] = rt.turns.counters(w)
        if op == "initiative_status":
            result.update(guard=rt.guard(), model_guard=rt.model_guard())
        if op == "today" and (entry := result.get("next")) and entry["decision"]["allowed"]:
            _, gate = await rt.dispatch.preflight(w, entry["id"], now)
            if gate:
                entry["decision"] = gate.view()
        if op == "job":
            if gate and result["decision"]["allowed"]:
                result["decision"] = gate.view()
            if gate and available:
                result["checks"].append(
                    {
                        "title": "模型服务",
                        "ok": False,
                        "detail": gate.view()["message"],
                        "to": "limits"
                        if gate.code == "quota"
                        else "settings"
                        if gate.code == "model_paused"
                        else "models",
                    }
                )
            result.update(
                available=available, guard=rt.guard(), model_guard=rt.model_guard()
            )
        return result
    if op == "world_save" and p.delivery and rt.guard():
        raise Problem("云栖全局设置已禁止外发。", 403)
    if op in {"global_save", "platform_policy_save"} and p.auto_plan is not None:
        async with rt.preferences.lock:
            try:
                result = await rt.db.write(action)
            finally:
                saved = await rt.db.read(preferences._read)
                if saved:
                    rt.preferences.revision, rt.preferences.current = saved
    else:
        result = await rt.db.write(action)
    if op == "task_cancel" and p.id in rt.work.active:
        rt.work.active[p.id].cancel()
    if op == "job_change" and p.action in ("cancel", "skip"):
        await rt.memory.cancel(p.id)
    if op in ("transfer", "rollback", "follow_rename", "activate"):
        await rt.memory.revoke(w)
    if op == "forget" or (op == "person_change" and p.action == "pause"):
        await rt.memory.revoke(w, p.id)
    if (
        op == "forget"
        or (op == "asset_save" and p.visibility == "removed")
        or (op == "batch_remove" and p.collection == "works")
    ):
        await rt.files.retire(rt.db)
    if op == "platform_policy_save" and (p.pause or p.reset or p.config):
        await rt.memory.maintain()
    if op in ("world_save", "global_save") and f.revokes_followups(p, now):
        await rt.memory.revoke(w if op == "world_save" else "")
    if op in ("phrase_save", "phrase_review") or (
        op == "remove" and p.collection == "phrases"
    ):
        rt.learning.catalog.clear(w)
    elif op in ("bind", "transfer", "activate", "rollback", "follow_rename"):
        # A split can detach routes owned by a different role than the new binding.
        await platforms.applied(rt, {result["id"]}, global_update=True)
    elif op in ("mapping", "mapping_remove"):
        await rt.refresh_routes()
    elif op in INVALIDATE and not (op in ("bulk", "book_import") and not p.stamp):
        await rt.invalidate(
            ""
            if op
            in {
                "global_save",
                "platform_policy_save",
                "model_scope_save",
                "prompt_save",
                "prompt_reset",
                "quota_save",
                "quota_remove",
            }
            else w
        )
    else:
        rt.wake.set()
        rt.work.wake()
    return result
