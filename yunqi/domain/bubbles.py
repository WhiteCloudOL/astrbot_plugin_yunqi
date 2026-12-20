"""Choose safe message boundaries without reconstructing the model's text."""

from __future__ import annotations

import re
from bisect import bisect_left

# Ambiguous multi-line markup is one unit, even when its closing fence is missing.
_LAYOUT = re.compile(
    r"`|~~~|\$|\\(?:begin|end)\{|\\[\[\]]|</?[A-Za-z][\w:-]*[ />]|"
    r"\*\*|__|~~|(?<!\S)[*_](?=\S)|"
    r"^\t|^ {4}\S|^[ \t]*(?:>|#{1,6}\s|[-*+]\s|[•●▪]|\d{1,5}(?:[.)]\s|、)|"
    r"[一二三四五六七八九十]+、|(?:[-*_][ \t]*){3,}$|\|)|\|[^\n|]*\|",
    re.MULTILINE,
)
# Inline structures can stand between two blank lines, but punctuation inside them
# is never a local fallback boundary. Keep numeric identifiers in their original form.
_INLINE = re.compile(
    r"[/\\@＠=$^{}|`]|[*_~]{2}|[^\s.]\.[a-zA-Z]{1,12}(?![a-zA-Z])|"
    r"\d[.:：/-]\d|\d{5}|\]\(|\[\[|(?:\b(?:API|SQL|JSON|HTTP|HTML|SDK|URL)\b)",
    re.IGNORECASE | re.ASCII,
)
_SILENT = re.compile(
    r"[\[\]【】()<>{}（）*_#＃＠%％&+=＝^$|\\`×÷±≤≥∑∫√≈∞π∂≠]|"
    r"\d\s*[-−]\s*\d|\b[a-z]\s*-\s*[a-z]\b|"
    r"\b(?:(?-i:GET|POST|PUT|PATCH|DELETE|IP)|curl|sudo|pip|pnpm|npm|import|def|"
    r"api|token|uid|uuid|id|password|bearer|base64|https?|tts|llm|powershell|ssh|"
    r"yaml|jsonl?|error|traceback|stdout|stderr|tool_call|params)\b|"
    r"\b(?:status|key|secret|cookie|session)\s*[:：]|"
    r"验证码|授权码|邀请码|身份证|手机号|电话号码|卡号|住址|收货地址|微信号|群号|QQ号|"
    r"账[号户]|帐号|银行卡|密码|密钥|口令|学号|工号|"
    r"工具(?:调用|回执|返回|执行)|内部(?:状态|指令|分段)|"
    r"(?:语音|图片|消息)(?:已发送|发送失败)|(?:实际)?图片(?:组件|占位)|"
    r"命令行|代码块|运行结果|返回值|报错信息|请求参数|状态码|数学公式|接口参数|"
    r"发送状态|分段标识|^图片[一二三四五六七八九十\d]*$",
    re.IGNORECASE | re.ASCII,
)
_PAIRS = dict(zip("（([{【〈《「『〔“‘", "）)]}】〉》」』〕”’", strict=True))
_MARK = re.compile(
    r"(?:\r?\n[ \t]*)+|[。！？!?…；;.]+|[（()）\[\]{}【】〈〉《》「」『』〔〕“”‘’\"']"
)
_CONTROL = re.compile(
    r"\[[^\[\]\r\n]{1,100}\]|[（(【][^()（）【】\r\n]{1,100}[）)】]|[@＠][^\s，。！？,!?]{1,80}"
)
_ONLY_PUNCT = re.compile(r"[\s，,。.!?！？;；、…：:]+")
_NOT_SINGLE = re.compile(r"[。！？?!…；;.\r\n“”‘’\"'《》「」『』【】（）()\[\]<>]")
_GREETING = re.compile(r"(?:早[呀啊安哇]|早上好|晚安|晚上好|中午好|你好|嗨嗨)[!！。~～]*")
_REACTION = re.compile(r"[啊哦嗯噢唔呀唉哎诶欸呃哇]{1,4}[？?！!…~～，,。]*")


def _boundaries(text: str) -> list[tuple[int, str]]:
    """Index natural breaks outside paired spans. Unclosed spans stay together."""
    cuts: list[tuple[int, str]] = []
    stack: list[str] = []
    for part in _MARK.finditer(text):
        mark = part[0]
        i, end = part.span()
        if (
            mark in ("'", "’")
            and i
            and end < len(text)
            and text[i - 1].isascii()
            and text[i - 1].isalnum()
            and text[end].isascii()
            and text[end].isalnum()
        ):
            continue
        if stack and stack[-1] in ('"', "'") and mark != stack[-1]:
            continue
        if stack and mark == stack[-1]:
            stack.pop()
        elif mark in _PAIRS:
            stack.append(_PAIRS[mark])
        elif mark in ('"', "'"):
            stack.append(mark)
        elif not stack and end < len(text):
            if "\n" in mark:
                cuts.append((end, "blank" if mark.count("\n") > 1 else "line"))
            elif mark[0] in "。!?！？…；;.":
                if mark == "." and (
                    not text[end].isspace() or i < 3 or not text[i - 3 : i].isalpha()
                ):
                    continue
                if (
                    text[end] in "\ufe0f\u200d\u20e3"
                    or "\U0001f000" <= text[end] <= "\U0001faff"
                    or "\u2600" <= text[end] <= "\u27bf"
                ):
                    continue
                cuts.append((end, "clause" if mark in (";", "；") else "sentence"))
    return cuts


