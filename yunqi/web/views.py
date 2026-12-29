"""Dashboard read projections. Never return a raw route, login, prompt receipt or chat log."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from pydantic import Field

from ..domain import presets
from ..domain.core import FOREVER, Problem, Row, clock, day_bounds, unpack, zone
from ..domain.decisions import (
    REASONS,
    assess,
    engagement,
    frequency,
    job_row,
    permission,
    proactive_enabled,
    timing,
    usable,
)
from ..domain.policy import SUPPORTED_CONTACTS, access, settings
from ..domain.settings import Form, PersonaData, Short, WorldConfig
from ..services import (
    bindings,
    initiative,
    lexicon,
    life,
    local_context,
    media,
    outreach,
    people,
    receipts,
)
from ..storage.database import DB, need, one, rows, value


class ListQuery(Form):
    adapter: Short = ""
    q: Short = ""
    after: Short = ""
    limit: int = Field(24, ge=1, le=60)
    kind: Short = ""
    group: Short = ""
    contact: Short = ""
    status: Short = ""
    modified: bool = False
    favorite: bool = False
    id: Short = ""


def world(c: DB, w: str) -> Row:
    """Load an editable world snapshot and global constraints with independent revisions."""
    s, cfg = settings(c, w)
    cfg.proactive_delivery = bool(s["delivery"])
    g = need(c, "SELECT * FROM control WHERE id=1")
    return {
        "revision": s["revision"],
        "config": cfg.model_dump(),
        "persona_defaults": WorldConfig().model_dump(
            include={
                *PersonaData.model_fields,
                "profile_preference",
                "calendar_mode",
                "weather_city",
                "travel_minutes",
                "plan_visibility",
                "plan_preference",
                "plan_density",
                "book_preference",
                "sleep",
                "wake",
                "anchors",
                "constraints",
                "stages",
                "templates",
                "persona_hint",
                "chat_life_context",
                "chat_preference_context",
            }
        ),
        **presets.catalog(unpack(g["permits"]).get("role_defaults", {})),
        "local": local_context.snapshot(clock(), cfg, compact=True),
        "delivery": bool(s["delivery"]),
        "follow": bool(s["follow_rename"]),
        "pause": s["pause_until"],
        "global_pause": g["paused_until"],
        "denied": unpack(g["permits"]).get("deny", []),
        "global_revision": g["revision"],
    }


def _label(r: Row) -> Row:
    r["label"] = people.display(r)
    r["group"] = not r.pop("person_id")
    r.pop("profile", None)
    r.pop("name", None)
    if "topic" in r:
        r["topic"] = r["topic"] or (
            "云笺单次跟进" if r.get("origin") == "yunjian" else "主动联系"
        )
    r["message"] = REASONS.get(r["reason"], "等待检查")
    return r


def jobs(c: DB, w: str, p: ListQuery, *, now: int | None = None) -> Row:
    """Page in queue order using the same projected contact name as the policy editor."""
    terms = ["j.world_id=?", "t.hidden=0"]
    args = [w]
    archived = p.status in ("sent", "stopped", "history")
    pending = "j.state IN ('ready','waiting','running','prepared')"
    submitted = """EXISTS (SELECT 1 FROM outbox o WHERE o.world_id=j.world_id
        AND o.job_id=j.id AND o.phase IN ('submitted','confirmed'))"""
    if p.q:
        terms.append("""(instr(lower(t.name),lower(?)) OR instr(lower(json_extract(t.profile,'$.label')),lower(?))
             OR instr(lower(k.topic),lower(?)) OR instr(j.id,?))""")
        args.extend([p.q] * 4)
    if p.contact:
        terms.append("t.id=?")
        args.append(p.contact)
    if p.kind:
        terms.append("k.kind=?")
        args.append(p.kind)
    changed_at = """coalesce((SELECT max(d.at) FROM decision_log d
                  WHERE d.world_id=j.world_id AND d.job_id=j.id),k.created_at)"""
    order = (
        "(k.reason IN ('next_chat','manual_review','awaiting_consent')),max(j.next_at,k.starts_at),-k.priority,j.id"
        if not archived
        else f"-{changed_at},j.id"
    )
    source = f"""job j JOIN candidate k ON j.world_id=k.world_id AND j.id=k.job_id
         JOIN {SUPPORTED_CONTACTS} t ON t.world_id=k.world_id AND t.id=k.contact_id
         LEFT JOIN audience_endpoint d ON d.world_id=t.world_id AND d.audience_id=t.audience_id"""
    summary = {}
    if now is not None:
        left, right = day_bounds(now, settings(c, w)[1].timezone)
        summary["sent_today"] = value(
            c,
            f"""SELECT count(*) FROM {source} JOIN submission s ON s.world_id=j.world_id
                 AND s.job_id=j.id WHERE {" AND ".join(terms)} AND s.at>=? AND s.at<? AND {submitted}""",
            [*args, left, right],
        )
        summary["pending"] = value(
            c,
            f"SELECT count(*) FROM {source} WHERE {' AND '.join(terms)} AND {pending}",
            args,
        )
    if archived:
        terms.append("NOT " + pending)
        if p.status != "history":
            terms.append(submitted if p.status == "sent" else "NOT " + submitted)
    elif p.status != "all":
        terms.append(pending)
    if now is not None:
        summary["total"] = (
            summary["pending"]
            if not archived and p.status != "all"
            else value(
                c, f"SELECT count(*) FROM {source} WHERE {' AND '.join(terms)}", args
            )
        )
    if p.after:
        last = need(
            c, f"SELECT {order} FROM {source} WHERE j.world_id=? AND j.id=?", (w, p.after)
        )
        terms.append("(" + order + ")>(" + ",".join("?" for _ in last) + ")")
        args.extend(last.values())
    items = rows(
        c,
        f"""SELECT j.id,j.revision,j.origin,j.state,j.next_at,j.expires_at,k.contact_id,k.topic,k.kind,k.starts_at,k.created_at,
        k.reason,t.name,t.profile,t.person_id,k.asset_id,k.event_id,d.platform,d.adapter,
        l.delivery,max(t.mute_until,
            coalesce(json_extract(l.local,'$.pause_until'),0),
            coalesce(json_extract(l.instance,'$.pause_until'),0)) AS pause,
        json_extract(t.profile,'$.label') AS remark,
        json_extract(k.details,'$.sent_text') AS sent_text,
        (SELECT s.at FROM submission s WHERE s.world_id=j.world_id AND s.job_id=j.id) AS sent_at,
        {changed_at if archived else "NULL"} AS changed_at FROM {source}
        LEFT JOIN conversation_layers l ON l.world_id=t.world_id AND l.audience_id=t.audience_id
        WHERE {" AND ".join(terms)} ORDER BY {order} LIMIT ?""",
        [*args, p.limit + 1],
    )
    can_read = False
    if p.contact and (archived or now is not None):
        try:
            ctx = access(c, w, p.contact, clock() if now is None else now)
            can_read = archived and ctx.allows("record") and ctx.allows("reference")
            if now is not None:
                summary.update(
                    contact=p.contact,
                    delivery=bool(ctx.settings["delivery"]),
                    platform_enabled=bool(ctx.contact["platform_enabled"]),
                    pause=ctx.paused_until,
                )
        except Problem:
            pass
    if not can_read:
        for item in items:
            item.pop("sent_text", None)
    return {
        "items": [_label(r) for r in items[: p.limit]],
        "next": items[p.limit - 1]["id"] if len(items) > p.limit else "",
        "summary": summary,
    }


def outreach_sessions(c: DB, w: str, p: ListQuery) -> Row:
    """List proactive conversations with their pending counts and latest activity."""
    terms = ["j.world_id=?", "t.hidden=0"]
    args = [w]
    if p.q:
        terms.append(
            "(instr(lower(t.name),lower(?)) OR instr(lower(json_extract(t.profile,'$.label')),lower(?)) OR instr(lower(k.topic),lower(?)))"
        )
        args.extend([p.q] * 3)
    if p.kind:
        terms.append("k.kind=?")
        args.append(p.kind)
    if p.contact:
        terms.append("t.id=?")
        args.append(p.contact)
    common = f"""WITH activity AS (
        SELECT j.id AS job_id,k.contact_id,k.topic,k.reason,j.state,
          j.state IN ('ready','waiting','running','prepared') AS pending,
          max(j.next_at,k.starts_at) AS due,
          coalesce((SELECT max(d.at) FROM decision_log d WHERE d.world_id=j.world_id AND d.job_id=j.id),k.created_at) AS at
        FROM job j JOIN candidate k ON j.world_id=k.world_id AND j.id=k.job_id
        JOIN {SUPPORTED_CONTACTS} t ON t.world_id=k.world_id AND t.id=k.contact_id
        WHERE {" AND ".join(terms)}
    ), summary AS (
        SELECT contact_id,sum(pending) AS pending,count(*)-sum(pending) AS history,
          min(CASE WHEN pending THEN due END) AS next_at,max(at) AS last_at
        FROM activity GROUP BY contact_id
    ), ranked AS (
        SELECT *,row_number() OVER(PARTITION BY contact_id ORDER BY pending DESC,
          CASE WHEN pending THEN due ELSE -at END,job_id) AS rank FROM activity
    ), sessions AS (
        SELECT t.id,t.name,t.profile,t.person_id,CASE WHEN t.person_id IS NULL THEN 'group' ELSE 'private' END AS kind,t.revision,d.platform,d.adapter,s.pending,s.history,s.next_at,s.last_at,
          r.topic,r.reason,r.state,r.job_id,-(s.pending>0) AS sorter,
          coalesce(s.next_at,0) AS due_sort,-s.last_at AS last_sort
        FROM summary s JOIN contact t ON t.world_id=? AND t.id=s.contact_id
        JOIN ranked r ON r.contact_id=s.contact_id AND r.rank=1
        LEFT JOIN audience_endpoint d ON d.world_id=t.world_id AND d.audience_id=t.audience_id
    )"""
    args.append(w)
    totals = need(
        c,
        common
        + " SELECT count(*) AS sessions,coalesce(sum(pending),0) AS pending FROM sessions",
        args,
    )
    cursor = ""
    if p.after:
        cursor = "WHERE (sorter,due_sort,last_sort,id)>(SELECT sorter,due_sort,last_sort,id FROM sessions WHERE id=?)"
        args.append(p.after)
    items = rows(
        c,
        common
        + f" SELECT * FROM sessions {cursor} ORDER BY sorter,due_sort,last_sort,id LIMIT ?",
        [*args, p.limit + 1],
    )
    for item in items:
        item["remark"] = unpack(item["profile"]).get("label", "")
        for key in ("sorter", "due_sort", "last_sort"):
            item.pop(key)
    return {
        "items": [_label(r) for r in items[: p.limit]],
        "next": items[p.limit - 1]["id"] if len(items) > p.limit else "",
        "summary": totals,
    }


def initiative_status(c: DB, w: str, now: int) -> Row:
    """Summarize the current automatic shortlist and its real scheduler state."""
    stored, cfg = settings(c, w)
    dispatch = bindings.delivery_states(c, w, now=now).get(w, {})
    private = groups = primary = cooling = 0
    levels = set()
    for ident in initiative.willing(c, w, now):
        try:
            ctx = access(c, w, ident, now)
        except Problem:
            continue
        if (
            not ctx.contact["platform_enabled"]
            or not ctx.settings["delivery"]
            or ctx.paused_until > now
            or not (ctx.allows("record") and ctx.allows("reference"))
        ):
            continue
        if ctx.contact["kind"] == "private" and any(
            proactive_enabled(ctx, kind) for kind in ("daily", "interest", "reconnect")
        ):
            private += 1
            levels.add(ctx.rules.initiative_level)
            primary += int(ctx.primary)
            cooling += int(engagement(c, ctx, "daily", now)[1] > now)
        elif (
            ctx.contact["kind"] == "group"
            and ctx.allows("group_open")
            and "group_open" in ctx.rules.types
        ):
            groups += 1
            levels.add(ctx.rules.initiative_level)
            cooling += int(engagement(c, ctx, "group_open", now)[1] > now)
    pause = max(
        dispatch.get("pause_until", stored["pause_until"]),
        value(c, "SELECT paused_until FROM control WHERE id=1", default=0),
    )
    next_at = value(
        c, "SELECT next_at FROM cycle WHERE world_id=? AND kind='initiative'", (w,)
    )
    pending = value(
        c,
        """SELECT count(*) FROM share_intent WHERE world_id=?
        AND next_at IS NOT NULL AND expires_at>?""",
        (w, now),
    )
    recent = rows(
        c,
        """SELECT decision,reason,created_at AS at FROM share_intent
        WHERE world_id=? AND created_at>=? AND decision!='consider'
        ORDER BY created_at DESC,event_id DESC LIMIT 3""",
        (w, now - 7 * 86400),
    )
    for item in recent:
        item["message"] = REASONS.get(item["reason"], "等待重新检查")
    if not dispatch.get("delivery"):
        status = "delivery_off"
    elif pause > now:
        status = "paused"
    elif not (private or groups):
        status = "no_audience"
    elif pending:
        status = "consider"
    elif next_at is None:
        status = "unscheduled"
    else:
        status = "no_candidate"
    return {
        "private": private,
        "primary": primary,
        "groups": groups,
        "cooling": cooling,
        "initiative_level": "mixed"
        if len(levels) > 1
        else next(iter(levels), cfg.rules.initiative_level),
        "status": status,
        "pause": pause,
        "next_at": next_at,
        "pending": pending,
        "recent": recent,
        "timezone": cfg.timezone,
    }


def job(c: DB, w: str, jid: str, now: int, *, available: bool = True) -> Row:
    """Show recorded outcomes and the current condition blocking an open arrangement."""
    j = job_row(c, w, jid)
    t = access(c, w, j["contact_id"], now)
    decision = assess(c, j, now, available=available)
    details = unpack(j["details"])
    stages = rows(
        c,
        "SELECT id,at,reason_code AS reason FROM decision_log WHERE world_id=? AND job_id=? ORDER BY at DESC,rowid DESC LIMIT 30",
        (w, jid),
    )
    for item in stages:
        item["message"] = REASONS.get(item["reason"], "等待重新检查")
    approval = one(
        c,
        "SELECT state,details FROM commitment WHERE world_id=? AND id=?",
        (w, j["commitment_id"]),
    )
    subscription = unpack(approval["details"]) if approval else {}
    terms = subscription.get("plan", {})
    editable = (
        j["state"] in ("ready", "waiting")
        and not j["phase"]
        and j["reason"] != "chat_takeover"
        and j["expires_at"] > now
        and j["origin"] != "yunjian"
        and j["kind"] != "group_reply"
        and bool(t.settings["delivery"])
    )
    advance = (
        outreach.advance_check(c, j, now, available=available)
        if editable and j["starts_at"] > now
        else None
    )
    event = one(
        c,
        "SELECT milestone AS title,status,starts_at,ends_at FROM life_event WHERE world_id=? AND id=?",
        (w, j["event_id"]),
    )
    asset = one(
        c,
        "SELECT title,visibility,contact_id,event_id,detail FROM asset WHERE world_id=? AND id=? AND visibility!='removed'",
        (w, j["asset_id"]),
    )
    # The decision already includes the first blocking rule. Only retain
    # checks with a separate editor action or a provider-level failure.
    checks = []
    if details.get("needs_image") or j["asset_id"]:
        valid = usable(c, asset, j)
        checks.append(
            {
                "title": "图片素材",
                "ok": valid,
                "detail": asset["title"] if valid else "需要一张可用的作品图",
                "to": "works",
            }
        )
    sending = (
        one(
            c,
            "SELECT at,responded_at,receipt_at FROM submission WHERE world_id=? AND job_id=?",
            (w, jid),
        )
        if j["phase"] in ("submitted", "confirmed")
        else None
    )
    intent = one(
        c,
        "SELECT decision,reason,event_version,evidence FROM share_intent WHERE world_id=? AND job_id=?",
        (w, jid),
    )
    if intent:
        intent["evidence"] = (
            [REASONS[k] for k in json.loads(intent["evidence"]) if k in REASONS]
            if t.allows("reference")
            else []
        )
        intent["message"] = REASONS.get(intent["reason"], "")
    plan = one(
        c,
        """SELECT id,state,reason,chance,updated_at FROM delivery_plan
        WHERE world_id=? AND job_id=? AND contact_id=?
        ORDER BY created_at DESC,rowid DESC LIMIT 1""",
        (w, jid, j["contact_id"]),
    )
    if plan:
        plan["parts"] = rows(
            c,
            """SELECT idx,kind,state,narration,fallback,submitted_at
            FROM delivery_part WHERE plan_id=? ORDER BY idx""",
            (plan.pop("id"),),
        )
        plan["message"] = receipts.REASONS.get(plan.pop("reason"), "")
    expose = (
        "id",
        "revision",
        "origin",
        "state",
        "phase",
        "kind",
        "contact_id",
        "starts_at",
        "expires_at",
        "next_at",
        "attempts",
        "reason",
        "event_id",
        "asset_id",
        "created_at",
    )
    return {
        **{key: j[key] for key in expose},
        "topic": j["topic"] or "云笺单次跟进",
        "label": people.display(t.contact),
        "remark": unpack(t.contact["profile"]).get("label", ""),
        "platform": t.contact.get("platform") or "",
        "adapter": t.contact.get("adapter") or "",
        "group": t.contact["kind"] == "group",
        "editable": editable,
        "edit_content": (
            editable
            and subscription.get("source") == "admin"
            and approval["state"] == "active"
            and t.allows("reference")
            and t.allows("record")
        ),
        "advance": advance,
        "decision": decision.view(),
        "message": REASONS.get(j["reason"], ""),
        "trace": stages,
        "output_plan": plan,
        "checks": checks,
        "approved_text": details.get("approved_text", "") if t.allows("reference") else "",
        "sent_text": details.get("sent_text", "")
        if t.allows("record") and t.allows("reference")
        else "",
        "shared": details.get("shared", "")
        if t.allows("reference") and not t.contact["group_id"]
        else "",
        "has_text": bool(details.get("approved_text")),
        "needs_image": bool(details.get("needs_image")),
        "event": event,
        "intent": intent,
        "repeat": terms.get("repeat", "once"),
        "approval": approval["state"] if approval else None,
        "delivery": bool(t.settings["delivery"]),
        "platform_enabled": bool(t.contact["platform_enabled"]),
        "pause": t.paused_until,
        "timezone": t.tz,
        "submission": sending,
    }


def compare_windows(c: DB, w: str, ident: str, now: int) -> Row:
    """Compare two candidate times against the saved rules, without making a proposal or grant."""
    ctx = access(c, w, ident, now)
    group = ctx.contact["kind"] == "group"
    kinds = [
        k
        for k in ctx.rules.types
        if (k == "group_open" if group else not k.startswith("group"))
    ]
    if not kinds:
        raise Problem("没有可用的联系场景，请检查主动互动设置和当前会话的联系策略。")
    kind = kinds[0]
    mock = {
        "starts_at": now,
        "expires_at": FOREVER,
        "kind": kind,
        "topic": "",
        "id": "",
        "world_id": w,
        "origin": "subscription",
        "details": "{}",
    }
    reason = permission(c, mock, ctx, now)
    start = (now // 900 + 1) * 900
    pause = None
    allow = None
    t = start
    for _ in range(32):
        if t >= now + 8 * 86400:
            break
        candidate = access(c, w, ident, t)
        stop = (
            timing(mock, candidate, t)
            or frequency(c, mock, candidate, t)
            or permission(c, mock, candidate, t)
        )
        if not stop:
            allow = t
            break
        if not pause:
            pause = {"at": t, "message": stop.view()["message"]}
        if stop.action == "stop" or not stop.next_at:
            break
        t = max(t + 60, stop.next_at)
    local = datetime.fromtimestamp(now, zone(ctx.tz))
    for rule in ctx.windows:
        if rule.quiet_start == rule.quiet_end:
            continue
        h, m = map(int, rule.quiet_start.split(":"))
        boundary = local.replace(hour=h, minute=m, second=0, microsecond=0)
        if boundary < local:
            boundary += timedelta(days=1)
        at = int(boundary.timestamp())
        stop = timing(mock, access(c, w, ident, at), at)
        if stop:
            pause = {"at": at, "message": stop.view()["message"]}
            break
    return {
        "allow": allow,
        "stop": pause
        or {"at": now + 7200, "message": REASONS["expired"] + "（假设一小时内有效）"},
        "kind": kind,
        "timezone": ctx.tz,
        "reason": reason.view()["message"] if reason else "未来一周暂时没有合适时段",
    }


def decisions(c: DB, w: str, p: ListQuery) -> Row:
    """Read recent outreach and passive group decisions without any model reasoning."""
    if p.kind == "intent":
        terms = ["i.world_id=?", "(k.contact_id IS NULL OR t.hidden=0)"]
        args = [w]
        if p.contact:
            terms.append("k.contact_id=?")
            args.append(p.contact)
        if p.q:
            terms.append("(instr(e.milestone,?) OR instr(t.name,?))")
            args.extend((p.q, p.q))
        if p.after:
            at = value(
                c,
                "SELECT created_at FROM share_intent WHERE world_id=? AND event_id=?",
                (w, p.after),
            )
            terms.append("(i.created_at,i.event_id)<(?,?)")
            args.extend([at, p.after])
        items = rows(
            c,
            f"""SELECT i.event_id AS id,i.created_at AS at,i.reason,i.job_id,i.decision,
            e.milestone AS topic,e.starts_at AS event_start,k.contact_id,t.name,t.profile,t.person_id
            FROM share_intent i JOIN life_event e ON i.world_id=e.world_id AND i.event_id=e.id
            LEFT JOIN candidate k ON k.world_id=i.world_id AND k.job_id=i.job_id
            LEFT JOIN {SUPPORTED_CONTACTS} t ON t.world_id=k.world_id AND t.id=k.contact_id
            WHERE {" AND ".join(terms)} ORDER BY i.created_at DESC,i.event_id DESC LIMIT ?""",
            [*args, p.limit + 1],
        )
        for r in items:
            if r["contact_id"]:
                _label(r)
            else:
                r.update(
                    label="角色生活",
                    group=False,
                    message=REASONS.get(r["reason"], "暂不分享"),
                )
                for k in ("name", "profile", "person_id"):
                    r.pop(k, None)
        return {
            "items": items[: p.limit],
            "next": items[p.limit - 1]["id"] if len(items) > p.limit else "",
        }
    air = p.kind == "air"
    table = "observation" if air else "decision_log"
    extra = (
        "o.contact_id AS contact_id,o.reason,o.feedback,NULL AS job_id,'群内观察' AS topic"
        if air
        else "k.contact_id,k.topic,j.origin,o.job_id,o.reason_code AS reason"
    )
    src = (
        ""
        if air
        else " JOIN candidate k ON k.world_id=o.world_id AND k.job_id=o.job_id JOIN job j ON j.world_id=o.world_id AND j.id=o.job_id"
    )
    contact = "o.contact_id" if air else "k.contact_id"
    terms = ["o.world_id=?", "t.hidden=0"]
    args = [w]
    if p.contact:
        terms.append("t.id=?")
        args.append(p.contact)
    if p.q:
        terms.append("(instr(t.name,?) OR instr(json_extract(t.profile,'$.label'),?))")
        args.extend([p.q, p.q])
    if p.after:
        item = need(
            c,
            f"SELECT at,rowid AS seq FROM {table} WHERE world_id=? AND id=?",
            (w, p.after),
        )
        args.extend([item["at"], item["seq"]])
        terms.append("(o.at,o.rowid)<(?,?)")
    items = rows(
        c,
        f"""SELECT o.id,o.at,{extra},t.name,t.profile,t.person_id FROM {table} o {src}
           JOIN {SUPPORTED_CONTACTS} t ON t.world_id=o.world_id AND t.id={contact} WHERE {" AND ".join(terms)}
           ORDER BY o.at DESC,o.rowid DESC LIMIT ?""",
        [*args, p.limit + 1],
    )
    return {
        "items": [_label(i) for i in items[: p.limit]],
        "next": items[p.limit - 1]["id"] if len(items) > p.limit else "",
    }


def pending_count(c: DB, w: str) -> int:
    """Count visible arrangements using the same scope as the unfiltered queue.

    Args:
        c: Queue snapshot, including any just-applied edit.
        w: Active character world.

    Returns:
        Number of pending arrangements for the navigation badge.
    """
    return value(
        c,
        f"""SELECT count(*) FROM job j JOIN candidate k ON k.world_id=j.world_id AND k.job_id=j.id
            JOIN {SUPPORTED_CONTACTS} t ON t.world_id=k.world_id AND t.id=k.contact_id
            WHERE j.world_id=? AND t.hidden=0 AND j.state IN ('waiting','ready','running','prepared')""",
        (w,),
    )


def today(c: DB, w: str, now: int) -> Row:
    """Fetch only the small projections used on first paint."""
    s, cfg = settings(c, w)
    dispatch = bindings.delivery_states(c, w, now=now).get(w, {})
    start, end = day_bounds(now, cfg.timezone)
    activities = life.timeline(c, w, start, end, limit=18)["items"]
    current = next(
        (
            r
            for r in activities
            if r["start"] <= now < r["end"] and r["status"] not in ("cancelled", "blocked")
        ),
        None,
    )
    if not current:
        hit = one(
            c,
            "SELECT * FROM life_event WHERE world_id=? AND status='ongoing' ORDER BY starts_at DESC LIMIT 1",
            (w,),
        )
        current = life.event_data(hit) if hit else None
    up = jobs(c, w, ListQuery(limit=1))["items"]
    candidate = job(c, w, up[0]["id"], now) if up else None
    active_asset = (
        one(
            c,
            """SELECT id,title,revision FROM asset WHERE world_id=? AND event_id=?
          AND visibility='public' AND contact_id IS NULL ORDER BY created_at DESC LIMIT 1""",
            (w, current["id"]),
        )
        if current
        else None
    )
    recent = []
    seen = set()
    for record in decisions(c, w, ListQuery(limit=10))["items"]:
        if record["job_id"] not in seen:
            seen.add(record["job_id"])
            recent.append(record)
            if len(recent) == 4:
                break
    recent.extend(decisions(c, w, ListQuery(limit=3, kind="air"))["items"])
    recent.extend(
        x
        for x in decisions(c, w, ListQuery(limit=3, kind="intent"))["items"]
        if not x.get("job_id")
    )
    recent.sort(key=lambda x: x["at"], reverse=True)
    return {
        "timezone": cfg.timezone,
        "now": now,
        "local": local_context.snapshot(now, cfg, compact=True),
        "wake": cfg.wake,
        "sleep": cfg.sleep,
        "contacts": people.list_people(c, w, kind="target", limit=4)["items"],
        "counts": one(
            c,
            f"""SELECT count(*) FILTER(WHERE a.kind='private') AS users,
            count(*) FILTER(WHERE a.kind='group') AS groups,
            count(*) FILTER(WHERE t.last_in BETWEEN ? AND ?) AS today
            FROM {SUPPORTED_CONTACTS} t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
            WHERE t.world_id=? AND t.hidden=0 AND (a.kind='private' OR t.person_id IS NULL)""",
            (start, now, w),
        ),
        "delivery": bool(dispatch.get("delivery")),
        "pause": dispatch.get("pause_until", s["pause_until"]),
        "global_pause": value(c, "SELECT paused_until FROM control"),
        "revision": s["revision"],
        "state": life.state(c, w, now),
        "project": one(
            c,
            """SELECT id,title,goal,state,json_extract(detail,'$.progress') AS progress,
                      json_extract(detail,'$.next') AS follow FROM project
                      WHERE world_id=? AND state='active' ORDER BY updated_at DESC LIMIT 1""",
            (w,),
        ),
        "planning": {
            "explicit": "planner" in cfg.features,
            "next": value(
                c, "SELECT next_at FROM cycle WHERE world_id=? AND kind='plan'", (w,)
            ),
            "latest": one(
                c,
                "SELECT state,reason,updated_at FROM background_task WHERE world_id=? AND kind='plan' ORDER BY created_at DESC LIMIT 1",
                (w,),
            ),
        },
        "current": current,
        "study": lexicon.summary(c, w, cfg, now),
        "art": active_asset,
        "next": candidate,
        "activities": activities,
        "decisions": recent[:4],
        "pending": pending_count(c, w),
        "promises": value(
            c,
            f"""SELECT count(*) FROM commitment k JOIN {SUPPORTED_CONTACTS} t
            ON k.world_id=t.world_id AND k.contact_id=t.id WHERE k.world_id=? AND k.state IN ('active','proposed')""",
            (w,),
        ),
        "people": value(
            c,
            f"SELECT count(*) FROM {SUPPORTED_CONTACTS} WHERE world_id=? AND hidden=0",
            (w,),
        ),
    }


COLLECTIONS = {
    "projects": ("project", "title", "updated_at", "state"),
    "notes": ("life_note", "title", "at", "kind"),
    "books": ("book", "title", "priority", ""),
    "phrases": ("phrase", "term", "at", "state"),
    "works": ("asset", "title", "created_at", "visibility"),
    "moments": ("draft", "body", "created_at", "state"),
    "tasks": ("background_task", "kind", "created_at", "state"),
    "suggestions": ("proposal", "kind", "created_at", "kind"),
    "events": ("life_event", "milestone", "starts_at", "status"),
}


def library(c: DB, w: str, op: str, p: ListQuery) -> Row:
    """Use whitelisted sort keys and bounded keyset pagination on all content tabs."""
    table, col, sort, status = COLLECTIONS[op]
    terms = ["world_id=?"]
    args = [w]
    if p.id:
        terms.append("id=?")
        args.append(p.id)
    if p.q and op == "phrases":
        terms.append("instr(lower(term||char(10)||meaning||char(10)||example),lower(?))")
        args.append(p.q)
    elif p.q:
        terms.append(f"instr(lower({col}),lower(?))")
        args.append(p.q)
    now = clock()
    if op == "phrases" and p.status:
        if p.status == "expired":
            terms.append("expires_at<=?")
            args.append(now)
        else:
            terms.append("(expires_at IS NULL OR expires_at>?)")
            args.append(now)
            if p.status == "active":
                terms.append("state IN ('understand','use')")
            elif p.status == "disabled":
                terms.append("state IN ('disabled','frozen')")
            else:
                terms.append("state=?")
                args.append(p.status)
    elif status and p.status:
        terms.append(f"{status}=?")
        args.append(p.status)
    if op in ("phrases", "books") and p.group:
        terms.append("audience_id=?")
        args.append(p.group)
    if op in ("phrases", "books"):
        terms.append(f"""NOT EXISTS(SELECT 1 FROM audience_endpoint d
            WHERE d.world_id={table}.world_id AND d.audience_id={table}.audience_id AND d.platform='webchat')""")
    if op in ("works", "suggestions"):
        terms.append(f"""(contact_id IS NULL OR EXISTS(SELECT 1 FROM {SUPPORTED_CONTACTS} t
            WHERE t.world_id={table}.world_id AND t.id={table}.contact_id AND t.hidden=0))""")
    if op == "suggestions" and p.contact:
        terms.append("contact_id=?")
        args.append(p.contact)
    if op == "works":
        terms.append("visibility!='removed'")
        if p.favorite:
            terms.append("json_extract(detail,'$.favorite')=1")
    if op == "moments":
        terms.append("removed_at IS NULL")
        if p.favorite:
            terms.append("favorite=1")
    if op == "phrases" and p.kind:
        terms.append("kind=?")
        args.append(p.kind)
    if p.after:
        last = need(
            c, f"SELECT {sort} AS at FROM {table} WHERE world_id=? AND id=?", (w, p.after)
        )
        terms.append(f"({sort},id)<(?,?)")
        args.extend([last["at"], p.after])
    data = rows(
        c,
        f"SELECT * FROM {table} WHERE {' AND '.join(terms)} ORDER BY {sort} DESC,id DESC LIMIT ?",
        [*args, p.limit + 1],
    )
    items = []
    for r in data[: p.limit]:
        r.pop("world_id")
        if op == "moments":
            r.pop("removed_at")
        if op == "events":
            r = life.event_data(r)
        if op in ("projects", "notes", "books", "works"):
            d = unpack(r.pop("rules" if op == "books" else "detail"))
            r.update({k: v for k, v in d.items() if k != "scene"})
        if op == "works":
            r.pop("hash")
            if r["contact_id"]:
                try:
                    access(c, w, r["contact_id"], clock()).require("reference")
                except Problem:
                    continue
        if op == "suggestions":
            r["body"] = unpack(r["body"])
            r["body"].pop("project_idea", None)
            r["body"].pop("_sources", None)
            r["label"] = people.display(access(c, w, r["contact_id"], clock()).contact)
        if op == "tasks":
            r.pop("payload")
            r["result"] = unpack(r["result"])
        for k, new in (
            ("audience_id", "audience"),
            ("expires_at", "expires"),
            ("event_id", "event"),
            ("contact_id", "contact"),
            ("asset_id", "asset"),
        ):
            if k in r:
                r[new] = r.pop(k)
                if r[new] is None and new != "expires":
                    r[new] = ""
        for k in ("enabled", "favorite"):
            if k in r:
                r[k] = bool(r[k])
        items.append(r)
    if op == "moments":
        media.attach_moment_images(c, w, items)
    if op in ("phrases", "books"):
        ids = list({i["audience"] for i in items if i.get("audience")})
        if ids:
            placeholders = ",".join("?" for _ in ids)
            labels = {
                x["audience_id"]: (people.display(x), x["id"])
                for x in rows(
                    c,
                    f"""SELECT t.*,p.account_id,a.group_id
                FROM {SUPPORTED_CONTACTS} t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
                LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
                WHERE t.world_id=? AND t.audience_id IN ({placeholders}) AND t.hidden=0
                AND (a.kind='private' OR t.person_id IS NULL)""",
                    (w, *ids),
                )
            }
            for i in items:
                if i.get("audience"):
                    name, contact = labels.get(i["audience"], ("不可用的会话", ""))
                    i["scope_name"] = name
                    if op == "phrases":
                        i["scope_contact"] = contact
    result = {
        "items": items,
        "next": data[p.limit - 1]["id"] if len(data) > p.limit else "",
    }
    if op == "phrases":
        lexicon.annotate(c, w, items)
        result["summary"] = lexicon.summary(c, w, settings(c, w)[1], now)
    return result
