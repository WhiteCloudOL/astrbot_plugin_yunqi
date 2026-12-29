"""Candidate creation, independent promises, recurring rituals and decision projections."""

from __future__ import annotations

from calendar import monthrange
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import model_validator

from ..domain.core import (
    FOREVER,
    Conflict,
    Problem,
    Row,
    Scope,
    digest,
    normalize,
    pack,
    uid,
    unpack,
    zone,
)
from ..domain.decisions import OPEN, PRIORITY, Decision, assess, job_row
from ..domain.policy import ENABLED_CONTACTS, access
from ..domain.settings import Form, Kind, Line, Short, Stamp, Title
from ..storage.database import DB, audit, changed, need, one, rows, value
from .bindings import binding

# Use the same predicate (candidate alias k) for ranking and transactional admission.
# A fresh turn may reclaim an interrupted draft, never an uncertain transport.
RESERVED = """NOT (k.kind='group_reply' AND k.reason IN ('topic_changed','reload')
    AND k.commitment_id IS NULL AND EXISTS(
      SELECT 1 FROM job old JOIN job_binding jb ON jb.world_id=old.world_id AND jb.job_id=old.id
      JOIN binding_head h ON h.world_id=old.world_id AND h.epoch=jb.epoch AND h.state='active'
      JOIN contact t ON t.world_id=old.world_id AND t.id=k.contact_id AND t.audience_id=old.audience_id
      WHERE old.world_id=k.world_id AND old.id=k.job_id AND old.origin='life'
        AND old.state='cancelled' AND t.generation>k.generation
        AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=old.world_id AND o.job_id=old.id)
        AND NOT EXISTS(SELECT 1 FROM delivery_plan d WHERE d.world_id=old.world_id AND d.job_id=old.id
            AND d.state NOT IN ('chosen','cancelled'))
        AND NOT EXISTS(SELECT 1 FROM audience_progress a WHERE a.world_id=old.world_id
            AND a.audience_id=old.audience_id AND a.event_id=k.event_id)))"""


class Plan(Form):
    contact: Title
    kind: Kind = "promise"
    topic: Title
    start: Stamp
    end: Stamp
    event: Short = ""
    asset: Short = ""
    needs_image: bool = False
    approved_text: Line = ""
    shared: Line = ""
    mention: Short = ""
    repeat: Literal["once", "daily", "workday", "weekly", "yearly"] = "once"
    until: Stamp | None = None

    @model_validator(mode="after")
    def _window(self):
        if self.start >= self.end or self.end - self.start > 366 * 86400:
            raise Problem("请设置有效的起止时间。")
        if self.repeat != "once" and (
            self.kind != "ritual" or self.end - self.start > 86400
        ):
            raise Problem("重复日程仅适用于一天内的定期仪式。")
        if self.repeat != "once" and self.event:
            raise Problem("活动里程碑只能分享一次。请取消活动关联后设置重复仪式。")
        if self.until and self.until < self.start:
            raise Problem("订阅截止日早于首次开始时间。")
        if self.kind.startswith("group") and self.shared:
            raise Problem("群内分享不能带入私聊共同经历。")
        if self.mention and self.kind != "group_open":
            raise Problem("只允许在指定群内主动点名。")
        if any(x in self.approved_text for x in ("[CQ:", "@", "<at", "<@", "同意跟进 ")):
            raise Problem("文案请使用普通文字，点名单独设置。")
        return self


def log(c: DB, w: str, jid: str, code: str, now: int, *, force: bool = False) -> None:
    """Record a transition without writing a trace on each identical recheck."""
    old = value(c, "SELECT reason FROM candidate WHERE world_id=? AND job_id=?", (w, jid))
    if not force and old == code:
        return
    c.execute("UPDATE candidate SET reason=? WHERE world_id=? AND job_id=?", (code, w, jid))
    c.execute(
        "INSERT INTO decision_log VALUES(?,?,?,?,?,(SELECT security_version FROM world_settings WHERE world_id=?))",
        (w, uid(), jid, now, code, w),
    )


