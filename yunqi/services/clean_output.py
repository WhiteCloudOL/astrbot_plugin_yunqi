"""Remove standalone delivery records and provider diagnostics from model output only."""

from __future__ import annotations

import re
import time
from datetime import datetime
from itertools import accumulate
from typing import Any

from astrbot.api import logger
from astrbot.api.event import ResultContentType
from astrbot.api.message_components import At, Plain, Reply

from ..domain.core import Problem

_BREAK = re.compile(
    r"\r\n?|\n|</?yunqi_(?:split|break|bubble)[ \t]*/?>|"
    r"(?:\[|【|（|\()[ \t]*(?:分段|气泡分隔|yunqi_split)[ \t]*(?:\]|】|）|\))",
    re.I,
)
_BLOCKED = (
    r"正文输出为空\s*[（(]\s*因思考内容中存在违规内容\s*[）)]\s*[,，]\s*"
    r"请立即降低思考强度(?:\s*[,，]\s*如后缀\s*high\s*换\s*low\s*[,，]\s*"
    r"并检查客户端内置思考强度设置\s*[/／]\s*是否含有过多敏感内容)?[。.!！]?"
)
_FILTER = re.compile(
    r"(?P<fence>^[ \t]{0,3}(?P<ticks>\x60{3,}+|~{3,}+)[\s\S]*?(?:(?P=ticks)|\Z))"
    r"|(?P<blocked>" + _BLOCKED + r")"
    r"|【已送达主动消息[ \t]*·[ \t]*(?P<stamp>[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)】",
    re.M | re.I,
)
_HTTP_ERROR = re.compile(
    r"(?:^|error code|http(?:/[\d.]+)?|status(?:[_ ]?code)?|状态码|response code|请求失败)[\s:：=\[(]*([345]\d\d)\b"
    r"|\b([345]\d\d) (?=bad request|not found|unauthorized|forbidden|too many requests|client error|server error|method not allowed|service unavailable)",
    re.I,
)
_MESSAGES = {
    "http_400": "模型服务拒绝了请求（HTTP 400），请检查模型和请求参数。",
    "unavailable": "模型未启用或不支持此用途。",
    "context_limit": "完整请求超出模型的上下文长度。请缩短输入或改用支持更长上下文的模型。",
    "timeout": "模型请求超时，请稍后再试。",
    "empty": "模型未返回正文。",
    "reasoning_blocked": "模型服务未返回正文，请检查模型的思考强度设置。",
    "format": "模型返回格式无法验证。",
    "plan_coverage": "模型未充分覆盖当天可用时段，原日程已保留。请调整生成倾向、密度或规划模型。",
    "provider": "模型服务暂不可用。",
}
_last: dict[tuple[str, str], float] = {}


class ModelFailure(Problem):
    """Carry a stable, client-safe cause through metering and background tasks."""

    def __init__(self, reason: str):
        if reason.startswith("http_") and re.fullmatch("http_[345][0-9]{2}", reason):
            status = int(reason[-3:])
            self.reason = reason
            self.retryable = status in {408, 425, 429} or (
                status >= 500 and status not in {501, 505}
            )
            message = _MESSAGES.get(reason, f"模型服务请求失败（HTTP {status}）。")
            super().__init__(message, 503 if self.retryable else 422)
            return
        self.reason = reason if reason in _MESSAGES else "provider"
        self.retryable = self.reason not in (
            "reasoning_blocked",
            "unavailable",
            "context_limit",
        )
        super().__init__(
            _MESSAGES[self.reason], 503 if self.reason in ("timeout", "provider") else 422
        )


