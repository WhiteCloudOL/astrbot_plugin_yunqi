"""Durable work owned by the character. No raw chat, credentials or authorization handles."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, get_args

from astrbot.api import logger
from pydantic import model_validator

from ..adapters.images import config as drawing_config
from ..diagnostics import aggregate
from ..domain.core import (
    Conflict,
    Problem,
    Row,
    Target,
    clock,
    day_bounds,
    digest,
    pack,
    uid,
    unpack,
    zone,
)
from ..domain.decisions import REASONS
from ..domain.policy import settings
from ..domain.settings import Form, Short, Stamp
from ..services import drawing_quota, initiative, life, media, outreach, platforms, space
from ..services.bindings import binding
from ..services.planner import IncompletePlan, Planner
from ..services.prompts import public_voice
from ..storage.database import DB, audit, changed, need, one, rows, value

TaskKind = Literal["plan", "reschedule", "diary", "project", "feeling", "moment", "images"]
_DIARY_GRACE = 2 * 3600
_IMAGE_RETURN_TIMEOUT = 25


class Task(Form):
    kind: TaskKind
    ref: Short = ""
    date: Stamp | None = None
    asset: Short = ""
    week: bool = False
    regenerate: bool = False
    draw: media.Drawing | None = None

    @model_validator(mode="after")
    def _input(self):
        if (self.kind == "images") != (self.draw is not None):
            raise Problem("请补全绘图任务信息。")
        if self.kind in ("reschedule", "project", "feeling") and not self.ref:
            raise Problem("请先选择来源活动或项目。")
        if self.regenerate and self.kind != "plan":
            raise Problem("仅日程规划支持重新生成。")
        return self


def enqueue(
    c: DB,
    w: str,
    epoch: int,
    task: Task,
    now: int,
    *,
    auto: bool = False,
    request: Row | None = None,
    slot: str = "",
    cover: bool = False,
) -> str:
    """Allocate one durable job per active payload without implicitly retrying failed calls."""
    binding(c, w, epoch)
    if auto and not platforms.enabled(c, w):
        raise Conflict("当前角色没有启用平台，已暂停自动任务。")
    if request and not value(
        c,
        "SELECT 1 FROM enabled_audience WHERE world_id=? AND audience_id=? AND epoch=?",
        (w, request["audience"], epoch),
    ):
        raise Conflict("发起请求的平台已关闭。")
    body = task.model_dump(exclude_none=True, exclude_defaults=True, exclude={"kind"})
    if slot:
        body["slot"] = slot
    adapter = ""
    if auto and (task.kind == "moment" or cover or slot):
        scope, publisher = media.space_settings(c, w)
        adapter = scope["adapter"]
        body["publisher_key"] = publisher.creative.space_account
    if task.draw:
        if auto:
            body["cover"] = cover
        origin = "requested" if request else "automatic" if auto else "manual"
        stamp = digest(
            media.scene(
                c, w, task.draw, now, origin=origin, timed=bool(slot), adapter=adapter
            )
        )
        if task.draw.preview_stamp and task.draw.preview_stamp != stamp:
            raise Conflict("绘图内容或参考图已更新，请重新预览。")
        body["drawing_sources"] = stamp
    if task.kind == "moment":
        if not task.ref and not slot:
            raise Problem("请先选择来源活动。")
        body["ref"] = task.ref
        media.public_source(c, w, task.ref, task.asset, now, adapter=adapter)
    plan_day = plan_zone = ""
    if task.kind == "plan":
        _, cfg = settings(c, w)
        plan_zone = cfg.timezone
        tz = zone(plan_zone)
        day = datetime.fromtimestamp(task.date if task.date is not None else now, tz).date()
        today = datetime.fromtimestamp(now, tz).date()
        if day < today or day > today + timedelta(days=366) or (auto and day != today):
            raise Problem("请选择今天或未来一年内的日期。")
        plan_day = day.isoformat()
        body["date"] = life._stamp(day, "00:00", plan_zone, recurring=True)
        existing = value(
            c,
            """SELECT id FROM background_task WHERE world_id=? AND kind='plan'
               AND plan_day=? AND plan_zone=? AND state IN ('ready','running')""",
            (w, plan_day, plan_zone),
        )
        if existing:
            return existing
    if auto:
        body["auto"] = True
        if task.kind == "project":
            body["latest"] = life.project_head(c, w, task.ref, now)
            if not body["latest"]:
                raise Problem("当前项目已结束或没有可继续的进展。", 409)
    if request:
        body["request"] = request
    payload = pack(body)
    job = value(
        c,
        "SELECT id FROM background_task WHERE world_id=? AND kind=? AND payload=? AND state IN ('ready','running')",
        (w, task.kind, payload),
    )
    if job:
        return job
    if auto and task.kind == "project":
        # Upgrade unclaimed work in place. A running suggestion must not
        # consume the next milestone that arrived during model inference.
        pending = value(
            c,
            """SELECT id FROM background_task WHERE world_id=? AND epoch=?
            AND kind='project' AND state='ready' AND json_extract(payload,'$.auto')=1
            AND json_extract(payload,'$.ref')=? LIMIT 1""",
            (w, epoch, task.ref),
        )
        if pending:
            c.execute(
                "UPDATE background_task SET payload=?,updated_at=?,revision=revision+1 WHERE id=?",
                (payload, now, pending),
            )
            return pending
    if (
        value(
            c,
            "SELECT count(*) FROM background_task WHERE world_id=? AND state IN ('ready','running')",
            (w,),
        )
        >= 60
    ):
        raise Problem("后台队列已满，请稍后再试。", 429)
    ident = uid()
    if task.draw:
        drawing_quota.reserve(c, ident, w, task.draw.contact, now, auto=auto)
    c.execute(
        """INSERT INTO background_task(id,world_id,epoch,kind,state,payload,created_at,updated_at,plan_day,plan_zone,plan_auto)
          VALUES(?,?,?,?,'ready',?,?,?,?,?,?)""",
        (
            ident,
            w,
            epoch,
            task.kind,
            payload,
            now,
            now,
            plan_day,
            plan_zone,
            auto and task.kind == "plan",
        ),
    )
    audit(c, w, "system" if auto else "admin", "queue." + task.kind, ident)
    return ident


def cancel(c: DB, w: str, ident: str, revision: int, now: int) -> None:
    """Discard a pending result while distinguishing potentially billed work."""
    task = one(
        c,
        """SELECT state,kind,epoch,result FROM background_task
        WHERE world_id=? AND id=? AND revision=? AND state IN ('ready','running')""",
        (w, ident, revision),
    )
    if not task:
        raise Conflict()
    if task["kind"] == "moment" and (draft := unpack(task["result"]).get("id")):
        # The worker may be verifying the account after approval. Revoke only
        # its own unedited draft, never a replacement edited by the user.
        owned = one(
            c,
            """SELECT d.revision,d.state FROM draft d JOIN creative_post p
            ON p.world_id=d.world_id AND p.draft_id=d.id
            WHERE d.world_id=? AND d.id=? AND p.automatic=1""",
            (w, draft),
        )
        if owned and owned["state"] not in ("draft", "revoked"):
            media.change_moment(
                c, w, task["epoch"], draft, owned["revision"], "revoke", now
            )
    changed(
        c.execute(
            """UPDATE background_task SET state='cancelled',reason=CASE WHEN state='running' THEN 'interrupted'
              ELSE 'cancelled' END,payload='{}',updated_at=?,revision=revision+1
             WHERE world_id=? AND id=? AND revision=? AND state IN ('ready','running')""",
            (now, w, ident, revision),
        )
    )
    c.execute(
        """UPDATE space_slot SET state='cancelled' WHERE world_id=? AND task=?
        AND state IN ('waiting','running')""",
        (w, ident),
    )
    if task["state"] == "ready":
        c.execute("DELETE FROM drawing_charge WHERE task_id=?", (ident,))
    audit(c, w, "admin", "task.cancel", ident)


def plan_due(c: DB, w: str, now: int, timezone: str) -> int:
    """Return the next local planning opportunity, with bounded daily retries."""
    start, end = day_bounds(now, timezone)
    day = datetime.fromtimestamp(now, zone(timezone)).date().isoformat()
    if value(
        c,
        """SELECT 1 FROM background_task WHERE world_id=? AND kind='plan'
           AND plan_day=? AND plan_zone=?
           AND (state IN ('ready','running','done')
                OR (state='failed' AND json_extract(result,'$.issue') IN ('coverage','invalid_output'))) LIMIT 1""",
        (w, day, timezone),
    ) or value(
        c,
        """SELECT 1 FROM life_event WHERE world_id=? AND generated=1 AND starts_at>=?
           AND starts_at<? AND status!='cancelled' LIMIT 1""",
        (w, start, end),
    ):
        return end
    attempts = rows(
        c,
        """SELECT state,updated_at FROM background_task WHERE world_id=? AND kind='plan'
           AND plan_day=? AND plan_zone=? AND plan_auto=1 AND reason!='policy_changed'
           ORDER BY updated_at DESC,created_at DESC LIMIT 3""",
        (w, day, timezone),
    )
    if len(attempts) >= 3 or (attempts and attempts[0]["state"] == "cancelled"):
        return end
    return min(end, max(now, attempts[0]["updated_at"] + 900)) if attempts else now


def cycles(c: DB, w: str, now: int) -> bool:
    """Schedule one planning pass per local day and optional end-of-day reflection.

    Args:
        c: Current transaction.
        w: World being refreshed.
        now: Current UTC epoch seconds.

    Returns:
        Whether daily planning is enabled and eligible.
    """
    _, cfg = settings(c, w)
    planning = initiative.eligible_plan(c, w, now)
    diary_due = one(
        c, "SELECT next_at,attempts FROM cycle WHERE world_id=? AND kind='diary'", (w,)
    )
    c.execute("DELETE FROM cycle WHERE world_id=?", (w,))
    if not platforms.enabled(c, w):
        return False
    if value(c, "SELECT 1 FROM dispatch_enabled WHERE world_id=?", (w,)):
        c.execute("INSERT INTO cycle VALUES(?,'initiative',?,0)", (w, now))
    for enabled, kind in (
        (planning, "plan"),
        ("diary" in cfg.features, "diary"),
    ):
        if not enabled:
            c.execute(
                """UPDATE background_task SET state='cancelled',reason='policy_changed',payload='{}',revision=revision+1
                WHERE world_id=? AND state='ready' AND kind=? AND json_extract(payload,'$.auto')=1""",
                (w, kind),
            )
            continue
        attempts = 0
        if kind == "plan":
            due = plan_due(c, w, now, cfg.timezone)
        else:
            previous, due = life.bedtimes(cfg, now)
            if (
                diary_due
                and now - previous < _DIARY_GRACE
                and (
                    diary_due["next_at"] == previous
                    or (
                        diary_due["attempts"]
                        and previous < diary_due["next_at"] < previous + _DIARY_GRACE
                    )
                )
            ):
                due, attempts = diary_due["next_at"], diary_due["attempts"]
        c.execute("INSERT INTO cycle VALUES(?,?,?,?)", (w, kind, due, attempts))
    return planning


@dataclass(slots=True)
class TickSummary:
    """Bounded scheduler results without identities or task payloads."""

    finished: int
    selections: list[tuple[str, str, str]]
    skipped: list[str] = field(default_factory=list)
    planned: list[Row] = field(default_factory=list)


def tick(c: DB, now: int, *, models: bool = True) -> TickSummary:
    """Consume due life events and recurring commitments.

    Args:
        c: Scheduler transaction.
        now: Current UTC epoch seconds.
        models: Whether additional model work may be scheduled.

    Returns:
        Diagnostics to publish only after the transaction commits.
    """
    outreach.rituals(c, now)
    finished = life.advance(c, now)
    summary = TickSummary(len(finished), initiative.consider(c, now))
    if not models:
        return summary
    space.tick(c, now)
    for scope in rows(
        c,
        """SELECT a.world_id FROM cycle a JOIN enabled_binding h USING(world_id)
             WHERE h.state='active' AND a.kind='refresh' AND a.next_at<=? ORDER BY a.next_at LIMIT 12""",
        (now,),
    ):
        if not cycles(c, scope["world_id"], now):
            summary.skipped.append("not_enabled")
    for x in rows(
        c,
        """SELECT a.*,h.epoch FROM cycle a JOIN enabled_binding h ON a.world_id=h.world_id
           WHERE a.next_at<=? AND a.kind!='refresh' AND h.state='active' ORDER BY a.next_at LIMIT 12""",
        (now,),
    ):
        w = x["world_id"]
        _, cfg = settings(c, w)
        if x["kind"] == "initiative":
            c.execute(
                "UPDATE cycle SET next_at=? WHERE world_id=? AND kind='initiative'",
                (now + 900, w),
            )
            summary.selections.extend(initiative.nominate(c, w, now))
            continue
        bedtime = None
        if x["kind"] == "plan":
            _, next_at = day_bounds(now, cfg.timezone)
        else:
            bedtime, next_at = life.bedtimes(cfg, now)
        c.execute(
            "UPDATE cycle SET next_at=?,attempts=0 WHERE world_id=? AND kind=?",
            (next_at, w, x["kind"]),
        )
        if x["kind"] == "plan":
            if not initiative.eligible_plan(c, w, now):
                c.execute("DELETE FROM cycle WHERE world_id=? AND kind='plan'", (w,))
                summary.skipped.append("not_enabled")
                continue
            due = plan_due(c, w, now, cfg.timezone)
            if due > now:
                c.execute(
                    "UPDATE cycle SET next_at=? WHERE world_id=? AND kind='plan'", (due, w)
                )
                continue
        if bedtime is None or now - bedtime < _DIARY_GRACE:
            try:
                enqueue(
                    c, w, x["epoch"], Task(kind=x["kind"], date=bedtime), now, auto=True
                )
            except Problem as exc:
                if x["kind"] == "plan":
                    summary.skipped.append("queue_rejected")
                    _, end = day_bounds(now, cfg.timezone)
                    c.execute(
                        "UPDATE cycle SET next_at=? WHERE world_id=? AND kind='plan'",
                        (min(end, now + 900), w),
                    )
                elif exc.code == 429 and now + 900 < bedtime + _DIARY_GRACE:
                    # Only a full local queue may retry. Never replay an
                    # attempted model call or extend the original sleep window.
                    c.execute(
                        "UPDATE cycle SET next_at=?,attempts=? WHERE world_id=? AND kind='diary'",
                        (now + 900, x["attempts"] + 1, w),
                    )
                continue
    for w, ident in finished:
        _, cfg = settings(c, w)
        event = need(c, "SELECT * FROM life_event WHERE world_id=? AND id=?", (w, ident))
        if event["visibility"] == "private" or event["ends_at"] < now - 86400:
            continue
        detail = unpack(event["detail"])
        creative = cfg.creative
        if (
            event["ends_at"] >= now - 7200
            and (detail.get("image") or detail.get("importance", 0) >= 70)
            and not value(
                c,
                "SELECT 1 FROM space_slot WHERE world_id=? AND event_id=? AND state='running'",
                (w, ident),
            )
        ):
            epoch = binding(c, w)["epoch"]
            drawing = False
            cover_adapter = ""
            if creative.space_account and event["visibility"] == "public":
                try:
                    scope, publisher = media.space_settings(c, w, creative.space_account)
                except Problem:
                    pass
                else:
                    policy = publisher.creative
                    if (
                        media.space_cover_allowed(c, w, event, cfg=publisher)
                        and int(digest(w, ident, "space")[:12], 16) % 100
                        < policy.space_image_probability
                        and creative_room(
                            c, w, "moment", now, policy.space_daily, publisher.timezone
                        )
                    ):
                        cover_adapter, creative = scope["adapter"], policy
            space_cover = bool(cover_adapter)
            if space_cover or (
                creative.auto_draw
                and (detail.get("image") or detail.get("importance", 0) >= 80)
            ):
                try:
                    rev, image_cfg = drawing_config(c, w)
                    if (
                        image_cfg.base
                        and image_cfg.model
                        and creative_room(
                            c, w, "images", now, creative.draw_daily, cfg.timezone
                        )
                    ):
                        enqueue(
                            c,
                            w,
                            epoch,
                            Task(
                                kind="images",
                                draw=media.Drawing(
                                    title=event["milestone"][:120],
                                    scene=space.cover_scene(
                                        c,
                                        w,
                                        now,
                                        event["facts"] or event["milestone"],
                                        adapter=cover_adapter,
                                    )
                                    if space_cover
                                    else (event["facts"] or event["milestone"])[:3000],
                                    event=ident,
                                    mode="第一视角",
                                    brief=True,
                                    revision=rev,
                                ),
                            ),
                            now,
                            auto=True,
                            cover=space_cover,
                        )
                        creative_reserve(c, w, ident, "images", now)
                        drawing = True
                except Problem:
                    pass
            if not (drawing and space_cover):
                offer_space(c, w, epoch, ident, now)
        for kind, ref in (("feeling", ident), ("project", event["project_id"])):
            if ref and kind in cfg.features:
                if kind == "feeling" and event["ends_at"] + life.MOOD_SECONDS <= now:
                    continue
                try:
                    enqueue(
                        c,
                        w,
                        binding(c, w)["epoch"],
                        Task(kind=kind, ref=ref),
                        now,
                        auto=True,
                    )
                except Problem:
                    continue
    if any(action in ("offer", "wait", "next_chat") for action, _, _ in summary.selections):
        summary.planned = rows(
            c,
            """SELECT j.id,k.kind,j.state,j.next_at,j.expires_at,k.event_id,k.reason,w.timezone
            FROM candidate k JOIN job j ON j.world_id=k.world_id AND j.id=k.job_id
            JOIN world w ON w.id=j.world_id WHERE k.created_at=? AND j.origin='life'
            AND k.kind!='group_reply' ORDER BY j.next_at LIMIT 24""",
            (now,),
        )
    return summary


def creative_room(c: DB, w: str, kind: str, now: int, limit: int, timezone: str) -> bool:
    start, end = day_bounds(now, timezone)
    if kind == "moment":
        limit -= value(
            c,
            "SELECT count(*) FROM space_slot WHERE world_id=? AND day=? AND state!='cancelled'",
            (w, datetime.fromtimestamp(now, zone(timezone)).date().isoformat()),
        )
    if kind == "images":
        return (
            value(
                c,
                "SELECT count(*) FROM drawing_charge WHERE world_id=? AND mode='auto' AND created_at>=? AND created_at<?",
                (w, start, end),
            )
            < limit
        )
    return (
        value(
            c,
            "SELECT count(*) FROM creative_activity WHERE world_id=? AND kind=? AND created_at>=? AND created_at<?",
            (w, kind, start, end),
        )
        < limit
    )


def creative_reserve(c: DB, w: str, event: str, kind: str, now: int) -> None:
    c.execute(
        "INSERT OR IGNORE INTO creative_activity VALUES(?,?,?,?)", (w, event, kind, now)
    )


def offer_space(
    c: DB, w: str, epoch: int, event: str, now: int, asset: str = "", *, account: str = ""
) -> None:
    """Queue one post for an eligible public activity."""
    try:
        _, cfg = media.space_settings(c, w)
    except Problem:
        return
    policy = cfg.creative
    if account and policy.space_account != account:
        return
    if not (policy.auto_space and "public_wall" in cfg.features):
        return
    if not creative_room(c, w, "moment", now, policy.space_daily, cfg.timezone):
        return
    if value(
        c,
        """SELECT 1 FROM creative_activity WHERE world_id=? AND event_id=? AND kind='moment'
           UNION ALL SELECT 1 FROM space_slot WHERE world_id=? AND event_id=?
              AND (state!='cancelled' OR task!='' OR draft_id!='') LIMIT 1""",
        (w, event, w, event),
    ):
        return
    try:
        enqueue(c, w, epoch, Task(kind="moment", ref=event, asset=asset), now, auto=True)
    except Problem:
        return
    creative_reserve(c, w, event, "moment", now)


def report(summary: TickSummary) -> None:
    """Log committed life and proactive decisions without exposing their sources.

    Args:
        summary: Results returned by the scheduler's completed write.
    """
    if summary.finished:
        logger.debug(
            "Yunqi life advanced completed=%d evaluations=%d",
            summary.finished,
            len(summary.selections),
        )
    for reason in summary.skipped:
        if count := aggregate("plan.skip." + reason, 300):
            log = logger.warning if reason == "queue_rejected" else logger.info
            log("Yunqi planning skipped reason=%s count=%d", reason, count)
    for action, reason, basis in summary.selections:
        if action not in ("offer", "wait", "drop", "next_chat"):
            action = "other"
        reason = reason if reason in REASONS else "other"
        basis = basis if basis in REASONS else "none"
        if count := aggregate(f"initiative.{action}.{reason}.{basis}"):
            logger.info(
                "Yunqi proactive selection action=%s reason=%s basis=%s count=%d",
                action,
                reason,
                basis,
                count,
            )
    for plan in summary.planned:
        if aggregate("initiative.plan." + plan["id"], 300):
            tz = zone(plan["timezone"])
            logger.info(
                "Yunqi proactive scheduled job=%s kind=%s source=%s state=%s due=%s expires=%s reason=%s",
                plan["id"][:8],
                plan["kind"],
                "life_event" if plan["event_id"] else "dialogue",
                plan["state"],
                datetime.fromtimestamp(plan["next_at"], tz).isoformat(timespec="minutes"),
                datetime.fromtimestamp(plan["expires_at"], tz).isoformat(
                    timespec="minutes"
                ),
                plan["reason"],
            )


def next_wake(c: DB, now: int, models: bool) -> int:
    """Skip idle worlds instead of issuing periodic full-table scans."""
    queries = [
        "SELECT j.next_at FROM job j JOIN enabled_binding h USING(world_id) WHERE j.state IN ('ready','waiting') AND h.state='active' ORDER BY j.next_at LIMIT 1",
        "SELECT lease_until FROM job WHERE state='running' ORDER BY lease_until LIMIT 1",
        "SELECT next_at FROM share_intent i JOIN enabled_binding h USING(world_id) WHERE next_at IS NOT NULL AND h.state='active' ORDER BY next_at LIMIT 1",
        "SELECT next_tick FROM life_event JOIN enabled_binding h USING(world_id) WHERE next_tick IS NOT NULL AND h.state='active' ORDER BY next_tick LIMIT 1",
        "SELECT m.schedule_at FROM commitment m JOIN enabled_binding h USING(world_id) JOIN contact t ON t.world_id=m.world_id AND t.id=m.contact_id JOIN conversation_layers s ON s.world_id=t.world_id AND s.audience_id=t.audience_id WHERE m.state='active' AND schedule_at IS NOT NULL AND h.state='active' AND s.delivery=1 ORDER BY schedule_at LIMIT 1",
        "SELECT schedule_at FROM draft WHERE state='scheduled' ORDER BY schedule_at LIMIT 1",
    ]
    if models:
        queries.append(
            "SELECT next_at FROM cycle JOIN enabled_binding USING(world_id) WHERE state='active' ORDER BY next_at LIMIT 1"
        )
    times = [value(c, q) for q in queries]
    if models:
        times.append(
            value(
                c,
                "SELECT min(next_at) FROM space_slot WHERE state IN ('waiting','running') AND next_at>?",
                (now,),
            )
        )
    return min(now + 60, *(t if t is not None else now + 60 for t in times))


class Work:
    """Separate generation and character tasks so a long image call cannot block scheduling."""

    def __init__(self, runtime: Any):
        self.rt = runtime
        self.db = runtime.db
        self.planner = Planner(self.db, runtime.providers, runtime.identity)
        self.signals = [asyncio.Event(), asyncio.Event()]
        self.active: dict[str, asyncio.Task] = {}

    def wake(self) -> None:
        """Signal both workers without allocating an extra pending task."""
        for signal in self.signals:
            signal.set()

    async def worker(self, images: bool) -> None:
        """Claim, execute, and finalize isolated jobs with a single compare-and-swap each."""
        signal = self.signals[int(images)]
        unstarted: tuple[str, int] | None = None

        def claim(c: DB):
            nonlocal unstarted
            j = one(
                c,
                """SELECT t.* FROM background_task t JOIN binding_head h ON t.world_id=h.world_id AND t.epoch=h.epoch
                WHERE t.state='ready' AND h.state='active' AND (t.kind='images')=? ORDER BY t.created_at LIMIT 1""",
                (images,),
            )
            if not j:
                return None
            changed(
                c.execute(
                    "UPDATE background_task SET state='running',updated_at=?,revision=revision+1 WHERE id=? AND state='ready'",
                    (clock(), j["id"]),
                )
            )
            unstarted = (j["id"], j["revision"] + 1)
            return j

        async def perform(task: Row):
            nonlocal unstarted
            unstarted = None
            await self._perform(task)

        while self.rt.running:
            await signal.wait()
            signal.clear()
            if self.rt.model_guard():
                if not images and (count := aggregate("work.paused", 300)):
                    logger.debug(
                        "Yunqi background queue paused reason=model_paused wakes=%d", count
                    )
                continue
            try:
                while (
                    self.rt.running
                    and not self.rt.model_guard()
                    and (j := await self.db.write(claim))
                ):
                    child = asyncio.create_task(perform(j), name="yunqi:background")
                    self.active[j["id"]] = child
                    try:
                        await child
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():
                            raise
                    finally:
                        self.active.pop(j["id"], None)
                        self.rt.wake.set()
            except asyncio.CancelledError:
                # The writer completes its transaction before surfacing a
                # cancellation. Requeue only if the child never started.
                if unstarted is not None:
                    await self.db.write(
                        lambda c: (
                            c.execute(
                                """UPDATE background_task SET state='ready',updated_at=?,revision=revision+1
                        WHERE id=? AND revision=? AND state='running'""",
                                (clock(), *unstarted),
                            ).rowcount
                        )
                    )
                raise
            except Exception:
                if count := aggregate("work.interrupted"):
                    logger.warning("Yunqi background queue interrupted count=%d", count)

    async def _perform(self, j: Row) -> None:
        started = time.monotonic()
        w, epoch, kind, ident = j["world_id"], j["epoch"], j["kind"], j["id"]
        data = unpack(j["payload"])
        status, reason, result = "done", "", {}
        label = kind if kind in get_args(TaskKind) else "other"
        origin = "auto" if data.get("auto") else "manual"
        code = ""
        logger.debug("Yunqi background started task=%s origin=%s", label, origin)
        if kind == "plan":
            logger.info(
                "Yunqi daily planning started task=%s date=%s zone=%s origin=%s",
                ident[:8],
                j["plan_day"],
                j["plan_zone"],
                origin,
            )

        def current(c: DB):
            binding(c, w, epoch)
            adapter = ""
            if data.get("auto") and not platforms.enabled(c, w):
                raise Conflict("当前角色没有启用平台，已暂停自动任务。")
            if data.get("request") and not value(
                c,
                "SELECT 1 FROM enabled_audience WHERE world_id=? AND audience_id=? AND epoch=?",
                (w, data["request"]["audience"], epoch),
            ):
                raise Conflict("发起请求的平台已关闭。")
            if kind == "plan" and j["plan_day"]:
                _, cfg = settings(c, w)
                today = (
                    datetime.fromtimestamp(clock(), zone(cfg.timezone)).date().isoformat()
                )
                if cfg.timezone != j["plan_zone"] or j["plan_day"] < today:
                    raise Conflict("日程日期或角色时区已变化。")
            if data.get("auto"):
                if kind == "moment" or data.get("cover") or data.get("slot"):
                    scope, cfg = media.space_settings(c, w)
                    adapter = scope["adapter"]
                    if (
                        data.get("publisher_key")
                        and data["publisher_key"] != cfg.creative.space_account
                    ):
                        raise Conflict("空间发布账号已变更。")
                else:
                    _, cfg = settings(c, w)
                if data.get("slot"):
                    space.require_slot(c, w, data["slot"], clock())
                    required = True
                elif kind == "plan":
                    required = initiative.eligible_plan(c, w, clock())
                elif kind == "images":
                    required = cfg.creative.auto_draw
                    if data.get("cover"):
                        event = one(
                            c,
                            "SELECT * FROM life_event WHERE world_id=? AND id=?",
                            (w, data.get("draw", {}).get("event")),
                        )
                        required = media.space_cover_allowed(c, w, event, cfg=cfg)
                elif kind == "moment":
                    required = (
                        cfg.creative.auto_space
                        and "public_wall" in cfg.features
                        and cfg.creative.space_account
                    )
                else:
                    required = kind in cfg.features
                if not required:
                    raise Problem("已停用对应生活任务或未保留相关许可。", 409)
            need(
                c, "SELECT 1 FROM background_task WHERE id=? AND state='running'", (ident,)
            )

            return adapter

        try:
            endpoint = await self.db.read(current)
            umo = "" if endpoint else await self.rt.session(w, epoch)
            if data.get("auto"):
                target = await self.db.read(lambda c: Target.from_row(binding(c, w, epoch)))
                if (
                    not self.rt.identity.inventoried
                    or self.rt.identity.source != target.host_key
                    or not self.rt.identity.personas.get(target.persona_name)
                    or self.rt.identity.personas[target.persona_name].key
                    != target.persona_key
                ):
                    code = "persona_unverified"
                    raise Problem("当前人设待核实，未启动自动规划。", 409)
            if kind == "images":
                drawing = media.Drawing.model_validate(data["draw"])
                result = await self.rt.images.draw(j, drawing, umo, endpoint=endpoint)
                if (
                    data.get("auto")
                    and drawing.event
                    and not data.get("slot")
                    and data.get("cover", True)
                ):

                    def follow(c: DB):
                        current(c)
                        cfg = settings(c, w, adapter=endpoint)[1].creative
                        cover = (
                            result["ids"][0]
                            if cfg.space_image
                            and cfg.space_image_probability
                            and result["ids"]
                            else ""
                        )
                        if (
                            cover
                            and media.asset(c, w, cover, clock())["visibility"] != "public"
                        ):
                            cover = ""
                        offer_space(
                            c,
                            w,
                            epoch,
                            drawing.event,
                            clock(),
                            cover,
                            account=data.get("publisher_key", ""),
                        )

                    await self.db.write(follow)
            elif kind == "moment":
                source = await self.db.read(
                    lambda c: media.public_source(
                        c, w, data["ref"], data.get("asset", ""), clock(), adapter=endpoint
                    )
                )
                at = clock()
                ctx = await self.db.read(
                    lambda c: space.context(c, w, at, adapter=endpoint)
                )
                target = await self.db.read(lambda c: Target.from_row(binding(c, w, epoch)))
                fields = {**source["fields"], "context": ctx}
                fields["public_voice"] += "\n" + public_voice(
                    target.persona_name, self.rt.identity.persona(target)
                )
                line = await self.rt.providers.run(
                    w,
                    kind,
                    fields,
                    epoch=epoch,
                    umo=umo,
                    endpoint=endpoint,
                    check=current,
                    validate_output=lambda result: media.check_public_body(result["text"]),
                )
                if not line["text"]:
                    raise Problem("公开素材不足，没有生成动态。", 422)

                def save(c: DB):
                    current(c)
                    if media.public_source(
                        c, w, data["ref"], data.get("asset", ""), clock(), adapter=endpoint
                    ) != source or ctx != space.context(c, w, at, adapter=endpoint):
                        raise Conflict()
                    creative = settings(c, w, adapter=endpoint)[1].creative
                    draft_id = media.draft(
                        c,
                        w,
                        media.Moment(
                            body=line["text"],
                            event=data["ref"],
                            asset=data.get("asset", ""),
                            visibility=creative.space_visibility
                            if data.get("auto")
                            else "public",
                            target="qzone" if data.get("auto") else "wall",
                            publisher_key=creative.space_account
                            if data.get("auto")
                            else "",
                        ),
                        clock(),
                    )

                    if data.get("slot"):
                        changed(
                            c.execute(
                                "UPDATE space_slot SET draft_id=?,attempts=0 WHERE world_id=? AND day=? AND task=?",
                                (draft_id, w, data["slot"], ident),
                            )
                        )
                    return draft_id

                result = {"id": await self.db.write(save)}
                if data.get("auto"):
                    from ..services.creative import schedule

                    scheduled = await schedule(
                        self.rt, w, epoch, result["id"], automatic=True, task_id=ident
                    )
                    if not scheduled and not data.get("slot"):
                        reason = "动态已保存，未排期。请检查发布账号和外发设置，再到创作空间排期。"
            else:
                result = await self.planner.run(w, epoch, kind, data, umo, check=current)
                if result.get("skipped"):
                    reason = result.pop("reason")
        except asyncio.CancelledError:
            status, reason = "unknown", "interrupted"
            code = "interrupted"
            raise
        except Problem as exc:
            status, reason = "failed", exc.message
            if (
                isinstance(exc, IncompletePlan)
                or getattr(exc, "reason", "") == "plan_coverage"
            ):
                result = {"issue": "coverage"}
            elif exc.code == 422 and (
                kind == "moment" or (kind == "plan" and data.get("auto"))
            ):
                # Inference already exhausted its own attempt policy. Preserve
                # the terminal reason when the original task payload is erased.
                result = {"issue": "invalid_output"}
            # User-facing problem messages can include private context.
            code = code or {
                403: "permission",
                404: "source_missing",
                409: "state_changed",
                422: "invalid_output",
                429: "quota",
                503: "service_unavailable",
            }.get(exc.code, "rejected")
            if (
                kind == "images"
                and exc.code != 422
                and await self.db.read(
                    lambda c: value(
                        c, "SELECT reason FROM background_task WHERE id=?", (ident,)
                    )
                )
                == "requested"
            ):
                status = "unknown"
        except Exception:
            code = "unexpected"
            status, reason = (
                ("unknown" if kind == "images" else "failed"),
                "服务未返回可核实的结果，请检查服务状态。",
            )
        finally:

            def finish(c: DB):
                committed = c.execute(
                    """UPDATE background_task SET state=?,reason=?,payload='{}',result=?,updated_at=?,
              revision=revision+1 WHERE id=? AND state='running'""",
                    (status, reason[:220], pack(result), clock(), ident),
                ).rowcount
                if (
                    kind == "images"
                    and committed
                    and data.get("auto")
                    and not data.get("slot")
                    and data.get("cover", True)
                    and status != "done"
                ):
                    event = data.get("draw", {}).get("event")
                    if event:
                        offer_space(
                            c,
                            w,
                            epoch,
                            event,
                            clock(),
                            account=data.get("publisher_key", ""),
                        )
                if kind == "plan" and committed:
                    c.execute(
                        """INSERT INTO cycle VALUES(?,'refresh',0,0)
                           ON CONFLICT(world_id,kind) DO UPDATE SET next_at=0""",
                        (w,),
                    )
                return committed

            committed = await self.db.write(finish)
            if committed and kind == "images" and data.get("request") and status == "done":
                from ..services.creative import deliver_images

                submitted = False
                try:
                    # A platform can lose its acknowledgement after accepting
                    # an image. Keep the artwork and never retry that handoff.
                    async with asyncio.timeout(_IMAGE_RETURN_TIMEOUT):
                        submitted = await deliver_images(self.rt, w, epoch, data, result)
                except Exception:
                    logger.warning("Yunqi requested image delivery was interrupted")
                finally:
                    if not submitted:
                        await self.db.write(
                            lambda c: (
                                c.execute(
                                    """UPDATE background_task SET reason=?,updated_at=?,revision=revision+1
                              WHERE world_id=? AND id=? AND state='done'""",
                                    (
                                        "作品已保存，未确认是否已发到原会话。请在创作空间查看。",
                                        clock(),
                                        w,
                                        ident,
                                    ),
                                ).rowcount
                            )
                        )
            duration = round((time.monotonic() - started) * 1000)
            if not committed:
                logger.debug("Yunqi background result superseded task=%s", label)
            elif count := aggregate(f"work.{label}.{origin}.{status}.{code}"):
                if status == "done":
                    items = result.get(
                        "count",
                        len(result["ids"]) if "ids" in result else int("id" in result),
                    )
                    logger.info(
                        "Yunqi background completed task=%s origin=%s last_items=%d elapsed_ms=%d count=%d",
                        label,
                        origin,
                        items,
                        duration,
                        count,
                    )
                else:
                    log = (
                        logger.info
                        if code in ("permission", "state_changed", "quota")
                        else logger.warning
                    )
                    log(
                        "Yunqi background stopped task=%s origin=%s result=%s reason=%s elapsed_ms=%d count=%d",
                        label,
                        origin,
                        status,
                        code,
                        duration,
                        count,
                    )
