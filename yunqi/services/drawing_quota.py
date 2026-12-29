"""Apply drawing limits to logical jobs, independently of model retries."""

from collections.abc import Iterator
from contextlib import contextmanager

from ..domain.core import Problem, Row, day_bounds, pack
from ..domain.policy import access
from ..storage.database import DB, rows, value


@contextmanager
def release_cancelled(c: DB, w: str = "") -> Iterator[None]:
    """Release only drawings cancelled before claim in the caller's transaction.

    Args:
        c: The same writer used to invalidate the affected tasks.
        w: Affected role, or all roles during startup recovery.
    """
    pending = [
        row["id"]
        for row in rows(
            c,
            """SELECT id FROM background_task WHERE state='ready' AND kind='images'
               AND (?='' OR world_id=?)""",
            (w, w),
        )
    ]
    yield
    if pending:
        c.execute(
            """DELETE FROM drawing_charge WHERE task_id IN (SELECT value FROM json_each(?))
               AND EXISTS (SELECT 1 FROM background_task t WHERE t.id=drawing_charge.task_id
                   AND t.state='cancelled')""",
            (pack(pending),),
        )


def snapshot(c: DB, now: int) -> Row:
    """Read the current budgets and charges for the installation's local day."""
    from . import preferences

    stored = preferences._read(c)
    cfg = stored[1] if stored else preferences.Preferences()
    begin, end = day_bounds(now, cfg.timezone)
    counts = {"auto": 0, "requested": 0}
    for row in rows(
        c,
        "SELECT mode,count(*) AS n FROM drawing_charge WHERE created_at>=? AND created_at<? GROUP BY mode",
        (begin, end),
    ):
        counts[row["mode"]] = row["n"]
    return {
        "limits": cfg.drawing_limits.model_dump(),
        "timezone": cfg.timezone,
        "start": begin,
        "end": end,
        "used": {**counts, "total": sum(counts.values())},
    }


def reserve(c: DB, task: str, w: str, contact: str, now: int, *, auto: bool) -> None:
    """Reserve one accepted drawing job before it enters the worker queue."""
    quota = snapshot(c, now)
    limits, used = quota["limits"], quota["used"]
    mode = "auto" if auto else "requested"
    if limits["total"] >= 0 and used["total"] >= limits["total"]:
        raise Problem("已达到全局每日绘图总量。", 429)
    if limits[mode] >= 0 and used[mode] >= limits[mode]:
        raise Problem(
            "已达到全局每日" + ("自主绘图" if auto else "按要求绘图") + "上限。", 429
        )
    audience = None
    if contact:
        ctx = access(c, w, contact, now)
        audience = ctx.contact["audience_id"]
        # A group is one conversation regardless of which member requested it.
        if ctx.contact["kind"] == "group" and ctx.contact["person_id"]:
            ctx = access(c, w, audience, now)
        cap = ctx.rules.draw_auto_limit if auto else ctx.rules.draw_requested_limit
        if cap is None:
            cap = limits["session_" + mode]
        if cap >= 0:
            count = value(
                c,
                """SELECT count(*) FROM drawing_charge
                WHERE world_id=? AND audience_id=? AND mode=? AND created_at>=? AND created_at<?""",
                (w, audience, mode, quota["start"], quota["end"]),
            )
            if count >= cap:
                raise Problem("当前会话已达到每日绘图上限。", 429)
    c.execute(
        "INSERT INTO drawing_charge VALUES(?,?,?,?,?)", (task, w, audience, mode, now)
    )
