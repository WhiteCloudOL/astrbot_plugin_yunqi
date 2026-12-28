"""Validate model-produced content before it reaches message and media adapters."""

from __future__ import annotations

import re
import unicodedata

from .core import Row
from .expression import parse_speech

# Check only leading role labels and task-shaped containers. Dialogue may contain
# code, literal braces, conversational stage cues or an example later in the line.
_LABEL = re.compile(
    r"""^(?:["']?(?:assistant|system|developer|user|tool|analysis|reasoning|final_answer|"""
    r"""text|回复内容|最终回复|思考过程|判断依据|分析|理由|判断)["']?\s*:"""
    r"|</?(?:think|thinking|analysis|reasoning|assistant|system|developer|user|tool|function|pc_turn_done|at)\b|<\|)",
    re.I,
)
_PROTOCOL = re.compile(
    r"""^[ \t]*["']?(?:(?:action|decision)["']?\s*[:=]|"""
    r"""(?:content|reason|intent|use_fact|recipient|reply|response|assistant|system|analysis|tool|user)["']?\s*:)""",
    re.I | re.M,
)
ABSTAIN = re.compile(
    r"(?:(?:(?:action|decision)\s*[:=：]\s*)?(?P<action>wait|skip|exit|drop)|"
    r"no[_ -]?reply|\[(?:no[_ -]?reply|skip)]|无需回复|不需要回复|不予回复|不发送|不回复|\(保持沉默\))[。.!！]?",
    re.I,
)
_ENVELOPE = re.compile(
    r"""^(?:[~\x60]{3,}(?:json)?\s*)?(?:\[\s*)?\{\s*["']?"""
    r"""(?:text|messages?|content|reply|response|role|action|decision|reason(?:ing)?|"""
    r"""analysis|tool(?:_calls?)?|recipient|target|contact_id|send|error)["']?\s*:""",
    re.I,
)
_RECEIPT = re.compile(
    r"^\s*(?:[\[【(]\s*)?(?:已(?:送达|发出|发送|发)的?主动消息|主动消息已(?:送达|发出|发送|发))"
    r"\s*(?:[\]】)])?[!。.]?\s*$",
    re.M,
)
_ROUTING = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://|file:[\\/]|data:image/|\.\.[\\/]|[a-z]:[\\/]|"
    r"\\\\[^\\\s]+\\|(?:^|\s)/(?:home|users|tmp|var|root|mnt|etc)/|"
    r"</?(?:tool|function)(?:\b|_))",
    re.I,
)
# A public post, comment or one-off memory follow-up has no output-hint channel.
_CHANNEL = re.compile(
    r"</?(?:yunqi_|breeze_tts|tts\b)|[\[【(]\s*(?:yunqi_split|分段|气泡分隔)\s*[\]】)]"
    r"|\[\s*(?:语气|语调|style|tone|話し方)\s*:",
    re.I,
)
_INVISIBLE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")


def validate(slot: str, result: Row) -> None:
    """Reject malformed generated fields before the inference attempt is accepted.

    Args:
        slot: Name of the requested model task.
        result: Already schema-checked data, never a raw provider response.

    Raises:
        ValueError: The content cannot be used by the requested channel.
    """
    if slot == "image_brief":
        if not _INVISIBLE.sub("", result["prompt"]).strip() or any(
            _ROUTING.search(unicodedata.normalize("NFKC", part))
            for part in (result["prompt"], *result["avoid"])
        ):
            raise ValueError("Invalid image description")
        return
    if slot == "vision":
        if any(
            not any(image[key].strip() for key in ("visible", "ocr", "uncertain"))
            for image in result["images"]
        ):
            raise ValueError("Missing image observation or uncertainty")
        return
    if slot not in {"outreach", "group_line", "memory_followup", "moment", "space_comment"}:
        return
    raw = result["text"]
    if not raw:
        # Explicit abstentions are handled by the caller, not by format recovery.
        return
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", raw)).strip()
    if slot in {"outreach", "group_line"}:
        # Verify what the contact would see. Keep the original cues for the
        # voice renderer only if the visible words pass the same checks.
        text = parse_speech(text).visible.strip()
    if ABSTAIN.fullmatch(text):
        result["text"] = ""
        return
    if (
        not text
        or _LABEL.match(text)
        or _PROTOCOL.search(text)
        or _ENVELOPE.match(text)
        or _RECEIPT.search(text)
        or "@" in text
        or "[cq:" in text.casefold()
        or re.match(
            r"^(?:error(?: code)?\s*:|HTTP\s+[345]\d\d\b|请求失败\s*:|模型服务异常)",
            text,
            re.I,
        )
    ):
        raise ValueError("Expected a standalone message")
    if slot in {"moment", "space_comment", "memory_followup"} and _CHANNEL.search(text):
        raise ValueError("Unexpected delivery markup")
    if slot == "space_comment" and (len(raw) > 180 or re.search(r"https?://", text, re.I)):
        raise ValueError("Expected a short plain-text comment")
