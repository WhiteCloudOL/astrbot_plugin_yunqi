"""Ensure preference ownership follows verified endpoints across persona switches."""

from contextlib import closing
from dataclasses import replace
from shutil import copyfile
from types import SimpleNamespace

import pytest
from active_roles import enable

from yunqi.domain.core import Conflict, Incoming, Target, clock, pack, uid, unpack
from yunqi.domain.policy import access, settings
from yunqi.domain.settings import RoleDefaults, WorldConfig
from yunqi.services import (
    bindings,
    learning,
    life,
    people,
    platforms,
    preferences,
    role_life_sync,
)
from yunqi.storage.database import MIGRATIONS, migrate, value
from yunqi.web import forms, operations, views
from yunqi.web import policy_editor as editor

A = Target("host", "aiocqhttp", "one", "111", "one", "小栖")
B = replace(A, persona_key="two", persona_name="小森")
ZONE = "Asia/Shanghai"


def _role(c, target, now, *adapters):
    persona = bindings.profile_target(
        target.host_key, target.persona_key, target.persona_name
    )
    world = bindings.create(c, persona, "", ZONE, now)
    if adapters:
        enable(c, world, *adapters)
    return world


def _inbox(c, target, now, user="12", group=""):
    suffix = "GroupMessage:" + group if group else "FriendMessage:" + user
    incoming = Incoming(
        target, target.adapter + ":" + suffix, user, "好友", group, "", uid(), now, "你好"
    )
    assert bindings.discover(c, incoming, ZONE)
    scope = people.ingest(c, incoming)
    assert scope
    return scope


def _save(c, w, now, *, endpoint="", contact="", change=None, **params):
    scope = editor.Scope(endpoint=endpoint, contact=contact)
    before = editor.snapshot(c, w, 1, scope)
    cfg = WorldConfig.model_validate(before["config"]) if change else None
    if change:
        change(cfg)
    return editor.save(
        c,
        w,
        1,
        editor.Change(
            **scope.model_dump(), revision=before["revision"], config=cfg, **params
        ),
        now,
    )


def test_parent_changes_do_not_leak_between_logins_or_erase_an_explicit_switch(tmp_path):
    """Keep equal-valued pins when a sibling changes and reject stale editor writes."""
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        now = clock()
        w = _role(c, A, now, "one", "two")
        other = _role(c, B, now, "one")
        first = _inbox(c, A, now)
        same = _inbox(c, B, now)
        elsewhere = _inbox(c, replace(A, adapter="two"), now)
        _save(
            c,
            w,
            now,
            endpoint="one",
            change=lambda cfg: setattr(cfg, "proactive_delivery", False),
            pin_delivery=True,
        )
        _save(
            c,
            w,
            now,
            endpoint="one",
            change=lambda cfg: setattr(cfg.rules, "use_timing", True),
        )
        before = editor.snapshot(c, w, 1, editor.Scope(contact=first.contact))
        _save(
            c,
            w,
            now,
            change=lambda cfg: setattr(cfg, "proactive_delivery", True),
            confirm=True,
        )
        with pytest.raises(Conflict):
            editor.save(
                c,
                w,
                1,
                editor.Change(
                    contact=first.contact, revision=before["revision"], pause=now + 60
                ),
                now,
            )
        assert not access(c, w, first.contact, now).settings["delivery"]
        assert not access(c, other, same.contact, now).settings["delivery"]
        assert access(c, w, elsewhere.contact, now).settings["delivery"]
        _save(
            c,
            w,
            now,
            contact=first.contact,
            change=lambda cfg: setattr(cfg, "proactive_delivery", True),
            confirm=True,
        )
        assert access(c, other, same.contact, now).settings["delivery"]
        _save(c, w, now, endpoint="one", pause=now + 90)
        _save(c, w, now, contact=first.contact, pause=now + 60)
        _save(c, w, now, contact=first.contact, pause=0)
        assert access(c, other, same.contact, now).paused_until == now + 90
        assert not access(c, w, elsewhere.contact, now).paused_until
        assert access(c, other, same.contact, now).rules.use_timing
        assert not access(c, w, elsewhere.contact, now).rules.use_timing
        assert "rules" not in unpack(
            value(c, "SELECT settings FROM world_settings WHERE world_id=?", (w,))
        )


