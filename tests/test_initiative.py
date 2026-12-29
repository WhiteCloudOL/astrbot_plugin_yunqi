"""Regression coverage for consent-scoped continuity and transient group turns."""

import asyncio
from contextlib import closing
from datetime import datetime
from shutil import copyfile

import pytest
from active_roles import create_active

from yunqi.domain.core import Incoming, Problem, Target, digest, pack, uid, zone
from yunqi.domain.decisions import assess, engagement, frequency, intensity, job_row
from yunqi.domain.policy import access, settings
from yunqi.domain.presets import RECOMMENDATIONS
from yunqi.domain.settings import Profile, Relation, RoleDefaults, Rules
from yunqi.jobs import leases
from yunqi.services import (
    air,
    conversation,
    initiative,
    life,
    outreach,
    people,
    preferences,
    primary,
)
from yunqi.storage.database import MIGRATIONS, Database, migrate, value
from yunqi.web import forms, operations

TARGET = Target("local", "demo", "bot", "bot-a", "stable", "云")
NOW = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())


def _world(c):
    w = create_active(c, TARGET, "", "Asia/Shanghai", NOW - 10000)
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
    return w, life.project(c, w, life.Project(title="代号青瓷", interests=["陶艺"]), NOW)


def test_global_presets_activate_inherited_delivery_and_creative_capabilities(tmp_path):
    """Preset changes enable real work while retaining local and global restrictions."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        preferences.initialize(c, {"auto_plan": False}, "", NOW)
        world = create_active(c, TARGET, "", "Asia/Shanghai", NOW)
        other = create_active(
            c,
            Target("local", "demo", "other-instance", "bot-a", "other", "Other"),
            "",
            "Asia/Shanghai",
            NOW,
        )
        operations.configure(c, other, forms.Config(revision=1, delivery=False), NOW)
        group = people.ingest(
            c,
            Incoming(TARGET, "bot:GroupMessage:g", "u", "U", "g", "G", uid(), NOW),
            observing=True,
        )
        info = people.detail(c, world, group.contact, NOW)
        people.edit(
            c,
            world,
            people.Edit(
                contact=group.contact,
                revision=info["revision"],
                permissions={"group_reply": {"effect": "deny"}},
            ),
            NOW,
        )

        def apply(key):
            rec = RECOMMENDATIONS[key]
            bundle = RoleDefaults(
                preset=key,
                features=rec["features"],
                account_cap=rec["account_cap"],
                proactive_delivery=rec["proactive_delivery"],
                creative=rec["creative"],
                rules=Rules.model_validate({**rec["rules"], "contacts": rec["contacts"]}),
            )
            return operations.execute(
                c,
                "global_save",
                "",
                0,
                forms.Global(
                    revision=value(c, "SELECT revision FROM control"),
                    role_defaults=bundle,
                    auto_plan=True,
                ),
                NOW,
                prompts=None,
            )

        apply("balanced")
        s, cfg = settings(c, world)
        assert s["delivery"] and cfg.proactive_delivery
        assert cfg.rules.air == "off" and cfg.rules.contacts["group_reply"]
        assert not cfg.rules.contacts["air_model"]
        assert not access(c, world, group.contact, NOW).allows("group_reply")
        assert not settings(c, other)[0]["delivery"]
        assert initiative.eligible_plan(c, world, NOW)
        c.execute("UPDATE control SET paused_until=?", (NOW + 3600,))
        apply("lively")
        s, cfg = settings(c, world)
        assert cfg.rules.air == "active" and cfg.rules.contacts["air_model"]
        assert cfg.creative.auto_draw and cfg.creative.auto_space
        assert "public_wall" in cfg.features and not cfg.creative.space_account
        assert value(c, "SELECT paused_until FROM control") == NOW + 3600
        assert not settings(c, other)[0]["delivery"]
        cfg.creative.auto_draw = False
        operations.configure(
            c, world, forms.Config(revision=s["revision"], config=cfg), NOW
        )
        apply("quiet")
        assert not settings(c, world)[0]["delivery"]
        apply("lively")
        assert not settings(c, world)[1].creative.auto_draw
        third = create_active(
            c,
            Target("local", "demo", "bot", "bot-a", "third", "Third"),
            "",
            "Asia/Shanghai",
            NOW,
        )
        assert settings(c, third)[0]["delivery"]


def _step(c, w, project, title, ago, *, share=False):
    event = life.Event(
        title=title,
        project=project,
        visibility="public",
        status="finished",
        start=NOW - ago - 600,
        end=NOW - ago,
        share=share,
        importance=75,
    )
    return life.event(c, w, event, NOW)


def test_reconnect_requires_prior_evidence_in_the_same_private_chat(tmp_path):
    """One person's earlier conversation cannot revive a topic for another subscriber."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        old = _step(c, w, project, "给杯子上釉", 7200)
        for user in ("other", "owner"):
            item = Incoming(
                TARGET, "bot:FriendMessage:" + user, user, "", "", "", uid(), NOW - 3600
            )
            s = people.ingest(c, item)
            people.consent(c, w, s.contact, "reconnect", True, item.at)
            if user == "owner":
                people.consent(c, w, s.contact, "interest", True, item.at)
                c.execute(
                    "INSERT INTO audience_progress VALUES(?,?,?,'mentioned',?)",
                    (w, s.audience, old, item.at),
                )
            else:
                c.execute(
                    "INSERT INTO audience_experience VALUES(?,?,?,'interested',?)",
                    (w, s.contact, project, item.at),
                )
        _step(c, w, project, "开窑后看到雪花纹", 600, share=True)
        assert initiative.consider(c, NOW) == [("offer", "eligible", "same_project")]
        jid = value(c, "SELECT id FROM job")
        j = leases.claim(c, w, jid, NOW)
        assert j["kind"] == "reconnect" and j["contact_id"] == s.contact
        assert j["prior"]["activity"] == "给杯子上釉"
        c.execute(
            "INSERT INTO audience_experience VALUES(?,?,?,'declined',?)",
            (w, s.contact, project, NOW + 1),
        )
        assert leases.recheck(c, j, NOW + 1).code == "declined"


