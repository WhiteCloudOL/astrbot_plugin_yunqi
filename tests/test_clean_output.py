"""Protect outgoing model text without filtering user input or plugin commands."""

from types import SimpleNamespace

import pytest
from astrbot.api.message_components import At, Image, Plain
from astrbot.core.message.message_event_result import MessageEventResult, ResultContentType
from astrbot.core.provider.entities import LLMResponse

from yunqi.domain.core import Problem
from yunqi.domain.outputs import parse
from yunqi.services import clean_output as output

MARK = "【已送达主动消息 · 2026-12-19T18:58:13.361078+08:00】"
BLOCKED = (
    "正文输出为空（因思考内容中存在违规内容），请立即降低思考强度，"
    "如后缀high换low，并检查客户端内置思考强度设置/是否含有过多敏感内容"
)


def test_dialogue_only_output_recovers_plain_text_and_unescaped_newlines():
    """A persona's plain-chat response must not silently cancel an approved group reply."""
    for slot in ("group_line", "outreach"):
        assert parse(slot, "这个好有意思呀", {}) == {"text": "这个好有意思呀"}
        assert parse(slot, '{"text":"第一句\n第二句"}', {}) == {"text": "第一句\n第二句"}
        assert parse(slot, '{"text":""}', {}) == {"text": ""}
        for damaged in (
            '{"text":"缺少结束',
            "<pc_turn_done/>",
            "分析：这个群适合插话",
            "HTTP 503",
            '{"text":"你好","tool":"send"}',
        ):
            with pytest.raises(Problem):
                parse(slot, damaged, {})
    with pytest.raises(Problem):
        parse("air", "可以接话", {})


def test_single_event_reference_and_independent_candidate_validation():
    event = {"event": {"ref": "e1", "facts": "活动已经完成"}}
    for ref in ("e2", "e1 活动记录"):
        result = parse(
            "feeling",
            f'{{"ref":"{ref}","mood":"neutral","impression":"平静","_":0}}',
            event,
        )
        assert result["ref"] == "e1"
    assert parse(
        "reschedule",
        '{"changes":[{"ref":"e2","slot":"18:00"}]}',
        {"event": ["e1", "活动"], "future_slots": ["18:00"]},
    )["changes"] == [{"ref": "e1", "slot": "18:00"}]
    reviews = '{"items":[{"ref":"p0","decision":"use","confidence":0.9,"reason":"有依据","reason_placeholder":null},{"ref":"p1","decision":"use","confidence":0.9,"reason":"有依据"}]}'
    result = parse("learning_review", reviews, {"candidates": [["p0", {}]]})
    assert [item["ref"] for item in result["items"]] == ["p0"]
    with pytest.raises(Problem):
        parse("learning_review", reviews, {"candidates": [["p2", {}]]})


def test_profile_changes_keep_only_independent_verified_fields():
    data = {"fields": {"interest": "兴趣"}, "turns": [["m1", {}, "喜欢摄影"]]}
    raw = '{"changes":[{"field":"interest","value":["摄影"],"refs":["m1"],"confidence":0.95},{"field":"group_rules","value":"新规则","refs":["m1"],"confidence":0.99}]}'
    result = parse("contact_profile", raw, data)
    assert [item["field"] for item in result["changes"]] == ["interest"]
    report = {}
    assert parse("contact_profile", '{"changes":[]}', data, report=report) == {
        "changes": []
    }
    assert report["profile_empty"]
    localized = raw.replace('"interest"', '"兴趣"')
    assert parse("contact_profile", localized, data) == result
    data["fields"]["likes"] = "兴趣"
    assert not parse("contact_profile", localized, data, report=report)["changes"]
    assert not report["profile_empty"]
    assert parse("contact_profile", raw.replace("group_rules", "兴趣"), data) == result


