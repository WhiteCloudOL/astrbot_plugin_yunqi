"""Generate outside transactions and seal one irreversible send boundary."""

from __future__ import annotations

import asyncio
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.message_components import At, Image, Plain
from astrbot.core.utils.session_lock import session_lock_manager

from ..diagnostics import aggregate
from ..domain import addressing
from ..domain.contact_profile import profile_context
from ..domain.core import (
    Problem,
    Row,
    Target,
    clock,
    digest,
    normalize,
    speaker_identity,
    unpack,
    zone,
)
from ..domain.decisions import (
    PRIORITY,
    REASONS,
    Decision,
    assess,
    engagement,
    forbidden,
    generation_modules,
    job_row,
)
from ..domain.delivery import classify
from ..domain.expression import parse_speech
from ..domain.group_turns import PEER
from ..domain.limits import blocked
from ..domain.persona import persona_context
from ..domain.policy import access
from ..services import bindings, habits, lexicon, life, local_context, project_mood
from ..services.delivery import Delivery, Halt, MessagePlan
from ..services.prompts import public_voice
from ..services.usage import BudgetExceeded
from ..storage.database import DB, Database, one, rows, value
from . import leases
from .sender import Sender, moderate

_HOST_CHECK_TIMEOUT = 12


def _report(
    trace: leases.Trace, started: float, *, warning: bool = False, partial: bool = False
) -> None:
    if not trace:
        return
    # Only publish finite vocabulary, including when a row came from an older database.
    kind, action, reason = trace[-1]
    kind = kind if kind in PRIORITY else "other"
    if action not in ("wait", "stop", "expire", "next_chat", "delivery"):
        action = "other"
    if reason not in REASONS:
        reason = "other"
    count = aggregate(f"dispatch.{kind}.{action}.{reason}.{int(partial)}")
    if not count:
        return
    elapsed = round((time.monotonic() - started) * 1000)
    if action == "delivery":
        log = logger.warning if reason in ("unknown", "failed") else logger.info
        log(
            "Yunqi proactive delivery kind=%s result=%s partial=%d elapsed_ms=%d count=%d",
            kind,
            reason,
            int(partial),
            elapsed,
            count,
        )
    else:
        log = logger.warning if warning else logger.info
        log(
            "Yunqi proactive decision kind=%s action=%s reason=%s elapsed_ms=%d count=%d",
            kind,
            action,
            reason,
            elapsed,
            count,
        )


@dataclass(slots=True)
class _TimingHold:
    evidence: str
    revision: int
    until: int
    delay: int


