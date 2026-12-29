"""Durable scheduling and single-submission rights. Every function is a short SQL unit."""

from __future__ import annotations

from ..domain.core import Problem, Row, digest, normalize, uid, unpack
from ..domain.decisions import Decision, assess, job_row, prior_progress
from ..domain.policy import access, address
from ..services import bindings, drawing_quota, platforms
from ..services.outreach import (
    close_occurrence,
    interrupt_replies,
    log,
    stop_delivery,
    transition,
)
from ..services.people import relation
from ..storage.database import DB, changed, one, rows, value

# One worker owns each trace and consumes it only after a successful commit.
type Trace = list[tuple[str, str, str]]


def _transition(
    c: DB,
    j: Row,
    decision: Decision,
    now: int,
    trace: Trace | None,
) -> None:
    transition(c, j, decision, now)
    if trace is not None:
        trace.append((j["kind"], decision.action, decision.code))


def recover(c: DB, now: int) -> None:
    """Recover only unsubmitted independent jobs. Old transient rights cannot survive restart."""
    for item in rows(c, "SELECT world_id,job_id FROM outbox WHERE phase='intent'"):
        finish(c, item["world_id"], item["job_id"], "unknown", now)
    for item in rows(
        c,
        "SELECT world_id FROM world_settings WHERE world_id NOT IN (SELECT world_id FROM dispatch_enabled)",
    ):
        stop_delivery(c, item["world_id"], now)
    c.execute("""UPDATE job SET state='reconfirm',worker_id=NULL,lease_until=NULL,revision=revision+1
      WHERE origin='yunjian' AND state IN ('ready','waiting','running','prepared')""")
    c.execute("""UPDATE candidate SET reason='reconfirm' WHERE EXISTS
        (SELECT 1 FROM job j WHERE j.world_id=candidate.world_id AND j.id=candidate.job_id AND j.state='reconfirm')""")
    interrupt_replies(c, now)
    c.execute(
        """UPDATE job SET state='ready',next_at=min(?,expires_at-1),worker_id=NULL,lease_until=NULL,revision=revision+1
      WHERE origin<>'yunjian' AND state='running' AND NOT EXISTS
      (SELECT 1 FROM outbox o WHERE o.world_id=job.world_id AND o.job_id=job.id)""",
        (now,),
    )
    c.execute(
        "UPDATE background_task SET state='unknown',payload='{}',reason='reload',revision=revision+1 WHERE state='running'"
    )
    with drawing_quota.release_cancelled(c):
        c.execute(
            """UPDATE background_task SET state='cancelled',reason='binding_changed',payload='{}',
            updated_at=?,revision=revision+1 WHERE state='ready' AND NOT EXISTS
            (SELECT 1 FROM binding_head h WHERE h.world_id=background_task.world_id AND h.epoch=background_task.epoch)""",
            (now,),
        )
    c.execute(
        "UPDATE draft SET state='unknown',revision=revision+1 WHERE state='publishing'"
    )
    # A schema upgrade can close instances for the first time. Reconcile their
    # outstanding work before a new selection can make any of it eligible.
    for item in rows(c, "SELECT world_id FROM world_settings"):
        platforms.retire(c, item["world_id"], now)
    c.execute("""INSERT INTO daily_usage SELECT world_id,local_day,category,module,model,count(*),0,0,0,0,count(*)
         FROM usage_request WHERE state='reserved' AND local_day IS NOT NULL
         GROUP BY world_id,local_day,category,module,model
         ON CONFLICT(world_id,day,category,module,model)
         DO UPDATE SET requests=requests+excluded.requests,missing=missing+excluded.missing""")
    c.execute(
        "UPDATE usage_request SET state='unknown',error='interrupted' WHERE state='reserved'"
    )
    c.execute("DELETE FROM inbox_seen WHERE at<?", (now - 7 * 86400,))


