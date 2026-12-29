"""Character-only schedules, constraints, project continuity and per-audience sharing."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Literal

from pydantic import Field, model_validator

from ..domain.core import (
    Conflict,
    Problem,
    Row,
    clock,
    digest,
    pack,
    uid,
    unpack,
    zone,
)
from ..domain.outputs import Outcome
from ..domain.policy import access, rest_until, settings
from ..domain.settings import Count, Form, Line, Short, Stamp, Title, Words, WorldConfig
from ..storage.database import DB, audit, changed, need, one, rows, value

MOOD_SECONDS = 3 * 3600


class Entry(Form):
    id: Short = ""
    revision: int = 0


class Project(Entry):
    title: Title
    state: Literal["active", "dormant", "blocked", "completed", "abandoned"] = "active"
    goal: Line = ""
    next: Line = ""
    progress: Count = 0
    skill: Count = 0
    resources: Words = []
    interests: Words = []


class Event(Entry):
    title: Title
    start: Stamp
    end: Stamp
    project: Short = ""
    depends_on: Short = ""
    facts: Line = ""
    status: Literal["planned", "ongoing", "blocked", "finished", "cancelled"] = "planned"
    visibility: Literal["public", "character", "private"] = "character"
    locked: bool = False
    location: Short = ""
    outfit: Line = ""
    mood: Literal["neutral", "happy", "tired", "mixed", "sad"] = "neutral"
    energy: int = Field(0, ge=-50, le=50)
    topic: Short = ""
    importance: Count = 50
    share: bool = False
    image: bool = False

    @model_validator(mode="after")
    def _timeline(self):
        if self.end <= self.start or self.end - self.start > 86400:
            raise Problem("一次活动需有有效的起止时间，跨天项目请拆成多个活动。")
        if self.visibility == "private" and self.share:
            raise Problem("私有活动不能用于分享。")
        return self


class Note(Entry):
    kind: Literal[
        "diary", "item", "habit", "anniversary", "outfit", "mood", "topic", "ritual", "idea"
    ]
    title: Title
    body: str = Field(default="", max_length=3000)
    at: Stamp
    expires_at: Stamp | None = None
    ref: Short = ""
    location: Short = ""
    activity: Short = ""


def project(c: DB, w: str, p: Project, now: int) -> str:
    """Persist a project independently of individual calendar entries."""
    data = pack(
        p.model_dump(include={"next", "progress", "skill", "resources", "interests"})
    )
    ident = p.id or uid()
    if p.id:
        changed(
            c.execute(
                """UPDATE project SET title=?,state=?,goal=?,detail=?,updated_at=?,revision=revision+1
           WHERE world_id=? AND id=? AND revision=?""",
                (p.title, p.state, p.goal, data, now, w, p.id, p.revision),
            )
        )
    else:
        c.execute(
            "INSERT INTO project VALUES(?,?,?,?,?,?,?,1)",
            (w, ident, p.title, p.goal, p.state, data, now),
        )
    return ident


def project_head(c: DB, w: str, project_id: str, now: int) -> str | None:
    """Find the latest usable milestone of an active project.

    Args:
        c: Current read or write transaction.
        w: Owning role.
        project_id: Project to continue.
        now: UTC epoch seconds.

    Returns:
        A stable event ID for coalescing automatic suggestions, or None.
    """
    return value(
        c,
        """SELECT e.id FROM life_event e JOIN project p ON p.world_id=e.world_id AND p.id=e.project_id
        WHERE e.world_id=? AND e.project_id=? AND p.state='active' AND e.status='finished'
        AND e.visibility!='private' AND e.ends_at<=? ORDER BY e.ends_at DESC,e.id LIMIT 1""",
        (w, project_id, now),
    )


def note(c: DB, w: str, n: Note) -> str:
    """Edit a private life note without projecting its content onto the public wall."""
    if n.expires_at and n.expires_at <= n.at:
        raise Problem("到期时间必须晚于记录时间。")
    if n.kind in ("topic", "ritual", "anniversary") and n.ref:
        ctx = access(c, w, n.ref, clock())
        ctx.require("record")
        ctx.require("reference")
        if ctx.contact["kind"] != "private":
            raise Problem("共同经历仅可关联一个已登记的私聊。")
    identity = n.id or uid()
    detail = pack(n.model_dump(include={"location", "activity"}))
    if n.id:
        changed(
            c.execute(
                """UPDATE life_note SET title=?,body=?,ref=?,detail=?,at=?,expires_at=?,revision=revision+1
             WHERE world_id=? AND id=? AND revision=? AND kind=?""",
                (
                    n.title,
                    n.body,
                    n.ref,
                    detail,
                    n.at,
                    n.expires_at,
                    w,
                    n.id,
                    n.revision,
                    n.kind,
                ),
            )
        )
    else:
        c.execute(
            "INSERT INTO life_note VALUES(?,?,?,?,?,?,?,?,?,1)",
            (w, identity, n.kind, n.title, n.body, n.ref, detail, n.at, n.expires_at),
        )
    return identity


def _stamp(day: date, hm: str, tz: str, *, recurring: bool = False) -> int:
    local = datetime.combine(day, time.fromisoformat(hm), zone(tz))
    stamp = int(local.timestamp())
    if datetime.fromtimestamp(stamp, zone(tz)) != local:
        if not recurring:
            raise Problem("夏令时切换使该时刻无效，请另选时段。")
        # Clamp an absent recurring wall time to the first valid minute after
        # the DST gap. A single invalid occurrence must not erase other anchors.
        while datetime.fromtimestamp(stamp - 60, zone(tz)).replace(
            tzinfo=None
        ) >= local.replace(tzinfo=None):
            stamp -= 60
    return stamp


def bedtimes(cfg: WorldConfig, now: int) -> tuple[int, int]:
    """Find the last and next sleep boundaries, including skipped local minutes.

    Args:
        cfg: Role-local schedule and timezone.
        now: UTC epoch seconds.

    Returns:
        The latest bedtime at or before now and the first strictly after it.
    """
    day = datetime.fromtimestamp(now, zone(cfg.timezone)).date()
    today = _stamp(day, cfg.sleep, cfg.timezone, recurring=True)
    if today <= now:
        return today, _stamp(
            day + timedelta(days=1), cfg.sleep, cfg.timezone, recurring=True
        )
    return _stamp(day - timedelta(days=1), cfg.sleep, cfg.timezone, recurring=True), today


def anchors(cfg: WorldConfig, day: date) -> list[Row]:
    """Expand local wall-clock anchors, including overnight entries from yesterday."""
    result = []
    for d in (day - timedelta(days=1), day):
        for anchor in cfg.anchors:
            if d.isoweekday() in anchor.days:
                start = _stamp(d, anchor.start, cfg.timezone, recurring=True)
                end = _stamp(
                    d + timedelta(days=int(anchor.end <= anchor.start)),
                    anchor.end,
                    cfg.timezone,
                    recurring=True,
                )
                if end > start:
                    result.append(
                        {
                            "title": anchor.title,
                            "location": anchor.location,
                            "start": start,
                            "end": end,
                        }
                    )
    return result


def _validate_slot(c: DB, w: str, e: Event, cfg: WorldConfig) -> None:
    gap = cfg.travel_minutes * 60
    # Travel on either side can overlap an appointment on an adjacent date.
    day = datetime.fromtimestamp(e.start - gap, zone(cfg.timezone)).date()
    final = datetime.fromtimestamp(e.end + gap - 1, zone(cfg.timezone)).date()
    calendar = anchors(cfg, day)
    while day < final:
        day += timedelta(days=1)
        calendar.extend(anchors(cfg, day))
    for a in calendar:
        wait = gap if a["location"] and e.location and a["location"] != e.location else 0
        if e.start < a["end"] + wait and e.end > a["start"] - wait:
            raise Problem("与固定事项或预留的路程时间冲突。")
    overlap = rows(
        c,
        """SELECT starts_at,ends_at,detail FROM life_event WHERE world_id=? AND id<>?
            AND status IN ('planned','ongoing','finished') AND starts_at<? AND ends_at>?""",
        (w, e.id, e.end + gap, e.start - gap),
    )
    for r in overlap:
        other = unpack(r["detail"]).get("location", "")
        wait = gap if other and e.location and e.location != other else 0
        if e.start < r["ends_at"] + wait and e.end > r["starts_at"] - wait:
            raise Problem("该时段已有安排或路程时间不足。")
    if e.depends_on:
        dep = need(
            c, "SELECT * FROM life_event WHERE world_id=? AND id=?", (w, e.depends_on)
        )
        if (
            dep["id"] == e.id
            or not dep["ends_at"]
            or dep["ends_at"] > e.start
            or dep["status"] == "cancelled"
        ):
            raise Problem("请先安排前置活动，再安排下一步。")
        if e.status in ("finished", "ongoing") and dep["status"] != "finished":
            raise Problem("前置活动尚未完成。")
    if e.project:
        p = need(c, "SELECT * FROM project WHERE world_id=? AND id=?", (w, e.project))
        if p["state"] in ("abandoned", "completed") and e.status == "planned":
            raise Problem("项目已结束，不能再安排新进度。")


def event_data(r: Row) -> Row:
    """Return a stable editable projection; never expose private links in an event."""
    return {
        "id": r["id"],
        "project": r["project_id"] or "",
        "title": r["milestone"],
        "start": r["starts_at"],
        "end": r["ends_at"],
        "status": r["status"],
        "visibility": r["visibility"],
        "facts": r["facts"],
        "locked": bool(r["locked"]),
        "revision": r["revision"],
        **unpack(r["detail"]),
    }


def event(
    c: DB,
    w: str,
    e: Event,
    now: int,
    *,
    outcome: Outcome | None = None,
    automatic: bool = False,
) -> str:
    """Apply one validated schedule mutation and wake dependent jobs in the same transaction."""
    _, cfg = settings(c, w)
    ident = e.id or uid()
    old = None
    if e.id:
        old = need(c, "SELECT * FROM life_event WHERE world_id=? AND id=?", (w, e.id))
        if old["revision"] != e.revision:
            raise Conflict()
        if old["status"] in ("finished", "cancelled") or (
            old["status"] == "blocked" and old["facts"] and old["ends_at"] <= now
        ):
            raise Problem("已发生的事实不可回写，可在日记中补充更正。")
        if old["locked"] and e.locked:
            raise Problem("请先解锁此活动。")
        if old["locked"] and any(
            v != e.model_dump().get(k) for k, v in event_data(old).items() if k != "locked"
        ):
            raise Problem("解锁时请不要同时改动活动。")
        if (
            old["starts_at"] <= now
            and old["status"] == "ongoing"
            and (e.start != old["starts_at"] or e.status == "planned")
        ):
            raise Problem("不能修改已开始的时间，请只调整未来部分。")
    if e.status == "finished" and e.end > now:
        raise Problem("尚未到完成时间，不能提前写成事实。")
    if e.status == "ongoing" and not e.start <= now < e.end:
        raise Problem("进行中的活动应覆盖当前时间。")
    if e.status == "planned" and e.end <= now:
        raise Problem("请把过往活动记为已完成或取消。")
    if e.status not in ("blocked", "cancelled"):
        _validate_slot(c, w, e, cfg)
    detail = pack(
        e.model_dump(
            include={
                "depends_on",
                "location",
                "outfit",
                "mood",
                "energy",
                "topic",
                "importance",
                "share",
                "image",
            }
        )
    )
    tick = e.start if e.status == "planned" else e.end if e.status == "ongoing" else None
    data = (
        e.project or None,
        e.title,
        e.start,
        e.end,
        e.status,
        e.visibility,
        e.facts,
        e.locked,
        detail,
        tick,
    )
    if old:
        changed(
            c.execute(
                """UPDATE life_event SET project_id=?,milestone=?,starts_at=?,ends_at=?,status=?,visibility=?,facts=?,
            locked=?,detail=?,next_tick=?,generated=CASE WHEN ? THEN generated ELSE 0 END,
            revision=revision+1 WHERE world_id=? AND id=? AND revision=?""",
                (*data, automatic, w, e.id, e.revision),
            )
        )
        if (
            e.status in ("cancelled", "finished")
            or any(
                getattr(e, key) != old[field]
                for key, field in (
                    ("title", "milestone"),
                    ("facts", "facts"),
                    ("visibility", "visibility"),
                )
            )
            or e.project != (old["project_id"] or "")
        ):
            c.execute(
                "UPDATE life_step SET phase='superseded' WHERE world_id=? AND event_id=? AND phase='future'",
                (w, e.id),
            )
        c.execute("DELETE FROM event_dependency WHERE world_id=? AND event_id=?", (w, e.id))
        c.execute(
            """UPDATE life_event SET status='blocked',next_tick=NULL,revision=revision+1 WHERE world_id=? AND id IN
           (SELECT event_id FROM event_dependency WHERE world_id=? AND depends_on=?)
           AND status='planned' AND starts_at>? AND locked=0 AND (starts_at<? OR ?)""",
            (w, w, e.id, now, e.end, e.status in ("blocked", "cancelled")),
        )
        c.execute(
            "DELETE FROM approval WHERE world_id=? AND draft_id IN (SELECT id FROM draft WHERE world_id=? AND event_id=?)",
            (w, w, e.id),
        )
        c.execute(
            "UPDATE draft SET state='draft',revision=revision+1 WHERE world_id=? AND event_id=? AND state IN ('approved','scheduled')",
            (w, e.id),
        )
    else:
        c.execute(
            """INSERT INTO life_event(world_id,id,project_id,milestone,starts_at,ends_at,status,visibility,facts,locked,detail,next_tick,generated)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (w, ident, *data, automatic),
        )
    if outcome:
        c.execute(
            "INSERT INTO life_step VALUES(?,?,?,'future')",
            (w, ident, pack(outcome.model_dump())),
        )
    if e.depends_on:
        c.execute("INSERT INTO event_dependency VALUES(?,?,?)", (w, ident, e.depends_on))
    wake_event(c, w, ident, now)
    if e.status == "finished":
        completed(c, w, ident, now)
    audit(c, w, "system" if automatic else "admin", "event." + e.status, ident)
    return ident