@pytest.mark.parametrize("endpoint", ["", "one", None])
def test_memory_scope_change_invalidates_in_flight_writes_but_allows_revocation(
    tmp_path, endpoint
):
    """A scope edit must supersede a prepared write before the external call."""
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        now = clock()
        preferences.initialize(c, {}, "", now)
        w = _role(c, A, now, "one")
        identity = SimpleNamespace(
            inventoried=True,
            source=A.host_key,
            personas={A.persona_name: SimpleNamespace(key=A.persona_key, reliable=True)},
        )
        life.event(
            c, w, life.Event(title="写生", start=now - 900, end=now, status="finished"), now
        )
        item = role_life_sync.prepare(c, identity, now)
        assert item["action"] == "write" and role_life_sync.current(c, item)
        if endpoint is None:
            defaults = RoleDefaults()
            defaults.features.remove("memory")
            operations.execute(
                c,
                "global_save",
                "",
                0,
                forms.Global(
                    revision=value(c, "SELECT revision FROM control"),
                    role_defaults=defaults,
                ),
                now,
                prompts=None,
            )
        else:
            _save(
                c,
                w,
                now,
                endpoint=endpoint,
                change=lambda cfg: cfg.features.remove("memory"),
            )
        assert not role_life_sync.current(c, item)
        revoke = role_life_sync.prepare(c, identity, now + 1)
        assert revoke is not None
        assert revoke["action"] == "revoke" and role_life_sync.current(c, revoke)
        assert (
            revoke["revision"] > item["revision"]
            and revoke["source_id"] == item["source_id"]
        )


@pytest.mark.parametrize("single_session", [False, True])
def test_scoped_delivery_schedules_the_role_without_global_opt_in(tmp_path, single_session):
    """An enabled conversation needs both the periodic scan and completion notices."""
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        now = clock()
        w = _role(c, A, now, "one", "two")
        first = _inbox(c, A, now)
        scope = {"contact": first.contact} if single_session else {"endpoint": "one"}
        _save(
            c,
            w,
            now,
            **scope,
            change=lambda cfg: setattr(cfg, "proactive_delivery", True),
            confirm=True,
        )
        assert not settings(c, w)[0]["delivery"]
        assert access(c, w, first.contact, now).settings["delivery"]
        assert (
            value(
                c, "SELECT count(*) FROM cycle WHERE world_id=? AND kind='initiative'", (w,)
            )
            == 1
        )
        event = life.event(
            c,
            w,
            life.Event(
                title="画完速写", start=now - 900, end=now, status="finished", share=True
            ),
            now,
        )
        assert (
            value(
                c,
                "SELECT next_at FROM share_intent WHERE world_id=? AND event_id=?",
                (w, event),
            )
            == now
        )


