"""Closed output grammars. The model cannot create a recipient, tool call or permission."""

from __future__ import annotations

import re
from collections import Counter
from typing import Annotated, Literal, get_args

from pydantic import (
    BeforeValidator,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from . import evidence, message_output, model_json
from .core import Problem, Row
from .group_turns import reply_choices
from .model_json import OutputProblem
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


def _hour(value: object) -> object:
    if isinstance(value, str) and (
        match := re.fullmatch(r"([01]?[0-9]|2[0-3])[:：]([0-5][0-9])", value.strip())
    ):
        return f"{match[1]:0>2}:{match[2]}"
    return value


type ModelHour = Annotated[Hour, BeforeValidator(_hour)]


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


class SpaceResponse(Message):
    like: bool = False

    @model_validator(mode="after")
    def exclusive(self):
        """Keep silent reactions separate from visible comments."""
        if self.like and self.text:
            raise ValueError("Choose a single Space action")
        return self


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
    day: int = Field(default=0, ge=0, le=0)
    outcome: Outcome | None = None
    start: ModelHour
    end: ModelHour
    project: Short | None
    activity: Title
    location: Short = ""
    outfit: Line = ""


PLAN_ITEM_LIMIT = 24


class PlanResult(Form):
    seed: Interest | None = None
    items: list[Activity] = Field(max_length=PLAN_ITEM_LIMIT)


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
    value: ModelHour
    evidence: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]


class GeneratedAnchor(Anchor):
    start: ModelHour
    end: ModelHour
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
    "space_comment": SpaceResponse,
    "diary": Diary,
    "voice": Voice,
    "memory_followup": Message,
    "persona_profile": PersonaProfile,
    "persona_books": PersonaBooks,
}


_POSITIVE = {"open_invitation", "follow_up", "new_progress"}
_REASONS = get_args(Reason.__value__)


def _decision(slot: str, decoded: Row, data: Row) -> None:
    for key in ("action", "reason", "tone"):
        if isinstance(decoded.get(key), str):
            decoded[key] = decoded[key].strip().lower()
    action = decoded.get("action")
    reason = decoded.get("reason")
    if slot == "timing":
        if reason not in _REASONS:
            decoded["reason"] = reason = "uncertain"
        if action == "now" and reason not in _POSITIVE:
            decoded["action"] = (
                "wait" if reason in ("occupied", "pair_chat", "pending_more") else "drop"
            )
        return
    if decoded.get("tone") not in ("light", "neutral", "calm"):
        decoded["tone"] = "neutral"
    if action in ("skip", "wait", "exit"):
        # Abstaining must never trigger a second draw just to pick a target.
        if decoded.get("text") in (None, ""):
            decoded.pop("text", None)
        if reason not in _REASONS or reason in _POSITIVE:
            decoded["reason"] = {
                "wait": "pending_more",
                "exit": "closed",
                "skip": "uncertain",
            }[action]
        decoded.update(ref=None, intent="", use_fact=False)
        return
    if action != "reply":
        raise OutputProblem("action")
    if not isinstance(reason, str) or reason not in _POSITIVE:
        # The decision and reason disagree. A negative reason cannot enable speech.
        if reason not in _REASONS:
            decoded["reason"] = "uncertain"
        decoded.update(action="skip", ref=None, intent="", use_fact=False, tone="neutral")
        return
    turns, choices = reply_choices(data)
    candidate = decoded.get("ref")
    labels = {turn["ref"]: turn["text"].strip() for turn in turns}
    ref = evidence.resolve_ref(candidate, set(choices), originals=labels)
    if not ref and len(choices) == 1 and isinstance(candidate, str):
        # A model can copy the complete question instead of its ref. Match it
        # across history and current messages, including ineligible speakers.
        text = candidate.strip()
        matches = [key for key, value in labels.items() if value == text]
        if (
            len(text) >= 5
            and len(matches) == 1
            and matches == choices
            and "…" not in text
            and "..." not in text
            and not re.search(r"[a-zA-Z]+\d+", text)
            and not text.isnumeric()
            and all(
                text not in (turn["sender"].get("nickname"), turn["sender"].get("user_id"))
                for turn in turns
                if isinstance(turn.get("sender"), dict)
            )
        ):
            ref = matches[0]
    if not ref:
        raise OutputProblem("target")
    decoded["ref"] = ref
    if decoded.get("intent") is None:
        decoded["intent"] = ""
    if not data.get("contribution", {}).get("公开经历") or decoded.get("use_fact") is None:
        decoded["use_fact"] = False


def _time_range(value: str) -> tuple[str, str] | None:
    # Accept common punctuation only for two complete clock times. Never
    # discard a date, an offset, a partial interval or a different duration.
    time = r"((?:[01]?[0-9]|2[0-3])[:：][0-5][0-9])"
    if isinstance(value, str) and (
        match := re.fullmatch(rf"{time}\s*[-–—~～至到]\s*{time}", value.strip())
    ):
        return _hour(match[1]), _hour(match[2])
    return None


