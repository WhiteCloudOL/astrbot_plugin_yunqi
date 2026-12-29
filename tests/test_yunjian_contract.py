"""Keep invalid or withdrawn partner records out of chat and one-off follow-ups."""

import asyncio
import threading
from types import SimpleNamespace

import pytest
import pytest_asyncio
from active_roles import create_active
from astrbot.api.message_components import Plain

from yunqi.adapters.yunjian import METHODS, Ticket, Yunjian
from yunqi.domain.core import Incoming, Problem, Target, clock, uid
from yunqi.services import people, preferences
from yunqi.storage.database import Database, value


class Partner:
    """Return contract-v1 responses without a live AstrBot or a second plugin."""

    def capabilities(self, **kwargs):
        return {
            "contract_version": 1,
            "time_unit": "unix_seconds",
            "source": ["user_id", "source_session_id"],
            "filters": ["query", "plan_status", "include_participation"],
            "plan_status": ["pending"],
            "methods": list(METHODS),
            "purposes": ["recall", "followup"],
            "offline_recheck": True,
            "followup": {
                "max_refs": 1,
                "max_sends": 1,
                "audience": "private",
                "phases": ["generate", "send"],
            },
            "limits": {
                "page": 20,
                "refs": 20,
                "confirmation_seconds": 300,
                "followup_seconds": 604800,
                "reference_seconds": 3600,
            },
        }

    async def query_memories(self, event, **kwargs):
        return {"status": "ok", "binding": "page", "items": self.items}

    async def resolve_refs(self, event, **kwargs):
        # The public API intentionally returns only items on a successful resolution.
        return {"items": self.fresh}

    async def bind_followup(self, event, **kwargs):
        return self.consent

    async def resolve_followup(self, handle, *, phase, **kwargs):
        if phase == "send":
            return self.permit
        return self.response

    async def cancel_followup(self, handle, **kwargs):
        self.revoked.append(handle)

    poll_invalidations = cancel_followup


@pytest_asyncio.fixture
async def link(tmp_path):
    db = Database(tmp_path)
    await db.open()
    try:
        now = clock()
        prefs = preferences.Store(db, None)
        await prefs.open()
        partner = Partner()
        partner.umo = "test:FriendMessage:one"
        partner.revoked = []
        entry = SimpleNamespace(activated=True, star_cls=partner)
        owner = SimpleNamespace(
            context=SimpleNamespace(get_registered_star=lambda _: entry)
        )
        partner.recalled = set()
        adapter = Yunjian(
            owner, db, lambda: prefs.current.yunjian_enabled, recalled=partner.recalled
        )
        assert adapter.probe()["status"] == "connected"

        def seed(c):
            target = Target("demo", "local", "test", "bot", "stable", "云")
            world = create_active(c, target, "", "Asia/Shanghai", now)
            c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (world,))
            return people.ingest(
                c, Incoming(target, partner.umo, "one", "甲", "", "", uid(), now)
            )

        scope = await db.write(seed)
        event = SimpleNamespace(
            unified_msg_origin=partner.umo,
            get_sender_id=lambda: "one",
            get_group_id=lambda: "",
            message_obj=SimpleNamespace(message_id="1"),
        )
        yield adapter, partner, scope, event
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_invalid_followup_never_becomes_generation_input_or_a_send_permit(link):
    adapter, partner, s, _ = link
    valid = {"text": "周末去看展", "plan_status": "pending", "event_at": clock() + 0.25}
    job = {
        "world_id": s.world,
        "contact_id": s.contact,
        "epoch": s.epoch,
        "umo": s.umo,
        "starts_at": clock(),
    }
    invalid = [
        None,
        [],
        {**valid, "plan_status": "cancelled"},
        {**valid, "private": "多余字段"},
        *({**valid, "text": t} for t in ("　 \t\n", "\u200b", "x" * 2001, "未\x00完成")),
        *(
            {**valid, "event_at": t}
            for t in (-1, True, 10**400, 253402300800, float("nan"), float("inf"))
        ),
    ]
    for item in [*invalid, valid]:
        job["id"] = jid = uid()
        adapter._tickets[jid] = Ticket(
            s.world, s.contact, s.epoch, jid, clock() + 600, s.umo
        )
        if item is valid:
            # A premature send does not consume a still-current capability.
            partner.permit = {"status": "unavailable"}
            assert await adapter.resolve(job, "send") is None
        partner.permit = {"status": "ok", "send": True, "audience": s.umo}
        if item is valid:
            assert await adapter.resolve(job, "send") is None
        partner.response = {"status": "ok", "item": item}
        generated = await adapter.resolve(job, "generate")
        if item is valid:
            assert generated == valid == await adapter.resolve(job, "generate")
            assert await adapter.resolve(job, "send") == {"send": True}
        else:
            assert generated is None and jid in partner.revoked
        assert await adapter.resolve(job, "send") is None