def due(c: DB, now: int) -> list[tuple[str, str]]:
    """Select bounded, bound candidates. Authorization is recomputed under the claim lock."""
    c.execute(
        """UPDATE job SET state=CASE WHEN origin='yunjian' THEN 'reconfirm' ELSE 'ready' END,
       worker_id=NULL,lease_until=NULL,revision=revision+1 WHERE state='running' AND lease_until<=?
       AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=job.world_id AND o.job_id=job.id)""",
        (now,),
    )
    items = rows(
        c,
        """SELECT j.world_id,j.id,k.priority,j.expires_at FROM job j INDEXED BY next_jobs
        JOIN candidate k ON k.world_id=j.world_id AND k.job_id=j.id
        JOIN job_binding b ON j.world_id=b.world_id AND j.id=b.job_id
        JOIN binding_head h ON b.world_id=h.world_id AND h.epoch=b.epoch
        JOIN enabled_audience d ON d.world_id=j.world_id AND d.audience_id=j.audience_id
        WHERE j.state IN ('ready','waiting') AND j.next_at<=? AND h.state='active'
        AND d.platform IS NOT 'webchat'
        AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=j.world_id AND o.job_id=j.id)
        ORDER BY j.next_at,j.world_id,j.id LIMIT 64""",
        (now,),
    )
    items.sort(key=lambda x: (-x["priority"], x["expires_at"]))
    return [(i["world_id"], i["id"]) for i in items[:32]]


def job_route(c: DB, j: Row) -> str | None:
    """Resolve a live route, keeping replies in the originating group session.

    Args:
        c: Current database transaction.
        j: Job with candidate details and its binding epoch.

    Returns:
        The exact origin for a reply, or the most recent route for other jobs.
        A removed origin has no fallback.
    """
    pin = unpack(j["details"]).get("route_key") if j["kind"] == "group_reply" else None
    # seen_at has second precision. Multiple isolated members may have spoken
    # in that second, so the first route need not be the one that called us.
    for (umo,) in c.execute(
        """SELECT umo FROM route WHERE world_id=? AND audience_id=? AND epoch=?
           ORDER BY seen_at DESC,umo""",
        (j["world_id"], j["audience_id"], j["epoch"]),
    ):
        if not pin or digest(umo) == pin:
            return umo
    return None


def claim(
    c: DB,
    w: str,
    jid: str,
    now: int,
    *,
    guard: bool = False,
    preflight: Decision | None = None,
    revision: int | None = None,
    trace: Trace | None = None,
) -> Row | None:
    """Atomically check permission and reserve a lease before any generation."""
    j = job_row(c, w, jid)
    if revision is not None and j["revision"] != revision:
        return None
    if j["state"] not in ("ready", "waiting") or j["phase"] or j["next_at"] > now:
        return None
    if now + 1 >= j["expires_at"]:
        _transition(c, j, Decision("expired", action="expire"), now, trace)
        return None
    result = assess(c, j, now)
    if result.allowed and guard:
        result = Decision("paused", now + 60)
    elif result.allowed and preflight:
        result = preflight
    if not result.allowed:
        _transition(c, j, result, now, trace)
        return None
    umo = job_route(c, j)
    if not umo:
        _transition(c, j, Decision("binding_changed", action="stop"), now, trace)
        return None
    ctx = access(c, w, j["contact_id"], now)
    if value(
        c,
        """SELECT 1 FROM job WHERE world_id=? AND audience_id=? AND id<>?
               AND state IN ('running','prepared') LIMIT 1""",
        (w, j["audience_id"], jid),
    ):
        _transition(c, j, Decision("competing", now + 30), now, trace)
        return None
    if value(
        c,
        """SELECT 1 FROM job x JOIN candidate k ON x.world_id=k.world_id AND x.id=k.job_id
        JOIN job_binding b ON b.world_id=x.world_id AND b.job_id=x.id WHERE x.world_id=? AND x.audience_id=?
         AND x.state IN ('ready','waiting') AND b.epoch=? AND k.priority>? AND x.next_at<=? AND x.expires_at>? LIMIT 1""",
        (w, j["audience_id"], j["epoch"], j["priority"], now, now),
    ):
        _transition(c, j, Decision("competing", now + 10), now, trace)
        return None
    t = ctx.contact
    worker = uid()
    changed(
        c.execute(
            """UPDATE job SET state='running',worker_id=?,lease_until=?,revision=revision+1
       WHERE world_id=? AND id=? AND revision=? AND state IN ('ready','waiting') AND NOT EXISTS
       (SELECT 1 FROM outbox WHERE world_id=? AND job_id=?)""",
            (worker, now + 210, w, jid, j["revision"], w, jid),
        )
    )
    event = one(c, "SELECT * FROM life_event WHERE world_id=? AND id=?", (w, j["event_id"]))
    media = one(c, "SELECT * FROM asset WHERE world_id=? AND id=?", (w, j["asset_id"]))
    c.execute(
        """UPDATE candidate SET attempts=attempts+1,policy_version=?,generation=?,event_version=?,asset_version=?
        WHERE world_id=? AND job_id=?""",
        (
            ctx.version,
            t["generation"],
            event and event["revision"],
            media and media["revision"],
            w,
            jid,
        ),
    )
    log(c, w, jid, "eligible", now)
    current = job_row(c, w, jid)
    current.update(
        target=bindings.audience_target(c, w, j["audience_id"], j["epoch"]),
        umo=umo,
        group=t["group_id"] or "",
        ctx=ctx,
        event=event,
        asset=media,
        address=address(c, ctx),
        style=relation(c, t)["attitude"]
        if t["person_id"] and ctx.allows("relation") and ctx.allows("reference")
        else {},
    )
    if (
        event
        and j["origin"] == "life"
        and not j["commitment_id"]
        and j["kind"] in ("interest", "daily", "reconnect")
    ):
        current["prior"] = prior_progress(c, ctx, event)
    mention = unpack(j["details"]).get("mention")
    if mention:
        current["mention"] = access(c, w, mention, now).contact["account_id"]
    return current