def diagnose(exc: Exception | str) -> str:
    """Classify a provider failure without retaining the original response.

    Args:
        exc: A failed call or an explicit provider error response.

    Returns:
        A fixed cause code suitable for metrics, including a generic fallback.
    """
    if isinstance(exc, ModelFailure):
        return exc.reason
    if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower():
        return "timeout"
    text = str(exc)[:4096]
    if re.search(
        r"context_length_exceeded|maximum context length|context length (?:limit )?exceeded",
        text,
        re.I,
    ):
        return "context_limit"
    if "正文输出为空" in text and re.search(_BLOCKED, text, re.I):
        return "reasoning_blocked"
    cause = exc
    for _ in range(4):
        for obj in (cause, getattr(cause, "response", None)):
            for key in ("status_code", "status", "code"):
                status = getattr(obj, key, None)
                if key == "code" and isinstance(obj, Problem):
                    continue
                if isinstance(status, (int, str)) and re.fullmatch(
                    r"[345]\d\d", str(status)
                ):
                    return f"http_{status}"
        if not isinstance(cause, Problem) and (
            match := _HTTP_ERROR.search(str(cause)[:4096])
        ):
            return "http_" + (match[1] or match[2])
        cause = getattr(cause, "__cause__", None)
        if not cause:
            break
    if type(exc).__name__ == "BadRequestError":
        return "http_400"
    if re.search(r"\btimed? out\b|\btimeout\b|请求超时", text, re.I):
        return "timeout"
    return "format" if isinstance(exc, Problem) and exc.code == 422 else "provider"


def report(reason: str, *, host: bool = False) -> None:
    """Log a bounded set of failure categories at most once per minute each.

    Args:
        reason: Internal category. Unknown input is replaced with a fixed fallback.
        host: Whether the failed request belongs to the host's regular chat path.
    """
    reason = (
        reason
        if reason in _MESSAGES or re.fullmatch(r"http_[345]\d\d", reason)
        else "provider"
    )
    key = ("chat" if host else "plugin", reason)
    now = time.monotonic()
    if now - _last.get(key, -60.0) >= 60:
        _last[key] = now
        logger.warning("Yunqi model output unavailable source=%s reason=%s", *key)


def _strip(
    parts: list[str], context_stamp: tuple[int, int] | None = None
) -> tuple[list[str], str]:
    """Treat adjacent Plain boundaries as lines, even if a marker spans components."""
    text = "".join(parts)
    echo = context_stamp and "yunqi_turn_context" in text
    if not echo and "已送达主动消息" not in text and "正文输出为空" not in text:
        return parts, ""
    offsets = list(accumulate(map(len, parts), initial=0))
    left: dict[int, int | None] = dict.fromkeys(offsets)
    right: dict[int, int | None] = dict.fromkeys(offsets)
    for token in _BREAK.finditer(text):
        left[token.end()] = token.start()
        right[token.start()] = token.end()
    deleted = []
    if echo:
        # Match only an exact copy of this turn's temporary part. Never strip
        # unrelated JSON, user examples, or a different turn's wording.
        size, fingerprint = context_stamp
        for match in re.finditer("云栖本轮参考资料（", text):
            start, end = match.start(), match.start() + size
            if end <= len(text) and hash(text[start:end]) == fingerprint:
                deleted.append((start, right.get(end) or end))
    for match in _FILTER.finditer(text):
        if match["fence"]:
            continue
        start, end = match.span()
        while start not in left and text[start - 1] in " \t\u3000\ufeff":
            start -= 1
        while end not in right and text[end] in " \t\u3000":
            end += 1
        if start not in left or end not in right:
            continue
        if match["blocked"]:
            return [""] * len(parts), "reasoning_blocked"
        try:
            datetime.fromisoformat(match["stamp"])
        except ValueError:
            continue
        before, after = left[start], right[end]
        if (
            before is not None
            and after is not None
            and text[end:after].startswith("</")
            and text[before:start].startswith("<")
        ):
            start, end = before, after
        elif after is not None:
            end = after
        elif before is not None:
            start = before
        deleted.append((start, end))
    if not deleted:
        return parts, ""
    if echo:
        deleted.sort()
    if not _BREAK.sub("", text[: deleted[0][0]]).strip():
        deleted[0] = 0, deleted[0][1]
    if not _BREAK.sub("", text[deleted[-1][1] :]).strip():
        deleted[-1] = deleted[-1][0], len(text)
    # Retain the original component boundaries, including mixed-media ordering.
    result = []
    cursor = 0
    for i, j in zip(offsets[:-1], offsets[1:], strict=True):
        fragments = []
        while cursor < len(deleted) and deleted[cursor][0] < j:
            a, b = deleted[cursor]
            fragments.append(text[i : max(i, a)])
            i = max(i, b)
            if b > j:
                break
            cursor += 1
        result.append("".join(fragments) + text[i:j])
    if not _BREAK.sub("", "".join(result)).strip():
        return [""] * len(parts), "empty"
    return result, ""


