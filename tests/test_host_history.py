"""Keep proactive dialogue grounded in the verified native conversation."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

from yunqi.adapters.host_history import HostHistory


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

    asyncio.run(scenario())
