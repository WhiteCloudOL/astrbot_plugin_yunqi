"""Regression tests for inherited contact settings and non-overridable limits."""

from contextlib import closing
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.domain import layers
from yunqi.domain.core import Incoming, Target, pack, uid
from yunqi.domain.policy import access, allowed_time
from yunqi.domain.scopes import platform_key
from yunqi.runtime import Runtime
from yunqi.services import initiative, people
from yunqi.storage.database import migrate

BOT = Target("test", "aiocqhttp", "default", "990001", "stable", "Test")
NOW = 1797576000


@pytest.fixture
def role(tmp_path):
    """Create a synthetic role with private and group defaults."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = create_active(c, BOT, "", "Asia/Shanghai", NOW)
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


def test_reset_one_equal_category_keeps_others_independent(role):
    """A reset must neither freeze inherited categories nor unpin its siblings."""
    c, world = role
    scope = people.ingest(
        c, Incoming(BOT, "default:FriendMessage:101", "101", "A", "", "", uid(), NOW)
    )
    key = platform_key(BOT.adapter)
    values = {"promise": 2, "care": 2, "daily": 1}
    layers.store(c, key, {"rules": {"per_kind": values}}, BOT.adapter)
    data = people.detail(c, world, scope.contact, NOW)
    assert data["kind_pins"] == []
    for pinned in (["care", "promise"], ["care"]):
        data = people.edit(
            c,
            world,
            people.Edit(
                contact=scope.contact,
                revision=data["revision"],
                rules={"per_kind": values},
                kind_pins=pinned,
            ),
            NOW,
        )
        assert data["kind_pins"] == pinned
    layers.store(
        c, key, {"rules": {"per_kind": {"promise": 4, "care": 4, "daily": 3}}}, BOT.adapter
    )
    data = people.detail(c, world, scope.contact, NOW)
    assert data["effective_rules"]["per_kind"] == {"promise": 4, "care": 2, "daily": 3}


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


def test_space_publication_defaults_to_primary_users_and_respects_group_override(role):
    """A primary member may publish, and explicit group rules still apply."""
    c, world = role
    main = people.ingest(
        c, Incoming(BOT, "default:GroupMessage:g", "owner", "", "g", "", uid(), NOW)
    )
    guest = people.ingest(
        c, Incoming(BOT, "default:GroupMessage:g", "guest", "", "g", "", uid(), NOW)
    )
    c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (world, main.person))
    assert access(c, world, main.subject, NOW).allows("publish")
    assert not access(c, world, guest.subject, NOW).allows("publish")
    assert not access(c, world, main.contact, NOW).allows("publish")
    group = people.detail(c, world, main.contact, NOW)
    group = people.edit(
        c,
        world,
        people.Edit(
            contact=main.contact,
            revision=group["revision"],
            permissions={"publish": {"effect": "allow"}},
        ),
        NOW,
    )
    assert access(c, world, guest.subject, NOW).allows("publish")
    people.edit(
        c,
        world,
        people.Edit(
            contact=main.contact,
            revision=group["revision"],
            permissions={"publish": {"effect": "deny"}},
        ),
        NOW,
    )
    assert not access(c, world, main.subject, NOW).allows("publish")


def test_local_settings_respect_global_pause(role):
    """A local override replaces a default and remains subject to a pause."""
    c, world = role
    dm = people.ingest(
        c, Incoming(BOT, "default:FriendMessage:101", "101", "A", "", "", uid(), NOW)
    )
    ident = dm.contact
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
    people.edit(
        c,
        world,
        people.Edit(
            contact=ident,
            revision=saved["revision"],
            permissions={"daily": {"effect": "deny"}},
        ),
        NOW + 1,
    )
    assert not access(c, world, ident, NOW + 121).allows("daily")


def test_group_mode_defaults_attach_existing_group_without_a_wakeup(tmp_path):
    """A newly discovered generation-zero group can admit its next ordinary message."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = create_active(c, BOT, "", "Asia/Shanghai", NOW - 60)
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


def test_people_sort_and_linked_search_across_pages(role):
    """Actual conversations precede group members even on a paginated result."""
    c, world = role
    dm = people.ingest(
        c, Incoming(BOT, "default:FriendMessage:101", "101", "A", "", "", uid(), NOW)
    )
    members = []
    for i in range(5):
        room = str(500 + i)
        scope = people.ingest(
            c,
            Incoming(
                BOT,
                f"default:GroupMessage:{room}",
                "101",
                "A",
                room,
                f"Room-{i}",
                uid(),
                NOW + i + 1,
            ),
        )
        members.append(scope.member)
    first = people.list_people(c, world, limit=2)
    all_rows = first["items"]
    while first["next"]:
        first = people.list_people(c, world, limit=2, after=first["next"])
        all_rows += first["items"]
    assert len({row["id"] for row in all_rows}) == 11
    assert all(row["kind"] in ("private", "group") for row in all_rows[:6])
    assert all(row["kind"] == "member" for row in all_rows[6:])
    detail = people.detail(c, world, dm.contact, NOW + 10)
    assert len(detail["linked_profiles"]) == 3 and detail["linked_profiles_total"] == 5
    found = people.list_people(c, world, q="Room-0", linked_from=dm.contact)
    assert [item["id"] for item in found["items"]] == [members[0]]


