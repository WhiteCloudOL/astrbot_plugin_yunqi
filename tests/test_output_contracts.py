"""Model transport noise must never choose a recipient or change a decision."""

import json

import pytest

from yunqi.domain.core import Problem, pack
from yunqi.domain.outputs import parse
from yunqi.services.prompts import Prompts


def test_explicit_silence_does_not_become_a_retry_or_visible_control():
    """Read short negative decisions without treating positive prose as approval."""
    data = Prompts().examples["air"]["input"]
    for raw, action in (
        ("NO_REPLY", "skip"),
        ('"skip"', "skip"),
        ("[NO_REPLY]", "skip"),
        ("action: wait", "wait"),
        ("exit", "exit"),
        ('{"action":"skip","reason":"pair_chat","text":""}', "skip"),
    ):
        decision = parse("air", raw, data)
        assert decision["action"] == action and decision["ref"] is None
        assert parse("group_line", raw, {}) == {"text": ""}
    for raw in ("reply", "skip\nreply", '{"action":"skip","tool":"send"}'):
        with pytest.raises(Problem):
            parse("air", raw, data)
    for slot in ("group_line", "outreach"):
        assert parse(slot, "[语气:轻快]杯子出窑了", {})["text"] == "[语气:轻快]杯子出窑了"
        assert parse(slot, '{"text":"[语气:轻快]NO_REPLY"}', {}) == {"text": ""}
        assert parse(slot, '{"text":"[轻笑]我刚才说的是 skip"}', {})["text"]
        for damaged in (
            '{"text":"[轻笑]分析：这里适合接话"}',
            '{"text":"[语气:轻快]{\\"action\\":\\"reply\\"}"}',
            '["杯子出窑了"',
            "[1]杯子出窑了",
        ):
            with pytest.raises(Problem):
                parse(slot, damaged, {})


def test_only_unambiguous_json_blemishes_are_repaired():
    text = '这一段有 ",}"，这一段是数组 [,]。'
    raw = pack({"text": text})
    assert parse("outreach", raw[:-1] + "]}", {}) == {"text": text}
    for damaged in (
        '{"text":["原话"]}',
        '{"text":"原话","tool":"目标"]}',
        '{"text":"原话"]}第二段',
    ):
        with pytest.raises(Problem):
            parse("outreach", damaged, {})
    assert parse("space_comment", "~~~json\n" + raw[:-1] + ",\n}\n~~~", {})["text"] == text
    assert (
        parse("memory_followup", '{"text"："今天怎么安排？"，}', {})["text"]
        == "今天怎么安排？"
    )
    assert (
        parse(
            "diary",
            '{"text":"第一天\n第二天","refs":["e0",],}',
            {
                "events": [["e0", "记录"]],
            },
        )["text"]
        == "第一天\n第二天"
    )
    for malformed in (
        raw + raw,
        "外部说明 " + raw,
        '{"text":"第一段","text":"另一段"}',
        '{"text":"另一段","tool":null}',
        '{"text":"另一段","recipient":"m7"}',
        '{"text":"\\ud804"}',
        '{"text":"\\u0000"}',
        '{"text":"句子被截断',
        '{"text":"一个",,"_":null}',
        '{"text":"一个","_":NaN}',
    ):
        with pytest.raises(Problem) as exc:
            parse("space_comment", malformed, {})
        assert exc.value.code == 422


def test_air_prompt_and_validator_share_only_current_eligible_refs():
    p = Prompts()
    data = {
        **p.examples["air"]["input"],
        "thread": [
            ["h1", {"user_id": "100"}, "历史", "", -5, "user", "history"],
            ["h2", {"user_id": "bot"}, "我也说过", "", 0, "assistant", "current"],
            [
                "m0",
                {"user_id": "100"},
                "我发给你",
                "",
                0,
                "user",
                "current",
                ["200"],
                "",
                "peer",
            ],
            ["m1", {"user_id": "200"}, "大家做了什么", "", 1, "user", "current"],
            ["m2", {"user_id": "300"}, "蹲", "", 2, "user", "current"],
        ],
    }
    req = p.compile("air", data, {k: (v, 0) for k, v in p.default.items()})
    named = json.loads(req.dynamic)
    assert named["rules"]["reply_refs"] == ["m1", "m2"]
    assert "reply_refs" not in data["rules"]
    answer = {"action": "reply", "reason": "open_invitation", "tone": "light"}
    for source in (data, named):
        result = parse("air", pack({**answer, "ref": "m1 大家做了什么"}), source)
        assert result["ref"] == "m1"
        for ref in ("m0", "h1", "h2", "m3", "m1 或 m2", "m1 蹲", None):
            with pytest.raises(Problem):
                parse("air", pack({**answer, "ref": ref}), source)
    ambiguous = {**data, "thread": data["thread"] + [data["thread"][-1]]}
    with pytest.raises(Problem):
        parse("air", pack({**answer, "ref": "m2"}), ambiguous)


