"""Decode one model envelope, preserving quoted content and the task's closed schema."""

from __future__ import annotations

import json
import math
import re

from pydantic import BaseModel, ValidationError

from .core import Problem, Row
from .expression import parse_speech
from .message_output import ABSTAIN

_FENCED = re.compile(r"(?P<f>\x60{3}|~~~)(?:json)?\s*(\{.*\})\s*(?P=f)", re.I | re.S)
_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]")
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_CHAT_LABEL = re.compile(
    r"[{}<>]|\x60{3}|~~~|(?:^|\n)\s*(?:assistant|user|system|分析|思考过程|判断|理由|回复内容|最终回复)\s*[:：]",
    re.I,
)


class OutputProblem(Problem):
    """Expose a bounded error category without retaining the model's response."""

    def __init__(self, issue: str):
        super().__init__("模型返回了无法验证的内容，已停止该步骤。", 422)
        self.issue = issue


def _unique(items: list[tuple]) -> Row:
    result = dict(items)
    if len(items) != len(result):
        raise OutputProblem("duplicate")
    return result


def _check(value: object, depth: int = 0) -> None:
    if depth > 32:
        raise OutputProblem("structure")
    if isinstance(value, dict):
        for key, item in value.items():
            if _INVALID.search(key):
                raise OutputProblem("json")
            _check(item, depth + 1)
    elif isinstance(value, list):
        for element in value:
            _check(element, depth + 1)
    elif isinstance(value, str) and _INVALID.search(value):
        raise OutputProblem("json")
    elif isinstance(value, float) and not math.isfinite(value):
        raise OutputProblem("number")


def _punctuation(text: str) -> str:
    # Touch separators only outside quoted strings. Never close a truncated
    # object, invent a field, or turn two adjacent objects into one.
    out: list[str] = []
    quoted = escaped = False
    for ch in text:
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "，：":
            ch = "," if ch == "，" else ":"
        elif ch in "}]":
            while out and out[-1] in " \r\n\t":
                out.pop()
            if out and out[-1] == ",":
                out.pop()
                while out and out[-1] in " \r\n\t":
                    out.pop()
                if not out or out[-1] in "{[,:":
                    raise OutputProblem("json")
        out.append(ch)
    return "".join(out)


def decode(raw: str, *, slot: str) -> Row:
    """Read a complete JSON object, or a plain sentence in dialogue tasks only.

    Args:
        raw: Assistant text after transport-level diagnostics were removed.
        slot: Task controlling whether a plain sentence or a silent decision is valid.

    Returns:
        One dictionary ready for task-specific validation.

    Raises:
        OutputProblem: The response is incomplete, ambiguous or not a single object.
    """
    if not isinstance(raw, str) or not raw or len(raw) > 32000:
        raise OutputProblem("size")
    raw = raw.strip().removeprefix("\ufeff").strip()
    dialogue = slot in ("group_line", "outreach")
    if dialogue or slot == "air":
        token = raw[1:-1] if len(raw) >= 2 and raw[0] == raw[-1] == '"' else raw
        if silent := ABSTAIN.fullmatch(token):
            action = (silent["action"] or "skip").lower()
            if dialogue:
                return {"text": ""}
            return {"action": action if action in ("wait", "exit") else "skip"}
    if match := _FENCED.fullmatch(raw):
        raw = match[2]
    try:
        try:
            decoded = json.loads(raw, object_pairs_hook=_unique, strict=False)
        except json.JSONDecodeError as exc:
            if dialogue and raw[exc.pos :] == "]}":
                # Some chat models close an imagined list after the sole
                # string. The decoder must have stopped at that exact bracket.
                decoded = json.loads(
                    raw[: exc.pos] + "}", object_pairs_hook=_unique, strict=False
                )
                if (
                    not isinstance(decoded, dict)
                    or set(decoded) != {"text"}
                    or not isinstance(decoded["text"], str)
                ):
                    raise OutputProblem("json") from None
            elif raw.startswith("{") and raw.endswith("}"):
                decoded = json.loads(
                    _punctuation(raw), object_pairs_hook=_unique, strict=False
                )
            elif (
                dialogue
                and raw
                and not raw.startswith('"')
                and (
                    not raw.startswith("[")
                    or (
                        (cue := re.match(r'\[[^\[\]"\n{},]{1,100}\](?=\s*\S)', raw))
                        and not parse_speech(cue[0]).visible
                    )
                )
                and not _CHAT_LABEL.search(raw)
            ):
                decoded = {"text": raw}
            else:
                raise
        _check(decoded)
    except (ValueError, RecursionError):
        raise OutputProblem("json") from None
    if dialogue:
        if isinstance(decoded, str):
            decoded = {"text": decoded}
        elif (
            isinstance(decoded, dict)
            and decoded.get("action") in ("skip", "wait", "exit")
            and decoded.keys() <= {"action", "reason", "text"}
            and decoded.get("text") in ("", None)
            and isinstance(decoded.get("reason", ""), str)
        ):
            decoded = {"text": ""}
    if not isinstance(decoded, dict):
        raise OutputProblem("structure")
    return decoded


def validate[T: BaseModel](schema: type[T], data: object) -> T:
    """Retry strict validation locally for explicitly typed scalars only.

    Args:
        schema: Model declaring the exact shape and constraints for this task.
        data: A freshly decoded object owned by this attempt.

    Returns:
        The fully validated object, with numeric bounds and validators applied.

    Raises:
        ValidationError: A key, value or type is still invalid.
    """
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        # Reuse the validator's exact paths rather than guessing types from keys.
        # In particular, an ID, nickname or year inside a string stays a string.
        for error in exc.errors(
            include_url=False, include_input=False, include_context=False
        ):
            path, kind = error["loc"], error["type"]
            if not path or kind not in (
                "float_type",
                "int_type",
                "bool_type",
                "extra_forbidden",
            ):
                raise
            parent = data
            for part in path[:-1]:
                if isinstance(parent, dict) and part in parent:
                    parent = parent[part]
                elif (
                    isinstance(parent, list)
                    and isinstance(part, int)
                    and 0 <= part < len(parent)
                ):
                    parent = parent[part]
                else:
                    raise
            field = path[-1]
            if not (
                (isinstance(parent, dict) and field in parent)
                or (
                    isinstance(parent, list)
                    and isinstance(field, int)
                    and 0 <= field < len(parent)
                )
            ):
                raise
            value = parent[field]
            if (
                kind == "extra_forbidden"
                and field in ("_", "reason_placeholder")
                and value in (None, 0, "", [], {})
            ):
                del parent[field]
            elif not isinstance(value, str) or len(value) > 48:
                raise
            elif kind == "float_type" and _NUMBER.fullmatch(value.strip()):
                parent[field] = float(value)
            elif kind == "int_type" and re.fullmatch(r"-?[0-9]+", value.strip()):
                parent[field] = int(value)
            elif kind == "bool_type" and value.strip().lower() in ("true", "false"):
                parent[field] = value.strip().lower() == "true"
            else:
                raise
    return schema.model_validate(data)