def recheck(
    c: DB, leased: Row, now: int, *, guard: bool = False, intent: bool = False
) -> Decision:
    """Validate the lease owner and every mutable dependency, including selected route."""
    w = leased["world_id"]
    j = job_row(c, w, leased["id"])
    if (
        j["revision"] != leased["revision"] + int(intent)
        or leased["worker_id"] != j["worker_id"]
        or j["state"] != ("prepared" if intent else "running")
        or not j["lease_until"]
        or j["lease_until"] <= now
    ):
        return Decision("stale", action="stop")
    if guard:
        return Decision("paused", now + 60)
    if not value(
        c,
        "SELECT 1 FROM route WHERE world_id=? AND audience_id=? AND umo=? AND epoch=?",
        (w, j["audience_id"], leased["umo"], leased["epoch"]),
    ):
        return Decision("login", now + 120)
    try:
        target = bindings.audience_target(c, w, j["audience_id"], j["epoch"])
    except Problem:
        return Decision("binding_changed", action="stop")
    if target != leased["target"]:
        return Decision("binding_changed", action="stop")
    if revisions := leased.get("phrase_revisions"):
        for ident, revision in revisions.items():
            if not value(
                c,
                """SELECT 1 FROM phrase WHERE world_id=? AND audience_id=? AND id=? AND revision=?
               AND state IN ('understand','use') AND (expires_at IS NULL OR expires_at>?)""",
                (w, j["audience_id"], ident, revision, now),
            ):
                return Decision("policy_changed", now + 15)
            for link in rows(
                c,
                "SELECT DISTINCT contact_id FROM evidence_link WHERE world_id=? AND phrase_id=?",
                (w, ident),
            ):
                source = access(c, w, link["contact_id"], now)
                if not all(
                    source.allows(action) for action in ("learn", "reference", "record")
                ):
                    return Decision("policy_changed", now + 15)
    return assess(c, j, now, snapshot=True, intent=intent)


def defer(
    c: DB, leased: Row, result: Decision, now: int, *, trace: Trace | None = None
) -> None:
    """Return only this worker's own lease. Never resurrect a canceled job."""
    j = job_row(c, leased["world_id"], leased["id"])
    if (
        j["state"] == "running"
        and j["worker_id"] == leased["worker_id"]
        and j["revision"] == leased["revision"]
        and not j["phase"]
    ):
        if (
            j["origin"] == "yunjian"
            and result.action == "stop"
            and result.code not in ("cancelled", "expired")
        ):
            result = Decision("reconfirm", action="stop")
        _transition(c, j, result, now, trace)


