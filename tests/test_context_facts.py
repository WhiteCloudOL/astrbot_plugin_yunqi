"""Regressions for role-local dialogue, disclosure and activity changes during a request."""

import asyncio
import json
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active
from astrbot.api.message_components import At, Plain, Reply

from yunqi.adapters.directory import Directory
from yunqi.domain.core import Incoming, Target, pack, uid, zone
from yunqi.domain.persona import persona_context
from yunqi.domain.settings import Anchor, Relation, Rules, WorldConfig
from yunqi.host.chat import attach_group_identity
from yunqi.services import book, conversation, life, local_context, media, people
from yunqi.services.prompts import Prompts, prune_duplicates
from yunqi.storage.database import migrate


def local(value):
    """Read an explicit role-local minute independently of the test machine."""
    return int(
        datetime.fromisoformat(value).replace(tzinfo=zone("Asia/Shanghai")).timestamp()
    )


NOW = local("2026-12-31 00:05")


@pytest.fixture
def chat(tmp_path):
    """Create one character and two isolated audiences without an AstrBot runtime."""
    target = Target("test", "local", "instance", "bot", "stable", "云")
    prompts = Prompts()
    with closing(migrate(tmp_path / "chat.sqlite")) as db:
        w = create_active(db, target, "", "Asia/Shanghai", NOW)

        def ask(text, group=""):
            route = "GroupMessage:" + group if group else "FriendMessage:one"
            inc = Incoming(
                target, "instance:" + route, "one", "访客", group, group, uid(), NOW, text
            )
            return conversation.prepare(db, people.ingest(db, inc), inc, prompts)

        yield db, w, ask


def test_cross_midnight_and_tomorrow_are_not_an_elapsed_day(chat):
    """A remote contact must not change the role's date, schedule or outcome."""
    c, w, ask = chat
    cfg = WorldConfig(anchors=[Anchor(title="练口琴", start="12:00", end="12:30")])
    c.execute(
        "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(cfg.model_dump()), w)
    )
    person = ask("你好").scope.subject
    people.edit(
        c,
        w,
        people.Edit(contact=person, revision=1, rules=Rules(zone="America/New_York")),
        NOW,
    )
    life.event(
        c,
        w,
        life.Event(
            title="烘面包",
            start=local("2026-12-30 23:45"),
            end=NOW + 900,
            status="ongoing",
            facts="外皮金黄",
        ),
        NOW,
    )
    book.save(
        c,
        w,
        book.Book(
            title="深夜",
            body="店里只开了小灯",
            always=True,
            from_time="23:30",
            to_time="00:30",
        ),
    )
    future = life.Event(
        title="陶艺课",
        start=local("2027-01-01 22:00"),
        end=local("2027-01-01 23:00"),
        facts="已经拿到成品",
    )
    key = life.event(c, w, future, NOW)
    turn = ask("现在几点，今天和明天有什么安排？")
    assert "2026-12-31 星期四 00:05（Asia/Shanghai）" in turn.payload["clock"]
    assert "2026-12-30 23:45 至 2026-12-31 00:20" in turn.payload["life"]["when"]
    assert "2027-01-01 22:00" in str(turn.payload["calendar"])
    assert "固定安排" in str(turn.payload["calendar"])
    assert "店里只开了小灯" in turn.payload["book"]
    assert "烘面包" not in str(ask("今晚准备干嘛？").payload)
    assert "life" not in ask("我今天在做什么？").payload
    assert "成品" not in str(turn.payload) and "金黄" not in str(turn.payload)
    life.event(
        c,
        w,
        future.model_copy(update={"id": key, "revision": 1, "visibility": "private"}),
        NOW,
    )
    assert not conversation.inject(c, turn, "host", "model", NOW)


