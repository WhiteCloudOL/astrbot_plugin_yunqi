"""Habits require recent, independent evidence from the same role."""

import asyncio
from contextlib import closing
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.domain.core import Conflict, Incoming, Target, pack, uid, zone
from yunqi.domain.outputs import Outcome, parse
from yunqi.services import (
    conversation,
    habits,
    life,
    people,
    planner,
    project_ideas,
)
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database, migrate, value

ROLE = Target("test", "local", "instance", "bot", "stable", "云")
TZ = "Asia/Shanghai"
NOW = int(datetime(2026, 12, 31, 21, 58, tzinfo=zone(TZ)).timestamp())
DAY = 86400
TEA = "收泥后泡乌龙"


def _step(
    c,
    w,
    end,
    text=TEA,
    *,
    visibility="public",
    change="advance",
    edit=None,
    result="已收好陶泥",
):
    activity = life.Event(title="收拾陶泥", start=end - 600, end=end, visibility=visibility)
    ident = life.event(
        c,
        w,
        activity,
        end - 900,
        automatic=True,
        outcome=Outcome(result=result, habit=text, change=change),
    )
    if edit:
        revised = activity.model_copy(update={"id": ident, "revision": 1, **edit})
        life.event(c, w, revised, end - 800)
    life.advance(c, end)
    return ident


def test_distinct_local_dates_and_completed_unedited_steps_only(tmp_path):
    """One local day, a postponed activity, edits and private evidence cannot tip the count."""
    with closing(migrate(tmp_path / "habits.sqlite")) as c:
        w = create_active(c, ROLE, "", TZ, NOW - 16 * DAY)
        _step(c, w, NOW - 14 * DAY)
        _step(c, w, NOW - 13 * DAY)
        _step(c, w, NOW - 12 * DAY, change="delay")
        _step(c, w, NOW - 11 * DAY, edit={"status": "cancelled"})
        _step(c, w, NOW - 10 * DAY, edit={"locked": True})
        _step(c, w, NOW - 9 * DAY, visibility="private")
        _step(c, w, NOW - 8 * DAY, "收泥后泡红茶")
        _step(c, w, NOW - 7 * DAY, result="收好了陶泥，但没泡乌龙。")
        # Both sides of this local midnight are on the same UTC date.
        midnight = life._stamp(date(2026, 12, 31), "00:00", TZ)
        _step(c, w, midnight - 2100)
        _step(c, w, midnight - 900)
        _step(c, w, midnight - 300)
        assert not habits.recent(c, w, NOW)
        _step(c, w, midnight + 300, visibility="character")
        assert habits.recent(c, w, NOW) == TEA
        assert not habits.recent(c, w, NOW, public=True)
        _step(c, w, NOW, TEA + "。", change="complete")
        assert habits.recent(c, w, NOW, public=True) == TEA
        assert not habits.recent(c, w, NOW, for_day=date(2027, 1, 1))
        assert not habits.recent(c, w, NOW + DAY)
        other = Target("test", "local", "instance", "bot", "other", "月")
        alternate = create_active(c, other, "", TZ, NOW)
        assert not habits.recent(c, alternate, NOW)


def test_manual_material_and_sensitive_suggestions_take_precedence(tmp_path):
    """A temporary trend cannot override authored preferences or preserve old linked notes."""
    with closing(migrate(tmp_path / "habits.sqlite")) as c:
        w = create_active(c, ROLE, "", TZ, NOW - 4 * DAY)
        for ago in (3, 2, 1):
            at = NOW - ago * DAY
            ident = _step(c, w, at)
            _step(c, w, at + 900, "午后喝咖啡")
            _step(c, w, at + 1800, "私聊收集手机号")
            _step(c, w, at + 2700, "暂无习惯")
            _step(c, w, at + 3600, "今天临时加班")
        assert not value(c, "SELECT count(*) FROM life_note WHERE kind='habit'")
        life.note(c, w, life.Note(kind="habit", title=TEA, ref=ident, at=at))
        assert habits.recent(c, w, NOW) == "午后喝咖啡"
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (pack({"diet": "从不喝咖啡"}), w),
        )
        assert habits.recent(c, w, NOW) == TEA
        life.note(c, w, life.Note(kind="habit", title=TEA, at=NOW, expires_at=NOW + 60))
        assert not habits.recent(c, w, NOW)
        assert habits.recent(c, w, NOW + 60) == TEA


