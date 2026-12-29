"""Exercise event-local merging and confirmed segmented replies against real storage."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import pytest_asyncio
from active_roles import create_active, enable
from astrbot.api.message_components import Image, Plain, Reply
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.message.message_event_result import ResultContentType
from astrbot.core.platform.astr_message_event import AstrMessageEvent
from astrbot.core.platform.astrbot_message import AstrBotMessage, MessageMember
from astrbot.core.platform.message_type import MessageType
from astrbot.core.platform.platform_metadata import PlatformMetadata

from yunqi.domain.core import Incoming, Target, clock, digest, pack, uid
from yunqi.domain.policy import access
from yunqi.host import chat, commands, presentation
from yunqi.host.identity import Persona
from yunqi.runtime import Runtime
from yunqi.services import bindings, conversation, mapping, people, platforms, receipts
from yunqi.services.air import Air
from yunqi.services.conversation import Turn
from yunqi.services.delivery import PLAN, STOP, Delivery
from yunqi.services.learning import Learning
from yunqi.services.prompts import Prompts
from yunqi.services.turns import Turns
from yunqi.storage.database import Database, value


@pytest_asyncio.fixture
async def inbox(tmp_path):
    db = Database(tmp_path)
    target = Target("demo", "local", "instance", "bot", "stable", "小云")
    now = clock()
    item = Incoming(target, "instance:FriendMessage:a", "a", "", "", "", uid(), now)

    def seed(c):
        world = create_active(c, target, "", "Asia/Shanghai", now)
        c.execute(
            "UPDATE world_settings SET settings=json_set(settings,'$.features',json_array('merge')) WHERE world_id=?",
            (world,),
        )
        c.execute(
            "INSERT INTO delivery_settings VALUES('global','all',NULL,NULL,1,?)",
            (pack({"pace": "fixed", "gap": 0}),),
        )
        scope = people.ingest(c, item)
        people.edit(
            c,
            world,
            people.Edit(
                contact=scope.contact,
                revision=1,
                permissions={"merge": {"effect": "allow"}},
            ),
            now,
        )
        messages = []
        for text in ("小云我刚回来", "给你带了茶"):
            incoming = replace(item, fingerprint=uid(), text=text)
            current = people.ingest(c, incoming)
            ctx = access(c, world, current.contact, now)
            assert ctx.allows("merge")
            messages.append((current, incoming, ctx))
        return messages

    await db.open()
    try:
        yield db, await db.write(seed)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_oversized_history_breaks_adjacent_prefix_comparison(inbox):
    """A skipped multimodal request must not appear as an unchanged cache prefix."""
    _, messages = inbox
    scope = messages[0][0]
    turns = Turns()
    req = SimpleNamespace(
        func_tool=None,
        system_prompt="说明",
        prompt="看图",
        extra_user_content_parts=[],
        contexts=[],
    )
    turns.observe(scope, "test", req)
    req.contexts = [{"content": [{"image_url": {"url": "a" * 70000}}]}]
    turns.observe(scope, "test", req)
    req.contexts = []
    turns.observe(scope, "test", req)
    assert turns.counters(scope.world) == {}
    req.prompt = "再看看"
    turns.observe(scope, "test", req)
    assert turns.counters(scope.world) == {"turn": 1}


@pytest.mark.asyncio
async def test_stream_usage_never_fills_a_different_provider_response(inbox):
    """Retry after a partial stream must not inherit a previous cache breakdown."""
    db, messages = inbox
    s, inc, _ = messages[0]
    rt = SimpleNamespace(enabled=True, activation="test", db=db)
    turn = Turn(s, inc.fingerprint, "opening", inc.text, activation=rt.activation)
    event = SimpleNamespace(get_extra=lambda key: turn)

    async def emit(ident, chunk, **usage):
        await chat.response(
            rt,
            event,
            SimpleNamespace(
                raw_completion={"id": ident, "usage": usage},
                is_chunk=chunk,
                role="assistant",
            ),
        )

    await emit("aborted", True, prompt_tokens=100, prompt_cache_hit_tokens=70)
    await emit("retry", False, prompt_tokens=100, completion_tokens=12)
    await emit("followup", True, prompt_tokens=100, prompt_cache_hit_tokens=35)
    await emit("followup", False, prompt_tokens=100, completion_tokens=16)
    await emit("followup", False, prompt_tokens=100, completion_tokens=16)
    records = await db.read(
        lambda c: [
            tuple(r)
            for r in c.execute(
                "SELECT input_tokens,output_tokens,cached FROM usage_request WHERE module='host' ORDER BY rowid"
            )
        ]
    )
    assert records == [(100, 12, None), (100, 16, 35)]


@pytest.mark.asyncio
async def test_fragments_respect_additional_host_wake_prefix(inbox):
    db, messages = inbox
    cfg = {"wake_prefix": ["/"], "provider_settings": {"wake_prefix": "/小云"}}
    rt = SimpleNamespace(
        enabled=True,
        db=db,
        context=SimpleNamespace(get_config=lambda _: cfg),
        turns=Turns(),
    )
    rt.turns.active = True

    async def deliver(entry):
        future = asyncio.get_running_loop().create_future()
        future.set_result(entry)
        extras = {chat.INTAKE: future}
        item = entry[1]
        event = SimpleNamespace(
            message_str=item.text,
            unified_msg_origin=item.umo,
            get_messages=lambda: [Plain(item.text)],
            is_private_chat=lambda: True,
            get_extra=extras.get,
            set_extra=extras.__setitem__,
            is_stopped=lambda: extras.get("stopped"),
            stop_event=lambda: extras.update(stopped=True),
            should_call_llm=lambda _: None,
        )
        await chat.coalesce(rt, event)
        return bool(event.is_stopped()), extras.get(chat.FRAGMENTS)

    assert await asyncio.gather(*(deliver(m) for m in messages)) == [
        (False, None),
        (False, None),
    ]
    cfg["provider_settings"]["wake_prefix"] = "/"
    assert await asyncio.gather(*(deliver(m) for m in messages)) == [
        (True, None),
        (False, ((messages[0][1].fingerprint, messages[0][1].text),)),
    ]


@pytest.mark.asyncio
async def test_fragment_invalidation_during_consent_read_releases_every_waiter(inbox):
    db, messages = inbox
    turns = Turns()

    async def invalidate(read):
        result = await db.read(read)
        assert result
        turns.clear()
        return result

    changing = SimpleNamespace(read=invalidate)
    assert await asyncio.gather(
        *(turns.join(changing, s, msg.fingerprint, msg.text) for s, msg, _ in messages)
    ) == [(), ()]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    ["complete", "partial", "media", "moderated", "prefix", "standalone", "controls"],
)
async def test_optional_memory_receipt_only_exposes_confirmed_text(inbox, tmp_path, mode):
    db, messages = inbox
    scope, item, ctx = messages[-1]

    async def selected(*_):
        return item.target

    cfg = {"platform_settings": {"reply_prefix": "小云：" if mode == "prefix" else ""}}
    context = SimpleNamespace(get_config=lambda _: cfg)
    rt = SimpleNamespace(
        enabled=True,
        db=db,
        root=tmp_path,
        context=context,
        identity=SimpleNamespace(selected=selected),
        owner=SimpleNamespace(context=context),
        providers=None,
        model_guard=lambda: False,
    )
    rt.delivery = Delivery(rt)
    plan = await rt.delivery.prepare(
        ident=uid(),
        target=item.target,
        epoch=scope.epoch,
        umo=item.umo,
        ctx=ctx,
        channel="private",
        scene="chat",
        now=clock(),
    )
    text = "刚好我也想喝茶\n\n我们一起试试新的杯子吧"
    result = SimpleNamespace(
        chain=[Plain(text)], is_llm_result=lambda: True, derive=lambda parts: parts
    )
    if mode == "media":
        result.chain.append(Image(file="example.png"))
    extras = {
        PLAN: plan,
        chat.TURN: Turn(scope, item.fingerprint, "opening", item.text),
        "yunjian.delivery.v1": mode != "standalone",
    }
    submitted = []

    async def send(parts):
        submitted.append(parts)
        return mode != "partial"

    event = SimpleNamespace(
        unified_msg_origin=item.umo,
        get_platform_name=lambda: "local",
        get_result=lambda: result,
        is_stopped=lambda: False,
        get_extra=extras.get,
        set_extra=extras.__setitem__,
        send=send,
    )
    try:
        assert presentation.pending(event)
        if mode != "standalone":
            assert extras[presentation.DELIVERY] == (id(result), "")
        if mode == "controls":
            # Adjacent text fragments can cut through both a directive and its delimiter.
            first, second = text.split("\n\n")
            original = [
                Plain("<yunqi_message_"),
                Plain(
                    "format>内部模板</yunqi_message_format>\n[语气:温柔]"
                    + first
                    + "<yunqi_"
                ),
                Plain("split/>" + second),
            ]
            result.chain = original
            response = SimpleNamespace(role="assistant", result_chain=result)
            presentation.clean(rt, event, response)
            assert [part.text for part in result.chain] == [text]
            assert original[-1].text.startswith("split/>")
        else:
            plan.original = [(text, text)]
        plan.final_ready = True
        await presentation.decorate(rt, event)
        assert len(result.chain) == 1 and result.chain[0].text == text.splitlines()[0]
        if mode == "moderated":
            result.chain[0].text = "替换内容"
        elif mode == "prefix":
            result.chain[0].text = "\n小云：" + result.chain[0].text
        evidence = await presentation.resume(rt, event)
        assert await presentation.resume(rt, event) is None
        if mode == "moderated":
            assert not submitted and evidence.partial and not evidence.text
        else:
            assert submitted and evidence.partial == (mode == "partial")
            assert len(submitted) == (2 if mode == "media" else 1)
        if mode == "standalone":
            assert presentation.DELIVERY not in extras
        else:
            assert extras[presentation.DELIVERY] == (
                id(result),
                text if mode in ("complete", "prefix", "controls") else "",
            )
            assert "喝茶" not in repr(extras[presentation.DELIVERY])
    finally:
        await rt.delivery.close()


def test_stop_requires_an_interruption_instead_of_a_word_prefix():
    assert STOP.search("请你先停一下吧") and STOP.search("停止发送")
    assert not STOP.search("停车场里有一只猫")
    assert not STOP.search("取消订单会退款吗")


@pytest.mark.asyncio
@pytest.mark.parametrize("buffered", [False, True])
async def test_native_answer_waits_for_final_assistant_instead_of_tool_narration(
    inbox, buffered
):
    """A native host result can be a tool preamble even when delivery is delegated."""
    _, messages = inbox
    scope, incoming, _ = messages[-1]
    turn = Turn(scope, incoming.fingerprint, "opening", incoming.text, activation="ok")
    extras = {chat.TURN: turn, "_agent_chat_model": "local"}
    result = SimpleNamespace(chain=[Plain("我已经做好茶杯了")])
    event = SimpleNamespace(
        get_extra=extras.get,
        set_extra=extras.__setitem__,
        get_result=lambda: result,
    )
    context = SimpleNamespace(
        event=event,
        send_to_user=True,
        agent_session=SimpleNamespace(runtime="astrbot"),
    )
    cfg = {"provider_settings": {"buffer_intermediate_messages": buffered}}
    rt = SimpleNamespace(activation="ok", context=SimpleNamespace(get_config=lambda _: cfg))
    run = SimpleNamespace(context=context, run_end_reason="error")
    assert presentation.pending(event)
    await presentation.done(rt, event, run, SimpleNamespace(role="err"))
    assert presentation.pending(event)
    run.run_end_reason = "completed"
    answer = "还没有烧好，明天才能看到"
    await presentation.done(
        rt, event, run, SimpleNamespace(role="assistant", completion_text=answer)
    )
    assert presentation.pending(event)
    result = SimpleNamespace(chain=[Plain("我已经做好茶杯了"), Plain(answer)])
    assert presentation.pending(event) is not buffered
    if not buffered:
        result = SimpleNamespace(chain=[Plain(answer)])
    assert not presentation.pending(event)
    result.chain[0].text = "小云：" + result.chain[0].text
    assert not presentation.pending(event)
    assert "没有烧好" not in repr(extras[presentation.FINAL])


@pytest.mark.asyncio
@pytest.mark.parametrize("isolated", [False, True])
async def test_quoted_context_requires_current_intake_and_surviving_message(
    inbox, isolated
):
    db, messages = inbox
    _, original, _ = messages[-1]
    group = replace(
        original,
        group="room",
        umo="instance:GroupMessage:a_room" if isolated else "instance:GroupMessage:room",
        fingerprint=uid(),
    )
    scope = await db.write(lambda c: people.ingest(c, group))
    turn = Turn(scope, group.fingerprint, "group", group.text, injected=50, activation="ok")
    rt = SimpleNamespace(
        enabled=True,
        activation="ok",
        db=db,
        context=SimpleNamespace(get_config=lambda _: {}),
        directory=SimpleNamespace(
            observe_group_owner=lambda _: "", group_owner=lambda *_: None
        ),
        air=SimpleNamespace(last_recall=lambda *_: (0, -1)),
        identity=SimpleNamespace(current=lambda t: t == original.target),
        recalled=set(),
    )
    quote = Reply(id="42", sender_id="bot", chain=[Plain("今天捏了一个茶杯")])
    extras = {chat.TURN: turn, "_session_isolated": isolated}
    event = SimpleNamespace(
        unified_msg_origin=group.umo,
        get_group_id=lambda: "room",
        get_platform_name=lambda: "aiocqhttp",
        get_platform_id=lambda: group.target.adapter,
        get_self_id=lambda: "bot",
        get_sender_id=lambda: "a",
        get_sender_name=lambda: "甲",
        is_stopped=lambda: False,
        get_extra=extras.get,
        set_extra=extras.__setitem__,
        get_messages=lambda: [quote, Plain("能给我看看吗")],
    )

    async def attach():
        extras.pop(chat.GROUP_IDENTITY, None)
        req = SimpleNamespace(
            extra_user_content_parts=[SimpleNamespace(text="云栖本轮参考资料")],
            contexts=[{"role": "assistant", "content": "今天捏了一个茶杯"}],
        )
        await chat.attach_group_identity(rt, event, req)
        if len(req.extra_user_content_parts) == 1:
            return None
        return json.loads(req.extra_user_content_parts[-1].text.splitlines()[-1])

    assert (await attach())["quoted_message"]["role"] == "assistant"
    source = "instance:GroupMessage:bot_room" if isolated else group.umo
    rt.recalled.add(digest("instance", "bot", source, "bot", "42"))
    assert "quoted_message" not in await attach()
    quote.sender_id = "unregistered"
    assert "quoted_message" not in await attach()
    extras.clear()
    extras[chat.INTAKE] = asyncio.get_running_loop().create_future()
    extras[chat.INTAKE].set_result(None)
    assert await attach() is None


@pytest.fixture
def native(tmp_path, inbox):
    """Use real host events with an isolated persona and no outbound platform."""
    db, messages = inbox
    _, msg, _ = messages[-1]
    target = msg.target
    meta = PlatformMetadata(target.platform, "", target.adapter)
    adapter = SimpleNamespace(meta=lambda: meta, self_id=target.bot_account)
    cfg = {
        "wake_prefix": ["/", ""],
        "provider_settings": {"enable": True, "wake_prefix": ""},
    }

    async def selected(**_):
        return target.persona_name, {"name": target.persona_name}, ""

    context = SimpleNamespace(
        get_config=lambda _: cfg,
        get_platform_inst=lambda _: adapter,
        persona_manager=SimpleNamespace(resolve_selected_persona=selected),
    )
    rt = Runtime(SimpleNamespace(context=context), tmp_path)
    rt.db = db
    rt.running = True
    rt.identity.source = target.host_key
    rt.identity.personas[target.persona_name] = Persona(
        target.persona_key, target.persona_name, "", True
    )
    rt.identity.inventoried = True
    rt.identity.accounts[target.adapter] = (adapter, target.bot_account)

    def event(text, group="", *, login=target):
        obj = AstrBotMessage()
        obj.type = MessageType.GROUP_MESSAGE if group else MessageType.FRIEND_MESSAGE
        obj.self_id = login.bot_account
        obj.sender = MessageMember(msg.user, "访客")
        obj.session_id = group or msg.user
        obj.message_id = uid()
        obj.group_id = group
        obj.message = [Plain(text)]
        obj.message_str = text
        obj.raw_message = {}
        e = AstrMessageEvent(
            text, obj, PlatformMetadata(login.platform, "", login.adapter), obj.session_id
        )
        e.is_at_or_wake_command = True
        return e

    return rt, cfg, event


@pytest.mark.asyncio
async def test_chat_advertises_only_available_creative_tools_without_mutating_host(
    native, inbox
):
    """A disabled tool wastes prompt space and can induce impossible tool calls."""
    rt, _, event = native
    db, messages = inbox
    rt.prompts = Prompts()
    rt.learning = Learning(db, None, rt.recalled)
    scope, msg, ctx = messages[-1]
    names = ["other", "yunqi_draw", "yunqi_publish_space"]
    shared = ToolSet(
        tools=[
            FunctionTool(name=name, description=name, parameters={"type": "object"})
            for name in names
        ]
    )
    for enabled in (False, True):
        if enabled:
            await db.write(
                lambda c, scope=scope: c.execute(
                    """UPDATE world_settings SET settings=json_set(settings,'$.creative',
                json('{"requested_draw":true,"requested_space":true}')) WHERE world_id=?""",
                    (scope.world,),
                )
            )
            ctx = await db.read(
                lambda c, scope=scope: access(c, scope.world, scope.contact, clock())
            )
            scope = replace(scope, policy=ctx.version)
        e = event(msg.text)
        admitted = asyncio.get_running_loop().create_future()
        admitted.set_result((scope, msg, ctx))
        e.set_extra(chat.INTAKE, admitted)
        e.set_extra("enable_streaming", True)
        req = SimpleNamespace(
            func_tool=shared,
            prompt=msg.text,
            model="local",
            system_prompt="",
            extra_user_content_parts=[],
        )
        await chat.request(rt, e, req)
        assert [t.name for t in req.func_tool.tools] == names[: 2 if enabled else 1]
        assert [t.name for t in shared.tools] == names
        assert req.prompt == msg.text
    req.func_tool = shared
    publisher = replace(
        ctx,
        contact={**ctx.contact, "platform": "aiocqhttp"},
        effects={**ctx.effects, "publish": {"allowed": True}},
    )
    chat.scope_tools(req, publisher)
    assert [t.name for t in req.func_tool.tools] == names
    chat.scope_tools(req)
    assert [t.name for t in req.func_tool.tools] == ["other"]
    assert [t.name for t in shared.tools] == names


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", ["selection", "lookup"])
async def test_cancelled_voice_selection_releases_a_native_plan(
    native, inbox, monkeypatch, interrupt
):
    """The caller has no plan to release until voice admission returns."""
    rt, _, _ = native
    db, messages = inbox
    scope, item, _ = messages[-1]
    rt.providers = None
    delivery = Delivery(rt)

    def configure(c):
        c.execute(
            "UPDATE delivery_settings SET profile=?",
            (pack({"voice": True, "quiet": False, "chance": 100}),),
        )
        people.consent(c, scope.world, scope.subject, "voice", True, clock())
        return access(c, scope.world, scope.subject, clock())

    async def lookup(*_):
        raise asyncio.CancelledError

    delivery.speech.lookup = lookup
    if interrupt == "selection":
        loop = asyncio.get_running_loop()
        choose = receipts.decide

        def interrupt_commit(*args):
            result = choose(*args)
            loop.call_soon_threadsafe(worker.cancel)
            return result

        monkeypatch.setattr(receipts, "decide", interrupt_commit)
    ctx = await db.write(configure)
    ident = uid()
    try:
        worker = asyncio.create_task(
            delivery.prepare(
                ident=ident,
                target=item.target,
                epoch=scope.epoch,
                umo=item.umo,
                ctx=ctx,
                channel="private",
                scene="chat",
                now=clock(),
            )
        )
        with pytest.raises(asyncio.CancelledError):
            await worker
        assert ident not in delivery._plans
        state = await db.read(
            lambda c: value(c, "SELECT state FROM delivery_plan WHERE id=?", (ident,))
        )
        assert state == "cancelled"
    finally:
        await delivery.close()


@pytest.mark.asyncio
async def test_burst_of_recalls_retains_latest_sources_and_every_group_cutoff(
    native, inbox, monkeypatch
):
    """A full withdrawal buffer must not discard new notices before the writer runs."""
    rt, cfg, event = native
    db, messages = inbox
    target = replace(messages[-1][1].target, platform="aiocqhttp")
    await rt.refresh_routes()
    rt.providers = None
    rt.delivery = Delivery(rt)
    rt.air = Air(db, None, rt.delivery.history)
    rt.learning = Learning(db, None, rt.recalled)
    monkeypatch.setattr("yunqi.runtime.RECENT_WITHDRAWALS", 2)
    for group in ("first", "other", "latest"):
        notice = event("", group, login=target)
        notice.message_obj.message = []
        notice.message_obj.raw_message = {
            "post_type": "notice",
            "notice_type": "group_recall",
            "group_id": group,
            "user_id": notice.get_sender_id(),
            "self_id": target.bot_account,
            "message_id": "-10",
        }
        rt.observe(notice, cfg)
    assert len(rt.recalled) == 2
    await rt._flush_recalls()
    restored = Delivery(rt)
    try:
        assert await restored.history.load_recalls(db) == tuple(rt.recalled)
        assert all(
            restored.history.group_cutoff(target.adapter, target.bot_account, g)
            for g in ("first", "other", "latest")
        )
    finally:
        await restored.close()
        await rt.delivery.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("group", ["", "room"])
async def test_recall_fences_native_outreach_history_without_losing_new_turns(
    native, inbox, group, monkeypatch
):
    """Native context entries have no platform IDs and may include a withdrawn turn."""
    rt, cfg, event = native
    _, messages = inbox
    target = replace(messages[-1][1].target, platform="aiocqhttp")
    await rt.refresh_routes()
    rt.providers = None
    rt.delivery = Delivery(rt)
    rt.air = Air(rt.db, None, rt.delivery.history)
    rt.learning = Learning(rt.db, None, rt.recalled)
    notice = event("", group, login=target)
    notice.message_obj.message = []
    notice.message_obj.raw_message = {
        "post_type": "notice",
        "notice_type": "group_recall" if group else "friend_recall",
        "group_id": group,
        "user_id": notice.get_sender_id(),
        "self_id": target.bot_account,
        "message_id": "-52",
    }
    umo = str(notice.unified_msg_origin)
    tail = [
        {"id": "old", "message": {"role": "user", "content": "收回刚才的话"}},
        {"id": "unknown", "message": {"role": "user", "content": "没有可核对的时间"}},
    ]

    async def current(_):
        return "session"

    async def read(_):
        return SimpleNamespace(
            conversation=SimpleNamespace(
                umo=umo, conversation_id="session", persona_id="小云"
            ),
            entries=tail,
        )

    async def events(_, **kwargs):
        return [
            SimpleNamespace(event_id=key, created_at=datetime.fromtimestamp(at, UTC))
            for key, at in (("old", 100), ("new", 102))
        ]

    rt.context.get_db = lambda: SimpleNamespace(
        conversation_store=SimpleNamespace(read=read, events=events)
    )
    rt.context.conversation_manager = SimpleNamespace(get_curr_conversation_id=current)
    history = rt.delivery.history
    assert len(await history.recent(umo, "小云")) == 2
    monkeypatch.setattr("yunqi.runtime.clock", lambda: 101)
    rt.observe(notice, cfg)
    assert rt.recalled
    assert not await history.recent(umo, "小云")
    tail.append({"id": "new", "message": {"role": "user", "content": "聊聊刚做好的茶杯"}})
    assert await history.recent(umo, "小云") == [("对方", "聊聊刚做好的茶杯")]
    listener = asyncio.create_task(rt._listen())
    try:
        await asyncio.wait_for(rt._intake.join(), 3)
    finally:
        listener.cancel()
        await asyncio.gather(listener, return_exceptions=True)
    restarted = Delivery(rt)
    try:
        # Busy isolated groups must not displace another conversation's cutoff.
        if group:
            await rt.db.write(
                lambda c: (
                    c.executemany(
                        "INSERT INTO revocation VALUES(?,110,'history')",
                        ((digest("history", "other", i),) for i in range(4096)),
                    ).rowcount
                )
            )
        sources = await restarted.history.load_recalls(rt.db)
        if group:
            air = Air(rt.db, None, restarted.history)
            assert air.last_recall(target, group) == (101, -1)
            assert air.last_recall(target, "elsewhere") == (0, -1)
        assert sources == tuple(rt.recalled)
        assert await restarted.history.recent(umo, "小云") == [("对方", "聊聊刚做好的茶杯")]
    finally:
        await restarted.close()
        await rt.delivery.close()


@pytest.mark.asyncio
async def test_platform_edits_do_not_end_unrelated_turns_or_revive_old_ones(native, inbox):
    """A live reply belongs to its original activation, role and opt-in revision."""
    rt, _, event = native
    db, messages = inbox
    scope, msg, _ = messages[-1]
    adapter = msg.target.adapter
    target = bindings.profile_target(msg.target.host_key, "second", "小森")
    second = await db.write(
        lambda c: bindings.create(c, target, "", "Asia/Shanghai", clock())
    )
    rt.invalidate = lambda _: rt.refresh_routes()
    rt.work = SimpleNamespace(active={})
    await rt.refresh_routes()
    reply = event("喝杯热茶吧")
    assert await rt.accepts(reply)

    async def save(world, revision, enabled):
        choice = platforms.RoleSelection(
            world=world, epoch=1, revision=revision, enabled=enabled
        )
        inventory = [{"id": adapter, "configured": True}]
        changed = await db.write(lambda c: platforms.save(c, [choice], inventory, clock()))
        await platforms.applied(rt, changed)

    await save(second, 0, [adapter])
    assert await rt.accepts(reply)
    await save(scope.world, 1, [])
    assert not await rt.accepts(event("云栖 我的资料"), command="我的资料")
    await save(scope.world, 2, [adapter])
    assert not await rt.accepts(reply)
    assert await rt.accepts(event("今天画了什么"))


@pytest.mark.asyncio
@pytest.mark.parametrize("disable_origin", [True, False])
async def test_staged_transfer_allows_only_registration_and_single_confirmation(
    native, inbox, disable_origin
):
    """Both logins can confirm a move without granting normal intake to either role."""
    rt, cfg, event = native
    db, messages = inbox
    scope, msg, _ = messages[-1]
    origin = msg.target
    target = replace(origin, adapter="second", bot_account="other")
    adapter = SimpleNamespace(
        meta=lambda: PlatformMetadata(target.platform, "", target.adapter),
        self_id=target.bot_account,
    )
    rt.identity.accounts[target.adapter] = (adapter, target.bot_account)
    rt.context.get_platform_inst = lambda key: rt.identity.accounts[key][0]

    def stage(c):
        if disable_origin:
            off = platforms.RoleSelection(
                world=scope.world, epoch=1, revision=1, enabled=[]
            )
            platforms.save(c, [off], [], clock())
        preview = bindings.preview(c, scope.world, target, 1, "")
        return bindings.stage(
            c, scope.world, target, 1, "", ["relations"], preview["stamp"], clock()
        )

    staged = await db.write(stage)
    await rt.refresh_routes()
    register = event("云栖 登记", login=target)
    assert not rt.adapter_enabled(register, commands=True)
    assert not await rt.accepts(register, command="登记")
    await db.write(lambda c: enable(c, staged, target.adapter))
    await rt.refresh_routes()
    assert rt.adapter_enabled(register, commands=True)
    assert not rt.route(register, cfg)
    assert not await rt.accepts(register, command="我的资料")
    assert await rt.accepts(register, command="登记")
    await commands.execute(rt, register, "登记")

    def propose(c):
        contact = value(c, "SELECT id FROM contact WHERE world_id=?", (staged,))
        return mapping.propose(c, staged, scope.contact, contact, clock())

    code = await db.write(propose)
    await rt.refresh_routes()
    command = "确认映射 " + code
    assert not rt.adapter_enabled(event("云栖 登记"), commands=True)
    assert not rt.adapter_enabled(event("云栖 确认映射 invalid"), commands=True)
    other = event("云栖 " + command)
    other.message_obj.sender = MessageMember("another", "访客")
    assert not await rt.accepts(other, command=command)
    order = (origin, target) if disable_origin else (target, origin)
    for login in order:
        message = event("云栖 " + command, login=login)
        assert rt.adapter_enabled(message, commands=True)
        assert await rt.accepts(message, command=command)
        assert not await rt.accepts(message)
        await commands.execute(rt, message, command)
        if login == origin:
            assert not rt.adapter_enabled(message, commands=True)
    assert await db.read(
        lambda c: value(c, "SELECT applied FROM mapping WHERE code=?", (code,))
    )
    assert not await db.read(
        lambda c: value(c, "SELECT count(*) FROM enabled_binding WHERE state='active'")
    )
    await db.write(lambda c: bindings.activate(c, staged, 1, target, clock()))
    await rt.refresh_routes()
    assert await rt.accepts(event("你好", login=target))
    assert not await rt.accepts(event("你好"))


@pytest.mark.asyncio
async def test_cancelled_host_lookup_leaves_the_next_chat_runnable(native):
    """A cancelled host future must not terminate the only intake listener."""
    rt, cfg, event = native
    rt.air = Air(rt.db, None)
    manager = rt.context.persona_manager
    normal = manager.resolve_selected_persona
    started = asyncio.Event()
    pending = asyncio.get_running_loop().create_future()

    async def resolver(**kwargs):
        started.set()
        return await pending

    manager.resolve_selected_persona = resolver

    def feed(text):
        future = asyncio.get_running_loop().create_future()
        rt._intake.put_nowait((rt.identity.capture(event(text), cfg), future, 0))
        return future

    worker = asyncio.create_task(rt._listen())
    try:
        first = feed("刚才接到电话")
        await asyncio.wait_for(started.wait(), 1)
        pending.cancel()
        assert await asyncio.wait_for(first, 1) is None
        assert not worker.done()
        manager.resolve_selected_persona = normal
        result = await asyncio.wait_for(feed("我回来了"), 2)
        assert result and result[1].text == "我回来了"
        started.clear()
        pending = asyncio.get_running_loop().create_future()
        manager.resolve_selected_persona = resolver
        last = feed("这条在重载时中断")
        await asyncio.wait_for(started.wait(), 1)
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(worker, 1)
        assert last.done() and last.result() is None
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)


@pytest.mark.asyncio
async def test_native_empty_prefix_owns_reply_but_is_not_a_direct_mention(native, inbox):
    """A host response and an air-reading window must not compete for one question."""
    rt, cfg, event = native
    db, _ = inbox
    e = event("大家有推荐的茶吗？", "room")
    air = Air(None, None)
    for trigger, enabled, owns in [
        ("/小云", True, False),
        ("/", True, True),
        ("", False, False),
        ("", True, True),
    ]:
        cfg["provider_settings"].update(wake_prefix=trigger, enable=enabled)
        e.message_obj.message_id = uid()
        incoming = await rt.identity.resolve(rt.identity.capture(e, cfg))
        assert incoming and not incoming.wake
        scope = await db.write(lambda c, i=incoming: people.ingest(c, i, observing=True))
        assert (air.feed(scope, incoming, 4) is None) is owns
    assert not air.take(clock() + 5)


@pytest.mark.asyncio
async def test_withdrawn_fragment_cannot_train_or_reappear_from_queued_inference(
    native, inbox
):
    """Discard withdrawn inputs both before submission and while an answer is in flight."""
    rt, _, event = native
    db, messages = inbox
    scope, _, _ = messages[-1]
    await db.write(
        lambda c: (
            c.execute(
                "UPDATE world_settings SET settings=json_set(settings,'$.features',json_array('merge','analysis'))"
            ).rowcount
        )
    )
    await db.write(
        lambda c: people.consent(c, scope.world, scope.subject, "analysis", True, clock())
    )
    ctx = await db.read(lambda c: access(c, scope.world, scope.subject, clock()))
    assert ctx.allows("analysis")
    scope = replace(scope, policy=ctx.version)
    calls = []
    source = uid()

    class Local:
        async def run(self, world, kind, payload, *, check, **_):
            assert source not in pack(payload)
            await db.read(check)
            calls.append(kind)
            if len(calls) == 1:
                rt.recalled[source] = None
            return {"items": [{"ref": "m1", "kind": "preference", "value": "乌龙茶"}]}

    rt.providers = Local()
    rt.delivery = Delivery(rt)

    async def sent(key):
        e = event("我喜欢乌龙茶")
        t = Turn(
            scope,
            uid(),
            "opening",
            e.message_str,
            activation=rt.activation,
            fragments=(key,),
        )
        e.set_extra(chat.TURN, t)
        e.set_result(
            e.plain_result("那下次试试桂花乌龙吧").set_result_content_type(
                ResultContentType.LLM_RESULT
            )
        )
        await chat.after_sent(rt, e)
        assert t.handled

    worker = asyncio.create_task(rt._optional())
    try:
        await sent(source)
        await asyncio.wait_for(rt._effects.join(), 2)
        assert calls == ["relation"] and rt.errors == 0
        assert not await db.read(lambda c: value(c, "SELECT count(*) FROM proposal"))
        await sent(source)
        await asyncio.wait_for(rt._effects.join(), 2)
        assert calls == ["relation"]
        other = uid()
        await sent(other)
        await asyncio.wait_for(rt._effects.join(), 2)
        assert calls == ["relation", "relation"] and rt.errors == 0
        await db.write(lambda c: conversation.retract(c, (source,)))
        assert await db.read(lambda c: value(c, "SELECT count(*) FROM proposal")) == 1
        await db.write(lambda c: conversation.retract(c, (other,)))
        assert not await db.read(lambda c: value(c, "SELECT count(*) FROM proposal"))
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await rt.delivery.close()
