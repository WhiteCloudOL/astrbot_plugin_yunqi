"""Live speech capability discovery. No command emulation or provider credentials."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from ..domain.core import Problem, Row
from ..domain.delivery import Output
from ..domain.expression import Spoken
from ..domain.policy import Access
from ..domain.settings import WorldConfig
from ..host import plugin_allowed
from ..services import clean_output
from ..services.retries import ResolvedPolicy, execute
from ..storage.database import DB
from .audio import AudioClip, AudioFiles
from .providers import BREEZE, BREEZE_MODEL, Providers, breeze_api


@dataclass(frozen=True, slots=True)
class Voice:
    """Keep local object identity only for invalidation, never for persisted routing."""

    name: str
    identity: int
    caps: Row = field(default_factory=dict)

    @property
    def is_breeze(self) -> bool:
        """Return whether this voice negotiated the BreezeTTS API."""
        return bool(self.caps)

    @property
    def key(self) -> str:
        """Use the catalog key for routing, even when a plugin has a display name."""
        return BREEZE_MODEL if self.is_breeze else self.name

    def controls(self, options: Output) -> Row:
        """Limit model instructions to a verified live backend."""
        if options.dynamic or not self.caps:
            return self.caps
        return {**self.caps, "dynamic_tone": False, "mode": "off"}


@dataclass(frozen=True, slots=True)
class VoiceRoute:
    """Keep negotiated services stable across generation, retries and submission."""

    primary: Voice
    backup: Voice | None
    source: str
    policy: ResolvedPolicy
    switched: bool = False


class _Unavailable(Problem):
    """A missing endpoint can be replaced. Local scope denials cannot."""


class Speech:
    """Bound non-LLM calls separately from the text provider pool."""

    def __init__(self, owner: Any, providers: Providers, files: AudioFiles):
        self.owner = owner
        self.context = owner.context
        self.providers = providers
        self.files = files
        self._slots = asyncio.Semaphore(3)

    def breeze(self):
        """Discover the current API after a reload without importing another plugin."""
        return breeze_api(self.context)

    def turn(self, event: Any) -> Row:
        """Read arbitration metadata only. Legacy Breeze turns are never rolled again."""
        state = event.get_extra("breezetts_speech_turn")
        if state is None:
            return {}
        try:
            if api := self.breeze():
                status = api.turn_status(caller=self.owner, event=event)
                if status.get("ready"):
                    return status
        except Exception:
            pass
        return {
            "handled": bool(
                getattr(state, "attempted", False)
                or getattr(state, "audio_ids", None)
                or getattr(state, "source", None)
            ),
            "selected": bool(getattr(state, "random_selected", False)),
            "probability_active": True,
            "legacy": True,
        }

    def claim(self, event: Any, *, breeze: bool = False) -> bool:
        """Claim only on the original turn before model generation."""
        try:
            if not event.get_extra("breezetts_speech_turn"):
                if breeze:
                    return False
                entry = getattr(self.context, "get_registered_star", lambda _: None)(BREEZE)
                if not entry or not entry.activated:
                    return True
                # A globally active plugin can be absent from this conversation.
                cfg = self.context.get_config(event.unified_msg_origin)
                return not plugin_allowed(cfg, BREEZE)
            api = self.breeze()
            return bool(api and api.claim_turn(caller=self.owner, event=event))
        except Exception:
            return False

    def _selection(self, options: Output, cfg: WorldConfig) -> tuple[str, ResolvedPolicy]:
        if options.source == "external":
            raise Problem("此范围由其他语音插件处理。", 409)
        provider_id = options.provider if options.source == "provider" else ""
        if options.source == "provider" and not provider_id:
            raise Problem("请先指定已启用的语音服务商。", 409)
        if options.source == "module":
            provider_id = self.providers.configured(cfg, "tts")[0]
        if options.source == "breeze":
            provider_id = BREEZE_MODEL
        return provider_id, self.providers.policy(cfg, "tts")

    async def _resolve(self, provider_id: str, umo: str, group: str) -> Voice:
        if provider_id == BREEZE_MODEL:
            api = self.breeze()
            if umo and not plugin_allowed(self.context.get_config(umo), BREEZE):
                raise Problem("此会话未启用 BreezeTTS。", 403)
            if not api:
                raise _Unavailable(
                    "请启用 BreezeTTS v1.8.0 或具有同版语音接口的更新版本。", 503
                )
            try:
                caps = api.capabilities(caller=self.owner, umo=umo, group_id=group)
            except Exception as exc:
                if getattr(exc, "code", None) == "scope":
                    raise Problem("当前会话未获 BreezeTTS 使用许可。", 403) from None
                raise Problem(
                    "BreezeTTS 在此范围不可用，请检查插件启用范围和工作台。", 503
                ) from None
            if (
                not isinstance(caps, dict)
                or caps.get("ready") is not True
                or type(caps.get("version")) is not int
                or caps["version"] != 1
                or caps.get("format") != "wav"
                or not isinstance(caps.get("revision"), str)
                or not caps["revision"].strip()
                or (
                    "max_characters" in caps
                    and (
                        type(caps["max_characters"]) is not int
                        or caps["max_characters"] <= 0
                    )
                )
            ):
                raise _Unavailable("BreezeTTS 的服务或音色尚未就绪。", 503)
            # Bad optional metadata should disable tone control, not synthesis.
            # Keep independent lists so an adapter cannot change an admitted turn.
            caps = caps.copy()
            for field in ("styles", "tags", "prompt_tags"):
                if field not in caps:
                    continue
                values = caps[field]
                if not isinstance(values, list) or not all(
                    isinstance(v, str) for v in values
                ):
                    caps.update(
                        dynamic_tone=False, mode="off", styles=[], tags=[], prompt_tags=[]
                    )
                    break
                caps[field] = values.copy()
            return Voice("BreezeTTS", id(api), caps)
        try:
            if provider_id:
                obj = self.context.get_provider_by_id(provider_id)
            elif umo:
                async with asyncio.timeout(2):
                    obj = await self.context.get_using_tts_provider_async(umo)
            else:
                raise Problem("需确定唯一会话或指定已启用的语音服务商。", 409)
            if (
                obj is not None
                and callable(getattr(obj, "get_audio", None))
                and any(p is obj for p in self.context.get_all_tts_providers())
            ):
                actual = str(obj.meta().id)
                if actual and (not provider_id or provider_id == actual):
                    return Voice(actual, id(obj))
        except Problem:
            raise
        except Exception:
            raise Problem("无法确认当前会话的语音服务。", 503) from None
        raise _Unavailable("当前会话没有可用的语音服务。", 503)

    async def lookup(
        self, options: Output, umo: str, group: str, cfg: WorldConfig | None = None
    ) -> VoiceRoute:
        """Discover eligible services without calling a model or claiming a turn.

        Args:
            options: Effective output settings.
            umo: Original session, or empty for an explicit provider audition.
            group: Originating group ID, empty for private messages.
            cfg: Role-specific model choices.

        Returns:
            A frozen route with at most one distinct live alternative.
        """
        source, policy = self._selection(options, cfg or WorldConfig())
        alternative = policy.fallback
        if not umo and alternative == BREEZE_MODEL:
            alternative = ""
        try:
            primary = await self._resolve(source, umo, group)
        except _Unavailable:
            if (
                not alternative
                or alternative == source
                or (source == BREEZE_MODEL and not umo)
            ):
                raise
            primary = await self._resolve(alternative, umo, group)
            return VoiceRoute(primary, None, source, policy, switched=True)
        backup = None
        if alternative and alternative != primary.key:
            try:
                backup = await self._resolve(alternative, umo, group)
            except Problem:
                # A disabled optional provider cannot block a healthy primary.
                pass
        return VoiceRoute(primary, backup, source, policy)

    async def verify(
        self,
        route: VoiceRoute,
        voice: Voice,
        options: Output,
        umo: str,
        group: str,
        cfg: WorldConfig,
        *,
        event: Any = None,
    ) -> None:
        """Validate the actual route before synthesis and again before submission.

        Args:
            route: Initially approved provider choices.
            voice: Service about to be invoked or whose result is about to be sent.
            options: Effective output settings.
            umo: Original session identifier.
            group: Originating group ID.
            cfg: Current role settings.
            event: Original chat event, absent for background work and auditions.

        Raises:
            Problem: The turn, policy or provider no longer matches the admitted route.
        """
        if self.providers.guard():
            raise Problem("已暂停额外推理。", 403)
        if (route.source, route.policy) != self._selection(options, cfg):
            raise Problem("语音模型设置已变化。", 409)
        if event:
            status = self.turn(event)
            if (status or voice.is_breeze or route.primary.is_breeze) and (
                not status.get("ours")
                or status.get("opt_out")
                or status.get("handled")
                or status.get("selected")
                or status.get("probability_active")
            ):
                raise Problem("本轮语音未交由云栖处理。", 403)
        selected = (
            route.source
            if voice is route.primary and not route.switched
            else route.policy.fallback
        )
        if voice != await self._resolve(selected, umo, group):
            raise Problem("语音服务已变化。", 409)

    async def render(
        self,
        route: VoiceRoute,
        options: Output,
        spoken: Spoken,
        umo: str,
        group: str,
        check: Callable[[Voice], Awaitable[None]],
        *,
        event=None,
        ctx: Access | None = None,
        cfg: WorldConfig | None = None,
        trace: str = "",
        epoch: int = 0,
        validate: Callable[[DB], None] | None = None,
    ) -> tuple[AudioClip, Voice]:
        """Retry synthesis only, leaving platform transport outside the retry boundary.

        Args:
            route: Capability snapshots from before generation.
            options: Effective route settings.
            spoken: Text and provider-compatible controls for one unit.
            umo: Actual conversation, or empty for explicit provider auditions.
            group: Actual group ID, empty for private.
            check: Fresh last-mile authorization and reservation for each actual call.
            event: Original ordinary reply, never a fabricated event.
            ctx: Contact permissions when processing live dialogue.
            cfg: World configuration when auditioning a module.
            trace: Opaque billing reference for optional style selection.
            epoch: Binding version for the optional style request.
            validate: Synchronous database check for that style request.

        Returns:
            A validated local audio copy and the service that produced it.
        """
        cfg = ctx.config if ctx else cfg or WorldConfig()
        chosen: dict[str, str] = {}

        async def prepare_request(voice: Voice) -> Callable[[], Awaitable[Any]]:
            if voice.is_breeze:
                api = self.breeze()
                if id(api) != voice.identity or not umo:
                    raise Problem("请在实际会话范围内使用 BreezeTTS。", 409)
                text = spoken.speech if voice is route.primary else spoken.visible
                if len(text) > int(voice.caps.get("max_characters") or options.voice_max):
                    raise Problem("本段超出语音服务的朗读上限。", 422)
                return partial(
                    api.synthesize_for_delivery,
                    caller=self.owner,
                    umo=umo,
                    group_id=group,
                    event=event,
                    revision=voice.caps["revision"],
                    text=text,
                    instruction=spoken.instruction if voice is route.primary else "",
                )
            provider = self.context.get_provider_by_id(voice.name)
            if id(provider) != voice.identity:
                raise Problem("语音服务已重载。", 409)
            styled = getattr(provider, "get_audio_with_style", None)
            if not (options.native_style and options.dynamic and ctx and callable(styled)):
                return partial(provider.get_audio, spoken.visible)
            styles: list[str] = []
            offered = getattr(provider, "supported_styles", None)
            if isinstance(offered, (list, tuple, dict, set, frozenset)):
                for style in offered:
                    if (
                        isinstance(style, str)
                        and 0 < len(style) <= 120
                        and style.strip() == style
                        and style not in styles
                    ):
                        styles.append(style)
                        if len(styles) == 12:
                            break
            if voice.key not in chosen and styles:
                try:
                    selection = await self.providers.run(
                        ctx.world,
                        "voice",
                        {"spoken_text": spoken.visible, "allowed_styles": styles},
                        contact=ctx.contact["id"],
                        umo=umo,
                        trace=trace,
                        epoch=epoch,
                        policy=ctx.version,
                        check=validate,
                        deadline=options.timeout,
                    )
                except clean_output.ModelFailure as exc:
                    if exc.reason not in ("format", "empty"):
                        raise
                    # Style is optional. Cache the plain choice even across TTS
                    # retries, without swallowing policy or infrastructure errors.
                    chosen[voice.key] = ""
                else:
                    chosen[voice.key] = (
                        selection["style"] if selection["style"] in styles else ""
                    )
                await self.verify(route, voice, options, umo, group, cfg, event=event)
            if (style := chosen.get(voice.key)) and style in styles:
                return partial(styled, spoken.visible, style)
            return partial(provider.get_audio, spoken.visible)

        async def attempt(key: str):
            voice = route.primary if key == route.primary.key else route.backup
            if voice is None or voice.key != key:
                raise Problem("语音服务已变化。", 409)
            requested = False
            owner = asyncio.current_task()
            cancelling = owner.cancelling() if owner else 0
            try:
                async with asyncio.timeout(options.timeout), self._slots:
                    await self.verify(route, voice, options, umo, group, cfg, event=event)
                    request = await prepare_request(voice)
                    await check(voice)
                    requested = True
                    try:
                        result = await request()
                    finally:
                        # A cancelled SDK may return late audio or wrap the
                        # cancellation as a retryable transport error.
                        if owner and owner.cancelling() > cancelling:
                            raise asyncio.CancelledError
                    if voice.is_breeze and (
                        not isinstance(result, dict)
                        or not isinstance(result.get("audio"), bytes)
                        or not result["audio"]
                    ):
                        # The service already completed synthesis. Do not repeat a
                        # billable request to repair its response envelope.
                        error = clean_output.ModelFailure("format")
                        error.retryable = False
                        raise error
                    data = result["audio"] if voice.is_breeze else result
                    if not data:
                        raise clean_output.ModelFailure("empty")
                    return data, voice
            except _Unavailable:
                raise clean_output.ModelFailure("unavailable") from None
            except clean_output.ModelFailure as exc:
                if requested:
                    raise
                # A preceding style request already exhausted its own policy.
                raise Problem(exc.message, exc.code) from None
            except Problem:
                raise
            except PermissionError:
                raise Problem("语音请求未获许可。", 403) from None
            except Exception as exc:
                if not requested:
                    raise
                if voice.is_breeze and getattr(exc, "code", None) in (
                    "scope",
                    "unavailable",
                ):
                    raise Problem("语音授权或服务设置已变化。", 409) from None
                raise clean_output.ModelFailure(clean_output.diagnose(exc)) from None

        data, used = await execute(
            "tts",
            route.policy.attempts,
            route.primary.key,
            route.backup.key if route.backup else "",
            attempt,
        )
        # Local storage limits, audio validation and adapter failures never repeat synthesis.
        return await self.files.prepare(data, maximum_seconds=options.seconds), used
