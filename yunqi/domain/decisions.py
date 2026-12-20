"""Pure outreach gate shared by leasing, generation and submission."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

from ..storage.database import DB, need, one, rows, value
from .core import Problem, Row, day_bounds, digest, normalize, unpack, zone
from .limits import blocked
from .policy import Access, access, allowed_time, relation, settings

REASONS = {
    "no_audience": "没有同意且适合听这次进展的对象，留在角色生活中",
    "weak_match": "这次变化与对方的兴趣或共同经历关联较弱",
    "low_familiarity": "彼此还不熟，也没有适合主动跟进的共同话题",
    "declined": "本人明确不希望再收到该项目的分享",
    "already_planned": "同一进展已有安排，不另行打扰",
    "similar_pending": "同一个项目还有未完的交流，这次进展留到聊天再说",
    "mutual_interest": "符合对方明确的兴趣或话题范围",
    "welcomed": "近期收到过明确回应",
    "involved": "对方参与或主动问过这个项目",
    "same_project": "曾在当前会话提及这一项目，这次有新的进展",
    "shared_history": "有可核实的共同经历",
    "daily_optin": "本人接受日常分享，且这次进展值得讲述",
    "initiative_off": "已暂停向这位用户主动分享和自然接话",
    "primary_preference": "主要用户的互动偏好提高了这次分享的优先级",
    "idle_contact": "距离上次聊天已有一段时间，适合开启新的日常话题",
    "familiarity": "本会话的熟悉程度提高了这次分享的优先级",
    "model_paused": "云栖已暂停额外模型调用",
    "created": "已登记，等待检查联系条件",
    "promised": "已在原会话确认约定",
    "permission": "此用途未获允许，请检查对象与上级限制",
    "awaiting_consent": "等待本人在原私聊确认",
    "stopped": "本人已拒绝此用途",
    "quiet": "当前是对方的安静时段",
    "window": "还没进入允许联系的时段",
    "calendar": "今天不在允许联系的日期内",
    "busy": "对方正在忙，稍后再看",
    "paused": "主动消息已暂停",
    "delivery_off": "此角色已关闭主动消息，本次安排已停止",
    "expired": "已经超过有效窗口",
    "early": "还没到约定时间",
    "cooldown": "距上次主动联系太近",
    "daily_cap": "今天已达到联系上限",
    "account_cap": "此账号今天的主动联系次数已满",
    "recent": "最近刚聊过，先留一点时间",
    "topic_gap": "这个话题刚刚分享过",
    "no_response": "上次分享尚无明确回应，先不追问",
    "engagement_cooldown": "近期联系缺少回应，暂时降低主动频率",
    "silence": "暂不打扰，等对方回来再聊",
    "unsupported": "当前平台或会话暂不能主动投递",
    "login": "等待账号登录并加载会话人设",
    "stale": "消息生成期间有新来讯，已丢弃旧稿",
    "policy_changed": "策略已更新，正在重新判断",
    "duplicate": "已有提交记录，停止重复发送",
    "binding_changed": "平台、人设或绑定版本有变化",
    "already_mentioned": "已在本次聊天中提及，取消重复分享",
    "responded": "已收到对方明确回应",
    "next_chat": "留到下次自然聊天",
    "progress": "还在等活动完成",
    "asset": "还缺少可供该对象使用的素材",
    "content_changed": "事实或素材有变化，旧稿已失效",
    "topic": "话题不符合当前场合或订阅",
    "cancelled": "已取消本次安排",
    "skipped": "已跳过这一次",
    "rescheduled": "已调整联系时间",
    "consent": "本人更新了许可",
    "revoked": "已撤回相关授权",
    "reconfirm": "旧授权已失效，需要本人在原私聊重新确认",
    "eligible": "当前条件允许联系",
    "simulation": "旧版记录，未发送",
    "generated": "已准备好文案，等待最后检查",
    "submitting": "正在提交，不能重复操作",
    "submitted": "已提交给 AstrBot，平台尚未提供送达回执",
    "confirmed": "平台已确认送达",
    "unknown": "结果未知，已停止重发",
    "blocked": "最后检查未通过，已停止提交",
    "failed": "提交失败，请查看详情",
    "model": "依赖的模型不可用，稍后复查",
    "quota": "已达到用量限制或无法核实硬上限",
    "empty": "内容不足，取消这次分享",
    "timing": "现在不合适，稍后重新考虑",
    "waiting": "等待其他条件",
    "competing": "同一时间优先处理另一项约定",
    "open_invitation": "群友向大家提问，有合适的补充",
    "fast_chat": "群内发言密集，暂不打断",
    "air_timeout": "判断超时，已跳过本轮话题",
    "air_unavailable": "暂时无法判断群聊氛围",
    "follow_up": "可以承接本轮追问",
    "occupied": "对话正在进行中",
    "pair_chat": "两位群友正在互相回复",
    "closed": "话题已经结束",
    "already_answered": "已经有其他人回答",
    "new_progress": "有新的进展",
    "topic_changed": "群里的话题已经变化",
    "uncertain": "发言对象还不明确",
    "no_increment": "没有需要补充的新内容",
    "inappropriate": "当前氛围不适合插话",
    "pending_more": "等对方把话说完",
    "host_reply": "AstrBot 已经回复",
    "observe": "仅观察，未启用接话",
    "chat_takeover": "对方先问起，优先在普通对话中回应",
    "manual_review": "需要核实本轮是否已兑现",
    "rest": "角色正在休息，暂缓普通分享",
    "template": "生成结果未通过格式校验",
    "group_rule": "当前群规则不允许该动作",
    "source_missing": "已失去本轮来源，不继续接话",
    "reload": "已重启，等待重新检查",
    "chat_photo": "已在聊天中说明，图片仍未交付",
    "prepared": "已取得本地唯一提交权",
    "subscription_end": "本次订阅已结束",
}
OPEN = ("ready", "waiting", "running", "prepared")
ORDINARY = ("daily", "interest", "reconnect", "group_open")
PRIORITY = {
    "promise": 100,
    "care": 90,
    "ritual": 80,
    "group_reply": 75,
    "interest": 60,
    "reconnect": 50,
    "daily": 40,
    "group_open": 35,
}


@dataclass(frozen=True)
class Decision:
    code: str
    next_at: int = 0
    action: str = "wait"
    source: str = "主动策略"

    @property
    def allowed(self) -> bool:
        """Only one action authorizes the next stage."""
        return self.code == "eligible" and self.action == "proceed"

    def view(self) -> Row:
        """Expose a short, translatable rule trace without model deliberation."""
        return {
            **asdict(self),
            "allowed": self.allowed,
            "message": REASONS.get(self.code, "请检查当前条件。"),
        }


def job_row(c: DB, w: str, jid: str) -> Row:
    """Read a single candidate with lease and dependency revisions."""
    return need(
        c,
        """SELECT j.*,k.contact_id,k.kind,k.starts_at,k.created_at,k.topic,k.event_id,k.asset_id,k.commitment_id,
       k.reason,k.details,k.priority,k.attempts,k.policy_version,k.generation,k.event_version,k.asset_version,
       jb.epoch,b.state AS binding_state,b.epoch AS current_epoch,o.phase
       FROM job j JOIN candidate k ON j.world_id=k.world_id AND j.id=k.job_id
       LEFT JOIN job_binding jb ON jb.world_id=j.world_id AND jb.job_id=j.id
       LEFT JOIN binding_head b ON j.world_id=b.world_id LEFT JOIN outbox o ON j.world_id=o.world_id AND j.id=o.job_id
       WHERE j.world_id=? AND j.id=?""",
        (w, jid),
    )


def personally_subscribed(ctx: Access, kind: str) -> bool:
    """Identify a self-subscription independently of broader delivery permissions.

    Args:
        ctx: Current recipient's unexpired consent records.
        kind: Specific purpose of the spontaneous update.

    Returns:
        Whether the person opted into this purpose. Hard limits still apply.
    """
    grant = ctx.grants.get(kind, {})
    return grant.get("source") == "self" and grant.get("effect") == "allow"


def proactive_subscribed(ctx: Access, kind: str) -> bool:
    """Resolve spontaneous private contact for a subscriber or an enabled primary user."""
    return bool(
        ctx.contact["kind"] == "private"
        and ctx.allows("private")
        and ctx.allows(kind)
        and kind in ctx.rules.types
        and (
            personally_subscribed(ctx, kind)
            or (ctx.primary_proactive and kind in ("daily", "interest", "reconnect"))
        )
    )


@dataclass(frozen=True, slots=True)
class ContactIntensity:
    """Local ranking hints. They grant no permission or evidence of a shared topic."""

    weight: int
    stage: Row
    has_history: bool
    score: float = 0.0
    primary: bool = False

    @property
    def stranger(self) -> bool:
        """Respect both the initial score range and a retained introductory stage."""
        return not self.primary and (self.score < 20 or self.stage.get("tone") == "new")

    @property
    def unfamiliar(self) -> bool:
        """Identify the intermediate range without including introductory contacts."""
        return (
            not self.primary
            and not self.stranger
            and (self.score < 45 or self.stage.get("tone") == "familiar")
        )

    @property
    def preference(self) -> int:
        """Bound a ranking adjustment below the value of direct participation."""
        return round((self.weight - 100) * 0.3)

    def private_gate(
        self,
        ctx: Access,
        kind: str,
        *,
        role: str,
        prior: bool,
        importance: int,
        vocabulary: str,
    ) -> Decision | None:
        """Require personal evidence before an unsolicited private update.

        Args:
            ctx: Current permissions of the intended recipient.
            kind: Purpose of this spontaneous update, never a scheduled promise.
            role: Recipient's verified involvement in this project.
            prior: A prior milestone is known in this exact conversation.
            importance: Importance of the finished activity.
            vocabulary: Current project and milestone terms.

        Returns:
            A terminal reason for unsuitable contact, or None for further checks.
        """
        if not self.weight:
            return Decision("initiative_off", action="stop")
        if not (self.stranger or self.unfamiliar):
            return None
        opted_in = personally_subscribed(ctx, kind)
        involved = role in ("participant", "responded")
        continuation = involved or prior or (self.unfamiliar and role == "interested")
        # Specific, requested follow-ups survive even before a relationship
        # score exists. A broad daily opt-in is never evidence of involvement.
        if opted_in and (
            (kind == "reconnect" and continuation) or (kind == "interest" and involved)
        ):
            return None
        if self.stranger:
            if self.score > 0 and (involved or prior) and importance >= 55:
                return None
        else:
            if continuation and importance >= 40:
                return None
            if kind == "interest" and opted_in and importance >= 55:
                personal = unpack(ctx.contact["profile"]).get("interest", [])
                if len(ctx.windows) > 1 and "topics" in unpack(ctx.contact["overrides"]):
                    personal = [*personal, *ctx.rules.topics]
                if any(normalize(term) in vocabulary for term in personal):
                    return None
        return Decision("low_familiarity", action="stop", source="当前会话关系")


def intensity(c: DB, ctx: Access, *, record: Row | None = None) -> ContactIntensity:
    """Combine a person's configured preference with this conversation's relationship.

    Args:
        c: Current decision transaction.
        ctx: Verified private recipient or the actual speaker in a group.
        record: Relationship already read within this transaction, if available.

    Returns:
        Local hints without conversation text or any relationship from another audience.
    """
    base = ctx.initiative_weight
    if not ctx.contact["person_id"]:
        return ContactIntensity(base, {}, False)
    if all(ctx.allows(action) for action in ("record", "reference", "relation")):
        record = record or relation(c, ctx.contact)
    else:
        record = None
    score = float(record["score"]) if record else 0.0
    stage = record["attitude"] if record else {}
    weight = min(200, round(base * (1 + score / 250)))
    if not ctx.primary and ctx.contact["kind"] == "private":
        if score < 20 or stage.get("tone") == "new":
            weight = min(weight, 35 + min(29, int(score * 1.5)))
        elif score < 45 or stage.get("tone") == "familiar":
            weight = min(weight, 70 + min(24, int(score) - 20))
    return ContactIntensity(
        weight,
        stage,
        bool(record and record["shared"] and record["trust"] >= 15),
        score,
        ctx.primary,
    )


def engagement(
    c: DB, ctx: Access, kind: str, now: int, *, exclude: str = ""
) -> tuple[int, int]:
    """Return the opportunity penalty and next contact time from recent unanswered messages."""
    group = ctx.contact["kind"] == "group"
    reply = kind == "group_reply"
    grace = 90 if reply else 1800 if group else 7200
    history = rows(
        c,
        """SELECT s.at,s.responded_at FROM submission s JOIN outbox o USING(world_id,job_id)
           WHERE s.world_id=? AND s.contact_id=? AND o.phase IN ('submitted','confirmed')
           AND (s.kind='group_reply')=? AND s.kind IN ('group_reply','group_open','daily','interest','reconnect')
           AND s.job_id<>? AND s.at>=? ORDER BY s.at DESC LIMIT 4""",
        (ctx.world, ctx.contact["id"], reply, exclude, now - 7 * 86400),
    )
    ignored = 0
    latest = 0
    for item in history:
        if item["responded_at"] or (not group and ctx.contact["last_in"] > item["at"]):
            break
        if now - item["at"] >= grace:
            ignored += 1
            latest = latest or item["at"]
    level = ctx.rules.initiative_level
    base = {"quiet": 30, "natural": 22, "active": 16}[level]
    gap = (
        {"quiet": 300, "natural": 180, "active": 90}
        if reply
        else {"quiet": 24 * 3600, "natural": 12 * 3600, "active": 6 * 3600}
    )[level]
    inactivity = 0
    if not group and ctx.contact["last_in"]:
        days = max(0, (now - ctx.contact["last_in"]) // 86400)
        inactivity = min(45, max(0, days - 1) * 7)
    return min(95, ignored * base + inactivity), (
        latest + gap * min(4, ignored) if ignored else 0
    )


def frequency(
    c: DB, j: Row, ctx: Access, now: int, *, pacing: ContactIntensity | None = None
) -> Decision | None:
    """Respect hard minima and add discretion only for spontaneous contact.

    Args:
        c: Current decision transaction.
        j: Candidate, excluding its own submission from counts.
        ctx: Delivery destination, always the group itself for a group reply.
        now: Time of the decision.
        pacing: Optional speaker-specific hint, never persisted in a group job.

    Returns:
        A blocking reason and next eligible time, or None within all limits.
    """
    w = j["world_id"]
    kind = j["kind"]
    start, end = day_bounds(now, ctx.tz)
    t = ctx.contact
    if pacing is not None and not pacing.weight:
        return Decision("initiative_off", action="stop")
    # Even the highest intensity cannot shorten a configured interval. Cap added
    # settling time at thirty minutes after chat and one hour between updates.
    margin = max(0, 140 - pacing.weight) if pacing else 0
    if (
        pacing
        and not pacing.primary
        and kind == "reconnect"
        and personally_subscribed(ctx, kind)
    ):
        margin = min(margin, 40)
    recent = ctx.rules.recent * 60
    recent += min(1800, recent * margin // 200)
    if kind != "group_reply" and t["last_in"] and t["last_in"] + recent > now:
        return Decision("recent", t["last_in"] + recent)
    if kind != "group_reply":
        total = value(
            c,
            """SELECT count(*) FROM submission s
               JOIN job j ON j.world_id=s.world_id AND j.id=s.job_id
               JOIN routed_audience a ON a.world_id=j.world_id AND a.audience_id=j.audience_id
               JOIN routed_audience b ON b.world_id=? AND b.audience_id=?
               WHERE a.platform=b.platform AND a.host_key=b.host_key
               AND a.bot_account=b.bot_account AND a.adapter=b.adapter
               AND s.kind!='group_reply' AND s.at>=? AND s.at<? AND s.job_id<>?""",
            (w, t["audience_id"], start, end, j["id"]),
        )
        if total >= ctx.config.account_cap:
            return Decision("account_cap", end, source="角色与账号")
    cap = ctx.rules.air_daily if kind == "group_reply" else ctx.rules.daily_cap
    type_cap = ctx.rules.per_kind.get(kind, -1 if kind == "group_reply" else 100)
    if cap >= 0 or type_cap >= 0:
        stats = need(
            c,
            """SELECT count(*) AS n,coalesce(sum(kind=?),0) AS same FROM submission
            WHERE world_id=? AND contact_id=? AND at>=? AND at<? AND (kind='group_reply')=? AND job_id<>?""",
            (kind, w, t["id"], start, end, kind == "group_reply", j["id"]),
        )
        if (cap >= 0 and stats["n"] >= cap) or (
            type_cap >= 0 and stats["same"] >= type_cap
        ):
            return Decision("daily_cap", end)
    previous = rows(
        c,
        """SELECT * FROM submission WHERE world_id=? AND contact_id=? AND (kind='group_reply')=? AND job_id<>?
            ORDER BY at DESC LIMIT 2""",
        (w, t["id"], kind == "group_reply", j["id"]),
    )
    if kind == "group_reply":
        delay = 30 + margin // 2
        opening = j.get("opening_job") or unpack(j.get("details")).get("opening_job")
        if opening and previous and previous[0]["job_id"] == opening:
            delay = 8 + margin // 10
    else:
        delay = ctx.rules.interval * 60
        delay += min(3600, delay * margin // 200)
    if previous and previous[0]["at"] + delay > now:
        return Decision("cooldown", previous[0]["at"] + delay)
    if kind in ORDINARY or kind == "group_reply":
        _, next_contact = engagement(c, ctx, kind, now, exclude=j["id"])
        if next_contact > now:
            return Decision("engagement_cooldown", next_contact)
    if kind in ORDINARY:
        if ctx.rules.silence_days and now - t["last_in"] > ctx.rules.silence_days * 86400:
            return Decision("silence", end)
        if len(previous) >= 2 and all(
            x["kind"] in ORDINARY and not x["responded_at"] and t["last_in"] <= x["at"]
            for x in previous
        ):
            return Decision("no_response", end)
        similar = one(
            c,
            """SELECT at,responded_at FROM submission WHERE world_id=? AND contact_id=?
              AND topic_key=? AND job_id<>? ORDER BY at DESC LIMIT 1""",
            (w, t["id"], digest(normalize(j["topic"])), j["id"]),
        )
        if similar:
            if not similar["responded_at"] and t["last_in"] <= similar["at"]:
                return Decision("no_response", end)
            if similar["at"] + ctx.rules.topic_gap * 60 > now:
                return Decision("topic_gap", similar["at"] + ctx.rules.topic_gap * 60)
        # Successive milestones often have different titles. Renaming a step
        # must not turn one unanswered update into a series of follow-ups.
        if previous and j.get("event_id") and j.get("origin") == "life":
            prior = one(
                c,
                """SELECT s.at,s.responded_at FROM submission s
                   JOIN candidate k USING(world_id,job_id)
                   JOIN life_event e ON e.world_id=k.world_id AND e.id=k.event_id
                   WHERE s.world_id=? AND s.contact_id=? AND s.job_id<>? AND s.at>=?
                     AND s.kind IN ('interest','daily','reconnect','group_open')
                     AND e.project_id=(SELECT project_id FROM life_event WHERE world_id=? AND id=?)
                   ORDER BY s.at DESC LIMIT 1""",
                (
                    w,
                    t["id"],
                    j["id"],
                    min(t["last_in"], now - ctx.rules.topic_gap * 60),
                    w,
                    j["event_id"],
                ),
            )
            if prior:
                if not prior["responded_at"] and t["last_in"] <= prior["at"]:
                    return Decision("no_response", end)
                if prior["at"] + ctx.rules.topic_gap * 60 > now:
                    return Decision("topic_gap", prior["at"] + ctx.rules.topic_gap * 60)
    return None


def autonomous_art_allowed(c: DB, w: str, event: Row | None) -> bool:
    """Allow public autonomous artwork only for an enabled, shareable role activity."""
    if (
        not event
        or event["status"] != "finished"
        or event["visibility"] != "public"
        or not unpack(event["detail"]).get("share")
    ):
        return False
    stored, cfg = settings(c, w)
    denied = unpack(value(c, "SELECT permits FROM control WHERE id=1")).get("deny", [])
    return bool(
        stored["delivery"]
        and cfg.creative.auto_draw
        and "publish" not in cfg.denied
        and "publish" not in denied
    )


def usable(c: DB, asset: Row | None, j: Row) -> bool:
    """Check ownership and the linked milestone together before displaying or sending a work."""
    if not asset:
        return False
    if asset["visibility"] == "public" and unpack(asset["detail"]).get("restricted"):
        return False
    if asset["event_id"]:
        if j["event_id"] and j["event_id"] != asset["event_id"]:
            return False
        source = one(
            c,
            "SELECT status,visibility FROM life_event WHERE world_id=? AND id=?",
            (j["world_id"], asset["event_id"]),
        )
        if (
            not source
            or source["status"] != "finished"
            or source["visibility"] == "private"
            or (
                source["visibility"] != "public"
                and (
                    asset["visibility"] == "public"
                    or j["kind"] in ("group_open", "group_reply")
                )
            )
        ):
            return False
    return (
        asset["visibility"] == "public"
        and not asset["contact_id"]
        or asset["visibility"] == "contact"
        and asset["contact_id"] == j["contact_id"]
    )


def subjects(c: DB, w: str, event: Row, topic: str) -> str:
    """Match the same narrow project vocabulary at nomination and before submission."""
    terms = [topic, event["milestone"]]
    if event["project_id"]:
        project = one(
            c,
            "SELECT title,detail FROM project WHERE world_id=? AND id=?",
            (w, event["project_id"]),
        )
        if project:
            terms.extend(
                [project["title"], *unpack(project["detail"]).get("interests", [])]
            )
    return normalize(" ".join(terms))


def interest(c: DB, ctx: Access, project: str | None, vocabulary: str) -> tuple[str, bool]:
    """Honor refusals independently of permission to use positive relationship evidence."""
    t = ctx.contact
    role = (
        value(
            c,
            "SELECT role FROM audience_experience WHERE world_id=? AND contact_id=? AND project_id=?",
            (ctx.world, t["id"], project),
        )
        if project
        else None
    )
    words = (*unpack(t["profile"]).get("interest", []), *ctx.rules.topics)
    matches = any(normalize(word) in vocabulary for word in words)
    return (role or "") if role == "declined" or ctx.allows("relation") else "", matches


def prior_progress(c: DB, ctx: Access, event: Row) -> Row | None:
    """Resolve a single earlier project fact already shared in this private conversation.

    Args:
        c: Current transaction.
        ctx: Effective permissions for the candidate's contact.
        event: New completed milestone.

    Returns:
        Earlier character activity and result, without chat text or routing metadata.
    """
    if (
        not event.get("project_id")
        or ctx.contact["kind"] != "private"
        or not all(ctx.allows(k) for k in ("private", "relation", "record", "reference"))
    ):
        return None
    # A mere submission or an unknown transport result is not proof of receipt.
    previous = one(
        c,
        """SELECT e.milestone AS activity,e.facts AS result FROM audience_progress a
           JOIN life_event e ON e.world_id=a.world_id AND e.id=a.event_id
           WHERE a.world_id=? AND a.audience_id=? AND e.project_id=? AND e.ends_at<?
             AND e.ends_at<=a.updated_at AND a.stage IN ('mentioned','confirmed','responded')
             AND e.status='finished' AND e.visibility IN ('public','character')
           ORDER BY a.updated_at DESC LIMIT 1""",
        (ctx.world, ctx.contact["audience_id"], event["project_id"], event["ends_at"]),
    )
    if not previous:
        return None
    text = normalize(previous["activity"] + " " + previous["result"])
    if forbidden(c, ctx, text) or any(
        rule.topics and not any(normalize(term) in text for term in rule.topics)
        for rule in ctx.windows
    ):
        return None
    return previous


def share_gate(
    c: DB,
    ctx: Access,
    event: Row,
    vocabulary: str,
    kind: str,
    *,
    pacing: ContactIntensity | None = None,
) -> Decision | None:
    """Re-evaluate shared interests for both chat handoffs and independent delivery."""
    role, matches = interest(c, ctx, event["project_id"], vocabulary)
    if role == "declined":
        return Decision("declined", action="stop")
    if forbidden(c, ctx, vocabulary + " " + event["facts"]) or any(
        rule.topics and not any(normalize(word) in vocabulary for word in rule.topics)
        for rule in ctx.windows
    ):
        return Decision("topic", action="stop")
    details = unpack(event["detail"])
    if not details.get("share"):
        return Decision("revoked", action="stop", source="日程分享")
    t = ctx.contact
    if t["kind"] == "group":
        if event["visibility"] != "public" or not matches:
            return Decision("revoked", action="stop", source="群内分享范围")
        return None
    prior = None
    if (not role and (kind == "reconnect" or not matches)) or (
        pacing and (pacing.stranger or pacing.unfamiliar)
    ):
        prior = prior_progress(c, ctx, event)
    if kind == "reconnect" and not (role or prior):
        return Decision("weak_match", action="stop", source="共同话题")
    shared = bool(role or prior or matches)
    if kind in ("interest", "reconnect") and not shared:
        return Decision("weak_match", action="stop", source="兴趣")
    # Direct host replies share the same topic and permission checks, but do
    # not count as unsolicited contact. Only independent delivery passes pacing.
    if pacing:
        restriction = pacing.private_gate(
            ctx,
            kind,
            role=role,
            prior=bool(prior),
            importance=details.get("importance", 50),
            vocabulary=vocabulary,
        )
        if restriction:
            return restriction
    pacing = pacing or intensity(c, ctx)
    if not pacing.weight:
        return Decision("initiative_off", action="stop")
    if stage := pacing.stage:
        if (
            stage["contact"] == "never"
            or (
                stage["topics"]
                and not any(normalize(word) in vocabulary for word in stage["topics"])
            )
            or (stage["contact"] == "shared" and not shared)
        ):
            return Decision("permission", action="stop", source="关系与主动偏好")
    return None


def forbidden(c: DB, ctx: Access, text: str) -> bool:
    """Apply negative preferences locally even if positive reference access is disabled."""
    body = normalize(text)
    withheld = [normalize(word) for rule in ctx.windows for word in rule.blocked]
    withheld.extend(
        normalize(word) for word in unpack(ctx.contact["profile"]).get("avoidance", [])
    )
    if any(word and word in body for word in withheld):
        return True
    return bool(
        value(
            c,
            """SELECT 1 FROM person_alias WHERE world_id=? AND audience_id=?
                   AND role='forbid_address' AND length(normalized)>0 AND instr(?,normalized)>0 LIMIT 1""",
            (ctx.world, ctx.contact["audience_id"], body),
        )
    )


def permission(c: DB, j: Row, ctx: Access, now: int) -> Decision | None:
    """Check all necessary purposes, including references and optional member mentions."""
    w = ctx.world
    t = ctx.contact
    group = t["kind"] == "group"
    kind = j["kind"]
    details = unpack(j["details"])
    required = [kind, "record"]
    if details.get("shared") or (
        j["origin"] == "life" and kind in ORDINARY and not j.get("commitment_id")
    ):
        required.append("reference")
    if not group:
        required.append("private")
    if j["origin"] == "yunjian":
        required.extend(("memory", "reference"))
        if group or "memory" not in ctx.config.features:
            return Decision("reconfirm", action="stop", source="云笺")
    if kind == "group_reply":
        required.extend(("observe", "reference"))
        if ctx.rules.air == "watch":
            return Decision("observe", action="stop")
    for action in required:
        if not ctx.allows(action):
            eff = ctx.effects[action]
            if eff["source"] == "本人拒绝":
                return Decision("stopped", action="stop", source="本人拒绝")
            return Decision("permission", now + 1800, source=eff["source"])
    if kind not in ctx.rules.types:
        return Decision("permission", now + 1800, source="联系类型")
    if details.get("mention"):
        try:
            member = access(c, w, details["mention"], now)
        except Problem:
            return Decision("revoked", action="stop")
        if (
            not group
            or not member.contact["person_id"]
            or member.contact["audience_id"] != t["audience_id"]
            or not ctx.allows("mention")
            or not member.allows("mention")
            or member.grants.get("mention", {}).get("effect") != "allow"
            or member.paused_until > now
        ):
            return Decision("permission", now + 1800, source="群成员点名")
    return None


def timing(j: Row, ctx: Access, now: int) -> Decision | None:
    """Apply plan boundaries, local calendars and the character's sleep schedule."""
    kind = j["kind"]
    if j["expires_at"] <= now:
        return Decision("expired", action="expire")
    if ctx.paused_until > now:
        return Decision("paused", ctx.paused_until)
    if j["starts_at"] > now:
        return Decision("early", j["starts_at"], source="约定时间")
    code, due = allowed_time(ctx, now)
    if code != "eligible":
        return Decision(code, due)
    if kind in ORDINARY:
        local = datetime.fromtimestamp(now, zone(ctx.config.timezone))
        at = local.strftime("%H:%M")
        sleep, wake = ctx.config.sleep, ctx.config.wake
        if (sleep < wake and sleep <= at < wake) or (
            sleep > wake and (at >= sleep or at < wake)
        ):
            return Decision("rest", now + 1800, source="角色作息")
    return None


