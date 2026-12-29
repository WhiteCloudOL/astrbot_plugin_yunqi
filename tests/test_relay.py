"""Isolated, content-free confirmation and permission regressions for manual relays."""

import asyncio
import re
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest
from active_roles import create_active
from astrbot.api.message_components import Plain

from yunqi.domain.core import Incoming, Problem, Target, clock, pack, uid
from yunqi.domain.policy import access
from yunqi.host import commands
from yunqi.services import people
from yunqi.services.relay import Relay
from yunqi.storage.database import Database, rows

BOT = Target("test", "aiocqhttp", "one", "990001", "role", "test")


@asynccontextmanager
async def channel(root, origin="", group=""):
    now = clock()
    db = Database(root)
    await db.open()
    calls = []
    profile = {}
    sender = Incoming(
        BOT,
        f"one:GroupMessage:{origin}" if origin else "one:FriendMessage:100001",
        "100001",
        "本群名片",
        origin,
        "仅本群",
        uid(),
        now,
    )
    receiver = Incoming(
        BOT,
        f"one:GroupMessage:{group}" if group else "one:FriendMessage:100002",
        "100002",
        "小满",
        group,
        "读书 小组",
        uid(),
        now,
    )

    def setup(c):
        w = create_active(c, BOT, "", "Asia/Shanghai", now)
        c.execute(
            "UPDATE world_settings SET settings=?",
            (pack({"rules": {"quiet_start": "00:00", "quiet_end": "00:00"}}),),
        )
        s = people.ingest(c, sender)
        t = people.ingest(c, receiver)
        c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (w, s.person))
        # Legacy chat authorization commands no longer change permission settings.
        if not group:
            commands._handle(c, t, "允许", "接收转述", receiver, bool(group))
        assert not access(c, w, t.contact, now).allows("relay_receive")
        people.edit(
            c,
            w,
            people.Edit(
                contact=t.contact,
                revision=people.detail(c, w, t.contact, now)["revision"],
                permissions={"relay_receive": {"effect": "allow"}},
            ),
            now,
        )
        assert access(c, w, t.contact, now).allows("relay_receive")
        assert not access(c, w, t.subject, now).allows("relay_send")
        return s, t

    async def selected(*args):
        return BOT

    async def yes(*args, **kwargs):
        return True

    async def send(umo, chain):
        calls.append((umo, chain.chain[0].text))
        return True

    rt = SimpleNamespace(
        db=db,
        recalled={},
        guard=lambda: False,
        refresh_admins=yes,
        identity=SimpleNamespace(current=bool, can_send=yes, selected=selected),
        context=SimpleNamespace(
            get_config=lambda umo: profile if umo == receiver.umo else {}, send_message=send
        ),
    )
    event = SimpleNamespace(
        message_obj=SimpleNamespace(
            raw_message={"sender": {"user_id": sender.user, "nickname": "小晴"}}
        ),
        get_messages=lambda: [Plain("转述")],
    )
    try:
        s, t = await db.write(setup)
        relay = Relay(rt)

        async def run(op, arg, scope=s, incoming=sender):
            return await relay.execute(event, incoming, scope, op, arg)

        async def draft():
            arg = '群:"读书 小组" 明天带书' if group else "用户:小满 明天带书"
            text = await run("转述", arg)
            return re.search(r"确认转述 ([0-9a-f]{8})", text)[1]

        yield SimpleNamespace(
            db=db,
            rt=rt,
            sender=sender,
            run=run,
            draft=draft,
            receiver=receiver,
            s=s,
            t=t,
            profile=profile,
            calls=calls,
        )
    finally:
        await db.close()


