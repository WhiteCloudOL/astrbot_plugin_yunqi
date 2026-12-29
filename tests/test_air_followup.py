"""Verify a real group follow-up through local scheduling and template compilation."""

import asyncio
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

from active_roles import create_active

from yunqi.domain.core import Incoming, Scope, Target, digest, pack, uid, zone
from yunqi.domain.policy import access
from yunqi.jobs import leases
from yunqi.jobs.dispatch import Dispatch
from yunqi.services import (
    air,
    conversation,
    life,
    local_context,
    outreach,
    people,
)
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database, value


def test_membership_notice_waits_for_an_actual_conversation_and_keeps_native_mentions():
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    notice = Incoming(
        target,
        "local:GroupMessage:g",
        "notifier",
        "通知助手",
        "g",
        "",
        uid(),
        100,
        "一位成员 已退出本群。\n退群时间：2026-12-22 23:12:56",
        wake=False,
    )
    assert air._boundary([notice], 101, model=True) == "no_increment"
    assert (
        air._boundary(
            [replace(notice, wake=True, mentions=(target.bot_account,))], 101, model=True
        )
        == "host_reply"
    )


def test_public_question_is_not_an_answer_or_a_refusal():
    """Do not suppress an open question because it mentions bedtime or a solution."""
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    msg = Incoming(
        target, "local:GroupMessage:g", "user", "访客", "g", "", uid(), 100, "", wake=False
    )
    for model in (False, True):
        for text in (
            "大家有什么需要特别提醒的吗？",
            "谁能分别说明两种釉色的区别？",
            "大家觉得应该选哪种釉色？",
            "谁知道答案是什么？",
            "大家昨晚几点睡了呀？",
            "问题解决了，大家还有什么想问的吗？",
        ):
            assert not air._boundary([replace(msg, text=text)], 101, model=model), text
        for text in ("这个话题别再提了", "不用再回复了", "问题已经解决了", "大家晚安"):
            assert air._boundary([replace(msg, text=text)], 101, model=model) == "closed", (
                text
            )
        assert (
            air._boundary(
                [
                    replace(msg, text="大家觉得应该选哪种釉色？"),
                    replace(msg, text="不用了"),
                ],
                101,
                model=model,
            )
            == "closed"
        )


def test_continuous_group_traffic_waits_for_a_pause():
    """A sustained burst never starts a new model request at the old window boundary."""
    service = air.Air(None, None)
    target = Target("demo", "local", "bot", "login", "stable", "云")
    scope = Scope(
        "w", 1, "room", "group", "member", "person", "g", "bot:GroupMessage:g", 0, 0, 0
    )
    for index, at in enumerate(range(100, 140, 2), 1):
        current = replace(scope, generation=index, at=at)
        inc = Incoming(
            target,
            current.umo,
            "u",
            "",
            "g",
            "",
            uid(),
            at,
            f"正在讨论第 {index} 条消息",
            wake=False,
        )
        assert service.feed(current, inc, 5, remember=False) == at + 5
        assert not service.take(at)
    assert not service.take(142)
    (window,) = service.take(143)
    assert window.parts[-1].at == 138
    assert window.parts[-1].at - window.parts[0].at <= air.WINDOW_SPAN
    assert len(window.parts) <= 12
    # An interjection while the model is running must not erase a still-open turn.
    interjection = replace(inc, at=144, text="哈哈", fingerprint=uid())
    due = service.feed(
        replace(current, generation=index + 1, at=144), interjection, 5, remember=False
    )
    assert due is None
    assert not service.take(149)
    service.release(window)
    (follow,) = service.take(149)
    assert [m.text for m in list(follow.parts)[-2:]] == [inc.text, "哈哈"]
    assert window.parts[-1] == inc
    service.release(follow)


def test_onebot_recall_does_not_reappear_in_a_queued_group_turn():
    """A withdrawal can arrive before the original leaves the intake queue."""
    tick = 1
    service = air.Air(None, None, generation=lambda *_: tick)
    target = Target("demo", "aiocqhttp", "bot", "login", "stable", "云")
    scope = Scope(
        "w", 1, "room", "group", "member", "person", "g", "bot:GroupMessage:g", 1, 0, 100
    )
    msg = Incoming(
        target,
        scope.umo,
        "alice",
        "",
        "g",
        "",
        digest("bot", "login", scope.umo, "alice", "-42"),
        100,
        "大家有什么推荐吗？",
        wake=False,
    )
    service.feed(scope, msg, 3, tick=tick)
    (pending,) = service.take(103)
    tick = 2
    service.retract("bot", "login", "g", "alice", "-42", tick)
    service.feed(scope, msg, 3, tick=1)
    tick = 3
    new = replace(msg, fingerprint=uid(), at=105, text="换个话题")
    service.feed(replace(scope, generation=2, at=105), new, 3, tick=tick)
    service.release(pending)
    (window,) = service.take(108)
    assert list(window.parts) == [new]
    assert [item for _, item in service._history["w", "room", scope.umo]] == [new]
    service.release(window)


