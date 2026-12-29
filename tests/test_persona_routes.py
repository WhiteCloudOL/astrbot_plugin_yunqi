"""Regression checks for persona ownership, verified endpoints and directory intake."""

import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from active_roles import create_active, enable

from yunqi.adapters.directory import Directory
from yunqi.domain import layers
from yunqi.domain.core import (
    Conflict,
    Incoming,
    Problem,
    Target,
    clock,
    digest,
    pack,
    uid,
    unpack,
)
from yunqi.domain.decisions import intensity
from yunqi.domain.policy import access, address, relation, settings
from yunqi.domain.settings import Address, Profile, Relation
from yunqi.host.identity import HostIdentity, Persona, login
from yunqi.jobs import leases
from yunqi.services import bindings, outreach, people, preferences, primary
from yunqi.services.prompts import Prompts
from yunqi.storage import portable
from yunqi.storage.database import Database, migrate, restore_file, value
from yunqi.web import views

QQ = Target("synthetic", "aiocqhttp", "default", "990001", "row:sample", "default")
TZ = "Asia/Shanghai"
USER = "100001"
UMO = f"default:FriendMessage:{USER}"


@pytest.fixture
def role(tmp_path: Path):
    """Start with a host persona before the first platform message arrives."""
    persona = SimpleNamespace(key=QQ.persona_key, name=QQ.persona_name, reliable=True)
    host = SimpleNamespace(
        inventoried=True, source=QQ.host_key, personas={persona.name: persona}
    )
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        now = clock()
        assert bindings.provision(c, host, TZ, now) == 1
        assert bindings.provision(c, host, TZ, now) == 0
        (item,) = bindings.catalog(c)
        assert not item["sessions"]
        enable(c, item["id"], QQ.adapter, "secondary", "other", "old")
        yield c, item["id"], now


def receive(c, target: Target, at: int):
    """Deliver an ordinary private event from the same external user identifier."""
    umo = f"{target.adapter}:FriendMessage:{USER}"
    event = Incoming(target, umo, USER, "Visitor", "", "", uid(), at, "Hello")
    assert bindings.discover(c, event, TZ)
    scope = people.ingest(c, event)
    assert scope
    return scope


def test_primary_admin_is_scoped_and_manual_choices_survive_host_changes(role):
    """Host privileges must not migrate to an unrelated login with an identical user ID."""
    c, w, now = role
    private = receive(c, QQ, now)
    other = receive(c, replace(QQ, adapter="other", bot_account="990123"), now)
    group_event = Incoming(
        QQ, "default:GroupMessage:292", USER, "Member", "292", "Group", uid(), now
    )
    bindings.discover(c, group_event, TZ)
    group = people.ingest(c, group_event)
    inherited = [(w, private.epoch, private.umo, USER)]
    primary.sync(c, w, inherited, now)
    current = access(c, w, private.contact, now)
    assert (
        current.primary
        and current.allows("relay_send")
        and current.initiative_weight == 135
    )
    assert not access(c, w, other.contact, now).primary
    assert not access(c, w, group.subject, now).primary
    listed = primary.roster(c, w, primary.Query(q="Member"))
    assert listed["summary"]["total"] == 1 and listed["items"][0]["admin_contexts"] == 1
    assert listed["items"][0]["id"] == private.contact
    primary.change(
        c, w, primary.Change(revision=1, mode="exclude", contact=private.contact)
    )
    assert not access(c, w, private.contact, now).allows("relay_send")
    primary.change(c, w, primary.Change(revision=2, mode="add", contact=group.subject))
    primary.change(c, w, primary.Change(revision=3, settings=primary.Options(weight=170)))
    primary.sync(c, w, [], now)
    assert access(c, w, group.subject, now).initiative_weight == 170
    assert not access(c, w, group.contact, now).primary
    people.consent(c, w, private.contact, "relay_receive", False, now)
    assert not access(c, w, private.contact, now).allows("relay_receive")
    assert not access(c, w, other.contact, now).allows("relay_receive")
    with pytest.raises(Conflict):
        primary.change(
            c, w, primary.Change(revision=1, mode="inherit", contact=private.contact)
        )


