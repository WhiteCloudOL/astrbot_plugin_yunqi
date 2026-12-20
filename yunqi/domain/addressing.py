"""One scoped form of address for a complete conversational response."""

from __future__ import annotations

import re

from .core import Incoming, Row, normalize
from .expression import parse_speech

_STRUCTURED = re.compile(
    r"`{3}|~~~|^\s*(?:[`\[{}<>/@＠#|$]|[+*-]\s|\d+[.)]\s|[\w.-]+:\s|"
    r"(?:def|class|import|from|return|select|curl|sudo|pip|npm|pnpm|git)\s|"
    r"(?:https?|file)://|[a-z]:[\\/]|[a-z_][\w.]*\s*[=(])|"
    r"^(?:true|false|null|[-+]?\d+(?:\.\d+)?|\"[^\n]*\")\s*$",
    re.I | re.M | re.ASCII,
)
_EXACT = re.compile(
    r"^\s*[/!！#]|\b(?:jsonl?|ya?ml|csv|xml|html|toml|sql)\b|"
    r"(?:只能?|仅|直接|原样)(?:输出|返回|回答|回复|发送)|不要(?:添加|加|带)(?:称呼|前缀)",
    re.I | re.ASCII,
)
_LEADING = re.compile(
    r"\s+|\[[^\[\]\r\n]{1,204}\]|[（(【][^()（）【】\r\n]{1,102}[）)】]|"
    r"</?(?:yunqi_(?:split|break|bubble)|tts|breeze_tts)\s*/?>",
    re.I,
)


def direct(inc: Incoming) -> bool:
    """Check whether a named response can unambiguously address the speaker.

    Args:
        inc: Current authenticated host message.

    Returns:
        False for commands, exact-output tasks and ambiguous group conversations.
    """
    return bool(
        inc.wake
        and inc.addressable
        and not inc.bot
        and not inc.command
        and not _EXACT.search(inc.text)
        and (
            not inc.group
            or (
                all(who == inc.target.bot_account for who in inc.mentions)
                and (
                    not (inc.reply_to or inc.quoted)
                    or inc.reply_to == inc.target.bot_account
                )
            )
        )
    )


def guidance(pref: Row, preferred: str) -> str:
    """Describe a permitted name without embedding it in the stable model prefix.

    Args:
        pref: Validated current-audience address selection.
        preferred: Role-specific guidance for optional forms of address.

    Returns:
        A short instruction to accompany the separately supplied name.
    """
    if pref.get("locked"):
        return (
            "普通对话首句用本轮指定称呼叫对方一次，后续分段不再重复。不要改称或另起昵称。"
        )
    return preferred + " 称呼可自然省略。"


def apply_address(parts: list[str], name: str, caps: dict | None = None) -> list[str]:
    """Apply one vocative before segmentation, keeping native speech controls in place.

    Args:
        parts: Ordered raw assistant text components for a single response.
        name: Authorized locked name, empty when disabled or omitted.
        caps: Current provider's optional speech controls.

    Returns:
        Unmodified components for non-prose, or prose with one opening address.
    """
    if not name or not parts or parse_speech(name, caps).visible != name:
        return parts
    visible = [parse_speech(part, caps).visible for part in parts]
    body = "".join(visible).strip()
    if (
        not body
        or len(body) > 50000
        or _STRUCTURED.search(body)
        or not any(ch.isalpha() for ch in body)
    ):
        return parts
    # A name in ordinary narrative or quoted material is not a greeting. Never
    # replace names, rewrite a quotation, or touch the content of examples.
    called = re.compile(
        r"(?:^|[\s，,。!！?？、~～]|你好|嗨|早安|晚安)"
        + re.escape(normalize(name))
        + r"(?=$|[\s，,。.!！?？、:：~～呀啊哦哟喔]|你好|早安|晚安)"
    )
    if normalize(body).startswith(normalize(name)) or called.search(normalize(body)):
        if body.count(name) < 2 or re.search("[`“”‘’「」『』\"']", body):
            return parts
        # Only a repeated, comma-delimited vocative at a new bubble boundary
        # may be omitted. Never edit a matching word inside ordinary prose.
        opening = re.compile(
            r"(?:^|\n|<yunqi_(?:split|break|bubble)\s*/?>|\[分段\])[ \t]*"
            r"(?P<call>" + re.escape(name) + r"[，,][ \t]*)(?=\S)"
        )
        seen = False
        result = []
        for part in parts:
            cursor, kept = 0, []
            for match in opening.finditer(part):
                if seen:
                    kept.append(part[cursor : match.start("call")])
                    cursor = match.end("call")
                seen = True
            result.append("".join(kept) + part[cursor:])
        return result
    first = next(i for i, text in enumerate(visible) if text.strip())
    original = parts[first]
    offset = 0
    while match := _LEADING.match(original, offset):
        if parse_speech(match[0], caps).visible.strip():
            break
        offset = match.end()
    result = parts.copy()
    result[first] = original[:offset] + name + "，" + original[offset:]
    return result
