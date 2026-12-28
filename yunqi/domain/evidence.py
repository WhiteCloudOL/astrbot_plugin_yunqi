"""Task-local evidence identifiers shared by prompts, validation and persistence."""

from __future__ import annotations

import re

from .core import Row

_TURN = ("ref", "sender", "text")
_MESSAGE = ("ref", "text")
_INPUTS = {
    "commitment": {"turns": _TURN},
    "relation": {"turns": _TURN},
    "contact_profile": {"turns": _TURN},
    "progress": {"evidence": ("ref", "source", "text"), "milestones": ("ref", "topic")},
    "expression": {"samples": _MESSAGE},
    "jargon": {"contexts": _MESSAGE},
    "learning_review": {"candidates": ("ref", "candidate"), "evidence": _MESSAGE},
    "diary": {"events": ("ref", "milestone", "facts", "when")},
}
_CONTAINERS = {
    "relation": "items",
    "progress": "items",
    "contact_profile": "changes",
    "expression": "items",
    "jargon": "senses",
    "learning_review": "items",
}
_PAIRS = {
    "[": "]",
    "【": "】",
    "(": ")",
    "（": "）",
    "‘": "’",
    "“": "”",
    "`": "`",
    '"': '"',
    "'": "'",
    "**": "**",
}
_WITH_LABEL = re.compile(r"([A-Za-z]+\d+)(?:\s*[:：]\s*|\s+)(.+)", re.S)


def references(rows: list) -> set[str]:
    """Collect source IDs without using array positions as substitutes.

    Args:
        rows: Named source records or historical rows with the ID in column zero.

    Returns:
        The exact set of IDs that can be cited.

    Raises:
        ValueError: A row is malformed or a source ID is missing or ambiguous.
    """
    result = set()
    for row in rows:
        if isinstance(row, dict):
            ref = row.get("ref")
        elif isinstance(row, (list, tuple)) and row:
            ref = row[0]
        else:
            raise ValueError("Malformed source row")
        if (
            not isinstance(ref, str)
            or not ref
            or any(char.isspace() for char in ref)
            or ref in result
        ):
            raise ValueError("Missing or duplicate source reference")
        result.add(ref)
    return result


def named_inputs(slot: str, data: Row) -> Row:
    """Name historical array fields without changing the caller's source data.

    Args:
        slot: Model task. Unrelated tasks retain their original field shapes.
        data: Original call arguments, including already named records.

    Returns:
        A shallow copy with the task's evidence tables converted to named objects.

    Raises:
        ValueError: A source row has missing fields or an ambiguous reference.
    """
    result = data.copy()
    for key, fields in _INPUTS.get(slot, {}).items():
        if key not in data:
            continue
        records = data[key]
        references(records)
        converted = []
        for row in records:
            if isinstance(row, dict):
                item = row.copy()
            else:
                if len(row) > len(fields):
                    raise ValueError("Unexpected source fields")
                item = dict(zip(fields, row, strict=False))
            if key == "events":
                item.setdefault("facts", "")
            required = fields[:2] if key == "events" else fields
            if not all(k in item for k in required):
                raise ValueError("Incomplete source row")
            for k in ("text", "topic", "milestone"):
                if k in required and (not isinstance(item[k], str) or not item[k].strip()):
                    raise ValueError("Empty source")
            converted.append(item)
        result[key] = converted
    return result


def resolve_ref(
    candidate: object, allowed: set[str], *, originals: dict[str, str] | None = None
) -> str | None:
    """Verify an explicit reference, never a guessed index, name or closest match.

    Args:
        candidate: Model-provided ID or an object containing only that ID.
        allowed: Exact IDs for this field in this call.
        originals: Optional original labels, keyed by the same IDs.

    Returns:
        A verified ID, or None if the supplied value is absent or ambiguous.
    """
    if isinstance(candidate, dict) and set(candidate) == {"ref"}:
        candidate = candidate["ref"]
    if not isinstance(candidate, str) or not candidate.strip():
        return None
    text = candidate.strip()
    if text in allowed:
        return text
    for left, right in _PAIRS.items():
        if text.startswith(left) and text.endswith(right):
            ref = text[len(left) : -len(right)].strip()
            return ref if ref and ref in allowed else None
    if originals and (match := _WITH_LABEL.fullmatch(text)):
        ref, label = match.groups()
        if (
            ref in allowed
            and label == originals.get(ref)
            and not re.search(r"[A-Za-z]+\d+", label)
        ):
            return ref
    return None


def resolve_output(slot: str, decoded: object, data: Row) -> object:
    """Normalize evidence fields only, before applying the task's closed schema.

    Args:
        slot: Task whose reference namespaces apply.
        decoded: Unvalidated model output.
        data: Exact inputs used for this request.

    Returns:
        The original payload for unrelated tasks. Unresolved references remain
        invalid for schema checks, including an entire partially invalid list.
    """
    if slot not in _INPUTS or not isinstance(decoded, dict):
        return decoded
    fields = named_inputs(slot, data)
    # Each task lists its primary citation table before any supporting tables.
    key = next(iter(_INPUTS[slot]))
    sources = fields[key]
    allowed = references(sources)
    if slot == "learning_review" and "evidence" in fields:
        # A decision identifies a candidate, not a message. Its own provenance
        # must also be intact before it can be promoted from manual review.
        available = references(fields["evidence"])
        for row in sources:
            candidate = row["candidate"]
            refs = candidate.get("refs") if isinstance(candidate, dict) else None
            if not (
                isinstance(refs, list)
                and refs
                and all(isinstance(ref, str) and ref in available for ref in refs)
            ):
                allowed.discard(row["ref"])
    labels = {r["ref"]: r.get("text", r.get("milestone", "")) for r in sources}
    topics = (
        {r["ref"]: r["topic"] for r in fields.get("milestones", [])}
        if slot == "progress"
        else {}
    )
    targets = set(topics)

    def resolve(row: object) -> object:
        if not isinstance(row, dict):
            return row
        item = row.copy()
        if "ref" in item and item["ref"] is not None:
            item["ref"] = resolve_ref(item["ref"], allowed, originals=labels)
            if slot == "commitment" and item["ref"] is None:
                raise ValueError("Unknown commitment reference")
        if "refs" in item:
            refs = item["refs"] if isinstance(item["refs"], list) else [item["refs"]]
            item["refs"] = [resolve_ref(ref, allowed, originals=labels) for ref in refs]
        if slot == "progress" and "milestone" in item:
            item["milestone"] = resolve_ref(item["milestone"], targets, originals=topics)
        return item

    if (
        slot == "commitment"
        and decoded.get("action") != "none"
        and decoded.get("ref") is None
    ):
        raise ValueError("A commitment requires an explicit source")
    if slot not in _CONTAINERS:
        return resolve(decoded)
    container = _CONTAINERS[slot]
    if not isinstance(decoded.get(container), list):
        return decoded
    return {**decoded, container: [resolve(item) for item in decoded[container]]}
