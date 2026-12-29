"""All non-image-generation inference goes through user-configured AstrBot providers."""

from __future__ import annotations

import asyncio
import copy
import math
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from astrbot.api import logger

from ..diagnostics import aggregate
from ..domain.core import Problem, Row, clock, digest
from ..domain.model_json import OutputProblem
from ..domain.outputs import parse
from ..domain.policy import access, settings
from ..domain.scopes import platform_key
from ..domain.settings import ModelRule, WorldConfig
from ..services import clean_output, retries, usage
from ..services.bindings import binding
from ..services.model_scope import KINDS, SLOTS, cascade, generation_version
from ..services.prompts import OUTPUT_CORRECTIONS, Prompts, estimate
from ..services.semantic_output import SemanticOutput
from ..storage import settle_io
from ..storage.database import DB, Database, value

BREEZE = "astrbot_plugin_breezetts"
BREEZE_MODEL = "plugin://astrbot_plugin_breezetts"


async def _end_attempt(error: Exception, *_args: Any, **_kwargs: Any) -> None:
    # The host's chat recovery loop can drop the only user message or retry
    # an unsupported tool ten times. This copy has no disposable chat history.
    raise error


def _background_client(provider: Any, slot: str) -> Any:
    """Request direct extraction without changing chat or explicit model options.

    Args:
        provider: Live AstrBot provider selected for this attempt.
        slot: Task whose output is validated before it can be applied.

    Returns:
        A private view of a compatible provider, or None for native generation.
    """
    if slot != "expression":
        return None
    raw = getattr(provider, "provider_config", None)
    if not isinstance(raw, dict) or raw.get("type") != "openai_chat_completion":
        return None
    extra = raw.get("custom_extra_body") or {}
    if not isinstance(extra, dict) or {
        "thinking",
        "reasoning",
        "reasoning_effort",
        "enable_thinking",
        "think",
        "extra_body",
        "chat_template_kwargs",
    }.intersection(raw.keys() | extra.keys()):
        return None
    model = extra.get("model") or provider.get_model()
    if not re.fullmatch(
        r"(?:.*/)?deepseek-(?:v4(?:\.\d+)?-(?:flash(?:-eco)?|pro)|flash)(?:-\d{4,8})?",
        str(model),
        re.I,
    ):
        return None
    # The host merges custom_extra_body at dispatch time. Per-call kwargs
    # alone do not reach compatible endpoints on all supported host versions.
    client = copy.copy(provider)
    if client is provider:
        return None
    client.provider_config = {
        **raw,
        "custom_extra_body": {**extra, "thinking": {"type": "disabled"}},
    }
    return client


def _structured_client(
    provider: Any, slot: str, *, direct: bool, output: int
) -> tuple[Any, bool]:
    """Isolate a single structured attempt from the host's chat recovery loop."""
    client = _background_client(provider, slot) if direct else None
    optimized = client is not None
    raw = getattr(provider, "provider_config", None)
    if (
        isinstance(raw, dict)
        and raw.get("type") == "openai_chat_completion"
        and callable(getattr(provider, "_handle_api_error", None))
        and callable(getattr(getattr(provider, "client", None), "with_options", None))
    ):
        if client is None:
            client = copy.copy(provider)
        if client is provider:
            raise RuntimeError("Provider cannot isolate structured requests")
        client.client = provider.client.with_options(max_retries=0)
        client._handle_api_error = _end_attempt
        # Only direct extraction has no reasoning budget. Explicit caps win.
        if optimized:
            extra = client.provider_config["custom_extra_body"]
            if not {"max_tokens", "max_completion_tokens"}.intersection(extra):
                extra["max_tokens"] = output
    return client, optimized


def breeze_api(context: Any) -> Any:
    """Resolve a live BreezeTTS API without importing plugin internals.

    Args:
        context: Current AstrBot plugin context.

    Returns:
        A compatible live API or None when unavailable.
    """
    entry = getattr(context, "get_registered_star", lambda _: None)(BREEZE)
    if not entry or not getattr(entry, "activated", False):
        return None
    api = getattr(entry.star_cls, "delivery_api", None)
    if getattr(api, "version", None) == 1 and all(
        callable(getattr(api, name, None))
        for name in ("synthesize_for_delivery", "capabilities", "turn_status", "claim_turn")
    ):
        return api
    return None


