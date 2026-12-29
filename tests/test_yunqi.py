"""Short regressions for the authorization, delivery, upgrade and metering boundaries."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from active_roles import create_active

from yunqi.domain.core import Incoming, Problem, Target, pack, uid, zone
from yunqi.domain.decisions import assess, job_row
from yunqi.domain.outputs import Outcome
from yunqi.domain.policy import access, address
from yunqi.domain.settings import Address, Permission, Profile, Relation, WorldConfig
from yunqi.jobs import leases
from yunqi.services import (
    bindings,
    conversation,
    initiative,
    life,
    media,
    outreach,
    people,
    usage,
)
from yunqi.services.prompts import Prompts
from yunqi.storage.database import MIGRATIONS, migrate, restore_file, value
from yunqi.web import views

TARGET = Target("source", "local", "instance", "bot", "stable", "云")
NOON = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())


@pytest.fixture
def world(tmp_path: Path):
    """Provide a fresh SQLite world without starting a host or a transport."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        yield c, create_active(c, TARGET, "", "Asia/Shanghai", NOON)


def receive(c, text="", *, at=NOON, group="", user="one"):
    """Record an ordinary arrival, keeping the same account across distinct audiences."""
    route = "GroupMessage:" + group if group else "FriendMessage:" + user
    inc = Incoming(TARGET, "instance:" + route, user, "访客", group, group, uid(), at, text)
    scope = people.ingest(c, inc)
    assert scope
    conversation.arrived(c, scope, inc)
    return scope, inc


def test_confirmed_turns_update_relationship_without_duplicate_or_locked_changes(world):
    """Count real interaction even for task or segmented replies and respect locks."""
    c, w = world
    for i in range(6):
        at = NOON + i * 1800
        s, inc = receive(c, "详细告诉我怎么做", at=at)
        turn = conversation.prepare(c, s, inc, Prompts())
        turn.stage = "task"
        conversation.sent(
            c, turn, "当然可以", at, uncertain=True, interaction_confirmed=True
        )
        conversation.sent(
            c, turn, "当然可以", at, uncertain=True, interaction_confirmed=True
        )
    record = people.detail(c, w, s.subject, at)["relation"]
    assert record["familiarity"] == 12
    assert record["score"] > 5
    people.update_relation(
        c, access(c, w, s.subject, at).contact, Relation(familiarity=12, locked=True), at
    )
    later = at + 86400
    s, inc = receive(c, "你好呀", at=later)
    turn = conversation.prepare(c, s, inc, Prompts())
    conversation.sent(c, turn, "你好", later)
    assert people.detail(c, w, s.subject, later)["relation"]["familiarity"] == 12


def test_scoped_preferences_and_member_refusal(world):
    """One account's private name and member permissions must never leak to another room."""
    c, w = world
    private, _ = receive(c)
    group_a, a = receive(c, "你好", group="甲")
    group_b, _ = receive(c, "你好", group="乙")
    assert private.person == group_a.person == group_b.person
    for s, name in ((private, "私下的昵称"), (group_a, "甲组同学"), (group_b, "乙组同学")):
        people.edit(
            c,
            w,
            people.Edit(
                contact=s.subject,
                revision=1,
                address=Address(mode="custom", preferred=name),
            ),
            NOON,
        )
    people.consent(c, w, private.subject, "mention", False, NOON)
    private_ctx = access(c, w, private.subject, NOON)
    assert private_ctx.effects["mention"]["source"] == "本次私聊"
    assert not private_ctx.effects["mention"]["allowed"]
    people.consent(c, w, group_a.subject, "mention", False, NOON)
    ctx = access(c, w, group_a.subject, NOON)
    people.edit(
        c,
        w,
        people.Edit(
            contact=group_a.subject,
            revision=ctx.contact["revision"],
            permissions={"mention": Permission(effect="allow")},
        ),
        NOON,
    )
    a_ctx = access(c, w, group_a.subject, NOON)
    assert a_ctx.effects["mention"]["source"] == "当前成员"
    assert address(c, access(c, w, group_b.subject, NOON))["name"] == "乙组同学"
    s, a = receive(c, a.text, group="甲")
    turn = conversation.prepare(c, s, a, Prompts())
    assert turn.payload["address"] == "甲组同学"
    assert "私下的昵称" not in str(turn.payload)
    switched = replace(a, target=replace(a.target, persona_key="other", persona_name="月"))
    assert conversation.prepare(c, s, switched, Prompts()) is None