def test_group_reply_keeps_the_origin_that_triggered_it(tmp_path, monkeypatch):
    """Two isolated group speakers in the same second must not swap histories."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    db = Database(tmp_path)
    service = air.Air(db, None)
    first = Incoming(
        target, "bot:GroupMessage:a_g", "a", "", "g", "", uid(), now - 4, "在做陶艺"
    )
    second = replace(
        first,
        umo="bot:GroupMessage:b_g",
        user="b",
        fingerprint=uid(),
        text="小云，你在吗？",
        wake=False,
    )

    def seed(c):
        w = create_active(c, target, "", "Asia/Shanghai", now - 3600)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
        s = people.ingest(c, first)
        people.edit(
            c,
            w,
            people.Edit.model_validate(
                {
                    "contact": s.contact,
                    "revision": 1,
                    "rules": {"air": "off"},
                    "permissions": {
                        k: {"effect": "allow"}
                        for k in ("observe", "group_reply", "air_model")
                    },
                }
            ),
            now - 4,
        )
        return people.ingest(c, second, observing=True)

    def submit(c):
        ((w, jid),) = leases.due(c, now)
        leased = leases.claim(c, w, jid, now)
        assert leased and leased["umo"] == second.umo and service.valid(c, leased, now)
        assert leases.reserve(c, leased, now)
        leases.finish(c, w, jid, "submitted", now + 1, submitted_text="我在呀")
        ctx = leased["ctx"]
        assert not service._submissions(c, ctx, first.umo, leased["epoch"], now, now + 2)
        (reply,) = service._submissions(c, ctx, second.umo, leased["epoch"], now, now + 2)
        assert reply["text"] == "我在呀"
        answer = replace(
            second,
            fingerprint=uid(),
            at=now + 3,
            text="然后呢？",
            quoted=True,
            reply_to="login",
        )
        s = people.ingest(c, answer, observing=True)
        response = air.recent_response(c, access(c, w, s.subject, answer.at), s, answer)
        assert response and response["job_id"] == jid

    async def run():
        await db.open()
        try:
            s = await db.write(seed)
            service.feed(s, second, 3)
            await service.evaluate(service.take(now)[0])
            await db.write(submit)
        finally:
            await db.close()

    asyncio.run(run())


def test_group_reply_requires_recent_evidence_and_uses_only_public_fields(
    tmp_path, monkeypatch
):
    """A submitted message needs a matching response before the next project step."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    target = Target("demo", "local", "bot", "bot-login", "stable", "云")
    db = Database(tmp_path)
    prompts = Prompts()

    def incoming(at, text, **kwargs):
        return Incoming(
            target,
            "bot:GroupMessage:craft",
            "member",
            "",
            "craft",
            "",
            uid(),
            at,
            text,
            **kwargs,
        )

    def seed(c):
        w = create_active(c, target, "", "Asia/Shanghai", now - 3600)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
        s = people.ingest(c, incoming(now - 300, "你好"))
        people.edit(
            c,
            w,
            people.Edit.model_validate(
                {
                    "contact": s.contact,
                    "revision": 1,
                    "rules": {"air": "off"},
                    "permissions": {
                        k: {"effect": "allow"} for k in ("observe", "group_reply")
                    },
                }
            ),
            now - 240,
        )
        project = life.project(c, w, life.Project(title="内部企划"), now - 180)
        first = life.event(
            c,
            w,
            life.Event(
                title="给猫耳杯上釉",
                project=project,
                visibility="public",
                status="finished",
                start=now - 1500,
                end=now - 700,
            ),
            now - 180,
        )
        job = outreach.create_job(
            c,
            w,
            outreach.Plan(
                contact=s.contact,
                kind="group_reply",
                event=first,
                topic="猫耳杯",
                start=now - 80,
                end=now - 20,
            ),
            now - 80,
            origin="life",
            source=uid(),
        )
        leased = leases.claim(c, w, job, now - 80)
        assert leased and leases.reserve(c, leased, now - 79)
        leases.finish(c, w, job, "submitted", now - 78)
        second = life.event(
            c,
            w,
            life.Event(
                title="出窑后看见了雪花纹",
                project=project,
                visibility="public",
                status="finished",
                start=now - 500,
                end=now - 60,
            ),
            now,
        )
        for inc in (
            incoming(now - 42, "然后呢？", wake=False),
            incoming(now - 36, "咖啡机后来怎么样了？", wake=False),
            incoming(now - 25, "猫耳杯后来呢？", wake=False, quoted=True, reply_to="other"),
        ):
            speaker = people.ingest(c, inc, observing=True)
            conversation.arrived(c, speaker, inc)
            assert value(c, "SELECT stage FROM audience_progress") == "submitted"
        inc = incoming(now - 4, "猫耳杯后来呢？", wake=False)
        speaker = people.ingest(c, inc, observing=True)
        conversation.arrived(c, speaker, inc)
        assert value(c, "SELECT stage FROM audience_progress") == "responded"
        assert value(c, "SELECT phase FROM outbox") == "submitted"
        assert not value(c, "SELECT 1 FROM audience_experience")
        return w, second, inc, speaker

    async def generate(world, slot, data, **kwargs):
        assert slot == "group_line"
        assert kwargs["deadline"] == air.REPLY_HORIZON - 4
        active = await db.read(lambda c: prompts.active(c, world))
        compiled = prompts.compile(slot, data, active)
        assert "雪花纹" in compiled.dynamic and "角色当地" not in compiled.dynamic
        assert "内部企划" not in compiled.dynamic and "天气" not in compiled.dynamic
        return {"text": "出窑后有雪花纹了。"}

    async def run():
        await db.open()
        try:
            w, second, inc, s = await db.write(seed)
            providers = SimpleNamespace(run=generate, prompts=prompts)
            service = air.Air(db, providers)
            service.feed(s, inc, 3)
            await service.evaluate(service.take(now)[0])
            due = await db.write(lambda c: leases.due(c, now))
            assert len(due) == 1
            leased = await db.write(lambda c: leases.claim(c, w, due[0][1], now))
            assert leased and leased["event_id"] == second
            host = SimpleNamespace(persona=lambda _: "小云")
            dispatch = Dispatch(
                db,
                host,
                providers,
                None,
                service,
                lambda: False,
                lambda *_: 0,
                None,
                now=lambda: now,
            )
            assert (
                await dispatch._text(leased, lambda _: None, SimpleNamespace(prompt=""))
                == "出窑后有雪花纹了。"
            )

            async def reask():
                nonlocal now
                now += 8
                question = incoming(now - 4, "大家见过雪花纹吗？", wake=False)

                def record(c):
                    current = people.ingest(c, question, observing=True)
                    conversation.arrived(c, current, question)
                    return current

                service.feed(await db.write(record), question, 3)
                await service.evaluate(service.take(now)[0])
                return await db.write(lambda c: leases.claim(c, w, leased["id"], now))

            # An interrupted lease may neither consume nor erase the new thread.
            for restart in (False, True):
                if restart:
                    await db.write(lambda c: leases.recover(c, now + 1))
                old, leased = leased, await reask()
                assert leased and leased["id"] == old["id"]
                assert leased["generation"] > old["generation"]
                service.discard(old["id"], old["generation"])
                assert await db.read(lambda c, j=leased: service.valid(c, j, now))
                assert not await db.write(lambda c, j=old: leases.reserve(c, j, now))
            await db.write(
                lambda c: outreach.change(
                    c, w, leased["id"], leased["revision"], "cancel", now
                )
            )
            assert not await reask()
        finally:
            await db.close()

    asyncio.run(run())


