"""Guard dashboard edits against stale writes, changed permissions and duplicate sends."""

import asyncio
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.domain.core import (
    FOREVER,
    Conflict,
    Incoming,
    Problem,
    Target,
    pack,
    uid,
    unpack,
    zone,
)
from yunqi.domain.decisions import job_row
from yunqi.domain.settings import WorldConfig
from yunqi.jobs import background, leases
from yunqi.jobs.dispatch import Dispatch
from yunqi.services import conversation, life, outreach, people, planner, preferences
from yunqi.services.delivery import Delivery
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database, migrate, value
from yunqi.web import forms, operations, views

TARGET = Target("source", "local", "instance", "bot", "stable", "云")
NOW = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())


@pytest.fixture
def queue(tmp_path):
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = create_active(c, TARGET, "", "Asia/Shanghai", NOW)
        c.execute("UPDATE world_settings SET delivery=1")
        scope = people.ingest(
            c,
            Incoming(
                TARGET, "instance:FriendMessage:one", "one", "甲", "", "", uid(), NOW - 7200
            ),
        )
        plan = outreach.Plan(
            contact=scope.contact, topic="陶杯", start=NOW + 1800, end=NOW + 7200
        )
        yield c, world, plan, outreach.arrange(c, world, plan, NOW)


@pytest.mark.asyncio
async def test_paused_queue_sleeps_resumes_and_expires(queue, tmp_path, monkeypatch):
    """A paused occurrence must neither busy-poll nor remain open after its expiry."""
    c, world, plan, jid = queue
    now = plan.start
    monkeypatch.setattr(preferences, "clock", lambda: now)
    db = Database(tmp_path)
    await db.open()
    try:
        store = preferences.Store(db, None)
        await store.open()
        dispatch = Dispatch(
            db,
            None,
            None,
            None,
            None,
            lambda: store.current.outbound_guard,
            lambda *_: 0,
            None,
            now=lambda: now,
        )
        await store.save(preferences.Change(revision=store.revision, outbound_guard=True))
        assert (world, jid) in leases.due(c, now)
        await dispatch.process(world, jid)
        assert background.next_wake(c, now, models=False) > now + 1
        assert not leases.due(c, now + 1)
        assert job_row(c, world, jid)["attempts"] == 0

        now += 2
        await store.save(
            preferences.Change(revision=store.revision, outbound_guard=False, confirm=True)
        )
        assert (world, jid) in leases.due(c, now)
        await store.save(preferences.Change(revision=store.revision, outbound_guard=True))
        now = plan.end
        await dispatch.process(world, jid)
        assert job_row(c, world, jid)["state"] == "expired"
        assert not leases.due(c, now)
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("cause", ["host", "provider", "timeout"])
async def test_interrupted_preflight_defers_without_losing_a_worker(
    queue, tmp_path, monkeypatch, cause
):
    """A cancelled host operation must not cancel the worker or create a hot retry loop."""
    c, world, plan, jid = queue
    db = Database(tmp_path)
    probes = []

    async def can_send(*_, **__):
        if cause == "provider":
            return True
        probes.append("host")
        if cause == "timeout":
            await asyncio.Future()
        raise asyncio.CancelledError

    async def select(*_):
        probes.append("provider")
        raise asyncio.CancelledError

    monkeypatch.setattr("yunqi.jobs.dispatch._HOST_CHECK_TIMEOUT", 0.2)
    dispatch = Dispatch(
        db,
        SimpleNamespace(can_send=can_send),
        SimpleNamespace(select=select, guard=lambda: False),
        None,
        None,
        lambda: False,
        lambda *_: 0,
        None,
        now=lambda: plan.start,
    )
    await db.open()
    worker = asyncio.create_task(dispatch.worker())
    try:
        await dispatch.schedule()
        await asyncio.wait_for(dispatch.queue.join(), 2)
        assert probes == ["provider" if cause == "provider" else "host"]
        assert not worker.done()
        assert not leases.due(c, plan.start + 1)
        item = job_row(c, world, jid)
        assert item["attempts"] == 0 and plan.start < item["next_at"] < plan.end
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("interrupt", "phase"),
    [
        ("reserve", "blocked"),
        ("send", "unknown"),
        ("worker", "unknown"),
        ("record", "submitted"),
        ("history", "submitted"),
    ],
)
async def test_cancelled_worker_settles_submission_once(
    queue, tmp_path, monkeypatch, interrupt, phase
):
    """Cancellation must not strand an intent or replay a possibly submitted message."""
    c, world, plan, _ = queue
    now = plan.start - 60
    jid = outreach.arrange(
        c,
        world,
        plan.model_copy(
            update={
                "topic": "烧成",
                "approved_text": "小杯子出窑啦",
                "start": now,
            }
        ),
        NOW,
    )
    db = Database(tmp_path)
    attempts = []

    async def allowed(*_, **__):
        return True

    async def send(umo, _):
        attempts.append(umo)
        if interrupt in ("send", "worker"):
            raise asyncio.CancelledError
        if interrupt == "record":
            asyncio.get_running_loop().call_soon(worker.cancel)
        return True

    async def current(_):
        return None

    async def history(*_):
        if interrupt == "history":
            raise asyncio.CancelledError
        return True

    context = SimpleNamespace(
        get_config=lambda _: {},
        send_message=send,
        conversation_manager=SimpleNamespace(get_curr_conversation_id=current),
    )
    host = SimpleNamespace(context=context, can_send=allowed)
    rt = SimpleNamespace(
        context=context,
        owner=host,
        identity=host,
        db=db,
        root=tmp_path,
        enabled=True,
        providers=None,
        guard=lambda: False,
        model_guard=lambda: False,
    )
    delivery = Delivery(rt)
    delivery.history.append_proactive = history
    dispatch = Dispatch(
        db, host, None, None, None, rt.guard, lambda *_: 0, delivery, now=lambda: now
    )
    if interrupt == "reserve":
        loop = asyncio.get_running_loop()
        reserve = leases.reserve

        def interrupt_commit(*args, **kwargs):
            result = reserve(*args, **kwargs)
            loop.call_soon_threadsafe(worker.cancel)
            return result

        monkeypatch.setattr(leases, "reserve", interrupt_commit)
    await db.open()
    try:
        if interrupt == "worker":
            worker = asyncio.create_task(dispatch.worker())
            await dispatch.schedule()
            await asyncio.wait_for(dispatch.queue.join(), 2)
            assert not worker.done()
            worker.cancel()
        else:
            worker = asyncio.create_task(dispatch.process(world, jid))
        with pytest.raises(asyncio.CancelledError):
            await worker
        job = job_row(c, world, jid)
        assert job["phase"] == phase
        assert bool(unpack(job["details"]).get("sent_text")) == (phase == "submitted")
        assert bool(value(c, "SELECT 1 FROM submission WHERE job_id=?", (jid,))) == (
            phase != "blocked"
        )
        assert not value(c, "SELECT 1 FROM job WHERE state IN ('running','prepared')")
        assert not value(
            c, "SELECT 1 FROM delivery_plan WHERE state IN ('chosen','ready','sending')"
        )
        await dispatch.process(world, jid)
        assert len(attempts) == (0 if interrupt == "reserve" else 1)
    finally:
        await delivery.close()
        await db.close()


