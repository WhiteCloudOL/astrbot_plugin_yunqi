"""Keep delivery annotations separate from the conversation and rank speech candidates."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Spoken:
    """Visible dialogue, synthesis input and a separate overall direction."""

    visible: str
    speech: str
    instruction: str = ""


# These cues are for removal only. Only a live capability can authorize an event.
_CUE = re.compile(
    r"(?:微微|有点|略带|轻轻|小声|轻声)?(?:"
    r"开心|高兴|快乐|温柔|害羞|难过|委屈|兴奋|惊讶|抱歉|无奈|俏皮|撒娇|低声|促狭|"
    r"轻声|小声|轻轻|低语|耳语|低喃|呢喃|轻快|平静|紧张|哽咽|生气|柔声|愉快|"
    r"笑|笑出声|轻笑|微笑|浅笑|偷笑|大笑|咯咯笑|冷笑|苦笑|哭声?|抽泣|呜咽|"
    r"叹气|叹息|惊呼|吸气|呼气|喘息|呻吟|哀号|喊叫|惨叫|唱歌|哼歌|结巴|停顿(?:一下|\s*[\d.]+\s*秒)?|"
    r"清嗓子?|咳嗽|吸鼻子|咂嘴|啧嘴|打哈欠|打喷嚏|打(?:饱)?嗝|吞咽|干呕|闷哼|"
    r"哼鼻子|laughs?|laughing|chuckles?|giggles?|crying|sobs?|groans?|sighs?|gasps?|"
    r"breath|inhales?|exhales?|whispers?|whispering|shouts?|humming|(?:short )?pause|"
    r"clears? throat|coughs?|sniffs?|yawns?|sneezes?|angry|happy|sad|excited|curious"
    r")(?:地|着)?(?:说话|说道|说|道)?",
    re.I,
)
_RECEIPT = r"(?:(?:语音(?:消息)?已(?:成功)?发送|已发送语音(?:消息)?|工具调用(?:成功|完成|回执))[！!。.]?)"
_DIRECTION = re.compile(r"(?:语气|语调|style|tone|話し方)\s*[:：]\s*(.*)", re.I)
_EVENT = re.compile(r"\[[^\[\]<>`\r\n]{1,100}\]|\([^()<>`\r\n]{1,100}\)")
_STYLE = re.compile(r"[^\[\]<>()`\x00-\x1f]{1,100}")
_SPLIT = r"(?:分段|气泡分隔|yunqi_split)"
_BOUNDARY = (
    r"</?yunqi_(?:split|break|bubble)\s*/?>"
    rf"|\[{_SPLIT}\]|【{_SPLIT}】|（{_SPLIT}）|\({_SPLIT}\)"
)
_LITERAL = (
    r"(?P<literal>(?P<fence>`{3,}+|~{3,}+)[\s\S]*?(?:(?P=fence)|\Z)"
    r"|(?P<ticks>``?)[^\r\n]*?(?P=ticks)|\\[\[（(【][^\n\]）)】]{0,256}[\]）)】]"
    r"|\\</?yunqi_[\w-]+\s*/?>|^(?:\t| {4})[^\r\n]*"
    rf"|\[{_SPLIT}\](?=\([^\r\n)]{{1,2048}}\)|:[ \t]|\[[a-z0-9_.-]+\])"
    rf"""|[“‘「『"'](?:{_BOUNDARY}|</?yunqi_[\w-]+\s*/?>)[”’」』"'])"""
)
_DELIVERY = re.compile(
    _LITERAL + r"|(?P<echo><yunqi_(?P<name>message_format|voice_delivery)\s*>"
    r"[\s\S]*?(?:(?P<closed></yunqi_(?P=name)\s*>)[ \t]*(?:\r?\n)?|\Z))"
    + rf"|(?P<boundary>{_BOUNDARY})",
    re.I | re.M,
)
_TOKEN = re.compile(
    _LITERAL + r"|(?P<internal>^[ \t]*" + _RECEIPT + r"[ \t]*(?:\r?\n|$)"
    r"|(?<=[。！？?!])[ \t]*" + _RECEIPT + r"[ \t]*(?=\r?$)"
    r"|</?(?:yunqi_(?:message_format|voice_delivery|split|break|bubble)|tts|breeze_tts)\s*/?>)"
    r"|(?P<direction>\[(?:语气|语调|style|tone|話し方)[ \t]*[:：](?:[^\[\]\n]|\[[^\[\]\n]*\])*\]?)"
    r"|(?P<token>\[[^\[\]\r\n]{1,102}\]|\([^()\r\n]{1,102}\)|（[^（）\r\n]{1,102}）|【[^【】\r\n]{1,102}】)",
    re.M | re.I,
)
_LINK = re.compile(r"\([^()\r\n]{1,2048}\)")