def test_role_profile_stable_context_and_selected_facts(chat):
    """Long-term traits stay stable; interests, dietary details and locations are relevant only."""
    c, w, ask = chat
    cfg = WorldConfig(
        occupation="海边陶艺师",
        personality="遇到困难不急躁",
        interests="口琴、陶艺",
        likes="咸口点心",
        diet="下午习惯喝茉莉花茶",
        home="青岸工坊二楼",
        birthday="2000-12-31",
        gender="女性",
        species="海精灵",
        age="成年",
    )
    c.execute(
        "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(cfg.model_dump()), w)
    )
    for question in (
        "我喜欢喝什么？",
        "还记得我最爱喝哪种茶吗？",
        "你上次怎么认识小张的？",
    ):
        payload = ask(question).payload
        assert not {"role_preferences", "calendar", "state"}.intersection(payload)
    assert cfg.likes in str(ask("我喜欢吃辣，你呢？").payload)
    first = ask("你好").payload
    assert first["extension"]["occupation"] == cfg.occupation
    assert first["extension"]["personality"] == cfg.personality
    assert "role_facts" not in first
    role = ask("你平时爱喝什么？").payload
    assert role["extension"] == first["extension"]
    assert role["role_facts"]["diet"] == cfg.diet
    assert "home" not in role["role_facts"]
    prune_duplicates(role, ("角色下午习惯喝茉莉花茶。",))
    assert cfg.diet not in str(role.get("role_facts"))
    assert ask("你住哪里？").payload["role_facts"]["home"] == cfg.home
    assert cfg.home not in str(ask("你住哪里？", "group").payload)
    assert "角色生日" in local_context.calendar_info(NOW, cfg)
    assert cfg.birthday not in str(ask("我的生日是什么时候？").payload)
    assert cfg.birthday not in str(ask("When is my birthday?").payload)
    assert "角色生日" not in local_context.calendar_info(
        NOW, cfg.model_copy(update={"birthday": "未知"})
    )
    material = persona_context(cfg, "人设背景事实" * 1000, limit=1600)
    assert len(material) <= 1600 and cfg.occupation in material and cfg.diet in material
    assert cfg.home not in persona_context(cfg, public=True)
    drawing = media.Drawing(title="画", scene="海岸", mode="角色肖像", revision=1)
    visual = media.scene(c, w, drawing, NOW)["fixed"]
    assert (
        cfg.species in str(visual) and cfg.gender in str(visual) and cfg.age in str(visual)
    )
    assert cfg.home not in str(visual) and cfg.birthday not in str(visual)
    assert not media.scene(c, w, drawing.model_copy(update={"mode": "作品静物"}), NOW)[
        "fixed"
    ]


def test_local_calendar_and_state_do_not_cross_into_group(chat, monkeypatch):
    """Only private role context can use a city, personal anniversary or mood note."""
    c, w, ask = chat
    monkeypatch.setattr(local_context, "snapshot", lambda now, cfg: {"天气": "甲市有雨"})
    life.note(c, w, life.Note(kind="mood", title="感受", body="有点紧张", at=NOW - 15))
    life.note(
        c, w, life.Note(kind="anniversary", title="初次登台", at=local("2025-12-31 00:03"))
    )
    life.note(
        c,
        w,
        life.Note(kind="anniversary", title="下月纪念日", at=local("2025-01-25 08:00")),
    )
    life.event(
        c,
        w,
        life.Event(title="公开展", visibility="public", start=NOW + 60, end=NOW + 360),
        NOW,
    )
    life.event(c, w, life.Event(title="内部排练", start=NOW + 420, end=NOW + 900), NOW)
    life.event(
        c,
        w,
        life.Event(title="私人会面", visibility="private", start=NOW + 960, end=NOW + 1020),
        NOW,
    )
    text = "今天是什么日子，天气、心情和日程怎么样？"
    private = ask(text)
    result = conversation.inject(c, private, "host", "model", NOW)
    assert result.startswith("云栖本轮参考资料") and not conversation.inject(
        c, private, "host", "model", NOW
    )
    hidden = ("有点紧张", "初次登台", "甲市有雨", "内部排练")
    assert all(item in result for item in hidden)
    assert "私人会面" not in result and "下月纪念日" not in result
    assert "甲市有雨" not in str(ask("明天天气怎么样？").payload)
    public = str(ask(text, group="甲").payload)
    assert "公开展" in public and all(item not in public for item in (*hidden, "私人会面"))