def test_role_wakes_in_time_for_a_short_delivery_window(queue):
    """A candidate accepted just before waking must not sleep past expiry."""
    c, world, plan, _ = queue
    c.execute(
        "UPDATE world_settings SET settings=json_set(settings,'$.sleep','23:00','$.wake','12:20') WHERE world_id=?",
        (world,),
    )
    start, wake = NOW + 1190, NOW + 1200
    jid = outreach.arrange(
        c,
        world,
        outreach.Plan(
            contact=plan.contact, kind="daily", topic="新茶", start=start, end=wake + 180
        ),
        NOW,
    )
    assert not leases.claim(c, world, jid, start)
    assert job_row(c, world, jid)["next_at"] == wake
    assert leases.claim(c, world, jid, wake)


def test_leap_day_ritual_survives_a_non_leap_century():
    tz = "Asia/Shanghai"
    first = int(datetime(2096, 2, 29, 8, tzinfo=zone(tz)).timestamp())
    expected = int(datetime(2104, 2, 29, 8, tzinfo=zone(tz)).timestamp())
    plan = outreach.Plan(
        contact="one",
        topic="闰日纪念",
        kind="ritual",
        start=first,
        end=first + 3600,
        repeat="yearly",
    )
    assert outreach.next_occurrence(plan, first, tz) == expected
    assert (
        outreach.next_occurrence(plan.model_copy(update={"until": expected - 1}), first, tz)
        is None
    )
    assert outreach.next_occurrence(plan, FOREVER, tz) is None
    assert outreach.next_occurrence(plan, FOREVER - 86400, tz) is None