def test_chat_requires_a_relevant_question_and_rechecks_public_evidence(tmp_path):
    """Do not answer about a user, unrelated topic or group with private role habits."""
    prompts = Prompts()
    with closing(migrate(tmp_path / "habits.sqlite")) as c:
        w = create_active(c, ROLE, "", TZ, NOW - 4 * DAY)

        def ask(text, group=""):
            route = "GroupMessage:" + group if group else "FriendMessage:one"
            inc = Incoming(
                ROLE, "instance:" + route, "one", "访客", group, group, uid(), NOW, text
            )
            return conversation.prepare(c, people.ingest(c, inc), inc, prompts)

        _step(c, w, NOW - 3 * DAY)
        _step(c, w, NOW - 2 * DAY)
        _step(c, w, NOW - DAY, visibility="character")
        question = "你最近有什么新习惯？"
        assert ask(question).payload["recent_habit"] == TEA
        assert "recent_habit" not in ask(question, "小组").payload
        for casual in ("最近收工后会做些什么？", "你平常都做点啥呀", "你一般忙完会干嘛？"):
            assert ask(casual).payload.get("recent_habit") == TEA, casual
            assert "recent_habit" not in ask(casual, "小组").payload
        for text in (
            "早呀",
            "你平时几点睡？",
            "日常打卡",
            "你平时睡前会做什么？",
            "你每天早上干什么？",
            "小张最近收工后会做些什么？",
            "你觉得我忙完会干嘛？",
            "你明天下班后做些什么？",
            "我最近收工后一般做什么？",
            "你收工后要做什么项目？",
            "帮我制定日常作息",
            "我最近养成了早睡的习惯",
            "你有熬夜的习惯吗？",
            "翻译：你有什么习惯？",
            "What are my habits?",
        ):
            assert "recent_habit" not in ask(text).payload, text
        _step(c, w, NOW)
        public = ask("你平时也泡乌龙吗？", "小组")
        assert TEA in conversation.inject(c, public, "host", "model", NOW)
        for option in ("chat_life_context", "chat_preference_context"):
            c.execute(
                "UPDATE world_settings SET settings=? WHERE world_id=?",
                (pack({option: False}), w),
            )
            assert "recent_habit" not in ask(question).payload
        c.execute("UPDATE world_settings SET settings='{}' WHERE world_id=?", (w,))
        stale = ask(question)
        life.note(c, w, life.Note(kind="habit", title="不喝乌龙", at=NOW))
        assert TEA not in conversation.inject(c, stale, "host", "model", NOW)


def test_planning_rechecks_sources_and_does_not_reinforce_its_own_hint(tmp_path):
    """Neither a supplied trend nor a user's suggestion is new habit evidence."""
    prompts = Prompts()

    def seed(c):
        w = create_active(c, ROLE, "", TZ, NOW - 4 * DAY)
        for ago in (3, 2, 1):
            _step(c, w, NOW - ago * DAY)
        life.project(c, w, life.Project(title="陶杯"), NOW)
        inc = Incoming(
            ROLE,
            "instance:FriendMessage:one",
            "one",
            "访客",
            "",
            "",
            uid(),
            NOW,
            "陶杯下次试试青白釉吧",
        )
        turn = conversation.prepare(c, people.ingest(c, inc), inc, prompts)
        conversation.sent(c, turn, "好呀，我下次就试试青白釉。", NOW)
        return w

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(seed)
            invalidate = True

            async def generate(_world, slot, fields, **kwargs):
                assert slot == "plan"
                active = await db.read(lambda c: prompts.active(c, w))
                request = prompts.compile(slot, fields, active, persona=kwargs["persona"])
                assert '"habit"' in request.fixed
                assert request.dynamic.count(TEA) == 1
                assert "青白釉" in request.dynamic
                if invalidate:
                    await db.write(
                        lambda c: life.note(
                            c, w, life.Note(kind="habit", title=TEA, at=NOW)
                        )
                    )
                response = {
                    "items": [
                        {
                            "project": "p1",
                            "activity": "给陶杯试釉",
                            "start": "22:00",
                            "end": "22:15",
                            "outcome": {"result": "刷上了青白釉", "habit": "陶杯用青白釉"},
                        },
                        {
                            "project": None,
                            "activity": "收拾陶泥",
                            "start": "22:15",
                            "end": "22:30",
                            "outcome": {"result": "收拾好了", "habit": TEA + "。"},
                        },
                        {
                            "project": None,
                            "activity": "练毛笔字",
                            "start": "22:30",
                            "end": "23:00",
                            "outcome": {
                                "result": "练完字，顺手洗笔",
                                "habit": "练字后洗笔",
                            },
                        },
                    ]
                }
                return parse(slot, pack(response), fields)

            process = planner.Planner(db, SimpleNamespace(run=generate), now=lambda: NOW)
            with pytest.raises(Conflict, match="习惯"):
                await process.run(w, 1, "plan", {}, "")
            invalidate = False
            await db.write(
                lambda c: c.execute("DELETE FROM life_note WHERE kind='habit'").rowcount
            )
            result = await process.run(w, 1, "plan", {}, "")
            assert await db.read(
                lambda c: [
                    value(
                        c,
                        "SELECT json_extract(proposal,'$.habit') FROM life_step WHERE event_id=?",
                        (ident,),
                    )
                    for ident in result["ids"]
                ]
            ) == ["", "", "练字后洗笔"]

            def verify_plan(c):
                pid = value(c, "SELECT id FROM project WHERE world_id=?", (w,))
                assert not project_ideas.options(c, w, {"p1": pid}, NOW, public=False)
                at = NOW + 1200
                life.advance(c, at)
                follow = Incoming(
                    ROLE,
                    "instance:FriendMessage:one",
                    "one",
                    "访客",
                    "",
                    "",
                    uid(),
                    at,
                    "你做的陶杯后来怎么样了？",
                )
                turn = conversation.prepare(c, people.ingest(c, follow), follow, prompts)
                assert turn.echo and turn.fact_id == result["ids"][0]

            await db.write(verify_plan)
        finally:
            await db.close()

    asyncio.run(run())