def test_profile_sampler_collects_ordinary_dialogue_and_isolates_subjects(role):
    """Ordinary conversation can trigger learning, with no cross-person cache reuse."""
    from yunqi.services.profile_learning import ProfileSamples

    c, world = role
    sampler = ProfileSamples()
    final = []
    for i, msg in enumerate(
        (
            "平时下班后会做手冲咖啡。",
            "大学学的平面设计。",
            "喜欢玩种田游戏。",
            "答复习惯先看例子。",
        )
    ):
        for user in ("101", "102"):
            incoming = Incoming(
                BOT,
                f"default:FriendMessage:{user}",
                user,
                user,
                "",
                "",
                uid(),
                NOW + i,
                msg,
            )
            scope = people.ingest(c, incoming)
            samples = sampler.collect(scope, incoming)
            if samples:
                final.append((scope.subject, samples))
    assert len(final) == 2
    assert all(
        len(samples) == 4
        and all(item.contact == subject and item.fingerprint for item in samples)
        for subject, samples in final
    )
    sampler.clear(world)
    assert not sampler.windows


def test_profile_only_reuses_unchanged_success_in_same_scope(role):
    """Suppress exact no-change repeats without consuming the next correction."""
    from dataclasses import replace

    from yunqi.services.profile_learning import ProfileSamples, worthwhile

    c, world = role
    sampler = ProfileSamples()
    inc = Incoming(
        BOT, "default:FriendMessage:101", "101", "A", "", "", uid(), NOW, "我最近喜欢喝茶"
    )
    s = people.ingest(c, inc)
    assert all(worthwhile(text) for text in ("我在广州", "我有一只猫", "我有乳糖不耐受"))
    assert not worthwhile("我在吗？")
    assert sampler.collect(s, inc)
    samples = [(s.subject, inc.text)]
    sampler.remember(s, False, samples, NOW, empty=True)
    repeat = replace(inc, at=NOW + 910, fingerprint=uid())
    assert not sampler.collect(s, repeat)
    correction = replace(repeat, at=NOW + 911, fingerprint=uid(), text="我现在改喝咖啡了")
    assert worthwhile("最近改喝无糖乌龙茶，下午尽量不喝咖啡")
    assert not worthwhile("他最近改喝咖啡了")
    assert sampler.collect(s, correction)[-1].text == correction.text
    assert not sampler.unchanged(replace(s, policy=s.policy + 1), False, samples, NOW + 912)
    assert not sampler.unchanged(replace(s, audience="other"), False, samples, NOW + 912)
    assert not sampler.unchanged(s, False, samples, NOW + 86400)
    sampler.remember(s, False, samples, NOW + 912, empty=False)
    assert not sampler.unchanged(s, False, samples, NOW + 913)
    sampler.remember(s, False, samples, NOW + 914, empty=True)
    sampler.clear(world)
    assert not sampler.unchanged(s, False, samples, NOW + 915)


def test_profile_waits_for_content_in_both_group_paths(role):
    """Reaction-only bursts must not consume the next useful learning interval."""
    from yunqi.services.profile_learning import ProfileSamples, prepare

    c, _ = role
    c.execute("UPDATE world_settings SET delivery=1")
    sampler = ProfileSamples()
    samples = []
    for i, text in enumerate(("哈哈哈哈", "嘿嘿嘿嘿", "！！！！", "收到！！", "嗯嗯嗯嗯")):
        user = str(100 + i % 2)
        inc = Incoming(
            BOT, "default:GroupMessage:g", user, user, "g", "茶室", uid(), NOW + i, text
        )
        s = people.ingest(c, inc)
        samples.append((s.subject, text))
        assert not sampler.collect(s, inc, group=True)
    assert not prepare(c, s, samples, True, NOW + 5)
    inc = Incoming(
        BOT,
        "default:GroupMessage:g",
        user,
        user,
        "g",
        "茶室",
        uid(),
        NOW + 6,
        "我们每周都来交换手绘卡片吧",
    )
    assert sampler.collect(s, inc, group=True)[-1].text == inc.text
    assert prepare(c, s, [*samples, (s.subject, inc.text)], True, NOW + 6)
    sampler.expire(NOW + 2000)
    assert not sampler.windows
