"""Build one ordered presentation for a complete reply, without touching transport."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field, replace
from typing import Any

from astrbot.api.message_components import At, Face, File, Image, Plain, Record, Reply

from .bubbles import speech_safe, split_text
from .delivery import Output
from .expression import Spoken, normalize_delivery, parse_speech, score_speech


@dataclass(slots=True, repr=False)
class Segment:
    """Only live plans retain component references and the clean history projection."""

    kind: str
    components: list[Any]
    raw: str = ""
    original: str = ""
    spoken: Spoken = field(default_factory=lambda: Spoken("", ""))
    note: str = ""
    delay: float = 0
    copy: bool = False
    status: str = "pending"

    @property
    def visible(self) -> str:
        """Return clean text even when the final component is audio."""
        return self.spoken.visible


def _kind(component: Any) -> str:
    for cls, name in (
        (Image, "image"),
        (Face, "face"),
        (File, "file"),
        (Record, "voice"),
        (Plain, "text"),
    ):
        if isinstance(component, cls):
            return name
    return "native"


def _eligible(
    segment: Segment, options: Output, caps: dict, scene: str, relation: str
) -> int:
    if (
        segment.kind != "text"
        or len(segment.components) != 1
        or not isinstance(segment.components[0], Plain)
        or scene in ("serious", "long")
    ):
        segment.note = segment.note or "保留结构或组件顺序"
        return 0
    if not options.voice_min <= len(segment.visible.strip()) <= options.voice_max or (
        len(segment.spoken.speech) > int(caps.get("max_characters") or options.voice_max)
    ):
        segment.note = "超出朗读字数范围"
        return 0
    score = score_speech(segment.spoken, scene=scene, relation=relation)
    if score <= 0 and speech_safe(segment.visible):
        segment.note = "更像铺垫或过渡，优先保留文字"
    elif score <= 0:
        segment.note = "保留技术内容、敏感标识或不完整短句"
    return score


def _narrate(
    pieces: list[Segment],
    options: Output,
    caps: dict,
    scene: str,
    relation: str,
    first_text: bool,
) -> list[Segment]:
    scores = [_eligible(p, options, caps, scene, relation) for p in pieces]
    if first_text and scores:
        scores[0] = 0
        pieces[0].note = "保留首条文字的引用或提醒"
    if not any(scores) and not (options.narration == "whole" and len(pieces) > 1):
        return pieces
    if options.narration in ("whole", "merge"):
        # Never move speech across a file, image or a part that cannot be read.
        if options.narration == "whole":
            if first_text or any(
                part.kind != "text"
                or len(part.components) != 1
                or not isinstance(part.components[0], Plain)
                or not speech_safe(part.visible)
                for part in pieces
            ):
                return pieces
            left, right = 0, len(pieces) - 1
        else:
            center = scores.index(max(scores))
            left = right = center
            cap = min(
                options.voice_max, int(caps.get("max_characters") or options.voice_max)
            )
            total = len(pieces[center].visible)
            while (
                left
                and scores[left - 1]
                and total + len(pieces[left - 1].visible) + 2 <= cap
            ):
                left -= 1
                total += len(pieces[left].visible) + 2
            while (
                right + 1 < len(pieces)
                and scores[right + 1]
                and total + len(pieces[right + 1].visible) + 2 <= cap
            ):
                right += 1
                total += len(pieces[right].visible) + 2
        if right != left:
            group = pieces[left : right + 1]
            raw = "\n\n".join(part.raw for part in group)
            spoken = parse_speech(raw, caps)
            combined = Segment(
                "text",
                [Plain(spoken.visible)],
                raw,
                "\n\n".join(p.original for p in group),
                spoken,
            )
            if not _eligible(combined, options, caps, scene, relation):
                return pieces
            pieces[left : right + 1] = [combined]
        winners = {left}
    else:
        maximum = options.max_voices if options.narration == "mixed" else 1
        winners = set(
            sorted((i for i, n in enumerate(scores) if n > 0), key=lambda i: -scores[i])[
                :maximum
            ]
        )
    result = []
    for index, part in enumerate(pieces):
        if index not in winners:
            result.append(part)
            continue
        caption = options.transcript or options.narration == "transcript"
        if caption:
            result.append(replace(part, note="保留此段原文"))
        result.append(
            replace(
                part,
                kind="voice",
                copy=caption,
                note="适合口头表达，已合并相邻正文"
                if "\n\n" in part.raw
                else "语意完整，适合口头表达",
            )
        )
    return result


def compose(
    components: list[Any],
    options: Output,
    *,
    scene: str = "private",
    selected: bool = False,
    caps: dict | None = None,
    relation: str = "normal",
    energy: int | float | None = None,
    first_text: bool = False,
) -> list[Segment]:
    """Preserve component order and attach only authorized speech to eligible units.

    Args:
        components: Complete original message chain. Existing audio remains host-owned.
        options: Validated effective output policy.
        scene: Single conversational purpose selected before generation.
        selected: One previously recorded voice decision for the entire turn.
        caps: Legal controls of the chosen voice service, if any.
        relation: Tone of the relation, never a source of authorization.
        energy: Current energy, when available and allowed.
        first_text: Preserve a host-added mention, prefix or reply on a text header.

    Returns:
        Ordered segments. The caller must not send an additional copy of the source.
    """
    caps = caps or {}
    if any(isinstance(item, Record) for item in components):
        return []
    grouped = []
    for component in components:
        if isinstance(component, Plain) and grouped and isinstance(grouped[-1], Plain):
            grouped[-1] = Plain(grouped[-1].text + component.text)
        else:
            grouped.append(component)
    inline = any(
        (isinstance(c, Image) and options.image == "original")
        or (isinstance(c, Face) and options.face == "original")
        for c in grouped
    )
    preserve = inline or options.mode in ("host", "off") or options.owner == "host"
    if preserve and not (len(grouped) == 1 and isinstance(grouped[0], Plain)):
        clean = [
            Plain(parse_speech(c.text, caps).visible) if isinstance(c, Plain) else c
            for c in grouped
        ]
        body = "".join(c.text for c in clean if isinstance(c, Plain))
        if not body.strip() and not any(
            not isinstance(c, (Plain, At, Reply)) for c in clean
        ):
            return []
        return [
            Segment(
                "native", clean, body, body, Spoken(body, body), note="保留原始组件顺序"
            )
        ]
    pending = []
    pieces = []
    left = options.limit
    remaining = sum(isinstance(c, Plain) for c in grouped)
    for item in grouped:
        if isinstance(item, Plain):
            remaining -= 1
            source = normalize_delivery(item.text)
            parts = split_text(
                source,
                mode="off" if preserve else options.mode,
                minimum=options.minimum,
                maximum=options.maximum,
                limit=max(1, left - remaining),
                long_text=options.long_text,
                literals=tuple(options.literals),
                technical=scene in ("serious", "long"),
                omit_period=False,
            )
            left -= len(parts)
            for raw in parts:
                original = parse_speech(raw, caps)
                body = original.visible
                if not body.strip():
                    continue
                note = ""
                if (
                    scene in ("serious", "long")
                    or re.search(r"https?://|`|\$|\\\[|(?:\n|^)\s*(?:[>|]|\d+\.\s)", body)
                    or any(token in source for token in options.literals)
                ):
                    note = "保护结构、链接或不分段短语"
                elif (
                    not preserve
                    and options.omit_period
                    and body.rstrip().endswith("。")
                    and not (len(source) > options.maximum and options.long_text == "keep")
                ):
                    visible = split_text(
                        body, mode="smart", limit=1, maximum=options.maximum
                    )[0]
                    if visible != body:
                        raw = re.sub(r"。(\s*)$", r"\1", raw)
                spoken = parse_speech(raw, caps)
                pieces.append(
                    Segment(
                        "text", [*pending, Plain(spoken.visible)], raw, body, spoken, note
                    )
                )
                pending = []
            continue
        if isinstance(item, (At, Reply)):
            pending.append(item)
            continue
        kind = _kind(item)
        follow = (
            options.image
            if kind == "image"
            else options.face
            if kind == "face"
            else "separate"
        )
        if follow == "next":
            pending.append(item)
        elif follow == "previous" and pieces and not pending:
            pieces[-1].components.append(item)
        else:
            pieces.append(Segment(kind, [*pending, item], note="保持媒体顺序"))
            pending = []
    if pending:
        if pieces:
            pieces[-1].components.extend(pending)
        elif any(not isinstance(c, (At, Reply)) for c in pending):
            pieces.append(Segment("native", pending))
    # A protected layout or interleaved native components take precedence over a hard cut.
    if len(pieces) > options.limit and any(not isinstance(c, Plain) for c in grouped):
        while len(pieces) > options.limit:
            tail = pieces.pop()
            before = pieces.pop()
            joined = [before, tail]
            content = "\n\n".join(p.visible for p in joined if p.visible)
            history = "\n\n".join(p.original for p in joined if p.original)
            glue = [Plain("\n\n")] if before.visible and tail.visible else []
            pieces.append(
                Segment(
                    "native",
                    before.components + glue + tail.components,
                    content,
                    history,
                    Spoken(content, content),
                    note="超出条数，保序合并",
                )
            )
    if selected and options.narration != "text":
        pieces = _narrate(pieces, options, caps, scene, relation, first_text)
    for segment in pieces[1:]:
        wait = options.gap
        if options.pace != "fixed":
            wait = random.uniform(options.low, options.high)
            if options.pace == "typing":
                wait += max(0, len(segment.visible) - 12) / options.cps
        if options.media_pace and options.pace != "fixed":
            wait *= {"image": 1.14, "voice": 1.16, "face": 0.72, "file": 1.1}.get(
                segment.kind, 1.0
            )
        if options.state_pace and energy is not None and options.pace != "fixed":
            wait *= 1 + (50 - min(100, max(0, energy))) * 0.004
        segment.delay = round(min(options.max_delay, max(0, wait)), 2)
    return pieces