def test_primary_initial_intimacy_is_scoped_and_not_reapplied(role):
    """A real host admin starts at 50%; subsequent scopes use the current setting."""
    c, w, now = role
    incoming = Incoming(QQ, UMO, USER, "Visitor", "", "", uid(), now, host_admin=True)
    bindings.discover(c, incoming, TZ)
    private = people.ingest(c, incoming)
    record = people.detail(c, w, private.subject, now)["relation"]
    assert (record["score"], record["stage"]) == (50, "friend")
    assert intensity(c, access(c, w, private.subject, now)).score == 50
    primary.change(
        c, w, primary.Change(revision=1, settings=primary.Options(starting_intimacy=75))
    )
    assert (
        primary.roster(c, w, primary.Query())["summary"]["settings"]["starting_intimacy"]
        == 75
    )
    people.ingest(c, replace(incoming, fingerprint=uid(), at=now + 1, host_admin=False))
    people.ingest(c, replace(incoming, fingerprint=uid(), at=now + 2))
    assert people.detail(c, w, private.subject, now)["relation"] == record

    group = Incoming(
        QQ,
        "default:GroupMessage:292",
        USER,
        "Member",
        "292",
        "Group",
        uid(),
        now,
        host_admin=False,
    )
    bindings.discover(c, group, TZ)
    member = people.ingest(c, group)
    assert people.detail(c, w, member.subject, now)["relation"]["score"] == 0
    primary.sync(c, w, [(w, member.epoch, member.umo, USER)], now)
    group_record = people.detail(c, w, member.subject, now)["relation"]
    assert (group_record["score"], group_record["stage"]) == (75, "close")
    assert people.detail(c, w, private.subject, now)["relation"] == record
    assert people.detail(c, w, member.contact, now)["relation"] is None
    assert (
        value(c, "SELECT count(*) FROM relation_evidence WHERE kind='primary_start'") == 2
    )


def test_primary_manual_assignment_preserves_existing_relationships(role):
    """Manual selection affects the chosen login's eligible fresh scopes only."""
    c, w, now = role
    private = receive(c, QQ, now)
    other = receive(c, replace(QQ, adapter="other", bot_account="990123"), now)
    ctx = access(c, w, private.subject, now)
    people.update_relation(
        c, ctx.contact, Relation(familiarity=17, trust=17, shared=17, locked=True), now
    )
    previous = relation(c, ctx.contact)
    group = Incoming(
        QQ,
        "default:GroupMessage:291",
        USER,
        "Member",
        "291",
        "Group",
        uid(),
        now,
        host_admin=False,
    )
    bindings.discover(c, group, TZ)
    fresh = people.ingest(c, group)
    learned_event = replace(
        group, umo="default:GroupMessage:292", group="292", fingerprint=uid()
    )
    bindings.discover(c, learned_event, TZ)
    learned = people.ingest(c, learned_event)
    assert people.evidence(c, w, learned.subject, "conversation", "conversation", now)
    learned_record = people.detail(c, w, learned.subject, now)["relation"]
    primary.change(
        c, w, primary.Change(revision=1, settings=primary.Options(starting_intimacy=0))
    )
    primary.change(c, w, primary.Change(revision=2, mode="add", contact=private.subject))
    first = people.detail(c, w, fresh.subject, now)["relation"]
    assert (first["score"], first["revision"], first["stage"]) == (0, 1, "new")
    primary.change(
        c, w, primary.Change(revision=3, settings=primary.Options(starting_intimacy=80))
    )
    group = replace(group, umo="default:GroupMessage:293", group="293", fingerprint=uid())
    bindings.discover(c, group, TZ)
    member = people.ingest(c, group)
    assert (
        people.detail(c, w, member.subject, now)["relation"]["score"],
        people.detail(c, w, member.subject, now)["relation"]["stage"],
    ) == (80, "close")
    assert relation(c, ctx.contact) == previous
    assert people.detail(c, w, other.subject, now)["relation"]["score"] == 0
    primary.change(c, w, primary.Change(revision=4, mode="exclude", contact=member.subject))
    primary.change(
        c, w, primary.Change(revision=5, settings=primary.Options(starting_intimacy=0))
    )
    primary.change(c, w, primary.Change(revision=6, mode="add", contact=member.subject))
    assert people.detail(c, w, member.subject, now)["relation"]["score"] == 80
    assert people.detail(c, w, fresh.subject, now)["relation"] == first
    assert people.detail(c, w, learned.subject, now)["relation"] == learned_record
    assert (
        value(c, "SELECT count(*) FROM relation_evidence WHERE kind='primary_start'") == 2
    )


