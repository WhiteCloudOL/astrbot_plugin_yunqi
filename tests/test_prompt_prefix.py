"""Keep volatile material out of stable instructions and count each input once."""

import asyncio
import json
from contextlib import closing
from shutil import copyfile

import pytest
from active_roles import create_active

from yunqi.domain.core import Conflict, Incoming, Target, pack
from yunqi.domain.scopes import platform_key
from yunqi.services import air, people
from yunqi.services.prompts import Prompts, estimate, prune_duplicates, public_voice
from yunqi.services.usage import normalize_usage
from yunqi.storage.database import MIGRATIONS, Database, migrate, value


def test_background_fixed_prefix_survives_changes_in_role_and_facts():
    """Template overrides change the prefix, while differing role data cannot."""
    prompts = Prompts()
    active = {k: (v, 0) for k, v in prompts.default.items()}
    data = prompts.examples["outreach"]["input"]
    reply = prompts.compile("outreach", data, active)
    changed = {**data, "persona": 'A "new" voice', "fact": {"day": "tomorrow"}}
    other = prompts.compile("outreach", changed, active)
    assert reply.fixed == other.fixed
    hint = '<yunqi_voice_delivery>用平常的语气说"你好"。</yunqi_voice_delivery>'
    guided = prompts.compile("outreach", data, active, output_hint=hint)
    assert json.loads(guided.dynamic) == {**data, "text_guidance": hint}
    assert guided.fixed == reply.fixed and "text_guidance" not in data
    assert json.loads(other.dynamic) == changed
    assert (
        other.dynamic
        == prompts.compile("outreach", dict(reversed(changed.items())), active).dynamic
    )
    active["outreach"] = ("Keep it short.", 2)
    assert reply.fixed != prompts.compile("outreach", data, active).fixed
    timing = prompts.examples["timing"]["input"]
    assert prompts.compile("timing", timing, active, persona="private") == prompts.compile(
        "timing", timing, active
    )


def test_learning_prefix_and_schema_are_independent_of_private_samples():
    """Task prefixes share evidence constraints but never a speaker or a sample."""
    prompts = Prompts()
    active = {k: (v, 0) for k, v in prompts.default.items()}
    prefixes = set()
    for slot in ("expression", "jargon", "contact_profile", "learning_review"):
        sample = prompts.examples[slot]["input"]
        request = prompts.compile(slot, sample, active)
        prefixes.add(tuple(request.fixed.split("\n\n")[:2]))
        assert '"$ref"' not in prompts.grammar[slot]
        assert json.loads(prompts.grammar[slot])["additionalProperties"] is False
    assert len(prefixes) == 1


def test_temporary_material_suppresses_only_covered_facts():
    """An unrelated temporary plugin block must not hide a pending promise."""
    story = "The last cup has a blue handle."
    payload = {
        "extension": {"persona": "Enjoys pottery.", "voice": "gentle"},
        "book": [story, "A second cup", "A second cup"],
        "shared": story,
        "promise": {"condition": "The kiln is still running."},
    }
    prune_duplicates(payload, ("Enjoys pottery.", "Knowledge:\n" + story))
    assert payload == {
        "extension": {"voice": "gentle"},
        "book": ["A second cup"],
        "promise": {"condition": "The kiln is still running."},
    }


def test_public_voice_preserves_short_traits_and_skips_private_sections():
    """Unmarked multiline private examples must not reach the group writer or judge."""
    persona = (
        "生日：三月初二\n私聊专属称呼：\n只叫对方小熊\n"
        "【表达示例】\n今晚也读一页吧\n语气：\n性格：静\n喜欢听海浪声"
    )
    for brief in (False, True):
        assert "语气：轻松" in public_voice(
            "云", "私聊：\n1. 很想你\n语气：轻松", brief=brief
        )
        result = public_voice("云", persona, brief=brief)
        assert "性格：静" in result and "喜欢听海浪声" in result
        assert not any(item in result for item in ("小熊", "读一页"))
        if not brief:
            assert "三月初二" in result


