"""Synthetic snapshots for private, opt-in relationship migration."""

import sqlite3
from contextlib import closing

import pytest

from yunqi.domain.core import Incoming, Problem, Target, clock, pack, uid
from yunqi.domain.settings import Address
from yunqi.services import bindings, people
from yunqi.services import profile_import as profiles
from yunqi.storage.database import migrate, value

TARGET = Target("host", "aiocqhttp", "one", "9911", "stable", "Fern")
START = "2020-01-01T00:00:00+00:00"


@pytest.fixture
def example(tmp_path):
    """Use only schema-level evidence and synthetic, user-authored test labels."""
    source = tmp_path / profiles.SOURCE
    runtime = source / "companion-7" / "installations" / "main" / "runtime"
    (runtime / "configuration").mkdir(parents=True)
    actor = {"installation_id": "a", "kind": "human", "subject_id": "person"}
    login = {
        "installation_id": "a",
        "bot_id": "client",
        "platform": "one",
        "account_id": "9911",
    }
    scope = {**login, "conversation_id": "chat", "session_id": "101"}
    principal = {**login, "host_id": "host", "native_account_id": "101"}
    with closing(sqlite3.connect(runtime / "companion-v2.sqlite3")) as c:
        c.executescript("""
        CREATE TABLE identity_bindings(host_id,platform,account_id,native_account_id,installation_id,bot_id,payload_json);
        CREATE TABLE conversation_routes(record_json);
        CREATE TABLE persona_binding_events(binding_id,revision,record_json);
        """)
        c.execute(
            "INSERT INTO identity_bindings VALUES ('host','one','9911','101','a','client',?)",
            (
                pack(
                    {
                        "subject": actor,
                        "principal": principal,
                        "state": "active",
                        "valid_from": START,
                    }
                ),
            ),
        )
        c.execute(
            "INSERT INTO conversation_routes VALUES(?)",
            (
                pack(
                    {
                        "user": actor,
                        "scope": {**scope, "kind": "private", "native_scope_id": "101"},
                    }
                ),
            ),
        )
        c.execute(
            "INSERT INTO persona_binding_events VALUES('key',1,?)",
            (
                pack(
                    {
                        "role": {
                            "installation_id": "a",
                            "kind": "bot",
                            "subject_id": "role",
                        },
                        "selector": {
                            **scope,
                            "kind": "session",
                            "conversation_kind": "private",
                        },
                        "effective_from": START,
                        "revoked": False,
                    }
                ),
            ),
        )
        c.commit()
    config = runtime / "configuration" / "companion-v2.sqlite3"
    with closing(sqlite3.connect(config)) as c:
        c.executescript("""
        CREATE TABLE configuration_targets(target_key,target_json);
        CREATE TABLE configuration_values(target_key,field_id,value_json);
        """)
        role = {
            "installation_id": "a",
            "bot_id": "client",
            "role_id": "role",
            "layer": "role",
        }
        c.executemany(
            "INSERT INTO configuration_targets VALUES(?,?)",
            [
                ("role", pack(role)),
                (
                    "private",
                    pack({**role, "layer": "relationship", "subject_id": "person"}),
                ),
            ],
        )
        c.executemany(
            "INSERT INTO configuration_values VALUES(?,?,?)",
            [
                ("role", "role.profile.name", pack("Fern（冬）")),
                ("private", "relationship.profile.default_nickname", pack("Guest")),
                ("private", "relationship.profile.role_relation", pack("Teammate")),
                ("private", "relationship.profile.user_occupation", pack("Excluded")),
            ],
        )
        c.commit()
    with closing(migrate(tmp_path / "working.sqlite")) as c:
        item = Incoming(
            TARGET, "one:FriendMessage:101", "101", "Name", "", "", uid(), clock()
        )
        bindings.create(c, TARGET, "", "Asia/Shanghai", item.at)
        scope = people.ingest(c, item)
        yield c, scope, source, config


def test_private_profile_import_is_sparse_and_repeatable(example):
    """Self-chosen addresses win, and a relationship label never fabricates trust."""
    c, s, source, config = example
    original = config.read_bytes()
    owner = profiles.recipient(c, s.world, s.epoch, s.contact)
    offer = profiles.read(source, owner)
    assert set(offer.fields) == {"address", "relation"} and not offer.manual
    assert "Teammate" not in pack(offer.view())
    t = people.detail(c, s.world, s.contact, clock())
    people._address(
        c,
        {"world_id": s.world, "audience_id": s.audience, "person_id": s.person},
        Address(mode="omit"),
        "self",
    )
    result = profiles.migrate_profiles(c, source, persona_name="Fern", confirm=True)
    assert result["fields"] == {"relation": 1}
    after = people.detail(c, s.world, s.contact, clock())
    assert after["address"]["mode"] == "omit" and after["address_source"] == "self"
    assert after["profile"] == t["profile"]
    assert after["relation"]["template"] == "Teammate" and after["relation"]["score"] == 0
    assert (
        profiles.migrate_profiles(c, source, persona_name="Fern", confirm=True)["updated"]
        == 0
    )
    assert config.read_bytes() == original
    assert value(c, "SELECT count(*) FROM consent") == 0


def test_profile_preview_cannot_override_renamed_role_or_consent(example):
    """An explicit mismatch blocks even a manual choice; permission is re-read at commit."""
    c, s, source, config = example
    owner = profiles.recipient(c, s.world, s.epoch, s.contact)
    offer = profiles.read(source, owner)
    choice = profiles.Selection(
        contact=s.contact,
        revision=owner.revision,
        stamp=offer.stamp,
        fields=["address"],
        confirm=True,
    )
    with closing(sqlite3.connect(config)) as old:
        old.execute(
            "UPDATE configuration_values SET value_json=? WHERE target_key='role'",
            (pack("Other"),),
        )
        old.commit()
    result = profiles.migrate_profiles(
        c, source, persona_name="Fern", confirm=True, contact=s.contact, manual=True
    )
    assert result["updated"] == 0
    people.consent(c, s.world, s.contact, "reference", False, clock())
    with pytest.raises(Problem):
        profiles.apply(c, offer, choice)
    assert value(c, "SELECT count(*) FROM address_preference") == 0
