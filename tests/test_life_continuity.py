"""Local-clock and prerequisite regressions for the life simulator."""

import asyncio
from contextlib import closing
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.domain.core import Conflict, Problem, Target, day_bounds, pack, unpack, zone
from yunqi.domain.outputs import parse
from yunqi.domain.settings import (
    _PREVIOUS_PLAN_PREFERENCE,
    DEFAULT_PLAN_PREFERENCE,
    Anchor,
    WorldConfig,
)
from yunqi.jobs import background
from yunqi.services import life, planner
from yunqi.storage.database import Database, migrate, need, rows, value

ROLE = Target("test", "local", "instance", "bot", "stable", "云")
TZ = "Asia/Shanghai"
NOW = int(datetime(2026, 1, 3, 0, 45, tzinfo=zone(TZ)).timestamp())


def test_prerequisites_complete_before_adjacent_activities(tmp_path):
    """Existing activities can become dependants of a later-created prerequisite."""
    with closing(migrate(tmp_path / "schedule.sqlite")) as c:
        w = create_active(c, ROLE, "", TZ, NOW)
        child = life.Event(title="装帧", start=NOW + 180, end=NOW + 300)
        second = life.event(c, w, child, NOW)
        first = life.event(
            c, w, life.Event(title="裁纸", start=NOW + 60, end=NOW + 180), NOW
        )
        life.event(
            c,
            w,
            child.model_copy(update={"id": second, "revision": 1, "depends_on": first}),
            NOW,
        )
        life.advance(c, NOW + 70)
        assert life.advance(c, NOW + 180) == [(w, first)]
        assert value(c, "SELECT status FROM life_event WHERE id=?", (second,)) == "ongoing"
        cfg = WorldConfig(
            travel_minutes=20,
            anchors=[Anchor(title="值班", location="门店", start="00:05", end="01:30")],
        )
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (pack(cfg.model_dump()), w),
        )
        _, tomorrow = day_bounds(NOW, TZ)
        with pytest.raises(Problem, match="路程"):
            life.event(
                c,
                w,
                life.Event(
                    title="收拾画具",
                    start=tomorrow - 1200,
                    end=tomorrow - 300,
                    location="画室",
                ),
                NOW,
            )


def test_one_day_plan_and_after_midnight_diary_use_role_dates(tmp_path):
    """Planning covers only the selected date. A late bedtime includes the preceding evening."""

    async def generate(_world, slot, fields, **kwargs):
        if slot == "plan":
            dates = [v for v in fields["constraints"] if isinstance(v, dict) and "day" in v]
            assert len(dates) == 1 and "2026-01-03" in str(dates[0])
            assert "初次登台" in str(dates[0])
            assert "画室开张" not in str(fields) and "2026-01-04" not in str(fields)
            assert any(
                isinstance(v, dict) and v.get("生成倾向") for v in fields["constraints"]
            )
            return {
                "items": [
                    {
                        "project": None,
                        "activity": "起居早餐",
                        "start": "07:30",
                        "end": "08:30",
                    },
                    {"project": None, "activity": "看书", "start": "08:45", "end": "09:55"},
                    {"project": "p1", "activity": "配色", "start": "10:00", "end": "10:30"},
                    {"project": None, "activity": "家务", "start": "10:40", "end": "11:50"},
                    {"project": None, "activity": "午餐", "start": "12:20", "end": "13:20"},
                    {"project": "p1", "activity": "上色", "start": "14:00", "end": "14:30"},
                    {"project": None, "activity": "练习", "start": "14:45", "end": "17:30"},
                    {"project": None, "activity": "晚饭", "start": "17:45", "end": "19:10"},
                    {
                        "project": None,
                        "activity": "兴趣阅读",
                        "start": "19:30",
                        "end": "21:20",
                    },
                    {"project": None, "activity": "休息", "start": "21:30", "end": "23:30"},
                ]
            }
        assert slot == "diary" and [e[1] for e in fields["events"]] == ["试色", "收拾画具"]
        return {"text": "试了新颜色，洗好画笔。", "refs": ["e0", "e1"]}

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW)
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (pack({"sleep": "00:45"}), w),
        )
        for title, day in (("初次登台", 3), ("画室开张", 4)):
            when = int(datetime(2025, 1, day, tzinfo=zone(TZ)).timestamp())
            life.note(c, w, life.Note(title=title, kind="anniversary", at=when))
        project = life.project(c, w, life.Project(title="水彩课"), NOW)
        noon = life._stamp(date(2026, 1, 3), "12:00", TZ)
        life.event(
            c, w, life.Event(title="铺纸", project=project, start=noon, end=noon + 900), NOW
        )
        for title, delta in (("试色", 7200), ("收拾画具", 300)):
            life.event(
                c,
                w,
                life.Event(
                    title=title, start=NOW - delta - 300, end=NOW - delta, status="finished"
                ),
                NOW,
            )
        return w

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(seed)
            process = planner.Planner(db, SimpleNamespace(run=generate), now=lambda: NOW)
            result = await process.run(w, 1, "plan", {}, "")
            assert result["count"] == 10
            assert (
                await db.read(
                    lambda c: value(
                        c,
                        """SELECT e.milestone FROM life_event e JOIN event_dependency d
                       ON e.id=d.depends_on AND e.world_id=d.world_id WHERE d.event_id=?""",
                        (result["ids"][5],),
                    )
                )
                == "铺纸"
            )
            await process.run(w, 1, "diary", {"auto": True}, "")
            assert (
                await db.read(
                    lambda c: value(c, "SELECT title FROM life_note WHERE kind='diary'")
                )
                == "01 月 02 日 · 日记"
            )
        finally:
            await db.close()

    asyncio.run(run())


