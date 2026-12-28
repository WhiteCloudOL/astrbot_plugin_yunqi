"""Cooperate with AstrBot's real request, decoration and success hooks."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from itertools import groupby
from typing import Any

from astrbot.api import logger
from astrbot.api.message_components import At, Image, Plain, Record, Reply

from ..domain import addressing
from ..domain.core import Problem, clock, digest
from ..domain.delivery import classify
from ..domain.expression import normalize_delivery, parse_speech
from ..domain.policy import Access, access, address
from ..jobs.sender import Sender
from ..runtime import INTAKE, TURN, Runtime
from ..services import output_settings
from ..services.bindings import binding
from ..services.conversation import Turn, stage_for
from ..services.delivery import MANAGED, PLAN, Halt, MessagePlan, host_reason

ACTIVE = "yunqi.host_first.v1"
DELIVERY = "yunqi.delivery.v1"
FINAL = "yunqi.host_final.v1"


@dataclass(slots=True, repr=False)
class _Final:
    """Bind a completed native turn to its final chain without copying the body."""

    size: int
    fingerprint: str
    buffered: bool
    result: Any = None

    def matches(self, body: str) -> bool:
        """Allow a buffered preamble only when the exact final answer follows."""
        return (self.buffered or len(body) == self.size) and digest(
            body[-self.size :]
        ) == self.fingerprint


class _SubmittedText(str):
    """Keep an optional in-process receipt out of AstrBot's extras diagnostics."""

    def __repr__(self) -> str:
        return "<submitted text>"


def _share(event: Any, result: Any, text: str = "") -> None:
    if result is not None and event.get_extra("yunjian.delivery.v1") is True:
        # Without a complete receipt the host chain is only a preamble or a prefix.
        event.set_extra(DELIVERY, (id(result), _SubmittedText(text)))


def _stream(event: Any, cfg: dict) -> bool:
    flag = event.get_extra("enable_streaming")
    return bool(
        flag
        if flag is not None
        else cfg.get("provider_settings", {}).get("streaming_response")
    )


async def before_stream(rt: Runtime, event: Any) -> None:
    """Choose complete generation only on a verified turn that Yunqi may present."""
    if event.get_extra("action_type") == "live":
        return
    future = event.get_extra(INTAKE)
    if not rt.enabled or not isinstance(future, asyncio.Future) or event.is_stopped():
        return
    try:
        async with asyncio.timeout(0.4):
            hit = await asyncio.shield(future)
            if not hit:
                return
            scope, arrival, ctx = hit
            if (
                not ctx.allows("reply")
                or not ctx.allows("reference")
                or arrival.command
                or arrival.umo != event.unified_msg_origin
                or event.get_extra("handlers_parsed_params")
            ):
                return
            profile, locked = await rt.db.read(
                lambda c: (
                    output_settings.resolve(
                        c,
                        "group" if scope.group else "private",
                        w=scope.world,
                        target=arrival.target,
                        ctx=ctx,
                    ),
                    addressing.direct(arrival)
                    and stage_for(arrival.text, bool(scope.group)) != "task"
                    and address(c, ctx).get("locked"),
                )
            )
    except TimeoutError:
        return
    cfg = rt.context.get_config(scope.umo)
    is_stream = _stream(event, cfg)
    if locked and is_stream and arrival.target.platform != "weixin_official_account":
        # A streamed first token cannot be changed after the platform accepts it.
        # Keep the configured presenter; only this turn needs a complete response.
        event.set_extra("enable_streaming", False)
    if arrival.target.platform == "weixin_official_account" or host_reason(
        cfg, profile.options, stream=is_stream
    ):
        return
    status = rt.delivery.speech.turn(event)
    if status.get("selected") or status.get("handled"):
        return
    if is_stream:
        event.set_extra("enable_streaming", False)
    event.set_extra(MANAGED, profile)


async def prepare(rt: Runtime, event: Any, arrival: Any, ctx: Access) -> str:
    """Use only a complete generation path and a real host-selected audience."""
    if event.get_extra("action_type") == "live":
        return ""
    turn = event.get_extra(TURN)
    cfg = rt.context.get_config(turn.scope.umo)
    if (
        arrival.target.platform == "weixin_official_account"
        or _stream(event, cfg)
        or event.get_extra(PLAN)
        or event.is_stopped()
    ):
        return ""
    channel = "group" if turn.scope.group else "private"
    profile = event.get_extra(MANAGED)
    if not profile:
        profile = await rt.db.read(
            lambda c: output_settings.resolve(
                c, channel, w=ctx.world, target=arrival.target, ctx=ctx
            )
        )
    if reason := host_reason(cfg, profile.options):
        logger.debug("Yunqi segmentation delegated channel=%s reason=%s", channel, reason)
        return ""
    scene = classify(
        turn.stage,
        turn.text,
        group=bool(turn.scope.group),
        active=False,
        image=bool(turn.subjects and any(t in turn.text for t in ("图", "看看", "照片"))),
    )
    plan = await rt.delivery.prepare(
        ident=digest("chat", ctx.world, turn.fingerprint),
        target=arrival.target,
        epoch=turn.scope.epoch,
        umo=turn.scope.umo,
        ctx=ctx,
        channel=channel,
        scene=scene,
        now=clock(),
        event=event,
        sender=arrival.user,
        explicit=event.message_str,
        profile=profile,
    )
    plan.safety = digest(cfg.get("content_safety", {}))
    event.set_extra(PLAN, plan)
    return plan.prompt


