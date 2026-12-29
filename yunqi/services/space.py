"""Schedule one persistent QQ Space post per selected local date."""

from datetime import datetime, timedelta
from secrets import randbelow

from ..domain.core import Problem, Row, day_bounds, digest, unpack, zone
from ..domain.persona import persona_context
from ..domain.settings import WorldConfig
from ..storage.database import DB, one, rows, value
from . import life, media
from .bindings import binding


def context(c: DB, w: str, now: int, *, adapter: str = "") -> Row:
    """Collect bounded public memories without loading private conversations or diaries."""
    cfg = media.allowed(c, w, "publish", adapter=adapter)
    tz = zone(cfg.timezone)
    start, end = day_bounds(now, cfg.timezone)
    state = life.state(c, w, now)
    # Role-only plans affect pacing without sharing titles, contacts or locations.
    busy = bool(
        value(
            c,
            """SELECT 1 FROM life_event WHERE world_id=? AND visibility IN ('character','public')
        AND starts_at<=? AND ends_at>? AND status='ongoing' LIMIT 1""",
            (w, now, now),
        )
    )
    schedule = []
    memory = []
    mood = ""
    for row in rows(
        c,
        """SELECT starts_at,ends_at,status,milestone,facts,detail FROM life_event
       WHERE world_id=? AND visibility='public' AND ends_at>=? AND starts_at<?
       AND status IN ('finished','ongoing','planned') ORDER BY starts_at DESC LIMIT 24""",
        (w, start - 7 * 86400, end),
    ):
        finished = row["status"] == "finished" and row["ends_at"] <= now
        text = (row["milestone"] + " " + (row["facts"] if finished else "")).strip()
        if not text or media.SENSITIVE.search(text):
            continue
        stamp = datetime.fromtimestamp(row["starts_at"], tz).strftime("%m-%d %H:%M")
        if row["ends_at"] >= start:
            schedule.append([stamp, row["status"], text[:100]])
        elif finished and len(memory) < 4:
            memory.append([stamp, text[:100]])
        if finished and not mood and row["ends_at"] > now - 10800:
            mood = unpack(row["detail"]).get("mood", "")
    recent = [
        r["body"][:120]
        for r in rows(
            c,
            """SELECT body FROM draft WHERE world_id=? AND
        state='published' AND visibility='public' AND removed_at IS NULL ORDER BY created_at DESC LIMIT 3""",
            (w,),
        )
        if not media.SENSITIVE.search(r["body"])
    ]
    profile = persona_context(
        cfg,
        limit=520,
        public=True,
        include={
            "personality",
            "social_style",
            "appearance",
            "wardrobe",
            "likes",
            "habits",
            "interests",
            "occupation",
            "persona",
        },
    )
    return {
        "time": datetime.fromtimestamp(now, tz).strftime("%m-%d %H:%M"),
        "energy": state["energy"],
        "resting": state["resting"],
        "busy": busy,
        "mood": mood or (cfg.baseline if not media.SENSITIVE.search(cfg.baseline) else ""),
        "today": schedule[:12][::-1],
        "memories": memory,
        "previous_posts": recent,
        "character": ""
        if media.SENSITIVE.search(profile)
        else media.public_voice(cfg.label, profile),
        "visual": "" if media.SENSITIVE.search(cfg.self_prompt) else cfg.self_prompt[:360],
    }


def cover_scene(c: DB, w: str, now: int, subject: str, *, adapter: str = "") -> str:
    """Keep the image brief grounded in the same facts used for the caption."""
    ctx = context(c, w, now, adapter=adapter)
    if "角色本人出镜" in subject:
        subject += "。" + ctx["character"][:220]
    return (
        f"{subject}。空间生活随拍，{ctx['time']}，心情{ctx['mood']}，精力{ctx['energy']}/100。"
        "取一个具体瞬间，自然构图、光线与时段相符。人物出镜时保持角色形象与服饰，避免拼贴、字幕、日历和水印。"
    )[:3000]


def _stamp(cfg, epoch: int) -> str:
    p = cfg.creative
    return digest(
        epoch,
        cfg.timezone,
        p.space_account,
        p.space_visibility,
        sorted(p.space_days),
        p.space_start,
        p.space_end,
    )


def require_slot(c: DB, w: str, day: str, now: int) -> None:
    """Reject obsolete scheduled work before model calls, archiving and transport."""
    _, cfg = media.space_settings(c, w)
    media.allowed(c, w, "publish", cfg=cfg)
    b = binding(c, w)
    if not (
        cfg.creative.space_timed
        and "public_wall" in cfg.features
        and value(
            c,
            """SELECT 1 FROM space_slot WHERE world_id=? AND day=? AND stamp=?
        AND state='running' AND expires>?""",
            (w, day, _stamp(cfg, b["epoch"]), now),
        )
    ):
        raise Problem("定时发布已取消、已过期或账号设置已更改。", 409)