def test_one_job_after_edit_and_duplicate_form_submission(queue):
    c, w, plan, jid = queue
    job = views.job(c, w, jid, NOW)
    assert job["editable"] and job["edit_content"]
    p = forms.JobChange(
        id=jid,
        revision=job["revision"],
        action="edit",
        topic="猫耳杯",
        approved_text="我把猫耳杯带来了。",
        kind="promise",
        start=NOW + 3600,
        end=plan.end,
    )
    edited = operations.execute(c, "job_change", w, 1, p, NOW, prompts=None)
    assert edited["pending"] == views.today(c, w, NOW)["pending"] == 1
    with pytest.raises(Conflict):
        operations.execute(c, "job_change", w, 1, p, NOW, prompts=None)
    updated = plan.model_copy(
        update={"start": p.start, "topic": p.topic, "approved_text": p.approved_text}
    )
    assert outreach.arrange(c, w, updated, NOW) == jid
    assert unpack(job_row(c, w, jid)["details"])["approved_text"] == p.approved_text
    assert value(c, "SELECT count(*) FROM job") == 1
    other = outreach.arrange(
        c, w, updated.model_copy(update={"topic": "另一只"}), NOW, source="self"
    )
    assert not views.job(c, w, other, NOW)["edit_content"]
    with pytest.raises(Problem):
        operations.execute(
            c, "job_change", w, 1, p.model_copy(update={"id": other}), NOW, prompts=None
        )
    first = views.jobs(c, w, views.ListQuery(contact=plan.contact, limit=1), now=NOW)
    tail = views.jobs(
        c, w, views.ListQuery(contact=plan.contact, after=first["next"]), now=NOW
    )
    assert first["summary"]["pending"] == tail["summary"]["pending"] == 2
    assert len(tail["items"]) == 1


def test_advance_rechecks_guards_and_never_sends_during_edit(queue):
    c, w, plan, jid = queue
    job = views.job(c, w, jid, NOW)
    assert job["advance"]["allowed"]
    with pytest.raises(Conflict):
        outreach.change(c, w, jid, job["revision"], "advance", NOW)
    c.execute("UPDATE control SET paused_until=?", (NOW + 1200,))
    assert not views.job(c, w, jid, NOW)["advance"]["allowed"]
    with pytest.raises(Conflict):
        outreach.change(c, w, jid, job["revision"], "advance", NOW, confirm=True)
    assert job_row(c, w, jid)["starts_at"] == plan.start
    c.execute("UPDATE control SET paused_until=0")
    outreach.change(c, w, jid, job["revision"], "advance", NOW, confirm=True)
    assert job_row(c, w, jid)["starts_at"] == NOW
    assert not value(c, "SELECT 1 FROM submission")
    claim = leases.claim(c, w, jid, NOW)
    assert claim and not views.job(c, w, jid, NOW)["editable"]
    with pytest.raises(Conflict):
        outreach.change(
            c, w, jid, claim["revision"], "reschedule", NOW, start=plan.start, end=plan.end
        )


