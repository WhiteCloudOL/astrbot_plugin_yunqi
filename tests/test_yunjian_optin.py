"""Regression coverage for global opt-in and legacy role-level memory choices."""

import asyncio
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.adapters.yunjian import Ticket, Yunjian
from yunqi.domain.core import Incoming, Target, clock, digest, pack, uid
from yunqi.services import outreach, people, preferences
from yunqi.storage.database import Database, value


def test_legacy_opt_in_is_migrated_once_and_withdrawal_retires_jobs(tmp_path):
    """A role setting must not re-enable a later explicit installation-wide opt-out."""
    now = clock()

    def legacy(c):
        target = Target("test", "local", "instance", "bot", "existing", "云")
        w = create_active(c, target, "", "Asia/Shanghai", now)
        c.execute(
            "UPDATE world_settings SET settings=?,delivery=1 WHERE world_id=?",
            (pack({"features": ["memory"]}), w),
        )
        old = pack(preferences.Preferences().model_dump(exclude={"yunjian_enabled"}))
        c.execute(
            "INSERT INTO install_preferences VALUES(1,1,?,?,?)", (old, digest(1, old), now)
        )
        inc = Incoming(
            target, "instance:FriendMessage:one", "one", "访客", "", "", uid(), now, "你好"
        )
        person = people.ingest(c, inc)
        plan = outreach.Plan(
            contact=person.contact,
            kind="care",
            topic="跟进",
            start=now + 600,
            end=now + 1200,
        )
        outreach.create_job(c, w, plan, now, origin="yunjian", source=uid())
        expiring = outreach.create_job(c, w, plan, now, origin="yunjian", source=uid())
        return person, expiring

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            person, expiring = await db.write(legacy)
            store = preferences.Store(db, None)
            await store.open()
            assert store.current.yunjian_enabled and store.revision == 2
            owner = SimpleNamespace(
                context=SimpleNamespace(get_registered_star=lambda name: None)
            )
            adapter = Yunjian(owner, db, lambda: store.current.yunjian_enabled)
            adapter._tickets[expiring] = Ticket(
                person.world, person.contact, person.epoch, "expired", now - 1, person.umo
            )
            await adapter.maintain()
            assert (
                await db.read(
                    lambda c: value(c, "SELECT id FROM job WHERE state='reconfirm'")
                )
                == expiring
            )
            assert (
                await db.read(
                    lambda c: value(c, "SELECT count(*) FROM job WHERE state='reconfirm'")
                )
                == 1
            )
            await store.save(
                preferences.Change(revision=store.revision, yunjian_enabled=False)
            )
            assert (
                await db.read(
                    lambda c: value(c, "SELECT count(*) FROM job WHERE state='reconfirm'")
                )
                == 2
            )
            again = preferences.Store(db, None)
            await again.open()
            assert not again.current.yunjian_enabled and again.revision == 3
            await again.save(
                preferences.Change(revision=again.revision, memory_scope="conversation")
            )
            await store.open()
            assert store.current.memory_scope == "conversation"
        finally:
            await db.close()

    asyncio.run(run())


def test_default_connection_is_enabled_and_missing_is_silent(tmp_path):
    """An absent integration remains enabled, and opting out ends discovery."""
    calls = []
    entry = None

    def discover(name):
        calls.append(name)
        return entry

    owner = SimpleNamespace(context=SimpleNamespace(get_registered_star=discover))
    store = preferences.Store(Database(tmp_path), None)
    adapter = Yunjian(owner, store.db, lambda: store.current.yunjian_enabled)
    assert store.current.yunjian_enabled
    assert store.current.memory_scope == "persona"
    assert adapter.probe()["status"] == "missing"
    entry = SimpleNamespace(activated=False, version="1.7.0")
    assert adapter.probe()["status"] == "unavailable"
    store.current.yunjian_enabled = False
    assert adapter.probe()["status"] == "disabled" and len(calls) == 2