def test_group_interest_can_authorize_a_public_progress_without_duplicate_topic(tmp_path):
    """A configured group interest suffices when its own active sharing is enabled."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        s = people.ingest(
            c,
            Incoming(
                TARGET,
                "bot:GroupMessage:group",
                "user",
                "",
                "group",
                "群",
                uid(),
                NOW - 3600,
            ),
        )
        detail = people.detail(c, w, s.contact, NOW)
        people.edit(
            c,
            w,
            people.Edit(
                contact=s.contact,
                revision=detail["revision"],
                profile=Profile(interest=["陶艺"]),
                permissions={"group_open": {"effect": "allow"}},
            ),
            NOW,
        )
        _step(c, w, project, "陶艺新杯出窑", 600, share=True)
        assert initiative.consider(c, NOW)[0][0] == "offer"
        assert value(c, "SELECT kind FROM candidate") == "group_open"


def test_daily_opt_in_needs_a_relationship_and_participation_before_delivery(tmp_path):
    """An open daily channel cannot initiate contact with a stranger on its own."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        s = people.ingest(
            c,
            Incoming(TARGET, "bot:FriendMessage:one", "one", "", "", "", uid(), NOW - 3600),
        )
        people.consent(c, w, s.contact, "daily", True, NOW - 3600)
        ctx = access(c, w, s.contact, NOW)
        pacing = intensity(c, ctx)
        assert pacing.stranger and pacing.score == 0 and not pacing.primary
        _step(c, w, project, "拉好泥坯", 2700, share=True)
        assert initiative.consider(c, NOW) == [("drop", "low_familiarity", "none")]
        people.update_relation(
            c, ctx.contact, Relation(familiarity=10, trust=10, shared=10), NOW
        )
        _step(c, w, project, "清理杯底", 1800, share=True)
        assert initiative.consider(c, NOW) == [("drop", "low_familiarity", "none")]
        assert not value(c, "SELECT 1 FROM job")
        c.execute(
            "INSERT INTO audience_experience VALUES(?,?,?,'participant',?)",
            (w, s.contact, project, NOW - 900),
        )
        _step(c, w, project, "上好釉色", 600, share=True)
        assert initiative.consider(c, NOW)[0][:2] == ("offer", "eligible")
        leased = leases.claim(c, w, value(c, "SELECT id FROM job"), NOW)
        assert leased
        people.update_relation(c, ctx.contact, Relation(), NOW + 1)
        assert leases.recheck(c, leased, NOW + 1).code == "low_familiarity"


def test_unfamiliar_interest_requires_a_personal_match(tmp_path):
    """A role-wide topic filter is not evidence of a recipient's interests."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (pack({"rules": {"topics": ["陶艺"]}}), w),
        )
        s = people.ingest(
            c,
            Incoming(TARGET, "bot:FriendMessage:one", "one", "", "", "", uid(), NOW - 3600),
        )
        people.consent(c, w, s.contact, "interest", True, NOW - 3600)
        ctx = access(c, w, s.contact, NOW)
        people.update_relation(
            c, ctx.contact, Relation(familiarity=30, trust=30, shared=30), NOW
        )
        pacing = intensity(c, ctx)
        assert pacing.unfamiliar and pacing.score == 30 and pacing.weight == 80
        _step(c, w, project, "拉好泥坯", 1800, share=True)
        assert initiative.consider(c, NOW) == [("drop", "low_familiarity", "none")]
        people.edit(
            c,
            w,
            people.Edit(
                contact=s.contact,
                revision=ctx.contact["revision"],
                profile=Profile(interest=["陶艺"]),
            ),
            NOW,
        )
        _step(c, w, project, "画上云纹", 600, share=True)
        assert initiative.consider(c, NOW)[0][:2] == ("offer", "eligible")


def test_disabled_delivery_discards_pending_intentions(tmp_path):
    """Disabling a role cannot leave a backlog for reactivation."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        _step(c, w, project, "泥坯成形", 600, share=True)
        c.execute("UPDATE world_settings SET delivery=0 WHERE world_id=?", (w,))
        assert initiative.consider(c, NOW) == [("drop", "delivery_off", "none")]
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
        assert not initiative.consider(c, NOW + 1)
        assert not value(c, "SELECT 1 FROM job")


