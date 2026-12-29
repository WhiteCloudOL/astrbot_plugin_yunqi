"""Shared sequential transport for ordinary replies and reserved background messages."""

from __future__ import annotations

import asyncio
import contextvars
import time
from collections.abc import Awaitable, Callable
from typing import Any

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Record

from ..adapters.speech import Voice
from ..domain.core import Problem, clock, digest
from ..host import supported_event
from ..services import receipts
from ..services.delivery import Delivery, Halt, MessagePlan, host_reason
from ..storage.database import DB


async def moderate(context: Any, plan: MessagePlan, body: str) -> None:
    """Apply the response filters of the original host profile before background delivery."""
    plan.safety = await check_text(context, plan.umo, body, local_only=plan.single)


async def check_text(
    context: Any, umo: str, body: str, *, local_only: bool = False, relay: bool = False
) -> str:
    """Check the destination profile and return a stamp for the final submission.

    Args:
        context: Host API used to resolve the destination's effective profile.
        umo: Verified session receiving the plain text.
        body: Complete outgoing message including any sender attribution.
        local_only: Reject a required external check for private memory content.
        relay: Treat user-supplied text as input even if response checks are off.

    Returns:
        Digest of the exact content safety configuration reviewed.

    Raises:
        Halt: A required filter could not run or rejected the text.
    """
    cfg = context.get_config(umo).get("content_safety", {})
    stamp = digest(cfg)
    if not cfg or (not relay and not cfg.get("also_use_in_response")):
        return stamp
    if local_only and cfg.get("baidu_aip", {}).get("enable"):
        raise Halt()

    def allowed() -> bool:
        from astrbot.core.pipeline.content_safety_check.strategies.strategy import (
            StrategySelector,
        )

        selector = StrategySelector(cfg)
        expected = sum(
            int(bool(cfg.get(name, {}).get("enable")))
            for name in ("internal_keywords", "baidu_aip")
        )
        return len(selector.enabled_strategies) == expected and selector.check(body)[0]

    async with asyncio.timeout(8):
        if not await asyncio.to_thread(allowed):
            raise Halt()
    return stamp