def tick(c: DB, now: int) -> None:
    """Reserve a random time once, including windows spanning local midnight."""
    from ..jobs.background import creative_room

    for scope in rows(
        c,
        """SELECT s.world_id,h.epoch,json_extract(s.settings,'$.creative.space_account') AS account
           FROM world_settings s JOIN enabled_binding h USING(world_id)
           WHERE h.state='active' AND (account!='' OR EXISTS
           (SELECT 1 FROM space_slot x WHERE x.world_id=s.world_id AND state IN ('waiting','running')))""",
    ):
        w, epoch = scope["world_id"], scope["epoch"]
        try:
            s, cfg = media.space_settings(c, w, scope["account"] or "")
            media.allowed(c, w, "publish", cfg=cfg)
            p = cfg.creative
            stamp = _stamp(cfg, epoch)
            enabled = p.space_timed and "public_wall" in cfg.features
        except Problem:
            enabled, stamp = False, ""
        c.execute(
            """UPDATE space_slot SET state='cancelled' WHERE world_id=? AND state IN ('waiting','running')
            AND (NOT ? OR stamp!=? OR expires<=?)""",
            (w, enabled, stamp, now),
        )
        if (
            not enabled
            or s["pause_until"] > now
            or value(c, "SELECT paused_until FROM control") > now
        ):
            continue
        tz = zone(cfg.timezone)
        today = datetime.fromtimestamp(now, tz).date()
        overnight = p.space_end < p.space_start
        for date in [today - timedelta(days=1), today] if overnight else [today]:
            if date.isoweekday() not in p.space_days:
                continue
            day = date.isoformat()
            start = life._stamp(date, p.space_start, cfg.timezone, recurring=True)
            end = life._stamp(
                date + timedelta(days=int(overnight)),
                p.space_end,
                cfg.timezone,
                recurring=True,
            )
            if end <= max(now, start) or value(
                c,
                "SELECT 1 FROM space_slot WHERE world_id=? AND day=? AND (state!='cancelled' OR task!='' OR draft_id!='')",
                (w, day),
            ):
                continue
            if not creative_room(c, w, "moment", start, p.space_daily, cfg.timezone):
                continue
            due = max(start, now) + randbelow(end - max(start, now))
            expires = life._stamp(
                date + timedelta(days=1), p.space_start, cfg.timezone, recurring=True
            )
            c.execute(
                """INSERT OR REPLACE INTO space_slot(world_id,day,epoch,stamp,due,next_at,expires,cover)
                VALUES(?,?,?,?,?,?,?,?)""",
                (
                    w,
                    day,
                    epoch,
                    stamp,
                    due,
                    due,
                    expires,
                    randbelow(100),
                ),
            )
        for r in rows(
            c,
            """SELECT * FROM space_slot WHERE world_id=? AND next_at<=?
            AND state IN ('waiting','running') ORDER BY due""",
            (w, now),
        ):
            try:
                _advance(c, r, now, cfg, s["adapter"])
            except Problem:
                _delay(c, r, now)


def _delay(c: DB, r: Row, now: int) -> None:
    c.execute(
        """UPDATE space_slot SET next_at=?, attempts=attempts+1
        WHERE world_id=? AND day=?""",
        (now + min(3600, 300 * 2 ** min(r["attempts"], 4)), r["world_id"], r["day"]),
    )