async def enforce_address(rt: Runtime, event: Any, response: Any = None) -> None:
    """Address the verified speaker before history, splitting and voice selection.

    Args:
        rt: Current runtime owning the intake.
        event: Original model turn, never a background or command event.
        response: Complete assistant response or None for a native result fallback.
    """
    turn = event.get_extra(TURN)
    if (
        not isinstance(turn, Turn)
        or not turn.locked_name
        or turn.activation != rt.activation
        or turn.handled
        or event.get_extra("action_type") == "live"
        or event.get_extra("_send_message_to_user_current_session_plain_texts")
        or event.unified_msg_origin != turn.scope.umo
    ):
        return
    if response is None:
        result = event.get_result()
        if (
            turn.address_checked
            or pending(event)
            or not result
            or not result.is_llm_result()
        ):
            return
        if getattr(result, "type", None) in (
            "reasoning",
            "tool_call",
            "agent_stats",
            "break",
            "audio_chunk",
        ):
            return
        owner = result
    else:
        if (
            getattr(response, "is_chunk", False)
            or getattr(response, "role", None) != "assistant"
        ):
            return
        turn.address_checked = True
        if getattr(response, "tools_call_name", None) or getattr(
            response, "tools_call_ids", None
        ):
            return
        owner = response.result_chain
    sender = str(event.get_sender_id())
    if owner is not None:
        if any(
            not isinstance(p, (Plain, At, Reply, Image))
            or (isinstance(p, At) and str(p.qq) != sender)
            for p in owner.chain
        ):
            return
        texts = [p.text for p in owner.chain if isinstance(p, Plain)]
    else:
        texts = [response.completion_text or ""]
    if not any(texts):
        return
    turn.address_checked = True
    s = turn.scope

    def current(c):
        binding(c, s.world, s.epoch)
        ctx = access(c, s.world, s.subject, clock())
        if (
            ctx.version != s.policy
            or not ctx.allows("reply")
            or ctx.contact["account_id"] != sender
            or ctx.contact["audience_id"] != s.audience
            or ctx.contact["person_id"] != s.person
        ):
            return False
        pref = address(c, ctx)
        return pref.get("locked") and pref["name"] == turn.locked_name

    try:
        if not await rt.db.read(current) or turn.activation != rt.activation:
            return
    except Problem:
        return
    plan = event.get_extra(PLAN)
    caps = plan.controls if isinstance(plan, MessagePlan) else None
    updated = addressing.apply_address(texts, turn.locked_name, caps)
    if updated == texts:
        return
    if owner is None:
        response.completion_text = updated[0]
    else:
        positions = (i for i, item in enumerate(owner.chain) if isinstance(item, Plain))
        for index, before, after in zip(positions, texts, updated, strict=True):
            if before != after:
                owner.chain[index] = Plain(after)


def clean(rt: Runtime, event: Any, resp: Any) -> None:
    """Strip controls in place before AstrBot appends the original assistant message."""
    p = event.get_extra(PLAN)
    if (
        not isinstance(p, MessagePlan)
        or p.phase not in ("chosen", "cancelled")
        or getattr(resp, "is_chunk", False)
        or getattr(resp, "role", "") != "assistant"
        or rt.delivery.speech.turn(event).get("handled")
    ):
        return
    p.original.clear()
    if resp.result_chain:
        # A control can span adjacent Plain components. Never cross an image,
        # mention or other component, nor modify objects shared with a tool.
        cleaned = []
        changed = False
        for plain, group in groupby(
            resp.result_chain.chain, lambda c: isinstance(c, Plain)
        ):
            if not plain:
                cleaned.extend(group)
                continue
            parts = list(group)
            source = "".join(part.text for part in parts)
            raw = normalize_delivery(source)
            visible = parse_speech(raw, p.controls).visible
            if visible == source:
                cleaned.extend(parts)
                p.original.extend((part.text, part.text) for part in parts)
                continue
            changed = True
            if visible.strip():
                cleaned.append(Plain(visible))
                p.original.append((visible, raw))
        if changed:
            if all(isinstance(part, (At, Reply)) for part in cleaned):
                cleaned.clear()
            resp.result_chain.chain = cleaned
    else:
        raw = resp.completion_text
        if isinstance(raw, str):
            raw = normalize_delivery(raw)
            resp.completion_text = parse_speech(raw, p.controls).visible
            if resp.completion_text.strip():
                p.original.append((resp.completion_text, raw))
    if getattr(resp, "tools_call_name", None):
        p.original.clear()