def test_group_floor_changes_cancel_review_and_hide_private_persona(tmp_path, monkeypatch):
    """New turns coalesce while the active request settles and stale decisions cannot send."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "云")
    started = asyncio.Event()
    cancelled = asyncio.Event()
    calls = []

    def incoming(user, text, at, *, wake=False):
        return Incoming(
            target, "bot:GroupMessage:g", user, "", "g", "", uid(), at, text, wake=wake
        )

    def seed(c):
        w = create_active(c, target, "", "Asia/Shanghai", now - 3600)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
        s = people.ingest(c, incoming("one", "你好", now - 100, wake=True))
        people.edit(
            c,
            w,
            people.Edit.model_validate(
                {
                    "contact": s.contact,
                    "revision": 1,
                    "rules": {"air": "natural", "topics": ["拍照"]},
                    "permissions": {
                        key: {"effect": "allow"}
                        for key in ("observe", "group_reply", "air_model")
                    },
                }
            ),
            now - 90,
        )
        return w

    async def generate(w, slot, data, **kwargs):
        assert slot == "air" and "公开经历" not in data["contribution"]
        assert "摄影" in kwargs["persona"] and "私聊昵称" not in kwargs["persona"]
        await db.read(kwargs["check"])
        calls.append(data["rules"])
        if len(calls) == 1:
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise
        return {
            "action": "reply",
            "reason": "open_invitation",
            "ref": "m0",
            "tone": "light",
        }

    async def run():
        await db.open()
        tick = 1
        service = air.Air(db, SimpleNamespace(run=generate), generation=lambda *_: tick)

        async def receive(user, text, at):
            inc = incoming(user, text, at)
            scope = await db.write(lambda c: people.ingest(c, inc, observing=True))
            service.feed(scope, inc, 3, tick=tick)

        async def evaluate():
            await service.evaluate(
                service.take(now)[0],
                allow_model=True,
                persona="爱好是摄影和游戏\n私聊昵称是小鱼",
            )

        try:
            w = await db.write(seed)
            await receive("one", "大家怎么给小猫拍照？", now - 8)
            pending = asyncio.create_task(evaluate())
            async with asyncio.timeout(2):
                await started.wait()
                await receive("two", "已经讲完了，谢谢你", now - 4)
                assert not pending.done()
                assert not service.take(now)
                assert len(calls) == 1
                await pending
                assert cancelled.is_set()
            await evaluate()
            assert not await db.read(lambda c: value(c, "SELECT count(*) FROM job"))
            assert not service._reviews
            assert not service._claimed
            await receive("one", "大家知道怎么拍照才能看清小猫胡须吗？", now - 3)
            await evaluate()
            assert len(calls) == 2 and calls[-1]["人数"] == 1
            due = await db.write(lambda c: leases.due(c, now))
            assert len(due) == 1
            job = await db.write(lambda c: leases.claim(c, w, due[0][1], now))
            assert not job["event_id"] and job["topic"] == "拍照"
            assert await db.read(lambda c: service.valid(c, job, now))
            # A new arrival may still be waiting to enter the database.
            tick += 1
            assert not await db.read(lambda c: service.valid(c, job, now))
        finally:
            service.clear()
            await db.close()

    asyncio.run(run())


def test_local_group_triggers_work_with_air_off_without_disclosing_messages(
    tmp_path, monkeypatch
):
    """Nickname calls and configured interests can nominate a rule-based reply."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")

    def incoming(group, body, at, *, wake=False):
        return Incoming(
            target,
            f"bot:GroupMessage:{group}",
            "one",
            "",
            group,
            "",
            uid(),
            at,
            body,
            wake=wake,
        )

    def seed(c, group):
        s = people.ingest(c, incoming(group, "你好", now - 100, wake=True))
        people.edit(
            c,
            s.world,
            people.Edit.model_validate(
                {
                    "contact": s.contact,
                    "revision": 1,
                    "rules": {
                        "air": "off",
                        "reply_aliases": ["云仔"],
                        "reply_interests": ["露营", "AI"],
                    },
                    "permissions": {
                        key: {"effect": "allow"} for key in ("observe", "group_reply")
                    },
                }
            ),
            now - 90,
        )
        return s

    async def run():
        await db.open()
        service = air.Air(db, SimpleNamespace())
        try:
            world = await db.write(
                lambda c: create_active(c, target, "", "Asia/Shanghai", now - 3600)
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (
                        pack(
                            {
                                "label": "小栖",
                                "aliases": "栖栖、糯米",
                                "interests": "摄影、登山",
                                "likes": "古典音乐",
                            }
                        ),
                        world,
                    ),
                )
            )
            for group, body, expected in (
                ("name", "小云，在吗？", "呼唤角色"),
                ("alias", "云仔，你觉得烘焙怎么样？", "呼唤角色"),
                ("interest", "我最近在研究露营装备", "露营"),
                ("peer", "我最近在研究露营装备", ""),
                ("reopened", "大家最近在研究露营装备吗？", "露营"),
                ("interest-ascii", "我最近在研究AI绘画", "AI"),
                ("substring", "我最近在研究painting技巧", ""),
                ("profile-name", "小栖，在吗？", "呼唤角色"),
                ("profile-alias", "糯米，你知道吗？", "呼唤角色"),
                ("profile-interest", "最近发现摄影构图很有意思", "摄影"),
                ("profile-like", "我最近开始听古典音乐", "古典音乐"),
                ("passing", "云仔正在整理东西", ""),
                ("reported", "他刚说：云仔，在吗？", ""),
                ("visit", "小云来过这里吗？", ""),
                ("indirect", "我去问问云仔", ""),
                ("call", "呼叫小云", "呼唤角色"),
            ):
                s = await db.write(lambda c, group=group: seed(c, group))
                assert {"adapter": target.adapter, "group_id": group} in await db.read(
                    lambda c: people.watched_groups(c, now)
                )
                if group in ("peer", "reopened"):
                    peer = replace(
                        incoming(group, "等我回复你", now - 17), quoted=True, reply_to="two"
                    )
                    previous = await db.write(
                        lambda c, peer=peer: people.ingest(c, peer, observing=True)
                    )
                    service.remember(previous, peer)
                inc = incoming(group, body, now - 4)
                s = await db.write(lambda c, inc=inc: people.ingest(c, inc, observing=True))
                service.feed(s, inc, 3)
                await service.evaluate(service.take(now)[0], allow_model=True)
                candidates = await db.read(
                    lambda c, s=s: value(
                        c, "SELECT count(*) FROM candidate WHERE contact_id=?", (s.contact,)
                    )
                )
                assert candidates == bool(expected)
                if expected:
                    jid = await db.read(
                        lambda c, s=s: value(
                            c,
                            "SELECT job_id FROM candidate WHERE contact_id=?",
                            (s.contact,),
                        )
                    )
                    line = service.line(jid, s.generation)
                    assert (
                        line
                        and body not in line["public_thread"]
                        and expected in line["public_thread"]
                    )
        finally:
            service.clear()
            await db.close()

    asyncio.run(run())