def retire_followups(c: DB, now: int, world: str = "", jid: str = "") -> None:
    """Invalidate unsubmitted single-use jobs in the same transaction as a withdrawal."""
    filters = "origin='yunjian' AND state IN ('ready','waiting','running')"
    params = []
    if world:
        filters += " AND world_id=?"
        params.append(world)
    if jid:
        filters += " AND id=?"
        params.append(jid)
    for job in rows(c, f"SELECT world_id,id FROM job WHERE {filters}", tuple(params)):
        w, key = job["world_id"], job["id"]
        c.execute(
            """UPDATE job SET state='reconfirm',revision=revision+1,lease_until=NULL,worker_id=NULL
               WHERE world_id=? AND id=?""",
            (w, key),
        )
        log(c, w, key, "reconfirm", now)


def stop_delivery(c: DB, w: str, now: int, *, closed_only: bool = False) -> None:
    """Close unsubmitted work without changing irreversible delivery records.

    Args:
        c: Transaction disabling this role or recovering its closed queue.
        w: Role whose outbound setting is off.
        now: Current UTC seconds.
        closed_only: Limit changes to disabled conversations on a mixed platform.
    """
    if closed_only:
        for job in rows(
            c,
            """SELECT j.id FROM job j JOIN conversation_layers l USING(world_id,audience_id)
                      WHERE j.world_id=? AND j.origin='yunjian' AND l.delivery=0
                        AND j.state IN ('ready','waiting','running')""",
            (w,),
        ):
            retire_followups(c, now, w, job["id"])
    else:
        retire_followups(c, now, w)
    # Keep single-use authorization separate from ordinary arrangements.
    for item in rows(
        c,
        """UPDATE job SET state='cancelled',worker_id=NULL,lease_until=NULL,revision=revision+1
           WHERE world_id=? AND origin!='yunjian' AND state IN ('ready','waiting','running','prepared')
           AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=job.world_id AND o.job_id=job.id)
           AND (?=0 OR EXISTS(SELECT 1 FROM conversation_layers l WHERE l.world_id=job.world_id
                    AND l.audience_id=job.audience_id AND l.delivery=0))
           RETURNING id""",
        (w, closed_only),
    ):
        log(c, w, item["id"], "delivery_off", now)
    c.execute(
        """UPDATE share_intent SET decision='drop',reason='delivery_off',next_at=NULL
           WHERE world_id=? AND next_at IS NOT NULL AND ?=0""",
        (w, closed_only),
    )
    # A recurring consent remains revocable while the role is off. Only its
    # future calendar rule survives; no candidate from this period is reused.
    c.execute(
        """UPDATE commitment SET state='cancelled',schedule_at=NULL,revision=revision+1
           WHERE world_id=? AND state IN ('active','proposed')
           AND NOT (kind='ritual' AND state='active' AND schedule_at IS NOT NULL)
           AND (?=0 OR EXISTS(SELECT 1 FROM contact t JOIN conversation_layers l USING(world_id,audience_id)
              WHERE t.world_id=commitment.world_id AND t.id=commitment.contact_id AND l.delivery=0))
           AND NOT EXISTS(SELECT 1 FROM candidate k JOIN outbox o USING(world_id,job_id)
             WHERE k.world_id=commitment.world_id AND k.commitment_id=commitment.id AND o.phase='intent')""",
        (w, closed_only),
    )


def interrupt_replies(c: DB, now: int, scope: Scope | None = None) -> None:
    """Invalidate transient threads without erasing their deduplication history.

    Args:
        c: The active writer transaction.
        now: Time of the new turn or restart.
        scope: Current group turn, or None on restart when all evidence is lost.
    """
    target = "AND world_id=? AND audience_id=?" if scope else ""
    older = "AND k.generation<?" if scope else ""
    params = (scope.world, scope.audience, scope.generation) if scope else ()
    for item in rows(
        c,
        f"""UPDATE job SET state='cancelled',worker_id=NULL,lease_until=NULL,revision=revision+1
            WHERE state IN ('ready','waiting','running') AND origin='life' {target}
              AND EXISTS(SELECT 1 FROM candidate k WHERE k.world_id=job.world_id
                AND k.job_id=job.id AND k.kind='group_reply' AND k.commitment_id IS NULL {older})
              AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=job.world_id AND o.job_id=job.id)
            RETURNING world_id,id""",
        params,
    ):
        c.execute(
            """UPDATE delivery_plan SET state='cancelled',updated_at=?
               WHERE world_id=? AND job_id=? AND state='chosen'""",
            (now, item["world_id"], item["id"]),
        )
        log(c, item["world_id"], item["id"], "topic_changed" if scope else "reload", now)


