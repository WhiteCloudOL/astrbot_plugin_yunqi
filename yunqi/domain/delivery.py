"""Output rules for chat and scheduled delivery."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from .core import Problem, zone
from .expression import tone_guidance
from .settings import Count, Form, Hour, Kind, Short, Title, Words

type Channel = Literal["all", "private", "group", "direct", "broadcast", "air"]
type Level = Literal["global", "adapter", "world", "contact"]
type Template = Annotated[str, StringConstraints(min_length=1, max_length=1800)]
CHANNELS = {
    "all": "通用",
    "private": "普通私聊",
    "group": "普通群聊",
    "direct": "主动私聊",
    "broadcast": "主动群聊",
    "air": "读空气接话",
}
CHANCES = {"all": 15, "private": 15, "group": 5, "direct": 25, "broadcast": 5, "air": 5}
FORMAT = (
    "你正在通过即时通讯软件聊天。遵循人设、关系以及本轮实际交流需要决定回复详略和消息条数。"
    "同一意思可以一条说完；确有独立的回应、补充或需要完整细讲的自然段时，另起一行分隔完整的消息气泡。"
    "不要凑条数或省略必要内容，不拆词、语气词或逗号短语，列表、代码、公式、引用、链接和表格保持完整结构。"
    "不输出编号、发送状态、控制符或分段说明，只说想告诉对方的内容。"
)
VOICE = (
    "本轮允许语音。按人设和交流需要正常回复，适合时用自然口语表达可以完整朗读的内容，"
    "不适合时保持文字。不重复正文，不写括号动作、状态或回执。"
)


class Output(Form):
    """Static defaults are overridden by route-specific sparse values, never by a model."""

    mode: Literal["smart", "hybrid", "rules", "off", "host"] = "hybrid"
    owner: Literal["auto", "unified", "split_only", "breeze", "host", "proactive_only"] = (
        "auto"
    )
    stream: Literal["complete", "host"] = "complete"
    interruption: Literal["smart", "stop", "finish"] = "smart"
    minimum: int = Field(5, ge=1, le=60)
    maximum: int = Field(180, ge=60, le=4000)
    limit: int = Field(4, ge=1, le=10)
    long_text: Literal["keep", "sentences", "paragraphs"] = "paragraphs"
    literals: Words = []
    omit_period: bool = True
    image: Literal["separate", "previous", "next", "original"] = "separate"
    face: Literal["separate", "previous", "next", "original"] = "previous"
    format_enabled: bool = True
    format_rule: Template = FORMAT
    pace: Literal["fixed", "random", "typing"] = "typing"
    gap: float = Field(0.9, ge=0, le=12, allow_inf_nan=False)
    low: float = Field(0.5, ge=0, le=12, allow_inf_nan=False)
    high: float = Field(1.8, ge=0, le=12, allow_inf_nan=False)
    max_delay: float = Field(4.5, ge=0, le=15, allow_inf_nan=False)
    cps: float = Field(22, ge=1, le=180, allow_inf_nan=False)
    state_pace: bool = True
    media_pace: bool = True
    ttl: int = Field(120, ge=15, le=300)
    voice: bool = False
    source: Literal["follow", "module", "provider", "breeze", "external"] = "module"
    provider: Short = ""
    chance: Count = 15
    by_stage: dict[Title, Count] = Field(default={}, max_length=24)
    by_kind: dict[Kind, Count] = {}
    narration: Literal["whole", "best", "merge", "mixed", "transcript", "text"] = "mixed"
    transcript: bool = False
    max_voices: int = Field(1, ge=1, le=4)
    voice_min: int = Field(5, ge=1, le=80)
    voice_max: int = Field(160, ge=1, le=1200)
    seconds: int = Field(45, ge=1, le=180)
    cooldown: int = Field(300, ge=0, le=86400)
    daily: int = Field(8, ge=0, le=500)
    quiet: bool = True
    quiet_start: Hour = "22:30"
    quiet_end: Hour = "08:30"
    dynamic: bool = True
    native_style: bool = False
    voice_guidance: bool = True
    voice_rule: Template = VOICE
    timeout: int = Field(20, ge=2, le=60)
    fallback: Literal["text", "stop"] = "text"

    @field_validator("format_rule", "voice_rule")
    @classmethod
    def _templates(cls, data):
        if re.search(r"</?yunqi_|[\x00-\x08\x0b\x0c\x0e-\x1f]", data, re.I):
            raise ValueError("Invalid output template")
        return data

    def validate_range(self) -> None:
        """Check endpoints after all layers have been merged."""
        if self.low > self.high:
            raise Problem("最短等待不能超过最长等待。")
        if self.voice_min > self.voice_max:
            raise Problem("最短朗读字数不能超过最长朗读字数。")

    def automatic(self, active: bool) -> bool:
        """Determine whether local voice selection is applicable before consent checks."""
        return bool(
            self.voice
            and self.narration != "text"
            and self.source != "external"
            and self.owner not in ("split_only", "host")
            and (active or self.owner not in ("breeze", "proactive_only"))
        )

    def in_quiet(self, at: int, tz: str) -> bool:
        """Test the local half-open voice rest interval, including overnight windows."""
        if not self.quiet:
            return False
        current = datetime.fromtimestamp(at, zone(tz)).strftime("%H:%M")
        a, b = self.quiet_start, self.quiet_end
        return a <= current < b if a <= b else current >= a or current < b

    def prompt(
        self, scene: str, *, selected: bool = False, caps: dict | None = None
    ) -> str:
        """Compose one short-lived prompt without changing the provider's system prefix."""
        parts = []
        if (
            self.format_enabled
            and self.mode in ("smart", "hybrid")
            and self.owner != "host"
        ):
            parts.append(
                f"<yunqi_message_format>\n{self.format_rule}\n"
                "若上层规定了结构化输出，以上仅适用于其中的对话正文，保持结构不变。"
                "\n</yunqi_message_format>"
            )
        if selected and self.voice_guidance:
            guidance = tone_guidance(caps) if self.dynamic and caps else ""
            parts.append(
                "<yunqi_voice_delivery>\n"
                + self.voice_rule
                + "\n"
                + (guidance or "只用自然正文，不使用语气标签或音频事件。")
                + "\n</yunqi_voice_delivery>"
            )
        return "\n".join(parts)


def classify(stage: str, text: str, *, group: bool, active: bool, image: bool) -> str:
    """Select one scene from an existing conversational goal, without another model."""
    if image:
        return "image"
    if re.search("长篇|论文|完整教程|逐步推导|详细(?:解释|说明|介绍|讲解|说说)", text):
        return "long"
    if stage in ("task", "repair"):
        return "serious"
    if stage in ("support", "care"):
        return "comfort"
    if stage == "group_reply":
        return "group"
    if active:
        return "share"
    if re.search("开心|激动|惊喜|好气|气死|太棒|兴奋|哈哈哈", text):
        return "emotion"
    return "group" if group else "private"