def clean_text(text: str) -> str:
    """Clean model-owned text without changing unrelated messages or fenced examples.

    Args:
        text: An assistant response, never incoming user text.

    Returns:
        The retained content, or an empty string for a standalone diagnostic.
    """
    return _strip([text])[0][0]


def checked_text(text: str) -> str:
    """Clean required generated output before trusting it as task data.

    Args:
        text: Required output or a non-empty string field from a validated model response.

    Returns:
        The retained text in its original formatting.

    Raises:
        ModelFailure: The response is empty or contains a provider diagnostic.
    """
    if not isinstance(text, str) or not text.strip():
        raise ModelFailure("empty")
    parts, reason = _strip([text])
    if reason:
        raise ModelFailure(reason)
    return parts[0]


def _chain(owner: Any, context_stamp: tuple[int, int] | None = None) -> bool:
    """Clean separate runs, keeping non-text content and shared input components intact."""
    chain = owner.chain
    result = []
    changed = False
    index = 0
    while index < len(chain):
        part = chain[index]
        if not isinstance(part, Plain):
            result.append(part)
            index += 1
            continue
        start = index
        while index < len(chain) and isinstance(chain[index], Plain):
            index += 1
        originals = chain[start:index]
        raw = [p.text for p in originals]
        values, reason = _strip(raw, context_stamp)
        if reason == "reasoning_blocked":
            report(reason, host=True)
            owner.chain = []
            return True
        for original, cleaned in zip(originals, values, strict=True):
            if original.text == cleaned:
                result.append(original)
            else:
                changed = True
                if cleaned:
                    result.append(Plain(cleaned))
    if changed:
        if all(
            isinstance(p, (At, Reply)) or isinstance(p, Plain) and not p.text.strip()
            for p in result
        ):
            result.clear()
        owner.chain = result
    return changed and not result


def clean_response(resp: Any, *, context_stamp: tuple[int, int] | None = None) -> bool:
    """Remove artifacts before the native runner writes its assistant message.

    Args:
        resp: AstrBot LLMResponse. Tool and user messages remain untouched.
        context_stamp: Length and ephemeral fingerprint of this turn's temporary part.

    Returns:
        True if the assistant's visible result should be suppressed.
    """
    role = getattr(resp, "role", None)
    if role not in ("assistant", "err") or getattr(resp, "is_chunk", False):
        return False
    text = getattr(resp, "completion_text", "") or ""
    content = getattr(resp, "result_chain", None)
    cause = diagnose(text) if role == "err" else ""
    if cause:
        report(cause, host=True)
    if cause == "reasoning_blocked":
        if content is not None:
            content.chain = []
        else:
            resp.completion_text = ""
        suppressed = True
        has_media = False
    elif content is not None:
        suppressed = _chain(content, context_stamp)
        has_media = any(not isinstance(p, (At, Reply, Plain)) for p in content.chain)
    else:
        cleaned, reason = _strip([text], context_stamp)
        if text != cleaned[0]:
            resp.completion_text = cleaned[0]
        if reason == "reasoning_blocked":
            report(reason, host=True)
        suppressed = bool(reason)
        has_media = False
    if has_media or getattr(resp, "tools_call_name", None):
        return False
    if suppressed:
        # The native runner would otherwise retain a reasoning-only assistant turn.
        if getattr(resp, "reasoning_content", None) or getattr(
            resp, "reasoning_signature", None
        ):
            resp.reasoning_content = None
            resp.reasoning_signature = None
        return True
    if not text.strip() and role == "assistant":
        report("empty", host=True)
        return True
    return False


def clean_result(result: Any, *, context_stamp: tuple[int, int] | None = None) -> bool:
    """Check model-owned delivery chains, including third-party runner errors.

    Args:
        result: The outgoing MessageEventResult, if present.
        context_stamp: Length and ephemeral fingerprint of this turn's temporary part.

    Returns:
        True when cleaning left no visible result to send.
    """
    if not result:
        return False
    check = getattr(result, "is_model_result", None) or getattr(
        result, "is_llm_result", None
    )
    if not check or not check():
        return False
    if getattr(result, "result_content_type", None) == ResultContentType.AGENT_RUNNER_ERROR:
        cause = diagnose("".join(p.text for p in result.chain if isinstance(p, Plain)))
        report(cause, host=True)
        if cause == "reasoning_blocked":
            result.chain = []
            return True
    return _chain(result, context_stamp)