def test_model_group_assesses_one_window_and_does_not_fall_back_to_rule(
    tmp_path, monkeypatch
):
    """Even a clear local trigger obeys the selected model's wait decision."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    calls = []

    def incoming(body, at, *, wake=False):
        return Incoming(
            target, "bot:GroupMessage:g", "one", "", "g", "", uid(), at, body, wake=wake
        )

    def seed(c):
        world = create_active(c, target, "", "Asia/Shanghai", now - 3600)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (world,))
        s = people.ingest(c, incoming("你好", now - 100, wake=True))
        people.edit(
            c,
            world,
            people.Edit.model_validate(
                {
                    "contact": s.contact,
                    "revision": 1,
                    "rules": {"air": "natural", "reply_aliases": ["云仔"]},
                    "permissions": {
                        key: {"effect": "allow"}
                        for key in ("observe", "group_reply", "air_model")
                    },
                }
            ),
            now - 90,
        )
        return world

    async def judge(world, slot, data, **kwargs):
        assert slot == "air"
        await db.read(kwargs["check"])
        calls.append(data)
        return {"action": "wait", "reason": "pending_more", "ref": "m2", "tone": "neutral"}

    async def run():
        await db.open()
        service = air.Air(db, SimpleNamespace(run=judge))
        try:
            await db.write(seed)
            messages = ["最近开始研究露营装备", "周末去山里试试", "云仔，你觉得呢？"]
            for at, body in zip((now - 9, now - 7, now - 4), messages, strict=True):
                inc = incoming(body, at)
                s = await db.write(lambda c, inc=inc: people.ingest(c, inc, observing=True))
                service.feed(s, inc, 3)
            assert not service.take(now - 2)
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert len(calls) == 1
            assert [item[2] for item in calls[0]["thread"]] == messages
            assert not service.take(now + 8)
            assert not await db.read(lambda c: value(c, "SELECT count(*) FROM job"))
            # A later invitation from another member must not carry the
            # original author's blocked topic into the model.
            await db.write(
                lambda c: people.edit(
                    c,
                    s.world,
                    people.Edit.model_validate(
                        {
                            "contact": s.member,
                            "revision": people.detail(c, s.world, s.member, now)[
                                "revision"
                            ],
                            "rules": {"blocked": ["露营装备"]},
                        }
                    ),
                    now,
                )
            )
            for item in (
                incoming("我带了露营装备", now - 4),
                replace(incoming("云仔，你觉得呢？", now - 3), user="two"),
            ):
                scope = await db.write(
                    lambda c, item=item: people.ingest(c, item, observing=True)
                )
                service.feed(scope, item, 3)
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert len(calls) == 1
            assert (
                await db.read(
                    lambda c: value(
                        c,
                        "SELECT count(*) FROM observation WHERE contact_id=? AND reason='topic'",
                        (s.contact,),
                    )
                )
                == 1
            )
            await db.write(
                lambda c: people.edit(
                    c,
                    s.world,
                    people.Edit.model_validate(
                        {
                            "contact": s.contact,
                            "revision": people.detail(c, s.world, s.contact, now)[
                                "revision"
                            ],
                            "permissions": {"air_model": {"effect": "deny"}},
                        }
                    ),
                    now,
                )
            )
            inc = incoming("云仔，在吗？", now - 3)
            s = await db.write(lambda c: people.ingest(c, inc, observing=True))
            service.feed(s, inc, 3)
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert len(calls) == 1
            assert not await db.read(lambda c: value(c, "SELECT count(*) FROM job"))
        finally:
            service.clear()
            await db.close()

    asyncio.run(run())


def test_group_model_reviews_unanswered_invitation_and_shared_discussion(
    tmp_path, monkeypatch
):
    """A light reaction or alternating speakers alone cannot close an open floor."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    calls = []

    async def judge(world, slot, data, **kwargs):
        await db.read(kwargs["check"])
        calls.append(data["thread"])
        assert {"心情", "精力", "交流意愿", "当前活动"} <= data["rules"][
            "角色当前状态"
        ].keys()
        return {
            "action": "reply",
            "reason": "new_progress",
            "ref": "m0" if len(data["thread"]) == 2 else data["thread"][-1][0],
            "tone": "light",
        }

    async def run():
        await db.open()
        service = air.Air(db, SimpleNamespace(run=judge))
        try:
            world = await db.write(
                lambda c: create_active(c, target, "", "Asia/Shanghai", now - 3600)
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (pack({"rules": {"air": "natural"}}), world),
                )
            )
            for group, messages in (
                (
                    "question",
                    [("one", "大家知道哪种露营路线适合新手吗？"), ("two", "哈哈")],
                ),
                (
                    "discussion",
                    [
                        ("one", "最近开始做陶艺杯"),
                        ("two", "我也刚做完第一个"),
                        ("one", "这几天在研究不同颜色的釉料"),
                    ],
                ),
                ("ordinary", [("one", "刚把新买的键盘装好，声音好舒服")]),
                (
                    "changed",
                    [
                        ("one", "大家知道哪种露营路线适合新手吗？"),
                        ("one", "换个话题，聊聊键盘吧"),
                    ],
                ),
                (
                    "declined",
                    [("one", "这个话题先别再提了"), ("two", "最近天气真不错")],
                ),
            ):

                def receive(c, user, body, at, group=group):
                    inc = Incoming(
                        target,
                        f"bot:GroupMessage:{group}",
                        user,
                        "",
                        group,
                        "",
                        uid(),
                        at,
                        body,
                        wake=body == "你好",
                    )
                    return people.ingest(c, inc, observing=True), inc

                await db.write(lambda c: receive(c, "one", "你好", now - 100))
                for i, (user, body) in enumerate(messages):
                    scope, inc = await db.write(
                        lambda c, user=user, body=body, i=i: receive(
                            c, user, body, now - 9 + i * 2
                        )
                    )
                    service.feed(scope, inc, 3)
                await service.evaluate(service.take(now)[0], allow_model=True)
                assert await db.read(
                    lambda c, scope=scope: value(
                        c,
                        "SELECT count(*) FROM candidate WHERE contact_id=?",
                        (scope.contact,),
                    )
                ) == int(group not in ("changed", "declined"))
                assert [item[2] for item in calls[-1]] == [body for _, body in messages]
            assert len(calls) == 5
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET settings=? WHERE world_id=?",
                    (
                        pack(
                            {"sleep": "11:00", "wake": "13:00", "rules": {"air": "natural"}}
                        ),
                        world,
                    ),
                )
            )
            sleeping = Incoming(
                target,
                "bot:GroupMessage:resting",
                "one",
                "",
                "resting",
                "",
                uid(),
                now - 4,
                "新买的键盘到啦",
                wake=True,
            )
            scope = await db.write(lambda c: people.ingest(c, sleeping))
            sleeping = replace(sleeping, wake=False)
            service.feed(scope, sleeping, 3)
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert len(calls) == 5
            assert (
                await db.read(
                    lambda c: value(
                        c,
                        "SELECT reason FROM observation WHERE contact_id=?",
                        (scope.contact,),
                    )
                )
                == "rest"
            )
        finally:
            service.clear()
            await db.close()

    asyncio.run(run())