async def discard(rt: Runtime, event: Any) -> None:
    """Release an empty or failed model turn without triggering speech.

    Args:
        rt: Current delivery owner.
        event: Accepted conversation event, if managed by Yunqi.
    """
    plan = event.get_extra(PLAN)
    if isinstance(plan, MessagePlan) and plan.phase == "chosen":
        plan.original.clear()
        plan.cancelled.set()
        await rt.delivery.end(plan, "cancelled")


async def done(rt: Runtime, event: Any, run_context: Any, response: Any) -> None:
    """Capture the committed conversation leaf while the host still owns its session lock."""
    turn = event.get_extra(TURN)
    owner = getattr(run_context, "context", None)
    if (
        isinstance(turn, Turn)
        and turn.activation == rt.activation
        and getattr(owner, "event", None) is event
        and getattr(getattr(owner, "agent_session", None), "runtime", None) == "astrbot"
        and getattr(owner, "send_to_user", False)
        and getattr(run_context, "run_end_reason", None) == "completed"
        and getattr(response, "role", None) == "assistant"
        and not getattr(response, "is_chunk", False)
        and not getattr(response, "tools_call_name", None)
    ):
        chain = getattr(response, "result_chain", None)
        text = (
            "".join(item.text for item in chain.chain if isinstance(item, Plain))
            if chain
            else response.completion_text or ""
        )
        if text:
            settings = rt.context.get_config(turn.scope.umo).get("provider_settings", {})
            event.set_extra(
                FINAL,
                _Final(
                    len(text),
                    digest(text),
                    bool(settings.get("buffer_intermediate_messages")),
                ),
            )
    p = event.get_extra(PLAN)
    if not isinstance(p, MessagePlan) or p.phase not in ("chosen", "cancelled"):
        return
    if getattr(run_context, "run_end_reason", "") in ("cancelled", "error"):
        p.cancelled.set()
        await rt.delivery.end(p, "cancelled")
        return
    if p.original:
        p.snapshot = await rt.delivery.history.capture(event, run_context, response)
        p.final_ready = True
    elif p.phase == "chosen":
        # A tool-only or media-only completion has no segmentable reply. It
        # must not retain an outstanding plan until the long generation TTL.
        await rt.delivery.end(p, "delegated")


def pending(event: Any) -> bool:
    """Skip tool preambles and host failures, including unsegmented native replies."""
    plan = event.get_extra(PLAN)
    if isinstance(plan, MessagePlan) and plan.phase == "chosen" and not plan.final_ready:
        _share(event, event.get_result())
        return True
    if (
        isinstance(event.get_extra(TURN), Turn)
        and event.get_extra("_agent_chat_model") is not None
    ):
        final, result = event.get_extra(FINAL), event.get_result()
        if not final or not result:
            _share(event, result)
            return True
        if final.result is not result:
            text = "".join(part.text for part in result.chain if isinstance(part, Plain))
            if not final.matches(text):
                _share(event, result)
                return True
            # The native decorator applies its mention, prefix or segmentation
            # to this same object before the success hook runs.
            final.result = result
    return False


def _delegate(event: Any, p: MessagePlan, result: Any, cfg: dict) -> bool:
    if (
        event.is_stopped()
        or event.get_extra("_send_message_to_user_current_session_plain_texts")
        or any(isinstance(item, Record) for item in result.chain)
        or host_reason(cfg, p.options, stream=_stream(event, cfg))
    ):
        return True
    texts = [item.text for item in result.chain if isinstance(item, Plain)]
    if not p.original or texts != [visible for visible, _ in p.original]:
        return True
    length = sum(len(t) for t in texts)
    if not length or length > 50000 or len(result.chain) > 96:
        return True
    if any(
        getattr(item, "type", "") in ("Node", "Nodes", "Forward", "Json")
        for item in result.chain
    ):
        return True
    render = getattr(result, "use_t2i_", None)
    if (render or (render is None and cfg.get("t2i"))) and length > max(
        50, int(cfg.get("t2i_word_threshold", 150))
    ):
        return True
    if p.target.platform == "aiocqhttp" and length > int(
        cfg.get("platform_settings", {}).get("forward_threshold", 100000)
    ):
        return True
    return False