def wake_event(c: DB, w: str, ident: str, now: int) -> None:
    """Invalidate in-flight unsubmitted copy whenever a required event changes."""
    c.execute(
        """UPDATE job SET state='ready',worker_id=NULL,lease_until=NULL,revision=revision+1,next_at=min(?,expires_at-1)
             WHERE world_id=? AND state IN ('waiting','ready','running')
             AND id IN (SELECT job_id FROM candidate WHERE world_id=? AND event_id=?)""",
        (now, w, w, ident),
    )


def completed(c: DB, w: str, ident: str, now: int) -> None:
    """Promote one finished fact and declare interest without choosing a recipient."""
    r = need(
        c,
        "SELECT * FROM life_event WHERE world_id=? AND id=? AND status='finished'",
        (w, ident),
    )
    d = unpack(r["detail"])
    at = r["ends_at"] or now
    if r["project_id"] and r["visibility"] != "private":
        c.execute(
            "UPDATE project SET updated_at=max(?,updated_at) WHERE world_id=? AND id=?",
            (at, w, r["project_id"]),
        )
    if d.get("share") and r["visibility"] in ("public", "character"):
        lifetime = (12 if d.get("importance", 0) < 55 else 24) * 3600
        c.execute(
            """INSERT OR IGNORE INTO share_intent(world_id,event_id,event_version,created_at,expires_at,next_at,decision,reason)
            SELECT ?,?,?,?,?,?,'consider','new_progress' FROM dispatch_enabled
            WHERE world_id=?""",
            (w, ident, r["revision"], at, at + lifetime, now, w),
        )