def test_ambient_dialogue_context_is_bounded_and_optional(chat):
    """Ordinary replies use current role facts without leaking private activities."""
    c, w, ask = chat
    cfg = WorldConfig(
        interests="吹口琴",
        likes="咸口点心",
        personality="遇事从容",
        voice="自然口语",
        examples="先听再回应",
        persona_hint=True,
    )
    c.execute(
        "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(cfg.model_dump()), w)
    )
    event = life.Event(
        title="内部排练", start=NOW + 30, end=NOW + 90, visibility="character"
    )
    ident = life.event(c, w, event, NOW)
    life.event(
        c,
        w,
        life.Event(title="公开展览", start=NOW + 120, end=NOW + 300, visibility="public"),
        NOW,
    )
    private = ask("你好呀")
    assert private.payload["role_preferences"]["interests"] == cfg.interests
    assert private.payload["extension"]["personality"] == cfg.personality
    assert private.payload["style_example"] == cfg.examples
    assert "state" in private.payload and "clock" in private.payload
    assert "内部排练" in str(private.payload["calendar"])
    group = ask("你好呀", group="讨论组")
    assert "公开展览" in str(group.payload["calendar"])
    assert "内部排练" not in str(group.payload) and "state" not in group.payload
    life.event(
        c,
        w,
        event.model_copy(update={"id": ident, "revision": 1, "visibility": "private"}),
        NOW,
    )
    body = conversation.inject(c, private, "host", "model", NOW)
    assert body and "吹口琴" in body and "内部排练" not in body
    cfg = cfg.model_copy(
        update={"chat_life_context": False, "chat_preference_context": False}
    )
    c.execute(
        "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(cfg.model_dump()), w)
    )
    payload = ask("你好呀").payload
    assert not {"calendar", "clock", "state", "role_preferences"}.intersection(payload)


def test_relationship_is_scoped_and_serious_tasks_stay_focused(chat):
    """Courtesy can change with a relationship, but never authorize its disclosure elsewhere."""
    c, w, ask = chat
    question = "我们现在是什么关系？"
    initial = ask(question)
    person = initial.scope.subject
    people.edit(
        c,
        w,
        people.Edit(
            contact=person,
            revision=1,
            relation=Relation(
                template="一起做手工的伙伴", familiarity=90, trust=90, shared=75
            ),
        ),
        NOW,
    )
    close = ask(question)
    assert (
        "初识" in initial.payload["relationship"]
        and "亲近" in close.payload["relationship"]
    )
    assert "一起做手工的伙伴" in close.payload["relationship"]
    assert "一起做手工的伙伴" not in str(ask(question, group="甲").payload)
    assert not {"calendar", "clock", "state", "relationship", "locale"}.intersection(
        ask("帮我调试明天日程的代码").payload
    )
    people.consent(c, w, person, "relation", False, NOW)
    assert "relationship" not in ask(question).payload


def test_serious_task_uses_role_voice_without_unrelated_life_facts(chat):
    """An explicit technical request keeps the saved persona's expression style."""
    c, w, ask = chat
    cfg = WorldConfig(
        personality="态度平和",
        voice="清晰口语，复杂问题分段细讲",
        examples="先给重点，再说原因",
        home="角色私下住处",
        interests="陶艺",
    )
    c.execute(
        "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(cfg.model_dump()), w)
    )
    turn = ask("详细解释这段代码")
    assert turn.stage == "task"
    assert turn.payload["extension"] == {
        "personality": cfg.personality,
        "voice": cfg.voice,
        "examples": cfg.examples,
    }
    assert "完整说明" in str(turn.payload["style"])
    assert cfg.home not in str(turn.payload) and cfg.interests not in str(turn.payload)


def test_followup_requires_confirmed_history_and_tracks_a_new_step(chat):
    """A vague follow-up follows the last confirmed project, across changing titles."""
    c, w, ask = chat
    scope = ask("你好").scope
    project = life.project(c, w, life.Project(title="陶杯"), NOW)
    first = life.event(
        c,
        w,
        life.Event(
            title="修整泥坯",
            start=NOW - 7200,
            end=NOW - 7000,
            status="finished",
            project=project,
            facts="杯口已经修圆",
        ),
        NOW,
    )
    life.event(
        c,
        w,
        life.Event(
            title="调配底釉",
            start=NOW - 180,
            end=NOW - 90,
            status="finished",
            project=project,
            facts="青色试片已经调好",
        ),
        NOW,
    )
    life.event(
        c,
        w,
        life.Event(
            title="准备装窑",
            start=NOW + 60,
            end=NOW + 600,
            project=project,
            facts="尚未发生的结果",
        ),
        NOW,
    )
    c.execute(
        "INSERT INTO audience_progress VALUES(?,?,?,'submitted',?)",
        (w, scope.audience, first, NOW - 6800),
    )
    assert "life" not in ask("后来呢？").payload
    c.execute(
        "UPDATE audience_progress SET stage='confirmed' WHERE audience_id=?",
        (scope.audience,),
    )
    turn = ask("后来呢？")
    assert turn.payload["life"]["fact"] == "青色试片已经调好"
    assert turn.payload["previous_progress"]["activity"] == "修整泥坯"
    assert "尚未发生" not in str(turn.payload)
    assert "life" not in ask("后来呢？", group="讨论组").payload
    assert "修整泥坯" not in str(ask("今天修整泥坯了吗？").payload)
    c.execute(
        "INSERT INTO audience_experience VALUES(?,?,?,'declined',?)",
        (w, scope.contact, project, NOW),
    )
    assert "life" not in ask("后来呢？").payload