@pytest.mark.asyncio
async def test_recheck_does_not_bind_malformed_rows_or_an_expired_confirmation(link):
    adapter, partner, s, event = link
    now = clock()
    item = {
        "id": 1,
        "revision": 1,
        "ref": {"id": 1, "revision": 1, "binding": "page"},
        "text": "周末去看展",
        "event_at": now,
        "user_id": "one",
        "source_session_id": s.umo,
        "subject": "self",
        "group_id": "",
        "participation": {"is_owner": True},
        "plan_status": "pending",
    }
    partner.items = [item]
    partner.fresh = [None, {**item, "text": "\u200b"}, {**item, "event_at": 10**400}, item]
    assert [r["text"] for r in await adapter.recall(event, s, "看展")] == ["周末去看展"]
    options = {
        "purpose": "followup",
        "specified": True,
        "start": now + 300,
        "end": now + 900,
    }
    partner.fresh = [None]
    assert "已有变化" in await adapter.lookup(event, s, "看展", **options)
    partner.fresh = [item]
    code = "同意跟进 abcdef1234"
    event.get_messages = lambda: [Plain(code)]
    partner.consent = {
        "status": "consent_required",
        "prompt": "确认 " + code,
        "confirmation": code,
        "expires_at": float("nan"),
    }
    with pytest.raises(Problem):
        await adapter.lookup(event, s, "看展", **options)
    assert not adapter.accepts(event)
    prompt = {**partner.consent, "expires_at": now + 120}
    partner.consent = prompt
    assert code in await adapter.lookup(event, s, "看展", **options)
    event.message_obj.message_id = "2"
    partner.consent = {"status": "ok", "handle": "ticket", "expires_at": now - 1}
    with pytest.raises(Problem):
        await adapter.confirm(event, s)
    query = "SELECT count(*) FROM job WHERE origin='yunjian'"
    assert not await adapter.db.read(lambda c: value(c, query))

    event.message_obj.message_id = "3"
    partner.consent = prompt
    assert code in await adapter.lookup(event, s, "看展", **options)
    event.message_obj.message_id = "4"
    partner.consent = {"status": "ok", "handle": "issued", "expires_at": options["end"]}
    assert "已登记" in await adapter.confirm(event, s)
    assert await adapter.db.read(lambda c: value(c, query)) == 1
    assert not adapter.accepts(event)

    async def pages(event, *, cursor, **kwargs):
        if cursor is None:
            return {
                "status": "ok",
                "binding": "page",
                "items": [None],
                "next_cursor": "next",
            }
        return {"status": "ok", "binding": "page", "items": [item]}

    # A page of invalid candidates must not be silently skipped in favor of
    # the next plan, which could name a different occurrence of the same event.
    partner.consent = prompt
    partner.query_memories = pages
    assert "已有变化" in await adapter.lookup(event, s, "看展", **options)
    assert not adapter.accepts(event)


@pytest.mark.asyncio
async def test_malformed_optional_status_disables_only_pending_search(link):
    adapter, partner, _, _ = link
    caps = partner.capabilities()
    partner.capabilities = lambda **kwargs: {**caps, "plan_status": None}
    status = adapter.probe()
    assert status["status"] == "connected"
    assert not status["pending"]