def test_lock_pins_a_verified_name_and_yields_to_reference_refusal(role):
    """A locked contact name must not follow a nickname change or override a refusal."""
    c, w, now = role
    scope = receive(c, QQ, now)
    item = people.detail(c, w, scope.subject, now)
    people.edit(
        c,
        w,
        people.Edit(
            contact=scope.subject,
            revision=item["revision"],
            profile=Profile(address_lock=True),
            address=Address(mode="custom", preferred="小满"),
        ),
        now,
    )
    assert address(c, access(c, w, scope.subject, now))["locked"]
    receive(c, QQ, now + 1)
    assert address(c, access(c, w, scope.subject, now))["name"] == "小满"
    people.consent(c, w, scope.subject, "reference", False, now + 2)
    assert not address(c, access(c, w, scope.subject, now + 2))["name"]


def test_same_persona_shares_role_but_not_platform_identity(role):
    """A shared persona must not cause cross-platform contact or route reuse."""
    c, world, now = role
    other = replace(QQ, platform="telegram", adapter="secondary", bot_account="990003")
    first, second = receive(c, QQ, now), receive(c, other, now + 1)
    assert first.world == second.world == world
    assert first.person != second.person and first.contact != second.contact
    for scope, target in ((first, QQ), (second, other)):
        assert bindings.audience_target(c, world, scope.audience, scope.epoch) == target
        assert access(c, world, scope.contact, now).contact["account_id"] == USER
        (item,) = people.list_people(c, world, adapter=target.adapter)["items"]
        assert item["id"] == scope.contact
    (item,) = bindings.catalog(c)
    assert item["sessions"] == 2 and len(item["channels"]) == 2


def test_login_switch_does_not_reassign_a_known_contact(role):
    """A reused adapter and UMO require a fresh arrival under the new login."""
    c, world, now = role
    initial = receive(c, QQ, now)
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (world,))
    job = outreach.arrange(
        c,
        world,
        outreach.Plan(contact=initial.contact, topic="散步", start=now + 60, end=now + 600),
        now,
    )
    new_login = replace(QQ, bot_account="990002")
    assert people.attach(c, [(new_login, UMO, "", USER, now + 1)], TZ) == 0
    assert bindings.audience_target(c, world, initial.audience) == QQ
    current = receive(c, new_login, now + 2)
    assert current.world == world
    assert current.person != initial.person and current.audience != initial.audience
    assert bindings.audience_target(c, world, current.audience) == new_login
    assert (
        value(c, "SELECT audience_id FROM route WHERE world_id=? AND umo=?", (world, UMO))
        == current.audience
    )
    assert value(c, "SELECT state FROM job WHERE id=?", (job,)) == "cancelled"
    assert receive(c, QQ, now + 3).contact == initial.contact
    assert (world, job) not in leases.due(c, now + 90)


def test_scope_split_detaches_only_its_old_routes(role):
    """A stopped profile stays stopped, and a split login has just one active owner."""
    c, world, now = role
    extra = replace(QQ, adapter="secondary", bot_account="990002")
    original, other = receive(c, QQ, now), receive(c, extra, now + 1)
    c.execute("UPDATE binding_head SET state='paused' WHERE world_id=?", (world,))
    with pytest.raises(Conflict):
        bindings.create(c, QQ, "", TZ, now + 2)
    c.execute("UPDATE binding_head SET state='active' WHERE world_id=?", (world,))
    independent = bindings.create(c, QQ, "", TZ, now + 3)
    enable(c, independent, QQ.adapter)
    with pytest.raises(Conflict):
        bindings.audience_target(c, world, original.audience)
    assert bindings.audience_target(c, world, other.audience) == extra
    assert receive(c, QQ, now + 4).world == independent


