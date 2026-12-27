"""Regression checks for shared delivery settings and legacy login profiles."""

from contextlib import closing
from dataclasses import replace
from shutil import copyfile

import pytest
from active_roles import enable

from yunqi.domain.core import Conflict, Incoming, Problem, Target, clock, digest, pack, uid
from yunqi.domain.policy import access
from yunqi.domain.scopes import platform_key
from yunqi.services import bindings, people, platforms, receipts
from yunqi.services import output_settings as output
from yunqi.storage.database import MIGRATIONS, audit, migrate, value

A = Target("host", "aiocqhttp", "one", "111", "first", "小栖")
OTHER = replace(A, persona_key="second", persona_name="小森")
LOGIN = replace(A, bot_account="222")
B = replace(A, adapter="two")
TZ = "Asia/Shanghai"


def role(c, target, now, *adapters):
    """Register a synthetic persona, optionally with one or more enabled platforms."""
    profile = bindings.profile_target(
        target.host_key, target.persona_key, target.persona_name
    )
    w = bindings.create(c, profile, "", TZ, now)
    if adapters:
        enable(c, w, *adapters)
    return w


def receive(c, target, now, group="", user="42"):
    """Ingest a message at an address deliberately shared by two personas."""
    suffix = "GroupMessage:" + group if group else "FriendMessage:" + user
    message = Incoming(
        target, target.adapter + ":" + suffix, user, "好友", group, "", uid(), now, "你好"
    )
    assert bindings.discover(c, message, TZ)
    item = people.ingest(c, message)
    assert item
    return item


def edit(c, now, values=None, *, w="", ident="", adapter="", channel="all"):
    """Read through the same revision and inheritance checks as the editor."""
    scope = output.Selection(
        level="contact" if ident else "adapter" if adapter else "global",
        endpoint=adapter,
        contact=ident,
        channel=channel,
    )
    before, _ = output.inspect(c, w, 1, scope, now)
    if values is None:
        return before
    change = output.Change(
        **scope.model_dump(), revision=before.version, overrides=values, confirm=True
    )
    output.save(c, w, 1, change, now)
    return output.inspect(c, w, 1, scope, now)[0]


def test_adapter_without_chats_then_shared_personas_and_separate_logins(tmp_path):
    """Platform and session profiles survive a persona switch, without crossing logins."""
    now = clock()
    with closing(migrate(tmp_path / "output.sqlite")) as c:
        edit(c, now, {"limit": 6})
        edit(c, now, {"limit": 2, "voice": True}, adapter=A.adapter)
        edit(c, now, {"chance": 0}, adapter=A.adapter, channel="private")
        assert value(c, "SELECT count(*) FROM contact") == 0
        w = role(c, A, now, A.adapter, B.adapter)
        w2 = role(c, OTHER, now, A.adapter)
        one = receive(c, A, now)
        two = receive(c, OTHER, now)
        login = receive(c, LOGIN, now)
        other = receive(c, B, now)
        first = edit(c, now, w=w, ident=one.contact)
        shared = edit(c, now, {"limit": 7, "voice": False}, w=w2, ident=two.contact)
        assert shared.key == first.key
        with pytest.raises(Conflict):
            output.save(
                c,
                w,
                1,
                output.Change(
                    level="contact",
                    contact=one.contact,
                    revision=first.version,
                    overrides={"limit": 9},
                ),
                now,
            )
        for target, item, limit, voice, probability in (
            (A, one, 7, False, 0),
            (OTHER, two, 7, False, 0),
            (LOGIN, login, 2, True, 0),
            (B, other, 6, False, 15),
        ):
            ctx = access(c, item.world, item.contact, now)
            profile = output.resolve(c, "private", w=item.world, target=target, ctx=ctx)
            opts = profile.options
            assert (opts.limit, opts.voice, opts.chance) == (limit, voice, probability)
        assert edit(c, now, {}, w=w, ident=one.contact).options.limit == 2
        assert edit(c, now, {}, adapter=A.adapter).options.limit == 6
        assert edit(c, now, w=w2, ident=two.contact).options.voice is False