@pytest.mark.parametrize("case", ["scope", "whole_facts"])
def test_group_and_persona_recall_revalidate_only_permitted_sources(tmp_path, case):
    """Revalidate scope and never render a partial correction or a wrongly attributed plan."""
    now = clock()
    target = Target("test", "local", "instance", "bot", "existing", "云")

    def seed(c):
        create_active(c, target, "", "Asia/Shanghai", now)
        private = people.ingest(
            c,
            Incoming(
                target,
                "instance:FriendMessage:one",
                "one",
                "访客",
                "",
                "",
                uid(),
                now,
                "你好",
            ),
        )
        group = people.ingest(
            c,
            Incoming(
                target,
                "instance:GroupMessage:group",
                "one",
                "访客",
                "group",
                "群",
                uid(),
                now,
                "你好",
            ),
        )
        return private, group

    calls = []
    options = []
    private_source = {
        "user_id": "one",
        "source_session_id": "instance:FriendMessage:one",
        "group_id": "",
    }
    group_source = {
        "user_id": "two",
        "source_session_id": "instance:GroupMessage:group",
        "group_id": "group",
    }
    rescheduled = "原定周五去摄影展，" + "讨论行程。" * 75 + "最后改到下周一，还没去。"
    corrected = "以为已经报名，" + "确认详情。" * 300 + "最终没有报名。"

    def item(ident, source):
        return {
            **source,
            "id": ident,
            "revision": 1,
            "ref": {"id": ident, "revision": 1, "binding": "page"},
            "text": "已讨论摄影",
            "subject": "self",
            "event_at": now - 90.5,
            "target_time": {"at": now + 600.0, "precision": "minute"},
            "plan_status": "",
        }

    class Partner:
        newer = False
        revoke_disclosure = False

        def capabilities(self, *, caller):
            caps = {
                "contract_version": 1,
                "source": ["user_id", "source_session_id", "group_id"],
                "filters": ["query", "include_timing"],
                "methods": [
                    "query_memories",
                    "resolve_refs",
                    "poll_invalidations",
                    "bind_followup",
                    "resolve_followup",
                    "cancel_followup",
                ],
                "purposes": ["recall", "followup"],
                "offline_recheck": True,
                "followup": {
                    "max_refs": 1,
                    "max_sends": 1,
                    "audience": "private",
                    "phases": ["generate", "send"],
                },
                "limits": dict(
                    page=5,
                    refs=5,
                    confirmation_seconds=300,
                    followup_seconds=604800,
                    reference_seconds=3600,
                ),
            }
            if self.newer:
                caps["features"] = {
                    "same_user_cross_session": {
                        "version": 1,
                        "enabled": True,
                        "parameter": "same_user_sessions",
                    },
                    "role_life_memory": {
                        "version": 1,
                        "enabled": True,
                        "owner": "role",
                        "idempotent": True,
                        "methods": ["write_role_life_fact", "revoke_role_life_fact"],
                    },
                }
            return caps

        async def query_memories(self, event, **kwargs):
            calls.append(kwargs["source"])
            options.append(kwargs)
            return {
                "status": "ok",
                "binding": "page",
                "items": self.items(event),
            }

        async def resolve_refs(self, event, **kwargs):
            result = self.items(event)
            if self.revoke_disclosure:
                for row in result:
                    row.pop("disclosure", None)
            return {"items": result}

        def items(self, event):
            if case == "whole_facts":
                return [
                    {
                        **item(1, private_source),
                        "text": rescheduled,
                        "plan_status": "pending",
                        "target_time": {
                            "at": 1893456000,
                            "precision": "day",
                            "timezone": "America/Los_Angeles",
                        },
                    },
                    {**item(2, private_source), "text": corrected, "subject": "reported"},
                    {**item(3, private_source), "text": "旧记录" * 500},
                ]
            if self.newer and event.get_group_id():
                return [
                    item(1, private_source),
                    {
                        **item(2, group_source),
                        "disclosure": {"group_id": "group", "allowed": True},
                    },
                    {
                        **item(3, private_source),
                        "disclosure": {"group_id": "group", "allowed": True},
                    },
                ]
            return [item(1, private_source), item(2, group_source)]

        async def poll_invalidations(self, *args, **kwargs):
            return {}

        bind_followup = resolve_followup = cancel_followup = poll_invalidations

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            store = preferences.Store(db, None)
            await store.open()
            private, group = await db.write(seed)
            partner = Partner()
            entry = SimpleNamespace(activated=True, star_cls=partner, version="1.7.0")
            owner = SimpleNamespace(
                context=SimpleNamespace(get_registered_star=lambda name: entry)
            )
            adapter = Yunjian(
                owner, db, lambda: store.current.yunjian_enabled, lambda: "persona"
            )

            def event(scope):
                return SimpleNamespace(
                    unified_msg_origin=scope.umo,
                    get_sender_id=lambda: "one",
                    get_group_id=lambda: scope.group,
                )

            if case == "whole_facts":
                [match] = await adapter.recall(
                    event(private), private, "摄影", automatic=True
                )
                assert match["text"] == rescheduled
                assert (
                    match["subject"] == "当前发言者本人"
                    and match["plan_status"] == "pending"
                )
                lines = (await adapter.lookup(event(private), private, "摄影")).splitlines()
                assert rescheduled in lines[1] and "计划中" in lines[1]
                assert "2029-12-31（仅日期）" in lines[1] and "00:00" not in lines[1]
                assert corrected in lines[2] and "转述" in lines[2]
                assert "未显示" in lines[3] and "旧记录" not in lines[3]
                return
            assert len(await adapter.recall(event(group), group, "摄影")) == 1
            assert calls[-1] == {"group_id": "group", "source_session_id": group.umo}
            assert "其他群友自述" in await adapter.lookup(event(group), group, "摄影")
            assert not await adapter.recall(event(group), group, "摄影", automatic=True)
            assert calls[-1]["user_id"] == "one"
            assert len(await adapter.recall(event(private), private, "摄影")) == 1
            assert calls[-1] == {"user_id": "one"}
            assert "same_user_sessions" not in options[-1]
            assert adapter.status["role_life_memory"] == "unsupported"
            partner.newer = True
            assert len(await adapter.recall(event(private), private, "摄影")) == 1
            assert options[-1]["same_user_sessions"] is True
            assert adapter.status["role_life_memory"] == "unsupported"
            assert len(await adapter.recall(event(group), group, "摄影")) == 1
            assert options[-1]["same_user_sessions"] is True
            assert calls[-1] == {"user_id": "one"}
            [match] = await adapter.recall(event(group), group, "摄影", automatic=True)
            assert match["subject"] == "当前发言者本人"
            assert match["event_at"] == now - 91
            assert match["target_time"] == {"at": now + 600, "precision": "minute"}
            partner.revoke_disclosure = True
            assert not await adapter.recall(event(group), group, "摄影")
            partner.revoke_disclosure = False
            await db.write(
                lambda c: people.consent(
                    c, group.world, group.subject, "memory", False, now
                )
            )
            assert not await adapter.recall(event(group), group, "摄影")
        finally:
            await db.close()

    asyncio.run(run())