def test_directory_reaches_current_conversation_after_archived_page():
    """Repeated refreshes must reach active sessions behind many archived rows."""
    adapter = SimpleNamespace(
        meta=lambda: SimpleNamespace(name=QQ.platform), self_id=QQ.bot_account
    )
    lookups = []

    async def page(*, page, page_size, include_history, **filters):
        assert include_history is False
        rows = [
            SimpleNamespace(user_id=UMO, platform_id=QQ.adapter, cid=cid, updated_at=1)
            for cid in (["old"] * page_size if page == 1 else ["current"])
        ]
        return rows, page_size + 1

    async def current(umo):
        lookups.append(umo)
        return "current"

    async def aliases(*, umos):
        return [SimpleNamespace(umo=umo, creator_sender_id=USER) for umo in umos]

    async def resolve(**kwargs):
        return QQ.persona_name, {"name": QQ.persona_name}, None

    identity = HostIdentity(
        SimpleNamespace(
            conversations=SimpleNamespace(
                get_filtered_conversations=page, get_curr_conversation_id=current
            ),
            get_db=lambda: SimpleNamespace(get_umo_aliases=aliases),
            get_config=lambda umo: {},
            get_platform_inst=lambda instance: adapter,
            persona_manager=SimpleNamespace(resolve_selected_persona=resolve),
        )
    )
    identity.source, identity.inventoried = QQ.host_key, True
    identity.accounts = {QQ.adapter: (adapter, QQ.bot_account)}
    identity.personas = {
        QQ.persona_name: Persona(QQ.persona_key, QQ.persona_name, "", True)
    }
    assert not asyncio.run(identity.recent())
    assert asyncio.run(identity.recent()) == [(QQ, UMO, "", USER, 1)]
    assert lookups == [UMO, UMO]
    assert not asyncio.run(identity.recent())
    adapter.self_id = "990002"
    identity.accounts[QQ.adapter] = (adapter, adapter.self_id)
    assert not asyncio.run(identity.recent())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", ["role", "same", "replacement", "source", "recreated", "denied"]
)
async def test_late_selection_cannot_reopen_a_previous_route(change):
    """A slow host lookup must not overwrite a newer persona or survive an account change."""
    pending, release = asyncio.Event(), asyncio.Event()
    alternate = replace(QQ, persona_name="second", persona_key="row:second")
    if change == "same":
        alternate = QQ
    config = {}
    adapter = SimpleNamespace(
        meta=lambda: SimpleNamespace(name=QQ.platform, id=QQ.adapter),
        self_id=QQ.bot_account,
    )

    async def resolve(**kwargs):
        if pending.is_set():
            return alternate.persona_name, {"name": alternate.persona_name}, None
        pending.set()
        await release.wait()
        return QQ.persona_name, {"name": QQ.persona_name}, None

    identity = HostIdentity(
        SimpleNamespace(
            persona_manager=SimpleNamespace(resolve_selected_persona=resolve),
            get_config=lambda _: config,
            get_platform_inst=lambda _: adapter,
        )
    )
    identity.source, identity.inventoried = QQ.host_key, True
    identity.accounts = {QQ.adapter: (adapter, QQ.bot_account)}
    identity.personas = {
        t.persona_name: Persona(t.persona_key, t.persona_name, "", True)
        for t in (QQ, alternate)
    }
    args = QQ.adapter, QQ.bot_account, UMO, ""
    old = asyncio.create_task(identity.selected(*args))
    await asyncio.wait_for(pending.wait(), 3)
    if change in ("role", "same"):
        assert await identity.selected(*args) == alternate
    elif change == "replacement":
        adapter = SimpleNamespace(**vars(adapter))
        identity.accounts[QQ.adapter] = adapter, QQ.bot_account
    elif change == "source":
        identity.source = "other-host"
    elif change == "recreated":
        identity.personas = {
            QQ.persona_name: Persona("row:different", QQ.persona_name, "", True)
        }
    else:
        config["platform_settings"] = {"id_blacklist": [UMO]}
    release.set()
    assert await old == (QQ if change == "same" else None)
    if change in ("role", "same"):
        assert identity.selections[UMO] == (alternate, "")
    else:
        assert UMO not in identity.selections


