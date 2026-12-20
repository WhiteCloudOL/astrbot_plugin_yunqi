"""Bounded role profile projections for chat and independent generation."""

from __future__ import annotations

from collections.abc import Collection

from .core import Row
from .settings import PersonaData

PROFILE_LABELS = {
    "label": "名字",
    "aliases": "别名",
    "occupation": "身份职业学业",
    "personality": "性格",
    "values": "价值观",
    "persona": "角色经历",
    "age": "年龄",
    "birthday": "生日",
    "gender": "性别",
    "species": "种族",
    "home": "常住地",
    "baseline": "平常心情",
    "interests": "兴趣爱好",
    "likes": "喜欢的事物",
    "dislikes": "不喜欢的事物",
    "habits": "生活习惯",
    "diet": "饮食偏好",
    "skills": "擅长的事物",
    "goals": "生活目标",
    "appearance": "外貌",
    "wardrobe": "衣着偏好",
    "voice": "表达风格",
    "social_style": "社交行为风格",
    "examples": "表达示例",
    "boundaries": "角色边界",
}


def profile_values(
    cfg: PersonaData,
    *,
    limit: int,
    include: Collection[str] | None = None,
    omit: Collection[str] = (),
) -> Row:
    """Include each populated role fact within a shared character budget.

    Args:
        cfg: Saved profile fields.
        limit: Maximum approximate text length, including field names.
        include: Fields relevant to the current task, or all when omitted.
        omit: Fields provided elsewhere or unsuitable for the current task.

    Returns:
        Non-empty role facts in their stable display order.
    """
    values = {
        key: text
        for key in PROFILE_LABELS
        if (include is None or key in include)
        and key not in omit
        and (text := getattr(cfg, key))
    }
    remaining = max(0, limit - sum(len(key) + 6 for key in values))
    # Reserve room for each remaining field, so a long biography cannot crowd out
    # later interests and behavior. Brief values keep their full content.
    for index, key in enumerate(sorted(values, key=lambda k: len(values[k]))):
        share = remaining // (len(values) - index)
        values[key] = values[key][:share].rstrip()
        remaining -= len(values[key])
    return {key: value for key, value in values.items() if value}


def persona_context(
    cfg: PersonaData,
    host_prompt: str = "",
    *,
    limit: int = 6000,
    public: bool = False,
    include: Collection[str] | None = None,
) -> str:
    """Combine current profile settings and existing AstrBot persona under a fixed limit.

    Args:
        cfg: Saved role facts.
        host_prompt: Verified AstrBot persona text.
        limit: Maximum characters for the combined reference material.
        public: Omit personal location and birthday from group-generation material.
        include: Fields relevant to the current generation task.

    Returns:
        Bounded profile material followed by the host persona.
    """
    values = profile_values(
        cfg,
        limit=limit * 2 // 3 if host_prompt else limit,
        include=include,
        omit={"home", "birthday", "examples"} if public else (),
    )
    profile = "\n".join(f"{PROFILE_LABELS[key]}：{value}" for key, value in values.items())
    return "\n".join(filter(None, (profile, host_prompt.strip())))[:limit]