@pytest.mark.parametrize(
    ("origin", "group"), [("", ""), ("", "501"), ("502", ""), ("502", "501")]
)
def test_one_confirmation_per_sender_and_session(tmp_path, origin, group):
    """All four route combinations require one original speaker and emit only one plain message."""

    async def scenario():
        async with channel(tmp_path, origin, group) as o:
            token = await o.draft()
            assert not o.calls
            with pytest.raises(Problem):
                await o.run("确认转述", token, o.t)
            results = await asyncio.gather(
                o.run("确认转述", token),
                o.run("确认转述", token),
                return_exceptions=True,
            )
            assert sum(isinstance(r, Problem) for r in results) == 1
            assert o.calls == [(o.receiver.umo, "小晴托我转告：明天带书")]
            with pytest.raises(Problem):
                await o.run("确认转述", await o.draft())
            assert len(o.calls) == 1
            log = await o.db.read(lambda c: rows(c, "SELECT * FROM audit"))
            assert not any(
                k in str(log)
                for k in ("明天带书", "小晴", "本群名片", "仅本群", o.receiver.umo)
            )

    asyncio.run(scenario())


def test_ambiguous_or_revoked_recipient(tmp_path):
    """A matching name must still be unique and authorized in the final transaction."""

    async def scenario():
        async with channel(tmp_path) as o:
            token = await o.draft()
            await o.db.write(
                lambda c: people.ingest(
                    c,
                    replace(
                        o.receiver,
                        user="100003",
                        umo="one:FriendMessage:100003",
                        fingerprint=uid(),
                    ),
                )
            )
            with pytest.raises(Problem):
                await o.run("确认转述", token)
            with pytest.raises(Problem):
                await o.draft()
            notice = await o.run("转述", "100002 明天带书")
            token = re.search(r"确认转述 ([0-9a-f]{8})", notice)[1]
            await o.db.write(
                lambda c: people.consent(
                    c, o.t.world, o.t.contact, "relay_receive", False, clock()
                )
            )
            with pytest.raises(Problem):
                await o.run("确认转述", token)
            assert not o.calls

    asyncio.run(scenario())


def test_draft_cancellation_while_resolving(tmp_path):
    """An old reachability check cannot undo a cancellation or overwrite a newer draft."""

    async def scenario():
        async with channel(tmp_path) as o:
            pending, ready = asyncio.Event(), asyncio.Event()
            original = o.rt.identity.can_send

            async def slow(*args, **kwargs):
                pending.set()
                await ready.wait()
                return True

            o.rt.identity.can_send = slow
            old = asyncio.create_task(o.draft())
            await asyncio.wait_for(pending.wait(), 3)
            await o.run("取消转述", "")
            o.rt.identity.can_send = original
            token = await o.draft()
            ready.set()
            with pytest.raises(Problem):
                await old
            await o.run("确认转述", token)
            assert len(o.calls) == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("withdraw", ["draft", "confirmation"])
def test_withdrawn_relay_is_not_submitted(tmp_path, withdraw):
    """A group withdrawal before dispatch cancels either part of the confirmation."""

    async def scenario():
        async with channel(tmp_path, origin="502") as o:
            token = await o.draft()
            confirmation = replace(o.sender, fingerprint=uid())
            original = o.rt.identity.can_send

            async def recall(*args, **kwargs):
                source = o.sender if withdraw == "draft" else confirmation
                o.rt.recalled[source.fingerprint] = None
                return await original(*args, **kwargs)

            o.rt.identity.can_send = recall
            with pytest.raises(Problem):
                await o.run("确认转述", token, incoming=confirmation)
            assert not o.calls

    asyncio.run(scenario())


def test_relay_checks_destination_profile_and_never_recurses(tmp_path):
    """User-authored text remains moderated when automatic output filtering is disabled."""
    assert commands.natural("帮我转告小满：明天带书") == "转述 小满 明天带书"
    assert not commands.natural("小晴托我转告：帮我转告小满：明天带书")

    async def scenario():
        async with channel(tmp_path) as o:
            o.profile["content_safety"] = {
                "also_use_in_response": False,
                "internal_keywords": {"enable": True, "extra_keywords": ["明天带书"]},
                "baidu_aip": {"enable": False},
            }
            with pytest.raises(Problem):
                await o.run("确认转述", await o.draft())
            o.profile.clear()
            o.profile["platform_settings"] = {
                "enable_id_white_list": True,
                "id_whitelist": ["other"],
            }
            with pytest.raises(Problem):
                await o.run("确认转述", await o.draft())
            assert not o.calls

    asyncio.run(scenario())
