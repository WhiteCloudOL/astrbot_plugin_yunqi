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