def _advance(c: DB, r: Row, now: int, cfg: WorldConfig, adapter: str) -> None:
    from ..jobs.background import Task, creative_room, drawing_config, enqueue

    w, day, epoch = r["world_id"], r["day"], r["epoch"]
    key = (w, day)
    p = cfg.creative
    if r["draft_id"]:
        # Saving the draft and verifying its publisher are separate awaits.
        # Let the owner finish the handoff before interpreting its approval.
        if value(
            c,
            """SELECT 1 FROM background_task WHERE world_id=? AND id=?
            AND state IN ('ready','running')""",
            (w, r["task"]),
        ):
            return
        d = one(
            c,
            """SELECT d.state,d.revision,a.version FROM draft d JOIN creative_post cp
            ON cp.world_id=d.world_id AND cp.draft_id=d.id AND cp.automatic=1
            LEFT JOIN approval a ON a.world_id=d.world_id AND a.draft_id=d.id AND a.epoch=?
            WHERE d.world_id=? AND d.id=? AND d.removed_at IS NULL""",
            (epoch, w, r["draft_id"]),
        )
        state = d["state"] if d else "cancelled"
        if state in ("scheduled", "publishing"):
            return
        if state in ("approved", "failed") and d["version"] == d["revision"] - int(
            state == "failed"
        ):
            if not r["attempts"]:
                _delay(c, r, now)
                return
            # Only reschedule the original, unchanged approval. Publisher rechecks sources.
            c.execute(
                "UPDATE approval SET version=? WHERE world_id=? AND draft_id=?",
                (d["revision"] + 1, w, r["draft_id"]),
            )
            c.execute(
                "UPDATE draft SET state='scheduled',schedule_at=?,revision=revision+1 WHERE world_id=? AND id=?",
                (now, w, r["draft_id"]),
            )
            _delay(c, r, now)
            return
        c.execute(
            "UPDATE space_slot SET state=? WHERE world_id=? AND day=?",
            (state if state in ("published", "unknown") else "cancelled", *key),
        )
        return
    event, asset = r["event_id"], r["asset"]
    if r["task"]:
        task = one(
            c,
            "SELECT kind,state,result FROM background_task WHERE world_id=? AND id=?",
            (w, r["task"]),
        )
        if task and task["state"] in ("running", "ready"):
            return
        if (
            not task
            or task["state"] == "cancelled"
            or (
                task["kind"] == "moment"
                and task["state"] == "failed"
                and unpack(task["result"]).get("issue") == "invalid_output"
            )
        ):
            # Keep the task identifier so the same local day cannot be rerolled.
            c.execute(
                "UPDATE space_slot SET state='cancelled' WHERE world_id=? AND day=?", key
            )
            return
        if task["kind"] == "images":
            ids = unpack(task["result"]).get("ids", []) if task["state"] == "done" else []
            asset = ids[0] if ids else ""
        else:
            c.execute("UPDATE space_slot SET task='' WHERE world_id=? AND day=?", key)
            _delay(c, r, now)
            return
    if not event and not asset and not r["task"]:
        event = (
            value(
                c,
                """SELECT id FROM life_event e WHERE world_id=? AND visibility='public'
            AND status='finished' AND ends_at BETWEEN ? AND ? AND NOT EXISTS
            (SELECT 1 FROM creative_activity a WHERE a.world_id=e.world_id AND a.event_id=e.id AND a.kind='moment')
            AND NOT EXISTS
            (SELECT 1 FROM draft d WHERE d.world_id=e.world_id AND d.event_id=e.id)
            AND NOT EXISTS
            (SELECT 1 FROM background_task t WHERE t.world_id=e.world_id AND t.kind='images'
               AND t.state IN ('ready','running') AND json_extract(t.payload,'$.auto')=1
               AND json_extract(t.payload,'$.cover')=1 AND json_extract(t.payload,'$.draw.event')=e.id)
            ORDER BY ends_at DESC LIMIT 1""",
                (w, now - 86400, now),
            )
            or ""
        )
    try:
        media.public_source(c, w, event, asset, now, qzone=True, adapter=adapter)
    except Problem:
        event = asset = ""
    job = ""
    if (
        r["cover"] < p.space_image_probability
        and p.space_image
        and p.space_image_probability
        and creative_room(c, w, "images", now, p.draw_daily, cfg.timezone)
    ):
        rev, image_cfg = drawing_config(c, w)
        if image_cfg.base and image_cfg.model:
            subject = (
                media.public_source(c, w, event, "", now, adapter=adapter)["fields"][
                    "public_fact"
                ]
                or "角色本人出镜，分享此刻的表情与心情"
            )
            try:
                job = enqueue(
                    c,
                    w,
                    epoch,
                    Task(
                        kind="images",
                        draw=media.Drawing(
                            title="空间随拍",
                            scene=cover_scene(c, w, now, subject, adapter=adapter),
                            mode="第一视角" if event else "角色肖像",
                            event=event,
                            brief=True,
                            revision=rev,
                        ),
                    ),
                    now,
                    auto=True,
                    slot=day,
                    cover=True,
                )
            except Problem:
                pass
    if not job:
        job = enqueue(
            c,
            w,
            epoch,
            Task(kind="moment", ref=event, asset=asset),
            now,
            auto=True,
            slot=day,
        )
    c.execute(
        """UPDATE space_slot SET state='running',task=?,event_id=?,asset=?,cover=100,next_at=?
        WHERE world_id=? AND day=?""",
        (job, event, asset, now, *key),
    )