def test_primary_proactive_nomination_schedules_future_milestone_once(tmp_path):
    """An enabled primary user can receive a real upcoming share without a separate subscription."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        s = people.ingest(
            c,
            Incoming(
                TARGET, "bot:FriendMessage:owner", "owner", "", "", "", uid(), NOW - 3600
            ),
        )
        c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (w, s.person))
        event = life.event(
            c,
            w,
            life.Event(
                title="完成杯垫",
                project=project,
                start=NOW + 600,
                end=NOW + 1200,
                share=True,
                importance=70,
            ),
            NOW,
        )
        assert initiative.nominate(c, w, NOW)[0][:2] == ("wait", "early")
        job = job_row(c, w, value(c, "SELECT id FROM job"))
        assert job["contact_id"] == s.contact and job["event_id"] == event
        assert job["starts_at"] == NOW + 1200
        assert assess(c, job, NOW).code == "early"
        assert not initiative.nominate(c, w, NOW + 5)
        life.advance(c, NOW + 1200)
        assert initiative.consider(c, NOW + 1200)[0][:2] == ("drop", "already_planned")
        assert value(c, "SELECT count(*) FROM job") == 1
        assert assess(c, job_row(c, w, job["id"]), NOW + 1200).allowed
        primary.change(
            c, w, primary.Change(revision=1, settings=primary.Options(proactive=False))
        )
        assert assess(c, job_row(c, w, job["id"]), NOW + 1201).code == "permission"


def test_idle_proactive_is_once_per_day_and_respects_primary_opt_out(tmp_path):
    """A recent main-user relationship may start a topic even with no finished event."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        user = people.ingest(
            c,
            Incoming(
                TARGET,
                "bot:FriendMessage:owner",
                "owner",
                "",
                "",
                "",
                uid(),
                NOW - 5 * 3600,
            ),
        )
        c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (w, user.person))
        primary.change(
            c, w, primary.Change(revision=1, settings=primary.Options(proactive=False))
        )
        assert not value(c, "SELECT 1 FROM job")
        assert initiative.nominate(c, w, NOW) == [("drop", "no_audience", "none")]
        primary.change(
            c, w, primary.Change(revision=2, settings=primary.Options(proactive=True))
        )
        assert initiative.nominate(c, w, NOW)[0] == ("offer", "eligible", "idle_contact")
        job = job_row(c, w, value(c, "SELECT id FROM job"))
        assert job["kind"] == "daily" and not job["event_id"]
        c.execute("UPDATE job SET state='done' WHERE id=?", (job["id"],))
        initiative.nominate(c, w, NOW + 900)
        assert value(c, "SELECT count(*) FROM job") == 1


def test_group_can_open_a_known_topic_without_a_public_activity(tmp_path):
    """Opt-in group topic openings can stand on their own, separate from reading the room."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        s = people.ingest(
            c,
            Incoming(
                TARGET, "bot:GroupMessage:g", "user", "", "g", "群", uid(), NOW - 5 * 3600
            ),
        )
        detail = people.detail(c, w, s.contact, NOW)
        people.edit(
            c,
            w,
            people.Edit(
                contact=s.contact,
                revision=detail["revision"],
                profile=Profile(interest=["陶艺"]),
                permissions={"group_open": {"effect": "allow"}},
            ),
            NOW,
        )
        assert initiative.nominate(c, w, NOW)[0] == ("offer", "eligible", "idle_contact")
        job = job_row(c, w, value(c, "SELECT id FROM job"))
        assert (
            job["kind"] == "group_open" and job["topic"] == "陶艺" and not job["event_id"]
        )
        leased = leases.claim(c, w, job["id"], NOW)
        assert leased and leases.reserve(c, leased, NOW)
        leases.finish(c, w, job["id"], "submitted", NOW + 1)
        inc = Incoming(
            TARGET,
            "bot:GroupMessage:g",
            "user",
            "",
            "g",
            "群",
            uid(),
            NOW + 10,
            "这个很有意思",
            wake=True,
            reply_to=TARGET.bot_account,
            quoted=True,
        )
        speaker = people.ingest(c, inc, observing=True)
        conversation.arrived(c, speaker, inc)
        assert (
            value(c, "SELECT responded_at FROM submission WHERE job_id=?", (job["id"],))
            == NOW + 10
        )


def test_pending_private_contact_does_not_block_group_opening(tmp_path):
    """A quiet eligible group can receive its own arrangement during a private wait."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        user = people.ingest(
            c, Incoming(TARGET, "bot:FriendMessage:u", "u", "", "", "", uid(), NOW - 3600)
        )
        private = outreach.create_job(
            c,
            w,
            outreach.Plan(
                contact=user.contact,
                kind="daily",
                topic="私人话题",
                start=NOW,
                end=NOW + 3600,
            ),
            NOW,
            origin="life",
            source=uid(),
            reason="idle_contact",
        )
        c.execute("UPDATE job SET state='waiting' WHERE id=?", (private,))
        group = people.ingest(
            c,
            Incoming(
                TARGET, "bot:GroupMessage:g", "u", "", "g", "群", uid(), NOW - 30 * 60
            ),
        )
        detail = people.detail(c, w, group.contact, NOW)
        people.edit(
            c,
            w,
            people.Edit(
                contact=group.contact,
                revision=detail["revision"],
                permissions={"group_open": {"effect": "allow"}},
            ),
            NOW,
        )
        assert initiative.nominate(c, w, NOW) == [("offer", "eligible", "idle_contact")]
        assert value(c, "SELECT count(*) FROM candidate WHERE kind='group_open'") == 1
        assert value(c, "SELECT state FROM job WHERE id=?", (private,)) == "waiting"
        initiative.nominate(c, w, NOW + 900)
        assert value(c, "SELECT count(*) FROM candidate WHERE kind='group_open'") == 1


