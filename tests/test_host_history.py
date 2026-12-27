"""Keep proactive dialogue grounded in the verified native conversation."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

from astrbot.api.message_components import Image, Plain
from astrbot.core.db.sqlite import SQLiteDatabase

from yunqi.adapters.host_history import HostHistory
from yunqi.domain.core import Target
from yunqi.domain.expression import Spoken
from yunqi.domain.segments import Segment
from yunqi.services.delivery import MessagePlan


def test_recent_dialogue_uses_selected_scope_and_only_plain_authorized_messages():
    async def scenario():
        origin = "default:FriendMessage:example"
        snapshot = SimpleNamespace(
            conversation=SimpleNamespace(
                umo=origin, conversation_id="session", persona_id="role"
            ),
            entries=[
                {"message": {"role": "user", "content": "上次的陶艺作品还没做好"}},
                {
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "等完成了再聊聊釉色"}],
                    }
                },
                {"message": {"role": "user", "content": "密码不要分享"}},
                {
                    "status": "cancelled",
                    "message": {"role": "assistant", "content": "未投递"},
                },
                {"message": {"role": "user", "content": "插入资料", "_no_save": True}},
                {
                    "message": {
                        "role": "assistant",
                        "content": "调用前言",
                        "tool_calls": [{}],
                    }
                },
                {
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "think", "text": "private"}],
                    }
                },
            ],
        )

        async def current(umo):
            return "session"

        async def read(cid):
            return snapshot

        context = SimpleNamespace(
            conversation_manager=SimpleNamespace(get_curr_conversation_id=current),
            get_db=lambda: SimpleNamespace(conversation_store=SimpleNamespace(read=read)),
        )
        service = HostHistory(context)
        assert await service.recent(origin, "role") == [
            ("对方", "上次的陶艺作品还没做好"),
            ("角色", "等完成了再聊聊釉色"),
        ]
        assert await service.recent(origin, "other") == []
        assert await service.recent("default:GroupMessage:other", "role") == []
        snapshot.conversation.persona_id = None
        assert await service.recent(origin, "role") == []
        assert await service.recent(origin, "role", allow_unassigned=True) == [
            ("对方", "上次的陶艺作品还没做好")
        ]

    asyncio.run(scenario())


def test_group_history_preserves_sender_id_and_current_cutoff():
    async def scenario():
        platform, origin = "default", "default:GroupMessage:example"

        def record(id, sender, name):
            return SimpleNamespace(
                id=id,
                created_at=datetime(2026, 12, 20, tzinfo=UTC),
                sender_id=sender,
                sender_name=name,
                platform_id=platform,
                user_id=origin,
                content={
                    "type": "user",
                    "message": [{"type": "plain", "text": f"消息{id}"}],
                },
            )

        async def get(**kwargs):
            return [
                record(1, "100", "同名"),
                record(2, "200", "同名"),
                record(3, "100", "改名"),
                record(4, "100", "改名"),
                record(5, "200", "同名"),
            ]

        service = HostHistory(
            SimpleNamespace(message_history_manager=SimpleNamespace(get=get))
        )
        history = await service.group_recent(platform, origin, 4, "100")
        assert [item["sender"]["user_id"] for item in history] == ["100", "200", "100"]
        assert [item["sender"]["nickname"] for item in history] == ["同名", "同名", "改名"]
        assert await service.group_recent(platform, origin, 4, "200") == []
        assert await service.group_recent(platform, origin, 999, "100") == []
        withdrawn = int(record(2, "200", "同名").created_at.timestamp())
        assert await service.group_recent(platform, origin, 4, "100", after=withdrawn) == []

    asyncio.run(scenario())


def test_proactive_delivery_appends_confirmed_assistant_content_once(tmp_path):
    """Use the native event store, so a subsequent host request sees only sent content."""

    async def scenario():
        db = SQLiteDatabase(str(tmp_path / "host.db"))
        await db.initialize()
        selected = {}

        async def current(umo):
            return selected.get(umo)

        async def new(umo, *, persona_id):
            conv = await db.conversation_store.create(
                umo=umo, platform_id="default", persona_id=persona_id
            )
            selected[umo] = conv.conversation_id
            return conv.conversation_id

        service = HostHistory(
            SimpleNamespace(
                get_db=lambda: db,
                conversation_manager=SimpleNamespace(
                    get_curr_conversation_id=current, new_conversation=new
                ),
            )
        )
        origin = "default:FriendMessage:one"
        group = "default:GroupMessage:group"
        cid = await new(origin, persona_id="role")
        unrelated = await new("default:FriendMessage:other", persona_id="other")
        try:
            destination = await service.proactive_destination(origin, "role")
            assert destination and destination.cid == cid
            assert await service.proactive_destination(origin, "other") is None
            plan = MessagePlan(
                ident="outreach",
                target=Target("local", "aiocqhttp", "default", "bot", "role-id", "role"),
                epoch=1,
                umo=origin,
                group="",
                sender="",
                ctx=None,
                profile=None,
                scene="active",
                job="job",
                parts=[
                    Segment(
                        "text",
                        [Plain("杯子做好了")],
                        spoken=Spoken("杯子做好了", "杯子做好了"),
                        status="submitted",
                    ),
                    Segment(
                        "voice",
                        [],
                        spoken=Spoken("杯子做好了", "杯子做好了"),
                        copy=True,
                        status="submitted",
                    ),
                    Segment("image", [Image(file="unread.png")], status="submitted"),
                    Segment(
                        "text",
                        [Plain("还没发送")],
                        spoken=Spoken("还没发送", "还没发送"),
                        status="cancelled",
                    ),
                ],
            )
            assert plan.submitted_dialogue == "杯子做好了\n[发送了图片]"
            assert await service.append_proactive(
                destination, plan.ident, plan.submitted_dialogue
            )
            assert await service.append_proactive(
                destination, plan.ident, plan.submitted_dialogue
            )
            snapshot = await db.conversation_store.read(cid)
            assert snapshot.messages == [
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": plan.submitted_dialogue}],
                }
            ]
            assert (await db.conversation_store.read(unrelated)).messages == []
            await new(origin, persona_id="role")
            assert not await service.append_proactive(destination, "changed", "旧会话")
            assert (await db.conversation_store.read(cid)).messages == snapshot.messages
            assert await service.proactive_destination(group, "role") is not None
            group_destination = await service.proactive_destination(group, "role")
            assert not group_destination.cid
            assert await service.append_proactive(
                group_destination, "group-job", "大家晚上好"
            )
            group_snapshot = await db.conversation_store.read(selected[group])
            assert group_snapshot.conversation.persona_id == "role"
            assert group_snapshot.messages == [
                {"role": "assistant", "content": [{"type": "text", "text": "大家晚上好"}]}
            ]
        finally:
            await db.engine.dispose()

    asyncio.run(scenario())