def test_group_model_reviews_short_semantic_continuation_across_windows(
    tmp_path, monkeypatch
):
    """Different words in adjacent turns still give the model a chance to participate."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")

    async def judge(world, slot, data, **kwargs):
        await db.read(kwargs["check"])
        assert [(item[2], item[6]) for item in data["thread"]] == [
            ("刚买了一把新的机械键盘", "history"),
            ("什么轴", "current"),
        ]
        return {
            "action": "reply",
            "reason": "new_progress",
            "ref": "m0",
            "tone": "light",
            "intent": "接着讨论机械键盘的轴体",
        }

    async def exercise():
        await db.open()
        service = air.Air(db, SimpleNamespace(run=judge))
        try:
            world = await db.write(
                lambda c: create_active(c, target, "", "Asia/Shanghai", now - 3600)
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (pack({"rules": {"air": "natural"}}), world),
                )
            )
            previous = Incoming(
                target,
                "bot:GroupMessage:g",
                "first",
                "",
                "g",
                "",
                uid(),
                now - 50,
                "刚买了一把新的机械键盘",
                wake=True,
            )
            current = Incoming(
                target,
                "bot:GroupMessage:g",
                "second",
                "",
                "g",
                "",
                uid(),
                now - 4,
                "什么轴",
                wake=False,
            )
            scope = await db.write(lambda c: people.ingest(c, previous))
            service.remember(scope, previous)
            scope = await db.write(lambda c: people.ingest(c, current, observing=True))
            service.feed(scope, current, 3)
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert (
                await db.read(
                    lambda c: value(
                        c, "SELECT count(*) FROM candidate WHERE kind='group_reply'"
                    )
                )
                == 1
            )
            job = await db.read(
                lambda c: value(c, "SELECT job_id FROM candidate WHERE kind='group_reply'")
            )
            line = service.line(job, scope.generation)
            assert line["target_ref"] == "m0"
            assert line["cue"] == "什么轴"
            assert line["intent"] == "接着讨论机械键盘的轴体"
        finally:
            service.clear()
            await db.close()

    asyncio.run(exercise())


def test_group_opening_prefers_recent_public_conversation_and_contextual_weather(
    tmp_path, monkeypatch
):
    """An unrelated group discussion must not be seeded with an unsolicited weather topic."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    monkeypatch.setattr(local_context, "snapshot", lambda *a, **k: {"天气": "晴 2℃"})
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    captured = []

    async def generate(world, slot, data, **kwargs):
        assert slot == "outreach"
        captured.append(data["fact"])
        return {"text": "有点好奇你们怎么想的"}

    async def exercise():
        await db.open()
        providers = SimpleNamespace(run=generate, prompts=Prompts())
        service = air.Air(db, providers)
        try:
            world = await db.write(
                lambda c: create_active(c, target, "", "Asia/Shanghai", now - 7200)
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (
                        pack(
                            {"rules": {"air": "natural", "contacts": {"group_open": True}}}
                        ),
                        world,
                    ),
                )
            )
            for group, body in (
                ("game", "新地图的剧情挺有意思"),
                ("weather", "今天外面好冷啊"),
            ):
                inc = Incoming(
                    target,
                    f"bot:GroupMessage:{group}",
                    "one",
                    "",
                    group,
                    "",
                    uid(),
                    now - 1800,
                    body,
                    wake=True,
                )
                scope = await db.write(lambda c, inc=inc: people.ingest(c, inc))
                service.remember(scope, inc)
                jid = await db.write(
                    lambda c, scope=scope: outreach.create_job(
                        c,
                        world,
                        outreach.Plan(
                            contact=scope.contact,
                            kind="group_open",
                            topic="群内自然话题",
                            start=now,
                            end=now + 3600,
                        ),
                        now,
                        origin="life",
                        source=uid(),
                        reason="idle_contact",
                    )
                )
                job = await db.write(lambda c, jid=jid: leases.claim(c, world, jid, now))
                assert job
                dispatch = Dispatch(
                    db,
                    SimpleNamespace(persona=lambda _: "小云"),
                    providers,
                    None,
                    service,
                    lambda: False,
                    lambda *_: 0,
                    None,
                    now=lambda: now,
                )
                assert await dispatch._text(job, lambda _: None, SimpleNamespace(prompt=""))
                assert captured[-1]["recent_dialogue"][0]["text"] == body
                assert captured[-1]["mode"] == "conversation_first"
                assert "topic" not in captured[-1]
            assert "天气" not in captured[0]["角色当地"]
            assert captured[1]["角色当地"]["天气"] == "晴 2℃"
            # An already scheduled group post must give way to a private exchange
            # even when the optional timing model is switched off.
            directed = replace(
                inc,
                fingerprint=uid(),
                at=now - 32,
                text="要链接吗？",
                mentions=("two",),
                wake=False,
            )
            service.remember(scope, directed)
            service.remember(
                scope,
                replace(
                    directed, fingerprint=uid(), at=now - 20, text="回头发给你", mentions=()
                ),
            )
            outcome = await dispatch._text(job, lambda _: None, SimpleNamespace(prompt=""))
            assert outcome.code == "pair_chat" and outcome.next_at > now
            assert len(captured) == 2
        finally:
            service.clear()
            await db.close()

    asyncio.run(exercise())