def test_group_input_budget_preserves_latest_turn_and_own_question():
    """Long older messages cannot displace the actual reply target."""
    thread = [
        [
            f"h{i}",
            {"user_id": "100", "nickname": "群友"},
            "早先的长话题" * 40,
            "",
            -90 + i,
            "user",
            "history",
        ]
        for i in range(12)
    ]
    thread[2][1] = {"user_id": "bot", "nickname": "角色"}
    thread[2][2] = "游戏里你最喜欢谁？"
    thread[2][5] = "assistant"
    thread.extend(
        [f"m{i}", {"user_id": "101"}, "现在正在讨论" * 40, "h2", i, "user", "current"]
        for i in range(11)
    )
    thread.append(["m11", {"user_id": "101"}, "猫", "h2", 11, "user", "current"])
    chosen = air._bounded_thread(thread, "h2")
    assert len(chosen) < len(thread)
    assert sum(item[6] == "current" for item in chosen) == 12
    assert chosen[-1][0] == "m11" and chosen[-1][2] == "猫"
    assert any(item[0] == "h2" and item[5] == "assistant" for item in chosen)
    assert estimate(pack(chosen)) <= air.THREAD_BUDGET + 2
    assert air._clip("旧内容" * 150 + "你喜欢谁？", 240).endswith("你喜欢谁？")


def test_group_reply_compiles_history_once_and_deduplicates_role_hints():
    prompts = Prompts()
    active = {key: (value, 0) for key, value in prompts.default.items()}
    role_hint = "喜欢简短自然地表达感受"
    messages = [
        {"role": "assistant", "sender": {"user_id": "bot"}, "text": "你喜欢谁？"},
        {"role": "user", "sender": {"user_id": "guest"}, "text": "猫"},
    ]
    data = {
        "persona": role_hint,
        "public_thread": "\n".join(pack(item) for item in messages),
        "contribution": {},
        "tone": [role_hint, "light", "light"],
    }
    request = prompts.compile("group_line", data, active)
    compiled = json.loads(request.dynamic)
    assert compiled["public_thread"] == messages
    assert compiled["tone"] == ["light"]
    assert estimate(request.dynamic) < estimate(pack(data))


def test_cached_prompt_revisions_follow_saves_and_restore(tmp_path):
    """Readers reuse committed templates without retaining mutable overrides."""

    async def exercise():
        db = Database(tmp_path)
        await db.open()
        try:
            world = await db.write(
                lambda c: create_active(
                    c,
                    Target("test", "demo", "bot", "account", "persona", "角色"),
                    "",
                    "Asia/Shanghai",
                    10000,
                )
            )
            prompts = Prompts()

            def active(c):
                return prompts.active(c, world)

            def read_repeated(c):
                queries = []
                c.set_trace_callback(queries.append)
                try:
                    first = active(c)
                    assert active(c) == first
                finally:
                    c.set_trace_callback(None)
                assert sum("FROM template_revision" in query for query in queries) == 1
                return first

            original = await db.read(read_repeated)
            original["air"] = ("临时修改", 100)
            assert (await db.read(active))["air"] == (prompts.default["air"], 0)
            await db.write(
                lambda c: prompts.save(c, world, "", "air", 0, "新的判断规则", 10001)
            )
            assert (await db.read(active))["air"] == ("新的判断规则", 1)
            await db.write(lambda c: prompts.save(c, world, "", "air", 1, "", 10002))
            assert (await db.read(active))["air"] == (prompts.default["air"], 0)
        finally:
            await db.close()

    asyncio.run(exercise())


def test_cache_evidence_is_distinct_from_default_zero_and_stream_snapshots():
    """A final cumulative output may omit the cache breakdown seen on an earlier chunk."""
    totals = {"input_other": 100, "input_cached": 0, "output": 12}
    assert normalize_usage({"usage": totals}).cached is None
    zero = {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 0}}
    assert normalize_usage({"usage": zero}).cached == 0
    earlier = normalize_usage(
        {"usage": {"prompt_cache_hit_tokens": 70, "prompt_cache_miss_tokens": 30}}
    )
    final = normalize_usage({"usage": totals}).complete(earlier)
    assert (final.input_tokens, final.cached, final.output_tokens) == (100, 70, 12)
    raw = {
        "input_tokens": 18,
        "cache_creation_input_tokens": 12,
        "cache_read_input_tokens": 70,
    }
    normalized = {"input_other": 30, "input_cached": 70, "output": 9}
    result = normalize_usage({"usage": normalized, "raw_completion": {"usage": raw}})
    assert (result.input_tokens, result.cached, result.cache_write) == (100, 70, 12)
    assert normalize_usage({"usage": raw}).input_tokens == 100