def test_completed_activity_deduplicates_only_the_same_timeline_entry():
    """A repeated title on another day must not suppress a local outcome."""
    life = dict(
        stage="finished",
        activity="磨杯子",
        fact="蓝色釉面",
        when="2026-12-20 10:00 至 11:00",
    )
    payload = {"life": life}
    block = "【角色自身生活事实（source_kind=partner_role_life）】\n- 2026-12-19T11:00+08:00 event：磨杯子 蓝色釉面"
    prune_duplicates(payload, (block,))
    assert life["fact"] == "蓝色釉面"
    prune_duplicates(payload, (block.replace("12-19", "12-20"),))
    assert "fact" not in life and "activity" not in life and life["when"].endswith("11:00")


def test_user_identity_follows_account_across_nickname_changes(chat):
    """Different accounts with the same name must not inherit each other's profile."""
    c, _, _ = chat
    target = Target("test", "local", "instance", "bot", "stable", "云")
    prompts = Prompts()

    def prepare(user, name, at):
        inc = Incoming(
            target,
            "instance:FriendMessage:" + user,
            user,
            name,
            "",
            "",
            uid(),
            at,
            "你还认识我吗？",
        )
        scope = people.ingest(c, inc)
        return scope, conversation.prepare(c, scope, inc, prompts)

    first, turn = prepare("123456789", "小云", NOW + 1)
    other, another = prepare("987654321", "小云", NOW + 2)
    renamed, later = prepare("123456789", "新昵称", NOW + 3)
    assert first.person == renamed.person != other.person
    assert turn.payload["identity"]["sender"] == {
        "user_id": "123456789",
        "nickname": "小云",
    }
    assert another.payload["identity"]["sender"]["user_id"] == "987654321"
    assert later.payload["identity"]["sender"] == {
        "user_id": "123456789",
        "nickname": "新昵称",
    }
    injected = conversation.inject(c, later, "host", "model", NOW + 3)
    assert "123456789" in injected and "987654321" not in injected
    assert "不同 ID 即使同名" in injected


@pytest.mark.asyncio
async def test_native_group_reply_identifies_current_sender_without_recording_intake():
    extras = {}
    event = SimpleNamespace(
        unified_msg_origin="local:GroupMessage:group",
        get_group_id=lambda: "group",
        is_stopped=lambda: False,
        get_extra=extras.get,
        set_extra=extras.__setitem__,
        get_messages=lambda: [At(qq="bot"), Plain("一位成员已退出本群")],
        get_platform_name=lambda: "test",
        get_platform_id=lambda: "local",
        get_self_id=lambda: "bot",
        get_sender_id=lambda: "group-notifier",
        get_sender_name=lambda: "通知助手",
    )
    runtime = SimpleNamespace(
        enabled=True, context=SimpleNamespace(get_config=lambda _: {"plugin_set": ["*"]})
    )
    request = SimpleNamespace(extra_user_content_parts=[])
    await attach_group_identity(runtime, event, request)
    await attach_group_identity(runtime, event, request)
    assert len(request.extra_user_content_parts) == 1
    part = request.extra_user_content_parts[0]
    context = json.loads(part.text.splitlines()[-1])
    assert context["self"]["user_id"] == "bot"
    assert context["sender"]["user_id"] == "group-notifier"
    assert context["mentioned_users"] == [{"user_id": "bot"}]
    assert part._no_save