def _resolve(c: DB, r: Row, proposal: Outcome, now: int) -> str:
    """Realize one model-planned fictional step locally, even after a short outage."""
    w, ident, at = r["world_id"], r["id"], r["ends_at"]
    blocked = proposal.change in ("delay", "setback")
    phase = "blocked" if blocked else "applied"
    changed(
        c.execute(
            "UPDATE life_step SET phase=? WHERE world_id=? AND event_id=? AND phase='future'",
            (phase, w, ident),
        )
    )
    info = unpack(r["detail"])
    info.update(mood=proposal.mood, energy=proposal.energy)
    c.execute(
        "UPDATE life_event SET facts=?,detail=?,payload_version=2 WHERE world_id=? AND id=?",
        (proposal.result, pack(info), w, ident),
    )
    if r["project_id"] and r["visibility"] != "private":
        proj = one(
            c, "SELECT * FROM project WHERE world_id=? AND id=?", (w, r["project_id"])
        )
        if proj and proj["state"] == "active":
            data = unpack(proj["detail"])
            finish = proposal.change == "complete"
            progress = data.get("progress", 0)
            data["progress"] = (
                100
                if finish
                else min(
                    99, progress + (0 if blocked else max(5, round((100 - progress) / 4)))
                )
            )
            data["skill"] = min(
                100, data.get("skill", 0) + (0 if proposal.change == "delay" else 1)
            )
            data["next"] = proposal.next if not finish else ""
            if not blocked and proposal.item:
                data["resources"] = list(
                    dict.fromkeys([proposal.item, *data.get("resources", [])])
                )[:48]
            c.execute(
                "UPDATE project SET updated_at=max(updated_at,?),state=?,detail=?,revision=revision+1 WHERE world_id=? AND id=?",
                (at, "completed" if finish else "active", pack(data), w, proj["id"]),
            )
    if blocked:
        c.execute(
            """UPDATE life_event SET status='blocked',next_tick=NULL,revision=revision+1
                WHERE world_id=? AND status='planned' AND locked=0 AND id IN
                  (SELECT event_id FROM event_dependency WHERE world_id=? AND depends_on=?)""",
            (w, w, ident),
        )
        wake_event(c, w, ident, now)
    elif r["visibility"] != "private" and proposal.item:
        # Habits need repeated, still-visible evidence. Only an acquired item
        # can become a durable note from a single completed step.
        if not value(
            c,
            "SELECT 1 FROM life_note WHERE world_id=? AND kind='item' AND title=? LIMIT 1",
            (w, proposal.item),
        ):
            note(
                c,
                w,
                Note(
                    kind="item", title=proposal.item, body=proposal.result, at=at, ref=ident
                ),
            )
    audit(c, w, "system", "step." + proposal.change, ident)
    return "blocked" if blocked else "finished"


