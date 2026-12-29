"""Select meaningful contact opportunities for each eligible conversation."""

from __future__ import annotations

from datetime import datetime

from ..domain.core import (
    Problem,
    Row,
    digest,
    mentions_topic,
    normalize,
    pack,
    unpack,
    zone,
)
from ..domain.decisions import (
    Decision,
    assess,
    engagement,
    forbidden,
    intensity,
    interest,
    job_row,
    prior_progress,
    proactive_enabled,
    subjects,
)
from ..domain.policy import ENABLED_CONTACTS, access, settings
from ..storage.database import DB, one, rows, value
from . import life, outreach, platforms

_PENDING_CONTACTS = """SELECT k.contact_id FROM job j
    JOIN candidate k ON j.world_id=k.world_id AND j.id=k.job_id
    WHERE j.world_id=? AND j.origin='life'
    AND j.state IN ('ready','running','waiting','prepared') AND k.kind!='group_reply'
    AND k.reason NOT IN ('next_chat','manual_review') AND j.expires_at>?"""


def willing(c: DB, w: str, now: int) -> list[str]:
    """Bound the shortlist to existing, purpose-specific permissions, never all accounts."""
    recipients = rows(
        c,
        f"""SELECT t.id,t.last_out,pa.weight FROM {ENABLED_CONTACTS} t
      JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
      JOIN conversation_layers cl ON cl.world_id=t.world_id AND cl.audience_id=t.audience_id
           JOIN primary_access pa ON pa.world_id=t.world_id AND pa.contact_id=t.id
      WHERE t.world_id=? AND t.hidden=0 AND a.kind='private' AND t.generation>0 AND pa.weight>0
      AND (pa.is_primary=0 OR pa.proactive=1)
      ORDER BY cl.delivery DESC,pa.weight DESC,t.last_out,t.id LIMIT 128""",
        (w,),
    )
    enabled = []
    for item in recipients:
        try:
            ctx = access(c, w, item["id"], now)
        except Problem:
            continue
        if any(proactive_enabled(ctx, kind) for kind in ("daily", "interest", "reconnect")):
            enabled.append(item)
        if len(enabled) == 32:
            break
    recipients = enabled
    groups = rows(
        c,
        f"""SELECT t.id FROM {ENABLED_CONTACTS} t
        JOIN conversation_layers cl ON cl.world_id=t.world_id AND cl.audience_id=t.audience_id
         WHERE t.world_id=? AND t.person_id IS NULL AND t.hidden=0 AND t.generation>0
         ORDER BY cl.delivery DESC,t.last_out,t.id LIMIT 128""",
        (w,),
    )
    group_ids = []
    for t in groups:
        if access(c, w, t["id"], now).allows("group_open"):
            group_ids.append(t["id"])
        if len(group_ids) == 12:
            break
    return [i["id"] for i in recipients] + group_ids


def eligible_plan(c: DB, w: str, now: int) -> bool:
    """Combine the role's planning feature with the installation-wide switch."""
    _, cfg = settings(c, w)
    enabled = value(
        c,
        "SELECT json_extract(settings,'$.auto_plan') FROM install_preferences ORDER BY revision DESC LIMIT 1",
    )
    return "planner" in cfg.features and enabled != 0 and platforms.enabled(c, w)