def test_active_groups_get_independent_pending_openings(tmp_path):
    """A busy group gets an arrangement before its next quiet opportunity."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        for group in ("one", "two"):
            scope = people.ingest(
                c,
                Incoming(
                    TARGET,
                    f"bot:GroupMessage:{group}",
                    "user",
                    "",
                    group,
                    "群",
                    uid(),
                    NOW - 10,
                ),
            )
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
        initiative.nominate(c, w, NOW)
        jobs = c.execute("SELECT id FROM job WHERE state='waiting'").fetchall()
        assert len(jobs) == 2
        for row in jobs:
            job = job_row(c, w, row[0])
            assert job["kind"] == "group_open" and job["starts_at"] > NOW
            assert not leases.claim(c, w, job["id"], NOW)
            # A new group message immediately before the arranged time moves
            # delivery back to the configured quiet interval.
            c.execute(
                "UPDATE contact SET last_in=? WHERE world_id=? AND id=?",
                (job["starts_at"] - 1, w, job["contact_id"]),
            )
            assert assess(c, job, job["starts_at"]).code == "recent"
        initiative.nominate(c, w, NOW + 30)
        assert value(c, "SELECT count(*) FROM candidate WHERE kind='group_open'") == 2


def test_multiple_private_and_group_conversations_schedule_independently(tmp_path):
    """A single scheduler cycle can nominate several independent conversations."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        for user in ("owner", "friend"):
            s = people.ingest(
                c,
                Incoming(
                    TARGET,
                    "bot:FriendMessage:" + user,
                    user,
                    "",
                    "",
                    "",
                    uid(),
                    NOW - 5 * 3600,
                ),
            )
            c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (w, s.person))
        for group in ("g1", "g2"):
            s = people.ingest(
                c,
                Incoming(
                    TARGET,
                    "bot:GroupMessage:" + group,
                    "member",
                    "",
                    group,
                    "群",
                    uid(),
                    NOW - 3600,
                ),
            )
            people.edit(
                c,
                w,
                people.Edit(
                    contact=s.contact,
                    revision=people.detail(c, w, s.contact, NOW)["revision"],
                    permissions={"group_open": {"effect": "allow"}},
                ),
                NOW,
            )
        initiative.nominate(c, w, NOW)
        assert value(c, "SELECT count(*) FROM candidate WHERE kind='daily'") == 2
        assert value(c, "SELECT count(*) FROM candidate WHERE kind='group_open'") == 2
        assert value(c, "SELECT count(DISTINCT contact_id) FROM candidate") == 4
        initiative.nominate(c, w, NOW + 900)
        assert value(c, "SELECT count(*) FROM candidate") == 4
        listing = operations.execute(
            c, "outreach_sessions", w, 1, forms.ListQuery(), NOW, prompts=None
        )
        assert listing["summary"] == {"sessions": 4, "pending": 4}
        assert all(item["pending"] == 1 for item in listing["items"])


def test_presets_and_unanswered_contact_backoff(tmp_path):
    """Existing presets get independent initiative levels; unrelated group traffic cannot reset decay."""
    assert (
        RoleDefaults.model_validate({"preset": "quiet", "rules": {}}).rules.initiative_level
        == "quiet"
    )
    assert (
        RoleDefaults.model_validate(
            {"preset": "lively", "rules": {}}
        ).rules.initiative_level
        == "active"
    )
    assert len({p["rules"]["initiative_level"] for p in RECOMMENDATIONS.values()}) == 3
    assert Rules().air_daily == -1
    assert all(p["rules"]["air_daily"] == -1 for p in RECOMMENDATIONS.values())
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        for group in (False, True):
            s = people.ingest(
                c,
                Incoming(
                    TARGET,
                    "bot:GroupMessage:g" if group else "bot:FriendMessage:u",
                    "u",
                    "",
                    "g" if group else "",
                    "",
                    uid(),
                    NOW - 5 * 3600,
                ),
            )
            kind = "group_open" if group else "daily"
            at = NOW - 3 * 3600
            job = outreach.create_job(
                c,
                w,
                outreach.Plan(
                    contact=s.contact, kind=kind, topic="陶艺", start=at, end=NOW + 3600
                ),
                at,
                origin="life",
                source=uid(),
                reason="idle_contact",
            )
            c.execute("INSERT INTO outbox VALUES(?,?,'failed',?,NULL)", (w, job, at))
            c.execute(
                "INSERT INTO submission VALUES(?,?,?,?,?,?,NULL,NULL)",
                (w, job, s.contact, kind, digest("陶艺"), at),
            )
            ctx = access(c, w, s.contact, NOW)
            assert engagement(c, ctx, kind, NOW) == (0, 0)
            c.execute(
                "UPDATE outbox SET phase='confirmed' WHERE world_id=? AND job_id=?",
                (w, job),
            )
            penalty, due = engagement(c, ctx, kind, NOW)
            assert penalty > 0 and due > NOW
            c.execute(
                "UPDATE contact SET last_in=? WHERE world_id=? AND id=?",
                (NOW, w, s.contact),
            )
            ctx = access(c, w, s.contact, NOW)
            assert bool(engagement(c, ctx, kind, NOW)[0]) == group
            c.execute(
                "UPDATE submission SET responded_at=? WHERE world_id=? AND job_id=?",
                (NOW, w, job),
            )
            assert engagement(c, ctx, kind, NOW) == (0, 0)


