"""Strict non-secret configuration contracts shared by services and the control panel."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .core import Problem, normalize, zone

type Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
type Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
type Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)]
type Key = Annotated[
    str, StringConstraints(min_length=1, max_length=100, pattern=r"^[\w.:-]+$")
]
type Hour = Annotated[str, StringConstraints(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]
type Stamp = Annotated[int, Field(ge=0, le=253402214400)]
type Count = Annotated[int, Field(ge=0, le=100)]
type Words = Annotated[list[Title], Field(max_length=48)]
type Kind = Literal[
    "promise",
    "care",
    "interest",
    "daily",
    "ritual",
    "reconnect",
    "group_reply",
    "group_open",
]
type Action = Literal[
    "reply",
    "relay_send",
    "relay_receive",
    "record",
    "reference",
    "learn",
    "jargon",
    "imitate",
    "vision",
    "draw",
    "publish",
    "memory",
    "mention",
    "observe",
    "air_model",
    "private",
    "promise",
    "care",
    "interest",
    "daily",
    "ritual",
    "reconnect",
    "group_reply",
    "group_open",
    "relation",
    "analysis",
    "voice",
    "semantic",
    "merge",
    "fingerprints",
]
type Tone = Literal["new", "familiar", "friend", "close"]

KINDS = (
    "promise",
    "care",
    "interest",
    "daily",
    "ritual",
    "reconnect",
    "group_reply",
    "group_open",
)
ACTIONS = (
    "reply",
    "relay_send",
    "relay_receive",
    "record",
    "reference",
    "learn",
    "jargon",
    "imitate",
    "vision",
    "publish",
    "memory",
    "mention",
    "observe",
    "air_model",
    "private",
    *KINDS,
    "relation",
    "analysis",
    "voice",
    "semantic",
    "merge",
    "fingerprints",
)
DEFAULT_ACTIONS = {
    "reply",
    "learn",
    "jargon",
    "imitate",
    "record",
    "reference",
    "memory",
    "private",
    "promise",
    "care",
    "interest",
    "daily",
    "ritual",
    "reconnect",
    "relation",
}
ACTIVE = ("waiting", "ready", "running", "prepared")


class Form(BaseModel):
    """Reject unknown fields and coercions at all untrusted boundaries."""

    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, validate_default=True
    )


class Stage(Form):
    key: Title
    name: Title
    start: Count
    end: Count
    tone: Tone = "new"
    style: Line = ""
    address: Short = ""
    joke: Short = ""
    initiative: Short = ""
    contact: Literal["normal", "shared", "never"] = "normal"
    disclosure: Short = ""
    care: Short = ""
    topics: Words = []
    rise: int = Field(0, ge=0, le=20)
    fall: int = Field(5, ge=0, le=20)
    boundary: Line = ""


DEFAULT_STAGES = [
    Stage(
        key="new",
        name="初识",
        start=0,
        end=19,
        tone="new",
        initiative="仅谈对方同意的话题",
        disclosure="只说确定且贴题的近况，不倾诉私密烦恼",
        care="不主动追问",
        joke="少打趣",
    ),
    Stage(
        key="familiar",
        name="熟悉",
        start=20,
        end=44,
        tone="familiar",
        initiative="低",
        joke="看场合",
    ),
    Stage(
        key="friend",
        name="朋友",
        start=45,
        end=69,
        tone="friend",
        initiative="中",
        disclosure="可以分享亲历的细节和感受，不编插曲",
        care="有合适的话题时轻轻关心",
        joke="轻微自嘲",
    ),
    Stage(
        key="close",
        name="亲近",
        start=70,
        end=100,
        tone="close",
        initiative="尊重对方节奏",
        disclosure="允许表达真实犹豫和期待，守住各自边界",
        care="记得回应对方主动提过的需要",
        joke="双方认可的玩笑",
    ),
]


_PREVIOUS_DISCLOSURE = {
    "new": "先分享具体进展，不倾诉私密烦恼",
    "friend": "可以分享过程中的小插曲和感受",
}
_STAGE_DISCLOSURE = {stage.key: stage.disclosure for stage in DEFAULT_STAGES}


class Rules(Form):
    """Object fields are stored as sparse overrides and intersected with parent limits."""

    zone: Short = ""
    quiet_start: Hour = "22:30"
    quiet_end: Hour = "08:30"
    from_time: Hour = "00:00"
    to_time: Hour = "00:00"
    weekdays: list[Annotated[int, Field(ge=1, le=7)]] = [1, 2, 3, 4, 5, 6, 7]
    holidays: list[Title] = Field(default=[], max_length=366)
    holiday_mode: Literal["normal", "skip", "only", "skip_cn", "only_cn"] = "normal"
    exceptions: list[Title] = Field(default=[], max_length=366)
    daily_cap: int = Field(1, ge=0, le=100)
    interval: int = Field(480, ge=0, le=43200)
    recent: int = Field(10, ge=0, le=1440)
    topic_gap: int = Field(1440, ge=0, le=525600)
    silence_days: int = Field(0, ge=0, le=3650)
    types: list[Kind] = Field(default_factory=lambda: list(KINDS), max_length=8)
    per_kind: dict[Kind, Count] = {}
    topics: Words = []
    blocked: Words = []
    initiative_level: Literal["quiet", "natural", "active"] = "natural"
    use_recent_dialogue: bool = True
    recent_dialogue_limit: int = Field(8, ge=2, le=12)
    contacts: dict[
        Literal[
            "private",
            "group_open",
            "observe",
            "group_reply",
            "air_model",
            "promise",
            "care",
            "interest",
            "daily",
            "ritual",
            "reconnect",
        ],
        bool,
    ] = {}
    air: Literal["off", "watch", "quiet", "natural", "active"] = "off"
    air_delay: int = Field(5, ge=3, le=8)
    air_daily: int = Field(-1, ge=-1, le=100)
    reply_call: bool = True
    reply_interest: bool = True
    reply_invitation: bool = True
    reply_aliases: Words = []
    reply_interests: Words = []
    persona_style: Line = ""
    use_timing: bool = False
    voice: bool = False
    emoji: Short = ""
    draw_auto_limit: int | None = Field(None, ge=-1, le=10000)
    draw_requested_limit: int | None = Field(None, ge=-1, le=10000)
    expires_at: Stamp | None = None

    @field_validator("holidays", "exceptions")
    @classmethod
    def _dates(cls, items: list[str]) -> list[str]:
        for item in items:
            if date.fromisoformat(item).isoformat() != item:
                raise ValueError("Invalid date")
        return list(dict.fromkeys(items))

    @field_validator("zone")
    @classmethod
    def _zone(cls, name: str) -> str:
        if name:
            zone(name)
        return name

    @field_validator("types", "weekdays")
    @classmethod
    def _unique(cls, items: list) -> list:
        return list(dict.fromkeys(items))


class Profile(Form):
    label: Short = ""
    language: Short = ""
    purpose: Line = ""
    background: Line = ""
    birthday: Short = ""
    personality: Line = ""
    expertise: Words = []
    interest: Words = []
    likes: Words = []
    dislikes: Words = []
    communication_style: Line = ""
    reply_preference: Line = ""
    support_preference: Line = ""
    contact_preference: Line = ""
    group_atmosphere: Line = ""
    group_culture: Line = ""
    group_participation: Line = ""
    group_activities: Words = []
    avoidance: Words = []
    note: Line = ""
    attitude: Line = ""
    boundaries: Line = ""
    group_rules: Line = ""
    impression: Line = ""
    impression_until: Stamp | None = None
    address_lock: bool = False
    relation_min: Count = 0
    relation_max: Count = 100
    auto_update: bool = True
    locked_fields: Words = []
    model_updated: dict[Short, Stamp] = Field(default={}, max_length=32)

    @model_validator(mode="after")
    def _bounds(self) -> Self:
        if self.relation_min > self.relation_max:
            raise ValueError("Reversed relationship range")
        return self


class Address(Form):
    mode: Literal["inherit", "custom", "omit"] = "inherit"
    preferred: Short = ""
    aliases: Words = []
    forbidden: Words = []

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.mode == "custom" and (
            not self.preferred
            or normalize(self.preferred) in {normalize(x) for x in self.forbidden}
        ):
            raise Problem("请填写可用称呼，且不能与禁用称呼相同。")
        if self.mode != "custom":
            self.preferred = ""
        return self


class Relation(Form):
    template: Title = "普通"
    familiarity: Count = 0
    trust: Count = 0
    shared: Count = 0
    locked: bool = False


class Permission(Form):
    effect: Literal["allow", "deny", "inherit"]
    expires_at: Stamp | None = None


class Anchor(Form):
    title: Title
    start: Hour
    end: Hour
    days: list[Annotated[int, Field(ge=1, le=7)]] = [1, 2, 3, 4, 5, 6, 7]
    location: Short = ""

    @model_validator(mode="after")
    def _span(self) -> Self:
        if self.start == self.end:
            raise Problem("固定事项的起止时间不能相同。")
        return self


class ModelRule(Form):
    """A missing value inherits its parent, an empty fallback disables switching."""

    attempts: int | None = Field(None, ge=1, le=10)
    fallback: Short | None = None


class ModelRates(Form):
    input: float | None = Field(None, ge=0, le=1e9)
    output: float | None = Field(None, ge=0, le=1e9)
    cached: float | None = Field(None, ge=0, le=1e9)
    unit: float | None = Field(None, ge=0, le=1e9)


class CreativeIntent(Form):
    """Autonomous creative capabilities that can follow installation defaults."""

    auto_draw: bool = False
    auto_space: bool = False


class PresetValues(Form):
    """Settings shared by new roles and individual role overrides."""

    rules: Rules = Rules()
    account_cap: int = Field(-1, ge=-1, le=10000)
    proactive_delivery: bool = False
    creative: CreativeIntent = CreativeIntent()
    features: list[
        Literal[
            "planner",
            "diary",
            "feeling",
            "project",
            "analysis",
            "vision",
            "learning",
            "semantic",
            "voice",
            "public_wall",
            "memory",
            "merge",
            "fingerprints",
        ]
    ] = ["planner", "learning", "memory"]


class LearningOptions(Form):
    """Shared collection limits and independent review preferences."""

    expression: bool = True
    jargon: bool = True
    review: Literal["manual", "model"] = "manual"
    sample_count: int = Field(6, ge=3, le=24)
    interval: int = Field(15, ge=1, le=1440)
    lifetime: int = Field(90, ge=1, le=730)
    spacing: int = Field(4, ge=1, le=30)


class RoleDefaults(PresetValues):
    """Currently selected recommendation and the last saved personal configuration."""

    study: LearningOptions = LearningOptions()
    preset: Literal["quiet", "balanced", "lively", "custom"] = "custom"
    base_preset: Literal["quiet", "balanced", "lively", ""] = ""
    custom: PresetValues | None = None

    @model_validator(mode="before")
    @classmethod
    def _initiative_default(cls, data):
        if isinstance(data, dict):
            rules = data.get("rules")
            if isinstance(rules, dict) and "initiative_level" not in rules:
                preset = data.get("preset")
                if preset not in ("quiet", "balanced", "lively"):
                    preset = data.get("base_preset")
                level = {"quiet": "quiet", "lively": "active"}.get(preset, "natural")
                return {**data, "rules": {**rules, "initiative_level": level}}
        return data


_PREVIOUS_PLAN_PREFERENCE = (
    "遵循人设的身份、职业或学业、兴趣、作息和世界观；优先安排合理的日常职责，延续已有项目，"
    "兼顾饮食、休息与闲暇。根据生活进展和当天情况安排不同活动，覆盖当天剩余的清醒时段，"
    "保留自然的空档，避免机械重复。"
)
_V123_PLAN_PREFERENCE = (
    "依据角色的身份、职业或学业、生活环境、世界观和兴趣，安排有始有终、丰富而自然的一天；"
    "兼顾起居、三餐、学习或工作、家务与职责、兴趣、社交和休息，按实际情况有所侧重。"
    "延续已有进展，但不要围绕单个项目拆出重复事项。覆盖当天所有可用清醒时段，"
    "给餐饮、休息和过渡留出空间，不必为每个细小动作单独建日程。"
)

DEFAULT_PLAN_PREFERENCE = (
    "按角色的身份、世界观和生活习惯过这一天。先顾作息、饮食和当天的职责，再留些时间给兴趣、"
    "社交或独处。延续有进展的事，也给休息和临时起意留点空隙，不必把每个细小动作拆开。"
)

_V123_BOOK_PREFERENCE = (
    "优先提取能解释角色所处世界的外部背景，包括世界观、地理与场所、组织、重要人物和关联事实、"
    "设定专有名词与规则。用独立且简明的条目表达，按具体关键词触发。"
    "只整理人设中明确写出的背景，不补造信息；角色自身的外貌、穿搭、喜好、性格和表达习惯留在角色档案。"
)

DEFAULT_BOOK_PREFERENCE = (
    "优先整理会影响故事走向、人物关系或日常行为的外部设定。"
    "围绕原文中的具体名称组织条目，保留必要背景，方便按话题查找。"
)


_PREVIOUS_PROFILE_PREFERENCE = (
    "按人设中的明确设定整理角色身份、背景、性格、生活偏好和表达。保持原有世界观与角色特点；"
    "缺乏依据的字段留空，避免补造、重复或把用户资料当作角色信息。"
)

_V123_PROFILE_PREFERENCE = (
    "按人设中的明确设定整理角色身份、背景、性格、生活偏好和表达。"
    "提取可确认的就寝、起床时间及有明确周期和起止时间的固定事项。"
    "保持原有世界观与角色特点，无法确认的字段留空；避免补造、重复或把用户资料当作角色信息。"
)

DEFAULT_PROFILE_PREFERENCE = (
    "保留角色有辨识度的经历、喜恶和说话习惯。把作息和有明确时间的固定事项单独整理，"
    "遇到不明确或相互矛盾的设定就留空，不把用户的情况写成角色自己的。"
)


class PersonaData(Form):
    """Shared, optional role facts for editable settings and generated suggestions."""

    label: Short = ""
    aliases: Short = ""
    age: Short = ""
    birthday: Short = ""
    gender: Short = ""
    species: Short = ""
    occupation: Line = ""
    persona: Line = ""
    home: Short = ""
    personality: Line = ""
    values: Line = ""
    baseline: Short = ""
    interests: Line = ""
    likes: Line = ""
    dislikes: Line = ""
    habits: Line = ""
    diet: Line = ""
    skills: Line = ""
    goals: Line = ""
    appearance: Line = ""
    wardrobe: Line = ""
    voice: Line = ""
    social_style: Line = ""
    examples: Line = ""
    boundaries: Line = ""


class DrawingLimits(Form):
    """Installation-wide daily drawing limits; -1 means unlimited."""

    total: int = Field(20, ge=-1, le=10000)
    auto: int = Field(5, ge=-1, le=10000)
    requested: int = Field(15, ge=-1, le=10000)
    session_auto: int = Field(2, ge=-1, le=10000)
    session_requested: int = Field(5, ge=-1, le=10000)


class CreativePolicy(CreativeIntent):
    """Independent permissions and daily limits for creative activities."""

    requested_draw: bool = False
    requested_space: bool = False
    draw_daily: int = Field(3, ge=1, le=10)
    space_daily: int = Field(1, ge=1, le=10)
    space_account: str = Field(default="", pattern=r"^(?:[0-9a-f]{64})?$")
    space_visibility: Literal["private", "friends", "public"] = "friends"
    space_image: bool = True
    space_image_probability: Count = 100
    space_timed: bool = False
    space_days: list[Annotated[int, Field(ge=1, le=7)]] = Field(
        default=[1, 2, 3, 4, 5, 6, 7], min_length=1, max_length=7
    )
    space_start: Hour = "18:00"
    space_end: Hour = "21:00"
    space_read_own: bool = False
    space_read_friends: bool = False
    space_watch: list[Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{4,11}$")]] = (
        Field(default=[], max_length=10)
    )
    space_interval: int = Field(30, ge=5, le=1440)
    space_reply_mode: Literal["off", "model", "probability"] = "off"
    space_actions: Literal["comment", "like", "either"] = "comment"
    space_reply_probability: Count = 30
    space_reply_daily: int = Field(5, ge=1, le=50)

    @model_validator(mode="after")
    def _space(self) -> Self:
        if self.space_start == self.space_end:
            raise ValueError("发布时间段的起止时间不能相同。")
        if len(set(self.space_days)) != len(self.space_days) or len(
            set(self.space_watch)
        ) != len(self.space_watch):
            raise ValueError("星期或 QQ 号重复。")
        return self


class ScenePreset(Form):
    name: Title
    prompt: str = Field(default="", max_length=3000)
    references: list[Title] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _content(self) -> Self:
        self.prompt = self.prompt.strip()
        if not (self.prompt or self.references) or len(set(self.references)) != len(
            self.references
        ):
            raise Problem("场景预设需要提示词或不重复的参考图。")
        return self


class WorldConfig(RoleDefaults, PersonaData):
    """Versioned extension fields. Provider credentials belong to a separate vault."""

    creative: CreativePolicy = CreativePolicy()
    delivery_override: bool | None = None
    creative_overrides: dict[Literal["auto_draw", "auto_space", "public_wall"], bool] = {}
    timezone: Title = "Asia/Shanghai"
    calendar_mode: Literal["cn", "festivals", "off"] = "cn"
    weather_city: Short = ""
    baseline: Short = "平静"
    profile_preference: Line = DEFAULT_PROFILE_PREFERENCE
    travel_minutes: int = Field(0, ge=0, le=240)
    plan_visibility: Literal["character", "public"] = "character"
    plan_preference: Line = DEFAULT_PLAN_PREFERENCE
    plan_density: Literal["relaxed", "balanced", "full"] = "balanced"
    sleep: Hour = "23:00"
    wake: Hour = "07:30"
    anchors: list[Anchor] = Field(default=[], max_length=36)
    constraints: Words = []
    stages: list[Stage] = Field(default=DEFAULT_STAGES, min_length=1, max_length=20)
    templates: dict[Title, Relation] = Field(default={}, max_length=24)
    denied: list[Action] = []
    book_preference: Line = DEFAULT_BOOK_PREFERENCE
    book_tokens: int | None = Field(None, ge=0, le=200000)
    one_hop: bool = False
    models: dict[Short, Short] = Field(default={}, max_length=40)
    model_policy: dict[Title, ModelRule] = Field(default={}, max_length=41)
    prices: dict[Title, ModelRates] = Field(default={}, max_length=100)
    bots: Words = []
    persona_hint: bool = False
    chat_life_context: bool = True
    chat_preference_context: bool = True
    self_reference: Short = ""
    self_prompt: str = Field(default="", max_length=3000)
    scene_presets: list[ScenePreset] = Field(default_factory=list, max_length=20)

    @field_validator("stages")
    @classmethod
    def _stage_disclosure(cls, stages: list[Stage]) -> list[Stage]:
        # Keep customized wording and user-defined relationship stages intact.
        return [
            stage.model_copy(update={"disclosure": _STAGE_DISCLOSURE[stage.key]})
            if stage.disclosure == _PREVIOUS_DISCLOSURE.get(stage.key)
            else stage
            for stage in stages
        ]

    @field_validator("profile_preference")
    @classmethod
    def _profile_preference(cls, text: str) -> str:
        if text in (_PREVIOUS_PROFILE_PREFERENCE, _V123_PROFILE_PREFERENCE):
            return DEFAULT_PROFILE_PREFERENCE
        return text

    @field_validator("book_preference")
    @classmethod
    def _book_preference(cls, text: str) -> str:
        return DEFAULT_BOOK_PREFERENCE if text == _V123_BOOK_PREFERENCE else text

    @field_validator("plan_preference")
    @classmethod
    def _plan_preference(cls, text: str) -> str:
        if text in (_PREVIOUS_PLAN_PREFERENCE, _V123_PLAN_PREFERENCE):
            return DEFAULT_PLAN_PREFERENCE
        return text

    @model_validator(mode="after")
    def _validate(self) -> Self:
        zone(self.timezone)
        if len({normalize(p.name) for p in self.scene_presets}) != len(self.scene_presets):
            raise Problem("场景预设名称不能重复。")
        if self.weather_city:
            from .regions import cities

            if self.weather_city not in cities():
                raise Problem("请从省市列表选择天气地区。")
        end = -1
        keys = set()
        for stage in self.stages:
            if stage.key in keys or stage.start != end + 1 or stage.start > stage.end:
                raise Problem("关系区间要从 0 开始连续排列，不能重叠或重名。")
            keys.add(stage.key)
            end = stage.end
        if end != 100:
            raise Problem("关系区间最后一档应结束于 100。")
        if any(not re.fullmatch(r"[a-z_]+", name) for name in self.models):
            raise Problem("未知模型用途。")
        return self
