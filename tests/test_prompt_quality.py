"""Regression cases for the actual role and evidence submitted to a model."""

import json
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.domain.core import Incoming, Target, pack, uid, zone
from yunqi.domain.decisions import interest
from yunqi.domain.policy import access
from yunqi.domain.settings import Profile, WorldConfig
from yunqi.services import conversation, life, people, planner
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database, migrate

ROLE = Target("demo", "local", "bot", "account", "role", "小云")
TZ = "Asia/Shanghai"
NOW = int(datetime(2026, 12, 7, 12, tzinfo=zone(TZ)).timestamp())


def test_injection_confines_personal_context_and_matches_whole_topics(tmp_path):
    """A third party's age or an unrelated English word must not select role facts."""
    with closing(migrate(tmp_path / "chat.sqlite")) as db:
        w = create_active(db, ROLE, "", TZ, NOW)
        cfg = WorldConfig(
            age="二十一岁",
            aliases="小朵、云朵",
            birthday="四月八日",
            voice="语气：轻松\n私聊专属称呼：只叫小熊\n会说晚安小星星",
        )
        db.execute("UPDATE world_settings SET settings=?", (pack(cfg.model_dump()),))
        prompts = Prompts()

        def ask(text, group="g"):
            route = f"GroupMessage:{group}" if group else "FriendMessage:alice"
            inc = Incoming(
                ROLE, f"bot:{route}", "alice", "甲", group, group, uid(), NOW, text
            )
            turn = conversation.prepare(db, people.ingest(db, inc), inc, prompts)
            return conversation.inject(db, turn, "host", "model", NOW)

        for text in ("小满今年几岁？", "你知道小满的生日吗？", "帮我写一份项目报告"):
            body = ask(text)
            assert (
                "晚安小星星" not in body
                and cfg.age not in body
                and cfg.birthday not in body
            )
        assert cfg.age in ask("小朵今年几岁？")
        assert cfg.birthday in ask("小云的生日是几月几号？")
        life.event(
            db,
            w,
            life.Event(
                title="陶杯",
                start=NOW - 600,
                end=NOW - 240,
                status="finished",
                facts="杯耳已经修整好",
            ),
            NOW,
        )
        assert "杯耳已经修整好" in ask("小朵的陶杯做完了吗", "")
        assert "杯耳已经修整好" not in ask("小满的陶杯做完了吗", "")
        private = ask("你好", "")
        assert "晚安小星星" in private and "peer_followup" not in private
        who = people.ingest(
            db, Incoming(ROLE, "bot:FriendMessage:alice", "alice", "甲", "", "", uid(), NOW)
        )
        ctx = access(db, w, who.contact, NOW)
        people.edit(
            db,
            w,
            people.Edit(
                contact=who.contact,
                revision=ctx.contact["revision"],
                profile=Profile(interest=["AI"]),
            ),
            NOW,
        )
        ctx = access(db, w, who.contact, NOW)
        assert not interest(db, ctx, None, "painting")[1]
        assert not conversation.related("painting", "AI")
        assert interest(db, ctx, None, "学ai画画")[1] and conversation.related(
            "学AI画画", "AI"
        )


@pytest.mark.asyncio
async def test_weekly_recap_keeps_late_days_and_protects_public_plans(tmp_path):
    """An active Monday should not displace a Sunday's progress or leak private notes."""
    db = Database(tmp_path)
    await db.open()
    prompts = Prompts()
    config = WorldConfig(
        home="晴海楼三层",
        plan_visibility="public",
        diet="爱吃草莓",
        plan_preference="周二要留出排练时间",
    )

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW)
        c.execute("UPDATE world_settings SET settings=?", (pack(config.model_dump()),))
        for i in range(31):
            start = NOW - 6 * 86400 + i * 300
            life.event(
                c,
                w,
                life.Event(
                    title=f"整理草稿{i}", start=start, end=start + 240, status="finished"
                ),
                NOW,
            )
        life.event(
            c,
            w,
            life.Event(
                title="最后一页装订好", start=NOW - 120, end=NOW - 15, status="finished"
            ),
            NOW,
        )
        return w

    async def run(_world, slot, fields, **kwargs):
        request = prompts.compile(
            slot,
            fields,
            {k: (v, 0) for k, v in prompts.default.items()},
            persona=kwargs["persona"],
        )
        if slot == "plan":
            assert config.home not in request.dynamic and "私密信息" not in request.dynamic
            assert (
                config.diet in request.dynamic and config.plan_preference in request.dynamic
            )
            assert "当前状态" not in request.dynamic
            return {
                "items": [
                    {
                        "start": f"{hour:02}:00",
                        "end": f"{hour + 1:02}:00",
                        "activity": f"练习曲目 {hour}",
                        "project": None,
                    }
                    for hour in range(8, 22)
                ]
            }
        entries = json.loads(request.dynamic)["events"]
        assert len(entries) == 30 and entries[0]["when"].startswith("2026-12-01")
        assert (
            entries[-1]["when"].startswith("2026-12-07")
            and entries[-1]["milestone"] == "最后一页装订好"
        )
        return {"text": "最后一页装订好了。", "refs": [entries[-1]["ref"]]}

    try:
        world = await db.write(seed)
        service = planner.Planner(
            db,
            SimpleNamespace(run=run),
            SimpleNamespace(persona=lambda _: "爱听口琴\n【私聊】\n仅自己知道的私密信息"),
            now=lambda: NOW,
        )
        assert (await service.run(world, 1, "diary", {"week": True}, ""))["id"]
        assert (await service.run(world, 1, "plan", {"date": NOW + 86400}, ""))[
            "count"
        ] == 14
    finally:
        await db.close()


def test_prompt_budget_keeps_real_title_and_custom_instructions():
    """Display labels can be removed, but generated book titles must remain required."""
    prompts = Prompts()
    active = {key: (text, 0) for key, text in prompts.default.items()}
    schema = json.loads(prompts.grammar["persona_books"])
    book = schema["$defs"]["GeneratedPersonaBook"]
    assert "title" in book["required"]
    assert book["properties"]["title"]["$ref"] == "#/$defs/Title"
    assert schema["$defs"]["Title"]["type"] == "string"
    active["memory_followup"] = ("只问练习近况。", 3)
    request = prompts.compile(
        "memory_followup",
        prompts.examples["memory_followup"]["input"],
        active,
        persona="说话很轻",
    )
    assert request.version == 3 and "只问练习近况" in request.fixed
    assert "说话很轻" in request.dynamic and "说话很轻" not in request.fixed


def test_earlier_disclosure_defaults_do_not_override_custom_relationship_stages():
    """Upgrade only the shipped advice on the original relationship stage."""
    default = WorldConfig()
    stages = default.model_dump()["stages"]
    stages[0]["disclosure"] = "先分享具体进展，不倾诉私密烦恼"
    stages[1]["disclosure"] = stages[0]["disclosure"]
    stages[2]["disclosure"] = "一起聊正在学的新东西"
    migrated = WorldConfig(stages=stages)
    assert migrated.stages[0].disclosure == default.stages[0].disclosure
    assert migrated.stages[1].disclosure == stages[1]["disclosure"]
    assert migrated.stages[2].disclosure == stages[2]["disclosure"]
    assert WorldConfig.model_validate(migrated.model_dump()) == migrated