@pytest.mark.asyncio
async def test_unavailable_origin_does_not_erase_a_valid_private_match(link):
    """A stale group membership only excludes that source, never an unrelated fact."""
    adapter, partner, s, event = link
    now = clock()
    target = Target("demo", "local", "test", "bot", "stable", "云")
    group = Incoming(
        target, "test:GroupMessage:books", "one", "甲", "books", "读书会", uid(), now
    )

    def hide_member(c):
        g = people.ingest(c, group)
        c.execute(
            "UPDATE contact SET hidden=1 WHERE world_id=? AND id=?", (g.world, g.subject)
        )

    await adapter.db.write(hide_member)
    partner.items = partner.fresh = [
        {
            "id": i,
            "revision": 1,
            "ref": {"id": i, "revision": 1, "binding": "page"},
            "text": text,
            "event_at": now,
            "user_id": group.user,
            "source_session_id": origin,
            "subject": "self",
            "group_id": gid,
        }
        for i, text, origin, gid in (
            (1, "群里借过画册", group.umo, group.group),
            (2, "我喜欢收集画册", s.umo, ""),
        )
    ]
    assert [r["text"] for r in await adapter.recall(event, s, "画册")] == ["我喜欢收集画册"]
    await adapter.db.write(
        lambda c: c.execute("DELETE FROM platform_enabled WHERE world_id=?", (s.world,))
    )
    partner.items = partner.fresh = partner.items[1:]
    assert not await adapter.recall(event, s, "画册")


@pytest_asyncio.fixture
async def followup(link):
    adapter, partner, s, event = link
    now = clock()
    item = {
        "id": 42,
        "revision": 1,
        "ref": {"id": 42, "revision": 1, "binding": "page"},
        "text": "周六参加手作课",
        "event_at": now,
        "user_id": "one",
        "source_session_id": s.umo,
        "subject": "self",
        "group_id": "",
        "participation": {"is_owner": True},
        "plan_status": "pending",
    }
    partner.items = partner.fresh = [item]
    code = "同意跟进 0123456789"
    event.get_messages = lambda: [Plain(code)]
    partner.consent = {
        "status": "consent_required",
        "prompt": "确认 " + code,
        "confirmation": code,
        "expires_at": now + 120,
    }
    options = {
        "purpose": "followup",
        "specified": True,
        "start": now + 300,
        "end": now + 900,
    }
    assert code in await adapter.lookup(
        event, s, "手作课", **options, fingerprint="request"
    )
    event.message_obj.message_id = "2"
    partner.consent = {"status": "ok", "handle": "fresh", "expires_at": now + 900}
    return link