@pytest.mark.asyncio
async def test_onebot_active_connections_override_a_stale_cached_login():
    """An unaddressed proactive send requires one real login, even on a running adapter."""
    clients = {QQ.bot_account: object()}
    adapter = SimpleNamespace(
        meta=lambda: SimpleNamespace(name=QQ.platform, id=QQ.adapter),
        bot=SimpleNamespace(_wsr_api_clients=clients),
        send_by_session=lambda *args: None,
    )

    async def selected(**kwargs):
        return QQ.persona_name, {"name": QQ.persona_name}, None

    identity = HostIdentity(
        SimpleNamespace(
            get_platform_inst=lambda _: adapter,
            get_config=lambda _: {},
            persona_manager=SimpleNamespace(resolve_selected_persona=selected),
        )
    )
    identity.source, identity.inventoried = QQ.host_key, True
    identity.accounts = {QQ.adapter: (adapter, QQ.bot_account)}
    identity.personas = {
        QQ.persona_name: Persona(QQ.persona_key, QQ.persona_name, "", True)
    }
    assert await identity.can_send(QQ, UMO, "")
    clients["990002"] = object()
    assert not await identity.can_send(QQ, UMO, "")
    del clients[QQ.bot_account]
    assert not identity.current(QQ)
    assert login(adapter) == "990002"
    clients.clear()
    assert not identity.current(QQ)


def test_first_directory_sync_is_not_an_incoming_message(role):
    """Metadata may seed a directory but must not invent activity or consent."""
    c, world, now = role
    recent = [
        (QQ, UMO, "", USER, now - 10),
        (QQ, "default:GroupMessage:501001", "501001", "", now - 5),
    ]
    assert people.attach(c, recent, TZ) == 2
    assert people.attach(c, recent, TZ) == 0
    items = people.list_people(c, world)["items"]
    assert {item["kind"] for item in items} == {"private", "group"}
    assert value(c, "SELECT count(*) FROM inbox_seen") == 0
    assert value(c, "SELECT count(*) FROM consent") == 0
    assert value(c, "SELECT max(last_in) FROM contact") == 0
    private = next(item for item in items if item["kind"] == "private")
    current = receive(c, QQ, now)
    assert current.contact == private["id"] and current.previous == 0
    assert value(c, "SELECT count(*) FROM inbox_seen") == 1
    assert value(c, "SELECT max(last_in) FROM contact") == now


def test_directory_does_not_duplicate_an_isolated_group(role):
    """An ordinary group session can replace member-isolated origins for the same login."""
    c, world, now = role
    group = "501001"
    message = Incoming(
        QQ,
        f"default:GroupMessage:{USER}_{group}",
        USER,
        "访客",
        group,
        "手作社",
        uid(),
        now,
    )
    initial = people.ingest(c, message)
    ordinary = f"default:GroupMessage:{group}"
    assert people.attach(c, [(QQ, ordinary, group, "", now)], TZ) == 0
    same = people.ingest(c, replace(message, umo=ordinary, fingerprint=uid()))
    assert same.contact == initial.contact and same.subject == initial.subject
    assert bindings.has_route(c, initial) and bindings.has_route(c, same)
    assert not bindings.has_route(c, replace(same, epoch=same.epoch + 1))
    assert not bindings.has_route(c, replace(same, umo="default:GroupMessage:unknown"))
    assert value(c, "SELECT count(*) FROM audience WHERE world_id=?", (world,)) == 1


def test_replaced_persona_inventory_is_not_a_generation_source():
    """Never use a previous host prompt while the inventory is stale or ambiguous."""
    manager = SimpleNamespace(personas_v3=None)
    identity = HostIdentity(SimpleNamespace(persona_manager=manager))
    identity.source, identity.inventoried = QQ.host_key, True
    persona = Persona(QQ.persona_key, QQ.persona_name, "偏爱安静地读书", True)
    identity.personas = {persona.name: persona}
    assert identity.persona(QQ) == persona.prompt
    manager.personas_v3 = []
    assert not identity.persona(QQ)
    manager.personas_v3 = None
    identity.personas[persona.name] = replace(persona, reliable=False)
    assert not identity.persona(QQ)