def _choose(
    c: DB,
    event: Row,
    now: int,
    *,
    upcoming: bool = False,
    recipients: list[str] | None = None,
) -> tuple[str, str, str | None, list[str]]:
    w, eid = event["world_id"], event["event_id"]
    if not event["delivery"]:
        return "drop", "delivery_off", None, []
    if event["expires_at"] <= now:
        return "drop", "expired", None, []
    if (
        event["event_version"] != event["revision"]
        or event["status"] not in (("planned", "ongoing") if upcoming else ("finished",))
        or event["visibility"] == "private"
    ):
        return "drop", "content_changed", None, []
    details = unpack(event["detail"])
    topic = details.get("topic") or event["milestone"]
    importance = details.get("importance", 50)
    if not details.get("share") or importance < 30:
        return "drop", "no_increment", None, []
    if value(
        c,
        """SELECT 1 FROM candidate k JOIN job j ON j.world_id=k.world_id AND j.id=k.job_id
           WHERE k.world_id=? AND k.event_id=? AND j.origin='life'
           AND k.kind!='group_reply' LIMIT 1""",
        (w, eid),
    ):
        return "drop", "already_planned", None, []
    haystack = subjects(c, w, event, topic)
    mood = life.state(c, w, now)
    starts_at = max(now, event["ends_at"]) if upcoming else now
    ranked = []
    reason = "no_audience"
    related_pending = False
    # The periodic scan already removes busy contacts. Completion notices may
    # arrive together after a restart, so recheck between each selection.
    pending = (
        {item["contact_id"] for item in rows(c, _PENDING_CONTACTS, (w, now))}
        if recipients is None
        else set()
    )
    for ident in willing(c, w, now) if recipients is None else recipients:
        try:
            ctx = access(c, w, ident, now)
        except Problem:
            continue
        if not ctx.settings["delivery"]:
            continue
        t = ctx.contact
        group = t["kind"] == "group"
        if group and event["visibility"] != "public":
            continue
        if (
            not ctx.allows("record")
            or not ctx.allows("reference")
            or (not group and not ctx.allows("private"))
        ):
            continue
        if forbidden(c, ctx, haystack + " " + event["facts"]) or any(
            rule.topics and not any(mentions_topic(haystack, x) for x in rule.topics)
            for rule in ctx.windows
        ):
            continue
        if value(
            c,
            f"""SELECT 1 FROM candidate k WHERE world_id=? AND event_id=? AND contact_id=?
                AND {outreach.RESERVED} LIMIT 1""",
            (w, eid, ident),
        ):
            reason = "already_planned"
            continue
        if value(
            c,
            "SELECT 1 FROM audience_progress WHERE world_id=? AND audience_id=? AND event_id=?",
            (w, t["audience_id"], eid),
        ):
            reason = "already_mentioned"
            continue
        experience, matches = interest(c, ctx, event["project_id"], haystack)
        if experience == "declined":
            reason = "declined"
            continue
        if value(
            c,
            """SELECT 1 FROM candidate k JOIN job j ON j.world_id=k.world_id AND j.id=k.job_id
                LEFT JOIN life_event e ON e.world_id=k.world_id AND e.id=k.event_id
                WHERE k.world_id=? AND k.contact_id=? AND k.created_at>=?
                AND j.expires_at>? AND j.state IN ('ready','running','waiting','prepared')
                AND (e.project_id=? OR k.topic=?) LIMIT 1""",
            (w, ident, now - 86400, now, event["project_id"], topic),
        ):
            related_pending = True
            continue
        if ident in pending:
            reason = "competing"
            continue
        evidence = []
        prior = prior_progress(c, ctx, event)
        if prior:
            if (
                prior["activity"] == event["milestone"]
                and prior["result"] == event["facts"]
            ):
                reason = "no_increment"
                continue
            evidence.append("same_project")
        if matches:
            evidence.append("mutual_interest")
        if experience:
            evidence.append("involved")
        last = one(
            c,
            """SELECT at,responded_at FROM submission WHERE world_id=? AND contact_id=?
             AND kind IN ('daily','interest','reconnect','group_open') ORDER BY at DESC LIMIT 1""",
            (w, ident),
        )
        if (
            ctx.allows("relation")
            and last
            and last["responded_at"]
            and now - last["at"] < 14 * 86400
        ):
            evidence.append("welcomed")
        pacing = intensity(c, ctx)
        if not pacing.weight:
            reason = "initiative_off"
            continue
        level = ctx.rules.initiative_level
        penalty, _ = engagement(c, ctx, "group_open" if group else "daily", now)
        if group:
            if (
                "mutual_interest" not in evidence
                or importance < {"quiet": 75, "natural": 55, "active": 40}[level]
            ):
                continue
            kind = "group_open"
        else:
            stage = pacing.stage
            if stage.get("contact") == "never":
                continue
            if stage.get("topics") and not any(
                mentions_topic(haystack, x) for x in stage["topics"]
            ):
                continue
            continuation = bool(experience or prior)
            shared = continuation or matches
            purposes = [
                key
                for key in ("reconnect", "interest", "daily")
                if proactive_enabled(ctx, key)
            ]
            if t["last_in"] < now - 14 * 86400:
                if not continuation or "reconnect" not in purposes:
                    reason = "weak_match"
                    continue
                kind = "reconnect"
            elif (
                (pacing.stranger or pacing.unfamiliar)
                and continuation
                and "reconnect" in purposes
                and (
                    ctx.local.get("reconnect", {}).get("effect") == "allow"
                    or ctx.config.rules.contacts.get("reconnect") is True
                )
            ):
                kind = "reconnect"
            elif shared and "interest" in purposes:
                kind = "interest"
            elif continuation and "reconnect" in purposes:
                kind = "reconnect"
            elif "daily" in purposes:
                kind = "daily"
            else:
                continue
            restriction = pacing.private_gate(
                ctx,
                kind,
                role=experience,
                prior=bool(prior),
                importance=importance,
                vocabulary=haystack,
            )
            if restriction:
                reason = restriction.code
                continue
            if pacing.has_history:
                evidence.append("shared_history")
            # A familiar recipient can welcome a smaller everyday update. Frequency remains bounded by the relationship and the configured policy.
            threshold = (
                max(35, 55 - pacing.preference)
                if ctx.primary_proactive
                else max(50, 70 - pacing.preference)
            )
            threshold = max(
                30,
                min(
                    95,
                    threshold
                    + {"quiet": 15, "natural": 0, "active": -12}[level]
                    + penalty // 2,
                ),
            )
            if not shared and not (
                importance >= threshold
                and t["last_in"] >= now - 7 * 86400
                or evidence
                and importance >= max(40, threshold - 20)
            ):
                reason = "weak_match"
                continue
            if stage.get("contact") == "shared" and not shared:
                continue
        if not ctx.allows(kind) or kind not in ctx.rules.types:
            continue
        proposal = {
            "world_id": w,
            "audience_id": t["audience_id"],
            "contact_id": ident,
            "id": "",
            "origin": "life",
            "state": "ready",
            "reason": "new_progress",
            "binding_state": "active",
            "epoch": event["epoch"],
            "current_epoch": event["epoch"],
            "phase": None,
            "topic": topic,
            "kind": kind,
            "event_id": eid,
            "commitment_id": None,
            "asset_id": None,
            "details": pack({"needs_image": details.get("image", False)}),
            "expires_at": event["expires_at"],
            "starts_at": starts_at,
        }
        gate = assess(c, proposal, now)
        if gate.action in ("stop", "expire") or gate.code in (
            "permission",
            "topic",
            "login",
            "paused",
            "awaiting_consent",
            "silence",
        ):
            reason = gate.code
            continue
        score = (
            importance
            + 35 * bool(experience)
            + 26 * ("mutual_interest" in evidence)
            + 18 * bool(prior)
            + 10 * ("welcomed" in evidence)
        )
        score += 5 * ("shared_history" in evidence)
        score -= penalty
        score += {"quiet": -10, "natural": 0, "active": 10}[level]
        score += (
            max(0, pacing.preference)
            if kind == "reconnect"
            and not pacing.primary
            and (
                ctx.local.get(kind, {}).get("effect") == "allow"
                or ctx.config.rules.contacts.get(kind) is True
            )
            else pacing.preference
        )
        if not evidence:
            evidence.append(
                "primary_preference" if ctx.primary_proactive else "configured_contact"
            )
        if (
            ctx.primary
            and ctx.initiative_weight > 100
            and "primary_preference" not in evidence
        ):
            evidence.append("primary_preference")
        if pacing.weight > ctx.initiative_weight:
            evidence.append("familiarity")
        if last and not last["responded_at"] and now - last["at"] < 3 * 86400:
            score -= 24
        if gate.code in (
            "busy",
            "quiet",
            "window",
            "recent",
            "rest",
            "daily_cap",
            "cooldown",
            "account_cap",
        ):
            score -= 12
        score -= round(max(0, now - event["created_at"]) / 3600)
        if score < {"quiet": 55, "natural": 35, "active": 25}[level]:
            reason = "weak_match"
            continue
        if (
            gate.code == "no_response"
            or gate.next_at >= event["expires_at"]
            or (not upcoming and mood["social"] < 32 and not mood["resting"])
        ):
            gate = Decision("next_chat", event["expires_at"], "next_chat")
            score -= 25
        ranked.append((score, -t["last_out"], ident, kind, gate, evidence))
    if not ranked:
        if related_pending:
            return "next_chat", "similar_pending", None, []
        return "drop", reason, None, []
    score, _, ident, kind, gate, evidence = max(ranked, key=lambda x: x[:3])
    picture = value(
        c,
        """SELECT id FROM asset WHERE world_id=? AND event_id=? AND
          ((visibility='public' AND contact_id IS NULL AND NOT coalesce(json_extract(detail,'$.restricted'),0)) OR (visibility='contact' AND contact_id=?))
          ORDER BY (visibility='contact') DESC,created_at DESC LIMIT 1""",
        (w, eid, ident),
    )
    plan = outreach.Plan(
        contact=ident,
        kind=kind,
        topic=topic,
        start=starts_at,
        end=event["expires_at"],
        event=eid,
        needs_image=details.get("image", False),
        asset=picture or "",
    )
    jid = outreach.create_job(
        c,
        w,
        plan,
        now,
        origin="life",
        source=eid,
        reason="new_progress",
        priority=max(0, min(9, score // 16)),
    )
    decision = assess(c, job_row(c, w, jid), now)
    if gate.action == "next_chat":
        decision = gate
    if not decision.allowed:
        outreach.transition(c, job_row(c, w, jid), decision, now)
    return (
        (
            "offer"
            if decision.allowed
            else "drop"
            if decision.action in ("stop", "expire")
            else decision.action
        ),
        decision.code,
        jid,
        evidence,
    )


def consider(c: DB, now: int) -> list[tuple[str, str, str]]:
    """Turn each pending intention into an explanation and zero or one new task.

    Args:
        c: Scheduler transaction.
        now: Current UTC epoch seconds.

    Returns:
        Action, decision code and primary selection criterion for each evaluation.
    """
    results = []
    pending = rows(
        c,
        """SELECT i.*,e.status,e.project_id,e.detail,e.visibility,e.milestone,e.revision,e.facts,e.ends_at,h.epoch,s.world_id IS NOT NULL AS delivery
         FROM share_intent i JOIN life_event e ON i.world_id=e.world_id AND i.event_id=e.id
         JOIN binding_head h ON i.world_id=h.world_id AND h.state='active'
         LEFT JOIN dispatch_enabled s ON i.world_id=s.world_id
         WHERE EXISTS(SELECT 1 FROM platform_enabled x WHERE x.world_id=i.world_id) AND i.next_at IS NOT NULL AND i.next_at<=?
         ORDER BY i.next_at,json_extract(e.detail,'$.importance') DESC,i.created_at DESC LIMIT 4""",
        (now,),
    )
    # After a short outage prefer a single significant update over a backlog.
    for intent in sorted(
        pending,
        key=lambda x: (-unpack(x["detail"]).get("importance", 50), -x["created_at"]),
    ):
        decision, reason, jid, evidence = _choose(c, intent, now)
        c.execute(
            """UPDATE share_intent SET next_at=NULL,decision=?,reason=?,job_id=?,evidence=?
          WHERE world_id=? AND event_id=? AND event_version=?""",
            (
                decision,
                reason,
                jid,
                pack(evidence),
                intent["world_id"],
                intent["event_id"],
                intent["event_version"],
            ),
        )
        results.append((decision, reason, evidence[0] if evidence else "none"))
    return results


def nominate(c: DB, w: str, now: int) -> list[tuple[str, str, str]]:
    """Consider each eligible conversation independently in the same cycle."""
    _, cfg = settings(c, w)
    if not value(c, "SELECT 1 FROM dispatch_enabled WHERE world_id=?", (w,)):
        return []
    epoch = value(
        c,
        "SELECT epoch FROM binding_head h WHERE world_id=? AND state='active' AND EXISTS(SELECT 1 FROM platform_enabled x WHERE x.world_id=h.world_id)",
        (w,),
    )
    if not epoch:
        return []
    recipients = willing(c, w, now)
    if not recipients:
        return [("drop", "no_audience", "none")]
    groups = {
        r["id"]
        for r in rows(
            c, "SELECT id FROM contact WHERE world_id=? AND person_id IS NULL", (w,)
        )
    }
    pending = {r["contact_id"] for r in rows(c, _PENDING_CONTACTS, (w, now))}
    results = []
    for group in (False, True):
        eligible = [
            ident
            for ident in recipients
            if ident not in pending and (ident in groups) == group
        ]
        if eligible:
            results.extend(_nominate(c, w, now, epoch, cfg.timezone, eligible, group))
    return results


def _nominate(
    c: DB, w: str, now: int, epoch: int, timezone: str, recipients: list[str], group: bool
) -> list[tuple[str, str, str]]:
    """Rank meaningful shares across eligible recipients and fill remaining conversations."""
    # Prefer near-term, concrete events. A previously prepared, cancelled or
    # delivered event cannot be nominated again by this periodic scan.
    events = rows(
        c,
        """SELECT e.* FROM life_event e
           WHERE e.world_id=? AND (e.visibility='public' OR (NOT ? AND e.visibility='character'))
           AND e.status IN ('finished','ongoing','planned')
           AND e.ends_at BETWEEN ? AND ? AND json_extract(e.detail,'$.share')=1
           AND json_extract(e.detail,'$.importance')>=30
           AND NOT EXISTS(SELECT 1 FROM candidate k
               WHERE k.world_id=e.world_id AND k.event_id=e.id)
           AND NOT EXISTS(SELECT 1 FROM share_intent i WHERE i.world_id=e.world_id
               AND i.event_id=e.id AND i.reason IN ('delivery_off','binding_changed','platform_off'))
           ORDER BY json_extract(e.detail,'$.importance') DESC,
               abs(e.ends_at-?),e.id LIMIT 6""",
        (w, group, now - 12 * 3600, now + 12 * 3600, now),
    )
    results = []
    for event in events:
        upcoming = event["status"] != "finished"
        lifetime = (12 if unpack(event["detail"]).get("importance", 0) < 55 else 24) * 3600
        source = {
            **event,
            "event_id": event["id"],
            "event_version": event["revision"],
            "delivery": True,
            "epoch": epoch,
            "created_at": now if upcoming else event["ends_at"],
            "expires_at": event["ends_at"] + lifetime,
        }
        decision, reason, jid, evidence = _choose(
            c, source, now, upcoming=upcoming, recipients=recipients
        )
        c.execute(
            """INSERT INTO share_intent(world_id,event_id,event_version,created_at,expires_at,next_at,
                 decision,reason,job_id,evidence) VALUES(?,?,?,?,?,NULL,?,?,?,?)
               ON CONFLICT(world_id,event_id,event_version) DO UPDATE SET
                 decision=excluded.decision,reason=excluded.reason,job_id=excluded.job_id,
                 evidence=excluded.evidence,next_at=NULL
               WHERE share_intent.job_id IS NULL""",
            (
                w,
                source["event_id"],
                source["event_version"],
                source["created_at"],
                source["expires_at"],
                decision,
                reason,
                jid,
                pack(evidence),
            ),
        )
        results.append((decision, reason, evidence[0] if evidence else "none"))
        if jid:
            chosen = value(
                c,
                "SELECT contact_id FROM candidate WHERE world_id=? AND job_id=?",
                (w, jid),
            )
            recipients = [ident for ident in recipients if ident != chosen]
            if not recipients:
                return results

    # A continuing relationship can start a fresh conversation even between
    # life milestones. Use explicitly known topics, never invented shared history.
    today = datetime.fromtimestamp(now, zone(timezone)).date().isoformat()
    for ident in recipients:
        try:
            ctx = access(c, w, ident, now)
        except Problem:
            continue
        if not ctx.settings["delivery"]:
            continue
        t = ctx.contact
        group = t["kind"] == "group"
        kind = "group_open" if group else "daily"
        if (
            not (
                ctx.allows(kind) and kind in ctx.rules.types
                if group
                else proactive_enabled(ctx, kind)
            )
            or not ctx.allows("reference")
            or not ctx.allows("record")
        ):
            continue
        pacing = intensity(c, ctx)
        penalty, next_contact = engagement(c, ctx, kind, now)
        if (
            not pacing.weight
            or pacing.weight <= penalty + 40
            or (not group and next_contact > now)
            or ctx.rules.initiative_level == "quiet"
            or (not group and (pacing.stranger or pacing.unfamiliar))
        ):
            continue
        if not group and (
            pacing.stage.get("contact") != "normal" or pacing.stage.get("topics")
        ):
            continue
        if group:
            minimum = 5 if ctx.rules.initiative_level == "active" else 10
            interval = max(minimum * 60, ctx.rules.recent * 60)
            interval += penalty * 30 + int(digest(w, ident, today)[:4], 16) % 120
        else:
            minimum = 25 if ctx.rules.initiative_level == "active" else 45
            interval = max(minimum * 60, ctx.rules.recent * 60, ctx.rules.interval * 30)
            interval += penalty * 120 + int(digest(w, ident, today)[:4], 16) % 600
        if not (now - 7 * 86400 <= t["last_in"] <= now):
            continue
        # Prepare a group opening while the group is still active; the actual
        # dispatch rechecks its latest activity, quiet hours and frequency limits.
        start = max(now, t["last_in"] + interval, next_contact)
        if (not group and start > now) or start > now + 4 * 3600:
            continue
        last = one(
            c,
            """SELECT at,responded_at FROM submission WHERE world_id=? AND contact_id=?
               AND kind IN ('daily','interest','reconnect','group_open') ORDER BY at DESC LIMIT 1""",
            (w, ident),
        )
        if last and not last["responded_at"] and t["last_in"] <= last["at"]:
            continue
        profile = unpack(t["profile"])
        previous_topic = value(
            c,
            """SELECT k.topic FROM submission s JOIN candidate k USING(world_id,job_id)
               WHERE s.world_id=? AND s.contact_id=? AND s.responded_at IS NOT NULL
                 AND s.at>=? AND s.at<=? AND k.kind IN ('daily','interest','reconnect','group_open')
               ORDER BY s.responded_at DESC LIMIT 1""",
            (w, ident, now - 7 * 86400, now - ctx.rules.topic_gap * 60),
        )
        topic_candidates = [
            *([previous_topic] if previous_topic else []),
            *profile.get("interest", []),
            *ctx.rules.topics,
        ]
        topic = next(
            (
                word.strip()[:100]
                for word in topic_candidates
                if word.strip()
                and not forbidden(c, ctx, word)
                and all(
                    not rule.topics
                    or any(mentions_topic(normalize(word), x) for x in rule.topics)
                    for rule in ctx.windows
                )
            ),
            "",
        )
        if not topic and any(rule.topics for rule in ctx.windows):
            continue
        topic = topic or ("群内自然话题" if group else "自然开启或延续话题")
        # Group opportunities may recur after the configured interval. A pending
        # job already suppresses another nomination for that same conversation.
        period = max(4 * 3600, ctx.rules.interval * 60)
        key = (
            digest("idle_contact", today, ident, now // period)
            if group
            else digest("idle_contact", today, ident)
        )
        if value(
            c,
            "SELECT 1 FROM job WHERE world_id=? AND audience_id=? AND dedup_key=?",
            (w, t["audience_id"], digest("life", key, kind)),
        ):
            continue
        plan = outreach.Plan(
            contact=ident, kind=kind, topic=topic, start=start, end=start + 4 * 3600
        )
        probe = {
            "world_id": w,
            "audience_id": t["audience_id"],
            "contact_id": ident,
            "id": "",
            "origin": "life",
            "state": "ready",
            "reason": "created",
            "binding_state": "active",
            "epoch": epoch,
            "current_epoch": epoch,
            "phase": None,
            "topic": topic,
            "kind": kind,
            "event_id": None,
            "commitment_id": None,
            "asset_id": None,
            "details": "{}",
            "expires_at": plan.end,
            "starts_at": start,
        }
        gate = assess(c, probe, now)
        if (
            gate.action in ("stop", "expire")
            or gate.code
            in ("permission", "awaiting_consent", "topic", "no_response", "silence")
            or gate.next_at >= plan.end
        ):
            continue
        jid = outreach.create_job(
            c,
            w,
            plan,
            now,
            origin="life",
            source=key,
            reason="idle_contact",
            priority=max(0, min(5, pacing.preference // 4)),
        )
        current = job_row(c, w, jid)
        decision = assess(c, current, now)
        if not decision.allowed:
            outreach.transition(c, current, decision, now)
        results.append(
            (
                "offer" if decision.allowed else decision.action,
                decision.code,
                "idle_contact",
            )
        )
    return results