def test_group_keeps_role_facts_and_voice_without_private_examples(world):
    """Preserve group-safe examples and omit the private section on every chat path."""
    c, w = world
    cfg = WorldConfig(
        birthday="2000-12-18",
        examples="听风吧！\n私聊专属称呼：\n1. 小熊，睡前再讲一页吧",
        voice="说话轻快",
        persona_hint=True,
    )
    c.execute(
        "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(cfg.model_dump()), w)
    )
    prompts = Prompts()
    for text in ("你的生日是今天几号？", "帮我调试代码"):
        scope, inc = receive(c, text, group="甲")
        turn = conversation.prepare(c, scope, inc, prompts)
        body = conversation.inject(c, turn, "host", "model", NOON)
        assert cfg.voice in body and "听风吧" in body and "小熊" not in body
        if turn.stage == "task":
            assert cfg.birthday not in body and "角色生日" not in body
        else:
            assert cfg.birthday in body and "角色生日" in body


def test_questions_about_other_people_do_not_load_role_answers(world):
    """Distinguish the account, the role and a third person referenced in a group."""
    c, w = world
    cfg = WorldConfig(birthday="2000-12-18", age="二十一岁", voice="自然口语")
    c.execute(
        "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(cfg.model_dump()), w)
    )
    scope, _ = receive(c)
    friend = Profile(birthday="2002-03-04", language="闽南话")
    people.edit(c, w, people.Edit(contact=scope.subject, revision=1, profile=friend), NOON)
    prompts = Prompts()
    role = conversation.prepare(c, *receive(c, "你生日是几月几号？"), prompts)
    assert cfg.birthday in str(role.payload) and friend.birthday not in str(role.payload)
    assert str(role.payload["style"]).count(friend.language) == 1
    user = conversation.prepare(c, *receive(c, "我自己的生日是几月几号？"), prompts)
    assert friend.birthday in str(user.payload) and "角色生日" not in str(user.payload)
    life.event(
        c,
        w,
        life.Event(
            title="看公开展览",
            start=NOON - 60,
            end=NOON + 300,
            status="ongoing",
            visibility="public",
        ),
        NOON,
    )
    scope, inc = receive(c, "你多大了，现在在干嘛？", group="甲")
    peer = conversation.prepare(c, scope, replace(inc, mentions=("two",)), prompts)
    assert cfg.voice in str(peer.payload)
    assert cfg.age not in str(peer.payload) and "看公开展览" not in str(peer.payload)
    direct = conversation.prepare(c, scope, inc, prompts)
    assert direct.payload["role_facts"]["age"] == cfg.age
    assert direct.payload["life"]["activity"] == "看公开展览"
    assert (
        "role_facts"
        not in conversation.prepare(c, *receive(c, "你知道她今年几岁吗？"), prompts).payload
    )


def test_new_question_after_a_farewell_uses_only_the_requested_day(world):
    """A conversation can continue after a closing phrase without a topic change."""
    c, w = world
    prompts = Prompts()
    life.event(
        c,
        w,
        life.Event(title="练习口琴", start=NOON - 60, end=NOON + 300, status="ongoing"),
        NOON,
    )
    life.event(c, w, life.Event(title="取画", start=NOON + 86400, end=NOON + 86500), NOON)
    turn = conversation.prepare(c, *receive(c, "知道了，明天有什么安排？"), prompts)
    assert "取画" in str(turn.payload) and "练习口琴" not in str(turn.payload)
    for text in ("昨天有什么安排？", "后天你在做什么？"):
        body = str(conversation.prepare(c, *receive(c, text), prompts).payload)
        assert "取画" not in body and "练习口琴" not in body
    assert conversation.stage_for("我先睡啦，晚安！") == "closing"