def test_explicit_abstention_does_not_require_a_target_or_another_decision():
    data = Prompts().examples["air"]["input"]
    for action, reason in [
        ("wait", "pending_more"),
        ("skip", "pair_chat"),
        ("exit", "closed"),
    ]:
        decision = parse(
            "air",
            pack({"action": action, "reason": reason, "ref": "", "intent": None}),
            data,
        )
        assert (decision["action"], decision["reason"], decision["ref"]) == (
            action,
            reason,
            None,
        )
        assert not decision["intent"] and not decision["use_fact"]
    with pytest.raises(Problem):
        parse("air", '{"action":"reply","reason":"follow_up"}', data)

    assert (
        parse("air", '{"action":"skip","reason":"not_addressed"}', data)["action"] == "skip"
    )
    assert (
        parse("air", '{"action":"wait","reason":"unfinished"}', data)["reason"]
        == "pending_more"
    )
    for reason in ("pair_chat", "occupied", "pending_more", "closed", "uncertain"):
        assert (
            parse("timing", pack({"action": "now", "reason": reason}), {})["action"]
            != "now"
        )
        assert (
            parse("air", pack({"action": "reply", "reason": reason}), data)["action"]
            == "skip"
        )
    for raw in (
        "NO_REPLY",
        "skip",
        "action: skip",
        '{"text": "无需回复"}',
        '{"action":"skip"}',
        "action=wait",
        "（保持沉默）",
    ):
        assert parse("group_line", raw, {}) == {"text": ""}
    for raw in ("reason: discussion", "reply: 好呀", "你好呀\nreason: discussion"):
        with pytest.raises(Problem):
            parse("outreach", raw, {})
    for tag in ("【分段】", "（气泡分隔）", "[语气：轻快]"):
        with pytest.raises(Problem):
            parse("space_comment", pack({"text": tag + "猫咪好可爱"}), {})


def test_copied_question_needs_a_single_unambiguous_live_turn():
    """Reproduce a real model copying the whole question into ref."""
    question = "小栖，你的猫耳杯呢？"
    current = ["m4", {"user_id": "100"}, question, "", 1, "user", "current"]
    history = ["h0", {"user_id": "100"}, "今天真忙", "", -8, "user", "history"]
    data = {"thread": [history, current], "rules": {"跨度秒": 1}, "contribution": {}}
    answer = {
        "action": "reply",
        "reason": "open_invitation",
        "tone": "light",
        "ref": question,
        "use_fact": True,
    }
    reply = parse("air", pack(answer), data)
    assert reply["ref"] == "m4" and not reply["use_fact"]
    for extra in (
        ["m7", {}, "还做别的吗", "", 2, "user", "current"],
        ["h1", {}, question, "", -4, "user", "history"],
    ):
        with pytest.raises(Problem):
            parse("air", pack(answer), {**data, "thread": [history, current, extra]})
    for value in ("1", "蹲", "m8", "小栖…的猫耳杯呢？"):
        with pytest.raises(Problem):
            parse(
                "air",
                pack({**answer, "ref": value}),
                {**data, "thread": [[*current[:2], value, *current[3:]]]},
            )
    with pytest.raises(Problem):
        parse(
            "air",
            pack({**answer, "ref": "m4"}),
            {**data, "rules": {"距末条秒": 40, "跨度秒": 1}},
        )


def test_clock_typography_never_selects_a_different_interval_or_another_day():
    activity = {
        "activity": "画画",
        "start": "8：05",
        "end": "09:00",
        "day": "0",
        "project": None,
    }
    assert (
        parse("plan", pack({"items": [activity]}), {"projects": []})["items"][0]["start"]
        == "08:05"
    )
    for change in ({"day": False}, {"day": 1}, {"start": "24:00"}, {"end": "9:5"}):
        with pytest.raises(Problem):
            parse("plan", pack({"items": [{**activity, **change}]}), {"projects": []})
    data = {
        "event": {"ref": "e1", "title": "画画"},
        "future_slots": ["08:05–09:00", "09:00–11:00"],
    }
    raw = {"changes": [{"ref": "e1", "slot": "8：05 - 09:00"}]}
    assert parse("reschedule", pack(raw), data)["changes"][0]["slot"] == "08:05–09:00"
    for slot in ("08:05", "明天 08:05–09:00", "08:05–11:00", "08:05–09:01"):
        with pytest.raises(Problem):
            parse("reschedule", pack({"changes": [{"ref": "e1", "slot": slot}]}), data)


def test_quoted_confidence_stays_bounded_and_ambiguous_sources_are_not_guessed():
    data = {"candidates": [["p0", {}], ["p1", {}]]}
    good = {"decision": "manual", "confidence": "0.85", "reason": "语境有限", "ref": "p1"}
    assert (
        parse("learning_review", pack({"items": [good]}), data)["items"][0]["confidence"]
        == 0.85
    )
    for bad in (
        {"confidence": "95%"},
        {"confidence": "NaN"},
        {"confidence": "1.01"},
        {"ref": "p9"},
    ):
        with pytest.raises(Problem):
            parse("learning_review", pack({"items": [{**good, **bad}]}), data)
    for ref in ("e1 e2", "m1", "e2: e1", "e4 另一个无关的故事", "e1 随便一个标题"):
        with pytest.raises(Problem):
            parse(
                "feeling",
                pack({"ref": ref, "mood": "neutral", "impression": "平静"}),
                {"event": ["e1", "完成"]},
            )
    event = {"event": {"ref": "e1", "milestone": "观星与占卜记录", "facts": "完成"}}
    for ref in ("e1 观星与占卜记录", "e2", "【e1】"):
        assert (
            parse(
                "feeling",
                pack({"ref": ref, "mood": "neutral", "impression": "平静"}),
                event,
            )["ref"]
            == "e1"
        )