def advance(c: DB, now: int) -> list[tuple[str, str]]:
    """Advance due activity states without scanning historical or dormant worlds."""
    finished = []
    for r in rows(
        c,
        """SELECT e.* FROM life_event e JOIN enabled_binding h ON e.world_id=h.world_id
          WHERE next_tick<=? AND next_tick IS NOT NULL AND h.state='active'
          ORDER BY next_tick,e.starts_at,e.id LIMIT 32""",
        (now,),
    ):
        w, ident = r["world_id"], r["id"]
        if not value(
            c,
            "SELECT 1 FROM life_event WHERE world_id=? AND id=? AND revision=? AND next_tick<=?",
            (w, ident, r["revision"], now),
        ):
            # An earlier failed prerequisite in this batch may have frozen the child.
            continue
        blocked = value(
            c,
            """SELECT 1 FROM event_dependency d JOIN life_event e ON d.world_id=e.world_id AND d.depends_on=e.id
                 WHERE d.world_id=? AND d.event_id=? AND e.status!='finished' LIMIT 1""",
            (w, ident),
        )
        if (
            not blocked
            and r["project_id"]
            and value(
                c,
                "SELECT 1 FROM life_step WHERE world_id=? AND event_id=? AND phase='future'",
                (w, ident),
            )
        ):
            blocked = value(
                c,
                "SELECT 1 FROM project WHERE world_id=? AND id=? AND state!='active'",
                (w, r["project_id"]),
            )
        state = "blocked" if blocked else "finished" if now >= r["ends_at"] else "ongoing"
        if state == "finished":
            proposal = value(
                c,
                "SELECT proposal FROM life_step WHERE world_id=? AND event_id=? AND phase='future'",
                (w, ident),
            )
            if proposal:
                state = _resolve(c, r, Outcome.model_validate_json(proposal), now)
        c.execute(
            "UPDATE life_event SET status=?,revision=revision+1,next_tick=? WHERE world_id=? AND id=?",
            (state, r["ends_at"] if state == "ongoing" else None, w, ident),
        )
        wake_event(c, w, ident, now)
        if state == "finished":
            completed(c, w, ident, now)
            finished.append((w, ident))
    return finished


