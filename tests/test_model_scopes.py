"""Keep provider, prompt and billing routes independent of the selected role."""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from shutil import copyfile
from types import SimpleNamespace

import pytest
from active_roles import enable

from yunqi.adapters.providers import Providers
from yunqi.domain import layers, limits
from yunqi.domain.core import Conflict, Incoming, Problem, Target, clock, pack, uid, unpack
from yunqi.domain.policy import access, settings
from yunqi.domain.scopes import platform_key
from yunqi.services import bindings, model_scope, output_settings, people, platforms, usage
from yunqi.services.prompts import Prompts
from yunqi.storage.database import MIGRATIONS, Database, migrate, restore_file, value
from yunqi.web import control, forms

A = Target("host", "aiocqhttp", "one", "111", "role", "小栖")
B = replace(A, adapter="two", bot_account="222")
TZ = "Asia/Shanghai"


def _send(c, target, at, user="42", group=""):
    origin = f"GroupMessage:{group}" if group else f"FriendMessage:{user}"
    return people.ingest(
        c,
        Incoming(
            target, f"{target.adapter}:{origin}", user, "好友", group, "", uid(), at, "你好"
        ),
    )


def _home(c, target, at, *adapters):
    w = bindings.create(
        c,
        bindings.profile_target(target.host_key, target.persona_key, target.persona_name),
        "",
        TZ,
        at,
    )
    enable(c, w, *adapters)
    return w


def test_layer_precedence_and_prompt_cache_are_scoped_by_endpoint(tmp_path):
    """A member's edits take priority only inside the selected group and login."""
    now = clock()
    with closing(migrate(tmp_path / "one.sqlite")) as c:
        w = _home(c, A, now, "one", "two")
        own = _send(c, A, now, group="club")
        friend = _send(c, A, now, user="43", group="club")
        other = _send(c, B, now, group="club")
        platform = model_scope.Change(
            level="adapter",
            endpoint="one",
            revision=0,
            config={
                "models": {"air": "platform"},
                "model_policy": {"air": {"fallback": "backup", "attempts": 7}},
            },
        )
        model_scope.save(c, w, platform)
        with pytest.raises(Conflict):
            model_scope.save(c, w, platform)
        model_scope.save(
            c,
            w,
            model_scope.Change(
                level="contact",
                contact=own.contact,
                revision=0,
                config={
                    "models": {"text": "group"},
                    "model_policy": {"text": {"fallback": ""}},
                },
            ),
        )
        model_scope.save(
            c,
            w,
            model_scope.Change(
                level="contact",
                contact=own.subject,
                revision=0,
                config={
                    "models": {"text": "member"},
                    "model_policy": {"default": {"attempts": 2}},
                },
            ),
        )
        group = access(c, w, friend.subject, now).config
        member = access(c, w, own.subject, now).config
        assert group.models["air"] == "group" and member.models["air"] == "member"
        assert group.model_policy["air"].attempts == 7
        assert member.model_policy["air"].attempts == 2
        assert member.model_policy["air"].fallback == ""
        assert not access(c, w, other.subject, now).config.models
        assert not settings(c, w)[1].models
        assert settings(c, w, adapter="one")[1].models["air"] == "platform"
        prompts = Prompts()
        prompts.save(c, "", ["global"], "air", 0, "全局", now)
        prompts.save(c, w, platform.keys(c, w), "air", 0, "平台", now)
        prompts.save(c, w, own.contact, "air", 0, "群内", now)
        prompts.save(c, w, own.subject, "air", 0, "仅对本人", now)
        assert prompts.preview(c, w, "air", own.subject)["origin"] == "本群"
        assert prompts.active(c, w, own.subject)["air"][0] == "仅对本人"
        assert prompts.active(c, w, friend.subject)["air"][0] == "群内"
        assert prompts.active(c, w, other.subject)["air"][0] == "全局"
        prompts.save(c, w, own.subject, "air", 1, "", now)
        assert prompts.active(c, w, own.subject)["air"][0] == "群内"


