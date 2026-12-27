"""Durable turn decisions and ordered per-part receipts. No dialogue is stored."""

from __future__ import annotations

import secrets

from ..domain.core import Problem, Row, day_bounds, digest
from ..domain.delivery import Output
from ..domain.policy import Access
from ..domain.scopes import contact_keys, platform_key
from ..domain.segments import Segment
from ..storage.database import DB, changed, one, rows, value

REASONS = {
    "off": "此范围未开启云栖语音",
    "host": "本轮由 AstrBot 或其他插件处理语音",
    "user": "用户本轮不希望语音",
    "permission": "对象没有语音许可",
    "active": "主动联系策略未允许主动语音",
    "night": "当前在语音勿扰时间内",
    "cooldown": "还在语音冷却期",
    "limit": "已达到当天语音上限",
    "paused": "额外推理已暂停",
    "single": "一次性许可只提交一条纯文字",
    "miss": "本轮未抽中语音",
    "hit": "本轮已选中语音，仍须通过朗读检查",
    "unavailable": "服务未就绪，使用文字",
    "changed": "输出设置已更改，本轮不重新抽取",
    "platform": "当前适配器或发送格式不适合独立语音",
    "formal": "技术或详细说明优先完整文字，仍可按自然段发送",
}


def chance(options: Output, kind: str = "", stage: str = "") -> int:
    """An explicit purpose takes precedence over relationship, then the route default."""
    return options.by_kind.get(kind, options.by_stage.get(stage, options.chance))


def prohibited(
    c: DB, ctx: Access, settings: Output, active: bool, now: int, *, plan: str = ""
) -> str:
    """Check explicit contact, quiet hours, cooldown and actual voice submissions."""
    if not settings.automatic(active):
        return "off"
    if not ctx.allows("voice"):
        return "permission"
    if active and (not ctx.rules.voice or "voice" not in ctx.config.features):
        return "active"
    if settings.in_quiet(now, ctx.tz):
        return "night"
    start, end = day_bounds(now, ctx.tz)
    counts = one(
        c,
        """SELECT count(*) FILTER(WHERE s.submitted_at>=? AND s.submitted_at<?) AS today,
        max(CASE WHEN p.id<>? THEN s.submitted_at END) AS recent
        FROM delivery_plan p JOIN delivery_part s ON s.plan_id=p.id
        WHERE (p.world_id,p.audience_id) IN (
           SELECT world_id,audience_id FROM audience_endpoint
           WHERE platform=? AND adapter=? AND bot_account=? AND umo=?
        ) AND p.updated_at>=?
        AND s.kind='voice' AND s.state IN ('submitted','submitting','unknown')""",
        (
            start,
            end,
            plan,
            ctx.contact["platform"],
            ctx.contact["adapter"],
            ctx.contact["bot_account"],
            ctx.contact["umo"],
            min(start, now - settings.cooldown),
        ),
    )
    if counts["today"] >= settings.daily:
        return "limit"
    if counts["recent"] is not None and counts["recent"] + settings.cooldown > now:
        return "cooldown"
    return ""


def decide(
    c: DB,
    ident: str,
    ctx: Access,
    channel: str,
    job: str,
    epoch: int,
    version: str,
    now: int,
    probability: int,
    blocked: str,
) -> tuple[bool, str]:
    """Draw once in a writer transaction. A deferred job retains its first decision."""
    previous = one(c, "SELECT * FROM delivery_plan WHERE id=?", (ident,))
    if previous:
        if previous["state"] != "chosen" or not job:
            raise Problem("这一轮已有提交记录。", 409)
        if (
            previous["world_id"],
            previous["contact_id"],
            previous["job_id"],
            previous["epoch"],
        ) != (ctx.world, ctx.contact["id"], job, epoch):
            raise Problem("任务范围已改变。", 409)
        changed_policy = (
            previous["policy_version"] != ctx.version
            or previous["profile_version"] != version
        )
        if changed_policy or blocked:
            return False, blocked or "changed"
        return bool(previous["selected"]), previous["reason"]
    hit = not blocked and (
        probability == 100 or (probability > 0 and secrets.randbelow(100) < probability)
    )
    reason = blocked or ("hit" if hit else "miss")
    c.execute(
        """INSERT INTO delivery_plan
        (id,world_id,contact_id,audience_id,channel,job_id,epoch,policy_version,profile_version,
         created_at,updated_at,chance,selected,reason,state)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'chosen')""",
        (
            ident,
            ctx.world,
            ctx.contact["id"],
            ctx.contact["audience_id"],
            channel,
            job or None,
            epoch,
            ctx.version,
            version,
            now,
            now,
            probability,
            int(hit),
            reason,
        ),
    )
    return hit, reason