def test_choice_usage_survives_empty_host_totals():
    """Non-streaming gateways can report actual costs only on the first choice."""
    raw = {
        "prompt_tokens": 110,
        "prompt_tokens_details": {"cached_tokens": 70},
        "completion_tokens": 9,
    }
    response = {
        "usage": {"input_other": 0, "input_cached": 0, "output": 0},
        "raw_completion": {"choices": [{"usage": raw}]},
    }
    usage = normalize_usage(response)
    assert (usage.input_tokens, usage.cached, usage.output_tokens) == (110, 70, 9)
    del raw["completion_tokens"]
    assert normalize_usage(response).output_tokens is None
    response["raw_completion"]["usage"] = {"prompt_tokens": 25, "completion_tokens": 3}
    assert normalize_usage(response).cached is None


def test_reported_output_cache_is_not_inferred():
    """Only provider-reported output cache values become actual usage."""
    plain = normalize_usage({"usage": {"input_tokens": 100, "output_tokens": 50}})
    assert plain.output_cached is None
    reported = normalize_usage(
        {
            "usage": {
                "input_tokens": 100,
                "output_tokens": 50,
                "output_tokens_details": {"cached_tokens": 12},
            }
        }
    )
    assert reported.output_cached == 12
    assert (
        normalize_usage(
            {
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 50,
                    "output_tokens_details": {"cached_tokens": 60},
                }
            }
        ).output_cached
        is None
    )


def test_prompt_upgrade_and_scoped_reset(tmp_path):
    """Keep only the latest override, including explicit inheritance and stale edit guards."""
    old = tmp_path / "old"
    old.mkdir()
    for step in MIGRATIONS.glob("*.sql"):
        if int(step.name[:3]) <= 33:
            copyfile(step, old / step.name)
    path = tmp_path / "settings.sqlite"
    target = Target("demo", "local", "bot", "login", "stable", "小云")
    now = 1798000000
    with closing(migrate(path, old)) as c:
        world = create_active(c, target, "", "Asia/Shanghai", now)
        group = people.ingest(
            c, Incoming(target, "bot:GroupMessage:g", "one", "", "g", "", "msg", now)
        ).audience
        for scope, newest in (("", "群友语气"), (group, "")):
            for i, line in enumerate(("旧说明", newest), 1):
                c.execute(
                    "INSERT INTO template_revision VALUES(?,?,?,?,?,?,1)",
                    (world, scope, "air", i, line, now),
                )
        c.commit()
    with closing(migrate(path)) as c:
        prompts = Prompts()
        assert value(c, "SELECT count(*) FROM template_revision") == 2
        inherited = prompts.preview(c, world, "air", group)
        assert inherited["instructions"] == "群友语气" and not inherited["custom"]
        saved = prompts.save(c, world, group, "air", 2, "本群说明", now)
        assert saved["instructions"] == "本群说明"
        assert value(c, "SELECT count(*) FROM template_revision") == 2
        with pytest.raises(Conflict):
            prompts.reset(c, world, "", inherited["guard"], now)
        prompts.reset(c, world, group, saved["guard"], now)
        current = prompts.preview(c, world, "air", group)
        assert current["instructions"] == "群友语气"
        with pytest.raises(Conflict):
            prompts.save(c, world, group, "air", saved["revision"], "过期草稿", now)
        other = prompts.save(c, world, group, "group_line", 0, "本群接话", now)
        prompts.reset(c, world, "", other["guard"], now)
        explicit = prompts.preview(c, world, "group_line", group)
        assert explicit["instructions"] == "本群接话"
        prompts.reset(c, world, group, explicit["guard"], now)
        inherited = prompts.preview(c, world, "air", group)
        assert inherited["instructions"] == "群友语气"
        prompts.reset(c, world, ["global", platform_key("bot")], inherited["guard"], now)
        for slot in ("air", "group_line"):
            assert prompts.active(c, world, group)[slot][0] == prompts.default[slot]