def test_manual_global_trial_does_not_accidentally_charge_the_only_platform(tmp_path):
    """A dry run and generation agree on model, template and quota when no chat is selected."""

    async def verify():
        prompts = Prompts()
        db = Database(tmp_path)
        await db.open()
        try:
            now = clock()

            def seed(c):
                w = _home(c, A, now, "one")
                change = model_scope.Change(
                    level="adapter",
                    endpoint="one",
                    revision=0,
                    config={"models": {"text": "local"}},
                )
                model_scope.save(c, w, change)
                prompts.save(c, w, change.keys(c, w), "timing", 0, "平台特有的语气", now)
                usage.save_quota(
                    c,
                    w,
                    usage.Quota(
                        level="adapter",
                        endpoint="one",
                        dimension="global",
                        cap=0,
                    ),
                    now,
                )
                return w, bindings.binding(c, w)["epoch"]

            w, epoch = await db.write(seed)
            calls = []

            async def generate(**request):
                calls.append((request["chat_provider_id"], request["system_prompt"]))
                return SimpleNamespace(
                    completion_text=json.dumps(prompts.examples["timing"]["output"])
                )

            async def no_chat(*_):
                return ""

            ctx = SimpleNamespace(
                llm_generate=generate,
                get_all_providers=lambda: [
                    SimpleNamespace(meta=lambda k=k: SimpleNamespace(id=k, model=k))
                    for k in ("default", "local")
                ],
            )
            rt = SimpleNamespace(
                db=db,
                prompts=prompts,
                activation="starting",
                session=no_chat,
                preferences=SimpleNamespace(revision=1),
                providers=Providers(
                    ctx, db, prompts, lambda: False, defaults=lambda: {"text": "default"}
                ),
            )
            for endpoint, choice in [("one", "local"), ("", "default")]:
                form = forms.Trial(slot="timing", endpoint=endpoint)
                preview = await control._trial(rt, w, epoch, form)
                assert preview["selection"]["id"] == choice
                if not endpoint:
                    form.confirm, form.stamp = True, preview["stamp"]
                    await control._trial(rt, w, epoch, form)
            assert (
                len(calls) == 1
                and calls[0][0] == "default"
                and "平台特有的语气" not in calls[0][1]
            )
            assert (
                await db.read(
                    lambda c: value(c, "SELECT platform_scope FROM usage_request")
                )
                == ""
            )
            with pytest.raises(usage.BudgetExceeded):
                await db.write(
                    lambda c: usage.reserve(
                        c, usage.Call(w, "timing", "local", "local", now, 20)
                    )
                )
        finally:
            await db.close()

    asyncio.run(verify())


def test_limits_intersect_and_capture_price_for_the_actual_login(tmp_path):
    """A private limit, an account budget and a platform rule share only eligible calls."""
    now = clock()
    with closing(migrate(tmp_path / "limits.sqlite")) as c:
        w = _home(c, A, now, "one", "two")
        friend = _send(c, A, now)
        member = _send(c, A, now, group="club")
        other = _send(c, B, now)
        adapter = {"level": "adapter", "endpoint": "one"}
        who = {"level": "contact", "contact": friend.contact}
        usage.save_quota(c, w, usage.Quota(dimension="global", cap=0, mode="notify"), now)
        usage.save_quota(c, w, usage.Quota(**adapter, dimension="global", cap=50), now)
        usage.save_quota(c, w, usage.Quota(**who, dimension="person", cap=35), now)
        usage.save_quota(c, w, usage.Quota(**who, dimension="global", cap=25), now)
        model_scope.save(
            c,
            w,
            model_scope.Change(
                **who, revision=0, config={"prices": {"m": {"input": 2, "output": 4}}}
            ),
        )
        call = usage.Call(w, "air", "p", "m", now, 20, 5, friend.contact)
        ident = usage.reserve(c, call)
        with pytest.raises(usage.BudgetExceeded):
            usage.reserve(c, call)
        assert limits.blocked(c, w, access(c, w, friend.contact, now).contact, ["air"], now)
        usage.settle(c, ident, usage.Usage(18, 2), 0)
        assert value(
            c, "SELECT cost FROM usage_request WHERE id=?", (ident,)
        ) == pytest.approx(44e-6)
        with pytest.raises(usage.BudgetExceeded):
            usage.reserve(c, replace(call, contact=member.subject))
        usage.reserve(c, replace(call, contact=other.contact))
        usage.reserve(c, replace(call, contact=member.subject, estimate=10))
        local = usage.quotas(c, w, now, model_scope.Scope(**who))
        assert {(r["source"], r["used"], r["reserved"]) for r in local} == {
            ("全局", 20, 40),
            ("平台", 20, 15),
            ("会话", 20, 0),
            ("个人账号", 20, 15),
        }
        with pytest.raises(Problem):
            usage.reserve(c, replace(call, endpoint="two"))