def matches(entry: Row, slot: str) -> bool:
    """Require a registered provider of the right kind, including explicit vision support."""
    return (
        slot in SLOTS
        and entry["kind"] == (slot if slot in KINDS else "text")
        and (slot != "vision" or entry["vision"])
    )


class Providers:
    """Bounded provider access with pre-reservation, usage normalization and no silent fallback."""

    def __init__(
        self,
        context: Any,
        db: Database,
        prompts: Prompts,
        guard: Callable[[], bool],
        *,
        defaults: Callable[[], dict[str, str]] = dict,
        policies: Callable[[], dict[str, ModelRule]] = dict,
    ):
        self.context = context
        self.db = db
        self.prompts = prompts
        self.guard = guard
        self.defaults = defaults
        self.policies = policies
        self._pool = asyncio.Semaphore(4)
        self._limits: dict[str, asyncio.Semaphore] = {}
        self._native_only: set[tuple[str, str]] = set()
        self._vectors: OrderedDict[str, tuple[float, list[float]]] = OrderedDict()

    def catalog(self) -> list[Row]:
        """List metadata and capabilities. Never return provider configuration."""
        result = []
        for kind, method in KINDS.items():
            for obj in getattr(self.context, method, lambda: [])():
                try:
                    meta = obj.meta()
                    modalities = (getattr(obj, "provider_config", {}) or {}).get(
                        "modalities"
                    ) or []
                    result.append(
                        {
                            "id": str(meta.id),
                            "model": str(meta.model or meta.id),
                            "kind": kind,
                            "vision": kind == "text" and "image" in modalities,
                        }
                    )
                except Exception as exc:
                    logger.warning(
                        "Yunqi provider metadata unavailable (%s)", type(exc).__name__
                    )
        return result

    def configured(self, cfg: WorldConfig, slot: str) -> tuple[str, str]:
        """Resolve platform and contact choices before installation defaults, without a fallback by cost."""
        order = cascade(slot)
        for name, table in (("当前范围", cfg.models), ("全局", self.defaults())):
            for key in order:
                if selected := table.get(key):
                    return selected, name + (
                        "默认"
                        if key == "text"
                        else "后台"
                        if key == "background"
                        else "单独设置"
                    )
        return "", "跟随实际会话"

    def choices(self, *, integrated: bool = False) -> Row:
        """Publish capabilities without sharing any provider connection parameters."""
        items = self.catalog()
        if integrated:
            live = bool(breeze_api(self.context))
            items.append(
                {
                    "id": BREEZE_MODEL,
                    "title": "BreezeTTS",
                    "kind": "tts",
                    "model": "BreezeTTS",
                    "vision": False,
                    "disabled": not live,
                    "description": "使用 BreezeTTS 的音色与语调"
                    if live
                    else "请启用 BreezeTTS 1.8.0 或更高版本",
                }
            )
        return {
            "items": items,
            "slots": sorted(SLOTS),
            "rules": {
                s: {
                    "order": cascade(s),
                    "kind": s if s in KINDS else "text",
                    "session": s not in ("embedding", "rerank"),
                    "ids": [m["id"] for m in items if matches(m, s)],
                }
                for s in sorted(SLOTS)
            },
        }

    def validate(self, previous: dict[str, str], updated: dict[str, str]) -> None:
        """Reject new invalid selections without discarding references to disabled providers."""
        inventory = self.catalog()
        for key, val in updated.items():
            if key not in SLOTS and key not in previous:
                raise Problem("无法识别此模型用途，请刷新后再选择。")
            if val == previous.get(key) or not val:
                continue
            if key == "tts" and val == BREEZE_MODEL:
                if not breeze_api(self.context):
                    raise Problem("请先启用 BreezeTTS 1.8.0 或更高版本。", 409)
                continue
            if not any(item["id"] == val and matches(item, key) for item in inventory):
                raise Problem("服务商已停用或能力不匹配。请刷新清单并重新选择。", 409)

    def policy(self, cfg: WorldConfig, slot: str) -> retries.ResolvedPolicy:
        """Resolve each field independently across the task and its parent settings.

        Args:
            cfg: Request settings resolved for this platform and conversation.
            slot: Model purpose or the separate drawing service.

        Returns:
            A bounded per-provider attempt limit and optional alternative provider ID.
        """
        attempts = None
        fallback = None
        order = [*cascade(slot), "default"] if slot in SLOTS else ["default"]
        for layer in (cfg.model_policy, self.policies()):
            for key in order:
                rule = layer.get(key)
                if rule is None:
                    continue
                if attempts is None:
                    attempts = rule.attempts
                if fallback is None and key != "default":
                    fallback = rule.fallback
        return retries.ResolvedPolicy(attempts or 3, fallback or "")

    def validate_policy(
        self,
        previous: dict[str, ModelRule],
        updated: dict[str, ModelRule],
        models: dict[str, str],
    ) -> None:
        """Accept only task-specific alternatives with a compatible live provider.

        Args:
            previous: Previously persisted overrides.
            updated: Requested overrides.
            models: Primary model selection at this level.

        Raises:
            Problem: A new configuration contains a duplicate or unsupported provider.
        """
        for key, rule in updated.items():
            if key == "default":
                if rule.fallback:
                    raise Problem("请为各项模型用途分别选择备选模型。")
            elif key not in SLOTS:
                raise Problem("无法识别模型用途，请刷新后重试。")
            elif rule.fallback and rule.fallback == models.get(key):
                raise Problem("主模型和备选模型不能相同。")
        self.validate(
            {k: r.fallback for k, r in previous.items() if r.fallback},
            {k: r.fallback for k, r in updated.items() if r.fallback and k in SLOTS},
        )

    async def select(
        self, cfg: WorldConfig, slot: str, umo: str = "", *, override: str = ""
    ) -> Row:
        """Select a compatible live service including a configured alternative.

        Args:
            cfg: Current role settings.
            slot: Model purpose.
            umo: Verified session for the default service.
            override: Explicit provider for a trial.

        Returns:
            Provider metadata. Unavailable primary providers consume no request.
        """
        try:
            return await self._resolve(cfg, slot, umo, override=override)
        except Problem as exc:
            fallback = self.policy(cfg, slot).fallback
            if (
                exc.code != 503
                or not fallback
                or fallback == (override or self.configured(cfg, slot)[0])
            ):
                raise
            spec = await self._resolve(cfg, slot, umo, override=fallback)
            return {**spec, "source": "备选模型", "alternative": True}

    async def request[T](
        self,
        cfg: WorldConfig,
        slot: str,
        operation: Callable[[Row], Awaitable[T]],
        *,
        umo: str = "",
        override: str = "",
        pinned: bool = False,
        report: Row | None = None,
    ) -> T:
        """Run metered requests only on the primary and the explicit compatible alternative.

        Args:
            cfg: Current role settings.
            slot: Model purpose for policy resolution.
            operation: One metered inference with fresh local checks.
            umo: Verified session.
            override: Ad hoc provider ID for a trial or a manual generation.
            pinned: Keep this request on the selected provider, including retries.
            report: Optional selection and attempt details.

        Returns:
            First successfully validated response.
        """
        policy = self.policy(cfg, slot)
        if override and pinned:
            # A temporary pick cannot silently route the persona to a different provider,
            # even if the selected service disappears between opening the form and saving.
            selected = await self._resolve(cfg, slot, umo, override=override)
            selected["source"] = "本次指定"
            fallback = ""
        else:
            selected = await self.select(cfg, slot, umo, override=override)
            fallback = policy.fallback
        primary = selected["id"]
        candidates = {primary: selected}
        if fallback and fallback != primary:
            try:
                spec = await self._resolve(cfg, slot, umo, override=fallback)
            except Problem:
                # An inherited text provider may lack image support. Never send it images.
                fallback = ""
            else:
                candidates[fallback] = {**spec, "source": "备选模型", "alternative": True}

        async def once(provider: str) -> T:
            spec = candidates[provider]
            if report is not None:
                report.update(selection=spec, fallback=bool(spec.get("alternative")))
            return await operation(spec)

        return await retries.execute(
            slot, policy.attempts, primary, fallback, once, report=report
        )

    async def _resolve(
        self, cfg: WorldConfig, slot: str, umo: str = "", *, override: str = ""
    ) -> Row:
        """Use a live explicit provider or the actual target session. Never guess a context."""
        if slot not in SLOTS:
            raise Problem("模型用途无效。")
        kind = slot if slot in KINDS else "text"
        provider, source = (
            (override, "本次试用") if override else self.configured(cfg, slot)
        )
        if provider == BREEZE_MODEL and kind == "tts":
            if not breeze_api(self.context):
                raise Problem("BreezeTTS 未启用或版本过低。", 503)
            return {
                "id": BREEZE_MODEL,
                "title": "BreezeTTS",
                "kind": "tts",
                "model": "BreezeTTS",
                "source": source,
                "vision": False,
            }
        if not provider:
            role_task = slot in (
                "plan",
                "reschedule",
                "diary",
                "project",
                "feeling",
                "persona_profile",
                "persona_books",
                "background",
                "moment",
                "space_comment",
                "image_brief",
            )
            if not umo and kind in ("tts", "stt", "text") and not role_task:
                raise Problem(
                    "无法确定唯一会话，请选择会话或先在「模型与用量」指定对应的服务商。",
                    503,
                )
            try:
                async with asyncio.timeout(3):
                    if kind == "text":
                        if umo:
                            provider = await self.context.get_current_chat_provider_id(umo)
                        elif obj := await self.context.get_using_provider_async():
                            provider = obj.meta().id
                            source = "AstrBot 默认文本模型"
                    elif kind in ("tts", "stt"):
                        obj = await getattr(
                            self.context, f"get_using_{kind}_provider_async"
                        )(umo)
                        if obj:
                            provider = obj.meta().id
            except Exception:
                provider = ""
        entry = next(
            (r for r in self.catalog() if r["id"] == provider and matches(r, slot)), None
        )
        if not entry:
            raise Problem("没有匹配此能力的已启用服务商。请检查会话与模型设置。", 503)
        return {**entry, "source": source}

    async def metered[T](
        self,
        call: usage.Call,
        operation: Callable[[], Awaitable[T]],
        measure: Callable[[T], usage.Usage],
        *,
        deadline: int = 55,
        budget_until: float | None = None,
        before: Callable[[DB], None] | None = None,
        validate: Callable[[T], None] | None = None,
    ) -> T:
        """Reserve once per physical provider request, including explicitly requested trials."""
        if self.guard():
            raise Problem("云栖运行设置已禁止额外模型调用。", 403)
        limit = self._limits.setdefault(call.provider, asyncio.Semaphore(2))
        # Waiters for a saturated provider must not occupy slots for other models.
        async with limit, self._pool:
            if self.guard():
                raise Problem("额外模型调用已暂停。", 403)
            loop = asyncio.get_running_loop()
            if budget_until is not None and loop.time() >= budget_until:
                raise clean_output.ModelFailure("timeout")
            call = replace(call, started=clock())

            ident = ""

            def start(c: DB) -> None:
                nonlocal ident
                if before:
                    before(c)
                ident = usage.reserve(c, call)

            try:
                await self.db.write(start)
            except asyncio.CancelledError:
                # The SQL lane drains its transaction before propagating cancellation.
                # No provider was called yet, so an accepted hold can be released.
                if ident:
                    await settle_io(
                        self.db.write(
                            lambda c: (
                                usage.settle(c, ident, None, 0, "cancelled", release=True)
                                if value(
                                    c, "SELECT 1 FROM usage_request WHERE id=?", (ident,)
                                )
                                else None
                            )
                        )
                    )
                raise
            since = time.monotonic()
            result = None
            error = ""
            until = loop.time() + deadline
            if budget_until is not None:
                until = min(until, budget_until)
            if self.guard() or loop.time() >= until:
                expired = loop.time() >= until
                await settle_io(
                    self.db.write(
                        lambda c: usage.settle(
                            c,
                            ident,
                            None,
                            0,
                            "timeout" if expired else "cancelled",
                            release=True,
                        )
                    )
                )
                if expired:
                    raise clean_output.ModelFailure("timeout")
                raise Problem("额外模型调用已暂停。", 403)
            attempt = asyncio.timeout_at(until)
            owner = asyncio.current_task()
            cancelling = owner.cancelling() if owner else 0
            try:
                async with attempt:
                    try:
                        response = await operation()
                    finally:
                        # A provider may swallow cancellation or wrap it in a
                        # transport error. Never turn a revoked call into a reply.
                        if owner and owner.cancelling() > cancelling:
                            raise asyncio.CancelledError
                    if attempt.expired() or loop.time() >= until:
                        raise TimeoutError
                result = measure(response)
                if validate:
                    validate(response)
                return response
            except asyncio.CancelledError:
                # Shared deadlines can cancel both nested scopes one clock
                # tick early. The outer scope then owns the TimeoutError.
                error = "timeout" if attempt.expired() else "cancelled"
                raise
            except Problem as exc:
                error = clean_output.diagnose(exc)
                clean_output.report(error)
                if error.startswith("http_") or error in (
                    "reasoning_blocked",
                    "timeout",
                    "context_limit",
                ):
                    raise clean_output.ModelFailure(error) from None
                raise
            except Exception as exc:
                error = clean_output.diagnose(exc)
                clean_output.report(error)
                raise clean_output.ModelFailure(error) from None
            finally:
                duration = round((time.monotonic() - since) * 1000)
                if not error:
                    logger.debug(
                        "Yunqi inference module=%s duration_ms=%d status=completed",
                        call.module if call.module in SLOTS else "other",
                        duration,
                    )
                elif error != "cancelled" and (
                    count := aggregate(f"inference.{call.module}.{error}", 30)
                ):
                    logger.warning(
                        "Yunqi inference failed module=%s model=%s reason=%s elapsed_ms=%d count=%d",
                        call.module if call.module in SLOTS else "other",
                        call.model[:120],
                        error,
                        duration,
                        count,
                    )
                # The SQL lane shields submitted work, but a busy database can
                # still be waiting for admission when the caller disconnects.
                await settle_io(
                    self.db.write(lambda c: usage.settle(c, ident, result, duration, error))
                )

    async def run(
        self,
        w: str,
        slot: str,
        data: Row,
        *,
        contact: str = "",
        endpoint: str = "",
        umo: str = "",
        epoch: int = 0,
        trace: str = "",
        images: list[str] | None = None,
        trial: bool = False,
        provider_id: str = "",
        policy_slot: str = "",
        report: Row | None = None,
        instruction: str | None = None,
        output_hint: str = "",
        persona: str = "",
        policy: int = 0,
        deadline: int = 55,
        budget_until: float | None = None,
        check: Callable[[DB], None] | None = None,
        validate_output: Callable[[Row], None] | None = None,
    ) -> Row:
        """Compile the exact task grammar, resolve the configured model and validate references."""
        if slot == "vision" and (
            not images or len(images) != len(data.get("media_refs", []))
        ):
            raise Problem("视觉任务需要已授权的真实图像。")
        if slot != "vision" and images:
            raise Problem("该任务不接收媒体。")

        def prepare(c: DB):
            b = binding(c, w, epoch or None)
            if contact:
                ctx = access(c, w, contact, clock())
                stored, cfg = ctx.settings, ctx.config
                if endpoint and ctx.contact["adapter"] != endpoint:
                    raise Problem("目标会话不在所选平台。")
                active = self.prompts.active(c, w, contact)
            else:
                ctx = None
                stored, cfg = settings(
                    c, "" if trial and not endpoint else w, adapter=endpoint
                )
                source = endpoint or stored.get("adapter", "")
                active = self.prompts.active(
                    c, w, ["global", platform_key(source)] if source else ""
                )
            if trial and instruction is not None:
                active[slot] = (instruction, 0)
            request = self.prompts.compile(
                slot, data, active, persona=persona, output_hint=output_hint
            )
            return (
                b,
                cfg,
                request,
                ctx.version if ctx else 0,
                endpoint or stored.get("adapter", ""),
                generation_version(c, w),
            )

        b, cfg, req, version, route, security = await self.db.read(prepare)

        def before(c: DB):
            binding(c, w, b["epoch"])
            if generation_version(c, w) != security:
                raise Problem("设置已变化，请重新发起。", 409)
            if contact:
                ctx = access(c, w, contact, clock())
                if ctx.version != (policy or version):
                    raise Problem("权限已发生变化，本次生成已停止。", 409)
                if not trial:
                    for action in {
                        "memory_followup": ["care", "memory"],
                        "air": ["observe", "air_model"],
                        "group_line": ["group_reply", "observe"],
                        "expression": ["learn", "record", "reference"],
                        "jargon": ["learn", "record", "reference"],
                        "learning_review": ["learn", "record", "reference"],
                        "vision": ["vision"],
                        "voice": ["voice"],
                        "commitment": ["analysis"],
                        "relation": ["analysis", "relation"],
                        "contact_profile": ["learn", "relation", "record", "reference"],
                        "progress": ["analysis"],
                    }.get(slot, []):
                        ctx.require(action)
            if check:
                check(c)

        # Retry feedback is local to this request and provider. Never include a
        # rejected answer in a subsequent prompt or store it in diagnostics.
        corrections: dict[str, str] = {}
        rejected: set[tuple[str, str, int]] = set()

        async def attempt(spec: Row) -> Row:
            logger.debug(
                "Yunqi inference route module=%s model=%s source=%s images=%d",
                slot,
                spec["model"][:120],
                spec["source"],
                len(images or []),
            )
            output = {
                "plan": 8192,
                "persona_profile": 6144,
                "persona_books": 4096,
                "air": 1536,
                "timing": 1536,
                "group_line": 1024,
                "outreach": 1536,
            }.get(slot, 2048)
            request = req
            if hint := corrections.get(spec["id"]):
                request = replace(
                    req, fixed=req.fixed + "\n\n请修正上次的输出格式。" + hint
                )
            call = usage.Call(
                w,
                slot,
                spec["id"],
                spec["model"],
                clock(),
                request.estimate,
                output,
                contact,
                "trial" if trial else "plugin",
                req.version,
                trace,
                endpoint=route,
            )

            route_key = (spec["id"], spec["model"])
            optimized = False
            option_rejected = False

            async def invoke():
                nonlocal optimized, option_rejected
                options = dict(
                    system_prompt=request.fixed,
                    prompt=request.dynamic,
                    image_urls=images or [],
                    request_max_retries=1,
                    max_tokens=call.output,
                )
                if hasattr(self.context, "get_provider_by_id"):
                    provider = self.context.get_provider_by_id(spec["id"])
                    client, optimized = _structured_client(
                        provider,
                        slot,
                        direct=(
                            slot == "expression"
                            and self.prompts.uses_default(request)
                            and route_key not in self._native_only
                        ),
                        output=call.output,
                    )
                    if client is not None:
                        try:
                            return await client.text_chat(**options)
                        except Exception as exc:
                            # A generic 400 can be unrelated to our optional fields.
                            option_rejected = optimized and bool(
                                re.search(
                                    r"\b(?:thinking|reasoning|enable_thinking|max_tokens|max_completion_tokens)\b"
                                    r"|(?:unsupported|unknown|unrecognized) (?:parameter|field|argument)\b"
                                    r"|不支持.{0,8}(?:思考|推理|参数)",
                                    str(exc)[:4096],
                                    re.I,
                                )
                            )
                            raise
                return await self.context.llm_generate(
                    chat_provider_id=spec["id"], **options
                )

            parsed = {}

            def validate(resp: Any):
                text = getattr(resp, "completion_text", None)

                def reject(issue: str, reason: str = "format"):
                    corrections[spec["id"]] = OUTPUT_CORRECTIONS[issue]
                    # A deterministic model can repeat the very same invalid
                    # answer after a correction. Stop retrying that provider.
                    key = (
                        spec["id"],
                        issue,
                        hash(text.strip() if isinstance(text, str) else ""),
                    )
                    error = clean_output.ModelFailure(reason)
                    error.retryable = key not in rejected
                    rejected.add(key)
                    logger.info(
                        "Yunqi output rejected module=%s issue=%s repeated=%s",
                        slot,
                        issue,
                        not error.retryable,
                    )
                    raise error from None

                role = getattr(resp, "role", "assistant")
                if role == "err":
                    raise clean_output.ModelFailure(clean_output.diagnose(text or ""))
                if role != "assistant" or getattr(resp, "tools_call_name", None):
                    reject("tool")
                try:
                    content = parse(
                        slot, clean_output.checked_text(text), data, report=report
                    )
                except clean_output.ModelFailure as exc:
                    if exc.reason == "empty":
                        reject("blank", "empty")
                    raise
                except OutputProblem as exc:
                    reject(exc.issue)

                # JSON escapes can hide a standalone receipt until after schema validation.
                def inspect_field(field):
                    if isinstance(field, dict):
                        return {key: inspect_field(value) for key, value in field.items()}
                    if isinstance(field, list):
                        return [inspect_field(value) for value in field]
                    if isinstance(field, str) and (
                        "已送达主动消息" in field or "正文输出为空" in field
                    ):
                        return clean_output.checked_text(field)
                    return field

                parsed.update(inspect_field(content))
                if validate_output:
                    try:
                        validate_output(parsed)
                    except clean_output.ModelFailure as exc:
                        if exc.reason == "plan_coverage":
                            reject("plan_coverage", exc.reason)
                        if exc.reason == "format":
                            reject("schema")
                        raise
                    except Problem as exc:
                        if exc.code != 422:
                            raise
                        reject(
                            {
                                "plan": "plan_window",
                                "moment": "content",
                                "image_brief": "content",
                            }.get(slot, "schema")
                        )
                # A valid empty text is an intentional abstention for a proactive
                # line. Retrying it could turn a deliberate skip into a message.
                if slot == "moment" and not parsed["text"].strip():
                    reject("empty", "empty")

            try:
                await self.metered(
                    call,
                    invoke,
                    usage.normalize_usage,
                    deadline=max(deadline, 120)
                    if slot == "plan" and not trial
                    else deadline,
                    budget_until=budget_until,
                    before=before,
                    validate=validate,
                )
            except clean_output.ModelFailure as exc:
                # Some gateways expose the model but reject the optional flag.
                # Use the existing retry budget and meter each physical call.
                if optimized and (
                    exc.reason == "reasoning_blocked"
                    or option_rejected
                    and exc.reason in ("http_400", "http_422")
                ):
                    self._native_only.add(route_key)
                    exc.retryable = True
                raise
            return parsed

        pinned = bool(
            provider_id and not trial and slot in ("persona_profile", "persona_books")
        )
        # Include provider resolution, queueing, backoff and fallback in the
        # same budget, even for callers without their own timeout context.
        try:
            async with asyncio.timeout_at(budget_until):
                return await self.request(
                    cfg,
                    policy_slot if trial and policy_slot else slot,
                    attempt,
                    umo=umo,
                    override=provider_id if trial or pinned else "",
                    pinned=pinned,
                    report=report,
                )
        except TimeoutError:
            raise clean_output.ModelFailure("timeout") from None

    async def semantic(
        self,
        w: str,
        cfg: WorldConfig,
        query: str,
        docs: list[Row],
        contact: str,
        epoch: int,
        policy: int,
        *,
        check: Callable[[DB], None] | None = None,
    ) -> list[str]:
        """Use the host embedding provider and optional reranker only for approved world-book entries."""
        if (
            not docs
            or not query
            or not (
                self.configured(cfg, "embedding")[0]
                or self.policy(cfg, "embedding").fallback
            )
        ):
            return []

        def before(c: DB):
            if check:
                check(c)
            binding(c, w, epoch)
            ctx = access(c, w, contact, clock())
            ctx.require("semantic")
            ctx.require("reference")
            ctx.require("record")
            if ctx.version != policy:
                raise Problem("资料授权已变更。", 409)

        docs = docs[:24]
        texts = [r["title"] + " " + r["body"][:500] for r in docs]
        checks = SemanticOutput()

        async def embed(spec: Row) -> tuple[list[float], list[list[float]]]:
            # Provider vectors may have different dimensions and coordinate systems.
            obj = self.context.get_provider_by_id(spec["id"])
            keys = [
                digest(
                    w,
                    epoch,
                    contact,
                    policy,
                    spec["id"],
                    spec["model"],
                    r["id"],
                    r["revision"],
                )
                for r in docs
            ]
            now = time.monotonic()
            vectors = {
                i: self._vectors[k][1]
                for i, k in enumerate(keys)
                if k in self._vectors and self._vectors[k][0] > now
            }
            missing = [i for i in range(len(keys)) if i not in vectors]
            payload = [query[:300], *(texts[i] for i in missing)]
            result = []

            def validate(vec):
                result.extend(checks.embeddings(spec["id"], vec, len(payload)))
                width = len(result[0])
                stale = [i for i, v in vectors.items() if len(v) != width]
                if stale:
                    # A hot-swapped model can retain its ID. Evict only stale rows
                    # still owned by this attempt, then use the normal retry budget.
                    for i in stale:
                        current = self._vectors.get(keys[i])
                        if current and current[1] is vectors[i]:
                            del self._vectors[keys[i]]
                    checks.reject(spec["id"], "dimension")

            await self.metered(
                usage.Call(
                    w,
                    "embedding",
                    spec["id"],
                    spec["model"],
                    clock(),
                    estimate("".join(payload)),
                    contact=contact,
                ),
                lambda: obj.get_embeddings(payload),
                lambda _: usage.Usage(),
                before=before,
                deadline=12,
                validate=validate,
            )
            # A settings change during the network call must not repopulate an invalidated cache.
            await self.db.read(before)
            for i, v in zip(missing, result[1:], strict=True):
                vectors[i] = v
                self._vectors[keys[i]] = (time.monotonic() + 600, v)
                self._vectors.move_to_end(keys[i])
            while len(self._vectors) > 384:
                self._vectors.popitem(last=False)
            return result[0], [vectors[i] for i in range(len(keys))]

        query_vector, vectors = await self.request(cfg, "embedding", embed)

        ranks = sorted(
            ((math.sumprod(query_vector, v), i) for i, v in enumerate(vectors)),
            reverse=True,
        )
        best = [i for similarity, i in ranks[:6] if similarity >= 0.7]
        if best and (
            self.configured(cfg, "rerank")[0] or self.policy(cfg, "rerank").fallback
        ):
            selected = [texts[i] for i in best]

            async def rerank(spec: Row):
                ranker = self.context.get_provider_by_id(spec["id"])

                def validate(items):
                    checks.ranking(spec["id"], items, len(selected))

                return await self.metered(
                    usage.Call(
                        w,
                        "rerank",
                        spec["id"],
                        spec["model"],
                        clock(),
                        estimate(query + "".join(selected)),
                        contact=contact,
                    ),
                    lambda: ranker.rerank(query, selected, top_n=3),
                    lambda _: usage.Usage(),
                    before=before,
                    deadline=10,
                    validate=validate,
                )

            output = await self.request(cfg, "rerank", rerank)
            best = [best[r.index] for r in output]
        return [docs[i]["id"] for i in best[:3]]

    def clear(self) -> None:
        """Evict derived private vectors on policy changes."""
        self._vectors.clear()
