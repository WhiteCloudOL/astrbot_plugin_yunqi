"""Arbitrate one output owner and one durable decision per actual conversational turn."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from astrbot.api import logger
from astrbot.api.message_components import At, Image, Reply

from ..adapters.audio import AudioClip, AudioFiles
from ..adapters.host_history import HostHistory, Snapshot
from ..adapters.speech import Speech, VoiceRoute
from ..domain.core import Target, clock
from ..domain.delivery import Output
from ..domain.policy import Access, access, relation
from ..domain.segments import Segment, compose
from ..storage.database import DB
from . import life, output_settings, receipts
from .bindings import audience_target

PLAN = "yunqi.output.v1"
MANAGED = "yunqi.complete.v1"
STOP = re.compile(
    r"^(?:/云栖\s*)?(?:(?:请|先|你|给我|马上|现在|这次|本轮|麻烦)\s*)*"
    r"(?:(?:停(?:一下|止|下|了)?|暂停|取消)(?=$|[\s，。！!？，,.?~～]|吧|啊|呀|哦|哈|啦|一下|发送|回复|输出|说话|朗读|生成|语音|这条|本轮)"
    r"|别(?:再|继续)?(?:发|说|读|念|回复)|不要(?:再|继续)?(?:发|说|回复)|够了|打住|闭嘴|stop\b)",
    re.I,
)
NO_VOICE = re.compile(
    r"(?:别|不要|不用|不想|关闭|拒绝|停止|无需|取消).{0,10}(?:语音|声音|朗读|念出)|(?:只发|只用|改用|请用)(?:文字|文本)|(?:no |don't |stop ).{0,10}(?:voice|audio|speak|read)",
    re.I,
)
REQUEST_VOICE = re.compile(
    r"语音(?:回复|说|读)|发.{0,4}语音|用语音|朗读|念给我|听.{0,6}声音|read aloud|send voice",
    re.I,
)


def host_reason(config: Any, options: Output, *, stream: bool = False) -> str:
    """Native splitting, streaming or TTS cannot be disabled safely in a late decorator."""
    if options.owner in ("host", "proactive_only") or options.mode == "host":
        return "保留 AstrBot 的回复方式"
    if options.mode == "off" and not options.automatic(False):
        return "消息分段和自动语音均未接管"
    if config.get("platform_settings", {}).get("segmented_reply", {}).get("enable"):
        return "AstrBot 分段已启用，沿用 AstrBot 的回复方式"
    tts = config.get("provider_tts_settings", {})
    try:
        enabled = float(tts.get("trigger_probability", 1)) > 0
    except (ValueError, TypeError):
        enabled = True
    if tts.get("enable") and enabled:
        return "AstrBot 概率语音已启用，沿用 AstrBot 的回复方式"
    if options.stream == "host" and stream:
        return "沿用 AstrBot 流式回复"
    return ""


class Halt(Exception):
    """Further submissions are no longer allowed."""


@dataclass(slots=True, repr=False)
class MessagePlan:
    ident: str
    target: Target
    epoch: int
    umo: str
    group: str
    sender: str
    ctx: Access
    profile: output_settings.Resolved
    scene: str
    job: str = ""
    purpose: str = ""
    single: bool = False
    message_id: str = ""
    relation: str = "normal"
    energy: int | None = None
    selected: bool = False
    reason: str = ""
    voice: VoiceRoute | None = None
    cancelled: asyncio.Event = field(default_factory=asyncio.Event)
    signal: asyncio.Event | None = None
    parts: list[Segment] = field(default_factory=list)
    original: list[tuple[str, str]] = field(default_factory=list)
    snapshot: Snapshot | None = None
    final_ready: bool = False
    settled: asyncio.Event = field(default_factory=asyncio.Event)
    clip: AudioClip | None = None
    timer: asyncio.TimerHandle | None = None
    host_watch: tuple[asyncio.Task, Callable[[asyncio.Task], None]] | None = None
    lock: asyncio.Lock | None = None
    phase: str = "chosen"
    safety: str = ""

    @property
    def options(self) -> Output:
        """Resolve policy only once for presentation; recheck its version before every effect."""
        if self.single:
            return Output(mode="off", owner="host", limit=1, omit_period=False)
        return self.profile.options

    @property
    def key(self) -> tuple[str, str, str]:
        """Serialize all members of a real group, even when the host uses per-member UMOs."""
        return (
            self.target.adapter,
            self.target.bot_account,
            "g:" + self.group if self.group else self.umo,
        )

    @property
    def stopped(self) -> bool:
        """Combine host cancellation and local interruption."""
        return self.cancelled.is_set() or bool(self.signal and self.signal.is_set())

    @property
    def prompt(self) -> str:
        """Produce a single nonpersistent pair of format and optional voice instructions."""
        if self.single:
            return ""
        return self.options.prompt(self.scene, selected=self.selected, caps=self.controls)

    @property
    def controls(self) -> dict:
        """Never introduce controls that have not been negotiated for this turn."""
        return self.voice.primary.controls(self.options) if self.voice else {}

    def build(self, components: list[Any], *, first_text: bool = False) -> None:
        """Derive the same component presentation for background and ordinary messages."""
        self.parts = compose(
            components,
            self.options,
            scene=self.scene,
            selected=self.selected,
            caps=self.controls,
            relation=self.relation,
            energy=self.energy,
            first_text=first_text,
        )
        if not self.parts or (
            self.single and (len(self.parts) != 1 or self.parts[0].kind != "text")
        ):
            raise Halt()

    @property
    def submitted_dialogue(self) -> str:
        """Project only the confirmed content into native conversation history."""
        lines: list[str] = []
        for index, part in enumerate(self.parts):
            if part.status != "submitted":
                continue
            caption_sent = (
                part.copy
                and index > 0
                and self.parts[index - 1].status == "submitted"
                and self.parts[index - 1].visible == part.visible
            )
            if part.visible and not caption_sent:
                lines.append(part.visible)
            if any(isinstance(component, Image) for component in part.components):
                lines.append("[发送了图片]")
        return "\n".join(lines)

    def validate(self, c: DB, now: int) -> Access:
        """Read fresh permission, binding and output versions before a side effect."""
        w = self.ctx.world
        if self.stopped or self.target != audience_target(
            c, w, self.ctx.contact["audience_id"], self.epoch
        ):
            raise Halt()
        ctx = access(c, w, self.ctx.contact["id"], now)
        if ctx.version != self.ctx.version or (
            not self.job and not (ctx.allows("reply") and ctx.allows("reference"))
        ):
            raise Halt()
        if (
            self.profile.version
            != output_settings.resolve(
                c, self.profile.channel, w=w, target=self.target, ctx=ctx
            ).version
        ):
            raise Halt()
        return ctx


class Delivery:
    """Life-cycle owner for conversation lanes, cancellation signals and speech resources."""

    def __init__(self, rt: Any):
        self.rt = rt
        self.audio = AudioFiles(rt.root)
        self.speech = Speech(rt.owner, rt.providers, self.audio)
        self.history = HostHistory(rt.context)
        self._plans: dict[str, MessagePlan] = {}
        self._locks: dict[tuple[str, str, str], asyncio.Lock] = {}
        self._tasks: set[asyncio.Task] = set()
        self._closing = False

    async def prepare(
        self,
        *,
        ident: str,
        target: Target,
        epoch: int,
        umo: str,
        ctx: Access,
        channel: str,
        scene: str,
        now: int,
        job: str = "",
        purpose: str = "",
        single: bool = False,
        event: Any = None,
        sender: str = "",
        explicit: str = "",
        profile: output_settings.Resolved | None = None,
    ) -> MessagePlan:
        """Admit a plan before adding any local instructions to a generation request."""
        if self._closing or not ctx.contact["platform_enabled"] or not self.rt.enabled:
            raise Halt()
        w = ctx.world
        if profile is None:
            profile = await self.rt.db.read(
                lambda c: output_settings.resolve(c, channel, w=w, target=target, ctx=ctx)
            )
        plan = MessagePlan(
            ident,
            target,
            epoch,
            umo,
            ctx.contact["group_id"] or "",
            sender,
            ctx,
            profile,
            scene,
            job,
            purpose,
            single,
        )
        opts = plan.options
        opts.validate_range()
        blocked = "single" if single else "paused" if self.rt.model_guard() else ""
        if event:
            from astrbot.core.utils.active_event_registry import active_event_registry

            plan.message_id = str(event.message_obj.message_id or "")
            plan.signal = active_event_registry.get_background_stop_signal(event)
            status = self.speech.turn(event)
            if (
                status.get("handled")
                or status.get("selected")
                or (status.get("claimed") and not status.get("ours"))
            ):
                raise Halt()
            if status.get("probability_active") or (
                status and REQUEST_VOICE.search(explicit)
            ):
                blocked = "host"
            if status.get("opt_out") or NO_VOICE.search(explicit):
                blocked = "user"
        if target.platform in ("weixin_official_account", "misskey", "matrix"):
            blocked = blocked or "platform"
        elif scene in ("serious", "long"):
            blocked = blocked or "formal"

        def choose(c: DB):
            current = plan.validate(c, now)
            info = (
                relation(c, current.contact)["attitude"]
                if not single
                and current.contact["person_id"]
                and current.allows("relation")
                and current.allows("reference")
                else {}
            )
            energy = (
                life.state(c, w, now)["energy"]
                if opts.state_pace and not single and "feeling" in current.config.features
                else None
            )
            why = blocked or receipts.prohibited(c, current, opts, bool(job), now)
            probability = receipts.chance(opts, purpose, info.get("key", ""))
            return (
                receipts.decide(
                    c,
                    ident,
                    current,
                    channel,
                    job,
                    epoch,
                    profile.version,
                    now,
                    probability,
                    why,
                ),
                info.get("tone", "normal"),
                energy,
            )

        # Resolving a profile can yield. Claim the slot after that read and
        # before deciding, so cancellation always has a single cleanup owner.
        if (
            self._closing
            or not self.rt.enabled
            or ident in self._plans
            or len(self._plans) >= 512
        ):
            raise Halt()
        self._plans[ident] = plan
        try:
            (
                (plan.selected, plan.reason),
                plan.relation,
                plan.energy,
            ) = await self.rt.db.write(choose)
            if self._closing or plan.stopped:
                raise Halt()
            # Model execution can include several tool rounds. Delivery TTL starts at queue entry.
            plan.timer = asyncio.get_running_loop().call_later(900, self._expire, plan)
            if plan.selected:
                try:
                    plan.voice = await self.speech.lookup(opts, umo, plan.group, ctx.config)
                    if (
                        event
                        and not plan.stopped
                        and not self.speech.claim(
                            event, breeze=plan.voice.primary.is_breeze
                        )
                    ):
                        plan.selected, plan.reason, plan.voice = False, "host", None
                except Exception:
                    plan.selected, plan.reason = False, "unavailable"
                if self._closing or plan.stopped:
                    raise Halt()
            return plan
        except (asyncio.CancelledError, Halt):
            await self.end(plan, "deferred" if job else "cancelled")
            raise
        except Exception:
            # A rejected database decision may belong to a different attempt.
            await self.end(plan, "deferred")
            raise

    def observe(self, event: Any) -> None:
        """Only targeted dialogue, explicit stop or a relevant platform notice interrupts a lane."""
        if not self._plans:
            return
        raw = getattr(event.message_obj, "raw_message", None)
        raw = raw if isinstance(raw, dict) else {}
        adapter = str(event.get_platform_id() or "")
        group = str(raw.get("group_id") or event.get_group_id() or "")
        user = str(raw.get("user_id") or event.get_sender_id() or "")
        umo = str(event.unified_msg_origin)
        message = str(event.message_str or "").strip()
        notice = raw.get("notice_type", "")
        components = event.get_messages() or []
        for plan in tuple(self._plans.values()):
            if plan.target.adapter != adapter or plan.group != group:
                continue
            if (
                plan.target.platform == "aiocqhttp"
                and "self_id" in raw
                and str(raw["self_id"]) != plan.target.bot_account
            ):
                continue
            if not group and umo != plan.umo:
                continue
            if notice:
                if (
                    notice in ("group_recall", "friend_recall")
                    and plan.message_id
                    and str(raw.get("message_id")) == plan.message_id
                ) or (
                    notice in ("group_ban", "group_decrease")
                    and user in (plan.target.bot_account, plan.sender)
                    and not (
                        notice == "group_ban"
                        and (
                            raw.get("sub_type") == "lift_ban"
                            or raw.get("duration") in (0, "0")
                        )
                    )
                ):
                    plan.cancelled.set()
                continue
            if not user or user == plan.target.bot_account:
                continue
            direct = (
                not group
                or user == plan.sender
                or any(
                    isinstance(m, Reply)
                    and (
                        str(m.id) == plan.message_id
                        or str(m.sender_id) == plan.target.bot_account
                    )
                    or isinstance(m, At)
                    and str(m.qq) == plan.target.bot_account
                    for m in components
                )
            )
            if not direct:
                continue
            mode = plan.options.interruption
            stop = bool(STOP.search(message) or NO_VOICE.search(message))
            acknowledgement = bool(
                re.fullmatch(
                    r"(?:嗯嗯?|收到|好[的呀哒]?|在听|继续|可以|了解|[👍👌])(?:[～~!！。]*?)",
                    message,
                )
            )
            if (
                stop
                or plan.job
                or mode == "stop"
                or (mode == "smart" and plan.phase != "chosen" and not acknowledgement)
            ):
                plan.cancelled.set()

    def invalidate(self, world: str = "", *, layer: str = "", channel: str = "all") -> None:
        """Propagate hot policy changes to current waits and pending synthesis."""
        for plan in self._plans.values():
            if (world and plan.ctx.world != world) or (
                layer and layer not in plan.profile.layers
            ):
                continue
            if channel != "all" and channel != plan.profile.channel:
                continue
            plan.cancelled.set()

    async def settle_previous(self, umo: str) -> None:
        """Let a cancelled assistant prefix settle before the next session reads history."""
        signals = [
            p.settled
            for p in self._plans.values()
            if p.umo == umo
            and p.snapshot
            and p.stopped
            and p.phase in ("queued", "host", "sending")
        ]
        if signals:
            try:
                async with asyncio.timeout(2):
                    await asyncio.gather(*(signal.wait() for signal in signals))
            except TimeoutError:
                pass

    async def acquire(self, plan: MessagePlan) -> None:
        """Reserve a bounded FIFO lane spanning native submission and any follow-ups."""
        if (
            plan.stopped
            or plan.phase != "chosen"
            or self._plans.get(plan.ident) is not plan
        ):
            raise Halt()
        lock = self._locks.setdefault(plan.key, asyncio.Lock())
        plan.phase = "queued"
        if plan.timer:
            plan.timer.cancel()
        plan.timer = asyncio.get_running_loop().call_later(
            plan.options.ttl, self._expire, plan
        )
        waiter = asyncio.create_task(lock.acquire())
        signals = [
            asyncio.create_task(t.wait()) for t in (plan.cancelled, plan.signal) if t
        ]
        try:
            done, _ = await asyncio.wait(
                [waiter, *signals], return_when=asyncio.FIRST_COMPLETED
            )
            if (
                waiter not in done
                or not waiter.result()
                or plan.stopped
                or not self.rt.enabled
                or self._plans.get(plan.ident) is not plan
                or plan.phase != "queued"
            ):
                raise Halt()
            plan.lock = lock
        finally:
            for token in signals:
                token.cancel()
            if plan.lock is not lock:
                if not waiter.done():
                    waiter.cancel()
                elif (
                    not waiter.cancelled()
                    and waiter.exception() is None
                    and waiter.result()
                ):
                    lock.release()
            await asyncio.gather(waiter, *signals, return_exceptions=True)

    def handoff(self, plan: MessagePlan) -> None:
        """Track the native responder until its success hook or scheduler exit.

        Args:
            plan: Active plan whose first part is ready for the native responder.

        Raises:
            Halt: The plan no longer owns the conversation lane.
        """
        if (
            self._closing
            or self._plans.get(plan.ident) is not plan
            or plan.phase != "sending"
            or plan.stopped
        ):
            raise Halt()
        plan.phase = "host"
        pipeline = asyncio.current_task()
        if pipeline is None:
            return

        def finished(task: asyncio.Task) -> None:
            if plan.host_watch is None or plan.host_watch[0] is not task:
                return
            plan.host_watch = None
            if plan.phase == "host":
                if plan.timer:
                    plan.timer.cancel()
                self._expire(plan)

        plan.host_watch = pipeline, finished
        pipeline.add_done_callback(finished)

    def _expire(self, plan: MessagePlan) -> None:
        if self._closing or self._plans.get(plan.ident) is not plan:
            return
        plan.cancelled.set()
        # TTL can stop later parts, but cannot decide an in-flight native submission.
        if plan.phase not in ("host", "chosen") or plan.host_watch is not None:
            return
        task = asyncio.create_task(
            self.end(plan, "unknown" if plan.phase == "host" else "cancelled")
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def end(self, plan: MessagePlan, state: str, *, now: int | None = None) -> None:
        """Release a lane once, even when the platform never invoked the success hook."""
        if self._plans.get(plan.ident) is not plan:
            return
        self._plans.pop(plan.ident, None)
        plan.settled.set()
        if plan.timer:
            plan.timer.cancel()
        if plan.host_watch is not None:
            pipeline, finished = plan.host_watch
            plan.host_watch = None
            pipeline.remove_done_callback(finished)
        plan.phase = state
        if plan.lock:
            plan.lock.release()
            plan.lock = None
        if not any(item.key == plan.key for item in self._plans.values()):
            self._locks.pop(plan.key, None)
        if plan.clip is not None:
            await self.audio.release(plan.clip)
            plan.clip = None
        if state != "deferred":
            try:
                await self.rt.db.write(
                    lambda c: receipts.finish(
                        c, plan.ident, state, now if now is not None else clock()
                    )
                )
            except Exception as exc:
                self.rt._warn(exc)
        if plan.parts:
            statuses = [part.status for part in plan.parts]
            report = logger.warning if state in ("failed", "unknown") else logger.info
            report(
                "Yunqi segment complete trace=%s channel=%s state=%s submitted=%d/%d failed=%d unknown=%d skipped=%d",
                plan.ident[:8],
                plan.profile.channel,
                state,
                statuses.count("submitted"),
                len(statuses),
                statuses.count("failed"),
                statuses.count("unknown") + statuses.count("submitting"),
                statuses.count("pending") + statuses.count("cancelled"),
            )
        else:
            logger.debug(
                "Yunqi output ended trace=%s channel=%s state=%s",
                plan.ident[:8],
                plan.profile.channel,
                state,
            )

    async def close(self) -> None:
        """Cancel pending work, preserving indeterminate native submissions on reload."""
        self._closing = True
        self.invalidate()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
            self._tasks.clear()
        for plan in list(self._plans.values()):
            await self.end(
                plan, "unknown" if plan.phase in ("host", "sending") else "cancelled"
            )
        await self.audio.close()