def test_rescheduled_activity_waits_for_material_and_hands_off(world):
    """A direct answer with an approved image closes only the intended audience's promise."""
    c, w = world
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
    s, _ = receive(c, "选青白色")
    activity = life.Event(
        title="陶杯出窑",
        start=NOON + 600,
        end=NOON + 1200,
        facts="青白釉",
        visibility="public",
    )
    event = life.event(c, w, activity, NOON)
    plan = outreach.Plan(
        contact=s.contact,
        topic="陶杯出窑后给你看",
        event=event,
        start=NOON + 1200,
        end=NOON + 14400,
        shared="私下选了青白色",
        needs_image=True,
    )
    jid = outreach.arrange(c, w, plan, NOON, source="self")
    life.event(
        c,
        w,
        activity.model_copy(update={"id": event, "revision": 1, "end": NOON + 2400}),
        NOON + 60,
    )
    life.advance(c, NOON + 1300)
    assert assess(c, job_row(c, w, jid), NOON + 1300).code == "progress"
    receive(c, "我在开会", at=NOON + 2350)
    life.advance(c, NOON + 2400)
    assert assess(c, job_row(c, w, jid), NOON + 2401).code == "busy"
    assert assess(c, job_row(c, w, jid), NOON + 6000).code == "asset"
    art = media.Asset(title="出窑图", visibility="contact", event=event, contact=s.contact)
    aid = media.save_asset(
        c,
        w,
        art,
        NOON + 6010,
        file={"hash": "a" * 64, "width": 32, "height": 32, "size": 120},
    )
    with pytest.raises(Problem):
        media.public_source(c, w, "", aid, NOON + 6020)
    prompts = Prompts()
    a, i = receive(c, "陶杯出窑了吗，给我看看", at=NOON + 6050)
    turn = conversation.prepare(c, a, i, prompts)
    assert turn.subjects == [jid] and turn.payload["shared"] == plan.shared
    turn.picture = aid
    conversation.sent(c, turn, "陶杯出窑啦，给你看！", NOON + 6060, image=True)
    assert not leases.claim(c, w, jid, NOON + 7000)
    assert job_row(c, w, jid)["reason"] == "already_mentioned"
    life.note(
        c,
        w,
        life.Note(
            kind="mood",
            title="私下的感受",
            body="被朋友悄悄送了礼物",
            at=NOON + 6999,
            expires_at=NOON + 8000,
        ),
    )
    b, inc = receive(c, "陶杯出窑了吗", group="手作", user="two", at=NOON + 7001)
    other = conversation.prepare(c, b, inc, prompts)
    assert other.payload["life"]["activity"] == "陶杯出窑"
    assert "mood" not in other.payload and "悄悄送了礼物" not in str(other.payload)
    assert plan.shared not in str(other.payload) and not other.subjects
    life.event(
        c,
        w,
        life.Event(
            title="整理设计草图", facts="还在保密的纹样", start=NOON + 7100, end=NOON + 7700
        ),
        NOON + 7001,
    )
    life.advance(c, NOON + 7700)
    b, inc = receive(c, "设计草图怎么样了", group="手作", user="two", at=NOON + 7800)
    assert "保密的纹样" not in str(conversation.prepare(c, b, inc, prompts).payload)


@pytest.mark.parametrize(
    "message",
    [
        "我对足球没兴趣",
        "他对陶杯没兴趣",
        "我不是对陶杯没兴趣",
        "你对陶杯没兴趣吗？",
        "我是不是记错了，陶杯上釉要等两天吗？",
        "陶杯上釉进展如何？我对足球没兴趣",
        "别再提足球了，陶杯上釉进展怎么样？",
        "这条消息是他发的：“别再提陶杯了”",
        "我在想，这个话题别再提了",
    ],
)
def test_unrelated_or_reported_declines_cannot_revoke_a_promise(world, message):
    """Keep the sole private appointment until its owner addresses that topic."""
    c, w = world
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
    s, _ = receive(c)
    plan = outreach.Plan(contact=s.contact, topic="陶杯上釉", start=NOON, end=NOON + 3600)
    jid = outreach.arrange(c, w, plan, NOON, source="self")
    receive(c, message, at=NOON + 10)
    assert job_row(c, w, jid)["state"] in ("ready", "waiting")
    receive(c, "陶杯的事，我没兴趣了", at=NOON + 20)
    assert job_row(c, w, jid)["state"] == "cancelled"