class Dispatch:
    """A bounded worker pool owns delivery, never a model, API request or per-user timer."""

    def __init__(
        self,
        db: Database,
        host: Any,
        providers: Any,
        memory: Any,
        air: Any,
        guard: Callable[[], bool],
        generation: Callable[[str, str], int],
        delivery: Delivery,
        now: Callable[[], int] = clock,
        *,
        catalog: lexicon.Catalog | None = None,
    ):
        self.db = db
        self.catalog = catalog
        self.host = host
        self.providers = providers
        self.memory = memory
        self.air = air
        self.guard = guard
        self.generation = generation
        self.now = now
        self.delivery = delivery
        self.queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue(128)
        self.queued: set[tuple[str, str]] = set()
        self._holds: OrderedDict[tuple[str, str], _TimingHold] = OrderedDict()
        self.running = True

    async def schedule(self) -> None:
        """Apply bounded backpressure. Confirmed items stay durable while the queue is full."""
        if self.queue.full() or not self.running:
            return
        for key in await self.db.write(lambda c: leases.due(c, self.now())):
            if self.queue.full():
                break
            if key not in self.queued:
                self.queue.put_nowait(key)
                self.queued.add(key)

    async def worker(self) -> None:
        """Contain a single job failure without killing the scheduler."""
        while self.running:
            key = await self.queue.get()
            try:
                await self.process(*key)
            except (Exception, asyncio.CancelledError) as exc:
                # A cancelled adapter future can bubble up after the attempt
                # was settled. Only shutdown cancels the worker itself.
                if (
                    isinstance(exc, asyncio.CancelledError)
                    and asyncio.current_task().cancelling()
                ):
                    raise
                if count := aggregate("dispatch.interrupted"):
                    logger.warning("Yunqi proactive worker interrupted count=%d", count)
            finally:
                self.queued.discard(key)
                self.queue.task_done()

    def _stale(self, j: Row) -> bool:
        return (
            not self.running
            or self.guard()
            or self.generation(j["umo"], j["group"]) != j["local_tick"]
        )

    async def _timing(
        self,
        j: Row,
        data: Row,
        prompts: dict[str, tuple[str, int]],
        generate: Callable[[str, Row], Awaitable[Row]],
    ) -> Decision | None:
        """Back off negative reviews only for unchanged automatic group small talk."""
        key = j["world_id"], j["id"]
        hold = self._holds.pop(key, None)
        step = (
            {"quiet": 1800, "natural": 600, "active": 300}[j["ctx"].rules.initiative_level]
            if j["group"]
            else 1800
        )
        evidence = ""
        if (
            j["kind"] == "group_open"
            and j["origin"] == "life"
            and not j["event"]
            and not j["asset"]
            and not j["commitment_id"]
            and not prompts["timing"][1]
            and not prompts["background.fixed_instruction"][1]
        ):
            # The model still receives the original timestamps. Only the comparison
            # ignores ticking clocks, never new messages, policy or context changes.
            progress = data["progress"].copy()
            local_date = progress.pop("角色当地")["日期"][:10]
            turns = progress.pop("recent_dialogue", [])
            evidence = digest(
                j["epoch"],
                j["umo"],
                j["generation"],
                j.get("local_tick"),
                j["policy_version"],
                j["ctx"].contact["last_in"],
                local_date,
                progress,
                [{k: v for k, v in turn.items() if k != "minutes_ago"} for turn in turns],
                {k: v for k, v in data["last_turn"].items() if k != "距上次来讯分钟"},
            )
            # Only a normal deferral and the next claim may separate these checks.
            if hold and (hold.evidence != evidence or hold.revision + 2 != j["revision"]):
                hold = None
            if hold and self.now() < hold.until:
                hold.revision = j["revision"]
                self._holds[key] = hold
                return Decision("timing", self.now() + step)

        result = await generate("timing", data)
        logger.debug(
            "Yunqi proactive timing job=%s kind=%s action=%s reason=%s",
            j["id"][:8],
            j["kind"],
            result["action"],
            result["reason"],
        )
        if result["action"] == "now":
            return None
        if result["action"] == "drop":
            return Decision("empty", action="stop")
        if not j["group"] and result["action"] == "next_chat":
            return Decision("next_chat", j["expires_at"], "next_chat")
        if evidence:
            # Keep the usual local polling cadence for new evidence. A next-chat
            # decision needs a new turn. A plain wait gets a final chance before expiry.
            delay = min(1800, 2 * hold.delay) if hold else step
            until = j["expires_at"]
            if result["action"] == "wait":
                until = min(until - step - 1, self.now() + delay)
            self._holds[key] = _TimingHold(evidence, j["revision"], until, delay)
            if len(self._holds) > 256:
                self._holds.popitem(last=False)
        return Decision("timing", self.now() + step)

    async def _text(
        self,
        j: Row,
        check: Callable[[DB], None],
        plan: MessagePlan,
        *,
        budget_until: float | None = None,
    ) -> str | Decision:
        w, jid = j["world_id"], j["id"]
        ctx = j["ctx"]
        kind = j["kind"]
        opts = unpack(j["details"])

        async def generate(
            slot: str, data: Row, deadline: int = 48, *, cue: str = "", voice: str = ""
        ) -> Row:
            selected = []
            if slot in ("group_line", "outreach") and ctx.allows("reference"):
                selected = await self.db.read(
                    lambda c: lexicon.select(
                        c, ctx, cue or j["topic"], self.now(), j["generation"], self.catalog
                    )
                )
                if selected:
                    j["phrase_revisions"] = {ident: rev for ident, rev, _ in selected}
                    data["tone" if slot == "group_line" else "style"].append(
                        {"会话表达参考": [hint for _, _, hint in selected]}
                    )
            answer = await self.providers.run(
                w,
                slot,
                data,
                contact=j["contact_id"],
                umo=j["umo"],
                epoch=j["epoch"],
                trace=jid,
                policy=j["policy_version"],
                deadline=deadline,
                budget_until=budget_until,
                output_hint=plan.prompt if slot in ("outreach", "group_line") else "",
                persona=voice,
                check=check,
            )
            if selected:

                def credit(c: DB):
                    check(c)
                    lexicon.count_injection(
                        c, w, j["audience_id"], j["generation"], self.now(), selected
                    )

                await self.db.write(credit)
            return answer

        if j["origin"] == "yunjian":
            item = await self.memory.resolve(j, "generate")
            if not item:
                return Decision("reconfirm", action="stop")
            # The authorized item remains the sole source of facts. Share no
            # contact profile, transcript, host examples or other memory here.
            voice = persona_context(
                ctx.config, include={"voice", "social_style", "boundaries"}, limit=400
            )
            return (await generate("memory_followup", item, voice=voice))["text"]
        if opts.get("approved_text"):
            return opts["approved_text"]
        fields = {
            "label",
            "occupation",
            "persona",
            "personality",
            "values",
            "voice",
            "social_style",
            "boundaries",
            "interests",
            "likes",
            "dislikes",
            "skills",
        }
        if kind in ("daily", "interest", "care", "ritual", "promise"):
            fields.update({"goals", "habits", "diet"})
        persona = persona_context(
            ctx.config,
            self.host.persona(j["target"]),
            limit=5200,
            public=bool(j["group"]),
            include=fields,
        )
        if j["group"]:
            persona = public_voice(j["target"].persona_name, persona)
        event = j["event"]
        now = self.now()
        local = local_context.snapshot(now, ctx.config, public=bool(j["group"]))
        local["日期"] = datetime.fromtimestamp(now, zone(ctx.config.timezone)).strftime(
            "%Y-%m-%d %H:%M"
        )

        def current_life(c: DB):
            check(c)
            activity = one(
                c,
                """SELECT milestone FROM life_event e WHERE world_id=? AND status='ongoing'
                AND starts_at<=? AND ends_at>? AND (visibility='public' OR (visibility='character' AND ?=0))
                AND NOT EXISTS(SELECT 1 FROM audience_experience a WHERE a.world_id=e.world_id
                    AND a.project_id=e.project_id AND a.contact_id=? AND a.role='declined')
                ORDER BY starts_at DESC LIMIT 1""",
                (j["world_id"], now, now, int(bool(j["group"])), j["contact_id"]),
            )
            public = bool(j["group"])
            details = {}
            if not public:
                mood = life.state(c, w, now)["mood"][:120]
                if mood and not forbidden(c, ctx, mood):
                    details["心情"] = mood
            if activity and not forbidden(c, ctx, activity["milestone"]):
                details["当前公开活动" if public else "当前活动"] = activity["milestone"][
                    :120
                ]
            if (
                event
                and ctx.config.chat_life_context
                and ctx.allows("reference")
                and event["status"] == "finished"
            ):
                if tone := project_mood.hint(
                    c, w, now, public=public, ctx=ctx, event_id=event["id"]
                ):
                    details["项目语气"] = j["project_mood"] = tone
                if ctx.config.chat_preference_context and kind in (
                    "daily",
                    "interest",
                    "group_open",
                ):
                    routine = habits.recent(c, w, now, public=public)
                    if (
                        routine
                        and not forbidden(c, ctx, routine)
                        and normalize(routine)
                        in normalize(event["milestone"] + " " + event["facts"])
                    ):
                        j["tendency"] = routine
                        details["近期倾向"] = f"{routine}。近来常做，提及时别说成每天如此。"
            return details

        state = (
            await self.db.read(current_life)
            if kind not in ("group_reply", "care", "promise") and ctx.allows("reference")
            else {}
        )
        fact = {
            "topic": j["topic"],
            "角色当地": {key: val for key, val in local.items() if key != "天气"},
        }
        if state:
            fact["生活状态"] = state
        if ctx.allows("reference"):
            recipient = {
                "platform": j["target"].platform,
                "platform_instance": j["target"].adapter,
                "self": speaker_identity(j["target"].bot_account, j["target"].persona_name),
            }
            if j["group"]:
                recipient["group_id"] = j["group"]
            else:
                recipient.update(
                    speaker_identity(ctx.contact["account_id"], ctx.contact["name"])
                )
            fact["recipient"] = recipient
        if (
            kind in ("daily", "interest", "reconnect", "group_open")
            and ctx.rules.use_recent_dialogue
            and ctx.allows("reference")
        ):

            def history_allowed(c: DB):
                check(c)
                if not ctx.allows("record"):
                    return False
                if not j["group"]:
                    return ctx.allows("private")
                if (
                    not ctx.allows("observe")
                    or not ctx.allows("air_model")
                    or j["umo"].split(":", 2)[-1] != j["group"]
                ):
                    return False
                # A shared native group history has no reliable per-message identity.
                # If any member has withdrawn reference or model access, omit it.
                return not value(
                    c,
                    """SELECT 1 FROM contact t JOIN policy p ON p.world_id=t.world_id
                   AND p.person_id=t.person_id WHERE t.world_id=? AND t.audience_id=?
                   AND t.person_id IS NOT NULL AND (p.audience_id IS NULL OR p.audience_id=t.audience_id)
                   AND p.effect='deny' AND p.action IN ('record','reference','observe','air_model')
                   AND (p.expires_at IS NULL OR p.expires_at>?)
                   UNION ALL SELECT 1 FROM contact t JOIN consent s ON s.world_id=t.world_id AND s.contact_id=t.id
                   WHERE t.world_id=? AND t.audience_id=? AND t.person_id IS NOT NULL AND s.effect='deny'
                   AND s.purpose IN ('all','record','reference','observe','air_model')
                   AND (s.expires_at IS NULL OR s.expires_at>?) LIMIT 1""",
                    (w, j["audience_id"], now, w, j["audience_id"], now),
                )

            if j["group"]:
                older = (
                    await self.air.earlier_turns(
                        w,
                        j["audience_id"],
                        j["umo"],
                        j["epoch"],
                        now,
                        limit=ctx.rules.recent_dialogue_limit,
                    )
                    if await self.db.read(history_allowed)
                    else ()
                )
                ambient = await self.db.read(
                    lambda c: (
                        self.air.recent_dialogue(
                            c, ctx, j["umo"], j["epoch"], now, older=older
                        )
                        if history_allowed(c)
                        else []
                    )
                )
                if any(item["role"] == "user" for item in ambient):
                    last_human = next(
                        item for item in reversed(ambient) if item["role"] == "user"
                    )
                    if last_human.get("address") in PEER:
                        if last_human["minutes_ago"] < 5 and j["origin"] == "life":
                            logger.debug(
                                "Yunqi group opening deferred job=%s reason=pair_chat",
                                jid[:8],
                            )
                            return Decision("pair_chat", self.now() + 300)
                        fact["latest_exchange"] = (
                            "群友之间的定向对话已经过去，不接替其中任何一方。"
                        )
                    fact["recent_dialogue"] = ambient
            if not fact.get("recent_dialogue") and await self.db.read(history_allowed):
                unassigned = j["epoch"] == 1 and not await self.db.read(
                    lambda c: value(
                        c,
                        "SELECT 1 FROM route WHERE umo=? AND (world_id<>? OR epoch<>?) LIMIT 1",
                        (j["umo"], w, j["epoch"]),
                    )
                )
                recent = await self.delivery.history.recent(
                    j["umo"],
                    j["target"].persona_name,
                    limit=ctx.rules.recent_dialogue_limit,
                    allow_unassigned=unassigned,
                    after=self.air.last_recall(j["target"], j["group"])[0]
                    if j["group"]
                    else 0,
                )
                if recent:
                    recent = await self.db.read(
                        lambda c: (
                            [
                                (role, text)
                                for role, text in recent
                                if not forbidden(c, ctx, text)
                            ]
                            if history_allowed(c)
                            else []
                        )
                    )
                    if recent and any(role == "对方" for role, _ in recent):
                        if j["group"]:
                            fact["recent_dialogue"] = [
                                {
                                    "role": "user" if role == "对方" else "assistant",
                                    "text": text,
                                }
                                for role, text in recent
                            ]
                            fact["history_source"] = (
                                "同群历史片段，时间和群友身份未标注，仅供理解话题"
                            )
                        else:
                            fact["recent_dialogue"] = recent

            def recent_openings(c: DB):
                if not history_allowed(c):
                    return []
                return [
                    item["text"][:180]
                    for item in rows(
                        c,
                        """SELECT json_extract(k.details,'$.sent_text') AS text
                           FROM submission s JOIN candidate k USING(world_id,job_id)
                           JOIN job_binding b USING(world_id,job_id)
                           JOIN outbox o USING(world_id,job_id)
                           WHERE s.world_id=? AND s.contact_id=? AND b.epoch=?
                           AND o.phase IN ('submitted','confirmed') AND k.policy_version=?
                           AND s.job_id!=? AND s.kind IN ('daily','interest','reconnect','group_open')
                           AND s.at>=? AND json_extract(k.details,'$.sent_text') IS NOT NULL
                           ORDER BY s.at DESC LIMIT 3""",
                        (
                            w,
                            j["contact_id"],
                            j["epoch"],
                            j["policy_version"],
                            jid,
                            now - 3 * 86400,
                        ),
                    )
                    if item["text"] and not forbidden(c, ctx, item["text"])
                ]

            previous = await self.db.read(recent_openings)
            own = [
                item["text"] if isinstance(item, dict) else item[1]
                for item in fact.get("recent_dialogue", [])
                if (
                    item["role"] == "assistant"
                    if isinstance(item, dict)
                    else item[0] == "角色"
                )
            ]
            if previous := [
                line for line in previous if not any(t.startswith(line) for t in own)
            ]:
                fact["recent_proactive"] = previous
            logger.debug(
                "Yunqi proactive context job=%s kind=%s dialogue_messages=%d",
                jid[:8],
                kind,
                len(fact.get("recent_dialogue", [])),
            )
        if event:
            fact.update(
                activity=event["milestone"], status=event["status"], result=event["facts"]
            )
            if event.get("ends_at"):
                fact["活动结束时间"] = datetime.fromtimestamp(
                    event["ends_at"], zone(ctx.config.timezone)
                ).strftime("%Y-%m-%d %H:%M")
            if previous := j.get("prior"):
                fact["previous_progress"] = previous
                fact["continuation"] = (
                    "同一项目在原会话里提过的事。自然接上新变化，不复述旧事，不假设对方读过或追问回应。"
                )
        # Weather is context for a relevant topic, not a default conversation
        # starter. Do not let the role's earlier weather messages renew it.
        human_context = [
            item.get("text", "") if isinstance(item, dict) else item[1]
            for item in fact.get("recent_dialogue", [])
            if (
                item.get("role") == "user" and item.get("address") not in PEER
                if isinstance(item, dict)
                else item[0] == "对方"
            )
        ]
        focus = " ".join(human_context[-4:])
        contextual = bool(
            focus
            and j["origin"] == "life"
            and kind in ("daily", "group_open")
            and not j.get("commitment_id")
        )
        if contextual:
            fact["mode"] = "conversation_first"
            if (
                not event
                and not j["asset"]
                and not any(rule.topics for rule in ctx.windows)
            ):
                # A scheduler's idle-contact label is not a topic from the chat.
                fact.pop("topic")
                if j["group"]:
                    fact.pop("生活状态", None)
        weather_focus = (
            focus
            if contextual
            else " ".join(
                [j["topic"], fact.get("activity", ""), fact.get("result", ""), focus]
            )
        )
        if "天气" in local and local_context.WEATHER_TOPIC.search(weather_focus):
            fact["角色当地"]["天气"] = local["天气"]
        prompts = await self.db.read(
            lambda c: self.providers.prompts.active(c, w, ctx.contact["id"])
        )
        profile = unpack(ctx.contact["profile"]) if ctx.allows("reference") else {}
        boundaries = ctx.config.boundaries
        if j["group"]:
            boundaries = public_voice("", boundaries)
        if kind == "group_reply":
            window = self.air.line(jid, j["generation"])
            if not window:
                return Decision("source_missing", action="stop")
            cue = window.get("cue", "")
            profile_hints = profile_context(
                profile, group=True, purpose="air", focus=cue, limit=600
            )
            tone = [
                prompts["host.proactive_purpose.group_reply"][0],
                prompts["host.dialogue.group"][0],
                ctx.rules.persona_style,
                boundaries,
                profile.get("group_rules"),
                {"群聊背景": profile_hints} if profile_hints else "",
                window["tone"],
            ]
            contribution = {"身份范围": window.get("identity_scope", {})}
            if window.get("identity_scope", {}).get("platform") == "aiocqhttp":
                contribution["发言归属"] = (
                    "群主以已核实的平台账号为准。群友的转述、玩梗和设定归属实际发言者，"
                    "按群聊中的交往描述印象。"
                )
            if target := window.get("target_ref"):
                contribution["接话目标"] = target
            if opening := window.get("opening_ref"):
                contribution["角色上一条发言编号"] = opening
            if intent := window.get("intent"):
                contribution["接话意图"] = intent
            if window["contribution"]:
                contribution["公开经历"] = window["contribution"]
            if role_state := window.get("role_state"):
                contribution["语气参考"] = role_state.get("心情", "")
                if cue_tone := role_state.get("项目语气"):
                    contribution["项目语气"] = cue_tone
            weather_related = local_context.WEATHER_TOPIC.search(cue)
            if weather_related or re.search(r"几点|周几|节日|放假|日期|当地时间", cue):
                contribution["角色当地"] = {
                    key: val
                    for key, val in local.items()
                    if key != "天气" or weather_related
                }
            # Share the original reply expiry across queueing, attempts and fallbacks.
            # A fixed per-attempt cutoff can discard a useful answer mid-generation.
            remaining = j["expires_at"] - self.now()
            if remaining <= 1:
                return Decision("topic_changed", action="stop")
            return (
                await generate(
                    "group_line",
                    {
                        "persona": persona,
                        "public_thread": window["public_thread"],
                        "contribution": contribution,
                        "tone": [t for t in tone if t],
                    },
                    remaining,
                    cue=cue,
                )
            )["text"]
        profile_hints = profile_context(
            profile,
            group=bool(j["group"]),
            purpose="air" if contextual and j["group"] else "outreach",
            focus=focus if contextual else j["topic"],
            limit=500 if j["group"] else 750,
        )
        if j["group"] and profile_hints:
            fact["群聊背景"] = profile_hints
        if ctx.rules.use_timing and kind not in ("ritual", "promise"):
            # A verified, bounded dialogue tail is used only for this generation.
            penalty, _ = await self.db.read(
                lambda c: engagement(c, ctx, kind, now, exclude=jid)
            )
            timing_fact = {**fact, "角色当地": {"日期": local["日期"]}}
            if not j["group"] and (recent := fact.get("recent_dialogue")):
                tail = recent[-4:]
                last_user = next(
                    (item for item in reversed(recent) if item[0] == "对方"), None
                )
                if last_user and last_user not in tail:
                    tail = [last_user, *tail[-3:]]
                timing_fact["recent_dialogue"] = tail
            if j["group"] and profile.get("group_rules"):
                timing_fact["群规"] = profile["group_rules"]
            deferred = await self._timing(
                j,
                {
                    "kind": kind,
                    "progress": timing_fact,
                    "last_turn": {
                        "角色": j["target"].persona_name,
                        "互动": (
                            "按本群最近发言的对象、语气和间隔判断现在有没有人愿意接着聊"
                            if j["group"]
                            else "最近一小时内聊过"
                            if ctx.contact["last_in"] > self.now() - 3600
                            else "目前没有正在进行的对话"
                        ),
                        "距上次来讯分钟": max(0, (now - ctx.contact["last_in"]) // 60)
                        if ctx.contact["last_in"]
                        else None,
                        "主要用户主动联系": bool(ctx.primary_proactive),
                        "回应意愿": (
                            "近期多次主动发言少有回应，选择轻量且确实合适的话题，避免重复"
                            if penalty >= 45
                            else "此前主动发言未明确获得回应，降低频率，遇到自然的接话机会仍可参与"
                            if penalty >= 20
                            else "按当前话题与时机判断"
                        ),
                        "关系": j["style"].get("initiative", "")
                        if not j["group"] and j.get("style")
                        else "",
                        "进展": "此前在这个会话中提过"
                        if j.get("prior")
                        else "首次分享"
                        if event
                        else "",
                    },
                },
                prompts,
                generate,
            )
            if deferred:
                return deferred
        style = [
            ctx.rules.persona_style,
            boundaries,
            profile.get("boundaries"),
            profile.get("attitude"),
            {"对方资料与联系偏好": profile_hints}
            if profile_hints and not j["group"]
            else "",
            "从对话里选一句值得接的话，沿着其中的细节说。没有自然的落点就留空。"
            if contextual
            else "不催促回复，也不因对方沉默而责备或施压。",
        ]
        if j["group"]:
            style += [prompts["host.dialogue.group"][0], profile.get("group_rules")]
        elif ctx.allows("reference"):
            stage = j["style"]
            if stage:
                style += [
                    stage.get("style") or prompts["host.relationship." + stage["tone"]][0],
                    {
                        label: stage[key]
                        for key, label in (
                            ("initiative", "主动程度"),
                            ("joke", "玩笑分寸"),
                            ("disclosure", "分享分寸"),
                            ("care", "关心方式"),
                            ("boundary", "交往边界"),
                        )
                        if stage.get(key)
                    },
                ]
            if j["address"]["name"]:
                style.append(
                    {
                        "本轮指定称呼": j["address"]["name"],
                        "使用方式": addressing.guidance(
                            j["address"], prompts["host.address.preferred"][0]
                        ),
                    }
                )
            else:
                style.append(prompts["host.address.omit"][0])
        media_hint = "没有附件，禁止声称附图"
        if j["asset"]:
            media_hint = "将附上已核实的作品图"
            if unpack(j["asset"]["detail"]).get("scene", {}).get("proactive_art"):
                media_hint = "将附上角色自主生成的活动作品图，结合当前活动自然分享创作，不虚构未知画面细节。"
        content = await generate(
            "outreach",
            {
                "persona": persona,
                "purpose": prompts["host.proactive_purpose." + kind][0],
                "style": [s for s in style if s],
                "fact": fact,
                "shared": opts.get("shared", "")
                if not j["group"] and ctx.allows("reference")
                else "",
                "media": media_hint,
            },
            cue=focus if contextual else "",
        )
        return content["text"]

    async def _chain(self, j: Row, text: str, plan: MessagePlan) -> MessageChain | Decision:
        ctx = j["ctx"]
        if not text.strip():
            return Decision("empty", action="stop")
        pref = j["address"]
        if not j["group"] and pref.get("locked") and pref.get("name"):
            text = addressing.apply_address([text], pref["name"], plan.controls)[0]
        raw = text
        text = parse_speech(text, plan.controls).visible
        if not text.strip() or any(
            ch in normalize(text) for ch in ("@", "[cq:", "<at", "同意跟进 ")
        ):
            return Decision("empty", action="stop")
        if not j["asset"] and re.search(
            r"(?:附上|发来|发给你|给你发|这是).{0,4}(?:照片|图片|成品图)|看[这下]张图", text
        ):
            return Decision("asset", self.now() + 900)
        if await self.db.read(lambda c: forbidden(c, ctx, text)):
            return Decision("topic", action="stop")
        chain = MessageChain()
        if j.get("mention"):
            chain.chain.append(At(qq=j["mention"]))
        emoji = ctx.rules.emoji if not j["asset"] and j["origin"] != "yunjian" else ""
        if emoji and len(emoji) <= 8 and not any(x in emoji for x in ("@", "[", "<")):
            raw += " " + emoji
        chain.chain.append(Plain(raw))
        if j["asset"]:
            key = j["asset"]["hash"]
            if not re.fullmatch("[0-9a-f]{64}", key):
                return Decision("asset", self.now() + 900)
            path = self.db.root / "assets" / (key + ".png")
            if not await asyncio.to_thread(path.is_file):
                return Decision("asset", self.now() + 900)
            chain.chain.append(Image.fromFileSystem(str(path)))
        return chain

    async def _can_send(
        self, target: Target, umo: str, group: str, *, verify_login: bool = False
    ) -> bool:
        try:
            # Persona selection can wait on the host's conversation store.
            async with asyncio.timeout(_HOST_CHECK_TIMEOUT):
                return await self.host.can_send(
                    target, umo, group, verify_login=verify_login
                )
        except TimeoutError:
            return False
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            return False

    async def preflight(self, w: str, jid: str, at: int) -> tuple[bool, Decision | None]:
        """Inspect host readiness and resolved model limits without generation or grant consumption."""
        available, gate, _ = await self._inspect(w, jid, at)
        return available, gate

    async def _inspect(
        self, w: str, jid: str, at: int
    ) -> tuple[bool, Decision | None, int | None]:
        if not self.running:
            return True, Decision("paused", at + 60), None
        if self.guard():
            # Keep the guarded claim so due work is deferred or expired. Returning
            # no revision leaves it ready and wakes the scheduler every second.
            revision = await self.db.read(
                lambda c: value(
                    c, "SELECT revision FROM job WHERE world_id=? AND id=?", (w, jid)
                )
            )
            return True, Decision("paused", at + 60), revision

        def dependencies(c: DB):
            j = job_row(c, w, jid)
            if (
                j["state"] not in ("ready", "waiting")
                or j["next_at"] > at
                or not assess(c, j, at).allowed
            ):
                return j["revision"], None
            ctx = access(c, w, j["contact_id"], at)
            target = bindings.audience_target(c, w, j["audience_id"], j["epoch"])
            umo = leases.job_route(c, j)
            return j["revision"], (ctx, target, umo, generation_modules(j, ctx))

        revision, entry = await self.db.read(dependencies)
        if not entry:
            return True, None, revision
        ctx, target, umo, slots = entry
        if not umo or not await self._can_send(target, umo, ctx.contact["group_id"] or ""):
            return False, Decision("unsupported", at + 600, source="平台与人设"), revision
        for slot in slots:
            if self.providers.guard():
                return (
                    True,
                    Decision("model_paused", at + 1800, source="运行设置"),
                    revision,
                )
            try:
                spec = await self.providers.select(ctx.config, slot, umo)
            except (Problem, asyncio.CancelledError) as exc:
                if (
                    isinstance(exc, asyncio.CancelledError)
                    and asyncio.current_task().cancelling()
                ):
                    raise
                return True, Decision("model", at + 900, source="模型与用量"), revision
            if await self.db.read(
                lambda c, slot=slot, model=spec["model"]: blocked(
                    c, w, ctx.contact, [slot], at, model
                )
            ):
                return True, Decision("quota", at + 1800, source="模型与用量"), revision
        return True, None, revision

    async def process(self, w: str, jid: str) -> None:
        """Recheck before generating, before permit acquisition and immediately before transport."""
        started = time.monotonic()
        trace: leases.Trace = []
        _, gate, revision = await self._inspect(w, jid, self.now())
        if revision is None:
            return
        j = await self.db.write(
            lambda c: leases.claim(
                c,
                w,
                jid,
                self.now(),
                guard=self.guard() or not self.running,
                preflight=gate,
                revision=revision,
                trace=trace,
            )
        )
        if not j:
            _report(trace, started)
            return
        logger.debug("Yunqi proactive candidate leased reason=eligible")
        j["local_tick"] = self.generation(j["umo"], j["group"])

        plan = None
        sender = None
        history_destination = None
        session = AsyncExitStack()

        def check(c: DB) -> None:
            now = self.now()
            if plan:
                plan.validate(c, now)
            if not leases.recheck(c, j, now, guard=self._stale(j), intent=sealed).allowed:
                raise Problem("提交条件已变更。", 409)
            if j["kind"] == "group_reply" and not self.air.valid(c, j, now):
                raise Problem("当前话题或引用授权已变化。", 409)
            if (tone := j.get("project_mood")) and tone != project_mood.hint(
                c, w, now, public=bool(j["group"]), ctx=j["ctx"], event_id=j["event_id"]
            ):
                raise Problem("角色状态已变化。", 409)
            if (routine := j.get("tendency")) and routine != habits.recent(
                c, w, now, public=bool(j["group"])
            ):
                raise Problem("生活习惯已变化。", 409)

        sealed = False
        warning = False
        outcome: Decision | None = None
        phase = "unknown"
        try:
            if not await self._can_send(j["target"], j["umo"], j["group"]):
                outcome = Decision("login", self.now() + 300)
                return
            gate = await self.db.read(
                lambda c: leases.recheck(c, j, self.now(), guard=self._stale(j))
            )
            if not gate.allowed:
                outcome = gate
                return
            channel = (
                "air"
                if j["kind"] == "group_reply"
                else "broadcast"
                if j["group"]
                else "direct"
            )
            plan = await self.delivery.prepare(
                ident=digest("outreach", w, jid, str(j["generation"]))
                if j["kind"] == "group_reply"
                else digest("outreach", w, jid),
                target=j["target"],
                epoch=j["epoch"],
                umo=j["umo"],
                ctx=j["ctx"],
                channel=channel,
                scene=classify(
                    j["kind"],
                    "",
                    group=bool(j["group"]),
                    active=True,
                    image=bool(j["asset"]),
                ),
                now=self.now(),
                job=jid,
                purpose=j["kind"],
                single=j["origin"] == "yunjian",
                sender=j.get("mention") or j["ctx"].contact.get("account_id") or "",
            )
            if j["kind"] == "group_reply":
                # A stale reply is never worth another inference, even when
                # the provider still has unused attempts in its retry policy.
                remaining = j["expires_at"] - self.now()
                if remaining <= 1:
                    outcome = Decision("topic_changed", action="stop")
                    return
                try:
                    async with asyncio.timeout(remaining) as budget:
                        text = await self._text(j, check, plan, budget_until=budget.when())
                except TimeoutError:
                    outcome = Decision("air_timeout", action="stop")
                    return
            else:
                text = await self._text(j, check, plan)
            if isinstance(text, Decision):
                outcome = text
                return
            chain = await self._chain(j, text, plan)
            if isinstance(chain, Decision):
                outcome = chain
                return
            plan.build(chain.chain)
            await moderate(
                self.host.context,
                plan,
                "\n".join(part.visible for part in plan.parts if not part.copy),
            )
            # Match the host's lock order. A follow-up must see the submitted
            # assistant message before the native runner loads its context.
            try:
                async with asyncio.timeout(3):
                    await session.enter_async_context(
                        session_lock_manager.acquire_lock(j["umo"])
                    )
            except TimeoutError:
                outcome = Decision("competing", self.now() + 15)
                return
            await self.delivery.acquire(plan)
            await self.db.read(check)
            if self._stale(j):
                outcome = Decision("stale", self.now() + 30)
                return
            if not await self._can_send(
                j["target"], j["umo"], j["group"], verify_login=True
            ):
                outcome = Decision("login", self.now() + 300)
                return
            if j["ctx"].allows("record") and j["ctx"].allows("reference"):
                history_destination = await self.delivery.history.proactive_destination(
                    j["umo"], j["target"].persona_name
                )
            phase = "blocked"
            try:
                sealed = await self.db.write(
                    lambda c: leases.reserve(
                        c,
                        j,
                        self.now(),
                        guard=self._stale(j),
                        ttl=plan.options.ttl,
                        trace=trace,
                    )
                )
            except asyncio.CancelledError:
                # The writer drains its transaction before propagating a
                # cancellation. Retire only this worker's committed intent.
                sealed = await self.db.read(
                    lambda c: bool(
                        value(
                            c,
                            "SELECT 1 FROM job WHERE world_id=? AND id=? AND worker_id=? AND state='prepared'",
                            (w, jid, j["worker_id"]),
                        )
                    )
                )
                raise
            if not sealed:
                return
            if j["origin"] == "yunjian":
                if self._stale(j) or not await self.memory.resolve(j, "send"):
                    return
            sender = Sender(self.delivery, plan, verify=check, now=self.now)
            await sender.start()
            phase = await sender.deliver()
        except Halt:
            outcome = Decision("stale", self.now() + 30)
        except asyncio.CancelledError:
            outcome = Decision("reload", self.now() + 60)
            raise
        except Exception as exc:
            code = (
                "quota"
                if isinstance(exc, BudgetExceeded)
                else "topic_changed"
                if j["kind"] == "group_reply"
                and isinstance(exc, Problem)
                and exc.code == 409
                and self._stale(j)
                else "template"
                if isinstance(exc, Problem) and exc.code == 422
                else "model"
            )
            if j["origin"] == "yunjian":
                outcome = Decision("reconfirm", action="stop")
            elif j["kind"] == "group_reply" or code == "template":
                outcome = Decision(code, action="stop")
            else:
                outcome = Decision(
                    code, self.now() + min(7200, 120 * 2 ** min(6, j["attempts"]))
                )
            warning = not isinstance(exc, Problem) or exc.code == 422 or exc.code >= 500
            if warning:
                logger.warning(
                    "Yunqi proactive error job=%s kind=%s reason=%s error_type=%s",
                    jid[:8],
                    j["kind"],
                    code,
                    type(exc).__name__,
                )
        finally:
            if sender and phase == "blocked":
                phase = sender.incomplete()
            submitted_text = plan.submitted_dialogue if sealed and plan else ""
            result = {"cancelled": "blocked", "partial": "unknown"}.get(phase, phase)
            try:
                # Native history is optional and can be cancelled during a
                # reload. Persist the actual send result before awaiting it.
                if sealed:
                    await self.db.write(
                        lambda c: leases.finish(
                            c,
                            w,
                            jid,
                            result,
                            self.now(),
                            trace=trace,
                            submitted_text=submitted_text,
                        )
                    )
                if (
                    submitted_text
                    and not history_destination
                    and j["ctx"].allows("record")
                    and j["ctx"].allows("reference")
                ):
                    logger.warning(
                        "Yunqi proactive history job=%s kind=%s result=scope_unavailable",
                        jid[:8],
                        j["kind"],
                    )
                if history_destination and submitted_text:
                    try:

                        def may_record(c: DB) -> bool:
                            ctx = access(c, w, j["contact_id"], self.now())
                            return ctx.allows("record") and ctx.allows("reference")

                        if await self.db.read(may_record):
                            written = await self.delivery.history.append_proactive(
                                history_destination, plan.ident, submitted_text
                            )
                            report = logger.info if written else logger.warning
                            report(
                                "Yunqi proactive history job=%s kind=%s result=%s chars=%d",
                                jid[:8],
                                j["kind"],
                                "saved" if written else "unavailable",
                                len(submitted_text),
                            )
                    except Exception as exc:
                        logger.warning(
                            "Yunqi proactive history failed job=%s error_type=%s",
                            jid[:8],
                            type(exc).__name__,
                        )
            finally:
                try:
                    if plan:
                        state = (
                            phase
                            if sealed
                            else "cancelled"
                            if outcome and outcome.action == "stop"
                            else "deferred"
                        )
                        await self.delivery.end(
                            plan,
                            "cancelled" if state == "blocked" else state,
                            now=self.now(),
                        )
                finally:
                    await session.aclose()
            if sealed:
                log = logger.warning if result in ("unknown", "failed") else logger.info
                log(
                    "Yunqi %s delivery job=%s platform=%s kind=%s result=%s parts=%d elapsed_ms=%d",
                    "group reply" if j["kind"] == "group_reply" else "proactive message",
                    jid[:8],
                    j["target"].platform,
                    j["kind"],
                    result,
                    len(plan.parts) if plan else 0,
                    round((time.monotonic() - started) * 1000),
                )
            elif outcome:
                await self.db.write(
                    lambda c: leases.defer(c, j, outcome, self.now(), trace=trace)
                )
            _report(trace, started, warning=warning, partial=phase == "partial")
            if j["origin"] == "yunjian" and (
                sealed or (outcome and outcome.action == "stop")
            ):
                await self.memory.cancel(jid)
            if j["kind"] == "group_reply" and (
                sealed or (outcome and outcome.action == "stop")
            ):
                self.air.discard(jid, j["generation"])