def test_delivery_status_tracks_enabled_sessions_and_scoped_pauses(tmp_path):
    """Never display an inactive instance as running or resume a different target."""
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        now = clock()
        w = _role(c, A, now, "one", "two")
        first = _inbox(c, A, now)
        other = _inbox(c, replace(A, adapter="two"), now, group="project")

        def status():
            return next(item for item in bindings.catalog(c) if item["id"] == w)

        def turn_on(cfg):
            cfg.proactive_delivery = True

        assert not status()["delivery"]
        _save(c, w, now, endpoint="two", change=turn_on, confirm=True)
        result = status()
        assert result["delivery"] and result["partial_delivery"]
        assert result["delivery_target"] == {"endpoint": "two"}
        assert not people.detail(c, w, first.contact, now)["delivery"]
        assert people.detail(c, w, other.contact, now)["delivery"]
        _save(c, w, now, endpoint="two", pause=now + 1800)
        assert status()["pause_target"] == {"endpoint": "two"}
        assert views.initiative_status(c, w, now)["status"] == "paused"
        assert views.today(c, w, now)["pause"] == now + 1800
        _save(c, w, now, contact=first.contact, change=turn_on, confirm=True)
        result = status()
        assert result["pause_until"] <= now < result["latest_pause"]
        assert views.initiative_status(c, w, now)["status"] != "paused"
        query = views.ListQuery(contact=other.contact)
        summary = views.jobs(c, w, query, now=now)["summary"]
        assert summary["pause"] == now + 1800 and summary["delivery"]
        _save(c, w, now, endpoint="two", pause=0)
        _save(c, w, now, contact=first.contact, pause=now + 600)
        assert status()["pause_target"] == {"contact": first.contact}
        c.execute("DELETE FROM platform_enabled WHERE world_id=? AND adapter='two'", (w,))
        result = status()
        assert result["delivery_target"] == {"contact": first.contact}
        assert result["pause_until"] == now + 600
        assert not people.detail(c, w, other.contact, now)["platform_enabled"]


def test_equal_overrides_reset_independently_and_publishing_hours_stay_valid(tmp_path):
    """An upstream edit must never collapse an active publishing period or re-pin a reset."""
    with closing(migrate(tmp_path / "window.sqlite")) as c:
        now = clock()
        w = _role(c, A, now, "one")

        def local(cfg):
            cfg.creative.space_start = "19:00"
            cfg.rules.use_timing = True
            cfg.rules.voice = True
            cfg.features.remove("learning")

        def upstream(cfg):
            cfg.creative.space_end = "19:00"
            cfg.rules.use_timing = True
            cfg.rules.voice = True
            cfg.features.remove("learning")

        _save(c, w, now, endpoint="one", change=local)
        _save(c, w, now, change=upstream)
        role = settings(c, w, adapter="one")[1]
        assert (role.creative.space_start, role.creative.space_end) == ("19:00", "21:00")

        def reset(cfg):
            cfg.creative.space_start = "18:00"
            cfg.creative.space_end = "19:00"

        _save(
            c,
            w,
            now,
            endpoint="one",
            change=reset,
            inherit=["rules.voice", "features.learning"],
        )

        def later(cfg):
            cfg.creative.space_end = "20:00"
            cfg.rules.use_timing = False
            cfg.rules.voice = False
            cfg.features.append("learning")

        _save(c, w, now, change=later)
        role = settings(c, w, adapter="one")[1]
        assert role.creative.space_end == "20:00"
        assert role.rules.use_timing and not role.rules.voice
        assert "learning" in role.features


def test_drawing_caps_keep_an_explicit_zero_and_reset_to_the_group_platform(tmp_path):
    """A group pin can match its platform and still survive a later limit increase."""
    from yunqi.domain.core import Problem
    from yunqi.services import drawing_quota

    with closing(migrate(tmp_path / "limits.sqlite")) as c:
        now = clock()
        w = _role(c, A, now, "one", "two")
        group = _inbox(c, A, now, group="club")
        peer = _inbox(c, A, now, user="34", group="club")
        other = _inbox(c, replace(A, adapter="two"), now, group="club")

        def disable(cfg):
            cfg.rules.draw_requested_limit = 0

        _save(c, w, now, endpoint="one", change=disable)
        _save(
            c,
            w,
            now,
            contact=group.contact,
            change=disable,
            pin_drawing=["draw_requested_limit"],
        )
        drawing_quota.reserve(c, "other", w, other.subject, now, auto=False)

        def allow_one(cfg):
            cfg.rules.draw_requested_limit = 1

        _save(c, w, now, endpoint="one", change=allow_one)
        with pytest.raises(Problem, match="当前会话"):
            drawing_quota.reserve(c, "blocked", w, peer.subject, now, auto=False)
        _save(
            c,
            w,
            now,
            contact=group.contact,
            change=allow_one,
            inherit=["rules.draw_requested_limit"],
        )
        drawing_quota.reserve(c, "first", w, group.subject, now, auto=False)
        with pytest.raises(Problem, match="当前会话"):
            drawing_quota.reserve(c, "second", w, peer.subject, now, auto=False)
        _save(
            c,
            w,
            now,
            endpoint="one",
            change=lambda cfg: setattr(cfg.rules, "draw_requested_limit", -1),
        )
        drawing_quota.reserve(c, "second", w, peer.subject, now, auto=False)