def test_account_contact_cap_defaults_to_unlimited(tmp_path):
    """Other conversations never consume a recipient's default daily allowance."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        first = people.ingest(
            c,
            Incoming(TARGET, "bot:FriendMessage:one", "one", "", "", "", uid(), NOW - 3600),
        )
        second = people.ingest(
            c,
            Incoming(TARGET, "bot:FriendMessage:two", "two", "", "", "", uid(), NOW - 3600),
        )
        at = NOW - 3600
        for index in range(20):
            job = outreach.create_job(
                c,
                w,
                outreach.Plan(
                    contact=first.contact,
                    kind="daily",
                    topic=str(index),
                    start=at,
                    end=NOW + 3600,
                ),
                at,
                origin="life",
                source=uid(),
            )
            c.execute("INSERT INTO outbox VALUES(?,?,'confirmed',?,NULL)", (w, job, at))
            c.execute(
                "INSERT INTO submission VALUES(?,?,?,?,?,?,?,NULL)",
                (w, job, first.contact, "daily", digest(index), at, at + 1),
            )
        ctx = access(c, w, second.contact, NOW)
        assert ctx.config.account_cap == -1
        candidate = {"world_id": w, "id": uid(), "kind": "daily", "topic": "新的话题"}
        assert frequency(c, candidate, ctx, NOW) is None
        ctx.config.account_cap = 1
        assert frequency(c, candidate, ctx, NOW).code == "account_cap"


def test_group_reply_has_no_implicit_daily_or_account_cap(tmp_path):
    """Group replies have separate limits and cannot exhaust proactive opening quotas."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        s = people.ingest(
            c,
            Incoming(TARGET, "bot:GroupMessage:g", "u", "", "g", "", uid(), NOW - 3600),
        )
        c.execute(
            "UPDATE world_settings SET settings=json_set(settings,'$.account_cap',1) WHERE world_id=?",
            (w,),
        )
        at = NOW - 3600
        for index in range(101):
            job = outreach.create_job(
                c,
                w,
                outreach.Plan(
                    contact=s.contact,
                    kind="group_reply",
                    topic=str(index),
                    start=at,
                    end=NOW + 3600,
                ),
                at,
                origin="life",
                source=uid(),
            )
            c.execute("INSERT INTO outbox VALUES(?,?,'confirmed',?,NULL)", (w, job, at))
            c.execute(
                "INSERT INTO submission VALUES(?,?,?,?,?,?,?,NULL)",
                (w, job, s.contact, "group_reply", digest(index), at, at + 1),
            )
        ctx = access(c, w, s.contact, NOW)
        candidate = {"world_id": w, "id": uid(), "kind": "group_reply"}
        assert frequency(c, candidate, ctx, NOW) is None
        opening = {**candidate, "kind": "group_open", "topic": "新的话题"}
        assert frequency(c, opening, ctx, NOW) is None
        ctx.config.account_cap = 0
        assert frequency(c, candidate, ctx, NOW) is None
        assert frequency(c, opening, ctx, NOW).code == "account_cap"
        ctx.rules.per_kind["group_reply"] = 100
        assert frequency(c, candidate, ctx, NOW).code == "daily_cap"
        people.edit(
            c,
            w,
            people.Edit(
                contact=s.contact,
                revision=people.detail(c, w, s.contact, NOW)["revision"],
                rules={"air_daily": 2},
            ),
            NOW,
        )
        ctx = access(c, w, s.contact, NOW)
        assert ctx.rules.air_daily == 2
        assert frequency(c, candidate, ctx, NOW).code == "daily_cap"


