"""Bounded group context and window-based participation decisions."""

from __future__ import annotations

import asyncio
import re
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from astrbot.api import logger

from ..adapters.host_history import HostHistory
from ..diagnostics import aggregate
from ..domain.contact_profile import profile_context
from ..domain.core import (
    Incoming,
    Problem,
    Row,
    Scope,
    Target,
    clock,
    digest,
    mentions_topic,
    normalize,
    pack,
    speaker_identity,
    uid,
    unpack,
)
from ..domain.decisions import (
    REASONS,
    ContactIntensity,
    Decision,
    engagement,
    forbidden,
    frequency,
    intensity,
)
from ..domain.group_turns import PEER, REVIEW_HORIZON, mark_audience, thread_message
from ..domain.persona import persona_context
from ..domain.policy import Access, access, allowed_time, rest_until
from ..storage.database import DB, Database, one, rows, value
from . import life, people, project_mood
from .outreach import RESERVED, Plan, create_job
from .prompts import estimate, public_voice

CLOSED = re.compile(
    r"先这样|解决了|不用了|睡了|晚安|散了|知道了|明白了|先不聊|聊完了|好了谢谢"
)
CLOSED_END = re.compile(
    rf"(?:^|[，,。！!？?\s])(?:(?:这个)?问题|算了|大家|各位|我)?(?:已经)?(?:{CLOSED.pattern})[啦啊哦。！!~～\s]*$"
)
ANSWERED = re.compile(
    r"答案是|已经[有人]*答|已经说了|就是这个|明白了|试过了|搞定了|解决了|谢谢你|正确的是|应该选"
)
SERIOUS = re.compile(
    r"吵架|别吵|滚开|闭嘴|隐私|私事|住院|报警|去世|难受|伤心|崩溃|抑郁|自杀|救命|急救|生病|别烦|"
    r"遗体|追悼|葬礼|节哀|病危|低落|分手了|亲人离世|情绪不好"
)
OPEN_ASK = re.compile(
    r"有没有人|谁会|谁知道|谁能|来晒|分享一下|谁有|求推荐|有人[做试看遇用玩]|"
    r"有人.{1,24}(?:吗|嘛|没|[?？])|有.{1,24}的(?:吗|嘛|没|[?？])|"
    r"(?:大家|大伙|各位|群友|有没有).{0,48}(?:吗|呢|[?？]|聊聊|推荐|晒晒|分享|什么|怎么|哪[个些]|有没)"
)
ROLE_QUESTION = re.compile(
    r"[?？]|(?:你们|大家|各位|群友).{0,36}(?:有没有|有没|哪[个些]|什么|喜欢|觉得|推荐)|有没有那种"
)
FOLLOW = re.compile(r"然后呢|后来呢|接着呢|怎么样了|那只呢|还有吗|结果呢|怎么说|有新进展吗")
DECLINE = re.compile(
    r"(?<![特分区类个级识])别(?:再|提(?!多)|说|聊|问)|不要再|不用再|不要接话|别插话|别打扰|没兴趣|不感兴趣|不想聊|不想听|到此为止|"
    r"(?:算了|先不用(?:回(?:复)?|答|说)|不用(?:回(?:复)?|答)了)[吧啦哦。！!~～\s]*$"
)
DISPUTE = re.compile(
    r"抬杠|别杠|杠精|吵起来|争执|争议|吵什么|吵什么吵|互骂|骂人|你闭嘴|谁对谁错|"
    r"你有病|你什么意思|关你什么事|有完没完|别带节奏|能不能别|别阴阳|人身攻击|别刷屏"
)
BOUNDARY = re.compile(
    r"群公告|全体禁言|管理员通知|系统通知|会议纪要|接龙[:：]|禁止.{0,5}(?:闲聊|插话|发言)"
)
GROUP_NOTICE = re.compile(
    r"(?:一位成员|一名成员|有位成员|群成员)\s*(?:已退出本群|已加入本群|已被移出本群|已离开本群)[。!！]?"
    r"(?:\s*(?:退群|入群|退出|加入)时间\s*[:：]\s*[\d\-:/年月日时分秒 ]+)?\s*"
)
SMALL_TALK = re.compile(
    r"(?:[哈嘿呜嘻啊哦嗯噢好行对呀诶哇嗷嘤笑]+|收到|同上|确实|就是|支持|赞同|顶|蹲|笑死|[6+1]+)[～~！!。.，…]*"
)
SHIFT = re.compile(r"换个话题|先不说这个|说点别的|聊点别的|转个话题|翻篇|不聊这个")
PENDING = re.compile(
    r"(?:还没说完|等我说完|我再补充|还有就是|先别接|等一下|[,，:：、…]|\.\.\.)\s*$"
)
DISCUSS = re.compile(
    r"最近|我觉得|感觉|发现|终于|刚刚|分享|喜欢|有意思|准备|在做|试了|试试|居然|一起|晒晒|聊聊|今天|入坑|好玩|好看|推荐"
)
FILLER = re.compile(
    r"大家|各位|群友|谁知道|有没有|有人|怎么[样做]|什么|这个|那个|今天|昨天|明天|上次|"
    r"刚刚|最近|之前|后来|然后|结果|时候|分享|一下|看看|有点|自己|真的|一起|已经|"
    r"发现|我觉得|感觉|喜欢|准备|终于|做了|完成|做好|好了|作品|成品|好看|好玩|有意思|推荐|讨论|"
    r"聊聊|大伙|谁会|谁有|谁在|新进展|怎么样|你们|觉得|入坑|不错|可以|开始|大家好|没想到|特别"
)
SENSITIVE = re.compile(
    r"\d{6,}|[\w.+-]+@[\w.-]+|https?://|密码|密钥|身份证|银行卡|手机号|住址|真名|地址是|token\s*[:=]|同意跟进",
    re.I,
)
PROFILE_TAGS = re.compile(r"[,，、;；。\n]+")
THREAD_BUDGET = 2000
CURRENT_BUDGET = 1320
HISTORY_BUDGET = 900
HISTORY_RETENTION = 3600
WINDOW_SPAN = 20
REPLY_HORIZON = 65


def _tone_current(c: DB, speaker: Access, now: int, event_id: str, state: Row) -> bool:
    """Keep optional tone bound to the same visible outcome across queue waits."""
    cue = state.get("项目语气")
    return not cue or (
        bool(event_id)
        and cue
        == project_mood.hint(
            c, speaker.world, now, public=True, ctx=speaker, event_id=event_id
        )
    )


def _clip(body: str, limit: int) -> str:
    """Keep the beginning and conclusion of an unusually long group message."""
    if len(body) <= limit:
        return body
    head = limit * 2 // 3
    return body[:head] + "…" + body[-(limit - head - 1) :]