def _spread(starts: list[int], text: str, limit: int) -> list[int]:
    """Merge neighboring complete messages evenly when their number exceeds the cap."""
    if len(starts) <= limit:
        return starts
    picked = [0]
    if limit > 1 and _GREETING.fullmatch(text[: starts[1]].strip()):
        picked.append(starts[1])
    origin = picked[-1]
    index = len(picked) - 1
    remaining = limit - len(picked)
    for n in range(1, remaining + 1):
        target = origin + (len(text) - origin) * n // (remaining + 1)
        low = index + 1
        high = len(starts) - (remaining - n) - 1
        nearby = bisect_left(starts, target, low, high + 1)
        index = min(
            (max(low, nearby - 1), min(high, nearby)),
            key=lambda i: abs(starts[i] - target),
        )
        picked.append(starts[index])
    return picked


def split_text(
    text: str,
    *,
    mode: str = "hybrid",
    minimum: int = 5,
    maximum: int = 180,
    limit: int = 4,
    long_text: str = "keep",
    literals: tuple[str, ...] = (),
    technical: bool = False,
    omit_period: bool = True,
) -> list[str]:
    """Return ordered slices, consuming only whitespace at selected boundaries.

    Args:
        text: Complete response text, never a partial stream chunk.
        mode: Smart respects complete lines, hybrid adds fallback for longer replies,
            rules uses local punctuation, and off or host leaves the source intact.
        minimum: Preferred minimum number of meaningful letters or digits.
        maximum: Soft per-bubble size. A protected span may exceed it.
        limit: Upper bound on bubble count, including the entire remaining tail.
        long_text: Keep an oversized reply, prefer sentences, or prefer paragraphs.
        literals: Configured phrases that opt the whole reply out of splitting.
        technical: Respect explicit line boundaries without punctuation fallback.
        omit_period: Omit a single final Chinese period on a casual single sentence.

    Returns:
        Nonempty message bodies. No splits occur inside balanced punctuation.
    """
    if not text.strip():
        return []
    if (
        mode not in ("smart", "hybrid", "rules")
        or (len(text) > maximum and long_text == "keep")
        or _LAYOUT.search(text)
        or any(token and token in text for token in literals)
    ):
        return [text]

    minimum = max(1, minimum)
    maximum = max(minimum, maximum)
    limit = max(1, limit)
    long = len(text) > maximum
    points = _boundaries(text) if limit > 1 else []
    breaks = {"blank", "line"}
    has_breaks = any(kind in breaks for _, kind in points)
    # Formal answers use their own paragraph boundaries, never inferred sentence cuts.
    fallback = (
        not technical
        and (
            mode == "rules"
            or (mode == "hybrid" and not has_breaks and len(text) >= 24)
            or (long and (long_text == "sentences" or not has_breaks))
        )
        and not _INLINE.search(text)
    )
    # Never cut at a raw character offset. Spread long replies across available
    # slots instead of producing tiny leading fragments and a very large tail.
    target = minimum if mode == "rules" else max(minimum, 9)
    if long:
        goal = min(limit, (len(text) + maximum - 1) // maximum)
        target = max(minimum, len(text) * 2 // (3 * goal))

    starts = [0]
    scanned = units = 0
    for pos, kind in points:
        explicit = kind in breaks
        if not explicit and (
            not fallback or kind == "line" or (kind == "clause" and not long)
        ):
            continue
        chunk = text[scanned:pos]
        units += sum(c.isalnum() for c in _CONTROL.sub("", chunk))
        alone = scanned == starts[-1]
        scanned = pos
        if not units and alone and len(starts) > 1 and _ONLY_PUNCT.fullmatch(chunk):
            starts[-1] = pos
            continue
        short = text[starts[-1] : pos].strip() if pos - starts[-1] <= 16 else ""
        if short and _REACTION.fullmatch(short):
            continue
        if units < (minimum if explicit else target):
            if not (
                explicit
                and len(starts) == 1
                and minimum <= 5
                and _GREETING.fullmatch(short)
            ):
                continue
        starts.append(pos)
        units = 0

    if len(starts) > 1:
        tail = _CONTROL.sub("", text[starts[-1] :])
        if sum(c.isalnum() for c in tail) < minimum:
            starts.pop()
    starts = _spread(starts, text, limit)
    parts = (
        [text[a:b].strip() for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]
        if len(starts) > 1
        else [text]
    )
    if omit_period and not technical:
        for i, item in enumerate(parts):
            end = len(item.rstrip())
            if (
                end >= 2
                and item[end - 1] == "。"
                and item[end - 2].isalpha()
                and not _NOT_SINGLE.search(item, 0, end - 1)
                and not _INLINE.search(item)
                and not _SILENT.search(item)
            ):
                parts[i] = item[: end - 1] + item[end:]
    return parts


def speech_safe(text: str) -> bool:
    """Exclude technical material and identifiers from speech selection.

    Args:
        text: Plain spoken text after provider-specific controls were extracted.

    Returns:
        Whether the segment can be considered for narration. Eligibility, consent,
        duration and the plan's single voice draw are checked by the caller.
    """
    text = text.strip()
    if _LAYOUT.search(text) or _INLINE.search(text) or _SILENT.search(text):
        return False
    if not any(c.isalpha() for c in text):
        return False
    digits = sum(c.isdigit() for c in text)
    return digits < 4 and (digits < 3 or digits * 4 < len(text))