def _single_event(slot: str, decoded: Row, data: Row) -> None:
    event = data["event"]
    (ref,) = evidence.references([event])
    labels = (
        [event.get(key) for key in ("title", "milestone", "facts")]
        if isinstance(event, dict)
        else event[1:]
    )
    entries = [decoded] if slot == "feeling" else decoded.get("changes")
    if not isinstance(entries, list) or len(entries) > 1:
        raise OutputProblem("structure")
    for entry in entries:
        if not isinstance(entry, dict):
            raise OutputProblem("structure")
        raw = entry.get("ref")
        if not evidence.resolve_ref(raw, {ref}):
            # Only these two tasks always carry one event. Recover a single
            # mistyped event number, never mixed IDs or invented sources.
            match = (
                re.fullmatch(r"(e[0-9]+)(?:[\s:：]+(.+))?", raw.strip(), re.S)
                if isinstance(raw, str)
                else None
            )
            if (
                not match
                or not re.fullmatch(r"e[0-9]+", ref)
                or (
                    match[2]
                    and (
                        match[1] != ref
                        or re.search(r"[A-Za-z]+\d+", match[2])
                        or (match[2] != "活动记录" and match[2] not in labels)
                    )
                )
            ):
                raise OutputProblem("reference")
        entry["ref"] = ref
        if slot == "reschedule":
            options = data["future_slots"]
            if not isinstance(options, list) or not isinstance(entry.get("slot"), str):
                raise OutputProblem("interval")
            label = entry["slot"].strip()
            if label not in options:
                proposed = _time_range(label)
                matches = [s for s in options if proposed and _time_range(s) == proposed]
                if len(matches) != 1:
                    raise OutputProblem("interval")
                entry["slot"] = matches[0]


def _independent(slot: str, decoded: Row, data: Row) -> None:
    # A malformed field must not discard an independent verified update. A pair
    # of conflicting updates cannot be decided by the order of the model output.
    profile = slot == "contact_profile"
    key, identity = ("changes", "field") if profile else ("items", "ref")
    rows = decoded.get(key)
    if not isinstance(rows, list) or not rows:
        return
    verified = []
    for row in rows:
        try:
            if profile:
                item = model_json.validate(ProfileChange, row)
                if item.field not in data["fields"]:
                    # Some providers emit the displayed label instead of its key.
                    # Only accept an exact, unambiguous match among unlocked fields.
                    matches = [
                        key for key, label in data["fields"].items() if label == item.field
                    ]
                    if len(matches) == 1:
                        item = item.model_copy(update={"field": matches[0]})
                if item.field not in data["fields"] or not item.refs:
                    continue
            else:
                item = model_json.validate(ReviewDecision, row)
        except ValidationError:
            continue
        verified.append(item.model_dump())
    counts = Counter(item[identity] for item in verified)
    unique = [item for item in verified if counts[item[identity]] == 1]
    if not unique and not profile:
        raise OutputProblem("reference")
    decoded[key] = unique[:8] if profile else unique


def parse(slot: str, raw: str, data: Row, *, report: Row | None = None) -> Row:
    """Check one assistant response against its task and the exact sources supplied.

    Args:
        slot: Model task whose schema and evidence rules apply.
        raw: Complete response text, without transport metadata.
        data: Input used to generate this response.
        report: Optional diagnostics, without raw response text.

    Returns:
        A validated result with normalized references.

    Raises:
        OutputProblem: The response cannot be verified without guessing.
    """
    try:
        decoded = model_json.decode(raw, slot=slot)
        if slot in ("air", "timing"):
            _decision(slot, decoded, data)
        elif slot in ("feeling", "reschedule"):
            _single_event(slot, decoded, data)
        else:
            try:
                decoded = evidence.resolve_output(slot, decoded, data)
            except ValueError:
                raise OutputProblem("reference") from None
        if slot == "contact_profile" and report is not None:
            # Invalid fields or conflicting changes can also leave an empty list.
            report["profile_empty"] = (
                isinstance(decoded, dict) and decoded.get("changes") == []
            )
        if slot in ("contact_profile", "learning_review"):
            _independent(slot, decoded, data)
        result = model_json.validate(SCHEMAS[slot], decoded).model_dump()
        if slot == "plan":
            projects = evidence.references(data["projects"])
            required = {
                item["project"] for item in result["items"] if item["project"] is not None
            }
            if ("new" in required) != bool(result["seed"]) or (projects and result["seed"]):
                raise OutputProblem("project")
            if not required <= projects | {"new"}:
                raise OutputProblem("project")
        if slot in ("expression", "jargon", "diary"):
            statements = result.get("items", result.get("senses", [result]))
            if any(
                not row["refs"] and (slot != "diary" or row["text"]) for row in statements
            ):
                raise OutputProblem("reference")
        if slot == "vision":
            refs = data["media_refs"]
            if (
                not isinstance(refs, list)
                or not refs
                or len(set(refs)) != len(refs)
                or [v["ref"] for v in result["images"]] != refs
            ):
                raise OutputProblem("image_order")
        if slot == "voice":
            allowed = data["allowed_styles"]
            if not isinstance(allowed, list) or result["style"] not in allowed:
                raise OutputProblem("style")
        try:
            message_output.validate(slot, result)
        except ValueError:
            raise OutputProblem("content") from None
        return result
    except OutputProblem:
        raise
    except ValidationError as exc:
        error = exc.errors(include_url=False, include_input=False, include_context=False)[0]
        if any(k in ("ref", "refs", "milestone") for k in error["loc"]):
            raise OutputProblem("reference") from None
        issue = {
            "extra_forbidden": "extra",
            "missing": "missing",
            "literal_error": "enum",
        }.get(error["type"], "schema")
        raise OutputProblem(issue) from None
    except (
        Problem,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        IndexError,
        OverflowError,
    ):
        raise OutputProblem("schema") from None