@pytest.mark.asyncio
async def test_pending_member_profile_cannot_revert_a_live_card(tmp_path):
    """A stale OneBot response must not overwrite the next read or the stored group card."""
    db = Database(tmp_path)
    await db.open()
    now = clock()
    group = "501001"
    first = Incoming(
        QQ, f"default:GroupMessage:{group}", USER, "旧名片", group, "读书会", uid(), now
    )
    changed = replace(first, name="新名片", at=now + 1, fingerprint=uid())
    pending, release = asyncio.Event(), asyncio.Event()

    async def call(action, **kwargs):
        if action == "get_login_info":
            return {"user_id": QQ.bot_account}
        if action == "get_group_info":
            return {"group_id": group, "group_name": first.group_name}
        assert action == "get_group_member_info"
        card = changed.name
        if not pending.is_set():
            pending.set()
            await release.wait()
            card = first.name
        return {"group_id": group, "user_id": USER, "card": card}

    async def selected(*args):
        return QQ

    async def no_image(*args):
        return {}

    adapter = SimpleNamespace(get_client=lambda: SimpleNamespace(call_action=call))
    directory = Directory(
        SimpleNamespace(
            enabled=True,
            db=db,
            context=SimpleNamespace(get_platform_inst=lambda _: adapter),
            identity=SimpleNamespace(current=lambda t: t == QQ, selected=selected),
        )
    )
    directory._avatar = no_image
    try:
        world = await db.write(lambda c: create_active(c, QQ, "", TZ, now))
        scope = await db.write(lambda c: people.ingest(c, first))
        read = asyncio.create_task(directory.read(world, scope.epoch, scope.subject))
        await asyncio.wait_for(pending.wait(), 3)
        latest = await db.write(lambda c: people.ingest(c, changed))
        ctx = await db.read(lambda c: access(c, world, latest.subject, changed.at))
        directory.observe(latest, changed, ctx)
        release.set()
        await read
        profile = await directory.read(world, scope.epoch, scope.subject)
        assert profile["card"] == changed.name
        assert (
            await db.read(
                lambda c: value(c, "SELECT name FROM contact WHERE id=?", (latest.subject,))
            )
            == changed.name
        )
    finally:
        release.set()
        await directory.close()
        await db.close()


def test_late_group_arrival_cannot_revert_newer_names_or_admin_state(role):
    """Host resolution may complete out of order for two messages from one member."""
    c, world, now = role
    newest = Incoming(
        QQ,
        "default:GroupMessage:501001",
        USER,
        "新名片",
        "501001",
        "新群名",
        uid(),
        now,
        host_admin=False,
    )
    current = people.ingest(c, newest)
    old = replace(
        newest,
        name="旧名片",
        group_name="旧群名",
        at=now - 2,
        fingerprint=uid(),
        host_admin=True,
    )
    assert people.ingest(c, old)
    ctx = access(c, world, current.subject, now)
    assert (ctx.contact["name"], ctx.audience["name"]) == ("新名片", "新群名")
    assert value(c, "SELECT local_name FROM membership") == "新名片"
    assert not ctx.primary


def test_stop_resume_preserves_separate_denials(role):
    """Restoring basic profile handling must not silently re-enable denied features."""
    c, world, now = role
    person = receive(c, QQ, now)
    people.consent(c, world, person.subject, "memory", False, now)
    people.consent(c, world, person.subject, "reference", False, now, expires=now + 120)
    people.consent(c, world, person.subject, "all", False, now + 1)
    people.consent(c, world, person.subject, "all", True, now + 2)
    people.consent(c, world, person.subject, "record", True, now + 2)
    ctx = access(c, world, person.subject, now + 3)
    assert ctx.allows("record") and not ctx.allows("memory") and not ctx.allows("reference")
    assert access(c, world, person.subject, now + 120).allows("reference")


def test_legacy_webchat_job_never_reaches_the_queue(role):
    """A retained old endpoint cannot be displayed, authorized or leased on upgrade."""
    c, world, now = role
    qq = receive(c, QQ, now)
    legacy = receive(c, replace(QQ, adapter="old"), now + 1)
    c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (world,))
    plan = outreach.Plan(
        contact=legacy.contact, topic="Check in", start=now + 300, end=now + 7500
    )
    job = outreach.arrange(c, world, plan, now + 2, source="self")
    assert (world, job) in leases.due(c, now + 360)
    # Seed the saved endpoint directly, since intake no longer accepts this adapter.
    c.execute(
        """UPDATE audience_endpoint SET platform='webchat', adapter='webchat', bot_account='webchat',
           umo='webchat:FriendMessage:webchat!user!example' WHERE world_id=? AND audience_id=?""",
        (world, legacy.audience),
    )
    with pytest.raises(Problem):
        access(c, world, legacy.contact, now + 3)
    assert not leases.due(c, now + 360)
    snapshot = views.today(c, world, now + 3)
    assert [item["id"] for item in snapshot["contacts"]] == [qq.contact]
    assert snapshot["pending"] == 0 and snapshot["next"] is None
    assert value(c, "SELECT count(*) FROM contact") == 2
    assert value(c, "SELECT count(*) FROM job") == 1