def timeline(c: DB, w: str, start: int, end: int, limit: int = 30, after: str = "") -> Row:
    """Merge actual activities with fixed anchors without duplicating stored records."""
    _, cfg = settings(c, w)
    order = ""
    args = [w, start, end]
    if after:
        row = need(
            c, "SELECT starts_at,id FROM life_event WHERE world_id=? AND id=?", (w, after)
        )
        order = " AND (starts_at,id)>(?,?)"
        args.extend((row["starts_at"], after))
    items = [
        {**event_data(r), "generated": bool(r["generated"])}
        for r in rows(
            c,
            """SELECT * FROM life_event WHERE world_id=? AND ends_at>? AND starts_at<?
               AND NOT (generated=1 AND status='cancelled')"""
            + order
            + " ORDER BY starts_at,id LIMIT ?",
            [*args, limit + 1],
        )
    ]
    next_id = items[limit - 1]["id"] if len(items) > limit else ""
    items = items[:limit]
    if not after:
        day = datetime.fromtimestamp(start, zone(cfg.timezone)).date()
        existing = set()
        while (
            _stamp(day, "00:00", cfg.timezone, recurring=True) < end and len(existing) < 90
        ):
            for a in anchors(cfg, day):
                key = digest(a)
                if a["end"] > start and a["start"] < end and key not in existing:
                    items.append(
                        {
                            **a,
                            "id": key,
                            "fixed": True,
                            "locked": True,
                            "facts": "",
                            "status": "fixed",
                        }
                    )
                    existing.add(key)
            day += timedelta(days=1)
            if (day - datetime.fromtimestamp(start, zone(cfg.timezone)).date()).days >= 31:
                break
    return {"items": sorted(items, key=lambda x: x["start"]), "next": next_id}