@pytest.mark.parametrize("group", [False, True])
def test_advancing_two_jobs_in_one_second_respects_contact_and_topic(queue, group):
    """A fresh confirmation must reject a collision even if both previews passed."""
    c, w, plan, _ = queue
    jobs = []
    for name in ("two", "three"):
        route = "GroupMessage" if group else "FriendMessage"
        scope = people.ingest(
            c,
            Incoming(
                TARGET,
                f"instance:{route}:{name}",
                "member" if group else name,
                "甲",
                name if group else "",
                "群" if group else "",
                uid(),
                NOW - 7200,
            ),
        )
        if group:
            people.edit(
                c,
                w,
                people.Edit(
                    contact=scope.contact,
                    revision=people.detail(c, w, scope.contact, NOW)["revision"],
                    permissions={"group_open": {"effect": "allow"}},
                ),
                NOW,
            )
        first = plan.model_copy(
            update={
                "contact": scope.contact,
                "topic": "陶杯Ａ",
                "kind": "group_open" if group else "promise",
            }
        )
        second = first.model_copy(update={"topic": "陶杯a", "start": NOW + 3600})
        jobs.append(
            (outreach.arrange(c, w, first, NOW), outreach.arrange(c, w, second, NOW))
        )

    for first_id, second_id in jobs:
        preview = views.job(c, w, second_id, NOW)
        assert preview["advance"]["allowed"]
        outreach.change(
            c,
            w,
            first_id,
            job_row(c, w, first_id)["revision"],
            "advance",
            NOW,
            confirm=True,
        )
        blocked = views.job(c, w, second_id, NOW)["advance"]
        assert not blocked["allowed"] and blocked["code"] == "already_planned"
        with pytest.raises(Conflict, match=blocked["message"]):
            outreach.change(
                c, w, second_id, preview["revision"], "advance", NOW, confirm=True
            )
        assert job_row(c, w, second_id)["starts_at"] == NOW + 3600
        assert views.job(c, w, second_id, NOW + 1)["advance"]["allowed"]


def test_stopped_queue_excludes_live_jobs_and_rejects_late_edits(queue):
    c, w, plan, jid = queue
    later = outreach.arrange(c, w, plan.model_copy(update={"topic": "小碟"}), NOW)
    outreach.change(c, w, jid, job_row(c, w, jid)["revision"], "cancel", NOW)
    archived = views.jobs(c, w, views.ListQuery(status="stopped"), now=NOW)
    assert [item["id"] for item in archived["items"]] == [jid]
    assert not views.jobs(c, w, views.ListQuery(status="sent"), now=NOW)["items"]
    assert archived["summary"] == {"pending": 1, "total": 1, "sent_today": 0}
    for ident, when in ((jid, NOW), (later, plan.end)):
        previous = job_row(c, w, ident)
        with pytest.raises(Problem):
            outreach.change(
                c,
                w,
                ident,
                previous["revision"],
                "reschedule",
                when,
                start=when + 60,
                end=when + 120,
            )
        assert previous == job_row(c, w, ident)


def test_chat_takeover_requires_complete_evidence(queue):
    """Neither postponement nor a clipped statement is proof of delivery."""
    c, w, plan, jid = queue
    cfg = WorldConfig(features=["analysis"])
    c.execute("UPDATE world_settings SET settings=?", (pack(cfg.model_dump()),))
    people.consent(c, w, plan.contact, "analysis", True, NOW)
    inc = Incoming(
        TARGET,
        "instance:FriendMessage:one",
        "one",
        "甲",
        "",
        "",
        uid(),
        plan.start,
        "陶杯做完了吗",
    )
    turn = conversation.prepare(c, people.ingest(c, inc), inc, Prompts())
    assert turn.subjects == [jid]
    assert conversation.sent(c, turn, "弄好了，放在窗边。", plan.start)[0][0] == "progress"
    assert not conversation.sent(
        c, turn, "好啦。" * 150 + "算了，先不说这件事。", plan.start
    )
    assert not conversation.sent(c, turn, "陶杯还在烧，等做好了再给你看。", plan.start)
    assert job_row(c, w, jid)["reason"] == "chat_takeover"
    turn.text = "下次记得提醒我。" * 40 + "算了，不用提醒我。"
    assert not conversation.sent(c, turn, "陶杯已经出窑了！", plan.start)
    assert job_row(c, w, jid)["reason"] == "already_mentioned"


def test_regeneration_keeps_live_promises_and_their_prerequisites(queue):
    """Regenerating the day must not break a promise tied to an automatic event."""
    c, w, plan, _ = queue
    first = life.event(
        c,
        w,
        life.Event(title="画图样", start=NOW + 600, end=NOW + 1200),
        NOW,
        automatic=True,
    )
    second = life.event(
        c,
        w,
        life.Event(title="制作茶杯", start=NOW + 1200, end=NOW + 1800, depends_on=first),
        NOW,
        automatic=True,
    )
    jid = outreach.arrange(c, w, plan.model_copy(update={"event": second}), NOW)
    timezone = "Asia/Shanghai"
    day = datetime.fromtimestamp(NOW, zone(timezone)).date()
    assert not planner.replaceable(c, w, day, timezone, NOW)
    outreach.change(c, w, jid, job_row(c, w, jid)["revision"], "cancel", NOW + 1)
    assert {e["id"] for e in planner.replaceable(c, w, day, timezone, NOW + 1)} == {
        first,
        second,
    }


