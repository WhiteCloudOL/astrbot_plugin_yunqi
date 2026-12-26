"""Role-owned facts use the optional partner contract without inventing an event."""

import asyncio
from contextlib import closing
from types import SimpleNamespace

from yunqi.adapters.yunjian import METHODS, Yunjian
from yunqi.domain.core import clock, pack
from yunqi.services import bindings, life, preferences, role_life_sync
from yunqi.storage.database import Database, migrate, rows


def test_character_work_with_role_reference_can_sync(tmp_path):
    """A role-generated private daily artwork can contribute its completed activity fact."""
    now = clock()
    target = bindings.profile_target("host", "stable:role", "角色")
    with closing(migrate(tmp_path / "work.sqlite")) as c:
        w = bindings.create(c, target, "", "Asia/Shanghai", now)
        event = life.event(
            c,
            w,
            life.Event(
                title="完成角色插画",
                start=now - 600,
                end=now - 60,
                status="finished",
                visibility="character",
            ),
            now,
        )
        detail = pack(
            {"restricted": True, "scene": {"role_work": True, "reference_count": 1}}
        )
        c.execute(
            "INSERT INTO asset VALUES(?,?,?,?,?,?,?,?,?,?,1)",
            (
                w,
                "work",
                "角色插画",
                "character",
                None,
                event,
                "a" * 64,
                now - 30,
                "edit",
                detail,
            ),
        )
        fact = role_life_sync.fact(
            c,
            {"kind": "work", "world_id": w, "local_id": "work", "source_id": ""},
            "Asia/Shanghai",
            now,
        )
        assert fact and fact["title"] == "角色插画" and fact["visibility"] == "character"


def test_diary_expiry_wakes_sync_and_invalidates_late_ack(tmp_path):
    """A diary expiring between daily checks must be withdrawn promptly."""
    now = clock()
    target = bindings.profile_target("host", "stable:role", "角色")
    identity = SimpleNamespace(
        inventoried=True,
        source=target.host_key,
        personas={
            target.persona_name: SimpleNamespace(key=target.persona_key, reliable=True)
        },
    )
    with closing(migrate(tmp_path / "diary.sqlite")) as c:
        preferences.initialize(c, {}, "", now)
        w = bindings.create(c, target, "", "Asia/Shanghai", now)
        c.execute("UPDATE world_settings SET settings=?", (pack({"features": ["memory"]}),))
        event = life.event(
            c,
            w,
            life.Event(
                title="整理画册",
                start=now - 900,
                end=now - 120,
                status="finished",
            ),
            now,
        )
        note = life.note(
            c,
            w,
            life.Note(
                title="日记",
                kind="diary",
                at=now - 30,
                expires_at=now + 120,
            ),
        )
        c.execute(
            "INSERT INTO diary_fact SELECT world_id,?,id,revision FROM life_event WHERE id=?",
            (note, event),
        )
        c.execute("UPDATE role_life_sync SET next_at=? WHERE kind='event'", (now + 3600,))
        item = role_life_sync.prepare(c, identity, now)
        assert item["kind"] == "diary"
        ack = dict(status="ok", revision=1, receipt="confirmed", disposition="created")
        role_life_sync.settle(c, item, ack, now)
        role_life_sync.settle(c, item, {}, now + 1)
        assert not role_life_sync.prepare(c, identity, now + 119)
        revoke = role_life_sync.prepare(c, identity, now + 120)
        assert revoke and revoke["action"] == "revoke" and revoke["revision"] == 2
        assert revoke["source_id"] == item["source_id"]