@pytest.mark.parametrize(
    ("unrelated", "target", "decline"),
    [
        ("提醒我复诊", "提醒我看足球", "别再提醒我看足球了"),
        ("周五下午去复诊", "周五下午去露营", "别再提醒我周五下午去露营了"),
        ("周末去医院", "周末和朋友吃饭", "别再提醒我周末和朋友吃饭了"),
        ("下班买牛奶", "下班买咖啡", "下班买咖啡的事别再提了"),
        ("陶杯上釉", "足球", "别再提足球了，陶杯上釉进展怎么样？"),
    ],
)
def test_reminder_verb_does_not_bind_a_different_topic(world, unrelated, target, decline):
    """A shared delivery phrase is not the subject of a cancellation."""
    c, w = world
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
    s, _ = receive(c)
    jobs = []
    for topic in (unrelated, target):
        plan = outreach.Plan(contact=s.contact, topic=topic, start=NOON, end=NOON + 3600)
        jobs.append(outreach.arrange(c, w, plan, NOON, source="self"))
    receive(c, decline, at=NOON + 20)
    assert job_row(c, w, jobs[1])["state"] == "cancelled"
    assert job_row(c, w, jobs[0])["state"] in ("ready", "waiting")


def test_busy_and_available_are_speaker_statements(world):
    """Questions and third-party reports do not change the contact's busy window."""
    c, w = world
    s, _ = receive(c, "我在开会")
    query = "SELECT busy_until FROM contact WHERE world_id=? AND id=?"
    assert value(c, query, (w, s.contact)) == NOON + 3600
    for message in ("你忙完了吗？", "老板说他有空了", "等我下课了再说"):
        receive(c, message, at=NOON + 10)
        assert value(c, query, (w, s.contact)) >= NOON + 3600
    receive(c, "终于忙完啦，可以聊了", at=NOON + 20)
    assert value(c, query, (w, s.contact)) == 0
    receive(c, "你现在忙不忙呀？", at=NOON + 30)
    receive(c, "她现在上课，等下就有空了", at=NOON + 40)
    assert value(c, query, (w, s.contact)) == 0
    receive(c, "我忙完了，不过现在要开会", at=NOON + 50)
    assert value(c, query, (w, s.contact)) == NOON + 3650
    receive(c, "我散会了，现在能聊聊天吗？", at=NOON + 60)
    assert value(c, query, (w, s.contact)) == 0


def test_only_a_matching_reply_closes_a_promise(world):
    """An incidental completion word in an unrelated reply cannot settle a promise."""
    c, w = world
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
    s, _ = receive(c, "喜欢陶杯")
    plan = outreach.Plan(contact=s.contact, topic="陶杯上釉", start=NOON, end=NOON + 3600)
    jid = outreach.arrange(c, w, plan, NOON, source="self")
    s, inc = receive(c, "陶杯上釉了吗？", at=NOON + 10)
    turn = conversation.prepare(c, s, inc, Prompts())
    assert turn.subjects == [jid]
    conversation.sent(c, turn, "刚刚下班，外面天气好了。", NOON + 12)
    assert job_row(c, w, jid)["reason"] == "chat_takeover"
    s, inc = receive(c, "陶杯上釉的进展呢？", at=NOON + 20)
    turn = conversation.prepare(c, s, inc, Prompts())
    conversation.sent(c, turn, "做好啦！", NOON + 22)
    assert job_row(c, w, jid)["reason"] == "already_mentioned"


