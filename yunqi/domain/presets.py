"""Recommended role combinations, with incremental installation-wide defaults."""

from __future__ import annotations

from ..domain.core import Row
from .settings import CreativeIntent, PresetValues, RoleDefaults, Rules, WorldConfig

# Credentials, consent, audience filters and hard restrictions stay independent.
MANAGED = (
    "planner",
    "diary",
    "feeling",
    "project",
    "analysis",
    "vision",
    "learning",
    "semantic",
    "voice",
    "merge",
    "fingerprints",
    "public_wall",
)
_PRESETS = (
    (
        "quiet",
        "轻量",
        "每天安排日程，优先回应明确呼唤",
        ["planner", "learning"],
        -1,
        1,
        600,
        30,
        2880,
        "off",
        7,
        False,
        "22:00",
        "09:00",
    ),
    (
        "balanced",
        "自然",
        "适时主动私聊和群聊，按规则参与接话",
        ["planner", "project", "feeling", "diary", "analysis", "merge", "learning"],
        -1,
        2,
        240,
        15,
        1440,
        "off",
        5,
        True,
        "22:30",
        "08:30",
    ),
    (
        "lively",
        "活跃",
        "读空气判断群聊时机，积极联系与自主创作",
        [
            "planner",
            "project",
            "feeling",
            "diary",
            "analysis",
            "vision",
            "learning",
            "semantic",
            "voice",
            "merge",
            "public_wall",
        ],
        -1,
        4,
        120,
        8,
        720,
        "active",
        4,
        True,
        "23:00",
        "08:00",
    ),
)
RECOMMENDATIONS = {
    key: dict(
        key=key,
        title=title,
        description=desc,
        features=features,
        account_cap=cap,
        proactive_delivery=key != "quiet",
        creative={"auto_draw": key == "lively", "auto_space": key == "lively"},
        contacts={
            "private": True,
            "group_open": key != "quiet",
            "observe": key != "quiet",
            "group_reply": key != "quiet",
            "air_model": key == "lively",
        },
        rules=dict(
            initiative_level={"quiet": "quiet", "balanced": "natural", "lively": "active"}[
                key
            ],
            daily_cap=daily,
            interval=interval,
            recent=recent,
            topic_gap=gap,
            air=air,
            air_daily=-1,
            air_delay=delay,
            use_timing=timing,
            quiet_start=start,
            quiet_end=end,
        ),
    )
    for key, title, desc, features, cap, daily, interval, recent, gap, air, delay, timing, start, end in _PRESETS
}
FIELDS = tuple(RECOMMENDATIONS["balanced"]["rules"])


def normalize(config: RoleDefaults, previous: RoleDefaults) -> None:
    """Keep a real custom configuration when a recommended bundle is edited.

    Args:
        config: Mutable, validated settings being saved.
        previous: Previously persisted state for this scope.
    """
    # A profile-only save must not create or overwrite a manual preset.
    if config.preset == previous.preset and all(
        getattr(config, key) == getattr(previous, key) for key in PresetValues.model_fields
    ):
        config.base_preset = previous.base_preset
        config.custom = previous.custom
        return
    candidate = RECOMMENDATIONS.get(config.preset)
    if candidate:
        config.base_preset = config.preset
    elif previous.preset in RECOMMENDATIONS and not config.base_preset:
        config.base_preset = previous.preset
    if candidate and (
        config.account_cap != candidate["account_cap"]
        or config.proactive_delivery != candidate["proactive_delivery"]
        or any(
            getattr(config.creative, key) != value
            for key, value in candidate["creative"].items()
        )
        or set(config.features).intersection(MANAGED) != set(candidate["features"])
        or any(getattr(config.rules, key) != val for key, val in candidate["rules"].items())
        or any(
            config.rules.contacts.get(key, key == "private") != val
            for key, val in candidate["contacts"].items()
        )
    ):
        config.preset = "custom"
    if config.preset == "custom" or previous.preset == "custom":
        source = config if config.preset == "custom" else previous
        config.custom = PresetValues(
            features=[k for k in source.features if k in MANAGED],
            account_cap=source.account_cap,
            proactive_delivery=source.proactive_delivery,
            creative=CreativeIntent(
                auto_draw=source.creative.auto_draw, auto_space=source.creative.auto_space
            ),
            rules=Rules.model_validate(
                source.rules.model_dump(include={*FIELDS, "contacts"})
            ),
        )
    else:
        config.custom = previous.custom


def inherit(current: WorldConfig, old: RoleDefaults, new: RoleDefaults) -> WorldConfig:
    """Apply changed defaults only to fields still following the installation setting.

    Args:
        current: Role configuration before the change.
        old: Previous global settings.
        new: Replacement global settings.

    Returns:
        A new independent role snapshot with effective values materialized.
    """
    updated = current.model_copy(deep=True)
    for feature in set(old.features) ^ set(new.features):
        if feature == "public_wall" and feature in current.creative_overrides:
            continue
        if (feature in current.features) == (feature in old.features):
            if feature in new.features:
                updated.features.append(feature)
            else:
                updated.features.remove(feature)
        elif feature == "public_wall":
            updated.creative_overrides[feature] = feature in current.features
    for key, val in new.study.model_dump().items():
        if getattr(current.study, key) == getattr(old.study, key):
            setattr(updated.study, key, val)
    if current.account_cap == old.account_cap:
        updated.account_cap = new.account_cap
    if (
        current.proactive_delivery == old.proactive_delivery
        and current.delivery_override is None
    ):
        updated.proactive_delivery = new.proactive_delivery
    for key in ("auto_draw", "auto_space"):
        if key in current.creative_overrides:
            continue
        if getattr(current.creative, key) == getattr(old.creative, key):
            setattr(updated.creative, key, getattr(new.creative, key))
        else:
            updated.creative_overrides[key] = getattr(current.creative, key)
    if current.preset == old.preset:
        updated.preset = new.preset
    if current.base_preset == old.base_preset:
        updated.base_preset = new.base_preset
    prior = old.rules.model_dump()
    changed_rules = new.rules.model_dump()
    routed = current.rules.model_dump()
    for key, val in changed_rules.items():
        if val == prior[key]:
            continue
        if key in ("per_kind", "contacts"):
            for name in set(prior[key]) | set(val):
                if routed[key].get(name) == prior[key].get(name):
                    if name in val:
                        routed[key][name] = val[name]
                    else:
                        routed[key].pop(name, None)
        elif routed[key] == prior[key]:
            routed[key] = val
    updated.rules = Rules.model_validate(routed)
    if updated != current:
        normalize(updated, current)
    return updated


def catalog(defaults: Row) -> Row:
    """Supply the setting editor with the same presets and reset targets used by saves.

    Args:
        defaults: Current global settings.

    Returns:
        Public configuration data without provider credentials.
    """
    return {
        "role_defaults": RoleDefaults.model_validate(defaults).model_dump(),
        "factory_defaults": RoleDefaults().model_dump(),
        "presets": list(RECOMMENDATIONS.values()),
        "preset_fields": FIELDS,
        "preset_features": MANAGED,
    }
