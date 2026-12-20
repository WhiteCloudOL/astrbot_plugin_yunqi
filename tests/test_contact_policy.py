"""Regression tests for inherited contact settings and non-overridable limits."""

from contextlib import closing
from types import SimpleNamespace

import pytest

from yunqi.domain.core import Incoming, Target, pack, uid
from yunqi.domain.policy import access, allowed_time
from yunqi.runtime import Runtime
from yunqi.services import bindings, initiative, people
from yunqi.storage.database import migrate

BOT = Target("test", "aiocqhttp", "default", "990001", "stable", "Test")
NOW = 1797576000


@pytest.fixture
def role(tmp_path):
    """Create a synthetic role with private and group defaults."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = bindings.create(c, BOT, "", "Asia/Shanghai", NOW)
        contacts = {
            "observe": True,
            "group_open": True,
            "group_reply": True,
            "daily": False,
        }
        config = {"rules": {"air": "natural", "contacts": contacts, "topics": ["Art"]}}
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(config), world)
        )
        yield c, world


def test_group_inheritance_updates_both_observation_and_initiative(role):
    """Temporary opt-outs and inherited grants must affect both entry paths."""
    c, world = role
    scope = people.ingest(
        c, Incoming(BOT, "default:GroupMessage:200", "101", "A", "200", "Art", uid(), NOW)
    )
    group = scope.contact
    info = people.detail(c, world, group, NOW)
    tracked = [{"adapter": BOT.adapter, "group_id": "200"}]
    assert people.watched_groups(c, NOW) == tracked
    assert initiative.willing(c, world, NOW) == [group]
    denied = people.Edit(
        contact=group,
        revision=info["revision"],
        permissions={
            "observe": {"effect": "deny", "expires_at": NOW + 30},
            "group_open": {"effect": "deny"},
        },
    )
    updated = people.edit(c, world, denied, NOW)
    assert not people.watched_groups(c, NOW)
    assert not initiative.willing(c, world, NOW)
    assert not access(c, world, scope.subject, NOW).allows("observe")
    assert people.watched_groups(c, NOW + 30) == tracked
    assert access(c, world, scope.subject, NOW + 30).allows("observe")
    inherit = people.Edit(
        contact=group,
        revision=updated["revision"],
        permissions={"group_open": {"effect": "inherit"}},
    )
    people.edit(c, world, inherit, NOW + 30)
    assert initiative.willing(c, world, NOW + 30) == [group]
    c.execute("UPDATE control SET permits=?", (pack({"deny": ["observe"]}),))
    assert not people.watched_groups(c, NOW + 30)
    assert not access(c, world, group, NOW + 30).allows("observe")


def test_local_opt_in_respects_user_refusal_and_global_pause(role):
    """A local override can replace a default but never consent or a pause."""
    c, world = role
    dm = people.ingest(
        c, Incoming(BOT, "default:FriendMessage:101", "101", "A", "", "", uid(), NOW)
    )
    ident = dm.contact
    people.consent(c, world, ident, "daily", True, NOW)
    assert not access(c, world, ident, NOW).allows("daily")
    info = people.detail(c, world, ident, NOW)
    edit = people.Edit(
        contact=ident,
        revision=info["revision"],
        profile={"label": "Art"},
        permissions={"daily": {"effect": "allow"}},
    )
    saved = people.edit(c, world, edit, NOW)
    assert saved["remark"] == "Art" and saved["effects"]["daily"]["allowed"]
    c.execute("UPDATE control SET paused_until=?", (NOW + 120,))
    assert allowed_time(access(c, world, ident, NOW), NOW) == ("paused", NOW + 120)
    people.consent(c, world, ident, "daily", False, NOW + 1)
    assert not access(c, world, ident, NOW + 121).allows("daily")


def test_group_mode_defaults_attach_existing_group_without_a_wakeup(tmp_path):
    """A newly discovered generation-zero group can admit its next ordinary message."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = bindings.create(c, BOT, "", "Asia/Shanghai", NOW - 60)
        c.execute(
            "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
            (pack({"rules": {"air": "natural"}}), world),
        )
        umo, group = "default:GroupMessage:200", "200"
        assert people.attach(c, [(BOT, umo, group, "", NOW - 30)], "Asia/Shanghai") == 1
        ident, generation = c.execute(
            "SELECT id,generation FROM contact WHERE world_id=? AND person_id IS NULL",
            (world,),
        ).fetchone()
        assert generation == 0
        ctx = access(c, world, ident, NOW)
        assert all(ctx.allows(k) for k in ("observe", "group_reply", "air_model"))
        assert not ctx.allows("group_open")
        assert not c.execute(
            "SELECT count(*) FROM policy WHERE world_id=?", (world,)
        ).fetchone()[0]
        assert people.watched_groups(c, NOW) == [
            {"adapter": BOT.adapter, "group_id": group}
        ]

        inc = Incoming(
            BOT, umo, "101", "A", group, "Art", uid(), NOW, "最近有人开始做陶艺", wake=False
        )
        runtime = SimpleNamespace(_watch={(BOT.adapter, group)}, timezone="Asia/Shanghai")
        scope, ctx, delay = Runtime._record(runtime, c, inc)
        assert (
            scope.generation == 1
            and delay
            and all(ctx.allows(k) for k in ("observe", "group_reply", "air_model"))
        )

        info = people.detail(c, world, ident, NOW)
        people.edit(
            c,
            world,
            people.Edit.model_validate(
                {
                    "contact": ident,
                    "revision": info["revision"],
                    "rules": {"air": "off"},
                    "permissions": {"group_reply": {"effect": "allow"}},
                }
            ),
            NOW,
        )
        ctx = access(c, world, ident, NOW)
        assert (
            ctx.allows("observe")
            and ctx.allows("group_reply")
            and not ctx.allows("air_model")
        )
        info = people.detail(c, world, ident, NOW)
        people.edit(
            c,
            world,
            people.Edit.model_validate(
                {
                    "contact": ident,
                    "revision": info["revision"],
                    "permissions": {"observe": {"effect": "deny"}},
                }
            ),
            NOW,
        )
        assert not people.watched_groups(c, NOW)
        assert not access(c, world, scope.subject, NOW).allows("observe")