class Sender:
    """One ordered lane. Only a native first-message success hook may resume its tail."""

    def __init__(
        self,
        manager: Delivery,
        plan: MessagePlan,
        *,
        event: Any = None,
        verify: Callable[[DB], None] | None = None,
        now: Callable[[], int] = clock,
    ):
        self.manager = manager
        self.rt = manager.rt
        self.plan = plan
        self.event = event
        self.result = event.get_result() if event is not None else None
        self.verify = verify
        self.now = now

    async def _interruptible[T](self, operation: Awaitable[T]) -> T:
        p = self.plan
        work = asyncio.ensure_future(operation)
        signals = [
            asyncio.create_task(sig.wait()) for sig in (p.cancelled, p.signal) if sig
        ]
        try:
            done, _ = await asyncio.wait(
                [work, *signals], return_when=asyncio.FIRST_COMPLETED
            )
            if work in done:
                return work.result()
            raise Halt()
        finally:
            for task in [work, *signals]:
                if not task.done():
                    task.cancel()
            await asyncio.gather(work, *signals, return_exceptions=True)

    def _check(self, c: DB, voice: bool = False) -> None:
        p = self.plan
        if not self.rt.enabled or p.stopped:
            raise Halt()
        current = p.validate(c, self.now())
        if self.verify:
            self.verify(c)
        if voice:
            if self.rt.model_guard() or receipts.prohibited(
                c, current, p.options, bool(p.job), self.now(), plan=p.ident
            ):
                raise Problem("本次语音已不符合条件。", 403)

    async def live(self) -> None:
        """Discard the stale event config when resolving a fresh login, policy and persona."""
        p = self.plan
        if not self.rt.enabled or p.stopped or p.target.platform == "webchat":
            raise Halt()
        if self.event:
            if (
                not supported_event(self.event)
                or self.event.get_result() is not self.result
                or self.event.is_stopped()
                or self.event.get_extra("agent_stop_requested")
                or self.event.unified_msg_origin != p.umo
            ):
                raise Halt()
            status = self.manager.speech.turn(self.event)
            if (
                status.get("selected")
                or status.get("handled")
                or (status.get("claimed") and not status.get("ours"))
            ):
                raise Halt()

        async def current():
            cfg = self.rt.context.get_config(p.umo)
            if p.safety and digest(cfg.get("content_safety", {})) != p.safety:
                return False
            if p.job:
                return not self.rt.guard() and await self.rt.identity.can_send(
                    p.target, p.umo, p.group
                )
            if host_reason(cfg, p.options):
                return False
            return p.target == await self.rt.identity.selected(
                p.target.adapter, p.target.bot_account, p.umo, p.group
            )

        async with asyncio.timeout(5):
            allowed = await asyncio.create_task(current(), context=contextvars.Context())
        if not allowed or p.stopped:
            raise Halt()

    async def start(self) -> None:
        """Record all presentation positions while holding the conversation lock."""
        p = self.plan
        if not p.lock or not p.parts:
            raise Halt()
        await self.live()

        def create(c: DB):
            self._check(c)
            receipts.begin(
                c,
                p.ident,
                p.parts,
                p.voice.primary.name if p.voice else "",
                self.now(),
                p.reason,
            )

        await self.rt.db.write(create)
        p.phase = "sending"
        logger.info(
            "Yunqi segment plan trace=%s channel=%s scene=%s source=%s mode=%s parts=%d voice=%d voice_reason=%s",
            p.ident[:8],
            p.profile.channel,
            p.scene,
            "proactive" if p.job else "chat",
            p.options.mode,
            len(p.parts),
            sum(part.kind == "voice" for part in p.parts),
            p.reason or "none",
        )

    async def _voice(self, index: int) -> tuple[list | None, Voice | None]:
        p = self.plan
        part = p.parts[index]
        started = 0.0

        async def permit(voice: Voice):
            nonlocal started
            await self.live()

            def reserve(c: DB):
                self._check(c, True)
                receipts.synthesizing(
                    c,
                    p.ident,
                    index,
                    len(part.visible.strip()),
                    voice.name,
                    retry=bool(started),
                )

            await self.rt.db.write(reserve)
            if not started:
                started = time.monotonic()
            if p.stopped:
                raise Halt()

        async def synthesize():
            if not p.voice:
                raise Halt()
            clip, used = await self.manager.speech.render(
                p.voice,
                p.options,
                part.spoken,
                p.umo,
                p.group,
                permit,
                event=self.event,
                ctx=p.ctx,
                trace=p.ident,
                epoch=p.epoch,
                validate=lambda c: self._check(c, True),
            )
            # Transfer the lease before a simultaneous interruption can win the wait.
            p.clip = clip
            return clip, used

        try:
            await self.rt.db.read(lambda c: self._check(c, True))
            clip, used = await self._interruptible(synthesize())
        except (Halt, asyncio.CancelledError):
            raise
        except Exception as exc:
            fallback = p.options.fallback == "text"
            ms = round(1000 * (time.monotonic() - started)) if started else 0
            await self.rt.db.write(
                lambda c: receipts.synthesized(
                    c,
                    p.ident,
                    index,
                    ms,
                    0,
                    fallback=fallback and not part.copy,
                    skipped=not started,
                )
            )
            logger.warning(
                "Yunqi segment speech fallback trace=%s part=%d/%d elapsed_ms=%d action=%s error=%s",
                p.ident[:8],
                index + 1,
                len(p.parts),
                ms,
                ("skip" if part.copy else "text") if fallback else "stop",
                type(exc).__name__,
            )
            if not fallback:
                raise Halt() from None
            if part.copy:
                await self.rt.db.write(
                    lambda c: receipts.transition(
                        c, p.ident, index, "cancelled", self.now()
                    )
                )
                part.status = "cancelled"
                return None, None
            part.kind = "text"
            return part.components, None
        ms = round(1000 * (time.monotonic() - started))
        await self.rt.db.write(
            lambda c: receipts.synthesized(c, p.ident, index, ms, clip.duration_ms)
        )
        logger.debug(
            "Yunqi segment speech ready trace=%s part=%d/%d elapsed_ms=%d audio_ms=%d",
            p.ident[:8],
            index + 1,
            len(p.parts),
            ms,
            clip.duration_ms,
        )
        return [Record.fromFileSystem(str(clip.path))], used

    async def next_chain(self, index: int) -> list | None:
        """Wait, render, then record intent directly before one adapter invocation."""
        p = self.plan
        part = p.parts[index]
        if part.status != "pending" or p.stopped:
            raise Halt()
        logger.debug(
            "Yunqi segment pending trace=%s part=%d/%d kind=%s chars=%d delay=%.2fs",
            p.ident[:8],
            index + 1,
            len(p.parts),
            part.kind,
            len(part.visible),
            part.delay,
        )
        if part.delay:
            await self._interruptible(asyncio.sleep(part.delay))
        if p.stopped:
            raise Halt()
        components, used = (
            await self._voice(index) if part.kind == "voice" else (part.components, None)
        )
        if components is None:
            return None
        await self.live()
        if part.kind == "voice":
            if not p.voice or not used:
                raise Halt()
            await self.manager.speech.verify(
                p.voice, used, p.options, p.umo, p.group, p.ctx.config, event=self.event
            )

        def submit(c: DB):
            self._check(c, part.kind == "voice")
            receipts.transition(c, p.ident, index, "submitting", self.now())

        await self.rt.db.write(submit)
        if p.stopped:
            await self.record(index, "failed")
            raise Halt()
        part.status = "submitting"
        return components

    async def record(self, index: int, status: str) -> None:
        """Advance only one submitted position and release its private temporary asset."""
        p = self.plan
        p.parts[index].status = status
        try:
            await self.rt.db.write(
                lambda c: receipts.transition(c, p.ident, index, status, self.now())
            )
            part = p.parts[index]
            report = logger.info if status == "submitted" else logger.warning
            report(
                "Yunqi segment send trace=%s part=%d/%d kind=%s chars=%d delay=%.2fs state=%s",
                p.ident[:8],
                index + 1,
                len(p.parts),
                part.kind,
                len(part.visible),
                part.delay,
                status,
            )
        finally:
            if p.clip:
                await self.manager.audio.release(p.clip)
                p.clip = None

    async def deliver(self, start: int = 0) -> str:
        """Send the remainder in order, never retrying a remote attempt of uncertain outcome."""
        p = self.plan
        for i in range(start, len(p.parts)):
            try:
                parts = await self.next_chain(i)
                if parts is None:
                    continue
                async with asyncio.timeout(25):
                    if self.event is None:
                        result = await self.rt.context.send_message(
                            p.umo, MessageChain(chain=parts)
                        )
                        state = (
                            "submitted"
                            if result is True
                            else "failed"
                            if result is False
                            else "unknown"
                        )
                    else:
                        base = self.event.get_result()
                        if base is None or base is not self.result:
                            await self.record(i, "failed")
                            return self.incomplete()
                        result = await self.event.send(base.derive(parts))
                        state = "failed" if result is False else "submitted"
                await self.record(i, state)
                if state != "submitted":
                    return self.incomplete()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not isinstance(exc, (Halt, Problem)):
                    self.rt._warn(exc)
                return self.incomplete()
        return "submitted"

    def incomplete(self) -> str:
        """Partial or uncertain results must consume, never renew, a submission right."""
        statuses = {part.status for part in self.plan.parts}
        if statuses.intersection(("submitting", "unknown")):
            return "unknown"
        if statuses == {"submitted"}:
            return "submitted"
        if "submitted" in statuses:
            return "partial"
        return "failed" if "failed" in statuses else "cancelled"
