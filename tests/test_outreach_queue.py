"""Guard dashboard edits against stale writes, changed permissions and duplicate sends."""

from contextlib import closing
from datetime import datetime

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
from yunqi.services import conversation, outreach, people, preferences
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
    operations.execute(c, "job_change", w, 1, p, NOW, prompts=None)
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