def test_legacy_conflicts_preserve_the_original_conversation_and_unsettled_cost(tmp_path):
    """Move conflicting roles, group prompts and pending usage without recharging old work."""
    old = tmp_path / "legacy"
    old.mkdir()
    for step in MIGRATIONS.glob("*.sql"):
        if int(step.name[:3]) <= 36:
            copyfile(step, old / step.name)
    path = tmp_path / "old.sqlite"
    now = clock()
    target = replace(A, persona_key="another", persona_name="小森")
    with closing(migrate(path, old)) as c:
        former = _home(c, A, now, "one")
        later = _home(c, target, now, "one")
        previous = _send(c, A, now, group="club")
        newer = _send(c, target, now + 1, user="43")
        for w, model in ((former, "previous"), (later, "recent")):
            c.execute(
                "UPDATE world_settings SET settings=? WHERE world_id=?",
                (
                    pack(
                        {
                            "models": {"text": model},
                            "model_policy": {"air": {"attempts": 5}},
                        }
                    ),
                    w,
                ),
            )
            c.execute(
                "INSERT INTO template_revision VALUES(?, '', 'air',1,?,?,1)",
                (w, model, now),
            )
        c.execute(
            "INSERT INTO template_revision VALUES(?,?,'air',2,'club',?,1)",
            (former, previous.contact, now),
        )
        c.execute(
            "INSERT INTO quota_rule VALUES('old',?,'world','','total','total',30,'2026-01-01',?,100,'estimate',1)",
            (former, TZ),
        )
        c.execute(
            """INSERT INTO usage_request(id,world_id,module,provider_id,model,started_at,state,estimate,output_bound)
            VALUES('reserved',?,'plan','p','m',?,'reserved',10,5)""",
            (former, now),
        )
        c.commit()
    with closing(migrate(path)) as c:
        assert "models" not in unpack(
            value(c, "SELECT settings FROM world_settings WHERE world_id=?", (former,))
        )
        assert settings(c, former)[1].models["text"] == "recent"
        assert access(c, former, previous.subject, now).config.models["text"] == "previous"
        assert access(c, later, newer.contact, now).config.models["text"] == "recent"
        prompts = Prompts()
        assert prompts.active(c, former, previous.subject)["air"][0] == "club"
        assert prompts.active(c, later, newer.contact)["air"][0] == "recent"
        level = model_scope.Scope(level="adapter", endpoint="one")
        assert usage.quotas(c, later, now, level)[0]["reserved"] == 15
        usage.settle(c, "reserved", usage.Usage(11, 1), 0)
        rule = usage.quotas(c, later, now, level)[0]
        assert (rule["reserved"], rule["used"]) == (0, 12)
        c.commit()
    with closing(migrate(path)) as c:
        assert usage.quotas(c, later, now, level)[0]["used"] == 12
        assert value(c, "SELECT count(*) FROM quota_rule") == 1


def test_orphaned_settings_bind_only_on_the_first_platform_selection(tmp_path):
    """A role without a verified legacy route should not shadow any installation defaults."""
    now = clock()
    with closing(migrate(tmp_path / "pending.sqlite")) as c:
        w = bindings.create(c, bindings.profile_target("host", "role", "小栖"), "", TZ, now)
        model_scope.stage(c, w, {"settings": {"models": {"background": "first"}}})
        assert not settings(c, w)[1].models
        inventory = [
            dict(id=key, platform="aiocqhttp", account="", online=False, configured=True)
            for key in ("one", "two", "three")
        ]
        for revision, ids in enumerate((["one", "two"], ["three"]), 0):
            selection = platforms.RoleSelection(
                world=w, epoch=1, revision=revision, enabled=ids
            )
            platforms.save(c, [selection], inventory, now)
        assert settings(c, w, adapter="one")[1].models["plan"] == "first"
        assert settings(c, w, adapter="two")[1].models["plan"] == "first"
        assert not settings(c, w, adapter="three")[1].models
        assert not value(c, "SELECT 1 FROM model_pending")
        assert not model_scope.bind_pending(c, w, "three")
        assert not value(
            c, "SELECT 1 FROM model_choice WHERE scope=?", (platform_key("three"),)
        )