def reserve(
    c: DB,
    leased: Row,
    now: int,
    *,
    guard: bool = False,
    ttl: int = 120,
    trace: Trace | None = None,
) -> bool:
    """Acquire the only send right before a single-use external permit is consumed."""
    result = recheck(c, leased, now, guard=guard)
    if not result.allowed:
        defer(c, leased, result, now, trace=trace)
        return False
    w, jid = leased["world_id"], leased["id"]
    changed(
        c.execute(
            """UPDATE job SET state='prepared',revision=revision+1,lease_until=? WHERE world_id=? AND id=?
         AND state='running' AND revision=? AND worker_id=?""",
            (
                min(now + ttl, leased["expires_at"]),
                w,
                jid,
                leased["revision"],
                leased["worker_id"],
            ),
        )
    )
    if leased["group"] and not unpack(leased["details"]).get("route_key"):
        c.execute(
            "UPDATE candidate SET details=json_set(details,'$.route_key',?) WHERE world_id=? AND job_id=?",
            (digest(leased["umo"]), w, jid),
        )
    c.execute("INSERT INTO outbox VALUES(?,?,'intent',?,NULL)", (w, jid, now))
    c.execute(
        "INSERT INTO submission VALUES(?,?,?,?,?,?,NULL,NULL)",
        (
            w,
            jid,
            leased["contact_id"],
            leased["kind"],
            digest(normalize(leased["topic"])),
            now,
        ),
    )
    log(c, w, jid, "prepared", now)
    return True


def finish(
    c: DB,
    w: str,
    jid: str,
    phase: str,
    now: int,
    *,
    trace: Trace | None = None,
    submitted_text: str = "",
) -> None:
    """Seal one intent. Unknown results count toward limits and never retry.

    Args:
        c: Writer transaction.
        w: Owning role.
        jid: Outbound job.
        phase: Observed transport outcome.
        now: Local timestamp of completion.
        trace: Optional transition log.
        submitted_text: Only acknowledged segments, even in a partial delivery.

    Raises:
        Problem: The outcome is not a terminal transport state.
    """
    if phase not in ("submitted", "confirmed", "unknown", "failed", "blocked"):
        raise Problem("无效的投递结果。")
    if not c.execute(
        "UPDATE outbox SET phase=?,changed_at=? WHERE world_id=? AND job_id=? AND phase='intent'",
        (phase, now, w, jid),
    ).rowcount:
        return
    j = job_row(c, w, jid)
    state = {"unknown": "unknown", "submitted": "submitted", "blocked": "cancelled"}.get(
        phase, "done"
    )
    c.execute(
        "UPDATE job SET state=?,worker_id=NULL,lease_until=NULL,revision=revision+1 WHERE world_id=? AND id=?",
        (state, w, jid),
    )
    if phase in ("blocked", "failed"):
        c.execute("DELETE FROM submission WHERE world_id=? AND job_id=?", (w, jid))
    else:
        if phase == "confirmed":
            c.execute(
                "UPDATE submission SET receipt_at=? WHERE world_id=? AND job_id=?",
                (now, w, jid),
            )
        c.execute(
            "UPDATE contact SET last_out=? WHERE world_id=? AND id=?",
            (now, w, j["contact_id"]),
        )
        if submitted_text:
            try:
                ctx = access(c, w, j["contact_id"], now)
            except Problem:
                ctx = None
            if ctx and ctx.allows("record") and ctx.allows("reference"):
                c.execute(
                    "UPDATE candidate SET details=json_set(details,'$.sent_text',?) WHERE world_id=? AND job_id=?",
                    (submitted_text[:5000], w, jid),
                )
        if j["event_id"] and phase != "unknown":
            c.execute(
                """INSERT INTO audience_progress VALUES(?,?,?,?,?) ON CONFLICT(world_id,audience_id,event_id)
                 DO UPDATE SET stage=excluded.stage,updated_at=excluded.updated_at WHERE stage NOT IN ('responded','mentioned')""",
                (w, j["audience_id"], j["event_id"], phase, now),
            )
    close_occurrence(
        c, j, {"confirmed": "done", "blocked": "cancelled"}.get(phase, phase), now
    )
    log(c, w, jid, phase, now)
    if trace is not None:
        trace.append((j["kind"], "delivery", phase))