def normalize_delivery(text: str) -> str:
    """Remove echoed delivery prompts and map explicit breaks to ordinary paragraphs.

    Args:
        text: One uninterrupted run of model-generated text.

    Returns:
        Dialogue with its speech controls intact, ready for history or segmentation.
    """
    if (
        "分段" not in text
        and "气泡分隔" not in text
        and ("_" not in text or "yunqi_" not in text.lower())
    ):
        return text

    def replace(match: re.Match) -> str:
        if match["literal"]:
            return match[0]
        if match["echo"]:
            # An unmatched opening tag in ordinary prose is not a prompt
            # block. The speech parser removes just that tag, not the answer.
            if (
                not match["closed"]
                and match.start()
                and text[match.start() - 1] not in "\r\n"
            ):
                return match[0]
            return ""
        if (
            not match.start()
            or match.end() == len(text)
            or text[match.start() - 1] in "\r\n"
            or text[match.end()] in "\r\n"
        ):
            return ""
        return "\n\n"

    return _DELIVERY.sub(replace, text)


def parse_speech(text: str, caps: dict | None = None) -> Spoken:
    """Separate control-free history from a single speech request.

    Args:
        text: Original reply or selected dialogue, including any style changes.
        caps: Current delivery capabilities. Missing capabilities mean plain speech.

    Returns:
        Three independent fields. A direction is either local or overall, never both.
    """
    text = normalize_delivery(text)
    caps = caps or {}
    mode = (
        caps.get("mode") if caps.get("dynamic_tone") and caps.get("ready", True) else None
    )
    tags = set(caps.get("tags", ()))
    visible: list[str] = []
    parts: list[str] = []
    changes: list[tuple[int, str]] = []
    pending: tuple[int, str] | None = None
    has_words = False

    def append(fragment: str) -> None:
        nonlocal pending, has_words
        if not fragment:
            return
        if fragment.strip():
            # Defer a direction until actual dialogue follows it, skipping empty runs.
            if (
                pending
                and len(changes) < 8
                and (not changes or changes[-1][1] != pending[1])
            ):
                changes.append(pending)
            pending = None
            has_words = True
        visible.append(fragment)
        parts.append(fragment)

    cursor = 0
    for match in _TOKEN.finditer(text):
        if match.start() < cursor:
            continue
        append(text[cursor : match.start()])
        cursor = match.end()
        token = match[0]
        if match["literal"]:
            append(token)
            continue
        if match["internal"]:
            continue
        if token.startswith("[") and (link := _LINK.match(text, cursor)):
            # [label](url) is literal, but a direction followed by (laughs) is not.
            if link[0] not in tags and not _CUE.fullmatch(link[0][1:-1]):
                append(token + link[0])
                cursor = link.end()
                continue
        if token in tags and _EVENT.fullmatch(token):
            if mode in ("free", "fixed"):
                parts.append(token)
            continue
        label = token[1:-1].strip()
        if direction := _DIRECTION.fullmatch(label):
            value = direction[1].strip()
            if token.endswith("]") and (
                (
                    mode == "fixed"
                    and value in caps.get("styles", ())
                    and _STYLE.fullmatch(value)
                )
                or (mode == "free" and re.fullmatch(r"[^\[\]<>`\x00-\x1f]{1,200}", value))
            ):
                # Keep this position even when native events precede the next words.
                pending = (len(parts) if has_words else 0, value)
            continue
        if (
            match["direction"]
            or _CUE.fullmatch(label)
            or re.fullmatch(_RECEIPT, label)
            or re.fullmatch(
                r"用.{1,80}语气(?:说话|说)?|分段|气泡分隔|yunqi_split", label, re.I
            )
        ):
            continue
        append(token)
    append(text[cursor:])
    caption = "".join(visible)
    if not caption.strip():
        return Spoken(caption, "")
    instruction = ""
    if len(changes) == 1 and changes[0][0] == 0:
        instruction = changes[0][1]
    else:
        for offset, style in reversed(changes):
            parts.insert(offset, f"[语气:{style}]")
    return Spoken(caption, "".join(parts).strip(), instruction)