def test_upgrade_group_reply_presets_and_explicit_contact_limits(tmp_path):
    """Migrate materialized defaults while retaining a separately configured group ceiling."""
    legacy = tmp_path / "migrations"
    legacy.mkdir()
    for script in sorted(MIGRATIONS.glob("*.sql"))[:30]:
        copyfile(script, legacy / script.name)
    path = tmp_path / "yunqi.sqlite"
    with closing(migrate(path, legacy)) as c:
        c.execute(
            "UPDATE control SET permits=?",
            (pack({"role_defaults": {"preset": "lively", "rules": {"air_daily": 8}}}),),
        )
        w, _ = _world(c)
        group = people.ingest(
            c,
            Incoming(TARGET, "bot:GroupMessage:g", "u", "", "g", "", uid(), NOW),
        )
        c.execute(
            "UPDATE world_settings SET settings=json_set(settings,'$.preset','lively','$.rules.air_daily',8) WHERE world_id=?",
            (w,),
        )
        # Seed the actual v030 storage format, before conversation layers existed.
        c.execute(
            "UPDATE contact SET overrides=? WHERE world_id=? AND id=?",
            (pack({"air_daily": 2}), w, group.contact),
        )
    with closing(migrate(path)) as c:
        assert (
            value(
                c,
                "SELECT json_extract(permits,'$.role_defaults.rules.air_daily') FROM control",
            )
            == -1
        )
        assert settings(c, w)[1].rules.air_daily == -1
        assert access(c, w, group.contact, NOW).rules.air_daily == 2


def test_recovered_updates_reserve_one_contact_at_a_time(tmp_path):
    """Several completed activities should not flood the same conversation on recovery."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        s = people.ingest(
            c,
            Incoming(
                TARGET, "bot:FriendMessage:user", "user", "", "", "", uid(), NOW - 610
            ),
        )
        people.consent(c, w, s.contact, "daily", True, NOW - 600)
        c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (w, s.person))
        people.update_relation(
            c,
            access(c, w, s.contact, NOW).contact,
            Relation(familiarity=90, trust=90, shared=90),
            NOW,
        )
        _step(c, w, "", "读书", 3600, share=True)
        fresh = _step(c, w, project, "画完速写", 60, share=True)
        initiative.consider(c, NOW)
        initiative.nominate(c, w, NOW)
        assert (
            value(c, "SELECT count(*) FROM candidate WHERE contact_id=?", (s.contact,)) == 1
        )
        assert value(c, "SELECT event_id FROM candidate") == fresh


def test_primary_ranking_respects_relationship_permission_and_minimum_gap(tmp_path):
    """Higher preference can win an eligible event, not override a hard limit."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, project = _world(c)
        for name in ("guest", "owner"):
            s = people.ingest(
                c,
                Incoming(
                    TARGET, "bot:FriendMessage:" + name, name, "", "", "", uid(), NOW - 610
                ),
            )
            people.consent(c, w, s.contact, "daily", True, NOW - 600)
        c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (w, s.person))
        people.update_relation(
            c,
            access(c, w, s.contact, NOW).contact,
            Relation(familiarity=90, trust=90, shared=90),
            NOW,
        )
        _step(c, w, project, "给小杯补上花纹", 60, share=True)
        assert initiative.consider(c, NOW)[0][:2] == ("offer", "eligible")
        jid = value(c, "SELECT job_id FROM candidate")
        job = job_row(c, w, jid)
        assert job["contact_id"] == s.contact
        early = assess(c, {**job, "starts_at": NOW - 60}, NOW - 11)
        assert early.code == "recent" and early.next_at == NOW - 10
        people.consent(c, w, s.contact, "relation", False, NOW + 1)
        assert assess(c, job_row(c, w, jid), NOW + 1).code == "recent"
        primary.change(c, w, primary.Change(revision=1, settings=primary.Options(weight=0)))
        assert assess(c, job_row(c, w, jid), NOW + 2).code == "initiative_off"
        plan = outreach.Plan(
            contact=s.contact, topic="提醒喝水", start=NOW + 30, end=NOW + 600
        )
        promised = outreach.arrange(c, w, plan, NOW + 3, source="self")
        assert assess(c, job_row(c, w, promised), NOW + 30).allowed


