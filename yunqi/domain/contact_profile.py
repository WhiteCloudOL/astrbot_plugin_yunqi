"""Context-specific, bounded user and group profile fields."""

import re

from .core import Row, normalize
from .settings import Profile

USER_FIELDS = {
    "language": "常用语言",
    "purpose": "相处偏好",
    "background": "职业学业与个人背景",
    "personality": "性格与交流印象",
    "expertise": "熟悉的领域",
    "interest": "兴趣",
    "likes": "喜欢的事物",
    "dislikes": "不喜欢的事物",
    "communication_style": "聊天习惯",
    "reply_preference": "回复偏好",
    "support_preference": "安慰与支持偏好",
    "contact_preference": "联系偏好",
}
GROUP_FIELDS = {
    "language": "群聊常用语言",
    "purpose": "群聊定位",
    "interest": "群聊话题",
    "expertise": "群友关注的领域",
    "group_atmosphere": "群聊氛围",
    "group_culture": "交流文化",
    "group_participation": "参与偏好",
    "group_activities": "共同活动",
    "reply_preference": "群聊回复偏好",
}
STYLE_FIELDS = {
    "language",
    "purpose",
    "communication_style",
    "reply_preference",
    "dislikes",
    "group_atmosphere",
    "group_culture",
    "group_participation",
}
CONTEXT_CUES = {
    "background": r"工作|上班|学业|学校|职业|生活|认识我|了解我",
    "personality": r"性格|平时|印象|了解我",
    "expertise": r"专业|熟悉|擅长|懂不懂",
    "interest": r"兴趣|爱好|喜欢",
    "likes": r"喜欢|爱好",
    "group_activities": r"活动|安排|聚会|一起",
}


def learned_fields(profile: Profile, group: bool) -> dict[str, str]:
    """Allow inference only for descriptive characteristics, with per-field locks."""
    return {
        key: label
        for key, label in (GROUP_FIELDS if group else USER_FIELDS).items()
        if key not in profile.locked_fields
    }


def profile_context(
    profile: Row,
    *,
    group: bool = False,
    member: bool = False,
    purpose: str = "chat",
    focus: str = "",
    limit: int = 1200,
) -> Row:
    """Select public group context or the corresponding person's relevant preferences."""
    catalog = GROUP_FIELDS if group else USER_FIELDS
    result: Row = {}
    remaining = limit
    fields = list(catalog.items())
    if group and purpose == "air":
        fields.sort(key=lambda item: item[0] not in STYLE_FIELDS)
    for key, label in fields:
        value = profile.get(key)
        if not value or (
            member
            and key
            not in ("language", "communication_style", "reply_preference", "purpose")
        ):
            continue
        body = "、".join(value) if isinstance(value, list) else str(value)
        if (
            key == "contact_preference"
            and purpose != "outreach"
            or key == "support_preference"
            and purpose != "support"
        ):
            continue
        if key not in STYLE_FIELDS and key not in (
            "contact_preference",
            "support_preference",
        ):
            if purpose == "outreach":
                pass
            else:
                cue = CONTEXT_CUES.get(key, "")
                terms = value if isinstance(value, list) else [value]
                if not focus or not (
                    (cue and re.search(cue, focus))
                    or any(
                        normalize(str(term)) in normalize(focus)
                        for term in terms
                        if str(term).strip()
                    )
                ):
                    continue
        result[label] = body[: min(remaining, 240)]
        remaining -= len(result[label])
        if remaining <= 0:
            break
    if (
        not group
        and not member
        and profile.get("birthday")
        and re.search(r"我(?:自己|本人|今年|明年)?的?生日|\bmy birthday\b", focus, re.I)
        and remaining > 0
    ):
        result["本人填写的生日"] = str(profile["birthday"])[: min(remaining, 120)]
    return result