def _bounded_thread(thread: list[list], opening_ref: str) -> list[list]:
    """Spend the input budget on the latest human turn, its opener, then recent context."""
    if not thread:
        return []
    costs = {item[0]: estimate(pack(thread_message(item))) + 1 for item in thread}
    required = {thread[-1][0], opening_ref}
    selected = {item[0]: item for item in thread if item[0] in required}
    remaining = THREAD_BUDGET - sum(costs[key] for key in selected)
    current = CURRENT_BUDGET - sum(
        costs[item[0]] for item in thread if item[0] in selected and item[6] == "current"
    )
    current_rows = [
        item
        for item in reversed(thread)
        if item[0] not in selected and item[6] == "current"
    ]
    for index, item in enumerate(current_rows):
        available = min(current, remaining)
        share = available // (len(current_rows) - index)
        cost = costs[item[0]]
        if cost > share:
            # Keep snippets of older messages in the active turn instead of
            # spending the whole budget on only the last long utterances.
            overhead = estimate(pack({**thread_message(item), "text": ""})) + 1
            if share <= overhead + 12:
                continue
            item = [*item[:2], _clip(item[2], share - overhead), *item[3:]]
            cost = estimate(pack(thread_message(item))) + 1
        if cost <= available:
            selected[item[0]] = item
            remaining -= cost
            current -= cost
    # Spend unused current-turn capacity on prior turns when the new message is short.
    history = min(HISTORY_BUDGET + max(0, current) // 2, remaining)
    quoted = {row[3] for row in thread if row[6] == "current" and row[3]}
    for item in sorted(reversed(thread), key=lambda row: row[0] not in quoted):
        cost = costs[item[0]]
        if item[0] not in selected and item[6] == "history" and cost <= history:
            selected[item[0]] = item
            history -= cost
    result = []
    for item in thread:
        if item[0] not in selected:
            continue
        item = selected[item[0]]
        if item[3] and item[3] not in selected:
            item = [*item[:3], "片段外", *item[4:]]
        result.append(item)
    return result


def _terms(text: str) -> set[str]:
    """Match concrete phrases without counting filler or arbitrary Latin substrings."""
    tokens = set()
    for word in re.findall(
        r"[\u3400-\u9fff]{2,}|[a-z][a-z0-9_+-]{2,}", FILLER.sub(" ", normalize(text))
    ):
        if word.isascii():
            tokens.add(word)
        else:
            tokens.update(word[i : i + 2] for i in range(len(word) - 1))
    return tokens


# A group endpoint records the first route, while each isolated speaker has
# another. Old submissions without a pin are usable only on a unique route.
_SAME_ORIGIN = """(json_extract(k.details,'$.route_key')=? OR
    (json_extract(k.details,'$.route_key') IS NULL AND d.umo=? AND NOT EXISTS (
        SELECT 1 FROM route r WHERE r.world_id=j.world_id AND r.audience_id=j.audience_id
        AND r.epoch=b.epoch AND r.umo<>d.umo)))"""


def recent_response(c: DB, ctx: Access, s: Scope, inc: Incoming) -> Row | None:
    """Link an actual response to a single recent submission, never infer delivery.

    Args:
        c: The transaction that accepted this message.
        ctx: Current permissions for the speaker.
        s: Verified audience, route, epoch and generation.
        inc: A response or follow-up, not a scheduled check.

    Returns:
        The matching job and optional public milestone, or no evidence.
    """
    if (
        inc.bot
        or inc.command
        or not inc.text
        or inc.umo != s.umo
        or s.group != inc.group
        or ctx.version != s.policy
        or ctx.contact["audience_id"] != s.audience
        or ctx.contact["account_id"] != inc.user
        or (s.group and not inc.wake and not ctx.allows("observe"))
        or (inc.quoted and inc.reply_to != inc.target.bot_account)
        or (inc.reply_to and inc.reply_to != inc.target.bot_account)
        or any(who != inc.target.bot_account for who in inc.mentions)
        or any(
            pattern.search(inc.text)
            for pattern in (SENSITIVE, SERIOUS, DECLINE, SHIFT, DISPUTE)
        )
        or re.search("没(?:有)?(?:收到|看到|看见|读到)|还没看|发错|不是说你", inc.text)
    ):
        return None
    now, horizon = inc.at, 120 if s.group else 1800
    # Inspect the newest attempt even when its status is unknown. Filtering
    # first could attach an answer to an older, unrelated message instead.
    attempts = rows(
        c,
        f"""SELECT sub.job_id,sub.at,sub.responded_at,k.topic,k.event_id,k.generation,k.policy_version,
                k.event_version,o.phase,o.changed_at,e.status,e.visibility,e.ends_at,e.revision,
                e.milestone,json_extract(e.detail,'$.topic') AS event_topic,a.stage
           FROM submission sub JOIN candidate k USING(world_id,job_id)
           JOIN outbox o USING(world_id,job_id) JOIN job_binding b USING(world_id,job_id)
           JOIN job j ON j.world_id=sub.world_id AND j.id=sub.job_id
           JOIN audience_endpoint d ON d.world_id=j.world_id AND d.audience_id=j.audience_id
           LEFT JOIN life_event e ON e.world_id=k.world_id AND e.id=k.event_id
           LEFT JOIN audience_progress a ON a.world_id=e.world_id AND a.event_id=e.id
                 AND a.audience_id=j.audience_id
           WHERE sub.world_id=? AND sub.contact_id=? AND j.audience_id=? AND b.epoch=?
             AND {_SAME_ORIGIN} AND d.platform=? AND d.adapter=? AND d.bot_account=?
             AND sub.at BETWEEN ? AND ?
           ORDER BY sub.at DESC LIMIT 2""",
        (
            s.world,
            s.contact,
            s.audience,
            s.epoch,
            digest(s.umo),
            s.umo,
            inc.target.platform,
            inc.target.adapter,
            inc.target.bot_account,
            now - horizon - 300,
            now,
        ),
    )
    if not attempts:
        return None
    current = attempts[0]
    if (
        current["phase"] not in ("submitted", "confirmed")
        or current["responded_at"] is not None
        or not 0 <= now - current["changed_at"] <= horizon
        or current["policy_version"] != s.policy
        or (len(attempts) > 1 and attempts[1]["at"] == current["at"])
    ):
        return None
    if current["event_id"]:
        if (
            current["status"] != "finished"
            or current["revision"] != current["event_version"]
            or not current["ends_at"]
            or current["ends_at"] > current["at"]
            or current["visibility"] not in ("public", "character")
            or (s.group and current["visibility"] != "public")
            or current["stage"] not in ("submitted", "confirmed")
        ):
            return None
    terms = _terms(inc.text)
    material = " ".join(
        filter(None, (current["topic"], current["milestone"], current["event_topic"]))
    )
    if forbidden(c, ctx, material) or SENSITIVE.search(material):
        return None
    overlap = terms & _terms(material)
    adjacent = (
        s.generation == current["generation"] + 1 and now - current["changed_at"] <= 120
    )
    if s.group and not current["event_id"]:
        # Ordinary room participation can receive feedback without a diary milestone.
        # Only a tightly attributable response clears the group's cooldown.
        unambiguous = adjacent and (
            len(attempts) == 1 or attempts[1]["changed_at"] < now - 120
        )
        directed = (inc.quoted and inc.reply_to == inc.target.bot_account) or (
            inc.target.bot_account in inc.mentions and bool(overlap)
        )
        return current if unambiguous and directed else None
    # Reply.sender_id proves who was quoted, not which message. Without a
    # retained outbound message ID, accept only an immediate, unambiguous quote.
    quoted = (
        inc.quoted
        and adjacent
        and (len(attempts) == 1 or attempts[1]["changed_at"] < now - 120)
        and re.fullmatch(
            r"(?:后来呢|然后呢|接着呢|结果呢|有新进展吗|怎么样了|收到了|收到啦|看到了|我看过了?|谢谢分享|谢谢你提醒)[?？。！!~]*",
            inc.text.strip(),
        )
    )
    matched = (
        len(overlap) >= 2
        or any(len(t) >= 3 for t in overlap)
        or (
            adjacent
            and bool(overlap)
            and (
                len(terms) <= 2
                or any(
                    word and mentions_topic(normalize(inc.text), word)
                    for word in (
                        current["topic"],
                        current["event_topic"],
                        current["milestone"],
                    )
                )
            )
        )
    )
    return current if matched or quoted else None


def _called(text: str, names: list[str]) -> bool:
    """Recognize a vocative without treating a name mentioned in passing as a call."""
    body = normalize(text)
    for name in map(normalize, names):
        if not name:
            continue
        word = re.escape(name)
        # Require a new clause. A colon often introduces reported speech,
        # and an embedded "问问小云" can describe a plan to ask someone later.
        if re.search(
            rf"(?:^|[,。!?]\s*)(?:(?:呼叫|问问|快来|你好|嗨|嘿|喂|hi\b|hello\b)\s*)?{word}"
            r"(?:$|[\s,。!?~]|你|在吗|在不在|来(?:一下|帮|看看|说说)|帮(?:我|忙|个)|"
            r"觉得|看看|说说|知道.{0,30}(?:吗|么|\?)|会不会|能不能|怎么|呢|呀|啊)",
            body,
        ):
            return True
    return False


def _boundary(
    msgs: list[Incoming], now: int, called: bool = False, *, model: bool = False
) -> str:
    """Do not revive an earlier invitation after someone else has taken the floor."""
    last = msgs[-1]
    if any(
        m.wake
        or m.native_reply
        or m.command
        or m.target.bot_account in m.mentions
        or (m.quoted and m.reply_to == m.target.bot_account)
        for m in msgs
    ):
        return "host_reply"
    if now - last.at > 30:
        return "topic_changed"
    if GROUP_NOTICE.fullmatch(last.text.strip()):
        return "no_increment"
    text = "\n".join(m.text for m in msgs)
    if not model and (SERIOUS.search(text) or DISPUTE.search(text)):
        return "inappropriate"
    if BOUNDARY.search(text):
        return "occupied"
    if not model and SHIFT.search(text):
        return "topic_changed"
    if DECLINE.search(last.text if model else text):
        return "closed"
    if CLOSED_END.search(last.text):
        return "closed"
    # A new public question can ask about a previous answer or solution.
    # Explicit stop requests, addressed replies and peer chats still win.
    if not model and not (
        (called or OPEN_ASK.search(last.text))
        and re.search(r"[吗呢？?]|(?:什么|怎么|哪[个种些]|几点|如何)", last.text)
    ):
        if CLOSED.search(text):
            return "closed"
        if ANSWERED.search(text):
            return "already_answered"
    if not model and (
        any(m.quoted or m.mentions or "@" in m.text for m in msgs)
        or (
            not called
            and re.search(
                r"你(?:觉得|说说|刚才|上次|怎么|那边|不是|先说)|咱俩|你俩", last.text
            )
        )
    ):
        return "pair_chat"
    if (
        not model
        and not called
        and len({m.user for m in msgs}) == 2
        and sum(a.user != b.user for a, b in zip(msgs, msgs[1:], strict=False)) >= 2
    ):
        return "pair_chat"
    if PENDING.search(last.text) and not (
        model and last.text.rstrip().endswith(("…", "..."))
    ):
        return "pending_more"
    if not model and not called and SMALL_TALK.fullmatch(last.text.strip()):
        return "no_increment"
    if (
        not model
        and len(msgs) >= 5
        and len({m.user for m in msgs[-6:]}) >= 3
        and last.at - msgs[-5].at <= 6
        and not (called or OPEN_ASK.search(last.text))
    ):
        return "fast_chat"
    return ""


def _contribution(
    c: DB,
    ctx: Access,
    speaker: Access,
    pacing: ContactIntensity,
    s: Scope,
    text: str,
    now: int,
    follow: bool,
) -> tuple[Row | None, bool]:
    """Rank only unused public facts. Private project notes never enter the model."""
    prior = None
    if follow:
        # A bare follow-up needs an unambiguous recent fact in this exact session.
        prior = one(
            c,
            """SELECT a.stage,e.project_id,e.ends_at,e.milestone,e.facts,json_extract(e.detail,'$.topic') AS topic
               FROM audience_progress a JOIN life_event e ON e.world_id=a.world_id AND e.id=a.event_id
               WHERE a.world_id=? AND a.audience_id=? AND a.updated_at BETWEEN ? AND ?
                 AND e.visibility='public' AND e.status='finished' AND e.ends_at<=a.updated_at
                 AND NOT EXISTS(SELECT 1 FROM route r WHERE r.world_id=a.world_id
                   AND r.audience_id=a.audience_id AND r.epoch=? AND r.umo<>?)
               ORDER BY a.updated_at DESC,(a.stage='submitted') DESC LIMIT 1""",
            (s.world, s.audience, now - 120, s.at, s.epoch, s.umo),
        )
        if not prior or prior["stage"] not in ("mentioned", "confirmed", "responded"):
            return None, False
    events = rows(
        c,
        f"""SELECT e.id,e.revision,e.milestone,e.facts,e.ends_at,e.project_id,
           json_extract(e.detail,'$.topic') AS topic,p.title,p.state,x.role AS involvement,
           json_extract(p.detail,'$.interests') AS interests,
           EXISTS(SELECT 1 FROM audience_progress a WHERE a.world_id=e.world_id
             AND a.event_id=e.id AND a.audience_id=?) OR
           EXISTS(SELECT 1 FROM candidate k WHERE k.world_id=e.world_id
             AND k.event_id=e.id AND k.contact_id=? AND {RESERVED}) AS reserved
           FROM life_event e LEFT JOIN project p ON p.world_id=e.world_id AND p.id=e.project_id
           LEFT JOIN audience_experience x ON x.world_id=e.world_id AND x.project_id=e.project_id AND x.contact_id=?
           WHERE e.world_id=? AND e.status='finished' AND e.visibility='public'
             AND e.starts_at>? AND e.ends_at<=?
              AND NOT EXISTS(SELECT 1 FROM audience_experience d WHERE d.world_id=e.world_id
                AND d.project_id=e.project_id AND d.contact_id=? AND d.role='declined')
           ORDER BY e.starts_at DESC LIMIT 16""",
        (s.audience, s.contact, s.member, s.world, now - 7 * 86400, now, s.contact),
    )
    bare_follow = prior and FOLLOW.fullmatch(normalize(text).rstrip(" ?。!啊呀~"))
    terms = _terms(text)
    previous_match = False
    if prior:
        previous = " ".join(
            filter(None, (prior["topic"], prior["milestone"], prior["facts"]))
        )
        if (
            forbidden(c, ctx, previous)
            or forbidden(c, speaker, previous)
            or SENSITIVE.search(previous)
        ):
            return None, False
        previous_match = bool(terms & _terms(previous))
    preferences = (
        unpack(speaker.contact["profile"]).get("interest", []) if pacing.stage else []
    )
    best, interested, top = None, False, 0
    for event in events:
        if event["reserved"] or event["involvement"] == "declined":
            continue
        topic = event["topic"] or ""
        public = normalize(" ".join((event["milestone"], topic, event["facts"])))
        if prior and (
            event["ends_at"] <= prior["ends_at"]
            or (
                event["facts"] == prior["facts"]
                and event["milestone"] == prior["milestone"]
            )
            or not (
                event["project_id"]
                and event["project_id"] == prior["project_id"]
                or topic
                and topic == prior["topic"]
                and _terms(topic)
            )
        ):
            continue
        overlap = terms & _terms(public)
        tags = unpack(event["interests"]) or []
        explicit = any(terms & _terms(tag) for tag in tags)
        active = event["state"] == "active" and bool(
            overlap or terms & _terms(event["title"])
        )
        if not (overlap or explicit or active or bare_follow or previous_match):
            continue
        if SENSITIVE.search(public) or any(
            rule.topics and not any(mentions_topic(public, k) for k in rule.topics)
            for rule in speaker.windows
        ):
            continue
        # Only the final speaker's current membership may influence the choice.
        # Neither the scores nor the profile or project keywords leave this query.
        common = bool(
            pacing.stage
            and (
                event["involvement"] or any(mentions_topic(public, x) for x in preferences)
            )
        )
        if pacing.stage.get("contact") == "shared" and not (common or prior):
            continue
        if pacing.stage.get("topics") and not any(
            mentions_topic(public, x) for x in pacing.stage["topics"]
        ):
            continue
        score = 1 + min(len(overlap), 6) * 3 + 5 * explicit + 3 * active
        score += min(8, pacing.weight // 20) * common
        if score <= top or forbidden(c, ctx, public) or forbidden(c, speaker, public):
            continue
        event["matched"] = common or len(overlap) >= 2
        event["topic_interest"] = explicit
        best, interested, top = event, explicit or active, score
    return best, interested


@dataclass(slots=True)
class Window:
    start: int
    due: int
    scope: Scope
    tick: int = 0
    parts: deque[Incoming] = field(default_factory=lambda: deque(maxlen=12))
    scopes: deque[Scope] = field(default_factory=lambda: deque(maxlen=12))

    @property
    def members(self) -> tuple[str, ...]:
        """Pair each profile-learning sample with its verified membership."""
        return tuple(scope.subject for scope in self.scopes)


@dataclass(frozen=True, slots=True, repr=False)
class ReplyEvidence:
    expires: int
    data: Row
    scope: Scope
    members: tuple[str, ...]
    includes_text: bool
    event_id: str
    revision: int
    tick: int


def observe_log(c: DB, s: Scope, reason: str, at: int) -> None:
    """Record a reason and group only, never the observed body."""
    c.execute(
        "INSERT INTO observation VALUES(?,?,?,?,?,NULL)",
        (s.world, uid(), s.contact, reason, at),
    )


class Air:
    """Coalesce group turns and keep at most one decision in flight per group."""

    def __init__(
        self,
        db: Database,
        providers: Any,
        host_history: Any = None,
        *,
        group_owner=None,
        generation: Callable[[str, str], int] | None = None,
    ):
        self.host_history = host_history
        self.db = db
        self.providers = providers
        self.group_owner = group_owner
        self.generation = generation
        self._windows: OrderedDict[tuple, Window] = OrderedDict()
        self._history: OrderedDict[tuple, deque[tuple[Scope, Incoming]]] = OrderedDict()
        self._lines: OrderedDict[tuple[str, int], ReplyEvidence] = OrderedDict()
        self._reviews: dict[tuple[str, str], asyncio.Task] = {}
        self._claimed: dict[tuple[str, str], Window] = {}
        self._recalls: OrderedDict[tuple[str, str, str], tuple[int, int]] = OrderedDict()

    def _current(self, item: Window | ReplyEvidence) -> bool:
        # A command, withdrawal or queued group arrival can supersede the
        # turn before a database generation has been written.
        scope = item.scope
        return (
            self.generation is None or self.generation(scope.umo, scope.group) == item.tick
        )

    def last_recall(self, target: Target, group: str) -> tuple[int, int]:
        """Return the local withdrawal timestamp and arrival sequence for this login."""
        route = (target.adapter, target.bot_account, group)
        if route in self._recalls:
            return self._recalls[route]
        if isinstance(self.host_history, HostHistory):
            return self.host_history.group_cutoff(*route), -1
        return 0, -1

    def retract(
        self,
        adapter: str,
        account: str,
        group: str,
        sender: str,
        message_id: str,
        tick: int,
    ) -> None:
        """Remove a withdrawn OneBot message and fence off older queued turns.

        Args:
            adapter: Verified platform instance.
            account: Current bot login.
            group: Original group, shared across isolated session origins.
            sender: Author reported by the platform.
            message_id: Withdrawn message ID, including negative IDs.
            tick: Arrival sequence of the notice.
        """
        if not sender or not message_id:
            return
        route = (adapter, account, group)
        self._recalls[route] = (clock(), tick)
        self._recalls.move_to_end(route)
        if len(self._recalls) > 256:
            self._recalls.popitem(last=False)
        for key, task in tuple(self._reviews.items()):
            window = self._claimed.get(key)
            if not window or not window.parts:
                continue
            target = window.parts[-1].target
            if (target.adapter, target.bot_account, window.scope.group) == route:
                task.cancel()
        for key, history in list(self._history.items()):
            last = history[-1][1]
            if (last.target.adapter, last.target.bot_account, last.group) != route:
                continue
            withdrawn = digest(adapter, account, last.umo, sender, message_id)
            kept = deque(
                ((s, m) for s, m in history if m.fingerprint != withdrawn),
                maxlen=history.maxlen,
            )
            if kept:
                self._history[key] = kept
            else:
                self._history.pop(key)

    def clear(self, world: str = "") -> None:
        """Drop transient evidence on opt-out or binding changes."""
        for key in tuple(self._reviews):
            if not world or key[0] == world:
                self._reviews.pop(key).cancel()
        for key in tuple(self._claimed):
            if not world or key[0] == world:
                self._claimed.pop(key)
        self._windows = OrderedDict(
            (k, v) for k, v in self._windows.items() if world and v.scope.world != world
        )
        self._history = OrderedDict(
            (k, v) for k, v in self._history.items() if world and k[0] != world
        )
        self._lines = OrderedDict(
            (k, v) for k, v in self._lines.items() if world and v.scope.world != world
        )

    def discard(self, jid: str, generation: int) -> None:
        """Forget a delivered or superseded group response."""
        self._lines.pop((jid, generation), None)

    def line(self, jid: str, generation: int) -> Row | None:
        """Only return a still-fresh thread for the originally scheduled reply."""
        entry = self._lines.get((jid, generation))
        return (
            entry.data
            if entry and entry.expires > clock() and self._current(entry)
            else None
        )

    @staticmethod
    def _speaker(
        c: DB,
        s: Scope,
        participants: tuple[str, ...],
        now: int,
        *,
        model: bool,
        resolved: dict[str, Access] | None = None,
    ) -> Access | None:
        speaker = None
        try:
            for member in dict.fromkeys((s.contact, *participants)):
                # Reuse only decisions from the same read transaction, scope
                # and instant. No permission snapshot survives a model call.
                ctx = resolved.get(member) if resolved is not None else None
                if ctx is None:
                    ctx = access(c, s.world, member, now)
                    if resolved is not None:
                        resolved[member] = ctx
                if (
                    ctx.version != s.policy
                    or ctx.contact["audience_id"] != s.audience
                    or not all(ctx.allows(k) for k in ("observe", "record", "reference"))
                    or (
                        member != s.contact
                        and (
                            ctx.paused_until > now
                            or ctx.contact["busy_until"] > now
                            or ctx.effects["group_reply"]["hard"]
                            and not ctx.allows("group_reply")
                        )
                    )
                    or (model and not ctx.allows("air_model"))
                ):
                    return None
                if member == s.member and ctx.contact["person_id"] == s.person:
                    speaker = ctx
            return speaker
        except Problem:
            return None

    @staticmethod
    def _gate(
        c: DB, ctx: Access, speaker: Access, at: int, jid: str = "", opening_job: str = ""
    ) -> tuple[ContactIntensity, Decision | None]:
        pacing = intensity(c, speaker)
        if not pacing.weight:
            return pacing, Decision("initiative_off")
        if (
            not ctx.allows("group_reply")
            or "group_reply" not in speaker.rules.types
            or speaker.rules.air == "watch"
            or pacing.stage.get("contact") == "never"
        ):
            return pacing, Decision("permission")
        for target in (ctx, speaker):
            code, _ = allowed_time(target, at)
            if code != "eligible":
                return pacing, Decision(code)
        if rest_until(ctx.config, at):
            return pacing, Decision("rest")
        # Count in the group's day with the stricter member and group ceilings.
        limits = replace(
            ctx, rules=speaker.rules.model_copy(update={"zone": ctx.rules.zone})
        )
        candidate = {
            "kind": "group_reply",
            "id": jid,
            "world_id": ctx.world,
            "opening_job": opening_job,
        }
        gate = frequency(c, candidate, limits, at, pacing=pacing)
        return pacing, gate

    def valid(self, c: DB, j: Row, now: int) -> bool:
        """Recheck all speakers before model use and before sharing the result."""
        entry = self._lines.get((j["id"], j["generation"]))
        return bool(
            entry
            and entry.expires > now
            and self._current(entry)
            and entry.scope.world == j["world_id"]
            and entry.scope.audience == j["audience_id"]
            and entry.scope.epoch == j["epoch"]
            and entry.scope.umo == j["umo"]
            and entry.event_id == (j["event_id"] or "")
            and entry.scope.generation == j["generation"]
            and (
                not entry.event_id
                or value(
                    c,
                    """SELECT 1 FROM life_event e WHERE world_id=? AND id=? AND revision=?
                   AND visibility='public' AND status='finished'
                   AND NOT EXISTS(SELECT 1 FROM audience_experience x WHERE x.world_id=e.world_id
                     AND x.project_id=e.project_id AND x.contact_id IN (?,?) AND x.role='declined')""",
                    (
                        entry.scope.world,
                        entry.event_id,
                        entry.revision,
                        entry.scope.member,
                        entry.scope.contact,
                    ),
                )
            )
            and (
                speaker := self._speaker(
                    c, entry.scope, entry.members, now, model=entry.includes_text
                )
            )
            and _tone_current(c, speaker, now, entry.event_id, entry.data["role_state"])
            and (fresh := access(c, j["world_id"], j["contact_id"], now)).contact[
                "generation"
            ]
            == entry.scope.generation
            and not self._gate(
                c,
                fresh,
                speaker,
                now,
                j["id"],
                entry.data.get("opening_job", ""),
            )[1]
        )

    def remember(self, s: Scope, inc: Incoming) -> None:
        """Keep a short, conversation-local tail of observed or submitted messages."""
        if not s.group or not inc.text or inc.command or SENSITIVE.search(inc.text):
            return
        key = (s.world, s.audience, s.umo)
        history = self._history.pop(key, deque(maxlen=36))
        if history and (history[-1][0].epoch, history[-1][0].policy) != (s.epoch, s.policy):
            history.clear()
        while history and history[0][1].at < inc.at - HISTORY_RETENTION:
            history.popleft()
        if not any(item.fingerprint == inc.fingerprint for _, item in history):
            history.append((s, replace(inc, text=_clip(inc.text, 400))))
        self._history[key] = history
        if len(self._history) > 256:
            self._history.popitem(last=False)

    @staticmethod
    def _submissions(
        c: DB, ctx: Access, umo: str, epoch: int, since: int, until: int
    ) -> list[Row]:
        """Return the role's submitted speech on the current group binding only."""
        return rows(
            c,
            f"""SELECT k.job_id,k.kind,k.generation,k.policy_version,o.changed_at,o.phase,
               sub.at AS submitted_at,sub.responded_at,json_extract(k.details,'$.sent_text') AS text
               FROM submission sub JOIN candidate k USING(world_id,job_id)
               JOIN job j ON j.world_id=sub.world_id AND j.id=sub.job_id
               JOIN outbox o USING(world_id,job_id) JOIN job_binding b USING(world_id,job_id)
               JOIN audience_endpoint d ON d.world_id=j.world_id AND d.audience_id=j.audience_id
               WHERE j.world_id=? AND j.audience_id=? AND sub.contact_id=? AND b.epoch=? AND {_SAME_ORIGIN}
               AND sub.at BETWEEN ? AND ? AND k.policy_version=? AND o.phase IN ('submitted','confirmed')
               ORDER BY sub.at DESC,j.id LIMIT 24""",
            (
                ctx.world,
                ctx.contact["audience_id"],
                ctx.contact["id"],
                epoch,
                digest(umo),
                umo,
                since,
                until,
                ctx.version,
            ),
        )

    async def earlier_turns(
        self, world: str, audience: str, umo: str, epoch: int, now: int, *, limit: int = 6
    ) -> tuple[tuple[Scope, Incoming], ...]:
        """Supplement a sparse live window with verified, read-only host context."""
        if self.host_history is None:
            return ()
        history = self._history.get((world, audience, umo))
        if not history:
            return ()
        fresh = [(s, i) for s, i in history if 0 <= now - i.at <= 900 and not i.bot]
        if not fresh or len(fresh) >= min(6, limit):
            return ()
        scope, anchor = fresh[0]
        target = anchor.target
        if scope.epoch != epoch or umo != f"{target.adapter}:GroupMessage:{scope.group}":
            return ()

        def enabled(c: DB):
            ctx = self._speaker(c, scope, (scope.subject,), now, model=True)
            if not ctx or not ctx.rules.use_recent_dialogue:
                return 0
            return value(
                c,
                """SELECT b.changed_at FROM current_binding b
                JOIN audience_endpoint e USING(world_id)
                WHERE b.world_id=? AND b.epoch=? AND b.state='active' AND e.audience_id=?
                AND e.umo=? AND e.adapter=? AND e.platform=? AND e.bot_account=?
                AND NOT EXISTS(SELECT 1 FROM route r WHERE r.umo=e.umo
                    AND (r.world_id!=b.world_id OR r.epoch!=b.epoch))""",
                (
                    world,
                    epoch,
                    audience,
                    umo,
                    target.adapter,
                    target.platform,
                    target.bot_account,
                ),
            )

        start = await self.db.read(enabled)
        if not start:
            return ()
        extra = await self.host_history.group_recent(
            target.adapter,
            umo,
            0,
            anchor.user,
            target.bot_account,
            observed=(anchor.at, anchor.text),
        )
        if not extra or self._history.get((world, audience, umo)) is not history:
            return ()

        def approved(c: DB):
            result = []
            # Native platform history does not preserve the original message
            # ID. Never restore pre-withdrawal text from that fallback.
            cutoff, _ = self.last_recall(target, scope.group)
            for item in extra:
                at = item["at"]
                user = item["sender"]["user_id"]
                if (
                    item["role"] != "user"
                    or at <= cutoff
                    or not max(start, now - 900) <= at <= anchor.at
                    or SENSITIVE.search(item["text"])
                    or any(
                        msg.at >= at - 5 and msg.user == user and msg.text == item["text"]
                        for _, msg in history
                    )
                ):
                    continue
                member = one(
                    c,
                    """SELECT t.id,t.person_id FROM contact t
                    JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
                    WHERE t.world_id=? AND t.audience_id=? AND t.hidden=0
                    AND p.adapter=? AND p.bot_account=? AND p.platform=? AND p.account_id=?""",
                    (
                        world,
                        audience,
                        target.adapter,
                        target.bot_account,
                        target.platform,
                        user,
                    ),
                )
                if not member:
                    continue
                previous = replace(
                    scope, member=member["id"], person=member["person_id"], at=at
                )
                # The same per-member policy check used for live messages runs
                # again in _thread / recent_dialogue before the model sees this.
                result.append(
                    (
                        previous,
                        Incoming(
                            target,
                            umo,
                            user,
                            item["sender"].get("nickname", ""),
                            scope.group,
                            "",
                            digest("host-history", umo, item["record_id"]),
                            at,
                            item["text"] or "（提及群友）",
                            wake=False,
                            mentions=tuple(item.get("mentioned_user_ids", ())),
                            quoted=bool(item.get("reply_to")),
                            reply_to=item.get("reply_to_user_id", ""),
                        ),
                    )
                )
            return tuple(result)

        return await self.db.read(approved)

    def recent_dialogue(
        self,
        c: DB,
        ctx: Access,
        umo: str,
        epoch: int,
        now: int,
        *,
        older: tuple[tuple[Scope, Incoming], ...] = (),
    ) -> list[Row]:
        """Merge observed speech with the role's actual replies, within one group budget."""
        history = self._history.get((ctx.world, ctx.contact["audience_id"], umo), ())
        if not history:
            return []
        target = history[-1][1].target
        turns = []
        for item in self._submissions(c, ctx, umo, epoch, now - HISTORY_RETENTION, now):
            if (
                item["text"]
                and item["changed_at"] <= now
                and not SENSITIVE.search(item["text"])
                and not forbidden(c, ctx, item["text"])
            ):
                turns.append(
                    (
                        item["changed_at"],
                        {
                            "role": "assistant",
                            "sender": speaker_identity(
                                target.bot_account, target.persona_name
                            ),
                            "text": _clip(item["text"], 200),
                        },
                    )
                )
        verified: dict[str, Access | None] = {}
        resolved = {ctx.contact["id"]: ctx}
        for scope, message in (*older, *history):
            if (
                scope.epoch != epoch
                or scope.policy != ctx.version
                or not 0 <= now - message.at <= HISTORY_RETENTION
                or forbidden(c, ctx, message.text)
            ):
                continue
            if scope.subject not in verified:
                verified[scope.subject] = self._speaker(
                    c, scope, (scope.subject,), now, model=True, resolved=resolved
                )
            author = verified[scope.subject]
            if not author or forbidden(c, author, message.text):
                continue
            entry = {
                "role": "assistant" if message.bot else "user",
                "sender": speaker_identity(message.user, message.name),
                "text": _clip(message.text, 200),
            }
            if message.mentions:
                entry["mentioned_user_ids"] = list(message.mentions[:8])
            if message.reply_to:
                entry["reply_to_user_id"] = message.reply_to
            elif message.quoted:
                entry["reply_to"] = "片段外"
            turns.append((message.at, entry))
        turns.sort(key=lambda pair: pair[0])
        for at, entry in turns:
            entry["seconds_from_window"] = at - now
        mark_audience([entry for _, entry in turns], target.bot_account)
        result = []
        remaining = HISTORY_BUDGET
        for at, entry in reversed(turns):
            del entry["seconds_from_window"]
            entry["minutes_ago"] = (now - at) // 60
            cost = estimate(pack(entry)) + 1
            if cost > remaining:
                available = remaining - estimate(pack({**entry, "text": ""})) - 2
                if available < 16:
                    break
                entry["text"] = _clip(entry["text"], available)
                cost = estimate(pack(entry)) + 1
                if cost > remaining:
                    break
            result.append(entry)
            remaining -= cost
            if len(result) >= ctx.rules.recent_dialogue_limit:
                break
        return list(reversed(result))

    def _thread(
        self,
        c: DB,
        s: Scope,
        msgs: list[Incoming],
        ctx: Access,
        speaker: Access,
        now: int,
        recent: tuple[tuple[Scope, Incoming], ...],
        submissions: list[Row],
        opening: Row | None,
        *,
        resolved: dict[str, Access],
        model: bool = True,
    ) -> tuple[list[list], tuple[str, ...]]:
        """Include recent approved group history and mark the role's own turns explicitly."""
        current = {m.fingerprint for m in msgs}
        sparse = (
            len(msgs) < 4
            and sum(0 <= now - msg.at <= 900 and not msg.bot for _, msg in recent) < 8
        )
        horizon = HISTORY_RETENTION if sparse else 900
        history = []
        member_refs = {}
        verified: dict[str, bool] = {}
        for scope, item in recent:
            if (
                scope.epoch != s.epoch
                or scope.policy != s.policy
                or item.at < now - horizon
                or item.at > (msgs[-1].at if item.bot else msgs[0].at)
                or item.fingerprint in current
                or forbidden(c, ctx, item.text)
                or forbidden(c, speaker, item.text)
            ):
                continue
            if scope.subject not in verified:
                verified[scope.subject] = bool(
                    self._speaker(
                        c, s, (s.member, scope.subject), now, model=model, resolved=resolved
                    )
                )
            if not verified[scope.subject] or (
                scope.subject != s.member
                and forbidden(c, resolved[scope.subject], item.text)
            ):
                continue
            history.append(
                (
                    item.at,
                    item.fingerprint,
                    item.user,
                    item.name,
                    item.text,
                    item.bot,
                    item.reply_key,
                    item.quoted,
                    scope.subject,
                    item.mentions,
                    item.reply_to,
                )
            )
        # Proactive submissions survive a plugin reload. Only actual, successful
        # submissions from the same binding and policy contribute to history.
        for item in submissions:
            if (
                item["text"]
                and now - horizon <= item["changed_at"] <= msgs[-1].at
                and not SENSITIVE.search(item["text"])
                and not forbidden(c, ctx, item["text"])
                and not forbidden(c, speaker, item["text"])
            ):
                history.append(
                    (
                        item["changed_at"],
                        item["job_id"],
                        msgs[-1].target.bot_account,
                        msgs[-1].target.persona_name,
                        item["text"],
                        True,
                        "",
                        False,
                        "",
                        (),
                        "",
                    )
                )
        history.sort(key=lambda item: item[0])
        anchors = {item.reply_key for item in msgs if item.reply_key}
        if opening:
            anchors.add(opening["key"])
        limit = 18 if sparse else 12
        history = [
            item
            for index, item in enumerate(history)
            if index >= len(history) - limit or item[1] in anchors
        ]
        refs = {item[1]: f"h{i}" for i, item in enumerate(history)}
        refs.update({item.fingerprint: f"m{i}" for i, item in enumerate(msgs)})
        thread = []
        for (
            at,
            key,
            user,
            name,
            body,
            bot,
            reply_key,
            quoted,
            member,
            mentions,
            reply_to,
        ) in history:
            thread.append(
                [
                    refs[key],
                    speaker_identity(user, name),
                    _clip(body, 120 if at < now - 900 else 240),
                    refs.get(reply_key, "片段外" if quoted else ""),
                    at - msgs[0].at,
                    "assistant" if bot else "user",
                    "current" if bot and at > msgs[0].at else "history",
                    list(mentions[:8]),
                    reply_to,
                ]
            )
            if member:
                member_refs[refs[key]] = member
        for i, item in enumerate(msgs):
            thread.append(
                [
                    f"m{i}",
                    speaker_identity(item.user, item.name),
                    _clip(item.text, 240),
                    refs.get(item.reply_key, "片段外" if item.quoted else ""),
                    item.at - msgs[0].at,
                    "user",
                    "current",
                    list(item.mentions[:8]),
                    item.reply_to,
                ]
            )
        # Stable ordering ensures a same-second assistant entry comes before
        # the human anchor. The last entry is always the human turn being judged.
        thread.sort(key=lambda item: item[4])
        entries = [thread_message(row) for row in thread]
        mark_audience(entries, msgs[-1].target.bot_account)
        for row, entry in zip(thread, entries, strict=True):
            row.append(entry.get("address", ""))
        opening_ref = refs.get(opening["key"], "") if opening else ""
        thread = _bounded_thread(thread, opening_ref)
        if opening:
            opening["ref"] = opening_ref
        return thread, tuple(
            dict.fromkeys(member_refs[item[0]] for item in thread if item[0] in member_refs)
        )

    def feed(
        self, s: Scope, inc: Incoming, delay: int, *, remember: bool = True, tick: int = 0
    ) -> int | None:
        """Merge gated snapshots and return the next eligible wake-up for this group."""
        if not s.group or inc.bot:
            return
        _, withdrawn = self.last_recall(inc.target, inc.group)
        if tick <= withdrawn:
            return
        lane = s.world, s.audience
        pending = self._claimed.get(lane)
        if pending and (tick > pending.tick or s.generation > pending.scope.generation):
            if task := self._reviews.get(lane):
                task.cancel()
        if remember:
            self.remember(s, inc)
        if (
            inc.wake
            or inc.native_reply
            or inc.command
            or not inc.text
            or SENSITIVE.search(inc.text)
        ):
            for key in list(self._windows):
                if key[:2] == (s.world, s.audience):
                    self._windows.pop(key, None)
            return
        key = (s.world, s.audience, inc.umo)
        old = self._windows.pop(key, None)
        # The running judgment will be stale. Keep its unanswered messages
        # eligible as targets when a short interjection arrives mid-inference.
        if old is None and pending:
            old = replace(pending, parts=pending.parts.copy(), scopes=pending.scopes.copy())
        if (
            old is None
            or old.tick <= withdrawn
            or old.scope.epoch != s.epoch
            or old.scope.policy != s.policy
            or old.scope.umo != s.umo
            or old.scope.generation + 1 != s.generation
        ):
            old = Window(inc.at, inc.at + delay, s)
        old.parts.append(inc)
        old.scopes.append(s)
        while old.parts and inc.at - old.parts[0].at > WINDOW_SPAN:
            old.parts.popleft()
            old.scopes.popleft()
        old.start = old.parts[0].at
        old.scope = s
        old.tick = tick
        # Wait for a real pause, even when the group is continuously active.
        # The bounded history still supplies context outside the current window.
        old.due = inc.at + delay
        self._windows[key] = old
        if len(self._windows) > 256:
            self._windows.popitem(last=False)
        return None if pending else old.due

    def deadline(self, default: int) -> int:
        """Expose the next coalescing deadline to the shared alarm."""
        return min(
            (
                window.due
                for key, window in self._windows.items()
                if key[:2] not in self._claimed
            ),
            default=default,
        )

    def take(self, now: int) -> list[Window]:
        """Drain due windows without allocating per-message tasks."""
        pending = []
        for key, window in list(self._windows.items()):
            if window.due <= now and key[:2] not in self._claimed:
                if not self._current(window):
                    self._windows.pop(key)
                    continue
                self._claimed[key[:2]] = window
                pending.append(self._windows.pop(key))
                if len(pending) >= 8:
                    break
        self._lines = OrderedDict((k, v) for k, v in self._lines.items() if v.expires > now)
        self._history = OrderedDict(
            (k, v)
            for k, v in self._history.items()
            if v and v[-1][1].at >= now - HISTORY_RETENTION
        )
        return pending

    def release(self, window: Window) -> None:
        """Release this exact queued window, including work dropped by the scheduler."""
        key = window.scope.world, window.scope.audience
        if self._claimed.get(key) is window:
            self._claimed.pop(key)

    async def _judge(
        self,
        window: Window,
        msgs: list[Incoming],
        ctx: Access,
        source: Row,
        interested: bool,
        members: tuple[str, ...],
        patience: str,
        persona: str,
        thread: list[list],
    ) -> tuple[str, str, bool, Row]:
        """Give the model a bounded decision window with verified platform senders."""
        s = window.scope
        last = msgs[-1]
        age = max(0, clock() - last.at)
        profile = unpack(ctx.contact["profile"])
        floor = {
            "近期群友人数": len(
                {item[1].get("user_id") for item in thread if item[5] == "user"}
            ),
            "最近一分钟自己的发言数": sum(
                item[5] == "assistant" and item[4] >= last.at - msgs[0].at - 60
                for item in thread
            ),
            "人数": len({x.user for x in msgs}),
            "身份范围": {
                "platform": last.target.platform,
                "platform_instance": last.target.adapter,
                "group_id": last.group,
                "self": speaker_identity(last.target.bot_account, last.target.persona_name),
            },
            "消息数": len(msgs),
            "跨度秒": max(0, last.at - msgs[0].at),
            "距末条秒": age,
            "末位连续发言": len(msgs) > 1 and last.user == msgs[-2].user,
            "末位消息引用他人": bool(
                last.quoted and last.reply_to != last.target.bot_account
            ),
            "末位消息提及其他群友": bool(
                last.mentions and last.target.bot_account not in last.mentions
            ),
            "建议": patience,
            "群规": profile.get("group_rules", ""),
            "互动强度": ctx.rules.initiative_level,
            "角色当前状态": source.get("role_state", {}),
            "群资料": profile_context(
                profile,
                group=True,
                purpose="air",
                focus=" ".join(item[2] for item in thread[-6:]),
                limit=500,
            ),
        }
        contribution = {
            "兴趣相关": interested,
        }
        if source["id"]:
            contribution["公开经历"] = (source["milestone"] + " " + source["facts"])[:240]
        if source.get("called"):
            contribution["呼唤"] = "末位发言可能正在呼唤当前角色，请结合完整话轮确认。"
        if source.get("tags"):
            contribution["关注话题"] = source["tags"]
        if opening := source.get("opening"):
            contribution["角色上一条发言编号"] = opening["ref"]
        deadline = last.at + REVIEW_HORIZON

        def check(c: DB):
            at = clock()
            current = access(c, s.world, s.contact, at)
            if (
                at >= deadline
                or not self._current(window)
                or current.contact["generation"] != s.generation
                or not current.settings["delivery"]
                or not current.allows("group_reply")
                or not (speaker := self._speaker(c, s, members, at, model=True))
                or not _tone_current(c, speaker, at, source["id"], source["role_state"])
                or self._gate(
                    c,
                    current,
                    speaker,
                    at,
                    opening_job=source.get("opening", {}).get("job_id", ""),
                )[1]
                or (
                    source["id"]
                    and not value(
                        c,
                        "SELECT 1 FROM life_event WHERE world_id=? AND id=? AND revision=? AND visibility='public' AND status='finished'",
                        (s.world, source["id"], source["revision"]),
                    )
                )
            ):
                raise Problem("群话题已更新。", 409)

        remaining = deadline - clock()
        if remaining <= 1:
            return "topic_changed", "neutral", False, {}
        try:
            # Bound all attempts, including queueing and switching to the alternate.
            budget_until = asyncio.get_running_loop().time() + remaining
            async with asyncio.timeout_at(budget_until):
                result = await self.providers.run(
                    s.world,
                    "air",
                    {
                        "mode": ctx.rules.air,
                        "thread": thread,
                        "contribution": contribution,
                        "rules": floor,
                    },
                    persona=persona,
                    contact=s.contact,
                    umo=s.umo,
                    epoch=s.epoch,
                    policy=s.policy,
                    deadline=remaining,
                    budget_until=budget_until,
                    check=check,
                )
        except TimeoutError:
            return "air_timeout", "neutral", False, {}
        except Problem as exc:
            if exc.code == 429:
                return "quota", "neutral", False, {}
            if exc.code == 409:
                return "topic_changed", "neutral", False, {}
            return (
                (
                    "air_timeout"
                    if getattr(exc, "reason", "") == "timeout"
                    else "air_unavailable"
                ),
                "neutral",
                False,
                {},
            )
        reason = result["reason"]
        reply = result["action"] == "reply" and reason in (
            "open_invitation",
            "follow_up",
            "new_progress",
        )
        target = result["ref"] if reply else ""
        if reply and not any(
            item[0] == target and item[5] == "user" and item[6] == "current"
            for item in thread
        ):
            return "topic_changed", "neutral", False, {}
        if reply and any(item[0] == target and item[9] in PEER for item in thread):
            return "pair_chat", "neutral", False, {}
        if reply:
            # A later interjection can leave a question open. A refusal or an
            # explicit topic change ends it, even if the judge prefers the old turn.
            index = int(target[1:])
            if any(DECLINE.search(item.text) for item in msgs[index:]):
                return "closed", "neutral", False, {}
            if any(
                SHIFT.search(item.text) or CLOSED_END.search(item.text)
                for item in msgs[index + 1 :]
            ):
                return "topic_changed", "neutral", False, {}
        return (
            reason,
            result["tone"],
            reply,
            {
                "ref": target,
                "intent": result.get("intent", ""),
                "use_fact": result.get("use_fact", False),
            }
            if reply
            else {},
        )

    async def evaluate(
        self, window: Window, *, allow_model: bool = False, persona: str = ""
    ) -> None:
        """Finish the active window before allowing the next one to run."""
        key = window.scope.world, window.scope.audience
        if self._claimed.get(key) is not window:
            return
        try:
            if self._current(window):
                await self._evaluate(window, allow_model=allow_model, persona=persona)
        finally:
            self.release(window)

    async def _evaluate(
        self, window: Window, *, allow_model: bool = False, persona: str = ""
    ) -> None:
        """Reject direct address, closed threads, interruptions and stale model results."""
        now = clock()
        s = window.scope
        turns = [
            (scope, msg)
            for scope, msg in zip(window.scopes, window.parts, strict=True)
            if now - msg.at <= 90
        ]
        if not turns:
            return
        msgs = [msg for _, msg in turns]
        last = msgs[-1]
        members = tuple(dict.fromkeys(scope.subject for scope, _ in turns))
        text = " ".join(x.text for x in msgs)[-900:]
        follow = bool(FOLLOW.search(last.text))
        invite = bool(OPEN_ASK.search(last.text))
        focus = last.text
        if len(msgs) > 1 and last.user == msgs[-2].user and not follow:
            # Let a split invitation finish without reviving an unrelated older subject.
            if invite and not _terms(last.text):
                focus = msgs[-2].text + " " + last.text
            elif OPEN_ASK.search(msgs[-2].text) and not _terms(msgs[-2].text):
                invite = True
        carried_invite = (
            len(msgs) > 1
            and SMALL_TALK.fullmatch(focus.strip())
            and OPEN_ASK.search(msgs[-2].text)
        )
        if carried_invite:
            # A brief acknowledgement may leave a public question unanswered.
            # Only model mode can nominate this window; rule mode still skips it.
            focus, invite = msgs[-2].text, True
        discussion = len(_terms(text)) >= 2 and (
            bool(DISCUSS.search(text)) or len(msgs) > 1
        )
        older = (
            await self.earlier_turns(s.world, s.audience, s.umo, s.epoch, now)
            if allow_model
            else ()
        )
        recent = (*older, *self._history.get((s.world, s.audience, s.umo), ()))
        thread: list[list] = []
        prior_members: tuple[str, ...] = ()
        resume_at = 0

        def context(c: DB):
            nonlocal thread, prior_members, discussion, resume_at
            ctx = access(c, s.world, s.contact, now)
            resolved = {s.contact: ctx}
            if ctx.contact["generation"] != s.generation or not (
                speaker := self._speaker(c, s, members, now, model=False, resolved=resolved)
            ):
                return None
            names = [
                last.target.persona_name,
                ctx.config.label,
                *(
                    name.strip()
                    for name in PROFILE_TAGS.split(ctx.config.aliases)
                    if 0 < len(name.strip()) <= 40
                ),
                *speaker.rules.reply_aliases,
            ]
            called = _called(focus, names)
            boundary = _boundary(
                msgs,
                now,
                called,
                model=ctx.rules.air in ("quiet", "natural", "active"),
            )
            if carried_invite and ctx.rules.air == "off" and not boundary:
                boundary = "no_increment"
            if ctx.rules.air == "watch":
                return ctx, None, False, False, boundary or "observe", None
            if not ctx.allows("group_reply") or not ctx.settings["delivery"]:
                return None
            gate = boundary
            if not gate and (
                forbidden(c, ctx, text)
                or forbidden(c, speaker, focus)
                or any(
                    forbidden(c, resolved[scope.subject], msg.text) for scope, msg in turns
                )
            ):
                gate = "topic"
            if gate:
                return ctx, None, False, False, gate, None
            modes = ("off", "watch", "quiet", "natural", "active")
            if modes.index(speaker.rules.air) < modes.index(ctx.rules.air):
                if speaker.rules.air == "off":
                    return ctx, None, False, False, "permission", None
                ctx = replace(
                    ctx, rules=ctx.rules.model_copy(update={"air": speaker.rules.air})
                )
            # An open public question can call for a small suggestion even when
            # there is no publishable life event. Never invent an experience or
            # store a group utterance as a life event, topic or task description.
            allow_text = all(member.allows("air_model") for member in resolved.values())
            # Read once per merged window. Both follow-up detection and the
            # model context use the same verified submission snapshot.
            submissions = (
                self._submissions(c, ctx, s.umo, s.epoch, now - HISTORY_RETENTION, last.at)
                if allow_text
                else []
            )
            opening = None
            if (
                allow_text
                and not called
                and not invite
                and any(ch.isalnum() for ch in focus)
            ):
                candidate = next(
                    (
                        item
                        for item in submissions
                        if item["kind"] in ("group_open", "group_reply")
                        and item["submitted_at"] >= msgs[0].at - 120
                    ),
                    None,
                )
                if (
                    candidate
                    and candidate["text"]
                    and (
                        candidate["responded_at"] is None
                        or msgs[0].at <= candidate["responded_at"] <= last.at
                    )
                    and 0
                    < s.generation - candidate["generation"]
                    <= (len(msgs) if ctx.rules.air == "off" else max(6, len(msgs)))
                    and 0 <= last.at - candidate["changed_at"] <= 120
                    and not SENSITIVE.search(candidate["text"])
                    and not forbidden(c, ctx, candidate["text"])
                    and not forbidden(c, speaker, candidate["text"])
                ):
                    opening = {
                        "job_id": candidate["job_id"],
                        "key": candidate["job_id"],
                        "text": _clip(candidate["text"], 800),
                        "at": candidate["changed_at"],
                    }
                # Native replies are also valid openings, but never trigger a
                # decision on their own. Require an adjacent human message.
                for previous, item in reversed(recent):
                    if not item.bot:
                        continue
                    if (
                        previous.epoch == s.epoch
                        and previous.policy == s.policy
                        and 0
                        < s.generation - previous.generation
                        <= (len(msgs) if ctx.rules.air == "off" else max(6, len(msgs)))
                        and 0 <= last.at - item.at <= 120
                        and (not opening or item.at > opening["at"])
                        and self._speaker(
                            c,
                            s,
                            (s.member, previous.subject),
                            now,
                            model=True,
                            resolved=resolved,
                        )
                        and not forbidden(c, ctx, item.text)
                        and not forbidden(c, speaker, item.text)
                    ):
                        opening = {
                            "job_id": "",
                            "key": item.fingerprint,
                            "text": item.text,
                            "at": item.at,
                        }
                    break
            if (
                opening
                and (ctx.rules.air == "off" or SMALL_TALK.fullmatch(focus.strip()))
                and not ROLE_QUESTION.search(opening["text"])
            ):
                opening = None
            if opening and any(
                rule.topics
                and not any(
                    mentions_topic(normalize(focus + " " + opening["text"]), tag)
                    for tag in rule.topics
                )
                for rule in speaker.windows
            ):
                opening = None
            pacing, blocked = self._gate(
                c, ctx, speaker, now, opening_job=opening["job_id"] if opening else ""
            )
            if blocked:
                if (
                    opening
                    and blocked.code in ("cooldown", "engagement_cooldown")
                    and now < blocked.next_at <= last.at + 25
                ):
                    resume_at = blocked.next_at
                return ctx, None, False, False, blocked.code, None
            penalty, _ = engagement(c, ctx, "group_reply", now)
            pacing = replace(pacing, weight=max(0, pacing.weight - penalty))
            if allow_text:
                thread, prior_members = self._thread(
                    c,
                    s,
                    msgs,
                    ctx,
                    speaker,
                    now,
                    recent,
                    submissions,
                    opening,
                    resolved=resolved,
                )
                if called and thread[-1][9] in ("peer_followup", "peer_answer"):
                    thread[-1][9] = "self"
                if thread[-1][9] in PEER:
                    return ctx, None, False, False, "pair_chat", None
                if opening and (not opening["ref"] or thread[-1][9] == "public"):
                    opening = None
                # Recent turns are conversational evidence even when the reply
                # uses different words (e.g. a short answer or a related joke).
                if ctx.rules.air in ("natural", "active"):
                    discussion = discussion or any(
                        item[4] >= -120 and _terms(item[2]) for item in thread[:-1]
                    )
            elif ctx.rules.air == "off" and not called:
                # Local-only participation must also respect a peer exchange
                # across short pauses. Never forward this local thread.
                tail = tuple((p, m) for p, m in recent if 0 <= last.at - m.at <= 90)
                if any(
                    m.quoted or m.mentions or m.text.startswith(("@", "＠"))
                    for _, m in tail
                ):
                    local, _ = self._thread(
                        c,
                        s,
                        msgs,
                        ctx,
                        speaker,
                        now,
                        tail,
                        [],
                        None,
                        resolved=resolved,
                        model=False,
                    )
                    if local[-1][9] in PEER:
                        return ctx, None, False, False, "pair_chat", None
            source, interested = _contribution(
                c, ctx, speaker, pacing, s, focus, now, follow and not invite
            )
            focus_key = normalize(focus)
            profile_interests = [
                re.sub(
                    r"^(?:兴趣(?:是|为)?|爱好(?:是|为)?|喜欢|热爱)[:：\s]*", "", tag.strip()
                )
                for tag in PROFILE_TAGS.split(
                    ctx.config.interests + "\n" + ctx.config.likes
                )
            ]
            topic_tags = list(
                dict.fromkeys(
                    tag
                    for tag in (
                        *speaker.rules.reply_interests,
                        *(
                            tag
                            for tag in profile_interests
                            if 2 <= len(normalize(tag)) <= 30
                        ),
                        *unpack(ctx.contact["profile"]).get("interest", []),
                        *(tag for rule in ctx.windows for tag in rule.topics),
                    )
                    if mentions_topic(focus_key, tag)
                    and not SENSITIVE.search(tag)
                    and not forbidden(c, ctx, tag)
                    and not forbidden(c, speaker, tag)
                )
            )[:8]
            selected = bool(topic_tags)
            if opening:
                source = {
                    "id": "",
                    "revision": 0,
                    "milestone": "延续群聊话题",
                    "facts": "",
                    "matched": True,
                    "topic_interest": selected,
                    "opening": opening,
                }
                interested = selected
            if not source:
                model_mode = ctx.rules.air in ("quiet", "natural", "active")
                meaningful = bool(_terms(focus)) or bool(
                    re.search(r"[a-zA-Z0-9]{2,}", focus)
                )
                open_topic = invite and (meaningful or len(msgs) > 1)
                conversational = (
                    allow_text
                    and model_mode
                    and ctx.rules.air != "quiet"
                    and (meaningful or discussion)
                    and (
                        not SMALL_TALK.fullmatch(focus.strip())
                        or any(
                            item[6] == "current" and _terms(item[2]) for item in thread[:-1]
                        )
                    )
                )
                if (
                    (
                        called
                        or (selected and not (follow and not invite))
                        or (open_topic and allow_text)
                        or conversational
                    )
                    and not any(
                        rule.topics
                        and not any(mentions_topic(focus_key, x) for x in rule.topics)
                        for rule in speaker.windows
                    )
                    and (pacing.stage.get("contact") != "shared" or selected)
                    and (
                        not pacing.stage.get("topics")
                        or any(mentions_topic(focus_key, x) for x in pacing.stage["topics"])
                    )
                ):
                    source = {
                        "id": "",
                        "revision": 0,
                        "milestone": "、".join(topic_tags)[:80]
                        or ("呼唤角色" if called else "群内讨论"),
                        "facts": "",
                        "matched": selected,
                        "topic_interest": selected,
                    }
                    interested = selected
            if source:
                current = life.state(c, s.world, now, public=True)
                activity = one(
                    c,
                    """SELECT visibility,milestone FROM life_event WHERE world_id=? AND status='ongoing'
                       AND starts_at<=? AND ends_at>? ORDER BY starts_at DESC LIMIT 1""",
                    (s.world, now, now),
                )
                mood = current["mood"]
                if (
                    SENSITIVE.search(mood)
                    or forbidden(c, ctx, mood)
                    or forbidden(c, speaker, mood)
                ):
                    mood = "平常状态"
                ongoing = "有空闲时间"
                if activity:
                    ongoing = "正在处理自己的安排"
                    if (
                        activity["visibility"] == "public"
                        and not SENSITIVE.search(activity["milestone"])
                        and not forbidden(c, ctx, activity["milestone"])
                        and not forbidden(c, speaker, activity["milestone"])
                    ):
                        ongoing = _clip(activity["milestone"], 100)
                source.update(
                    role_state={
                        "心情": _clip(mood, 100),
                        "精力": current["energy"],
                        "交流意愿": current["social"],
                        "当前活动": ongoing,
                    },
                    called=called,
                    engagement_penalty=penalty,
                    tags=topic_tags,
                    rule_call=speaker.rules.reply_call and ctx.rules.reply_call,
                    rule_interest=speaker.rules.reply_interest and ctx.rules.reply_interest,
                    rule_invite=speaker.rules.reply_invitation
                    and ctx.rules.reply_invitation,
                )
                if source["id"] and not SERIOUS.search(focus):
                    from .conversation import TASK

                    if not TASK.search(focus) and (
                        tone := project_mood.hint(
                            c, s.world, now, public=True, ctx=speaker, event_id=source["id"]
                        )
                    ):
                        source["role_state"]["项目语气"] = tone
                interested = interested or selected
            return ctx, source, interested, allow_text, "", pacing

        data = await self.db.read(context)
        if (
            not data
            or not self._current(window)
            or self._claimed.get((s.world, s.audience)) is not window
        ):
            return
        if resume_at:
            key = (s.world, s.audience, s.umo)
            if key not in self._windows and len(self._windows) < 256:
                self._windows[key] = replace(window, due=resume_at)
            return
        ctx, source, interested, allow_text, gate, pacing = data
        opening = source.get("opening") if source else None
        follow = follow or bool(opening)
        relevant = (source["milestone"] + " " + source["facts"])[:240] if source else ""
        mode = ctx.rules.air
        model_enabled = mode in ("quiet", "natural", "active")
        members = tuple(dict.fromkeys((*members, *prior_members)))
        reason = ""
        reply = False
        tone = "neutral"
        judgment: Row = {}
        reviewed = False
        weight = pacing.weight if pacing else 0
        if gate:
            reason = gate
        elif model_enabled and not allow_text:
            reason = "permission"
        elif not source:
            reason = "no_increment"
        elif mode == "off":
            if source["called"] and source["rule_call"]:
                reason, reply = "open_invitation", True
            elif opening and source["rule_invite"]:
                reason, reply = "follow_up", True
            elif follow and not invite and source["id"] and source["rule_invite"]:
                reason, reply = "follow_up", True
            elif (
                invite
                and source["rule_invite"]
                and (
                    allow_text
                    or source["id"]
                    and (source["matched"] or not pacing.stranger)
                )
            ):
                reason, reply = "open_invitation", True
            elif (
                source["rule_interest"]
                and interested
                and weight >= 75
                and len(focus) >= 8
                and (
                    source["tags"]
                    and DISCUSS.search(focus)
                    or not pacing.stranger
                    and source["topic_interest"]
                    and (not pacing.unfamiliar or DISCUSS.search(focus))
                )
            ):
                reason, reply = "new_progress", True
            else:
                reason = "uncertain"
        elif not allow_model:
            reason = "model_paused"
        elif mode == "quiet" and not (follow or invite or source["called"]):
            reason = "uncertain"
        else:
            if pacing.stranger:
                patience = "初次接触。优先回应呼唤、公开提问或对自己的回应；共同话题里可以随口回应或给出相关观点，保持礼貌与适当距离。"
            elif pacing.unfamiliar:
                patience = "交流不多。公开讨论中可以简短接话，也可以回应明确邀请；避免主动假定私下关系。"
            else:
                patience = "相互熟悉。像普通群友一样接话，简短表达看法、共鸣或好奇，尊重别人的话轮。"
            if source.get("engagement_penalty", 0) >= 40:
                patience += " 最近多次发言没有获得回应，降低主动加入的频率；对明确接续的内容仍自然回应。"
            character = persona_context(
                ctx.config,
                persona,
                limit=1800,
                public=True,
                include={
                    "label",
                    "occupation",
                    "personality",
                    "values",
                    "interests",
                    "likes",
                    "dislikes",
                    "skills",
                    "voice",
                    "social_style",
                    "boundaries",
                },
            )
            key = s.world, s.audience
            reviewed = True
            review = asyncio.create_task(
                self._judge(
                    window,
                    msgs,
                    ctx,
                    source,
                    interested,
                    members,
                    patience,
                    public_voice(last.target.persona_name, character, brief=True),
                    thread,
                )
            )
            self._reviews[key] = review
            try:
                reason, tone, reply, judgment = await review
            except asyncio.CancelledError:
                if (worker := asyncio.current_task()) and worker.cancelling():
                    raise
                reason, reply = "topic_changed", False
            finally:
                if self._reviews.get(key) is review:
                    self._reviews.pop(key)
            if reply and source["id"] and not judgment.get("use_fact"):
                # The selected reply can be about the conversation alone. Do not
                # bind an unrelated life event or offer it to the reply model.
                source.update(
                    id="",
                    revision=0,
                    milestone="、".join(source["tags"])[:80] or "群内讨论",
                    facts="",
                )
                source["role_state"].pop("项目语气", None)
                relevant = ""

        if (
            not self._current(window)
            or self._claimed.get((s.world, s.audience)) is not window
        ):
            return

        # A model may choose an earlier question despite an intervening reaction.
        # Keep the latest generation but enforce the actual addressee's limits
        # both here and in valid() immediately before delivery.
        reply_scope, answered = s, last
        if ref := judgment.get("ref"):
            recipient, answered = turns[int(ref[1:])]
            reply_scope = replace(s, member=recipient.member, person=recipient.person)
        # An earlier role message is merely context until the judge confirms
        # a continuation. Only a genuine response can shorten the cooldown.
        if reason != "follow_up":
            opening = None
        elif opening and answered.at < opening["at"]:
            reason, reply = "topic_changed", False

        def save(c: DB):
            at = clock()
            fresh = access(c, s.world, s.contact, at)
            speaker = self._speaker(c, reply_scope, members, at, model=allow_text)
            if fresh.version != s.policy or not speaker:
                return None, "permission"
            if (
                not self._current(window)
                or fresh.contact["generation"] != s.generation
                or (reply and at >= answered.at + REVIEW_HORIZON)
            ):
                observe_log(c, s, "topic_changed", at)
                return None, "topic_changed"
            if reason == "inappropriate":
                c.execute(
                    "UPDATE contact SET busy_until=max(busy_until,?) WHERE world_id=? AND id=?",
                    (at + 900, s.world, s.contact),
                )
            if reply and (
                prevented := self._gate(
                    c, fresh, speaker, at, opening_job=opening["job_id"] if opening else ""
                )[1]
            ):
                observe_log(c, s, prevented.code, at)
                return None, prevented.code
            if not reply or not source or not fresh.allows("group_reply"):
                observe_log(c, s, reason, at)
                return None, reason
            if not fresh.settings["delivery"] or fresh.rules.air == "watch":
                return None, "delivery_off"
            if not _tone_current(c, speaker, at, source["id"], source["role_state"]):
                source["role_state"].pop("项目语气")
            if reply_scope.member != s.member:
                words = answered.text + " " + (opening["text"] if opening else relevant)
                if forbidden(c, speaker, words) or any(
                    rule.topics
                    and not any(
                        mentions_topic(normalize(words), tag) for tag in rule.topics
                    )
                    for rule in speaker.windows
                ):
                    observe_log(c, s, "topic", at)
                    return None, "topic"
            if source["id"] and not value(
                c,
                "SELECT 1 FROM life_event WHERE world_id=? AND id=? AND revision=? AND visibility='public' AND status='finished'",
                (s.world, source["id"], source["revision"]),
            ):
                observe_log(c, s, "source_missing", at)
                return None, "source_missing"
            if source["id"] and value(
                c,
                f"""SELECT 1 FROM audience_progress WHERE world_id=? AND event_id=? AND audience_id=?
                   UNION ALL SELECT 1 FROM candidate k WHERE world_id=? AND event_id=? AND contact_id=? AND {RESERVED} LIMIT 1""",
                (s.world, source["id"], s.audience, s.world, source["id"], s.contact),
            ):
                observe_log(c, s, "already_planned", at)
                return None, "already_planned"
            observe_log(c, s, reason, at)
            if opening and opening["job_id"]:
                c.execute(
                    "UPDATE submission SET responded_at=? WHERE world_id=? AND job_id=? AND responded_at IS NULL",
                    (answered.at, s.world, opening["job_id"]),
                )
            if opening:
                people.evidence(
                    c,
                    s.world,
                    reply_scope.subject,
                    digest("conversation", at // 1800),
                    "conversation",
                    at,
                )
            plan = Plan(
                contact=s.contact,
                kind="group_reply",
                event=source["id"],
                topic=source["milestone"],
                start=at,
                end=answered.at + REPLY_HORIZON,
            )
            jid = create_job(
                c,
                s.world,
                plan,
                at,
                origin="life",
                source=digest(last.fingerprint),
                generation=s.generation,
                reason=reason,
                priority=max(-4, min(4, round((weight - 100) / 15))),
            )
            details: Row = {"route_key": digest(s.umo)}
            if opening:
                if opening["job_id"]:
                    details["opening_job"] = opening["job_id"]
                # A short answer may omit the topic from the role's question.
                # Carry only configured matches through the delivery gate.
                exchange = normalize(opening["text"] + " " + answered.text)
                matched = []
                for rule in fresh.windows:
                    for tag in rule.topics:
                        if mentions_topic(exchange, tag):
                            matched.append(tag)
                            break
                if matched:
                    details["opening_topics"] = matched
            c.execute(
                "UPDATE candidate SET details=json_patch(details,?) WHERE world_id=? AND job_id=?",
                (pack(details), s.world, jid),
            )
            return jid, reason

        jid, final_reason = await self.db.write(save)
        cause = final_reason if final_reason in REASONS else "other"
        logger.debug(
            "Yunqi air decision mode=%s result=%s reason=%s messages=%d history=%d own_messages=%d speakers=%d interested=%s weight=%d model_reviewed=%s",
            mode,
            "reply" if jid else "skip",
            cause,
            len(msgs),
            sum(item[6] == "history" for item in thread),
            sum(item[5] == "assistant" for item in thread),
            len(members),
            interested,
            weight,
            reviewed,
        )
        if count := aggregate("air." + cause + str(bool(jid)), 60):
            log = (
                logger.warning
                if cause in ("air_timeout", "air_unavailable")
                else logger.info
                if jid
                else logger.debug
            )
            log(
                "Yunqi group decision candidate=%s reason=%s count=%d",
                bool(jid),
                cause,
                count,
            )
        if jid:
            target = next((item for item in thread if item[0] == judgment.get("ref")), None)
            if target is None and allow_text and thread:
                target = thread[-1]
            if allow_text:
                summary = "\n".join(pack(thread_message(item)) for item in thread)
            elif source["called"]:
                summary = "有人在群内呼唤角色。简短回应自己在场；未知对方具体问题，不猜测对方需求。"
            elif source["id"]:
                summary = "群内正在讨论相关话题。只说一条与角色自身公开经历有关的新补充。"
            else:
                summary = "群聊正在讨论已设定的兴趣方向：" + "、".join(source["tags"])
            identity_scope = {
                "platform": last.target.platform,
                "platform_instance": last.target.adapter,
                "group_id": last.group,
                "self": speaker_identity(last.target.bot_account, last.target.persona_name),
            }
            if last.target.platform == "aiocqhttp" and self.group_owner:
                owner = self.group_owner(
                    last.target.adapter, last.target.bot_account, last.group
                )
                if owner:
                    identity_scope["group_owner"] = owner
            self._lines[jid, s.generation] = ReplyEvidence(
                answered.at + REPLY_HORIZON,
                {
                    "public_thread": summary,
                    "cue": _clip(target[2] if target else focus, 300) if allow_text else "",
                    "target_ref": target[0] if target else "",
                    "opening_ref": opening["ref"] if opening else "",
                    "intent": judgment.get("intent", "") if allow_text else "",
                    "opening_job": opening["job_id"] if opening else "",
                    "identity_scope": identity_scope,
                    "contribution": relevant if source["id"] else "",
                    "tone": tone,
                    "role_state": source.get("role_state", {}),
                },
                reply_scope,
                members,
                allow_text,
                source["id"],
                source["revision"],
                window.tick,
            )
            if len(self._lines) > 128:
                self._lines.popitem(last=False)