def test_marker_must_be_a_standalone_record_outside_code():
    """A copied log entry can be safely removed without losing a normal reply."""
    assert output.clean_text(MARK) == ""
    assert output.clean_text(MARK + "\r\n昨晚下雨了。") == "昨晚下雨了。"
    assert output.clean_text("上文\n" + MARK + "\n下文") == "上文\n下文"
    assert output.clean_text("[分段]" + MARK + "<yunqi_split/>下文") == "下文"
    assert output.clean_text(MARK + "<yunqi_split/>下文") == "下文"
    for literal in (
        "提到了" + MARK,
        MARK + "是一个标记",
        "~~~\n" + MARK + "\n~~~",
        MARK.replace("12-19", "13-48"),
    ):
        assert output.clean_text(literal) == literal


def test_host_chain_retains_media_order_and_only_filters_assistant_output():
    """Do not destroy shared Plain objects or leave a dangling mention."""
    picture = Image(file="local-test")
    source = Plain(MARK[7:] + "\n还记得吗？")
    chain = MessageEventResult(
        chain=[picture, Plain(MARK[:7]), source, Plain(MARK), Plain(" 第二句")]
    )
    reply = LLMResponse(role="assistant", result_chain=chain)
    assert not output.clean_response(reply)
    assert chain.chain[0] is picture
    assert [p.text for p in chain.chain[1:]] == ["还记得吗？", " 第二句"]
    assert source.text == MARK[7:] + "\n还记得吗？"
    command = MessageEventResult(chain=[At(qq="one"), Plain(MARK)])
    assert not output.clean_result(command) and len(command.chain) == 2
    command.result_content_type = ResultContentType.LLM_RESULT
    assert output.clean_result(command) and not command.chain
    original = LLMResponse(role="user", completion_text=BLOCKED)
    assert not output.clean_response(original) and original.completion_text == BLOCKED


def test_exact_temporary_context_is_not_chat_content_across_plain_parts():
    """Never echo this turn's private context or strip an unrelated JSON example."""
    block = '云栖本轮参考资料（临时）\n{"kind":"yunqi_turn_context","style":"短句"}\n{"memory":"样例"}'
    stamp = len(block), hash(block)
    response = LLMResponse(role="assistant", completion_text=block)
    assert output.clean_response(response, context_stamp=stamp)
    assert not response.completion_text
    text = block.replace("样例", "示例")
    chain = MessageEventResult(
        chain=[Plain(block[:7]), Plain(block[7:] + "\n大家好"), Plain(text)],
        result_content_type=ResultContentType.LLM_RESULT,
    )
    assert not output.clean_result(chain, context_stamp=stamp)
    assert [part.text for part in chain.chain] == ["大家好", text]


def test_diagnostics_never_become_text_or_logs(monkeypatch):
    """Distinct upstream failures expose fixed, rate-limited labels only."""
    records = []
    monkeypatch.setattr(output, "_last", {})
    monkeypatch.setattr(
        output,
        "logger",
        SimpleNamespace(warning=lambda fmt, *args: records.append(fmt % args)),
    )
    for _ in range(2):
        response = LLMResponse(
            role="assistant", completion_text=BLOCKED, reasoning_content="internal"
        )
        assert output.clean_response(response) and response.completion_text == ""
        assert response.reasoning_content is None
    failed = MessageEventResult(
        chain=[Plain("Error: " + BLOCKED)],
        result_content_type=ResultContentType.AGENT_RUNNER_ERROR,
    )
    assert output.clean_result(failed) and not failed.chain
    assert (
        len(records) == 1
        and "reasoning_blocked" in records[0]
        and "high" not in records[0]
        and "正文输出" not in records[0]
    )
    assert output.diagnose(ValueError("Error code: 400 - private detail")) == "http_400"
    assert output.diagnose(TimeoutError()) == "timeout"
    for raw, reason in (("  ", "empty"), (BLOCKED, "reasoning_blocked")):
        with pytest.raises(output.ModelFailure) as exc:
            output.checked_text(raw)
        assert exc.value.reason == reason and BLOCKED not in str(exc.value)