def test_profile_portable_move_before_first_chat(role, tmp_path: Path):
    """A verified persona can receive a package, never a message or prior grants."""
    c, world, now = role
    _, cfg = settings(c, world)
    cfg.features = ["memory"]
    cfg.rules.contacts = {"observe": True, "private": False}
    cfg.rules.air = "active"
    cfg.rules.voice = True
    c.execute("UPDATE world_settings SET settings=?", (pack(cfg.model_dump()),))
    source = portable.snapshot(c, world, 1, 1)
    token = uid()
    (portable.files(tmp_path) / f"{token}.zip").write_bytes(
        portable.build(tmp_path, source)
    )
    package = portable.read(tmp_path, token)
    portable.pause_source(c, world, 1, source["stamp"])
    assert not people.attach(c, [(QQ, UMO, "", USER, now + 1)], TZ)
    assert bindings.discover_scope(c, QQ, "", TZ, now + 1)["state"] == "paused"

    host = HostIdentity(SimpleNamespace(persona_manager=SimpleNamespace(personas_v3=None)))
    host.inventoried = True
    host.source = "destination"
    host.personas = {"new": Persona("stable:new", "new", "", True)}
    (option,) = host.options()
    profile = host.choice(option["id"])
    assert option["profile"] and not host.current(profile) and not host.targets()
    asyncio.run(host.require_selected(profile, ""))
    with pytest.raises(Problem):
        asyncio.run(host.require_selected(profile, "123"))
    assert not asyncio.run(host.can_send(profile, "persona:FriendMessage:1", ""))
    real = replace(QQ, host_key=host.source, persona_key="stable:new", persona_name="new")
    with closing(migrate(tmp_path / "other.sqlite")) as dest:
        assert bindings.provision(dest, host, TZ, now) == 1
        enable(dest, bindings.catalog(dest)[0]["id"], real.adapter)
        assert people.attach(dest, [(real, UMO, "", USER, now)], TZ) == 1
        check = portable.check_target(dest, package, profile, "", "")
        assert check["placeholder"] and not check["occupied"]
        result = portable.apply(dest, package, profile, "", check["stamp"], Prompts(), now)
        assert result["id"] == world
        assert bindings.provision(dest, host, TZ, now) == 0
        (item,) = bindings.catalog(dest)
        assert item["id"] == world and item["state"] == "paused" and not item["sessions"]
        saved, imported = settings(dest, world)
        assert not layers.SEPARATE.intersection(unpack(saved["settings"]))
        assert not saved["delivery"] and not imported.features
        assert imported.rules.contacts == {"private": False}
        assert imported.rules.air == "off" and not imported.rules.voice
        bindings.activate(dest, world, 1, profile, now)
        assert settings(dest, world)[1].features == settings(dest, "")[1].features
        assert (
            value(dest, "SELECT namespace FROM config_version WHERE world_id=?", (world,))
            == "staging_audit"
        )
        enable(dest, world, real.adapter)
        actual = receive(dest, real, now + 2)
        assert actual.world == world
        assert bindings.audience_target(dest, world, actual.audience) == real
    host.personas = {}
    with pytest.raises(Problem):
        host.choice(profile.key)


def test_transfer_rechecks_empty_role_and_retires_source(role):
    """A new arrival invalidates a preview. Rolling back reinstates the original owner."""
    c, world, now = role
    seen = bindings.profile_target(QQ.host_key, "row:seen", "seen")
    empty = bindings.profile_target(QQ.host_key, "row:empty", "empty")
    host = SimpleNamespace(
        inventoried=True,
        source=QQ.host_key,
        personas={
            t.persona_name: Persona(t.persona_key, t.persona_name, "", True)
            for t in (QQ, seen, empty)
        },
    )
    assert bindings.provision(c, host, TZ, now) == 2
    preview = bindings.preview(c, world, seen, 1, "")
    assert preview["placeholder"]
    enable(c, preview["placeholder"], QQ.adapter)
    receive(
        c,
        replace(QQ, persona_key=seen.persona_key, persona_name=seen.persona_name),
        now + 1,
    )
    with pytest.raises(Conflict):
        bindings.stage(c, world, seen, 1, "", [], preview["stamp"], now + 2)
    preview = bindings.preview(c, world, empty, 1, "")
    new = bindings.stage(c, world, empty, 1, "", [], preview["stamp"], now + 3)
    assert not settings(c, new)[1].features
    assert not layers.SEPARATE.intersection(unpack(settings(c, new)[0]["settings"]))
    assert not bindings.provision(c, host, TZ, now + 4)
    assert not bindings.discover_scope(c, replace(QQ, adapter="new"), "", TZ, now + 4)
    bindings.rename(
        c,
        bindings.binding(c, new, editable=False),
        replace(empty, persona_name="changed"),
        now + 5,
    )
    assert bindings.restore(c, new, 2, now + 6) == world
    bindings.activate(
        c,
        world,
        2,
        bindings.profile_target(QQ.host_key, QQ.persona_key, QQ.persona_name),
        now + 7,
    )
    assert receive(c, QQ, now + 8).world == world