@pytest.mark.asyncio
@pytest.mark.parametrize("has_event", [False, True])
async def test_empty_daily_review_is_not_a_failed_or_retried_task(
    tmp_path, monkeypatch, has_event
):
    """No source or an explicit abstention skips only automatic diary entries."""
    db = Database(tmp_path)
    await db.open()
    calls = []

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW - 3600)
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (pack({"features": ["diary"], "sleep": "00:45"}), w),
        )
        if has_event:
            life.event(
                c,
                w,
                life.Event(
                    title="整理书架", start=NOW - 1800, end=NOW - 1200, status="finished"
                ),
                NOW - 60,
            )
        background.cycles(c, w, NOW - 60)
        background.tick(c, NOW)
        c.execute("UPDATE background_task SET state='running' WHERE kind='diary'")
        return need(c, "SELECT * FROM background_task WHERE kind='diary'")

    async def generate(_world, slot, fields, **kwargs):
        calls.append(slot)
        return parse(slot, '{"text":"","refs":[]}', fields)

    async def session(*_):
        return ""

    try:
        monkeypatch.setattr(background, "clock", lambda: NOW)
        job = await db.write(seed)
        identity = SimpleNamespace(
            inventoried=True,
            source=ROLE.host_key,
            personas={ROLE.persona_name: SimpleNamespace(key=ROLE.persona_key)},
            persona=lambda _: "",
        )
        worker = background.Work(
            SimpleNamespace(
                db=db,
                identity=identity,
                session=session,
                providers=SimpleNamespace(run=generate),
            )
        )
        worker.planner.now = lambda: NOW
        await worker._perform(job)
        await db.write(lambda c: background.tick(c, NOW + 60))
        [row] = await db.read(
            lambda c: rows(c, "SELECT * FROM background_task WHERE kind='diary'")
        )
        assert row["state"] == "done" and row["reason"]
        assert unpack(row["result"]) == {"count": 0, "skipped": True}
        assert calls == (["diary"] if has_event else [])
        assert not await db.read(lambda c: value(c, "SELECT 1 FROM life_note"))
        with pytest.raises(Problem, match="没有"):
            await worker.planner.run(job["world_id"], job["epoch"], "diary", {}, "")
    finally:
        await db.close()