def begin(
    c: DB, ident: str, parts: list[Segment], provider: str, now: int, reason: str
) -> None:
    """Commit the frozen positions exactly once before the first submission."""
    changed(
        c.execute(
            "UPDATE delivery_plan SET state='ready',reason=?,updated_at=? WHERE id=? AND state='chosen'",
            (reason, now, ident),
        )
    )
    c.executemany(
        """INSERT INTO delivery_part(plan_id,idx,kind,state,provider,fallback)
           VALUES(?,?,?,'pending',?,?)""",
        [
            (
                ident,
                i,
                s.kind,
                provider if s.kind == "voice" else "",
                int(i == 0 and reason == "unavailable"),
            )
            for i, s in enumerate(parts)
        ],
    )


def synthesizing(
    c: DB, ident: str, index: int, chars: int, provider: str, *, retry: bool
) -> None:
    """Reserve one request without reopening a completed or submitted position.

    Args:
        c: Current writer transaction.
        ident: Turn identifier.
        index: Existing position in the turn.
        chars: Billable text characters in this attempt.
        provider: Actual service for this attempt.
        retry: True only after the same sender obtained its first reservation.
    """
    changed(
        c.execute(
            """UPDATE delivery_part SET state='preparing',narration='started',
            chars=chars+?,provider=?
            WHERE plan_id=? AND idx=? AND state=? AND narration=?""",
            (
                chars,
                provider,
                ident,
                index,
                "preparing" if retry else "pending",
                "started" if retry else "",
            ),
        )
    )
    c.execute(
        """INSERT INTO delivery_synthesis(plan_id,idx,provider,calls,chars)
        VALUES(?,?,?,1,?) ON CONFLICT(plan_id,idx,provider) DO UPDATE SET
        calls=calls+1, chars=chars+excluded.chars""",
        (ident, index, provider, chars),
    )


def synthesized(
    c: DB,
    ident: str,
    index: int,
    ms: int,
    duration: int,
    *,
    fallback: bool = False,
    skipped: bool = False,
) -> None:
    """Persist independent character billing, audio duration and caption fallback."""
    status = "skipped" if skipped else "success" if duration else "failed"
    changed(
        c.execute(
            """UPDATE delivery_part SET narration=?,synth_ms=?,audio_ms=?,fallback=?,
        kind=CASE WHEN ? THEN 'text' ELSE kind END
        WHERE plan_id=? AND idx=? AND state IN ('pending','preparing')""",
            (status, ms, duration, int(fallback), int(fallback), ident, index),
        )
    )


def transition(c: DB, ident: str, index: int, state: str, now: int) -> None:
    """Update a part without ever permitting replay of an already attempted submission."""
    if state == "submitting":
        changed(
            c.execute(
                """UPDATE delivery_part SET state='submitting',submitted_at=?
              WHERE plan_id=? AND idx=? AND state IN ('pending','preparing')""",
                (now, ident, index),
            )
        )
        changed(
            c.execute(
                """UPDATE delivery_plan SET state='sending',updated_at=?
              WHERE id=? AND state IN ('ready','sending')""",
                (now, ident),
            )
        )
    elif state == "cancelled":
        changed(
            c.execute(
                """UPDATE delivery_part SET state='cancelled'
              WHERE plan_id=? AND idx=? AND state IN ('pending','preparing')""",
                (ident, index),
            )
        )
    else:
        changed(
            c.execute(
                """UPDATE delivery_part SET state=? WHERE plan_id=? AND idx=? AND state='submitting'""",
                (state, ident, index),
            )
        )


def finish(c: DB, ident: str, state: str, now: int) -> None:
    """Keep acknowledged positions intact on interruption or an unknown remote outcome."""
    c.execute(
        """UPDATE delivery_part SET state=CASE state WHEN 'submitting' THEN 'unknown' ELSE 'cancelled' END,
        narration=CASE narration WHEN 'started' THEN 'interrupted' ELSE narration END
        WHERE plan_id=? AND state IN ('pending','preparing','submitting')""",
        (ident,),
    )
    c.execute(
        """UPDATE delivery_plan SET state=?,updated_at=?
              WHERE id=? AND state IN ('chosen','ready','sending')""",
        (state, now, ident),
    )


def recover(c: DB, now: int) -> None:
    """On reload, retire orphaned positions. Never reopen a transport intent."""
    c.execute("""UPDATE delivery_part SET state=CASE state WHEN 'submitting' THEN 'unknown' ELSE 'cancelled' END,
        narration=CASE narration WHEN 'started' THEN 'interrupted' ELSE narration END
        WHERE state IN ('pending','preparing','submitting')""")
    c.execute(
        """UPDATE delivery_plan SET state=CASE state WHEN 'sending' THEN 'unknown' ELSE 'cancelled' END,updated_at=?
        WHERE state IN ('ready','sending') OR (state='chosen' AND job_id IS NULL)""",
        (now,),
    )