def test_migration_prefers_platform_and_preserves_login_conflicts_and_orphans(tmp_path):
    """Retain competing login settings on existing chats and migrate unbound roles once."""
    now = clock()
    legacy = tmp_path / "v36"
    legacy.mkdir()
    for file in sorted(MIGRATIONS.glob("*.sql"))[:36]:
        copyfile(file, legacy / file.name)
    database = tmp_path / "legacy.sqlite"
    with closing(migrate(database, legacy)) as c:
        w = role(c, A, now, A.adapter, B.adapter)
        pending = role(c, OTHER, now)
        first = receive(c, A, now)
        second = receive(c, LOGIN, now + 1)
        c.executemany(
            "INSERT INTO delivery_settings VALUES(?,?,?,?,1,?)",
            [
                ("world:" + w, "all", w, None, pack({"limit": 8, "gap": 0})),
                ("world:" + pending, "all", pending, None, pack({"limit": 9})),
                (
                    "adapter:" + digest(*A.identity[:4]),
                    "all",
                    None,
                    None,
                    pack({"limit": 3}),
                ),
                (
                    "adapter:" + digest(*LOGIN.identity[:4]),
                    "all",
                    None,
                    None,
                    pack({"limit": 4}),
                ),
                (
                    "contact:" + w + ":" + first.contact,
                    "private",
                    w,
                    first.contact,
                    pack({"chance": 0}),
                ),
                (platform_key(B.adapter), "all", None, None, pack({"limit": 5})),
            ],
        )
    with closing(migrate(database)) as c:
        a = edit(c, now, w=w, ident=first.contact, channel="private")
        assert (a.options.limit, a.options.chance, a.options.gap) == (3, 0, 0)
        assert edit(c, now, w=w, ident=second.contact).options.limit == 4
        b = edit(c, now, adapter=B.adapter)
        assert (b.options.limit, b.options.gap) == (5, 0)
        assert (
            value(c, "SELECT count(*) FROM delivery_settings WHERE world_id IS NOT NULL")
            == 1
        )
        platforms.save(
            c,
            [
                platforms.RoleSelection(
                    world=pending, epoch=1, revision=0, enabled=["later"]
                )
            ],
            [
                {
                    "id": "later",
                    "platform": "aiocqhttp",
                    "account": "",
                    "online": False,
                    "configured": True,
                }
            ],
            now,
        )

        assert edit(c, now, adapter="later").options.limit == 9
        assert edit(c, now, adapter=B.adapter).version == b.version
        edit(c, now, {}, adapter="later")
        output.migrate(c)
        assert not edit(c, now, adapter="later").overrides


def test_group_and_member_profiles_statistics_and_erasure_are_scoped(tmp_path):
    """A member reset must keep its parent group and other users' settings intact."""
    now = clock()
    with closing(migrate(tmp_path / "group.sqlite")) as c:
        w = role(c, A, now, A.adapter)
        w2 = role(c, OTHER, now, A.adapter)
        first = receive(c, A, now, "9")
        same = receive(c, OTHER, now, "9")
        another = receive(c, OTHER, now, "9", "43")
        login = receive(c, LOGIN, now, "9")
        edit(c, now, {"limit": 3}, w=w, ident=first.contact)
        edit(c, now, {"limit": 1}, w=w, ident=first.member)
        assert edit(c, now, w=w2, ident=same.member).options.limit == 1
        assert edit(c, now, w=w2, ident=another.member).options.limit == 3
        assert edit(c, now, w=w, ident=login.member).options.limit == 4
        for item in (first, same, another, login):
            ctx = access(c, item.world, item.member, now)
            receipts.decide(c, uid(), ctx, "group", "", 1, "voice", now, 0, "off")
            profile = edit(c, now, w=item.world, ident=item.member)
            audit(
                c,
                item.world,
                "admin",
                "delivery.audition",
                receipts.audition_subject(profile.layers, "group"),
            )
        audit(c, w, "admin", "delivery.audition")
        assert receipts.statistics(c, "", "", "all", now)["auditions"] == 5
        assert (
            receipts.statistics(c, "", "", "all", now, adapter=A.adapter)["auditions"] == 4
        )
        assert (
            receipts.statistics(c, "", "", "all", now, adapter=B.adapter)["auditions"] == 0
        )
        assert (
            receipts.statistics(c, w, first.contact, "group", now, group=True)["auditions"]
            == 3
        )
        assert receipts.statistics(c, w, first.member, "all", now)["auditions"] == 2
        assert receipts.statistics(c, w, first.member, "air", now)["auditions"] == 0
        assert receipts.statistics(c, "", "", "all", now, adapter=A.adapter)["turns"] == 4
        assert receipts.statistics(c, "", "", "all", now, adapter=B.adapter)["turns"] == 0
        assert (
            receipts.statistics(c, w, first.contact, "group", now, group=True)["turns"] == 3
        )
        assert receipts.statistics(c, w, first.member, "group", now)["turns"] == 2
        row = access(c, w, first.member, now).contact
        people.erase(c, w, first.member, row["revision"], now)
        assert edit(c, now, w=w2, ident=same.member).options.limit == 3


def test_narrower_parent_limits_never_block_delivery_or_replace_saved_bounds(tmp_path):
    """Keep valid child overrides through later changes to an inherited upper bound."""
    now = clock()
    with closing(migrate(tmp_path / "ranges.sqlite")) as c:
        w = role(c, A, now, A.adapter)
        first = receive(c, A, now)
        target = {"w": w, "ident": first.contact}
        edit(c, now, {"low": 1.1, "voice_min": 40}, **target)
        edit(c, now, {"high": 0.8, "voice_max": 30}, adapter=A.adapter)
        bounded = edit(c, now, **target)
        bounded.options.validate_range()
        assert (bounded.options.low, bounded.options.voice_min) == (0.8, 30)
        edit(c, now, {**bounded.overrides, "limit": 2}, **target)
        with pytest.raises(Problem):
            edit(c, now, {**bounded.overrides, "voice_min": 45}, **target)
        edit(c, now, {}, adapter=A.adapter)
        restored = edit(c, now, **target)
        assert (restored.options.low, restored.options.voice_min) == (1.1, 40)
        assert restored.options.limit == 2