def test_completed_step_nominates_one_subscriber_and_revocation_wins(world):
    """A predicted step must not leak into chat or become a broadcast during catch-up."""
    c, w = world
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
    a, _ = receive(c)
    receive(c, user="other")
    people.consent(c, w, a.contact, "daily", True, NOON)
    people.update_relation(
        c,
        access(c, w, a.contact, NOON).contact,
        Relation(familiarity=60, trust=60, shared=60),
        NOON,
    )
    project = life.project(c, w, life.Project(title="围巾"), NOON)
    for index, title in enumerate(("织花边", "收针")):
        start = NOON + 900 * (index + 1)
        step = life.Event(
            title=title,
            project=project,
            share=True,
            importance=75 + index * 10,
            start=start,
            end=start + 600,
        )
        life.event(
            c, w, step, NOON, outcome=Outcome(result="织出了新的雪花纹", topic=title)
        )
    life.advance(c, NOON + 950)
    assert not value(c, "SELECT 1 FROM life_event WHERE facts!=''")
    assert not value(c, "SELECT 1 FROM share_intent")
    now = NOON + 2550
    life.advance(c, now)
    initiative.consider(c, now)
    initiative.consider(c, now)
    assert value(c, "SELECT count(*) FROM job") == 1
    assert (
        value(c, "SELECT reason FROM share_intent WHERE job_id IS NULL")
        == "similar_pending"
    )
    jid = value(c, "SELECT job_id FROM share_intent WHERE job_id IS NOT NULL")
    job = job_row(c, w, jid)
    assert job["contact_id"] == a.contact and job["topic"] == "收针"
    assert assess(c, job, now).allowed
    people.consent(c, w, a.contact, "daily", False, now + 1)
    assert not leases.claim(c, w, jid, now + 2)
    assert job_row(c, w, jid)["state"] == "cancelled"


def test_submission_right_survives_interruption(world):
    """Quiet hours, stale generation, concurrent claims and restart must preserve at-most-once."""
    c, w = world
    s, _ = receive(c)
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
    late = NOON + 11 * 3600
    awake = NOON + 21 * 3600
    plan = outreach.Plan(
        contact=s.contact,
        topic="出门带伞",
        start=late,
        end=awake + 7200,
        approved_text="记得带伞",
    )
    jid = outreach.arrange(c, w, plan, NOON, source="self")
    assert not leases.claim(c, w, jid, late) and job_row(c, w, jid)["reason"] == "quiet"
    old = leases.claim(c, w, jid, awake)
    assert old and not leases.claim(c, w, jid, awake)
    receive(c, "你好呀", at=awake + 1)
    assert not leases.reserve(c, old, awake + 2)
    live = leases.claim(c, w, jid, awake + 700)
    assert live and leases.reserve(c, live, awake + 701)
    leases.recover(c, awake + 702)
    assert job_row(c, w, jid)["phase"] == "unknown"
    assert views.job(c, w, jid, awake + 703)["submission"] is None
    assert not leases.claim(c, w, jid, awake + 703)
    assert value(c, "SELECT count(*) FROM outbox") == 1


def test_upgrade_rename_stage_and_restore(tmp_path: Path):
    """Keep stable records on a rename and isolate a new target. Restores never enable sending."""
    path = tmp_path / "yunqi.sqlite"
    old = tmp_path / "old"
    old.mkdir()
    for src in sorted(MIGRATIONS.glob("*.sql"))[:4]:
        (old / src.name).write_bytes(src.read_bytes())
    migrate(path, old).close()
    with closing(migrate(path)) as c:
        assert next((tmp_path / "backups").glob("upgrade-*.sqlite"))
        w = create_active(c, TARGET, "", "Asia/Shanghai", NOON)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
        s, _ = receive(c)
        jid = outreach.arrange(
            c,
            w,
            outreach.Plan(
                contact=s.contact, topic="日落", start=NOON + 500, end=NOON + 7200
            ),
            NOON,
            source="self",
        )
        renamed = replace(TARGET, persona_name="云朵")
        bindings.rename(c, bindings.binding(c, w), renamed, NOON + 1)
        assert bindings.binding(c, w, 2)["persona_name"] == "云朵"
        assert job_row(c, w, jid)["epoch"] == 2
        target = replace(renamed, bot_account="other")
        impact = bindings.preview(c, w, target, 2, "")
        new = bindings.stage(
            c, w, target, 2, "", ["profile", "life"], impact["stamp"], NOON + 2
        )
        assert value(c, "SELECT count(*) FROM route WHERE world_id=?", (new,)) == 0
        assert job_row(c, w, jid)["state"] == "cancelled"
        assert bindings.restore(c, new, 1, NOON + 3) == w
        bindings.activate(c, w, 3, renamed, NOON + 4)
        assert bindings.binding(c, w, 4)["state"] == "active"
        with closing(sqlite3.connect(tmp_path / "backups" / "test.sqlite")) as dest:
            c.backup(dest)
        people.erase(c, w, s.contact, 1, NOON + 5)
    restore_file(tmp_path, "test.sqlite")
    with closing(migrate(path)) as c:
        assert bindings.binding(c, w, editable=False)["state"] == "review"
        assert value(c, "SELECT hidden FROM contact WHERE id=?", (s.contact,)) == 1
        assert not value(c, "SELECT count(*) FROM world_settings WHERE delivery=1")
        assert not c.execute("PRAGMA foreign_key_check").fetchone()