def test_local_restore_keeps_installation_and_role_denials(tmp_path: Path):
    """A backup cannot turn on a disabled integration or restore granted contact actions."""
    now = clock()
    path = tmp_path / "yunqi.sqlite"
    (tmp_path / "backups").mkdir()
    profile = bindings.profile_target(QQ.host_key, QQ.persona_key, QQ.persona_name)
    with closing(migrate(path)) as c:
        world = bindings.create(c, profile, "", TZ, now)
        _, cfg = settings(c, world)
        cfg.features = ["memory", "learning"]
        cfg.rules.contacts = {"observe": True, "private": True}
        cfg.rules.air = "active"
        cfg.study.review = "model"
        cfg.denied = ["draw"]
        c.execute(
            "UPDATE world_settings SET settings=?,delivery=1", (pack(cfg.model_dump()),)
        )
        assert preferences.initialize(c, {}, "", now)[1].yunjian_enabled
        enable(c, world, QQ.adapter)
        user = receive(c, QQ, now)
        primary.change(
            c, world, primary.Change(revision=1, contact=user.subject, mode="add")
        )
        with closing(sqlite3.connect(tmp_path / "backups" / "test.sqlite")) as backup:
            c.backup(backup)
        primary.change(
            c, world, primary.Change(revision=2, contact=user.subject, mode="exclude")
        )
        primary.change(
            c,
            world,
            primary.Change(
                revision=3, settings=primary.Options(inherit_admin=False, relay=False)
            ),
        )
        controls = {"role_defaults": {"features": []}, "deny": ["memory"]}
        c.execute("UPDATE control SET permits=?", (pack(controls),))
        cfg.features = []
        cfg.rules.contacts = {"private": False}
        cfg.rules.air = "off"
        cfg.study.jargon = False
        cfg.study.review = "manual"
        cfg.denied = ["publish"]
        c.execute(
            "UPDATE world_settings SET settings=?,pause_until=?,follow_rename=0",
            (pack(cfg.model_dump()), now + 120),
        )
        c.execute("UPDATE contact SET mute_until=?", (now + 600,))
        body = pack(preferences.Preferences(yunjian_enabled=False).model_dump())
        c.execute(
            "INSERT INTO install_preferences VALUES(2,1,?,?,?)",
            (body, digest(1, body), now + 1),
        )
    restore_file(tmp_path, "test.sqlite")
    with closing(migrate(path)) as c:
        assert unpack(value(c, "SELECT permits FROM control")) == controls
        assert not preferences.initialize(c, {}, "", now + 2)[1].yunjian_enabled
        assert not value(c, "SELECT count(*) FROM route")
        assert value(c, "SELECT mode FROM primary_identity") == "exclude"
        protected = primary.roster(c, world, primary.Query())["summary"]["settings"]
        assert not protected["inherit_admin"] and not protected["relay"]
        assert bindings.binding(c, world, editable=False)["state"] == "review"
        bindings.activate(c, world, 1, profile, now + 3)
        saved, cfg = settings(c, world)
        assert not saved["delivery"] and not cfg.features
        assert not layers.SEPARATE.intersection(unpack(saved["settings"]))
        assert saved["pause_until"] == now + 120 and not saved["follow_rename"]
        assert value(c, "SELECT mute_until FROM contact") == now + 600
        assert not cfg.study.jargon and cfg.study.review == "manual"
        assert cfg.rules.contacts == {"observe": False, "private": False}
        assert cfg.rules.air == "off" and set(cfg.denied) == {"draw", "publish"}
        assert receive(c, QQ, now + 4).world == world
