"""Closed output grammars. The model cannot create a recipient, tool call or permission."""

from __future__ import annotations

import json
import re
from typing import Annotated, Literal

from pydantic import (
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from .core import Problem, Row
from .settings import Anchor, Form, Hour, Line, PersonaData, Short, Title

type Reason = Literal[
    "open_invitation",
    "follow_up",
    "occupied",
    "pair_chat",
    "closed",
    "already_answered",
    "new_progress",
    "topic_changed",
    "uncertain",
    "no_increment",
    "inappropriate",
    "pending_more",
]
type Text = Annotated[str, StringConstraints(max_length=1500)]
type Refs = Annotated[list[Title], Field(max_length=60)]


class Air(Form):
    action: Literal["reply", "wait", "skip", "exit"]
    reason: Reason
    ref: Title | None
    tone: Literal["light", "neutral", "calm"]
    intent: Short = ""
    use_fact: bool = False


class Timing(Form):
    action: Literal["now", "wait", "next_chat", "drop"]
    reason: Reason


class Message(Form):
    text: Text

    @field_validator("text")
    @classmethod
    def _plain(cls, text: str) -> str:
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text) or any(
            x in text.casefold()
            for x in (
                "@",
                "[cq:",
                "<at",
                "<tool",
                "同意跟进 ",
                "<think",
                "<function",
                "<|",
                "<pc_turn_done",
                "\x00",
            )
        ):
            raise ValueError("Control sequence in plain text")
        return text


class Interest(Form):
    """A new interest must be grounded in the character, never in audience data."""

    title: Title
    goal: Title
    interests: list[Title] = Field(default=[], max_length=6)


class Outcome(Form):
    """The scheduler can reveal a proposed fictional outcome only after its interval."""

    change: Literal["advance", "setback", "delay", "complete"] = "advance"
    result: Title
    next: Short = ""
    energy: int = Field(default=-8, ge=-40, le=20)
    mood: Literal["neutral", "happy", "tired", "mixed", "sad"] = "neutral"
    topic: Short = ""
    importance: int = Field(default=50, ge=0, le=100)
    item: Short = ""
    habit: Short = ""


class Activity(Form):
    day: Literal[0] = 0
    outcome: Outcome | None = None
    start: Hour
    end: Hour
    project: Short | None
    activity: Title
    location: Short = ""
    outfit: Line = ""


class PlanResult(Form):
    seed: Interest | None = None
    items: list[Activity] = Field(max_length=24)


class Change(Form):
    ref: Title
    slot: Title


class Reschedule(Form):
    changes: list[Change] = Field(max_length=20)


class Feeling(Form):
    ref: Title
    mood: Literal["neutral", "happy", "tired", "mixed", "sad"]
    impression: Line


class Project(Form):
    next: Line


class Commitment(Form):
    action: Literal["propose", "clarify", "change", "cancel", "none"]
    ref: Title | None
    condition: Line
    topic: Short


class Evidence(Form):
    ref: Title
    kind: Literal[
        "address_preference", "shared_activity", "preference", "correction", "boundary"
    ]
    value: Line


class RelationResult(Form):
    items: list[Evidence] = Field(max_length=12)


class ProfileChange(Form):
    field: Short
    value: Line | list[Short]
    refs: Refs
    confidence: float = Field(ge=0, le=1)
    operation: Literal["merge", "replace"] = "merge"


class ContactProfileResult(Form):
    changes: list[ProfileChange] = Field(max_length=8)


class ProgressItem(Form):
    milestone: Title
    ref: Title
    state: Literal["mentioned", "responded"]


class Progress(Form):
    items: list[ProgressItem] = Field(max_length=16)


class LearningSample(Form):
    """Synthetic usage hints, never a transcript from a conversation."""

    triggers: list[
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)
        ]
    ] = Field(default=[], max_length=8)
    example: Line = ""


class ReviewDecision(Form):
    ref: Title
    decision: Literal["use", "understand", "reject", "manual"]
    confidence: float = Field(ge=0, le=1)
    reason: Title


class LearningReview(Form):
    items: list[ReviewDecision] = Field(max_length=13)


class ExpressionRule(LearningSample):
    refs: Refs
    situation: Title
    style: Line
    avoid: Line


class Expression(Form):
    items: list[ExpressionRule] = Field(max_length=8)


class Sense(LearningSample):
    refs: Refs
    meaning: Line
    status: Literal["tentative", "uncertain"]


class Jargon(Form):
    senses: list[Sense] = Field(max_length=5)


class ImageInfo(Form):
    ref: Title
    visible: Text
    ocr: Annotated[str, StringConstraints(max_length=4000)]
    uncertain: Line


class Vision(Form):
    images: list[ImageInfo] = Field(max_length=4)