def dialogue_events(
    c: DB, w: str, now: int, tomorrow: int, after: int, *, group: bool
) -> list[Row]:
    """Read bounded calendar slices without letting a full tomorrow hide today's events.

    Args:
        c: Active database transaction.
        w: Verified character world.
        now: Current Unix time.
        tomorrow: Beginning of tomorrow in the character's time zone.
        after: Local midnight following tomorrow.
        group: Whether only public events may be considered.

    Returns:
        Recent events first, followed by upcoming plans in chronological order.
    """
    records = []
    visibility = "public" if group else "character"
    for start, stop, order in (
        (now - 7 * 86400, now + 1, "DESC"),
        (now + 1, tomorrow, "ASC"),
        (tomorrow, after, "ASC"),
    ):
        if stop <= start:
            continue
        records.extend(
            rows(
                c,
                f"""SELECT * FROM life_event WHERE world_id=? AND visibility IN ('public',?)
                AND starts_at>=? AND starts_at<? ORDER BY starts_at {order},id {order} LIMIT 24""",
                (w, visibility, start, stop),
            )
        )
    return records


def state(c: DB, w: str, now: int, *, public: bool = False) -> Row:
    """Compute short-lived energy and mood independently of relationship evidence."""
    _, cfg = settings(c, w)
    recent = rows(
        c,
        """SELECT ends_at,detail FROM life_event e WHERE world_id=?
         AND (status='finished' OR (status='blocked' AND EXISTS(
              SELECT 1 FROM life_step s WHERE s.world_id=e.world_id AND s.event_id=e.id AND s.phase='blocked')))
         AND starts_at>=? AND starts_at<=? AND ends_at>? AND ends_at<=?
         AND visibility IN ('public',?) ORDER BY ends_at DESC,id DESC LIMIT 12""",
        (w, now - 2 * 86400, now, now - 86400, now, "public" if public else "character"),
    )
    mood = None
    energy = 75
    for r in recent:
        fields = unpack(r["detail"])
        elapsed = now - r["ends_at"]
        energy += round(fields.get("energy", 0) * max(0, 1 - elapsed / 21600))
        if (
            mood is None
            and elapsed < MOOD_SECONDS
            and fields.get("mood", "neutral") != "neutral"
        ):
            mood = {
                "happy": "开心",
                "tired": "有点累",
                "mixed": "心情复杂",
                "sad": "低落",
            }.get(fields["mood"])
    note_row = (
        None
        if public
        else one(
            c,
            """SELECT body FROM life_note n WHERE n.world_id=? AND n.kind='mood'
           AND n.at<=? AND (n.expires_at IS NULL OR n.expires_at>?)
           AND (coalesce(n.ref,'')='' OR EXISTS(
             SELECT 1 FROM life_event e WHERE e.world_id=n.world_id AND e.id=n.ref
               AND e.visibility IN ('public','character') AND e.status='finished' AND e.ends_at<=?
           )) ORDER BY n.at DESC,n.id DESC LIMIT 1""",
            (w, now, now, now),
        )
    )
    resting = bool(rest_until(cfg, now))
    effort = value(
        c,
        "SELECT count(*) FROM submission WHERE world_id=? AND at>? AND at<=?",
        (w, now - 10800, now),
    )
    if value(
        c,
        """SELECT 1 FROM life_event WHERE world_id=? AND status='ongoing'
           AND starts_at>=? AND starts_at<=? AND ends_at>?
           AND visibility IN ('public',?) LIMIT 1""",
        (w, now - 86400, now, now, "public" if public else "character"),
    ):
        energy -= 12
    mood = mood or ("平静" if public else cfg.baseline)
    sociability = (
        energy
        + (8 if mood == "开心" else -15 if mood in ("低落", "有点累") else 0)
        - min(30, effort * 5)
    )
    return {
        "mood": note_row["body"] if note_row else mood,
        "energy": min(100, max(0, energy)),
        "social": 0 if resting else min(100, max(0, sociability)),
        "resting": resting,
    }
