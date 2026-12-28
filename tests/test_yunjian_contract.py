"""Keep invalid or withdrawn partner records out of chat and one-off follow-ups."""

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
        adapter = Yunjian(owner, db, lambda: prefs.current.yunjian_enabled)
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