def test_daily_plan_queues_at_midnight_and_catches_up_without_contacts(tmp_path):
    """A role can plan while asleep, with no route, once per local day."""
    with closing(migrate(tmp_path / "schedule.sqlite")) as c:
        w = create_active(c, ROLE, "", TZ, NOW)
        start, end = day_bounds(NOW, TZ)
        assert background.cycles(c, w, NOW)
        assert (
            value(c, "SELECT next_at FROM cycle WHERE world_id=? AND kind='plan'", (w,))
            == NOW
        )
        background.tick(c, NOW)
        job = c.execute("SELECT * FROM background_task WHERE kind='plan'").fetchone()
        assert job["plan_day"] == "2026-01-03" and job["plan_auto"] == 1
        assert job["plan_zone"] == TZ
        assert (
            background.enqueue(c, w, 1, background.Task(kind="plan", date=start), NOW)
            == job["id"]
        )
        c.execute(
            "UPDATE background_task SET state='failed',updated_at=? WHERE id=?",
            (NOW, job["id"]),
        )
        assert background.plan_due(c, w, NOW, TZ) == NOW + 900
        for issue in ("coverage", "invalid_output"):
            c.execute(
                "UPDATE background_task SET result=? WHERE id=?",
                (pack({"issue": issue}), job["id"]),
            )
            assert background.plan_due(c, w, NOW, TZ) == end
        retry = background.enqueue(c, w, 1, background.Task(kind="plan"), NOW + 1)
        assert retry != job["id"]
        background.cancel(c, w, retry, 1, NOW + 2)
        c.execute("UPDATE background_task SET state='done' WHERE id=?", (job["id"],))
        assert background.plan_due(c, w, NOW, TZ) == end
        assert background.plan_due(c, w, end, TZ) == end
        background.tick(c, end)
        assert (
            value(
                c,
                "SELECT count(*) FROM background_task WHERE kind='plan' AND plan_day='2026-01-04'",
            )
            == 1
        )


def test_regeneration_protects_manual_and_locked_events(tmp_path):
    """Only replaceable generated activities are removed, after valid generation."""

    def hour(h):
        return life._stamp(date(2026, 1, 3), h, TZ)

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW)

        def add(title, start, end, *, automatic=True, locked=False):
            return life.event(
                c,
                w,
                life.Event(title=title, start=hour(start), end=hour(end), locked=locked),
                NOW,
                automatic=automatic,
            )

        replace = add("原计划", "08:30", "09:00")
        manual = add("用户安排", "09:30", "10:00", automatic=False)
        locked = add("固定预约", "11:00", "12:00", locked=True)
        edited = add("待编辑活动", "13:00", "14:00")
        old = life.event_data(
            dict(c.execute("SELECT * FROM life_event WHERE id=?", (edited,)).fetchone())
        )
        life.event(c, w, life.Event.model_validate({**old, "title": "用户修改"}), NOW)
        return w, (replace, manual, locked, edited)

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            w, (replace, manual, locked, edited) = await db.write(seed)

            async def invalid(*args, **kwargs):
                return {
                    "items": [
                        {
                            "project": None,
                            "activity": "冲突活动",
                            "start": "09:40",
                            "end": "09:55",
                        }
                    ]
                }

            process = planner.Planner(db, SimpleNamespace(run=invalid), now=lambda: NOW)
            with pytest.raises(Problem):
                await process.run(w, 1, "plan", {"regenerate": True}, "")
            assert (
                await db.read(
                    lambda c: value(
                        c, "SELECT status FROM life_event WHERE id=?", (replace,)
                    )
                )
                == "planned"
            )

            async def sparse(*args, **kwargs):
                return {
                    "items": [
                        {
                            "project": None,
                            "activity": "新计划",
                            "start": "08:30",
                            "end": "09:00",
                        }
                    ]
                }

            process.providers.run = sparse
            with pytest.raises(planner.IncompletePlan):
                await process.run(w, 1, "plan", {"regenerate": True}, "")
            assert (
                await db.read(
                    lambda c: value(
                        c, "SELECT status FROM life_event WHERE id=?", (replace,)
                    )
                )
                == "planned"
            )

            async def valid(*args, **kwargs):
                return {
                    "items": [
                        {
                            "project": None,
                            "activity": "早餐",
                            "start": "07:30",
                            "end": "08:30",
                        },
                        {
                            "project": None,
                            "activity": "新计划",
                            "start": "08:30",
                            "end": "09:15",
                        },
                        {
                            "project": None,
                            "activity": "整理家务",
                            "start": "10:00",
                            "end": "10:50",
                        },
                        {
                            "project": None,
                            "activity": "午休",
                            "start": "12:00",
                            "end": "12:45",
                        },
                        {
                            "project": None,
                            "activity": "工作",
                            "start": "14:00",
                            "end": "16:00",
                        },
                        {
                            "project": None,
                            "activity": "买菜做饭",
                            "start": "16:15",
                            "end": "17:30",
                        },
                        {
                            "project": None,
                            "activity": "晚饭",
                            "start": "17:45",
                            "end": "19:00",
                        },
                        {
                            "project": None,
                            "activity": "和朋友聊天",
                            "start": "19:30",
                            "end": "20:30",
                        },
                        {
                            "project": None,
                            "activity": "读书休息",
                            "start": "20:45",
                            "end": "22:45",
                        },
                    ]
                }

            process.providers.run = valid
            result = await process.run(w, 1, "plan", {"regenerate": True}, "")
            assert result["count"] == 9
            statuses = await db.read(
                lambda c: [
                    value(c, "SELECT status FROM life_event WHERE id=?", (i,))
                    for i in (replace, manual, locked, edited)
                ]
            )
            assert statuses == ["cancelled", "planned", "planned", "planned"]
        finally:
            await db.close()

    asyncio.run(run())


