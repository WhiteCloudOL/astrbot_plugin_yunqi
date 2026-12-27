"""A project tone must follow real, visible outcomes without becoming a new fact."""

from contextlib import closing
from datetime import datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.domain.core import Incoming, Target, pack, uid, zone
from yunqi.domain.outputs import Outcome
from yunqi.domain.policy import access
from yunqi.jobs import leases
from yunqi.services import air, conversation, life, people, project_mood
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database, migrate

NOW = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
TARGET = Target("source", "local", "instance", "bot", "stable", "小云")


def _steps(
    c,
    w,
    *,
    change="setback",
    mood="sad",
    setback="杯沿裂了",
    visibility="public",
    separate=False,
    recovery="advance",
    result="烧出了第一只蓝釉杯",
):
    start = NOW - 86400
    project = life.project(c, w, life.Project(title="内部项目名"), start)
    first = life.event(
        c,
        w,
        life.Event(
            title="第一次试烧",
            project=project,
            start=start + 60,
            end=start + 600,
            visibility=visibility,
        ),
        start,
        automatic=True,
        outcome=Outcome(change=change, mood=mood, result=setback),
    )
    if separate:
        project = life.project(c, w, life.Project(title="内部项目名"), start)
    second = life.event(
        c,
        w,
        life.Event(
            title="蓝釉杯试烧",
            project=project,
            start=NOW - 600,
            end=NOW - 60,
            visibility="public",
        ),
        start,
        automatic=True,
        outcome=Outcome(change=recovery, mood="happy", result=result),
    )
    life.advance(c, NOW - 300)
    assert not project_mood.hint(c, w, NOW - 300, public=False)
    life.advance(c, NOW)
    return first, second


def test_recent_completion_yields_to_explicit_mood_and_expires(tmp_path):
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", NOW - 86400)
        first, second = _steps(c, w, recovery="complete")
        cue = project_mood.hint(c, w, NOW, public=True, event_id=second)
        assert "低落" in cue and "完成" in cue and "开心" in cue
        assert "内部项目名" not in cue and "杯沿裂了" not in cue
        assert not project_mood.hint(c, w, NOW, public=False, event_id=first)
        life.note(
            c,
            w,
            life.Note(
                kind="mood", title="记录", body="想安静一会", at=NOW, expires_at=NOW + 60
            ),
        )
        assert not project_mood.hint(c, w, NOW, public=False)
        assert project_mood.hint(c, w, NOW + 60, public=False) == cue
        assert not project_mood.hint(c, w, NOW - 60 + 10800, public=False)


@pytest.mark.parametrize(
    "overrides",
    [
        {"change": "delay"},
        {"setback": "烧制时间推迟到晚上"},
        {"mood": "neutral"},
        {"separate": True},
        {"result": "还是没成功"},
    ],
)
def test_a_delay_or_unrelated_result_does_not_imply_recovery(tmp_path, overrides):
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", NOW - 86400)
        _steps(c, w, **overrides)
        assert not project_mood.hint(c, w, NOW, public=False)


def test_group_cannot_use_character_setback_and_private_permission_is_live(tmp_path):
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", NOW - 86400)
        _steps(c, w, visibility="character")
        private = people.ingest(
            c, Incoming(TARGET, "instance:FriendMessage:a", "a", "", "", "", uid(), NOW)
        )
        group = people.ingest(
            c, Incoming(TARGET, "instance:GroupMessage:g", "a", "", "g", "", uid(), NOW)
        )
        ctx = access(c, w, private.subject, NOW)
        assert "进展" in project_mood.hint(c, w, NOW, public=False, ctx=ctx)
        assert not project_mood.hint(
            c, w, NOW, public=False, ctx=access(c, w, group.subject, NOW)
        )
        people.consent(c, w, private.subject, "reference", False, NOW)
        assert not project_mood.hint(c, w, NOW, public=False, ctx=ctx)


def test_chat_reserves_project_tone_for_the_role_and_rechecks_at_injection(tmp_path):
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", NOW - 86400)
        _steps(c, w)
        prompts = Prompts()
        for text, expected in [
            ("蓝釉杯试烧怎么样了？", True),
            ("帮我写蓝釉杯试烧的代码", False),
            ("帮我写个 Python 脚本统计蓝釉杯试烧进度", False),
            ("明天蓝釉杯试烧怎么样了？", False),
            ("你好", False),
            ("群友小张今天心情怎么样", False),
            ("小张最近心情好吗？", False),
            ("小张这几天情绪怎么样？", False),
            ("你现在心情好吗？", True),
        ]:
            msg = Incoming(
                TARGET, "instance:FriendMessage:a", "a", "", "", "", uid(), NOW, text
            )
            turn = conversation.prepare(c, people.ingest(c, msg), msg, prompts)
            assert bool(turn.payload.get("project_mood")) is expected, text
            if "小张" in text:
                assert not {"calendar", "state", "role_preferences"}.intersection(
                    turn.payload
                )
                assert all("分享分寸" not in line for line in turn.payload["style"])
            if "脚本" in text:
                assert turn.stage == "task" and "calendar" not in turn.payload
        life.note(
            c,
            w,
            life.Note(kind="mood", title="记录", body="想安静一会", at=NOW + 1),
        )
        injected = conversation.inject(c, turn, "provider", "model", NOW + 1)
        assert injected and "同一项目受阻" not in injected
        assert "开心" not in injected


@pytest.mark.asyncio
async def test_air_rechecks_prior_step_before_using_a_queued_tone(tmp_path, monkeypatch):
    monkeypatch.setattr(air, "clock", lambda: NOW)
    db = Database(tmp_path)
    await db.open()
    try:

        def seed(c):
            w = create_active(c, TARGET, "", "Asia/Shanghai", NOW - 86400)
            c.execute(
                "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                (pack({"rules": {"air": "natural"}}), w),
            )
            first, second = _steps(c, w)
            msg = Incoming(
                TARGET,
                "instance:GroupMessage:g",
                "a",
                "",
                "g",
                "",
                uid(),
                NOW - 4,
                "大家有试烧过蓝釉杯吗？",
                wake=False,
            )
            return w, first, second, msg, people.ingest(c, msg, observing=True)

        async def judge(world, slot, data, **kwargs):
            await db.read(kwargs["check"])
            assert "进展" in data["rules"]["角色当前状态"]["项目语气"]
            return {
                "action": "reply",
                "ref": "m0",
                "reason": "open_invitation",
                "tone": "light",
                "use_fact": True,
            }

        w, first, second, msg, scope = await db.write(seed)
        service = air.Air(db, SimpleNamespace(run=judge))
        service.feed(scope, msg, 3)
        await service.evaluate(service.take(NOW)[0], allow_model=True)
        [(world, jid)] = await db.write(lambda c: leases.due(c, NOW))
        job = await db.write(lambda c: leases.claim(c, world, jid, NOW))
        assert job["event_id"] == second and await db.read(
            lambda c: service.valid(c, job, NOW)
        )
        assert service.line(jid, scope.generation)["role_state"]["项目语气"]
        await db.write(
            lambda c: c.execute(
                "UPDATE life_event SET visibility='character' WHERE world_id=? AND id=?",
                (w, first),
            )
        )
        assert not await db.read(lambda c: service.valid(c, job, NOW))
    finally:
        await db.close()