@pytest.mark.parametrize("legacy", [True, False])
def test_restore_keeps_new_limits_and_models_on_their_real_routes(tmp_path, legacy):
    """A restore may roll back history, never the host's later provider and delivery limits."""
    generation = tmp_path / "migrations"
    generation.mkdir()
    for step in MIGRATIONS.glob("*.sql"):
        if not legacy or int(step.name[:3]) <= 36:
            copyfile(step, generation / step.name)
    now = clock()
    path = tmp_path / "yunqi.sqlite"
    backup = tmp_path / "backups" / "before.sqlite"
    backup.parent.mkdir()
    scope = model_scope.Scope(level="adapter", endpoint="one")
    channel = output_settings.Selection(level="adapter", endpoint="one")
    with closing(migrate(path, generation)) as c:
        w = _home(c, A, now, "one")
        if legacy:
            c.execute(
                "UPDATE world_settings SET settings=?",
                (pack({"models": {"air": "old"}, "denied": ["publish"]}),),
            )
            c.execute(
                """INSERT INTO usage_request(id,world_id,module,provider_id,model,started_at,state,input_tokens,output_tokens)
                         VALUES('record',?,'air','host','test',?,'settled',10,5)""",
                (w, now),
            )
        else:
            request = usage.reserve(c, usage.Call(w, "air", "host", "test", now, 10, 5))
            usage.settle(c, request, usage.Usage(10, 5), 0)
        c.commit()
        with closing(sqlite3.connect(backup)) as before:
            c.backup(before)
    with closing(migrate(path)) as c:
        snap = model_scope.snapshot(c, w, scope)
        model_scope.save(
            c,
            w,
            model_scope.Change(
                **scope.model_dump(),
                revision=snap["revision"],
                config={"models": {"air": "current"}},
            ),
        )
        Prompts().save(c, w, scope.keys(c, w), "air", 0, "current instruction", now)
        usage.save_quota(
            c, w, usage.Quota(**scope.model_dump(), dimension="global", cap=50), now
        )
        current, _ = output_settings.inspect(c, w, 1, channel, now)
        output_settings.save(
            c,
            w,
            1,
            output_settings.Change(
                **channel.model_dump(), revision=current.version, overrides={"limit": 2}
            ),
            now,
        )
        layers.store(
            c,
            platform_key("one"),
            {"rules": {"air": "quiet"}, "proactive_delivery": True},
            "one",
        )
        c.commit()
    restore_file(tmp_path, backup.name)
    with closing(migrate(path)) as c:
        saved, cfg = settings(c, w, adapter="one")
        assert not layers.SEPARATE.intersection(unpack(saved["settings"]))
        assert not saved["delivery"]
        assert cfg.models["air"] == "current"
        assert cfg.rules.air == "quiet"
        assert ("publish" in cfg.denied) == legacy
        assert Prompts().active(c, w, scope.keys(c, w))["air"][0] == "current instruction"
        assert output_settings.inspect(c, w, 1, channel, now)[0].options.limit == 2
        assert [(r["cap"], r["used"]) for r in usage.quotas(c, w, now, scope)] == [(50, 15)]
        assert not settings(c, w, adapter="two")[1].models