def test_arrangement_must_leave_time_after_a_linked_activity(queue):
    """Never accept a promise that must expire before its activity has finished."""
    c, w, plan, _ = queue
    event = life.event(c, w, life.Event(title="晾干", start=NOW + 600, end=NOW + 2700), NOW)
    future = plan.model_copy(update={"event": event})
    with pytest.raises(Problem, match="活动"):
        outreach.arrange(c, w, future.model_copy(update={"end": NOW + 2700}), NOW)
    jid = outreach.arrange(c, w, future, NOW)
    with pytest.raises(Problem, match="活动"):
        outreach.change(
            c,
            w,
            jid,
            job_row(c, w, jid)["revision"],
            "reschedule",
            NOW,
            start=plan.start,
            end=NOW + 2400,
        )
    assert job_row(c, w, jid)["expires_at"] == future.end


def test_refreshing_unchanged_ritual_does_not_advance_its_calendar(queue):
    """Changing a sibling's permissions must not queue another day for this contact."""
    c, w, plan, _ = queue
    daily = plan.model_copy(update={"kind": "ritual", "repeat": "daily"})
    outreach.arrange(c, w, daily, NOW)
    outreach.rituals(c, NOW + 1, resume_world=w)
    outreach.rituals(c, NOW + 2, resume_world=w)
    assert value(c, "SELECT count(*) FROM candidate WHERE kind='ritual'") == 1
    assert (
        value(c, "SELECT schedule_at FROM commitment WHERE kind='ritual'")
        == daily.start + 86400
    )


def test_next_ritual_does_not_duplicate_an_edited_slot(queue):
    """A preexisting one-off can occupy a date before its recurrence materializes."""
    c, w, plan, jid = queue
    daily = plan.model_copy(update={"kind": "ritual", "repeat": "daily"})
    ritual = outreach.arrange(c, w, daily, NOW)
    tomorrow = plan.start + 86400
    outreach.change(
        c,
        w,
        jid,
        job_row(c, w, jid)["revision"],
        "edit",
        NOW,
        kind="ritual",
        topic=plan.topic,
        start=tomorrow,
        end=plan.end + 86400,
    )
    outreach.change(c, w, ritual, job_row(c, w, ritual)["revision"], "skip", NOW)
    assert value(c, "SELECT count(*) FROM candidate WHERE starts_at=?", (tomorrow,)) == 1
    assert job_row(c, w, jid)["next_at"] == tomorrow
    assert (
        value(c, "SELECT count(*) FROM candidate WHERE starts_at=?", (tomorrow + 86400,))
        == 1
    )
    outreach.rituals(c, tomorrow + 86400)
    assert (
        value(c, "SELECT count(*) FROM candidate WHERE starts_at=?", (tomorrow + 86400,))
        == 1
    )


def test_editing_copy_after_advance_keeps_ritual_weekday(queue):
    """Moving one occurrence early must not move all following dates."""
    c, w, plan, _ = queue
    weekly = plan.model_copy(
        update={
            "topic": "周末读书",
            "kind": "ritual",
            "repeat": "weekly",
            "start": plan.start + 2 * 86400,
            "end": plan.end + 2 * 86400,
        }
    )
    jid = outreach.arrange(c, w, weekly, NOW)
    outreach.change(c, w, jid, job_row(c, w, jid)["revision"], "advance", NOW, confirm=True)
    outreach.change(
        c,
        w,
        jid,
        job_row(c, w, jid)["revision"],
        "edit",
        NOW,
        kind="ritual",
        topic=weekly.topic,
        start=NOW,
        end=weekly.end,
        approved_text="今天读到第几页了？",
    )
    outreach.change(c, w, jid, job_row(c, w, jid)["revision"], "skip", NOW)
    following = value(
        c, "SELECT job_id FROM candidate WHERE kind='ritual' AND job_id!=?", (jid,)
    )
    assert job_row(c, w, following)["starts_at"] == weekly.start + 7 * 86400
    assert views.job(c, w, following, NOW)["approved_text"] == "今天读到第几页了？"