def test_daily_plan_adapts_to_remaining_waking_hours(tmp_path):
    """Late generation accepts a few naturally long activities in the remaining day."""
    now = int(datetime(2026, 1, 3, 21, 0, tzinfo=zone(TZ)).timestamp())

    async def generate(_world, slot, fields, **kwargs):
        assert slot == "plan"
        guidance = next(
            v for v in fields["constraints"] if isinstance(v, dict) and "生成密度" in v
        )
        assert guidance["可用总分钟"] == 119
        assert guidance["建议活动数"] == [2, 3]
        assert fields["free"] == [{"day": 0, "slots": ["21:01–23:00"]}]
        return {
            "items": [
                {"project": None, "activity": "睡前阅读", "start": "21:10", "end": "22:00"},
                {
                    "project": None,
                    "activity": "洗漱准备休息",
                    "start": "22:15",
                    "end": "23:00",
                },
            ],
        }

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(lambda c: create_active(c, ROLE, "", TZ, now))
            process = planner.Planner(db, SimpleNamespace(run=generate), now=lambda: now)
            assert (await process.run(w, 1, "plan", {}, ""))["count"] == 2
        finally:
            await db.close()

    assert (
        WorldConfig(plan_preference=_PREVIOUS_PLAN_PREFERENCE).plan_preference
        == DEFAULT_PLAN_PREFERENCE
    )
    assert WorldConfig(plan_preference="晚间休息优先").plan_preference == "晚间休息优先"
    asyncio.run(run())