def tone_guidance(caps: dict) -> str:
    """Describe a short, deterministic subset of this turn's supported controls.

    Args:
        caps: Current delivery capabilities, without any provider settings.

    Returns:
        Prompt text or an empty string when no expression controls are available.
    """
    if not caps.get("dynamic_tone") or not caps.get("ready", True):
        return ""
    mode = caps.get("mode")
    rules = []
    if mode == "free":
        rules.append("可在台词前写简短的自然语气，如[语气:略带笑意]。")
    elif mode == "fixed":
        styles = [s for s in caps.get("styles", ()) if _STYLE.fullmatch(s) and len(s) <= 30]
        if styles:
            rules.append(
                "可在台词前选用一种语气，仅限"
                + "、".join(f"[语气:{s}]" for s in styles[:6])
                + "。"
            )
    else:
        return ""
    tags = set(caps.get("tags", ()))
    offered = [
        t
        for t in caps.get("prompt_tags", caps.get("tags", ()))
        if t in tags and len(t) <= 30 and _EVENT.fullmatch(t)
    ]
    if offered:
        preferred = [t for t in ("[轻笑]", "[耳语]", "[停顿]") if t in offered]
        examples = list(dict.fromkeys(preferred + offered))[:4]
        rules.append("确有需要时可用音频事件" + "、".join(examples) + "。")
    if rules:
        rules.append(
            "语气与事件均可省略。只在自然句界改变语气，不要连续或在末尾添加语气，也不要用括号描述动作。"
        )
    return "".join(rules)


_DAILY = re.compile(
    r"今天|刚才|我刚|刚刚|早上|今晚|下班|回家|吃饭|起床|睡醒|终于|给你看|好不容易|没想到|发现|分享"
)
_FEELING = re.compile(
    r"开心|好笑|好气|难过|高兴|好累|无奈|委屈|好烦|居然|竟然|可爱|太.{1,8}了|真棒|好喜欢|哈哈|呜呜"
)
_CARE = re.compile(
    r"别怕|别急|辛苦|放心|加油|慢慢来|抱抱|我在呢|没关系|别担心|陪你|不着急|好好休息|没事的"
)
_GREETING = re.compile(
    r"^(?:早[安啊呀上]?|晚安|午安|好梦|早上好|晚上好|你好|嗨|good (?:morning|night))", re.I
)


def score_speech(
    spoken: Spoken, *, scene: str = "private", relation: str = "normal"
) -> int:
    """Rank the communicative value of speaking one bubble, without drawing odds.

    Args:
        spoken: Already separated dialogue and delivery instructions.
        scene: Current conversation context.
        relation: Relationship tone established for this conversation.

    Returns:
        A higher score favors speech. Non-positive scores keep the bubble as text.
    """
    from .bubbles import speech_safe

    text = spoken.visible.strip()
    if not spoken.speech or not text or not speech_safe(text):
        return 0
    size = sum(char.isalpha() for char in text)
    if not size or re.fullmatch(r"[嗯哦噢呃唔啊诶哎…～~，。！？!? ]{1,4}", text):
        return 0
    score = 5 if 8 <= size <= 50 else 3 if 4 <= size <= 90 else 1
    if size > 140:
        score -= 3
    if _DAILY.search(text):
        score += 5 if scene in ("share", "image") else 3
    if _FEELING.search(text):
        score += 5 if scene == "emotion" else 3
    if _CARE.search(text):
        score += 6 if scene == "comfort" else 4
    if _GREETING.search(text):
        score += 2
    if re.search(r"[!?！？]|[呀啊呢哦啦嘛吧哇][。～~]?$", text):
        score += 2
    if re.search(
        r"(?:我(?:跟|给)你说(?:个事)?|你猜怎么着|然后呢|还有就是|[、，,:：])$", text
    ):
        score -= 3
    if text.startswith(("但是", "不过", "然后", "还有", "所以")):
        score -= 2
    if re.search(r"想你|抱抱|亲爱|宝贝|爱你|陪你", text):
        score += 2 if relation in ("friend", "close") else -3 if relation == "new" else 0
    if scene in ("serious", "long", "group"):
        score -= 2
    elif scene == "voice":
        score += 1
    if spoken.instruction or spoken.speech != text:
        score += 1
    return score