def test_idle_group_timing_rechecks_new_evidence_and_keeps_the_last_chance(tmp_path):
    """Only unchanged negative decisions can skip a scheduled group inference."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    inc = Incoming(
        target, "bot:GroupMessage:g", "one", "", "g", "", uid(), now - 900, "推荐个游戏吧"
    )
    calls = []
    action = "wait"

    async def generate(world, slot, data, **kwargs):
        assert slot == "timing"
        calls.append(now)
        return {"action": action, "reason": "occupied"}

    async def exercise():
        nonlocal now, action
        providers = SimpleNamespace(run=generate, prompts=Prompts())
        service = air.Air(db, providers)
        dispatcher = Dispatch(
            db,
            SimpleNamespace(persona=lambda _: "小云"),
            providers,
            None,
            service,
            lambda: False,
            lambda *_: 0,
            None,
            now=lambda: now,
        )
        await db.open()
        try:

            def seed(c):
                world = create_active(c, target, "", "Asia/Shanghai", now - 7200)
                c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (
                        pack(
                            {
                                "rules": {
                                    "air": "natural",
                                    "recent": 0,
                                    "use_timing": True,
                                    "contacts": {"group_open": True},
                                }
                            }
                        ),
                        world,
                    ),
                )
                scope = people.ingest(c, inc)
                jid = outreach.create_job(
                    c,
                    world,
                    outreach.Plan(
                        contact=scope.contact,
                        kind="group_open",
                        topic="群内自然话题",
                        start=now,
                        end=now + 8 * 600,
                    ),
                    now,
                    origin="life",
                    source=uid(),
                    reason="idle_contact",
                )
                return world, jid, scope

            world, jid, scope = await db.write(seed)
            service.remember(scope, inc)

            async def check():
                nonlocal now
                job = await db.write(lambda c: leases.claim(c, world, jid, now))
                assert job
                decision = await dispatcher._text(
                    job, lambda _: None, SimpleNamespace(prompt="")
                )
                assert decision.code == "timing"
                await db.write(lambda c: leases.defer(c, job, decision, now))
                now = decision.next_at

            await check()
            await check()
            await check()
            assert len(calls) == 2
            action = "next_chat"
            await check()
            await check()
            assert len(calls) == 3
            # Even a verbatim new message is a new conversation generation.
            updated = replace(inc, at=now - 30, fingerprint=uid())
            new_scope = await db.write(lambda c: people.ingest(c, updated))
            service.remember(new_scope, updated)
            action = "wait"
            await check()
            await check()
            assert len(calls) == 5
            await check()
            assert len(calls) == 6
        finally:
            service.clear()
            await db.close()

    asyncio.run(exercise())


def test_group_target_keeps_personal_limits_after_an_interjection(tmp_path, monkeypatch):
    """A reaction from a different member cannot lift the questioner's daily cap."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    question = Incoming(
        target,
        "bot:GroupMessage:g",
        "one",
        "",
        "g",
        "",
        uid(),
        now - 8,
        "大家知道哪里可以买到好用的帐篷吗？",
        wake=False,
    )

    async def judge(world, slot, data, **kwargs):
        return {
            "action": "reply",
            "reason": "open_invitation",
            "ref": "m0",
            "tone": "light",
        }

    async def exercise():
        await db.open()
        service = air.Air(db, SimpleNamespace(run=judge))
        try:
            world = await db.write(
                lambda c: create_active(c, target, "", "Asia/Shanghai", now - 3600)
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (pack({"rules": {"air": "natural"}}), world),
                )
            )
            previous = replace(question, fingerprint=uid(), wake=True, at=now - 60)
            first = await db.write(lambda c: people.ingest(c, previous))
            await db.write(
                lambda c: people.edit(
                    c,
                    world,
                    people.Edit.model_validate(
                        {"contact": first.member, "revision": 1, "rules": {"air_daily": 0}}
                    ),
                    now - 50,
                )
            )
            for msg in (
                question,
                replace(question, user="two", text="哈哈", at=now - 4, fingerprint=uid()),
            ):
                scope = await db.write(
                    lambda c, msg=msg: people.ingest(c, msg, observing=True)
                )
                service.feed(scope, msg, 3)
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert not await db.read(lambda c: value(c, "SELECT count(*) FROM candidate"))
            assert (
                await db.read(lambda c: value(c, "SELECT reason FROM observation"))
                == "daily_cap"
            )
        finally:
            service.clear()
            await db.close()

    asyncio.run(exercise())