def create_job(
    c: DB,
    w: str,
    plan: Plan,
    now: int,
    *,
    origin: str,
    source: str,
    commitment: str | None = None,
    reason: str = "created",
    jid: str = "",
    generation: int | None = None,
    priority: int = 0,
) -> str:
    """Create exactly one candidate per audience and business milestone, independently of copy."""
    b = binding(c, w)
    ctx = access(c, w, plan.contact, now)
    if not ctx.contact["platform_enabled"]:
        raise Problem("请先在设置中启用该会话对应的平台。", 409)
    if not ctx.settings["delivery"]:
        raise Problem("主动消息已关闭，请先在联系策略中开启。", 409)
    t = ctx.contact
    if (t["kind"] == "group") != plan.kind.startswith("group") or (
        t["kind"] == "group" and t["person_id"]
    ):
        raise Problem("联系类型与对象不一致，请选择群聊或私聊。")
    if plan.end <= now:
        raise Problem("联系窗口已过期。")
    if plan.event:
        event = need(
            c,
            "SELECT status,visibility FROM life_event WHERE world_id=? AND id=?",
            (w, plan.event),
        )
        if (
            event["visibility"] not in ("public", "character")
            or event["status"] == "cancelled"
        ):
            raise Problem("请使用可分享的角色活动。")
        if t["kind"] == "group" and event["visibility"] != "public":
            raise Problem("群内主动分享只可引用已公开的活动。", 403)
    if plan.asset:
        media = need(
            c,
            "SELECT visibility,contact_id FROM asset WHERE world_id=? AND id=?",
            (w, plan.asset),
        )
        if media["visibility"] != "public" and (
            media["visibility"] != "contact" or media["contact_id"] != plan.contact
        ):
            raise Problem("素材不在当前联系对象的可见范围。", 403)
    if plan.mention:
        m = access(c, w, plan.mention, now)
        if not m.contact["person_id"] or m.contact["audience_id"] != t["audience_id"]:
            raise Problem("只能点名本群成员。", 403)
    if origin == "yunjian" and (
        plan.kind != "care" or plan.event or plan.asset or plan.shared or plan.approved_text
    ):
        raise Problem("云笺授权不能混用其他资料。")
    dedup = (
        digest("milestone", plan.event) if plan.event else digest(origin, source, plan.kind)
    )
    key = one(
        c,
        f"""SELECT j.id,j.state,k.event_id,k.contact_id,{RESERVED} AS reserved
            FROM job j LEFT JOIN candidate k ON k.world_id=j.world_id AND k.job_id=j.id
            WHERE j.world_id=? AND j.audience_id=? AND j.dedup_key=?""",
        (w, t["audience_id"], dedup),
    )
    details = (
        {}
        if origin == "yunjian"
        else plan.model_dump(
            include={"approved_text", "shared", "mention", "needs_image"},
            exclude_defaults=True,
        )
    )
    if key:
        resume = (
            key["reserved"] == 0
            and plan.kind in ("group_reply", "group_open")
            and key["event_id"] == plan.event
            and key["contact_id"] == plan.contact
            and (origin == "life" or (origin == "subscription" and commitment is not None))
            and (generation is None or generation == t["generation"])
        )
        if not resume and (origin != "subscription" or not commitment):
            return key["id"]
        prior = job_row(c, w, key["id"])
        if commitment and prior["commitment_id"] == commitment:
            return key["id"]
        if (
            prior["origin"] != "life"
            or not plan.event
            or prior["commitment_id"]
            or prior["phase"]
            or (not resume and prior["state"] not in ("ready", "waiting", "running"))
            or prior["epoch"] != b["epoch"]
            or prior["contact_id"] != plan.contact
        ):
            raise Conflict("同一进展已有安排或发送记录。")
        # Preserve the immutable milestone key and invalidate every previous lease.
        jid = prior["id"]
        changed(
            c.execute(
                """UPDATE job SET state='ready',next_at=?,expires_at=?,worker_id=NULL,lease_until=NULL,revision=revision+1
            WHERE world_id=? AND id=? AND revision=?""",
                (max(now, plan.start), plan.end, w, jid, prior["revision"]),
            )
        )
        c.execute(
            """UPDATE candidate SET kind=?,starts_at=?,topic=?,asset_id=?,commitment_id=?,details=?,priority=?,
            attempts=0,policy_version=?,generation=?,event_version=NULL,asset_version=NULL,created_at=?
            WHERE world_id=? AND job_id=?""",
            (
                plan.kind,
                plan.start,
                plan.topic,
                plan.asset or None,
                commitment,
                pack(details),
                PRIORITY[plan.kind] + priority,
                ctx.version,
                t["generation"],
                now if resume else prior["created_at"],
                w,
                jid,
            ),
        )
        log(c, w, jid, reason, now, force=True)
        return jid
    jid = jid or uid()
    c.execute(
        """INSERT INTO job(world_id,id,audience_id,origin,dedup_key,state,next_at,expires_at)
            VALUES(?,?,?,?,?,'ready',?,?)""",
        (w, jid, t["audience_id"], origin, dedup, max(now, plan.start), plan.end),
    )
    c.execute("INSERT INTO job_binding VALUES(?,?,?)", (w, jid, b["epoch"]))
    c.execute(
        """INSERT INTO candidate(world_id,job_id,contact_id,kind,starts_at,created_at,topic,event_id,asset_id,
            commitment_id,reason,details,priority,policy_version,generation) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            w,
            jid,
            plan.contact,
            plan.kind,
            plan.start,
            now,
            "" if origin == "yunjian" else plan.topic,
            plan.event or None,
            plan.asset or None,
            commitment,
            "",
            pack(details),
            PRIORITY[plan.kind] + priority,
            ctx.version,
            t["generation"] if generation is None else generation,
        ),
    )
    log(c, w, jid, reason, now)
    return jid


def next_occurrence(plan: Plan, now: int, tz: str) -> int | None:
    """Advance by local calendar dates, skipping missed days and nonexistent local times."""
    if plan.repeat == "once" or now >= FOREVER:
        return None
    z = zone(tz)
    # Windows' timestamp conversion stops before the scheduler's maximum date.
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    first = (epoch + timedelta(seconds=plan.start)).astimezone(z)
    today = (epoch + timedelta(seconds=max(plan.start, now))).astimezone(z).date()
    if plan.repeat == "yearly":
        # February 29 may be eight years away across a non-leap century.
        dates = (
            first.date().replace(year=year)
            for year in range(today.year, min(today.year + 9, datetime.max.year + 1))
            if first.day <= monthrange(year, first.month)[1]
        )
    else:
        span = min(370, (datetime.max.date() - today).days + 1)
        dates = (today + timedelta(days=i) for i in range(span))
    for day in dates:
        if plan.repeat == "weekly" and day.weekday() != first.weekday():
            continue
        if plan.repeat == "workday" and day.weekday() > 4:
            continue
        date = datetime.combine(day, first.time(), z)
        stamp = int(date.timestamp())
        if stamp + plan.end - plan.start > FOREVER:
            return None
        if (
            stamp <= max(now, plan.start)
            or (epoch + timedelta(seconds=stamp)).astimezone(z).time() != first.time()
        ):
            continue
        return None if plan.until and stamp > plan.until else stamp
    return None


def _same_arrangement(
    c: DB,
    w: str,
    contact: str,
    kind: str,
    topic: str,
    start: int,
    event: str | None,
    *,
    editing: Row | None = None,
) -> str:
    """Check the current slot and, when moving a job, its immutable submission key."""
    if event:
        return ""
    exclude = editing["id"] if editing else ""
    normalized = normalize(topic)
    for other in rows(
        c,
        """SELECT job_id,topic FROM candidate WHERE world_id=? AND contact_id=?
            AND kind=? AND starts_at=? AND job_id<>? AND event_id IS NULL
            AND commitment_id IS NOT NULL""",
        (w, contact, kind, start, exclude),
    ):
        if normalize(other["topic"]) == normalized:
            return other["job_id"]
    if editing:
        key = digest("arrangement", contact, kind, normalized, start)
        return (
            value(
                c,
                """SELECT id FROM job WHERE world_id=? AND audience_id=?
            AND dedup_key=? AND id!=?""",
                (w, editing["audience_id"], digest("subscription", key, kind), exclude),
            )
            or ""
        )
    return ""


def advance_check(c: DB, j: Row, now: int, *, available: bool = True) -> Row:
    """Preview the same current-slot checks that run when confirming an advance.

    Args:
        c: Consistent read snapshot or write transaction.
        j: Current candidate and job projection.
        now: Proposed start in UTC seconds.
        available: Whether the host capability check passed.

    Returns:
        A dashboard decision with the first reason the move is blocked.
    """
    gate = assess(c, {**j, "starts_at": now}, now, available=available)
    if (
        gate.allowed
        and j["commitment_id"]
        and _same_arrangement(
            c,
            j["world_id"],
            j["contact_id"],
            j["kind"],
            j["topic"],
            now,
            j["event_id"],
            editing=j,
        )
    ):
        return {
            **Decision("already_planned", source="联系安排").view(),
            "message": "同一时刻已有相同主题的安排。",
        }
    return gate.view()


def _check_activity_deadline(c: DB, w: str, event: str | None, end: int) -> None:
    # A claim expires one second before the end of the conversation window.
    if event and value(
        c,
        """SELECT 1 FROM life_event WHERE world_id=? AND id=?
        AND status IN ('planned','ongoing') AND ends_at>=?""",
        (w, event, end - 1),
    ):
        raise Problem("请把联系时段延长到关联活动完成之后。")


def arrange(
    c: DB, w: str, plan: Plan, now: int, *, source: str = "admin", message_id: str = ""
) -> str:
    """Schedule an arrangement under the current contact settings."""
    if plan.kind == "group_reply":
        raise Problem("群内接话必须来自当前群话题。")
    ctx = access(c, w, plan.contact, now)
    if not ctx.contact["platform_enabled"]:
        raise Problem("请先在设置中启用该会话对应的平台。", 409)
    if not ctx.settings["delivery"]:
        raise Problem("主动消息已关闭，请先在联系策略中开启。", 409)
    if plan.end <= now:
        raise Problem("联系时段已经结束。")
    _check_activity_deadline(c, w, plan.event, plan.end)
    ctx.require(plan.kind)
    if ctx.contact["kind"] == "private":
        ctx.require("private")
    ctx.require("record")
    key = digest(
        "arrangement",
        plan.contact,
        plan.kind,
        plan.event or normalize(plan.topic),
        plan.start,
    )
    existing = one(
        c,
        f"""SELECT j.id,j.state,j.expires_at,j.origin,k.commitment_id,m.details,m.state AS approval
         FROM candidate k JOIN job j ON k.world_id=j.world_id AND k.job_id=j.id
         LEFT JOIN commitment m ON m.world_id=k.world_id AND m.id=k.commitment_id
         WHERE j.world_id=? AND k.contact_id=? AND (j.dedup_key=? OR (k.event_id=? AND ?!='') OR j.id=?) AND {RESERVED}
         LIMIT 1""",
        (
            w,
            plan.contact,
            digest("subscription", key, plan.kind),
            plan.event,
            plan.event,
            _same_arrangement(
                c, w, plan.contact, plan.kind, plan.topic, plan.start, plan.event
            ),
        ),
    )
    if existing:
        if (
            existing["state"] not in ("ready", "waiting", "running")
            or existing["expires_at"] <= now
        ):
            raise Conflict("同一事项已有结束或提交记录，不能重复安排。")
        if existing["commitment_id"]:
            if unpack(existing["details"]).get("plan") != plan.model_dump():
                raise Conflict("同一事项已有安排，请修改原安排或先取消它。")
            return existing["id"]
    ident = uid()
    nxt = next_occurrence(plan, plan.start, ctx.tz)
    detail = {
        "plan": plan.model_dump(),
        "source": source,
        "evidence": message_id,
        "zone": ctx.tz,
    }
    c.execute(
        "INSERT INTO commitment VALUES(?,?,?,?,?,?,?,?,?,1)",
        (
            w,
            ident,
            plan.contact,
            plan.topic,
            plan.kind,
            pack(detail),
            "active",
            nxt,
            now,
        ),
    )
    jid = create_job(
        c,
        w,
        plan,
        now,
        origin="subscription",
        source=key,
        commitment=ident,
        reason="promised",
    )
    audit(c, w, source, "arrange", jid)
    return jid


def _following(c: DB, r: Row, now: int, *, resume: bool = False) -> None:
    """Expose the next occurrence for review, cancellation or a one-time skip."""
    details = unpack(r["details"])
    p = Plan.model_validate(details["plan"])
    start = r["schedule_at"]
    if (resume and start <= now) or start + p.end - p.start <= now:
        start = next_occurrence(p, now, details["zone"])
    nxt = None
    state = "paused"
    while start:
        nxt = next_occurrence(p, start, details["zone"])
        occurrence = p.model_copy(update={"start": start, "end": start + p.end - p.start})
        # One-offs can be created or edited before the next ritual is visible.
        # Keep the following free slot visible for review and cancellation.
        if _same_arrangement(c, r["world_id"], p.contact, p.kind, p.topic, start, p.event):
            state = "skipped"
            start = nxt
            continue
        try:
            create_job(
                c,
                r["world_id"],
                occurrence,
                now,
                origin="subscription",
                source=digest(r["id"], start),
                commitment=r["id"],
                reason="promised",
            )
            state = "active"
        except Problem:
            state = "paused"
            nxt = None
        break
    c.execute(
        "UPDATE commitment SET schedule_at=?,state=?,revision=revision+1 WHERE world_id=? AND id=?",
        (nxt, state, r["world_id"], r["id"]),
    )


def close_occurrence(c: DB, j: Row, state: str, now: int) -> None:
    """Close one occurrence without treating uncertain delivery as fulfillment."""
    if not j["commitment_id"]:
        return
    r = one(
        c,
        "SELECT * FROM commitment WHERE world_id=? AND id=? AND state IN ('active','proposed')",
        (j["world_id"], j["commitment_id"]),
    )
    if not r or value(
        c,
        """SELECT 1 FROM candidate k JOIN job j ON k.world_id=j.world_id AND k.job_id=j.id
         WHERE k.world_id=? AND k.commitment_id=? AND j.state IN ('ready','waiting','running','prepared') LIMIT 1""",
        (j["world_id"], j["commitment_id"]),
    ):
        return
    if (
        r["state"] == "active"
        and r["schedule_at"] is None
        and state not in ("cancelled", "revoked", "unknown")
    ):
        details = unpack(r["details"])
        if details.get("plan"):
            plan = Plan.model_validate(details["plan"])
            r["schedule_at"] = next_occurrence(plan, now, details["zone"])
    if (
        r["schedule_at"]
        and r["state"] == "active"
        and state not in ("cancelled", "revoked", "unknown")
    ):
        if value(
            c,
            "SELECT delivery FROM conversation_layers WHERE world_id=? AND audience_id=?",
            (j["world_id"], j["audience_id"]),
        ):
            _following(c, r, now)
        return
    c.execute(
        "UPDATE commitment SET state=?,schedule_at=NULL,revision=revision+1 WHERE world_id=? AND id=?",
        (state, j["world_id"], j["commitment_id"]),
    )


def rituals(c: DB, now: int, *, resume_world: str = "") -> None:
    """Materialize at most one occurrence per due or explicitly resumed subscription.

    Args:
        c: Scheduler or configuration transaction.
        now: Current UTC seconds.
        resume_world: Role just enabled. Never catch up a window that already began.
    """
    # A scope change refreshes the whole role. Only subscriptions without a
    # live occurrence need to resume, never an unrelated active conversation.
    due = (
        """m.world_id=? AND NOT EXISTS(
            SELECT 1 FROM candidate k JOIN job j ON j.world_id=k.world_id AND j.id=k.job_id
            WHERE k.world_id=m.world_id AND k.commitment_id=m.id
                AND j.state IN ('ready','waiting','running','prepared'))"""
        if resume_world
        else "m.schedule_at<=?"
    )
    for r in rows(
        c,
        f"""SELECT m.* FROM commitment m JOIN binding_head h ON h.world_id=m.world_id
          JOIN {ENABLED_CONTACTS} t ON t.world_id=m.world_id AND t.id=m.contact_id
          JOIN conversation_layers s ON s.world_id=t.world_id AND s.audience_id=t.audience_id AND s.delivery=1
          WHERE m.state='active' AND m.schedule_at IS NOT NULL AND {due} AND h.state='active'
          AND NOT EXISTS(SELECT 1 FROM candidate k JOIN outbox o USING(world_id,job_id)
            WHERE k.world_id=m.world_id AND k.commitment_id=m.id AND o.phase='intent')
          ORDER BY m.schedule_at {"LIMIT 24" if not resume_world else ""}""",
        (resume_world or now,),
    ):
        _following(c, r, now, resume=bool(resume_world))


def transition(c: DB, j: Row, decision: Decision, now: int) -> None:
    """Return a lease to a bounded next wake-up or finish it permanently."""
    if j["state"] not in OPEN or j["phase"]:
        return
    stop = decision.action == "stop"
    state = "cancelled" if stop else "waiting"
    if decision.code == "reconfirm":
        state = "reconfirm"
    elif decision.action == "expire" or j["expires_at"] <= now:
        state = "expired"
    due = decision.next_at or now + 300
    if decision.code in ("next_chat", "manual_review"):
        due = j["expires_at"]
    next_at = min(max(now + 1, due), j["expires_at"] - 1)
    changed(
        c.execute(
            """UPDATE job SET state=?,next_at=?,revision=revision+1,worker_id=NULL,lease_until=NULL
      WHERE world_id=? AND id=? AND revision=?""",
            (state, next_at, j["world_id"], j["id"], j["revision"]),
        )
    )
    log(c, j["world_id"], j["id"], decision.code, now)
    if decision.code == "next_chat":
        c.execute(
            "UPDATE share_intent SET decision='next_chat',reason='next_chat' WHERE world_id=? AND job_id=?",
            (j["world_id"], j["id"]),
        )
    if state in ("expired", "cancelled"):
        final = (
            "done"
            if decision.code == "already_mentioned"
            else "skipped"
            if decision.code == "skipped"
            else state
        )
        close_occurrence(c, j, final, now)


def change(
    c: DB,
    w: str,
    jid: str,
    revision: int,
    action: str,
    now: int,
    *,
    start: int = 0,
    end: int = 0,
    asset: str = "",
    kind: Kind | None = None,
    topic: str = "",
    approved_text: str = "",
    confirm: bool = False,
    actor: str = "admin",
    owner: str = "",
) -> None:
    """Edit a live arrangement or requeue one occurrence without sending it."""
    j = job_row(c, w, jid)
    if owner and j["contact_id"] != owner:
        raise Problem("只能修改本会话内自己的约定。", 403)
    if (
        j["revision"] != revision
        or j["state"] not in ("ready", "waiting", "running")
        or j["phase"]
    ):
        raise Conflict("安排已更新或已开始发送，请刷新后重试。")
    if action in ("skip", "cancel"):
        transition(
            c,
            j,
            Decision("cancelled" if action == "cancel" else "skipped", action="stop"),
            now,
        )
        if j["commitment_id"] and action == "cancel":
            c.execute(
                "UPDATE commitment SET state='cancelled',schedule_at=NULL,revision=revision+1 WHERE world_id=? AND id=?",
                (w, j["commitment_id"]),
            )
            c.execute(
                """UPDATE job SET state='cancelled',revision=revision+1 WHERE world_id=? AND id IN
                (SELECT job_id FROM candidate WHERE world_id=? AND commitment_id=?) AND state IN ('ready','running','waiting')""",
                (w, w, j["commitment_id"]),
            )
    elif action in ("reschedule", "asset", "edit", "advance"):
        if not value(
            c,
            "SELECT delivery FROM conversation_layers WHERE world_id=? AND audience_id=?",
            (w, j["audience_id"]),
        ):
            raise Problem("主动消息已关闭，请先在联系策略中开启。", 409)
        if j["expires_at"] <= now:
            raise Problem("联系窗口已结束，不能再变更这项安排。")
        if j["state"] == "running" or j["reason"] == "chat_takeover":
            raise Conflict("这条安排正在处理，请稍后刷新。")
        if j["origin"] == "yunjian" or j["kind"] == "group_reply":
            raise Problem("该安排只能取消，请由本人在原会话重新发起。")
        if action == "advance":
            if not confirm or actor != "admin" or j["starts_at"] <= now:
                raise Conflict("请先确认仍未到时的安排。")
            gate = advance_check(c, j, now)
            if not gate["allowed"]:
                raise Conflict("暂时不能提前排入队列。" + gate["message"])
            # Advance only this occurrence. Retain its business key, original
            # end and the recurrence template. Dispatch still checks all gates.
            c.execute(
                "UPDATE candidate SET starts_at=? WHERE world_id=? AND job_id=?",
                (now, w, jid),
            )
        elif action in ("reschedule", "edit"):
            moved = start != j["starts_at"] or end != j["expires_at"]
            if (
                (start != j["starts_at"] and start < now - 60)
                or end <= max(now, start)
                or (moved and end - start > 366 * 86400)
            ):
                raise Problem("请检查联系时段。")
            if moved:
                _check_activity_deadline(c, w, j["event_id"], end)
            if action == "edit" and (not j["commitment_id"] or actor != "admin"):
                raise Problem("只能编辑管理员新建的安排。", 403)
            if j["commitment_id"]:
                item = need(
                    c,
                    "SELECT details,state,schedule_at FROM commitment WHERE world_id=? AND id=?",
                    (w, j["commitment_id"]),
                )
                if item["state"] != "active":
                    raise Conflict("当前约定已改变，请刷新后查看。")
                info = unpack(item["details"])
                if action == "edit":
                    if info.get("source") != "admin" or not topic.strip() or not kind:
                        raise Problem(
                            "只能编辑已确认的管理安排，请填写联系类型和主题。", 403
                        )
                    if kind != j["kind"] and (
                        kind.startswith("group")
                        or j["kind"].startswith("group")
                        or info["plan"]["repeat"] != "once"
                    ):
                        raise Problem("群消息与重复安排需保留原联系类型。")
                    ctx = access(c, w, j["contact_id"], now)
                    ctx.require("record")
                    ctx.require("reference")
                    ctx.require(kind)
                    if ctx.contact["kind"] == "private":
                        ctx.require("private")
                    info["plan"].update(topic=topic, approved_text=approved_text, kind=kind)
                # The current occurrence can have an earlier start than its
                # recurrence template after a one-off advance.
                if moved or info["plan"]["repeat"] == "once":
                    info["plan"].update(start=start, end=end)
                plan = Plan.model_validate(info["plan"])
                if _same_arrangement(
                    c, w, plan.contact, plan.kind, plan.topic, start, plan.event, editing=j
                ):
                    raise Conflict("同一时刻已有相同主题的安排。")
                if action == "edit":
                    details = unpack(j["details"])
                    details["approved_text"] = plan.approved_text
                    c.execute(
                        """UPDATE candidate SET topic=?,kind=?,priority=?,details=?
                           WHERE world_id=? AND job_id=?""",
                        (plan.topic, plan.kind, PRIORITY[plan.kind], pack(details), w, jid),
                    )
                c.execute(
                    "UPDATE commitment SET topic=?,kind=?,schedule_at=?,details=?,revision=revision+1 WHERE world_id=? AND id=?",
                    (
                        plan.topic,
                        plan.kind,
                        next_occurrence(plan, start, info["zone"])
                        if moved
                        else item["schedule_at"],
                        pack(info),
                        w,
                        j["commitment_id"],
                    ),
                )
            c.execute(
                "UPDATE candidate SET starts_at=? WHERE world_id=? AND job_id=?",
                (start, w, jid),
            )
        else:
            a = need(c, "SELECT * FROM asset WHERE world_id=? AND id=?", (w, asset))
            if (
                a["visibility"] != "public"
                and (a["visibility"] != "contact" or a["contact_id"] != j["contact_id"])
            ) or (a["event_id"] and j["event_id"] and a["event_id"] != j["event_id"]):
                raise Problem("素材与当前对象或活动不匹配。", 403)
            c.execute(
                "UPDATE candidate SET asset_id=? WHERE world_id=? AND job_id=?",
                (asset, w, jid),
            )
        if action in ("advance", "asset"):
            start = now if action == "advance" else j["starts_at"]
            end = j["expires_at"]
        c.execute(
            """UPDATE job SET state='ready',next_at=?,expires_at=?,worker_id=NULL,
                   lease_until=NULL,revision=revision+1 WHERE world_id=? AND id=?""",
            (max(now, start), end, w, jid),
        )
        log(
            c,
            w,
            jid,
            "rescheduled" if action in ("reschedule", "advance") else "content_changed",
            now,
            force=True,
        )
    else:
        raise Problem("不支持此操作。")
    audit(c, w, actor, "job." + action, jid)