def test_atomic_quota_and_stable_prompt(world):
    """Unknown cache reads stay unknown and concurrent requests cannot overspend a cap."""
    c, w = world
    call = usage.Call(w, "outreach", "provider", "model", NOON, 50, 10)
    assert usage.quotas(c, w, NOON) == []
    ident = usage.reserve(c, call)
    measure = usage.normalize_usage({"usage": {"input_tokens": 52, "output_tokens": 5}})
    assert measure.cached is None and measure.cache_state == "unknown"
    usage.settle(c, ident, measure, 3)
    usage.save_quota(c, w, usage.Quota(dimension="global", cap=120), NOON)
    ident = usage.reserve(c, call)
    with pytest.raises(usage.BudgetExceeded):
        usage.reserve(c, call)
    usage.settle(c, ident, usage.Usage(50, 7, 32, "reported"), 10)
    assert usage.quotas(c, w, NOON)[0]["used"] == 114
    usage.save_quota(c, w, usage.Quota(dimension="module", selector="timing", cap=0), NOON)
    with pytest.raises(usage.BudgetExceeded):
        usage.reserve(c, replace(call, module="timing", estimate=1, output=1))
    p = Prompts()
    templates = p.active(c, w)
    sample = {"kind": "daily", "progress": "第一条", "last_turn": "还在忙"}
    first = p.compile("timing", sample, templates)
    second = p.compile("timing", {**sample, "last_turn": "已空闲"}, templates)
    assert first.fixed == second.fixed and first.dynamic != second.dynamic


def test_pending_and_released_holds_are_not_cache_or_latency_samples(world):
    """A local queue reservation has no provider cache verdict or response time."""
    c, w = world
    call = usage.Call(w, "air", "provider", "model", NOON, 50, 10)
    usage.reserve(c, call)
    usage.settle(c, usage.reserve(c, call), None, 2000, "cancelled", release=True)
    usage.settle(c, usage.reserve(c, call), usage.Usage(50, 3, 0, "reported"), 150)
    totals = usage.report(c, w, NOON - 1, NOON + 1, {})["totals"]
    assert totals["requests"] == 3 and totals["cancelled"] == 1
    assert totals["zero_hits"] == 1 and totals["missing_cache"] == 0
    assert totals["p95"] == 150


def test_usage_cancellation_is_distinct_from_model_failure(world):
    """Incomplete usage remains visible, but cancellation is not a failed model request."""
    c, w = world
    call = usage.Call(w, "air", "provider", "model", NOON, 50, 10)
    for error in ("cancelled", "timeout", ""):
        ident = usage.reserve(c, call)
        usage.settle(c, ident, None if error else usage.Usage(50, 3), 10, error)
    report = usage.report(c, w, NOON - 1, NOON + 1, {})
    assert report["totals"]["requests"] == 3
    assert report["totals"]["failures"] == 1
    assert report["totals"]["cancelled"] == 1
    assert report["totals"]["missing"] == 2
    filtered = usage.report(c, w, NOON - 1, NOON + 1, {"failure": True})
    assert [item["error"] for item in filtered["items"]] == ["timeout"]