def test_person_editor_and_policy_share_the_same_conversation_without_sharing_profiles(
    tmp_path,
):
    """Keep the contact sheet, preset, group, and account views consistent."""
    now = clock()
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        w = _role(c, A, now, "one")
        other = _role(c, B, now, "one")
        person = _inbox(c, A, now)
        peer = _inbox(c, B, now)
        group = _inbox(c, A, now, group="33")
        member = _inbox(c, B, now, group="33")
        info = people.detail(c, w, person.contact, now)
        people.edit(
            c,
            w,
            people.Edit(
                contact=person.contact,
                revision=info["revision"],
                profile={"label": "甜点师"},
                rules={"emoji": "🌸", "use_timing": True, "quiet_start": "21:30"},
                permissions={"daily": {"effect": "deny"}},
            ),
            now,
        )
        other_info = people.detail(c, other, peer.contact, now)
        assert other_info["profile"]["label"] != "甜点师"
        assert other_info["rules"]["emoji"] == "🌸"
        assert not other_info["effects"]["daily"]["allowed"]
        assert other_info["inherited"]["quiet_start"] == "22:30"
        _save(
            c,
            other,
            now,
            contact=peer.contact,
            change=lambda cfg: setattr(cfg.rules, "quiet_start", "20:00"),
        )
        assert people.detail(c, w, person.contact, now)["rules"]["quiet_start"] == "20:00"
        assert access(c, w, person.contact, now).rules.use_timing
        assert not access(c, w, group.subject, now).rules.use_timing
        _save(
            c,
            w,
            now,
            contact=group.contact,
            change=lambda cfg: setattr(cfg.rules, "air", "natural"),
        )
        assert access(c, other, member.subject, now).rules.air == "natural"
        revision = people.detail(c, other, peer.contact, now)["revision"]
        people.edit(
            c,
            other,
            people.Edit(contact=peer.contact, revision=revision, clear_overrides=True),
            now,
        )
        assert access(c, w, person.contact, now).allows("daily")
        assert not access(c, w, person.contact, now).rules.use_timing
        assert access(c, w, group.contact, now).rules.air == "natural"


def test_switching_profiles_keeps_proactive_delivery_on_the_route(tmp_path):
    """A split or confirmed profile must not gain an invisible role-level switch."""
    with closing(migrate(tmp_path / "split.sqlite")) as c:
        now = clock()
        w = _role(c, A, now, "one")
        _save(
            c,
            w,
            now,
            change=lambda cfg: setattr(cfg, "proactive_delivery", True),
            confirm=True,
        )
        original = _inbox(c, A, now)
        _save(
            c,
            w,
            now,
            contact=original.contact,
            change=lambda cfg: setattr(cfg, "proactive_delivery", False),
        )
        split = bindings.create(c, A, "", ZONE, now + 1)
        assert not platforms.enabled(c, split)
        enable(c, split, "one")
        assert settings(c, split)[0]["delivery"]
        same = _inbox(c, A, now + 2)
        assert not access(c, split, same.contact, now + 2).settings["delivery"]
        c.execute("UPDATE binding_head SET state='review' WHERE world_id=?", (split,))
        bindings.activate(c, split, 1, A, now + 3)
        assert settings(c, split)[0]["delivery"]
        other = _inbox(c, A, now + 4, user="34")
        assert access(c, split, other.contact, now + 4).settings["delivery"]
        assert not access(c, split, same.contact, now + 4).settings["delivery"]