def generation_modules(j: Row, ctx: Access) -> list[str]:
    """List only required calls. Optional voice can fall back to text."""

    if unpack(j["details"]).get("approved_text"):
        return []
    if j["origin"] == "yunjian":
        slots = ["memory_followup"]
    elif j["kind"] == "group_reply":
        slots = ["group_line"]
    else:
        slots = ["outreach"]
        if ctx.rules.use_timing and j["kind"] not in ("ritual", "promise"):
            slots.append("timing")
    return slots


def generation_limited(c: DB, j: Row, ctx: Access, now: int) -> bool:
    """Check known exhausted, non-provider limits before choosing a service."""
    return blocked(c, ctx.world, ctx.contact, generation_modules(j, ctx), now)


def assess(
    c: DB,
    j: Row,
    now: int,
    *,
    snapshot: bool = False,
    intent: bool = False,
    available: bool = True,
) -> Decision:
    """Evaluate the current gates without writing or acquiring a lease.

    Args:
        c: A consistent database snapshot or short transaction.
        j: Current candidate and dependency versions.
        now: Current UTC seconds.
        snapshot: Enforce the generation-time versions at submission.
        intent: Allow only the worker's already secured local intent.
        available: Whether the host capability check passed.

    Returns:
        First blocking rule, or permission to advance one stage.
    """
    w = j["world_id"]
    if j["state"] not in OPEN:
        return Decision(j["reason"], action="stop", source="历史记录")
    if j["phase"] and not (intent and j["phase"] == "intent"):
        return Decision(
            "submitting" if j["phase"] == "intent" else "duplicate",
            action="stop",
            source="发件记录",
        )
    if j["binding_state"] != "active" or not j["epoch"] or j["epoch"] != j["current_epoch"]:
        return Decision("binding_changed", action="stop", source="平台与人设")
    if j["expires_at"] <= now:
        return Decision("expired", action="expire")
    try:
        ctx = access(c, w, j["contact_id"], now)
    except Problem:
        return Decision("revoked", action="stop", source="对象资料")
    if not ctx.settings["delivery"]:
        return Decision("delivery_off", action="stop", source="主动消息")
    t = ctx.contact
    group = t["kind"] == "group"
    if group and value(
        c,
        """SELECT 1 FROM routed_audience b JOIN live_target d ON
       (b.host_key,b.platform,b.adapter,b.bot_account,b.persona_key)=(d.host_key,d.platform,d.adapter,d.bot_account,d.persona_key)
       WHERE b.world_id=? AND b.audience_id=? AND b.group_key='' AND d.group_key=?""",
        (w, t["audience_id"], t["group_id"]),
    ):
        return Decision("binding_changed", action="stop", source="群聊独立角色")
    kind = j["kind"]
    details = unpack(j["details"])
    if (
        t["audience_id"] != j["audience_id"]
        or (group and t["person_id"])
        or (group != (kind in ("group_reply", "group_open")))
    ):
        return Decision("permission", action="stop", source="对象范围")
    if snapshot and (
        ctx.version != j["policy_version"] or t["generation"] != j["generation"]
    ):
        return Decision(
            "stale" if t["generation"] != j["generation"] else "policy_changed", now + 15
        )
    if kind == "group_reply" and t["generation"] != j["generation"]:
        return Decision("topic_changed", action="stop")
    if not t["generation"] or not value(
        c,
        "SELECT 1 FROM route WHERE world_id=? AND audience_id=? AND epoch=? LIMIT 1",
        (w, t["audience_id"], j["epoch"]),
    ):
        return Decision("login", now + 120, source="平台与人设")
    denied = permission(c, j, ctx, now)
    if denied:
        return denied
    if j["commitment_id"]:
        cm = one(
            c,
            "SELECT * FROM commitment WHERE world_id=? AND id=? AND contact_id=?",
            (w, j["commitment_id"], t["id"]),
        )
        if not cm or cm["state"] in ("cancelled", "done", "paused"):
            return Decision("revoked", action="stop")
        if cm["state"] == "proposed":
            return Decision("awaiting_consent", now + 3600, source="本人确认")
        if (
            not group
            and unpack(cm["details"]).get("source") == "admin"
            and ctx.grants.get(kind, {}).get("effect") != "allow"
        ):
            return Decision("awaiting_consent", now + 3600, source="本人订阅")
    elif (
        not group
        and j["origin"] != "yunjian"
        and ctx.grants.get(kind, {}).get("effect") != "allow"
        and not (j["origin"] == "life" and proactive_subscribed(ctx, kind))
    ):
        return Decision("awaiting_consent", now + 3600, source="本人订阅")
    wait = timing(j, ctx, now)
    if wait:
        return wait
    topic = normalize(j["topic"])
    pacing = (
        intensity(c, ctx)
        if not group
        and kind in ORDINARY
        and j["origin"] == "life"
        and not j["commitment_id"]
        else None
    )
    if pacing and not j["event_id"]:
        restriction = pacing.private_gate(
            ctx,
            kind,
            role="",
            prior=False,
            importance=0,
            vocabulary=topic,
        )
        if restriction:
            return restriction
    if j["event_id"]:
        event = one(
            c, "SELECT * FROM life_event WHERE world_id=? AND id=?", (w, j["event_id"])
        )
        if (
            not event
            or event["status"] == "cancelled"
            or event["visibility"] not in ("public", "character")
        ):
            return Decision("revoked", action="stop", source="日程")
        if group and event["visibility"] != "public":
            return Decision("revoked", action="stop", source="群内分享范围")
        if kind == "group_reply":
            # A response may cite public experiences, even if not selected for
            # spontaneous sharing. Never include private project metadata.
            topic = normalize(
                " ".join(
                    (
                        event["milestone"],
                        unpack(event["detail"]).get("topic", ""),
                        event["facts"],
                    )
                )
            )
            if forbidden(c, ctx, topic):
                return Decision("topic", action="stop")
        elif j["origin"] == "life" and not j["commitment_id"]:
            topic = subjects(c, w, event, j["topic"])
            rejection = share_gate(c, ctx, event, topic, kind, pacing=pacing)
            if rejection:
                return rejection
        if value(
            c,
            "SELECT stage FROM audience_progress WHERE world_id=? AND audience_id=? AND event_id=?",
            (w, j["audience_id"], event["id"]),
        ) in ("mentioned", "responded", "submitted", "confirmed") and not details.get(
            "partial"
        ):
            return Decision("already_mentioned", action="stop")
        if event["status"] != "finished":
            return Decision(
                "progress", max(now + 60, event["ends_at"] or now + 900), source="日程"
            )
        if snapshot and j["event_version"] != event["revision"]:
            return Decision("content_changed", now + 30, source="日程")
        if (
            not j["asset_id"]
            and j["origin"] == "life"
            and not j["commitment_id"]
            and kind != "group_reply"
            and autonomous_art_allowed(c, w, event)
            and value(
                c,
                """SELECT 1 FROM background_task WHERE world_id=? AND kind='images'
            AND state IN ('ready','running') AND json_extract(payload,'$.auto')=1
            AND json_extract(payload,'$.draw.event')=? LIMIT 1""",
                (w, event["id"]),
            )
        ):
            return Decision("asset", now + 900, source="等待自主绘图")
    for rule in ctx.windows:
        if any(normalize(x) in topic for x in rule.blocked) or (
            rule.topics and not any(normalize(x) in topic for x in rule.topics)
        ):
            return Decision("topic", now + 3600, source="话题限制")
    if any(normalize(x) in topic for x in unpack(t["profile"]).get("avoidance", [])):
        return Decision("topic", action="stop", source="拒聊话题")
    if details.get("approved_text") and forbidden(c, ctx, details["approved_text"]):
        return Decision("topic", action="stop", source="禁用话题与称呼")
    if j["asset_id"] or details.get("needs_image"):
        asset = one(c, "SELECT * FROM asset WHERE world_id=? AND id=?", (w, j["asset_id"]))
        if not usable(c, asset, j):
            return Decision("asset", now + 900, source="作品与动态")
        if asset["contact_id"] and not ctx.allows("reference"):
            return Decision("permission", now + 1800, source="素材引用")
        metadata = unpack(asset["detail"])
        scene = metadata.get("scene", {})
        if scene.get("proactive_art") and forbidden(
            c,
            ctx,
            " ".join(
                (
                    asset["title"],
                    metadata.get("description", ""),
                    scene.get("scene", ""),
                    *scene.get("fixed", []),
                )
            ),
        ):
            return Decision("topic", action="stop", source="作品内容")
        if snapshot and asset["revision"] != j["asset_version"]:
            return Decision("content_changed", now + 30, source="作品与动态")
    limit = frequency(c, j, ctx, now, pacing=pacing)
    if limit:
        return limit
    if j["reason"] == "chat_takeover" and j["next_at"] > now:
        return Decision("chat_takeover", j["next_at"])
    if j["reason"] == "manual_review":
        return Decision("manual_review", j["expires_at"])
    if j["reason"] == "next_chat" or (
        j["origin"] == "life"
        and not j["commitment_id"]
        and value(
            c,
            "SELECT 1 FROM share_intent WHERE world_id=? AND job_id=? AND decision='next_chat'",
            (w, j["id"]),
        )
    ):
        return Decision("next_chat", j["expires_at"], "next_chat")
    if not snapshot and generation_limited(c, j, ctx, now):
        return Decision("quota", now + 1800, source="模型与用量")
    if not available:
        return Decision("unsupported", now + 600, source="平台与人设")
    return Decision("eligible", now, "proceed")