def test_role_life_sync_retries_and_revokes_without_user_attribution(tmp_path):
    """A lost acknowledgement is idempotent, and narrowed sources revoke every derived fact."""
    now = clock()
    target = bindings.profile_target("host", "stable:role", "角色")

    class Partner:
        capable = False
        lost = False

        def __init__(self):
            self.calls = []
            self.facts = {}

        def capabilities(self, *, caller):
            caps = {
                "contract_version": 1,
                "source": ["user_id", "source_session_id"],
                "filters": ["query"],
                "methods": list(METHODS),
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
            if self.capable:
                methods = ["write_role_life_fact", "revoke_role_life_fact"]
                caps["methods"].extend(methods)
                caps["features"] = {
                    "role_life_memory": {
                        "version": 1,
                        "enabled": True,
                        "owner": "role",
                        "idempotent": True,
                        "methods": methods,
                    },
                }
            else:
                caps["features"] = {
                    "role_life_memory": {
                        "version": 1,
                        "enabled": False,
                        "owner": "role",
                        "idempotent": True,
                        "methods": [],
                    }
                }
            return caps

        async def unavailable(self, *args, **kwargs):
            raise AssertionError("Unexpected recall or follow-up")

        query_memories = resolve_refs = poll_invalidations = unavailable
        bind_followup = resolve_followup = cancel_followup = unavailable

        async def write_role_life_fact(self, *, caller, role, fact):
            self.calls.append(("write", fact))
            assert role["persona_key"] == target.persona_key
            assert role["scope"] == "persona"
            assert "user_id" not in role and "source_session_id" not in role
            ident = fact["source_id"]
            previous = self.facts.get(ident)
            self.facts[ident] = fact
            if fact["kind"] == "event" and not self.lost:
                self.lost = True
                raise TimeoutError()
            return {
                "status": "ok",
                "disposition": "duplicate" if previous == fact else "created",
                "receipt": ident,
                "revision": fact["revision"],
            }

        async def revoke_role_life_fact(self, *, caller, role, source_id, revision):
            self.calls.append(("revoke", source_id))
            self.facts.pop(source_id, None)
            return {
                "status": "ok",
                "disposition": "revoked",
                "receipt": source_id,
                "revision": revision,
            }

    def seed(c):
        w = bindings.create(c, target, "", "Asia/Shanghai", now)
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (pack({"features": ["memory"]}), w),
        )
        event = life.event(
            c,
            w,
            life.Event(
                title="整理作品",
                start=now - 3600,
                end=now - 60,
                status="finished",
                visibility="public",
                location="工作室",
            ),
            now,
        )
        life.event(
            c,
            w,
            life.Event(
                title="私人活动",
                start=now - 7200,
                end=now - 7100,
                status="finished",
                visibility="private",
            ),
            now,
        )
        c.execute(
            """INSERT INTO asset VALUES(?,?,?,?,?,?,?,?,?,?,1)""",
            (w, "art", "插画", "public", None, event, "a" * 64, now - 30, "generate", "{}"),
        )
        note = life.note(
            c,
            w,
            life.Note(
                title="日记",
                kind="diary",
                body="私人感想正文",
                at=now - 20,
            ),
        )
        c.execute(
            """INSERT INTO diary_fact
               SELECT world_id,?,id,revision FROM life_event WHERE world_id=? AND id=?""",
            (note, w, event),
        )
        return w, event

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            prefs = preferences.Store(db, None)
            await prefs.open()
            w, event = await db.write(seed)
            identity = SimpleNamespace(
                inventoried=True,
                source=target.host_key,
                personas={
                    target.persona_name: SimpleNamespace(
                        key=target.persona_key, reliable=True
                    )
                },
            )
            partner = Partner()
            owner = SimpleNamespace(
                context=SimpleNamespace(
                    get_registered_star=lambda _: SimpleNamespace(
                        activated=True, star_cls=partner
                    )
                )
            )
            adapter = Yunjian(owner, db, lambda: prefs.current.yunjian_enabled)
            await adapter.sync_role_life(identity)
            assert not partner.calls
            assert adapter.status["role_life_memory"] == "disabled"
            partner.capable = True
            await adapter.sync_role_life(identity)
            await adapter.sync_role_life(identity)
            await db.write(
                lambda c: c.execute(
                    "UPDATE role_life_sync SET next_at=0 WHERE state='pending'"
                )
            )
            await adapter.sync_role_life(identity)
            assert len(partner.facts) == 3
            events = [
                fact
                for action, fact in partner.calls
                if action == "write" and fact["kind"] == "event"
            ]
            assert events[0] == events[1] and events[0]["location"] == "工作室"
            assert all("私人" not in f["summary"] for f in partner.facts.values())
            assert {f["kind"] for f in partner.facts.values()} == {"event", "work", "diary"}

            await db.write(
                lambda c: c.execute(
                    "UPDATE life_event SET visibility='private', revision=revision+1 WHERE world_id=? AND id=?",
                    (w, event),
                )
            )
            await prefs.save(
                preferences.Change(revision=prefs.revision, role_life_memory=False)
            )
            count = len(partner.calls)
            await adapter.sync_role_life(identity)
            assert len(partner.calls) == count
            await prefs.save(
                preferences.Change(revision=prefs.revision, role_life_memory=True)
            )
            await adapter.sync_role_life(identity)
            await adapter.sync_role_life(identity)
            assert not partner.facts
            states = await db.read(lambda c: rows(c, "SELECT state FROM role_life_sync"))
            assert len(states) == 3 and all(r["state"] == "revoked" for r in states)
        finally:
            await db.close()

    asyncio.run(run())