def test_reenable_skips_missed_ritual_and_never_requeues_a_promise(tmp_path):
    """A disabled date is skipped even if its original window has not ended."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w, _ = _world(c)
        s = people.ingest(
            c, Incoming(TARGET, "bot:FriendMessage:user", "user", "", "", "", uid(), NOW)
        )
        plan = outreach.Plan(
            contact=s.contact, topic="带伞", start=NOW + 600, end=NOW + 4200
        )
        once = outreach.arrange(c, w, plan, NOW, source="self")
        ritual = plan.model_copy(
            update={"kind": "ritual", "repeat": "daily", "topic": "午休"}
        )
        outreach.arrange(c, w, ritual, NOW, source="self")
        c.execute("UPDATE world_settings SET delivery=0 WHERE world_id=?", (w,))
        leases.recover(c, NOW + 1)
        assert job_row(c, w, once)["reason"] == "delivery_off"
        assert value(c, "SELECT state FROM commitment WHERE kind='promise'") == "cancelled"
        with pytest.raises(Problem):
            outreach.arrange(c, w, plan.model_copy(update={"topic": "寄信"}), NOW + 2)
        later = NOW + 86400 + 900
        outreach.rituals(c, later)
        assert not leases.due(c, later)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
        outreach.rituals(c, later, resume_world=w)
        assert (
            value(c, "SELECT next_at FROM job WHERE state='ready'")
            == plan.start + 2 * 86400
        )
        assert not leases.due(c, later)


def test_group_interest_needs_a_current_open_turn_and_model_agreement(
    tmp_path, monkeypatch
):
    """Natural mode reviews ordinary statements and model decisions still protect private data."""
    monkeypatch.setattr(air, "clock", lambda: NOW)
    db = Database(tmp_path)
    calls = []

    class Model:
        async def run(self, world, slot, data, **kwargs):
            await db.read(kwargs["check"])
            calls.append(data)
            return {
                "action": "skip" if len(calls) <= 2 else "reply",
                "ref": "m0",
                "reason": "new_progress",
                "tone": "light",
                "intent": "分享杯子上的雪花纹",
                "use_fact": True,
            }

    def setup(c):
        w, project = _world(c)
        source = _step(c, w, project, "给杯子画了雪花纹", 1800)
        _step(c, w, "", "整理花架", 600)
        s = people.ingest(
            c, Incoming(TARGET, "bot:GroupMessage:g", "one", "", "g", "", uid(), NOW - 10)
        )
        people.edit(
            c,
            w,
            people.Edit.model_validate(
                {
                    "contact": s.contact,
                    "revision": 1,
                    "rules": {"air": "natural"},
                    "permissions": {
                        k: {"effect": "allow"}
                        for k in ("observe", "group_reply", "air_model")
                    },
                }
            ),
            NOW - 10,
        )
        private = people.ingest(
            c, Incoming(TARGET, "bot:FriendMessage:one", "one", "", "", "", uid(), NOW - 10)
        )
        people.update_relation(
            c,
            access(c, w, private.contact, NOW).contact,
            Relation(familiarity=90, trust=90, shared=90),
            NOW,
        )
        return w, source

    async def exercise():
        await db.open()
        try:
            w, source = await db.write(setup)
            service = air.Air(db, Model())
            for text in (
                "后来呢？",
                "大家玩过陶艺吗，算了不用了",
                "陶艺杯子雪花纹很细腻",
                "最近开始玩陶艺，挺有意思",
                "陶艺杯子雪花纹很细腻",
            ):
                inc = Incoming(
                    TARGET,
                    "bot:GroupMessage:g",
                    "one",
                    "",
                    "g",
                    "",
                    uid(),
                    NOW - 4,
                    text,
                    wake=False,
                )
                s = await db.write(lambda c, inc=inc: people.ingest(c, inc, observing=True))
                service.feed(s, inc, 3)
                await service.evaluate(service.take(NOW)[0], allow_model=True)
                if text.startswith("最近"):
                    assert len(calls) == 2
                    assert not await db.read(lambda c: value(c, "SELECT 1 FROM job"))
                    await db.write(
                        lambda c, person=s.person: (
                            c.execute(
                                "INSERT INTO primary_identity VALUES(?,?,'add')",
                                (w, person),
                            ).rowcount
                        )
                    )
            assert len(calls) == 3 and "代号青瓷" not in str(calls)
            assert "给杯子画了雪花纹" in str(calls[-1]) and "整理花架" not in str(calls)
            jid = await db.read(lambda c: value(c, "SELECT id FROM job"))
            j = await db.write(lambda c: leases.claim(c, w, jid, NOW))
            assert j["event_id"] == source and await db.read(
                lambda c: service.valid(c, j, NOW)
            )
            await db.write(
                lambda c: primary.change(
                    c, w, primary.Change(revision=1, settings=primary.Options(weight=0))
                )
            )
            assert not await db.read(lambda c: service.valid(c, j, NOW))
            await db.write(lambda c: leases.recover(c, NOW + 1))
            assert await db.read(lambda c: job_row(c, w, jid)["state"]) == "cancelled"
        finally:
            await db.close()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("mode", "next_reason", "topic"),
    [
        ("natural", "follow_up", ""),
        ("off", "follow_up", ""),
        ("natural", "new_progress", ""),
        ("natural", "follow_up", "游戏"),
        ("off", "follow_up", "游戏"),
    ],
)
def test_group_opener_short_answer_can_continue(
    tmp_path, monkeypatch, mode, next_reason, topic
):
    """An adjacent short answer to the role's own question can start a follow-up."""
    clock_at = [NOW]
    monkeypatch.setattr(air, "clock", lambda: clock_at[0])
    db = Database(tmp_path)
    calls = []

    class Model:
        async def run(self, world, slot, data, **kwargs):
            await db.read(kwargs["check"])
            calls.append(data)
            reason = "follow_up" if len(calls) == 1 else next_reason
            return {"action": "reply", "ref": "m0", "reason": reason, "tone": "light"}

    def setup(c):
        w, _ = _world(c)
        s = people.ingest(
            c, Incoming(TARGET, "bot:GroupMessage:g", "one", "", "g", "", uid(), NOW - 3600)
        )
        people.edit(
            c,
            w,
            people.Edit.model_validate(
                {
                    "contact": s.contact,
                    "revision": 1,
                    "rules": {"air": mode, "topics": [topic] if topic else []},
                    "permissions": {
                        k: {"effect": "allow"}
                        for k in ("group_open", "observe", "group_reply", "air_model")
                    },
                }
            ),
            NOW - 60,
        )
        previous = Incoming(
            TARGET,
            "bot:GroupMessage:g",
            "one",
            "群友",
            "g",
            "",
            uid(),
            NOW - 850,
            "最近在玩游戏",
            wake=False,
        )
        old_scope = people.ingest(c, previous, observing=True)
        jid = outreach.create_job(
            c,
            w,
            outreach.Plan(
                contact=s.contact,
                kind="group_open",
                topic=topic or "群内自然话题",
                start=NOW - 30,
                end=NOW + 3600,
            ),
            NOW - 30,
            origin="life",
            source=uid(),
            reason="idle_contact",
        )
        leased = leases.claim(c, w, jid, NOW - 20)
        assert leased and leases.reserve(c, leased, NOW - 20)
        leases.finish(
            c,
            w,
            jid,
            "submitted",
            NOW - 10,
            submitted_text="你们有没有那种玩了好久还舍不得通关的游戏",
        )
        return w, jid, old_scope, previous

    async def exercise():
        await db.open()
        try:
            w, opening, old_scope, previous = await db.write(setup)
            service = air.Air(db, Model())
            service.remember(old_scope, previous)
            inc = Incoming(
                TARGET,
                "bot:GroupMessage:g",
                "one",
                "",
                "g",
                "",
                uid(),
                NOW - 4,
                "原神",
                wake=False,
            )
            s = await db.write(lambda c: people.ingest(c, inc, observing=True))
            service.feed(s, inc, 3)
            await service.evaluate(service.take(NOW)[0], allow_model=True)
            jid = await db.read(
                lambda c: value(c, "SELECT job_id FROM candidate WHERE kind='group_reply'")
            )
            assert jid
            assert "原神" in service.line(jid, s.generation)["public_thread"]
            assert "舍不得通关" in service.line(jid, s.generation)["public_thread"]
            assert bool(calls) == (mode == "natural")
            if calls:
                assert calls[0]["contribution"]["角色上一条发言编号"] == "h1"
                assert pack(calls[0]).count("舍不得通关") == 1
                assert [(item[2], item[5], item[6]) for item in calls[0]["thread"]] == [
                    ("最近在玩游戏", "user", "history"),
                    ("你们有没有那种玩了好久还舍不得通关的游戏", "assistant", "history"),
                    ("原神", "user", "current"),
                ]
            assert (
                await db.read(
                    lambda c: people.detail(c, w, s.subject, NOW)["relation"]["score"]
                )
                > 0
            )
            assert (
                await db.read(
                    lambda c: value(
                        c, "SELECT responded_at FROM submission WHERE job_id=?", (opening,)
                    )
                )
                == inc.at
            )

            # The second turn is a reply to the actual first continuation, and
            # should be eligible before the ordinary unsolicited-message gap.
            def submit(c):
                leased = leases.claim(c, w, jid, NOW)
                assert leased and leases.reserve(c, leased, NOW)
                leases.finish(
                    c,
                    w,
                    jid,
                    "submitted",
                    NOW + 1,
                    submitted_text="游戏里的猫和狗你更喜欢哪个？",
                )

            await db.write(submit)
            if mode == "natural":
                recent = await db.read(
                    lambda c: service.recent_dialogue(
                        c, access(c, w, s.contact, NOW + 1), s.umo, s.epoch, NOW + 1
                    )
                )
                assert [(turn["role"], turn["text"]) for turn in recent[-3:]] == [
                    ("assistant", "你们有没有那种玩了好久还舍不得通关的游戏"),
                    ("user", "原神"),
                    ("assistant", "游戏里的猫和狗你更喜欢哪个？"),
                ]
            reply_at = NOW + (2 if mode == "natural" else 11)
            clock_at[0] = reply_at + 4
            reply = Incoming(
                TARGET,
                "bot:GroupMessage:g",
                "one",
                "群友",
                "g",
                "",
                uid(),
                reply_at,
                "猫",
                wake=False,
            )
            next_scope = await db.write(lambda c: people.ingest(c, reply, observing=True))
            service.feed(next_scope, reply, 3)
            await service.evaluate(service.take(clock_at[0])[0], allow_model=True)
            if mode == "natural":
                # The answer arrived during the cooldown and is still current.
                assert not service.take(clock_at[0])
                clock_at[0] = service.deadline(NOW + 32)
                assert clock_at[0] < reply_at + 30
                await service.evaluate(service.take(clock_at[0])[0], allow_model=True)
            second = await db.read(
                lambda c: value(
                    c,
                    "SELECT job_id FROM candidate WHERE kind='group_reply' AND job_id<>?",
                    (jid,),
                )
            )
            if next_reason == "new_progress":
                # An unrelated contribution cannot borrow the shorter follow-up delay.
                assert not second
                assert await db.read(
                    lambda c: value(
                        c, "SELECT count(*) FROM observation WHERE reason='cooldown'"
                    )
                )
                return
            assert second
            assert (
                "游戏里的猫和狗你更喜欢哪个"
                in service.line(second, next_scope.generation)["public_thread"]
            )
            assert (
                await db.read(
                    lambda c: value(
                        c,
                        "SELECT count(*) FROM relation_evidence WHERE contact_id=? AND kind='conversation'",
                        (s.subject,),
                    )
                )
                == 1
            )
        finally:
            await db.close()

    asyncio.run(exercise())