def audition_subject(layers: tuple[str, ...] | list[str], channel: str) -> str:
    """Group preview counts under their parents without recording routing keys."""
    return (
        channel
        + ":"
        + "".join(digest("delivery.audition", key) + "/" for key in layers[1:])
    )


def statistics(
    c: DB,
    w: str,
    contact: str,
    channel: str,
    now: int,
    *,
    group: bool = False,
    adapter: str = "",
) -> Row:
    """Summarize the last seven days without conflating TTS characters with LLM tokens."""
    clauses = ["p.updated_at>=?"]
    args = [now - 7 * 86400]
    if channel != "all":
        clauses.append("p.channel=?")
        args.append(channel)
    if contact:
        # Resolve matching logins across roles without exposing another account's activity.
        clauses.append(
            """(p.world_id,p.audience_id) IN (
                SELECT e.world_id,e.audience_id FROM audience_endpoint e
                JOIN audience_endpoint d USING(platform,adapter,bot_account,umo)
                JOIN contact t ON t.world_id=d.world_id AND t.audience_id=d.audience_id
                WHERE t.world_id=? AND t.id=?)"""
        )
        args.extend((w, contact))
        if not group:
            clauses.append(
                """(p.world_id,p.contact_id) IN (
                    SELECT t.world_id,t.id FROM contact t
                    JOIN person_source s ON s.world_id=t.world_id AND s.id=t.person_id
                    JOIN person_source f USING(platform,adapter,bot_account,account_id)
                    JOIN contact h ON h.world_id=f.world_id AND h.person_id=f.id
                    WHERE h.world_id=? AND h.id=?)"""
            )
            args.extend((w, contact))
    elif adapter:
        clauses.append(
            """(p.world_id,p.audience_id) IN (
                SELECT world_id,audience_id FROM audience_endpoint WHERE adapter=?)"""
        )
        args.append(adapter)
    elif w:
        clauses.append("p.world_id=?")
        args.append(w)
    where = " AND ".join(clauses)
    stats = one(
        c,
        f"""SELECT count(*) AS turns,
        count(*) FILTER(WHERE state IN ('partial','cancelled')) AS interrupted,
        count(*) FILTER(WHERE state='unknown') AS uncertain
        FROM delivery_plan p WHERE {where}""",
        args,
    )
    parts = f" FROM delivery_plan p JOIN delivery_part d ON p.id=d.plan_id WHERE {where}"
    stats.update(
        one(
            c,
            """SELECT
        count(*) FILTER(WHERE d.state='submitted') AS sent,
        count(*) FILTER(WHERE d.kind='voice' AND d.state='submitted') AS voiced,
        count(*) FILTER(WHERE d.kind='voice' AND d.state='submitted' AND p.job_id IS NOT NULL) AS active,
        count(*) FILTER(WHERE d.narration IN ('started','interrupted')) AS unfinished,
        count(*) FILTER(WHERE d.narration='success') AS success,
        count(*) FILTER(WHERE d.state='cancelled') AS cancelled,
        coalesce(sum(d.chars),0) AS chars,coalesce(sum(d.synth_ms),0) AS synth_ms,
        coalesce(sum(d.audio_ms),0) AS audio_ms,coalesce(sum(d.fallback),0) AS fallback"""
            + parts,
            args,
        )
    )
    stats["ordinary"] = stats["voiced"] - stats["active"]
    sources = rows(
        c,
        f"""SELECT d.provider AS name,sum(d.calls) AS calls,sum(sum(d.calls)) OVER() AS total
        FROM delivery_plan p JOIN delivery_synthesis d ON p.id=d.plan_id WHERE {where}
        GROUP BY d.provider ORDER BY calls DESC LIMIT 20""",
        args,
    )
    stats["sources"] = [{"name": r["name"], "calls": r["calls"]} for r in sources]
    stats["attempts"] = sources[0]["total"] if sources else 0
    stats["failed"] = max(0, stats["attempts"] - stats["success"] - stats.pop("unfinished"))
    # Legacy previews have no address. Include them in the installation total
    # only, never in the history of an arbitrary platform or conversation.
    path = ["global"]
    if contact:
        path = contact_keys(c, w, contact)
    elif adapter:
        path.append(platform_key(adapter))
    pattern = (
        "*"
        if channel == "all" and len(path) == 1
        else (audition_subject(path, "*" if channel == "all" else channel) + "*")
    )
    stats["auditions"] = value(
        c,
        "SELECT count(*) FROM audit WHERE action='delivery.audition' AND at>=? AND subject GLOB ?",
        (now - 7 * 86400, pattern),
    )
    return stats
