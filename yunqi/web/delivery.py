"""Authenticated output settings and explicit audio auditions."""

from __future__ import annotations

import asyncio
import base64
import time
from typing import TYPE_CHECKING

from ..adapters.speech import Voice
from ..domain.bubbles import speech_safe
from ..domain.core import Problem, Row, clock, unpack
from ..domain.delivery import CHANNELS, Output
from ..domain.expression import parse_speech
from ..domain.policy import settings
from ..domain.settings import WorldConfig
from ..services import output_settings as schema
from ..services import people, receipts
from ..services.delivery import host_reason
from ..storage.database import DB, audit, value

if TYPE_CHECKING:
    from ..runtime import Runtime


async def call(rt: Runtime, w: str, epoch: int, p: schema.Selection, now: int) -> Row:
    """Resolve or change options from the same versioned layers as live delivery."""
    if p.level == "global" and not epoch:
        w = ""
    if type(p) is schema.Change:

        def write(c: DB):
            existing, _ = schema.inspect(c, w, epoch, p, now)
            effective = existing.edited(p.overrides)
            if (
                effective.provider
                and effective.provider != existing.options.provider
                and effective.provider not in available
            ):
                raise Problem("请选择已启用的 AstrBot 语音服务商。", 409)
            return schema.save(c, w, epoch, p, now), existing.key

        available = rt.providers.choices()["rules"]["tts"]["ids"]
        saved, layer = await rt.db.write(write)
        if saved["revision"] != p.revision:
            rt.delivery.invalidate(layer=layer, channel=p.channel)
        rt.wake.set()
        return saved

    def read(c: DB):
        profile, ctx = schema.inspect(c, w, epoch, p, now)
        if p.level == "global":
            defaults = unpack(value(c, "SELECT permits FROM control WHERE id=1")).get(
                "role_defaults", {}
            )
            cfg = WorldConfig(timezone=rt.timezone, **defaults)
        else:
            cfg = ctx.config if ctx else settings(c, w)[1] if w else WorldConfig()
        target = schema.endpoint(c, w, epoch, p, ctx)
        options = profile.options
        route = p.channel
        data = {}
        if isinstance(p, schema.Change):
            options = profile.edited(p.overrides)
        else:
            rates = {}
            for key in CHANNELS:
                if key != "all":
                    obj = schema.resolve(c, key, level=p.level, w=w, target=target, ctx=ctx)
                    rates[key] = {
                        "chance": obj.options.chance,
                        "limit": obj.options.limit,
                        "voice": obj.options.voice,
                        "mode": obj.options.mode,
                        "custom": bool(obj.overrides),
                    }
            data.update(
                label=people.display(ctx.contact) if ctx else "",
                revision=profile.version,
                inherited=profile.inherited,
                parents=profile.parents,
                overrides=profile.overrides,
                default=Output().model_dump(),
                channels=CHANNELS,
                rates=rates,
                stages=[{"key": s.key, "name": s.name} for s in cfg.stages],
                stats=receipts.statistics(
                    c,
                    w,
                    p.contact if ctx else "",
                    p.channel,
                    now,
                    group=bool(
                        ctx
                        and ctx.contact["kind"] == "group"
                        and not ctx.contact["person_id"]
                    ),
                ),
                group=ctx.contact["kind"] == "group" if ctx else None,
                authorization=ctx.effects["voice"] if ctx else None,
                feature="voice" in cfg.features,
                active_allowed=ctx.rules.voice if ctx else cfg.rules.voice,
                timezone=ctx.tz if ctx else cfg.timezone if w else rt.timezone,
            )
        reason = ""
        if ctx:
            reason = receipts.prohibited(
                c, ctx, options, route in ("direct", "broadcast", "air"), now
            )
        return (
            data,
            cfg,
            profile,
            options,
            route,
            reason,
            ctx.contact["group_id"] if ctx else "",
        )

    data, cfg, profile, options, route, reason, group = await rt.db.read(read)
    contact = p.contact if p.level == "contact" else ""
    umo = ""
    if w:
        try:
            umo = await rt.session(w, epoch, contact)
        except Problem:
            pass
    if umo and not contact:
        group = await rt.db.read(
            lambda c: value(
                c,
                """SELECT a.group_id FROM audience a JOIN route r
           ON r.world_id=a.world_id AND r.audience_id=a.id WHERE r.world_id=? AND r.umo=? AND r.epoch=?""",
                (w, umo, epoch),
                "",
            )
        )
    group = group or ""
    if not umo:
        group = ""
    voice = None
    selection = None
    problem = ""
    try:
        selection = await rt.delivery.speech.lookup(options, umo, group, cfg)
        voice = selection.primary
    except Problem as exc:
        problem = exc.message
    host = rt.context.get_config(umo or None)
    stream = bool(host.get("provider_settings", {}).get("streaming_response"))
    diagnostics = [host_reason(host, options, stream=stream)]
    if not umo:
        diagnostics.append("选择用户或群聊后可查看该会话的语音服务。")
    if rt.model_guard():
        diagnostics.append("额外推理已暂停，语音合成也会暂停。")
        reason = "paused"
    if reason and reason != "off":
        diagnostics.append(receipts.REASONS[reason])
    if voice and voice.is_breeze:
        diagnostics.append("普通回复中 BreezeTTS 的非零概率优先，未抽中也不会二次抽取。")
    if selection and selection.switched:
        diagnostics.append("首选语音服务暂不可用，当前使用已设置的备选模型。")
    if options.source == "external" and route in ("direct", "broadcast", "air", "all"):
        diagnostics.append("后台主动消息不触发其他插件的聊天工具，会保留文字。")
    if options.owner == "split_only" and options.voice:
        diagnostics.append("当前只由云栖分段，云栖不会自动合成。")
    if problem and (options.voice or options.source == "breeze"):
        diagnostics.append(problem)
    if contact and not umo:
        problem = "找不到可用的会话，请确认当前平台、登录账号和人设。"
    allows_audition = bool(
        voice and not rt.model_guard() and (umo or (not contact and not voice.is_breeze))
    )
    capabilities = voice.caps if voice else {}
    info = {
        "provider": voice.name if voice else "",
        "ready": bool(voice),
        "problem": problem,
        "unique": bool(umo),
        "audition": allows_audition,
        "diagnostics": list(filter(None, diagnostics)),
        "caps": {
            k: capabilities[k]
            for k in ("mode", "dynamic_tone", "styles", "tags", "max_characters", "backend")
            if k in capabilities
        },
    }
    if isinstance(p, schema.Audition):
        if not p.confirm or not selection or not voice or not allows_audition:
            raise Problem(problem or "请选择可用语音服务并确认试听。", 409)
        spoken = parse_speech(p.sample, voice.controls(options))
        if not speech_safe(spoken.visible) or len(spoken.visible) > min(
            options.voice_max, 160
        ):
            raise Problem("试听请使用简短、适合朗读且不含个人信息的原创句子。")
        started = time.monotonic()
        clip = None
        requested = 0
        completed = False

        def inspect(c: DB):
            _, current = schema.inspect(c, w, epoch, p, clock())
            fresh = (
                current.config
                if current
                else settings(c, w)[1]
                if w and p.level != "global"
                else WorldConfig()
            )
            if fresh.models.get("tts") != cfg.models.get("tts") or any(
                fresh.model_policy.get(k) != cfg.model_policy.get(k)
                for k in ("tts", "default")
            ):
                raise Problem("语音模型设置已变化，请重新试听。", 409)

        async def check(_: Voice):
            nonlocal requested
            if rt.model_guard():
                raise Problem("额外推理已暂停。", 403)
            await rt.db.read(inspect)
            if umo and await rt.session(w, epoch, contact) != umo:
                raise Problem("会话发生变化，请重新检查。", 409)
            requested += 1

        try:
            clip, used = await rt.delivery.speech.render(
                selection, options, spoken, umo, group, check, cfg=cfg
            )
            await rt.delivery.speech.verify(selection, used, options, umo, group, cfg)
            raw = await rt.delivery.audio.preview(clip)
            if len(raw) > 6 * 1024 * 1024:
                raise Problem("试听音频过大，请缩短示例。")
            if not raw:
                raise Problem("语音服务未返回可播放的试听音频。", 502)
            encoded = await asyncio.to_thread(lambda: base64.b64encode(raw).decode("ascii"))
            await rt.db.read(inspect)
            if umo and await rt.session(w, epoch, contact) != umo:
                raise Problem("会话发生变化，请重新检查。", 409)
            completed = True
            return {
                "provider": used.name,
                "attempts": requested,
                "fallback": selection.switched or used is selection.backup,
                "mime": clip.mime,
                "duration": clip.duration_ms,
                "audio": encoded,
            }
        except Problem:
            raise
        except Exception:
            raise Problem("语音服务超时、返回格式不支持或合成失败。", 503) from None
        finally:
            if clip:
                await rt.delivery.audio.release(clip)
            if requested:
                elapsed = round(1000 * (time.monotonic() - started))
                await rt.db.write(
                    lambda c: audit(
                        c,
                        w or None,
                        "admin",
                        "delivery.audition",
                        chars=len(spoken.visible.strip()) * requested,
                        attempts=requested,
                        ms=elapsed,
                        success=int(completed),
                    )
                )
    return {**data, **info, "catalog": rt.providers.choices()}