def test_profile_learning_respects_field_locks_and_links_member(role):
    """A learned preference cannot override a locked field or another conversation."""
    from yunqi.domain.settings import Profile
    from yunqi.services import profile_learning

    c, world = role
    private = people.ingest(
        c, Incoming(BOT, "default:FriendMessage:101", "101", "A", "", "", uid(), NOW)
    )
    group = people.ingest(
        c,
        Incoming(BOT, "default:GroupMessage:200", "101", "A", "200", "Art", uid(), NOW + 1),
    )
    linked = people.detail(c, world, group.subject, NOW + 1)["linked_profiles"]
    assert any(item["id"] == private.subject for item in linked)
    info = people.detail(c, world, private.subject, NOW + 1)
    people.edit(
        c,
        world,
        people.Edit(
            contact=private.subject,
            revision=info["revision"],
            profile=Profile(interest=["读书"], locked_fields=["interest"]),
        ),
        NOW + 1,
    )
    private = people.ingest(
        c, Incoming(BOT, "default:FriendMessage:101", "101", "A", "", "", uid(), NOW + 2)
    )
    task = profile_learning.prepare(
        c, private, [(private.subject, "我现在喜欢画画，也喜欢简短的回复")], False, NOW + 2
    )
    assert task and "interest" not in task["data"]["fields"]
    result = {
        "changes": [
            {
                "field": "interest",
                "value": ["画画"],
                "confidence": 0.99,
                "refs": ["m1"],
                "operation": "replace",
            },
            {
                "field": "reply_preference",
                "value": "简短的回复",
                "confidence": 0.99,
                "refs": ["m1"],
                "operation": "merge",
            },
        ]
    }
    assert profile_learning.apply(c, private, task, result, NOW + 2) == 1
    profile = people.detail(c, world, private.subject, NOW + 2)["profile"]
    assert profile["interest"] == ["读书"]
    assert profile["reply_preference"] == "简短的回复"
    assert not people.detail(c, world, group.subject, NOW + 2)["profile"][
        "reply_preference"
    ]


def test_drawing_quotas_count_global_and_group_once(role):
    """Different group members share the conversation limit and cannot bypass the installation cap."""
    from yunqi.domain.core import Problem
    from yunqi.domain.settings import DrawingLimits, Rules
    from yunqi.services import drawing_quota, preferences

    c, w = role
    first = people.ingest(
        c, Incoming(BOT, "default:GroupMessage:200", "101", "A", "200", "Art", uid(), NOW)
    )
    second = people.ingest(
        c,
        Incoming(BOT, "default:GroupMessage:200", "102", "B", "200", "Art", uid(), NOW + 1),
    )
    prefs = preferences.Preferences(
        drawing_limits=DrawingLimits(
            total=3, auto=2, requested=3, session_auto=1, session_requested=1
        )
    )
    body = pack(prefs.model_dump())
    from yunqi.domain.core import digest

    c.execute(
        "INSERT INTO install_preferences VALUES(1,?,?,?,?)",
        (preferences.SCHEMA, body, digest(preferences.SCHEMA, body), NOW),
    )
    drawing_quota.reserve(c, "task1", w, first.subject, NOW, auto=False)
    with pytest.raises(Problem, match="当前会话"):
        drawing_quota.reserve(c, "task2", w, second.subject, NOW + 1, auto=False)
    info = people.detail(c, w, first.contact, NOW + 1)
    people.edit(
        c,
        w,
        people.Edit(
            contact=first.contact,
            revision=info["revision"],
            rules=Rules(draw_requested_limit=2),
        ),
        NOW + 1,
    )
    drawing_quota.reserve(c, "task2", w, second.subject, NOW + 1, auto=False)
    drawing_quota.reserve(c, "task3", w, "", NOW + 1, auto=True)
    with pytest.raises(Problem, match="全局每日绘图总量"):
        drawing_quota.reserve(c, "task4", w, "", NOW + 1, auto=True)
    assert drawing_quota.snapshot(c, NOW + 1)["used"] == {
        "auto": 1,
        "requested": 2,
        "total": 3,
    }
