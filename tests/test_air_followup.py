"""Verify a real group follow-up through local scheduling and template compilation."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

from yunqi.domain.core import Incoming, Target, pack, uid, zone
from yunqi.jobs import leases
from yunqi.jobs.dispatch import Dispatch
from yunqi.services import air, bindings, conversation, life, outreach, people
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database, value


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
        w = bindings.create(c, target, "", "Asia/Shanghai", now - 3600)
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
    """A new speaker supersedes a pending decision even before its model returns."""
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    monkeypatch.setattr(air, "clock", lambda: now)
    db = Database(tmp_path)
    target = Target("demo", "local", "bot", "login", "stable", "云")
    started = asyncio.Event()
    calls = []

    def incoming(user, text, at, *, wake=False):
        return Incoming(
            target, "bot:GroupMessage:g", user, "", "g", "", uid(), at, text, wake=wake
        )

    def seed(c):
        w = bindings.create(c, target, "", "Asia/Shanghai", now - 3600)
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
            await asyncio.Event().wait()
        return {
            "action": "reply",
            "reason": "open_invitation",
            "ref": "m0",
            "tone": "light",
        }

    async def run():
        await db.open()
        service = air.Air(db, SimpleNamespace(run=generate))

        async def receive(user, text, at):
            inc = incoming(user, text, at)
            scope = await db.write(lambda c: people.ingest(c, inc, observing=True))
            service.feed(scope, inc, 3)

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
                await pending
            await evaluate()
            assert not await db.read(lambda c: value(c, "SELECT count(*) FROM job"))
            assert not service._reviews
            await receive("one", "大家知道怎么拍照才能看清小猫胡须吗？", now - 3)
            await evaluate()
            assert len(calls) == 2 and calls[-1]["人数"] == 1
            due = await db.write(lambda c: leases.due(c, now))
            assert len(due) == 1
            job = await db.write(lambda c: leases.claim(c, w, due[0][1], now))
            assert not job["event_id"] and job["topic"] == "拍照"
            assert await db.read(lambda c: service.valid(c, job, now))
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
                        "reply_interests": ["露营"],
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
                lambda c: bindings.create(c, target, "", "Asia/Shanghai", now - 3600)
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
                ("profile-name", "小栖，在吗？", "呼唤角色"),
                ("profile-alias", "糯米，你知道吗？", "呼唤角色"),
                ("profile-interest", "最近发现摄影构图很有意思", "摄影"),
                ("profile-like", "我最近开始听古典音乐", "古典音乐"),
                ("passing", "云仔正在整理东西", ""),
            ):
                s = await db.write(lambda c, group=group: seed(c, group))
                assert {"adapter": target.adapter, "group_id": group} in await db.read(
                    lambda c: people.watched_groups(c, now)
                )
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
        world = bindings.create(c, target, "", "Asia/Shanghai", now - 3600)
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
        return {
            "action": "reply",
            "reason": "new_progress",
            "ref": data["thread"][-1][0],
            "tone": "light",
        }

    async def run():
        await db.open()
        service = air.Air(db, SimpleNamespace(run=judge))
        try:
            world = await db.write(
                lambda c: bindings.create(c, target, "", "Asia/Shanghai", now - 3600)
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
                assert (
                    await db.read(
                        lambda c, scope=scope: value(
                            c,
                            "SELECT count(*) FROM candidate WHERE contact_id=?",
                            (scope.contact,),
                        )
                    )
                    == 1
                )
                assert [item[2] for item in calls[-1]] == [body for _, body in messages]
            assert len(calls) == 2
        finally:
            service.clear()
            await db.close()

    asyncio.run(run())