async def decorate(rt: Runtime, event: Any) -> None:
    """Hand the first unit to the native responder only after its content-check stage."""
    p = event.get_extra(PLAN)
    result = event.get_result()
    if (
        not isinstance(p, MessagePlan)
        or p.phase not in ("chosen", "cancelled")
        or not result
        or not result.is_llm_result()
        or getattr(result, "type", None)
        in ("reasoning", "tool_call", "agent_stats", "break", "audio_chunk")
    ):
        return
    cfg = rt.context.get_config(p.umo)
    status = rt.delivery.speech.turn(event)
    if (
        (p.stopped or p.phase == "cancelled")
        and p.original
        and not status.get("handled")
        and not any(isinstance(item, Record) for item in result.chain)
        and [item.text for item in result.chain if isinstance(item, Plain)]
        == [item[0] for item in p.original]
    ):
        result.chain.clear()
        try:
            await rt.delivery.history.trim(p.snapshot, "")
        finally:
            await rt.delivery.end(p, "cancelled")
        return
    if (
        status.get("handled")
        or status.get("selected")
        or (status.get("claimed") and not status.get("ours"))
        or _delegate(event, p, result, cfg)
    ):
        await rt.delivery.end(p, "delegated")
        return
    marker = iter(p.original)
    components = [
        Plain(next(marker)[1]) if isinstance(part, Plain) else part for part in result.chain
    ]
    platform = cfg.get("platform_settings", {})
    first_text = bool(
        platform.get("reply_with_quote")
        or platform.get("reply_prefix")
        or (p.group and platform.get("reply_with_mention"))
        or event.get_extra("_llm_reasoning_content")
    )
    sender = Sender(rt.delivery, p, event=event)
    try:
        p.build(components, first_text=first_text)
        await rt.delivery.acquire(p)
        await sender.start()
        first = await sender.next_chain(0)
        if not first:
            raise Halt()
        result.chain[:] = first
        rt.delivery.handoff(p)
        event.set_extra(ACTIVE, result)
        _share(event, result)
    except BaseException as exc:
        # A stopped or stale plan must not fall through to the host with the full reply.
        result.chain.clear()
        try:
            await rt.delivery.history.trim(p.snapshot, "")
        finally:
            await rt.delivery.end(p, sender.incomplete())
        if not isinstance(exc, Halt):
            raise


@dataclass(slots=True, repr=False)
class Evidence:
    text: str
    image: bool
    partial: bool


async def resume(rt: Runtime, event: Any) -> Evidence | None:
    """Only the native first-unit success hook can advance the remaining positions."""
    p = event.get_extra(PLAN)
    first = event.get_extra(ACTIVE)
    if not isinstance(p, MessagePlan) or first is None:
        return None
    if p.phase != "host" or first is not event.get_result():
        return Evidence("", False, True)
    event.set_extra(ACTIVE, None)
    p.phase = "sending"
    sender = Sender(rt.delivery, p, event=event)
    turn = event.get_extra(TURN)
    state = "unknown"
    confirmed = ""
    try:
        if p.parts[0].kind != "voice":
            if not all(
                any(item is other for other in first.chain)
                for item in p.parts[0].components
                if not isinstance(item, (At, Reply))
            ):
                return Evidence("", False, True)
            # A later decorator can mutate the original Plain in place, without
            # changing its identity. Never resume a replaced or blocked reply.
            header = p.parts[0]
            actual = "".join(
                item.text for item in header.components if isinstance(item, Plain)
            )
            prefix = (
                rt.context.get_config(p.umo)
                .get("platform_settings", {})
                .get("reply_prefix")
                or ""
            )
            expected = (header.visible, prefix + header.visible)
            if actual not in expected and actual.removeprefix("\n") not in expected:
                return Evidence("", False, True)
            confirmed = actual
        elif first.chain:
            return Evidence("", False, True)
        await sender.record(0, "submitted")
        state = await sender.deliver(1)
    except asyncio.CancelledError:
        state = sender.incomplete()
        raise
    finally:
        sent = [s for s in p.parts if s.status == "submitted" and not s.copy]
        try:
            if state not in ("submitted", "unknown"):
                await rt.delivery.history.trim(
                    p.snapshot, "\n\n".join(s.original for s in sent if s.original)
                )
        finally:
            p.original.clear()
            await rt.delivery.end(p, state)
    image = any(
        isinstance(item, Image) and str(id(item)) == turn.proof
        for s in sent
        for item in s.components
    )
    text = "\n\n".join(s.visible for s in sent if s.visible)
    if (
        event.get_extra("yunjian.delivery.v1") is True
        and state == "submitted"
        and len(sent) == len(p.parts)
        and text
        and all(
            part.kind != "voice"
            and all(isinstance(item, (Plain, At, Reply)) for item in part.components)
            for part in sent
        )
        and all(isinstance(item, (Plain, At, Reply)) for item in first.chain)
        and "".join(item.text for item in first.chain if isinstance(item, Plain))
        == confirmed
    ):
        _share(event, first, text)
    return Evidence(text, image, state != "submitted")