@pytest.mark.asyncio
@pytest.mark.parametrize("slots", [18, 36])
async def test_fragmented_calendar_requires_reachable_coverage(tmp_path, slots):
    """Avoid billed retries and preserve existing plans when coverage is impossible."""
    db = Database(tmp_path)
    await db.open()

    def hm(minutes):
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW)
        start = life._stamp(date(2026, 1, 3), "07:00", TZ)
        old = life.event(
            c,
            w,
            life.Event(title="早饭", start=start, end=start + 900),
            NOW,
            automatic=True,
        )
        anchors = [
            {"title": "预约", "start": hm(m + 15), "end": hm(m + 20)}
            for m in range(420, 420 + slots * 20, 20)
        ]
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (pack({"wake": "07:00", "sleep": hm(420 + slots * 20), "anchors": anchors}), w),
        )
        return w, old

    async def generate(w, slot, fields, **kwargs):
        assert slots == 18
        rules = next(
            r for r in fields["constraints"] if isinstance(r, dict) and "生成密度" in r
        )
        assert rules["最低活动数"] == 13
        assert rules["建议活动数"][0] == 16
        return {
            "items": [
                {"activity": "读书", "project": None, "start": hm(m), "end": hm(m + 15)}
                for m in range(420, 420 + 16 * 20, 20)
            ]
        }

    try:
        w, old = await db.write(seed)
        agent = planner.Planner(db, SimpleNamespace(run=generate), now=lambda: NOW)
        request = agent.run(w, 1, "plan", {"regenerate": True}, "")
        if slots == 18:
            assert (await request)["count"] == 16
        else:
            with pytest.raises(Problem, match="最低覆盖率"):
                await request
            assert (
                await db.read(
                    lambda c: value(c, "SELECT status FROM life_event WHERE id=?", (old,))
                )
                == "planned"
            )
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["diary", "feeling", "project"])
async def test_generation_cannot_commit_with_stale_activity_evidence(tmp_path, kind):
    """Changes made while a model runs must invalidate its original evidence."""
    db = Database(tmp_path)
    await db.open()

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW)
        project = life.project(c, w, life.Project(title="陶艺"), NOW)
        event = life.event(
            c,
            w,
            life.Event(
                title="试色",
                project=project,
                status="finished",
                start=NOW - 900,
                end=NOW - 60,
                facts="选定了蓝釉",
            ),
            NOW,
        )
        return w, project, event

    async def generate(w, slot, fields, **kwargs):
        update = {
            "diary": "visibility='private'",
            "feeling": "status='cancelled'",
            "project": "revision=revision+1",
        }[slot]
        await db.write(
            lambda c: c.execute(
                f"UPDATE life_event SET {update} WHERE world_id=? AND id=?", (w, event)
            )
        )
        return parse(
            slot,
            pack(
                {
                    "diary": {"text": "蓝釉很好看。", "refs": ["e0"]},
                    "feeling": {"ref": "e1", "impression": "很开心。", "mood": "happy"},
                    "project": {"next": "再试试青釉"},
                }[slot]
            ),
            fields,
        )

    try:
        w, project, event = await db.write(seed)
        agent = planner.Planner(db, SimpleNamespace(run=generate), now=lambda: NOW)
        with pytest.raises(Conflict):
            await agent.run(
                w, 1, kind, {"ref": project if kind == "project" else event}, ""
            )
        assert not await db.read(lambda c: value(c, "SELECT 1 FROM life_note"))
        assert await db.read(lambda c: value(c, "SELECT revision FROM project")) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_reschedule_only_offers_usable_minute_starts(tmp_path):
    """A copied candidate must fit the calendar and never precede its dependency."""
    db = Database(tmp_path)
    await db.open()

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW)
        eight = life._stamp(date(2026, 1, 3), "08:00", TZ)
        work = life.event(
            c, w, life.Event(title="上色", start=eight, end=eight + 2741), NOW
        )
        event = life.event(
            c,
            w,
            life.Event(title="晾干", depends_on=work, start=eight + 3600, end=eight + 4800),
            NOW,
        )
        return w, event

    async def generate(w, slot, fields, **kwargs):
        assert fields["future_slots"] == ["08:46–23:00"]
        return parse(
            slot,
            pack(
                {
                    "changes": [
                        {"ref": fields["event"]["ref"], "slot": fields["future_slots"][0]}
                    ]
                }
            ),
            fields,
        )

    try:
        w, event = await db.write(seed)
        agent = planner.Planner(db, SimpleNamespace(run=generate), now=lambda: NOW)
        assert (await agent.run(w, 1, "reschedule", {"ref": event}, ""))["ids"] == [event]
        assert await db.read(
            lambda c: value(c, "SELECT starts_at FROM life_event WHERE id=?", (event,))
        ) == life._stamp(date(2026, 1, 3), "08:46", TZ)
    finally:
        await db.close()


def test_dst_gap_only_changes_the_affected_recurring_time():
    """A missing local minute cannot invalidate all fixed activities that day."""
    cfg = WorldConfig(
        timezone="America/New_York",
        anchors=[
            Anchor(title="晨班", start="02:30", end="04:00", days=[7]),
            Anchor(title="午休", start="12:00", end="13:00", days=[7]),
        ],
    )
    day = date(2026, 3, 8)
    rows = life.anchors(cfg, day)
    assert [
        datetime.fromtimestamp(r["start"], zone(cfg.timezone)).strftime("%H:%M")
        for r in rows
    ] == ["03:00", "12:00"]
    with pytest.raises(Problem):
        life._stamp(day, "02:30", cfg.timezone)