@pytest.mark.asyncio
@pytest.mark.parametrize("ambiguous_quote", [False, True])
async def test_onebot_quote_and_group_owner_are_independent_of_nicknames_and_other_bots(
    ambiguous_quote,
):
    extras = {}
    runtime = SimpleNamespace(
        enabled=True, context=SimpleNamespace(get_config=lambda _: {"plugin_set": ["*"]})
    )
    runtime.directory = Directory(runtime)
    lookups = []

    async def group():
        lookups.append(True)
        return SimpleNamespace(
            group_id="200",
            group_owner="101",
            members=[SimpleNamespace(user_id="101", nickname="同名")],
        )

    event = SimpleNamespace(
        unified_msg_origin="local:GroupMessage:200",
        get_group_id=lambda: "200",
        get_group=group,
        is_stopped=lambda: False,
        get_extra=extras.get,
        set_extra=extras.__setitem__,
        get_messages=lambda: [
            Reply(id="42", sender_id="300", chain=[Plain("这只是上一轮的设定")]),
            Plain("群主是谁？"),
        ],
        get_platform_name=lambda: "aiocqhttp",
        get_platform_id=lambda: "local",
        get_self_id=lambda: "300",
        get_sender_id=lambda: "102",
        get_sender_name=lambda: "同名",
        message_obj=SimpleNamespace(
            raw_message={
                "self_id": 300,
                "group_id": 200,
                "sender": {"user_id": 102, "role": "member"},
            }
        ),
    )
    req = SimpleNamespace(
        extra_user_content_parts=[SimpleNamespace(text="云栖本轮参考资料")],
        contexts=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "她参加了群里的故事接龙吗 [MSG_ID:-104532879]",
                    },
                    {"type": "text", "text": "不相关的旧记忆", "_no_save": True},
                ],
            },
            {"role": "assistant", "content": "大家在讨论原创角色"},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "internal"},
                    {"type": "text", "text": "这只是上一轮的设定"},
                ],
            },
            {"role": "user", "content": "在引用之后的其他话题"},
        ],
    )
    if ambiguous_quote:
        req.contexts.append({"role": "assistant", "content": "这只是上一轮的设定"})
    original_history = json.dumps(req.contexts)
    await attach_group_identity(runtime, event, req)
    part = req.extra_user_content_parts[-1]
    result = json.loads(part.text.splitlines()[-1])
    assert result["group_owner"] == {"user_id": "101", "nickname": "同名"}
    assert result["sender_is_group_owner"] is False
    assert result["sender"]["group_role"] == "member"
    assert result["quoted_message"]["role"] == "assistant"
    assert result["quoted_message"]["text"] == "这只是上一轮的设定"
    if ambiguous_quote:
        assert "dialogue_before_quote" not in result
    else:
        assert result["dialogue_before_quote"] == [
            {"role": "user", "text": "她参加了群里的故事接龙吗"},
            {"role": "assistant", "text": "大家在讨论原创角色"},
        ]
    assert json.dumps(req.contexts) == original_history
    assert part._no_save
    assert await runtime.directory.lookup_group_owner(event) == result["group_owner"]
    assert len(lookups) == 1
    assert not runtime.directory.group_owner("local", "301", "200")
    assert not runtime.directory.group_owner("local", "300", "201")

    event.get_sender_id = lambda: "101"
    event.message_obj.raw_message["sender"] = {"user_id": 101, "role": "owner"}
    assert runtime.directory.observe_group_owner(event) == "owner"
    assert runtime.directory.group_owner("local", "300", "200")["user_id"] == "101"


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["member", "invalidate", "new_owner"])
async def test_stale_group_owner_response_does_not_replace_newer_evidence(change):
    """A delayed member-list lookup must yield to a current, verified owner or demotion."""
    pending, release = asyncio.Event(), asyncio.Event()
    directory = Directory(SimpleNamespace(enabled=True))

    async def group():
        pending.set()
        await release.wait()
        return SimpleNamespace(group_id="200", group_owner="101", members=[])

    sender = {"user_id": 102, "role": "member"}
    event = SimpleNamespace(
        get_platform_name=lambda: "aiocqhttp",
        get_platform_id=lambda: "local",
        get_self_id=lambda: "300",
        get_group_id=lambda: "200",
        get_group=group,
        get_sender_id=lambda: str(sender["user_id"]),
        get_sender_name=lambda: "读者",
        message_obj=SimpleNamespace(
            raw_message={"self_id": 300, "group_id": 200, "sender": sender}
        ),
    )
    lookup = asyncio.create_task(directory.lookup_group_owner(event))
    await asyncio.wait_for(pending.wait(), 3)
    expected = {}
    if change == "invalidate":
        directory.invalidate()
    else:
        if change == "member":
            sender.update(user_id=101, role="member")
        else:
            sender.update(user_id=103, role="owner")
            expected = {"user_id": "103", "nickname": "读者"}
        directory.observe_group_owner(event)
    release.set()
    assert await lookup == expected
    assert directory.group_owner("local", "300", "200") == expected
