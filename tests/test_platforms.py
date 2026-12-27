"""Adapter selection must not manufacture conversations or reactivate old work."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from shutil import copyfile
from types import SimpleNamespace

import pytest
from active_roles import enable

from yunqi.domain.core import Conflict, Incoming, Problem, Target, clock, uid
from yunqi.jobs import background, leases
from yunqi.services import (
    bindings,
    initiative,
    output_settings,
    outreach,
    people,
    platforms,
)
from yunqi.storage.database import MIGRATIONS, migrate, restore_file, value

TZ = "Asia/Shanghai"
A = Target("host", "aiocqhttp", "one", "111111", "role", "小栖")
B = replace(A, adapter="two", bot_account="222222")
PROFILE = bindings.profile_target(A.host_key, A.persona_key, A.persona_name)
CATALOG = [
    {
        "id": t.adapter,
        "platform": t.platform,
        "account": "",
        "online": False,
        "configured": True,
    }
    for t in (A, B)
]


def message(t, at):
    """Create an incoming message with a distinct origin on each adapter."""
    return Incoming(
        t, f"{t.adapter}:FriendMessage:42", "42", "好友", "", "", uid(), at, "你好"
    )


def choose(w, revision, *adapters):
    """Scope the adapter list to a single synthetic role and version."""
    return platforms.RoleSelection(
        world=w, epoch=1, revision=revision, enabled=list(adapters)
    )


def test_inventory_works_without_sessions_and_saves_are_atomic(tmp_path):
    """An offline instance is selectable and stale edits cannot partially save."""
    source = SimpleNamespace(
        accounts={},
        context=SimpleNamespace(
            platform_manager=SimpleNamespace(
                platforms_config=[
                    {"id": t.adapter, "type": t.platform, "token": "secret"} for t in (A, B)
                ]
                + [{"id": "webchat", "type": "webchat"}],
                platform_insts=[],
            )
        ),
    )
    assert platforms.inventory(source) == CATALOG
    at = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = bindings.create(c, PROFILE, "", TZ, at)
        assert not platforms.enabled(c, w)
        assert people.ingest(c, message(A, at)) is None
        assert people.attach(c, [(A, message(A, at).umo, "", "42", at)], TZ) == 0
        assert value(c, "SELECT count(*) FROM contact") == 0
        assert platforms.save(c, [choose(w, 0, "one")], CATALOG, at) == {w}
        other = bindings.create(
            c, bindings.profile_target("host", "other", "小森"), "", TZ, at
        )
        assert not platforms.enabled(c, other)
        assert people.ingest(c, message(A, at))
        assert not people.ingest(c, message(B, at))
        assert not people.ingest(
            c, message(replace(A, persona_name="小森", persona_key="other"), at)
        )
        with pytest.raises(Conflict):
            platforms.save(c, [choose(other, 0, "two"), choose(w, 0)], CATALOG, at)
        assert not platforms.enabled(c, other)
        with pytest.raises(Conflict):
            platforms.save(c, [choose(w, 1, "unknown")], CATALOG, at)
        assert platforms.enabled(c, w, "one")
        assert platforms.save(
            c, [choose(w, 1, "one", "two"), choose(other, 0, "two")], CATALOG, at
        ) == {w, other}
        assert platforms.snapshot(c, CATALOG)["roles"] == sorted(
            [choose(w, 2, "one", "two").model_dump(), choose(other, 1, "two").model_dump()],
            key=lambda r: r["world"],
        )
        assert {r["id"]: r["enabled_platforms"] for r in bindings.catalog(c)} == {
            w: ["one", "two"],
            other: ["two"],
        }
        assert people.ingest(c, message(B, at))
        assert not people.ingest(c, message(replace(B, adapter="new"), at))


@pytest.mark.parametrize("group", ["", "100"])
def test_split_binding_cannot_schedule_on_another_instance(tmp_path, group):
    """A sibling login must not start automation for an unreachable scope."""
    at = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        home = bindings.create(c, PROFILE, "", TZ, at)
        split = bindings.create(c, A, group, TZ, at)
        scope = {home: "", split: A.adapter}
        assert {
            role["world"]: role["adapter"]
            for role in platforms.snapshot(c, CATALOG)["roles"]
        } == scope
        assert {r["id"]: r["bound_adapter"] for r in bindings.catalog(c)} == scope
        assert bindings.lookup(c, B, group)["world_id"] == home
        assert bindings.lookup(c, A, group)["world_id"] == split
        with pytest.raises(Conflict):
            platforms.save(
                c, [choose(home, 0, B.adapter), choose(split, 0, B.adapter)], CATALOG, at
            )
        assert not value(c, "SELECT count(*) FROM platform_enabled")
        background.tick(c, at)
        assert not value(c, "SELECT count(*) FROM background_task")
        platforms.save(
            c, [choose(home, 0, B.adapter), choose(split, 0, A.adapter)], CATALOG, at
        )
        assert platforms.enabled(c, split, A.adapter)
        assert not platforms.enabled(c, split, B.adapter)
        assert platforms.enabled(c, home, B.adapter)


def test_group_split_stops_only_the_detached_route(tmp_path):
    """Moving a group cannot leave its old role observing it or accepting new work."""
    at = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        home = bindings.create(c, PROFILE, "", TZ, at)
        platforms.save(c, [choose(home, 0, A.adapter)], CATALOG, at)
        c.execute(
            """UPDATE world_settings SET delivery=1, settings=json_set(settings,
              '$.rules.air','natural','$.rules.contacts.observe',json('true'),
              '$.rules.contacts.group_open',json('true')) WHERE world_id=?""",
            (home,),
        )
        inc = replace(message(A, at), umo="one:GroupMessage:100", group="100")
        group = people.ingest(c, inc)
        friend = people.ingest(c, message(A, at))
        assert people.watched_groups(c, at) == [{"adapter": "one", "group_id": "100"}]
        assert group.contact in initiative.willing(c, home, at)
        plan = outreach.Plan(
            contact=group.contact,
            kind="group_open",
            topic="手作",
            start=at + 90,
            end=at + 600,
        )
        old = outreach.arrange(c, home, plan, at)
        private = outreach.arrange(
            c,
            home,
            outreach.Plan(
                contact=friend.contact, topic="散步", start=at + 90, end=at + 600
            ),
            at,
        )
        request = {"audience": group.audience}
        task = background.Task(kind="diary")
        job = background.enqueue(c, home, 1, task, at, request=request)
        split = bindings.create(c, A, inc.group, TZ, at + 1)
        assert not platforms.enabled(c, split)
        assert not people.watched_groups(c, at)
        assert group.contact not in initiative.willing(c, home, at)
        assert value(c, "SELECT state FROM job WHERE id=?", (old,)) == "cancelled"
        assert (
            value(c, "SELECT state FROM background_task WHERE id=?", (job,)) == "cancelled"
        )
        assert (home, private) in leases.due(c, at + 120)
        with pytest.raises(Problem):
            outreach.arrange(c, home, plan, at + 2)
        with pytest.raises(Problem):
            background.enqueue(c, home, 1, task, at + 2, request=request)
        assert people.ingest(c, replace(inc, fingerprint=uid())) is None
        platforms.save(c, [choose(split, 0, A.adapter)], CATALOG, at + 3)
        assert people.ingest(c, replace(inc, fingerprint=uid())).world == split


def test_instance_shutdown_retires_only_its_own_work(tmp_path):
    """Repeated schedules cannot catch up after re-enabling the old instance."""
    at = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = bindings.create(c, PROFILE, "", TZ, at)
        c.execute("UPDATE world_settings SET delivery=1")
        platforms.save(c, [choose(w, 0, "one", "two")], CATALOG, at)
        a = people.ingest(c, message(A, at))
        b = people.ingest(c, message(B, at))
        old = outreach.Plan(
            contact=a.contact,
            kind="ritual",
            topic="晚安",
            start=at + 120,
            end=at + 3600,
            repeat="daily",
        )
        active = outreach.Plan(
            contact=b.contact, topic="到家", start=at + 180, end=at + 3600
        )
        one = outreach.arrange(c, w, old, at)
        two = outreach.arrange(c, w, active, at)
        request = background.enqueue(
            c, w, 1, background.Task(kind="diary"), at, request={"audience": a.audience}
        )
        platforms.save(c, [choose(w, 1, "two")], CATALOG, at + 1)
        assert value(c, "SELECT state FROM job WHERE id=?", (one,)) == "cancelled"
        assert (
            value(c, "SELECT state FROM background_task WHERE id=?", (request,))
            == "cancelled"
        )
        assert (w, two) in leases.due(c, at + 300)
        assert (w, one) not in leases.due(c, at + 300)
        assert people.detail(c, w, a.contact, at + 2)["id"] == a.contact
        assert (
            output_settings.inspect(
                c,
                w,
                1,
                output_settings.Selection(level="contact", contact=a.contact),
                at + 2,
            )[1].contact["id"]
            == a.contact
        )
        with pytest.raises(Problem):
            outreach.arrange(c, w, old, at + 2)
        with pytest.raises(Conflict):
            bindings.audience_target(c, w, a.audience)
        assert bindings.audience_target(c, w, b.audience) == B
        task = background.enqueue(c, w, 1, background.Task(kind="diary"), at, auto=True)
        platforms.save(c, [choose(w, 2)], CATALOG, at + 3)
        assert (
            value(c, "SELECT state FROM background_task WHERE id=?", (task,)) == "cancelled"
        )
        with pytest.raises(Problem):
            background.enqueue(c, w, 1, background.Task(kind="diary"), at + 4, auto=True)
        assert background.enqueue(c, w, 1, background.Task(kind="diary"), at + 4)
        platforms.save(c, [choose(w, 3, "one", "two")], CATALOG, at + 5)
        outreach.rituals(c, at + 90000)
        assert value(c, "SELECT count(*) FROM job WHERE state!='cancelled'") == 0
        assert people.ingest(c, message(A, at + 6)).contact == a.contact


def test_upgrade_requires_real_activity_and_restore_keeps_explicit_disable(tmp_path):
    """Imported session metadata alone is insufficient, even across restore."""
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    for file in sorted(MIGRATIONS.glob("*.sql"))[:35]:
        copyfile(file, legacy / file.name)
    path = tmp_path / "yunqi.sqlite"
    at = clock()
    with closing(migrate(path, legacy)) as c:
        w = bindings.create(c, PROFILE, "", TZ, at)
        enable(c, w, "one", "two")
        assert people.ingest(c, message(A, at))
        assert people.attach(c, [(B, message(B, at).umo, "", "42", at)], TZ) == 1
        assert value(c, "SELECT count(*) FROM route") == 2
    with closing(migrate(path)) as c:
        assert platforms.snapshot(c, CATALOG)["roles"] == [choose(w, 1, "one").model_dump()]
        with closing(sqlite3.connect(tmp_path / "backups" / "prior.sqlite")) as target:
            c.backup(target)
        platforms.save(c, [choose(w, 1)], CATALOG, at + 10)
    with closing(migrate(path)) as c:
        assert not platforms.enabled(c, w)
    restore_file(tmp_path, "prior.sqlite")
    with closing(migrate(path)) as c:
        assert not platforms.enabled(c, w)
        bindings.activate(c, w, 1, PROFILE, at + 11)
        (role,) = platforms.snapshot(c, CATALOG)["roles"]
        assert role["revision"] > 2 and not role["enabled"]