@pytest.mark.asyncio
async def test_member_isolated_group_recall_uses_the_verified_route(link):
    """Each member has their own UMO, even though they share a local group profile."""
    adapter, partner, private, event = link
    caps = partner.capabilities()
    caps["source"].append("group_id")
    partner.capabilities = lambda **kwargs: caps
    target = Target("demo", "local", "test", "bot", "stable", "云")
    now = clock()

    def seed(c):
        for user in ("two", "one"):
            group = people.ingest(
                c,
                Incoming(
                    target,
                    f"test:GroupMessage:{user}_books",
                    user,
                    user,
                    "books",
                    "读书会",
                    uid(),
                    now,
                ),
            )
        return group

    group = await adapter.db.write(seed)
    entry = {
        "id": 1,
        "revision": 1,
        "ref": {"id": 1, "revision": 1, "binding": "page"},
        "text": "我参加过读书会",
        "event_at": now,
        "user_id": "one",
        "source_session_id": group.umo,
        "subject": "self",
        "group_id": group.group,
    }
    partner.items = partner.fresh = [entry]
    group_event = SimpleNamespace(
        unified_msg_origin=group.umo,
        get_sender_id=lambda: "one",
        get_group_id=lambda: group.group,
    )
    assert await adapter.recall(group_event, group, "读书会", automatic=True)

    def deny(c):
        people.consent(c, group.world, group.subject, "memory", False, now)
        return people.ingest(
            c, Incoming(target, private.umo, "one", "甲", "", "", uid(), now)
        )

    private = await adapter.db.write(deny)
    assert not await adapter.recall(event, private, "读书会", automatic=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("withdraw", ["request", "confirmation"])
async def test_recalled_followup_revokes_only_the_matching_grant(followup, withdraw):
    """OneBot can retract either the request or consent after the partner has issued a handle."""
    adapter, partner, s, event = followup
    await adapter.confirm(event, s, fingerprint="confirmation")
    job = {
        "id": await adapter.db.read(lambda c: value(c, "SELECT id FROM job")),
        "world_id": s.world,
        "contact_id": s.contact,
        "epoch": s.epoch,
        "umo": s.umo,
        "starts_at": clock(),
    }
    partner.response = {
        "status": "ok",
        "item": {"text": "手作课", "plan_status": "pending", "event_at": clock()},
    }
    partner.permit = {"status": "ok", "send": True, "audience": s.umo}
    partner.recalled.add("unrelated")
    assert await adapter.resolve(job, "generate")
    partner.recalled.add(withdraw)
    assert await adapter.resolve(job, "send") is None
    await adapter.maintain()
    assert partner.revoked == ["fresh"]
    assert await adapter.db.read(lambda c: value(c, "SELECT state FROM job")) == "reconfirm"


@pytest.mark.asyncio
async def test_withdrawn_request_invalidates_unused_code(followup):
    adapter, partner, s, event = followup
    partner.recalled.add("request")
    assert not adapter.accepts(event)
    with pytest.raises(Problem):
        await adapter.confirm(event, s, fingerprint="confirmation")
    assert not await adapter.db.read(lambda c: value(c, "SELECT count(*) FROM job"))


@pytest.mark.asyncio
async def test_partner_cancelling_its_ack_does_not_abort_local_unload(followup):
    """An unavailable partner must not break shutdown or restore of the local plugin."""
    adapter, partner, scope, event = followup
    assert "已登记" in await adapter.confirm(event, scope)

    async def disconnected(handle, **kwargs):
        partner.revoked.append(handle)
        raise asyncio.CancelledError

    partner.cancel_followup = disconnected
    await adapter.revoke()
    assert partner.revoked == ["fresh"]
    assert not adapter._tickets


@pytest.mark.asyncio
async def test_revoke_while_redeeming_confirmation(followup):
    """A late partner response cannot issue a new job after a local withdrawal."""
    adapter, partner, s, event = followup

    async def redeem(event, **kwargs):
        assert not adapter.accepts(event)
        await adapter.revoke(s.world, s.contact)
        return partner.consent

    partner.bind_followup = redeem
    with pytest.raises(Problem):
        await adapter.confirm(event, s)
    assert partner.revoked == ["fresh"]
    assert not await adapter.db.read(lambda c: value(c, "SELECT count(*) FROM job"))


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["maintain", "revoke", "cancel"])
async def test_followup_registration_during_a_queued_write(followup, action):
    """Do not lose a valid ticket or leave an active job when a commit is interrupted."""
    adapter, partner, s, event = followup
    entered, issued = asyncio.Event(), asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()

    def hold(c):
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(5)

    async def redeem(event, **kwargs):
        issued.set()
        return partner.consent

    partner.bind_followup = redeem
    writer = asyncio.create_task(adapter.db.write(hold))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        task = asyncio.create_task(adapter.confirm(event, s))
        await asyncio.wait_for(issued.wait(), 3)
        if action == "maintain":
            await adapter.maintain()
        elif action == "revoke":
            await adapter.revoke(s.world, s.contact)
        else:
            task.cancel()
    finally:
        release.set()
        await writer
    active = "SELECT count(*) FROM job WHERE origin='yunjian' AND state IN ('waiting','ready','running')"
    if action == "maintain":
        assert "已登记" in await task
        assert not partner.revoked
        assert await adapter.db.read(lambda c: value(c, active)) == 1
    else:
        with pytest.raises(Problem if action == "revoke" else asyncio.CancelledError):
            await task
        assert partner.revoked == ["fresh"]
        assert not await adapter.db.read(lambda c: value(c, active))