class Brief(Form):
    prompt: Text
    avoid: list[Title] = Field(max_length=20)


class Diary(Form):
    refs: Refs
    text: Text


class Voice(Form):
    style: Title


class GeneratedRoutineTime(Form):
    value: Hour
    evidence: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]


class GeneratedAnchor(Anchor):
    days: list[Annotated[int, Field(ge=1, le=7)]] = Field(min_length=1, max_length=7)
    evidence: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]


class PersonaProfile(PersonaData):
    """Keep stable profile and verified recurring schedules in the same draft."""

    sleep: GeneratedRoutineTime | None = None
    wake: GeneratedRoutineTime | None = None
    anchors: list[GeneratedAnchor] = Field(default=[], max_length=36)


type BookCategory = Literal[
    "world", "location", "organization", "person", "rule", "concept", "history", "artifact"
]


class PersonaBook(Form):
    title: Title
    body: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)
    ]
    keywords: list[Title] = Field(default=[], max_length=8)
    always: bool = False
    category: BookCategory | None = None

    @model_validator(mode="after")
    def _trigger(self):
        if not self.keywords and not self.always:
            raise ValueError("Missing world-book trigger")
        return self


class GeneratedPersonaBook(PersonaBook):
    category: BookCategory
    subject: Title
    evidence: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]


class PersonaBooks(Form):
    items: list[GeneratedPersonaBook] = Field(max_length=12)


SCHEMAS = {
    "air": Air,
    "timing": Timing,
    "outreach": Message,
    "group_line": Message,
    "plan": PlanResult,
    "reschedule": Reschedule,
    "feeling": Feeling,
    "project": Project,
    "commitment": Commitment,
    "relation": RelationResult,
    "contact_profile": ContactProfileResult,
    "progress": Progress,
    "expression": Expression,
    "jargon": Jargon,
    "learning_review": LearningReview,
    "vision": Vision,
    "image_brief": Brief,
    "moment": Message,
    "space_comment": Message,
    "diary": Diary,
    "voice": Voice,
    "memory_followup": Message,
    "persona_profile": PersonaProfile,
    "persona_books": PersonaBooks,
}


def _unique(items: list[tuple]) -> dict:
    d = dict(items)
    if len(items) != len(d):
        raise ValueError("Repeated field")
    return d


