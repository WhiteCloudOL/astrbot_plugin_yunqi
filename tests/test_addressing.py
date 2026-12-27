"""Ensure an address belongs to one speaker and one complete response."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

from active_roles import create_active
from astrbot.api.message_components import Plain
from astrbot.core.message.message_event_result import MessageEventResult
from astrbot.core.provider.entities import LLMResponse

from yunqi.domain.addressing import apply_address, direct
from yunqi.domain.core import Incoming, Target, clock, uid
from yunqi.domain.delivery import Output
from yunqi.domain.policy import access, address
from yunqi.domain.segments import compose
from yunqi.domain.settings import Address, Profile
from yunqi.host import presentation
from yunqi.jobs.dispatch import Dispatch
from yunqi.services import conversation, people
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database


def test_address_before_narration_and_protected_output():
    """Do not prefix commands, structured responses or ambiguous group speech."""
    caps = {"dynamic_tone": True, "mode": "free"}
    original = "[语气:温柔]今天辛苦了，回家早点休息吧。"
    raw = apply_address([original], "小林", caps)
    parts = compose([Plain(raw[0])], Output(voice=True), selected=True, caps=caps)
    assert parts[0].kind == "voice" and parts[0].spoken.instruction == "温柔"
    assert parts[0].spoken.speech.startswith("小林，今天")
    assert apply_address(raw, "小林", caps) == raw
    assert apply_address(["小林，别着急。\n\n小林，我在听。"], "小林") == [
        "小林，别着急。\n\n我在听。"
    ]
    for text in ('{"value":3}', "/云栖 帮助", "~~~\nprint('hello')\n~~~", "x = 3"):
        assert apply_address([text], "小林") == [text]
    target = Target("test", "local", "bot", "self", "stable", "云")
    group = Incoming(target, "bot:GroupMessage:g", "one", "", "g", "", uid(), clock())
    assert direct(replace(group, mentions=("self",)))
    assert not direct(replace(group, mentions=("self", "another")))
    assert not direct(replace(group, quoted=True, reply_to="another"))
    assert not direct(replace(group, wake=False))


def test_lock_is_optional_until_enabled_and_honors_revocation(tmp_path):
    """One scoped name reaches both host and proactive text only while authorized."""
    db = Database(tmp_path)
    target = Target("test", "local", "bot", "self", "stable", "云")
    now = clock()
    msg = Incoming(
        target, "bot:FriendMessage:one", "one", "访客", "", "", uid(), now, "在吗"
    )
    prompts = Prompts()

    def seed(c):
        w = create_active(c, target, "", "Asia/Shanghai", now)
        s = people.ingest(c, msg)
        initial = conversation.prepare(c, s, msg, prompts)
        assert initial.payload["address"] == "访客" and not initial.locked_name
        people.edit(
            c,
            w,
            people.Edit(
                contact=s.subject,
                revision=1,
                profile=Profile(address_lock=True),
                address=Address(mode="custom", preferred="小林"),
            ),
            now,
        )
        s = people.ingest(c, replace(msg, fingerprint=uid()))
        ctx = access(c, w, s.subject, now)
        return conversation.prepare(c, s, msg, prompts), ctx, address(c, ctx)

    async def run():
        await db.open()
        try:
            turn, ctx, pref = await db.write(seed)
            assert turn.locked_name == "小林"
            rt = SimpleNamespace(
                db=db,
                activation=turn.activation,
                enabled=True,
                context=SimpleNamespace(
                    get_config=lambda _: {
                        "platform_settings": {"segmented_reply": {"enable": True}},
                    }
                ),
            )
            future = asyncio.get_running_loop().create_future()
            future.set_result((turn.scope, msg, ctx))
            extras = {
                presentation.TURN: turn,
                presentation.INTAKE: future,
                "enable_streaming": True,
            }
            event = SimpleNamespace(
                get_extra=extras.get,
                set_extra=extras.__setitem__,
                unified_msg_origin=msg.umo,
                get_sender_id=lambda: msg.user,
                is_stopped=lambda: False,
            )
            await presentation.before_stream(rt, event)
            assert extras["enable_streaming"] is False
            tool = LLMResponse("assistant", "查看中", tools_call_name=["inspect"])
            await presentation.enforce_address(rt, event, tool)
            assert tool.completion_text == "查看中"
            chain = MessageEventResult(chain=[Plain("在呢。"), Plain("有什么好消息？")])
            await presentation.enforce_address(
                rt, event, LLMResponse("assistant", result_chain=chain)
            )
            assert [p.text for p in chain.chain] == ["小林，在呢。", "有什么好消息？"]
            dispatch = Dispatch(
                db, None, None, None, None, lambda: False, lambda *_: 0, None
            )
            job = {
                "ctx": ctx,
                "address": pref,
                "group": "",
                "asset": None,
                "origin": "life",
            }
            prepared = await dispatch._chain(
                job, "今天有件开心事。", SimpleNamespace(controls={})
            )
            assert prepared.chain[0].text == "小林，今天有件开心事。"
            await db.write(
                lambda c: people.consent(
                    c, ctx.world, turn.scope.subject, "reference", False, now
                )
            )
            reply = LLMResponse("assistant", "在呢。")
            await presentation.enforce_address(rt, event, reply)
            assert reply.completion_text == "在呢。"
        finally:
            await db.close()

    asyncio.run(run())