def test_learning_pause_keeps_evidence_and_withdrawal_respects_other_instances(tmp_path):
    """Withdrawing evidence must not erase manual entries or another instance's data."""
    with closing(migrate(tmp_path / "learn.sqlite")) as c:
        now = clock()
        w = _role(c, A, now, "one", "two")
        for adapter in ("one", "two"):
            target = _inbox(c, replace(A, adapter=adapter), now)
            for term in ("手动", "学习"):
                ident = learning.save(
                    c,
                    w,
                    learning.Phrase(
                        audience=target.audience,
                        kind="expression",
                        term=term,
                        meaning="道谢",
                        state="pending",
                        confidence=0.8,
                    ),
                    now,
                )
                if term == "学习":
                    c.execute(
                        "INSERT INTO evidence_link VALUES(?,?,?,?,?)",
                        (w, ident, target.subject, uid(), now),
                    )
        _save(c, w, now, endpoint="one", change=lambda cfg: cfg.features.remove("learning"))
        assert value(c, "SELECT count(*) FROM phrase") == 4
        _save(c, w, now, endpoint="one", change=lambda cfg: cfg.denied.append("learn"))
        assert value(c, "SELECT count(*) FROM phrase WHERE term='手动'") == 2
        assert (
            value(
                c,
                """SELECT d.adapter FROM phrase p JOIN audience_endpoint d
            USING(world_id,audience_id) WHERE p.term='学习'""",
            )
            == "two"
        )


def test_old_policy_routes_conflicts_contact_overrides_and_delayed_binding(tmp_path):
    """Migrate only verified destinations, resolving conflicts without changing opt-ins."""
    legacy = tmp_path / "before"
    legacy.mkdir()
    for script in sorted(MIGRATIONS.glob("*.sql"))[:36]:
        copyfile(script, legacy / script.name)
    db = tmp_path / "test.sqlite"
    now = clock()
    with closing(migrate(db, legacy)) as c:
        w = _role(c, A, now, "one")
        other = _role(c, B, now, "one")
        unbound = _role(c, replace(B, persona_key="pending"), now)
        first = _inbox(c, A, now, user="42")
        second = _inbox(c, B, now + 30, user="43")
        for ident, tone, delivery in (
            (w, "轻快", False),
            (other, "自然", True),
            (unbound, "安静", False),
        ):
            cfg = WorldConfig(proactive_delivery=delivery, delivery_override=delivery)
            cfg.rules.persona_style = tone
            c.execute(
                "UPDATE world_settings SET settings=?,delivery=? WHERE world_id=?",
                (pack(cfg.model_dump()), delivery, ident),
            )
        c.execute(
            "UPDATE contact SET overrides=? WHERE world_id=? AND id=?",
            (pack({"emoji": "☕"}), w, first.contact),
        )
    with closing(migrate(db)) as c:
        assert settings(c, w, adapter="one")[1].rules.persona_style == "自然"
        a = access(c, w, first.contact, now + 31)
        assert a.rules.persona_style == "轻快" and a.rules.emoji == "☕"
        assert not a.settings["delivery"]
        assert access(c, other, second.contact, now + 31).settings["delivery"]
        assert not platforms.enabled(c, unbound)
        assert value(c, "SELECT count(*) FROM policy_pending") == 1
        choices = [{"id": "two", "configured": True}]
        target = next(
            r for r in platforms.snapshot(c, choices)["roles"] if r["world"] == unbound
        )
        target["enabled"] = ["two"]
        platforms.save(
            c, [platforms.RoleSelection.model_validate(target)], choices, now + 33
        )
        assert settings(c, unbound, adapter="two")[1].rules.persona_style == "安静"
        assert not value(c, "SELECT count(*) FROM policy_pending")
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