def parse(slot: str, raw: str, data: Row) -> Row:
    """Validate both the grammar and every reference against the supplied source set."""
    if not isinstance(raw, str) or len(raw) > 32000:
        raise Problem("模型输出过长或非文字。", 422)
    # Accept a single wrapped JSON object, never fragments embedded in prose.
    raw = raw.strip().removeprefix("\ufeff").strip()
    if raw.startswith("```") and (
        wrapped := re.fullmatch(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.I | re.S)
    ):
        raw = wrapped[1]
    try:
        message_only = slot in ("group_line", "outreach")
        try:
            decoded = json.loads(raw, object_pairs_hook=_unique, strict=not message_only)
        except json.JSONDecodeError:
            # Dialogue generators may obey the persona's plain-text style even
            # when asked for an envelope. Recover only a standalone chat line.
            if (
                not message_only
                or not raw
                or re.search(
                    r"[{}<>]|```|\x00|(?:^|\n)\s*(?:assistant|user|system|分析|思考过程|判断|理由|回复内容|最终回复)\s*[:：]",
                    raw,
                    re.I,
                )
                or re.match(
                    r"(?:error(?: code)?\s*[:：]|HTTP\s+[345]\d\d|请求失败\s*[:：]|模型服务异常)",
                    raw,
                    re.I,
                )
                or raw.startswith(("[", '"'))
            ):
                raise
            decoded = {"text": raw}
        if message_only and isinstance(decoded, str):
            decoded = {"text": decoded}
        if isinstance(decoded, dict) and slot == "feeling":
            # This model sometimes appends an empty metadata placeholder.
            if decoded.get("_") in (None, 0, "", [], {}):
                decoded.pop("_", None)
        if slot in ("feeling", "reschedule") and isinstance(decoded, dict):
            event = data["event"]
            ref = event["ref"] if isinstance(event, dict) else event[0]
            entries = [decoded] if slot == "feeling" else decoded.get("changes", [])
            if isinstance(entries, list):
                for item in entries:
                    if not isinstance(item, dict):
                        continue
                    candidate = item.get("ref")
                    # Only these tasks have exactly one event. A malformed event
                    # number cannot identify a different candidate in this input.
                    if isinstance(candidate, str) and re.fullmatch(
                        r"e\d+(?:[\s:：].*)?", candidate.strip(), re.S
                    ):
                        item["ref"] = ref
        if slot == "contact_profile" and isinstance(decoded, dict):
            changes = decoded.get("changes")
            if isinstance(changes, list):
                allowed = set(data["fields"])
                references = {item[0] for item in data["turns"]}
                verified = []
                for change in changes:
                    try:
                        item = ProfileChange.model_validate(change)
                    except ValidationError:
                        continue
                    if item.field in allowed and item.refs and set(item.refs) <= references:
                        verified.append(item)
                # Conflicting changes for the same field are ambiguous. Keep
                # independent valid fields and leave the ambiguous ones untouched.
                decoded["changes"] = [
                    item.model_dump()
                    for item in verified
                    if sum(other.field == item.field for other in verified) == 1
                ][:8]
        if slot == "learning_review" and isinstance(decoded, dict):
            decisions = decoded.get("items")
            if isinstance(decisions, list) and decisions:
                allowed = {item[0] for item in data["candidates"]}
                verified_reviews = []
                for decision in decisions:
                    if (
                        isinstance(decision, dict)
                        and decision.get("reason_placeholder") is None
                    ):
                        decision.pop("reason_placeholder", None)
                    try:
                        item = ReviewDecision.model_validate(decision)
                    except ValidationError:
                        continue
                    if item.ref in allowed:
                        verified_reviews.append(item)
                decoded["items"] = [
                    item.model_dump()
                    for item in verified_reviews
                    if sum(other.ref == item.ref for other in verified_reviews) == 1
                ]
                if not decoded["items"]:
                    raise ValueError("No verifiable review decisions")
        result = SCHEMAS[slot].model_validate(decoded).model_dump()
        if slot == "reschedule" and len(result["changes"]) > 1:
            raise ValueError("Multiple changes for one event")
        if slot == "plan":
            if result["seed"] and (
                data["projects"]
                or not any(item["project"] == "new" for item in result["items"])
            ):
                raise ValueError("Unnecessary project")
            if (
                any(row["project"] == "new" for row in result["items"])
                and not result["seed"]
            ):
                raise ValueError("Missing project")
        ref_field = {
            "air": "thread",
            "commitment": "turns",
            "relation": "turns",
            "contact_profile": "turns",
            "expression": "samples",
            "jargon": "contexts",
            "learning_review": "candidates",
            "diary": "events",
            "progress": "evidence",
        }.get(slot)
        refs = {r[0] for r in data[ref_field]} if ref_field else set()
        if slot == "learning_review":
            seen = [item["ref"] for item in result["items"]]
            if len(seen) != len(set(seen)):
                raise ValueError("Duplicate decisions")
        if slot == "contact_profile":
            fields = [item["field"] for item in result["changes"]]
            if len(fields) != len(set(fields)) or not set(fields) <= set(data["fields"]):
                raise ValueError("Unknown or duplicate profile field")
        if slot in ("feeling", "reschedule"):
            event = data["event"]
            refs = {event["ref"] if isinstance(event, dict) else event[0]}
        if slot == "air" and result["action"] != "reply":
            result["ref"] = None
            result["intent"] = ""
            result["use_fact"] = False
        if slot == "vision":
            refs = set(data["media_refs"])
            if [v["ref"] for v in result["images"]] != data["media_refs"]:
                raise ValueError("Image order")
        for row in [
            result,
            *result.get("items", []),
            *result.get("changes", []),
            *result.get("senses", []),
        ]:
            if row.get("ref") is not None and row["ref"] not in refs:
                raise ValueError("Unknown reference")
            if "refs" in row and (
                not set(row["refs"]) <= refs
                or (not row["refs"] and (slot != "diary" or row.get("text")))
            ):
                raise ValueError("Unknown evidence")
            if (
                "project" in row
                and row["project"]
                and row["project"] != "new"
                and row["project"] not in {r[0] for r in data["projects"]}
            ):
                raise ValueError("Unknown project")
            if "milestone" in row and row["milestone"] not in {
                r[0] for r in data["milestones"]
            }:
                raise ValueError("Invalid milestone")
            if "slot" in row and row["slot"] not in data["future_slots"]:
                raise ValueError("No such free interval")
        if slot == "voice" and result["style"] not in data["allowed_styles"]:
            raise ValueError("Unsupported voice")
        if (
            slot == "air"
            and result["action"] == "reply"
            and not any(
                item[0] == result["ref"] and item[5] == "user" and item[6] == "current"
                for item in data["thread"]
            )
        ):
            raise ValueError("No current human reply target")
        if slot == "image_brief" and any(
            x in result["prompt"] for x in ("file://", "http://", "https://", "../", "..\\")
        ):
            raise ValueError("Routing in image prompt")
        return result
    except (ValueError, TypeError, ValidationError, KeyError, RecursionError, IndexError):
        raise Problem("模型返回了无法验证的内容，已停止该步骤。", 422) from None