def test_peer_address_survives_split_turns_and_a_role_interjection(tmp_path, monkeypatch):
    """A third party keeps the floor across windows, until a new public invitation."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    calls = []

    async def judge(world, slot, data, **kwargs):
        calls.append(data)
        return {
            "action": "reply",
            "reason": "open_invitation",
            "ref": data["thread"][-1][0],
            "tone": "light",
        }

    async def exercise():
        await db.open()
        service = air.Air(db, SimpleNamespace(run=judge))
        try:
            world = await db.write(
                lambda c: create_active(c, target, "", "Asia/Shanghai", now - 3600)
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (pack({"rules": {"air": "active"}}), world),
                )
            )
            for group, first, follow in (
                ("age", "？", "18么"),
                ("mentioned", "消息", "大家说的那件事你知道吗？"),
                ("reported", "消息", "大家刚才说的那件事你知道吗？"),
                ("quoted", "消息", "谁知道你原本说了什么？"),
                ("phone", "手机坏了", "只能等修好发给你了"),
            ):
                anchor = Incoming(
                    target,
                    f"bot:GroupMessage:{group}",
                    "alice",
                    "同名",
                    group,
                    "",
                    uid(),
                    now - 32,
                    first,
                    wake=True,
                    quoted=True,
                    reply_to="bob",
                    mentions=("bob",) if group == "age" else (),
                )
                scope = await db.write(lambda c, anchor=anchor: people.ingest(c, anchor))
                service.remember(scope, replace(anchor, wake=False))
                if group == "phone":
                    service.remember(
                        scope,
                        replace(
                            anchor,
                            user="login",
                            name="小云",
                            bot=True,
                            wake=False,
                            quoted=False,
                            reply_to="",
                            fingerprint=uid(),
                            at=now - 11,
                            text="手机怎么坏的，还能开机吗？",
                        ),
                    )
                for text, offset in (
                    [("你多少岁来着", 8), (follow, 4)] if group == "age" else [(follow, 4)]
                ):
                    message = replace(
                        anchor,
                        fingerprint=uid(),
                        at=now - offset,
                        text=text,
                        wake=False,
                        quoted=group == "quoted",
                        reply_to="bob" if group == "quoted" else "",
                        mentions=("bob",) if group == "mentioned" else (),
                    )
                    scope = await db.write(
                        lambda c, message=message: people.ingest(c, message, observing=True)
                    )
                    service.feed(scope, message, 3)
                await service.evaluate(service.take(now)[0], allow_model=True)
                assert not calls
                assert (
                    await db.read(
                        lambda c, scope=scope: value(
                            c,
                            "SELECT reason FROM observation WHERE contact_id=?",
                            (scope.contact,),
                        )
                    )
                    == "pair_chat"
                )
            assert not await db.read(lambda c: value(c, "SELECT count(*) FROM candidate"))
            public = replace(
                message, fingerprint=uid(), at=now - 3, text="大家有推荐的备用机吗？"
            )
            scope = await db.write(lambda c: people.ingest(c, public, observing=True))
            service.feed(scope, public, 3)
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert len(calls) == 1
            job = await db.read(lambda c: value(c, "SELECT job_id FROM candidate"))
            evidence = service.line(job, scope.generation)
            assert evidence["cue"] == public.text
            assert '"reply_to_user_id":"bob"' in evidence["public_thread"]
            assert '"address":"peer_followup"' in evidence["public_thread"]
            assert not evidence["opening_ref"]
        finally:
            service.clear()
            await db.close()

    asyncio.run(exercise())


def test_sparse_group_window_recovers_verified_peer_without_leaking_other_history(
    tmp_path, monkeypatch
):
    """Both decisions get the same scoped context when a cache has just restarted."""
    from datetime import UTC

    from yunqi.adapters.host_history import HostHistory
    from yunqi.domain.policy import access

    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    umo = "bot:GroupMessage:room"
    current = Incoming(
        target, umo, "alice", "同名", "room", "", uid(), now - 4, "你多少岁来着", wake=False
    )

    def row(i, user, text, **kwargs):
        return SimpleNamespace(
            id=i,
            created_at=datetime.fromtimestamp(now - 24 + i * 4, UTC),
            sender_id=user,
            sender_name="同名",
            platform_id="bot",
            user_id=kwargs.get("umo", umo),
            content={
                "type": "user",
                "message": [*kwargs.get("parts", []), {"type": "plain", "text": text}],
            },
        )

    async def get(**kwargs):
        return [
            row(1, "stranger", "未知成员的发言"),
            row(2, "alice", "隔壁群", umo="bot:GroupMessage:other"),
            row(3, "alice", "电话 123456789"),
            row(4, "alice", "？", parts=[{"type": "at", "user_id": "bob"}]),
            row(5, "alice", current.text),
            row(6, "alice", "之后的发言"),
        ]

    async def exercise():
        await db.open()
        host = SimpleNamespace(
            get_config=lambda _: {
                "provider_ltm_settings": {"group_message_history_enable": True}
            },
            message_history_manager=SimpleNamespace(get=get),
        )
        service = air.Air(db, None, HostHistory(host))
        try:
            world = await db.write(
                lambda c: create_active(c, target, "", "Asia/Shanghai", now - 3600)
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE world_settings SET delivery=1,settings=? WHERE world_id=?",
                    (pack({"rules": {"air": "natural"}}), world),
                )
            )
            prior = replace(current, at=now - 60, text="你好", wake=True, fingerprint=uid())
            await db.write(lambda c: people.ingest(c, prior))
            scope = await db.write(lambda c: people.ingest(c, current, observing=True))
            service.feed(scope, current, 3)
            older = await service.earlier_turns(
                world, scope.audience, umo, scope.epoch, now
            )
            assert [item.text for _, item in older] == ["？"]
            recent = await db.read(
                lambda c: service.recent_dialogue(
                    c,
                    access(c, world, scope.contact, now),
                    umo,
                    scope.epoch,
                    now,
                    older=older,
                )
            )
            assert [item["address"] for item in recent] == ["peer", "peer_followup"]
            await service.evaluate(service.take(now)[0], allow_model=True)
            assert (
                await db.read(lambda c: value(c, "SELECT reason FROM observation"))
                == "pair_chat"
            )
            enabled = host.get_config
            host.get_config = lambda _: {}
            assert not await service.earlier_turns(
                world, scope.audience, umo, scope.epoch, now
            )
            host.get_config = enabled
            service.retract("bot", "login", "room", "alice", "-32", 1)
            assert not await service.earlier_turns(
                world, scope.audience, umo, scope.epoch, now
            )
        finally:
            service.clear()
            await db.close()

    asyncio.run(exercise())