@pytest.mark.parametrize("method", ["portable", "transfer"])
def test_pre_scope_staging_does_not_override_an_active_platform(tmp_path, method):
    """Pending review restrictions must never spread to live roles on the same bot."""
    old = tmp_path / "legacy"
    old.mkdir()
    for step in MIGRATIONS.glob("*.sql"):
        if int(step.name[:3]) <= 36:
            copyfile(step, old / step.name)
    now = clock()
    incoming = replace(A, persona_key="other", persona_name="小森")
    profile = bindings.profile_target(
        incoming.host_key, incoming.persona_key, incoming.persona_name
    )
    path = tmp_path / "yunqi.sqlite"
    with closing(migrate(path, old)) as c:
        active = _home(c, A, now, "one")
        staged = _home(c, incoming, now, "one")
        c.execute("UPDATE binding_head SET state='paused' WHERE world_id=?", (staged,))
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?",
            (
                pack(
                    {
                        "features": [],
                        "rules": {"contacts": {"private": False}},
                        "denied": ["draw"],
                    }
                ),
                staged,
            ),
        )
        if method == "portable":
            c.execute(
                "INSERT INTO audit(world_id,actor,action,subject,at) VALUES(?,'admin','portable.import','',?)",
                (staged, now),
            )
        else:
            previous = _home(c, replace(A, persona_key="previous", persona_name="old"), now)
            c.execute(
                "UPDATE binding_head SET state='retired' WHERE world_id=?", (previous,)
            )
            c.execute(
                "INSERT INTO transfer VALUES(?,?,?,'[]','staged',?,NULL)",
                (uid(), previous, staged, now),
            )
        c.commit()
        (tmp_path / "backups").mkdir(exist_ok=True)
        with closing(sqlite3.connect(tmp_path / "backups" / "legacy.sqlite")) as backup:
            c.backup(backup)
    with closing(migrate(path)) as c:
        assert "memory" in settings(c, active)[1].features
        saved, restricted = settings(c, staged)
        assert not restricted.features and restricted.denied == ["draw"]
        assert not restricted.rules.contacts["private"] and not saved["delivery"]
        assert not layers.SEPARATE.intersection(unpack(saved["settings"]))
        assert not value(c, "SELECT 1 FROM policy_pending WHERE world_id=?", (staged,))
    restore_file(tmp_path, "legacy.sqlite")
    with closing(migrate(path)) as c:
        assert not settings(c, staged)[1].features
        assert "memory" in settings(c, active)[1].features
        bindings.activate(c, staged, 1, profile, now + 1)
        _, accepted = settings(c, staged)
        assert "memory" in accepted.features and "draw" not in accepted.denied
        assert not value(c, "SELECT 1 FROM config_version WHERE namespace='staging'")


def test_erasure_purges_only_the_private_or_group_member_overrides(tmp_path):
    """Erasing one person cannot leave cached personal text or erase a group or sibling login."""
    now = clock()
    with closing(migrate(tmp_path / "remove.sqlite")) as c:
        w = _home(c, A, now, "one", "two")
        own = _send(c, A, now)
        group = _send(c, A, now, group="club")
        sibling = _send(c, B, now)
        prompts = Prompts()
        paths = {}
        for ident, name in [
            (own.subject, "private"),
            (group.contact, "club"),
            (group.subject, "member"),
            (sibling.subject, "other"),
        ]:
            choice = model_scope.Change(
                level="contact", contact=ident, revision=0, config={"models": {"air": name}}
            )
            model_scope.save(c, w, choice)
            paths[ident] = choice.keys(c, w)
            prompts.save(c, w, ident, "air", 0, name, now)
        c.commit()
        c.execute("PRAGMA query_only=ON")
        assert prompts.active(c, w, paths[own.subject])["air"][0] == "private"
        assert prompts.active(c, w, paths[group.subject])["air"][0] == "member"
        c.execute("PRAGMA query_only=OFF")
        for ident in (own.subject, group.subject):
            revision = value(
                c, "SELECT revision FROM contact WHERE world_id=? AND id=?", (w, ident)
            )
            people.erase(c, w, ident, revision, now + 1)
            key = (paths[ident][-1],)
            assert not value(c, "SELECT 1 FROM model_choice WHERE scope=?", key)
            assert not value(c, "SELECT 1 FROM template_revision WHERE scope=?", key)
            with pytest.raises(Problem):
                model_scope.save(
                    c,
                    w,
                    model_scope.Change(
                        level="contact",
                        contact=ident,
                        revision=0,
                        config={"models": {"text": "stale"}},
                    ),
                )
        c.commit()
        c.execute("PRAGMA query_only=ON")
        assert prompts.active(c, w, paths[own.subject])["air"][0] != "private"
        assert prompts.active(c, w, paths[group.subject])["air"][0] == "club"
        assert prompts.active(c, w, paths[sibling.subject])["air"][0] == "other"
        assert access(c, w, group.contact, now + 1).config.models["air"] == "club"
        assert access(c, w, sibling.subject, now + 1).config.models["air"] == "other"
