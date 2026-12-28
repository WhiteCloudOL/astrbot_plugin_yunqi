"""Generate editable drafts from the selected AstrBot persona."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Literal

from pydantic import Field

from ..domain.core import Conflict, Problem, Row, Target, normalize
from ..domain.outputs import GeneratedPersonaBook, PersonaBook, PersonaBooks, PersonaProfile
from ..domain.policy import settings
from ..domain.settings import Form, Line, PersonaData, Short
from ..services import bindings, book
from ..storage.database import DB, audit, rows


class Generate(Form):
    kind: Literal["profile", "books"]
    preference: Line | None = None
    provider: Short = ""
    request_id: Short = ""


class ImportBooks(PersonaBooks):
    items: list[PersonaBook] = Field(min_length=1, max_length=12)
    confirm: Literal[True]


def unique_books(c: DB, w: str, items: list[PersonaBook]) -> list[PersonaBook]:
    """Find new entries by normalized title and body, including in the current batch."""
    existing = rows(c, "SELECT title,body FROM book WHERE world_id=?", (w,))
    titles = {normalize(row["title"]) for row in existing}
    bodies = {normalize(row["body"]) for row in existing}
    pending = []
    for item in items:
        title, body = normalize(item.title), normalize(item.body)
        if title in titles or body in bodies:
            continue
        titles.add(title)
        bodies.add(body)
        pending.append(item)
    return pending


_PROFILE_TOPICS = (
    "角色档案",
    "角色介绍",
    "角色性格",
    "个人经历",
    "年龄与生日",
    "外貌特征",
    "稳定形象",
    "衣着偏好",
    "穿搭偏好",
    "服装偏好",
    "外观与衣着",
    "兴趣爱好",
    "饮食偏好",
    "日常作息",
    "生活习惯",
    "语气与表达",
    "说话风格",
    "对话示例",
    "称呼习惯",
    "人际相处",
    "社交风格",
    "互动边界",
)
_GENERIC_WORLD = {"现代社会", "现代世界", "现实世界", "现实社会", "普通日常", "轻松日常"}
_PREFERENCE = re.compile(
    r"喜欢|偏爱|爱好|常穿|爱穿|穿着|爱吃|爱喝|擅长|习惯|最爱|性格|语气"
)
_EXTERNAL = re.compile(
    r"规则|规定|特有|由来|传说|位于|是一种|称为|属于|成立|创建|发源|历史|流传|生产"
)


def _external_book(item: GeneratedPersonaBook, source: str, names: set[str]) -> bool:
    """Require grounded external lore and screen obvious character-profile projections."""
    title, subject, evidence = map(normalize, (item.title, item.subject, item.evidence))
    if not subject or not evidence or subject not in evidence or evidence not in source:
        return False
    if subject in names or title in names or subject in _GENERIC_WORLD:
        return False
    if any(topic in title or topic in subject for topic in _PROFILE_TOPICS):
        return False
    if item.category == "person" and any(
        name in subject and "的" not in subject and len(name) >= 2 for name in names
    ):
        return False
    if item.category in ("world", "concept", "artifact") and (
        _PREFERENCE.search(evidence) and not _EXTERNAL.search(evidence)
    ):
        return False
    return True


# Only extract explicit clock values from the quoted human-authored text.
_CLOCK = re.compile(
    r"(?P<period>凌晨|早晨|早上|上午|中午|下午|傍晚|晚上|夜间|夜里|深夜|早|晚)?\s*"
    r"(?<![0-9])(?P<hour>[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})"
    r"(?::(?P<digit>[0-9]{2})(?![0-9])|[点时](?:(?P<half>半)|"
    r"(?P<minute>[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})分)?|"
    r"(?=\s*(?:am|pm)\b))\s*(?P<english>am|pm)?",
    re.I,
)
_CHINESE_DIGITS = dict(zip("零一二三四五六七八九", range(10), strict=True)) | {
    "〇": 0,
    "两": 2,
}


def _clock_values(text: str) -> list[str]:
    """Preserve the order of explicit times, including ranges sharing a day part."""

    def number(raw: str) -> int:
        if raw.isdecimal():
            return int(raw)
        if "十" in raw:
            tens, ones = raw.split("十", 1)
            return (number(tens) if tens else 1) * 10 + (number(ones) if ones else 0)
        return _CHINESE_DIGITS.get(raw, -1)

    result = []
    previous_end = 0
    previous_part = ""
    # Separate the day from the clock in forms such as 周三九点.
    text = re.sub(
        r"((?:周|星期|礼拜)[一二三四五六日天])(?=[一二两三四五六七八九十])", r"\1 ", text
    )
    for match in _CLOCK.finditer(text):
        hour = number(match["hour"])
        minute = 30 if match["half"] else number(match["digit"] or match["minute"] or "0")
        part = match["period"] or match["english"] or ""
        if (
            not part
            and previous_part
            and result
            and text[previous_end : match.start()].strip()
            in ("到", "至", "-", "–", "—", "~")
            and 1 <= hour <= 12
            and hour + 12 >= int(result[-1][:2])
        ):
            part = previous_part
        previous_part = part
        previous_end = match.end()
        if (
            part in ("下午", "傍晚", "晚上", "夜间", "夜里", "深夜", "晚", "pm")
            and 1 <= hour < 12
        ):
            hour += 12
        elif part in ("凌晨", "晚上", "夜间", "夜里", "深夜", "晚", "am") and hour == 12:
            hour = 0
        elif part == "中午" and 1 <= hour < 6:
            hour += 12
        if hour == 24 and minute == 0:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            result.append(f"{hour:02d}:{minute:02d}")
    return result


_RECURRENCE = re.compile(
    r"每|平日|工作日|周[一二三四五六日天末]|星期|礼拜|逢|every|daily|weekdays|weekly|weekends|mondays|tuesdays|wednesdays|thursdays|fridays|saturdays|sundays|固定|例行",
    re.I,
)


def _routine_days(text: str) -> set[int]:
    """Use explicitly stated day sets rather than inventing a recurrence."""
    if re.search(r"每天|每日|天天|every day|daily", text):
        return set(range(1, 8))
    if re.search(r"工作日|平日|weekdays", text):
        return set(range(1, 6))
    if re.search(r"周末|weekends", text):
        return {6, 7}
    names = {name: i for i, name in enumerate("一二三四五六日", 1)} | {"天": 7}
    found = set()
    for start, end in re.findall(
        r"(?:周|星期|礼拜)([一二三四五六日天])\s*(?:至|到|-|–|—|~)\s*(?:周|星期|礼拜)?([一二三四五六日天])",
        text,
    ):
        first, last = names[start], names[end]
        found.update(
            range(first, last + 1)
            if first <= last
            else (*range(first, 8), *range(1, last + 1))
        )
    for group in re.findall(
        r"(?:周|星期|礼拜)([一二三四五六日天](?:\s*[、,，和及与]\s*[一二三四五六日天])*)",
        text,
    ):
        found.update(names[n] for n in group if n in names)
    for i, name in enumerate(
        ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), 1
    ):
        if re.search(r"\b" + name + r"s?\b", text):
            found.add(i)
    return found


def _profile_draft(output: Row, prompt: str) -> Row:
    """Exclude unconfirmed routine values and keep the user-facing draft sparse."""
    generated = PersonaProfile.model_validate(output)
    profile = {
        k: v
        for k, v in generated.model_dump(include=set(PersonaData.model_fields)).items()
        if v
    }
    source = normalize(prompt)
    evidence: Row = {}
    time_cues = re.compile(
        r"(?P<wake>起床|睡醒|(?<!提)醒|起身|\b(?:wakes?|rises?)\b)|"
        r"(?P<sleep>睡(?!前|醒)|就寝|休息|上床|\b(?:bed|sleeps?)\b)"
    )
    for key in ("sleep", "wake"):
        item = getattr(generated, key)
        if not item or (text := normalize(item.evidence)) not in source:
            continue
        # A single quotation often contains both wake and sleep. The clock and
        # the corresponding action must belong to the same unambiguous clause.
        confirmed = set()
        for clause in re.split(r"[,。;!?]", text):
            if re.search(
                r"今[天早晚]|明[天早晚]|昨[天晚]|临时|today|tonight|tomorrow", clause
            ):
                continue
            times = _clock_values(clause)
            cues = [match.lastgroup for match in time_cues.finditer(clause)]
            if len(times) == len(cues):
                confirmed.update(
                    t for t, cue in zip(times, cues, strict=True) if cue == key
                )
            elif len(times) == 1 and set(cues) == {key}:
                confirmed.add(times[0])
        if confirmed == {item.value}:
            profile[key] = item.value
            evidence[key] = item.evidence
    if profile.get("sleep") and profile.get("sleep") == profile.get("wake"):
        for key in ("sleep", "wake"):
            profile.pop(key, None)
            evidence.pop(key, None)
    anchors = []
    sources = []
    seen = set()
    for item in generated.anchors:
        text = normalize(item.evidence)
        interval = [item.start, item.end]
        if (
            text not in source
            or (
                _clock_values(text) != interval
                and not any(
                    _clock_values(part) == interval for part in re.split(r"[,。;!?]", text)
                )
            )
            or not _RECURRENCE.search(text)
            or set(item.days) != _routine_days(text)
            or (
                re.search(r"下周|本周|这周|上周|下星期|this week|next week", text)
                and not re.search(r"每|固定|例行|every|weekly", text)
            )
        ):
            continue
        row = item.model_dump(exclude={"evidence"})
        if item.location and normalize(item.location) not in text:
            row["location"] = ""
        row["days"] = sorted(set(row["days"]))
        key = (normalize(item.title), item.start, item.end, tuple(row["days"]))
        if key in seen:
            continue
        seen.add(key)
        anchors.append(row)
        sources.append(item.evidence)
    if anchors:
        profile["anchors"] = anchors
        evidence["anchors"] = sources
    return {"profile": profile, "routine_evidence": evidence}


def save_books(c: DB, w: str, epoch: int, p: ImportBooks) -> Row:
    """Import selected new entries atomically, preserving existing world-book records."""
    bindings.binding(c, w, epoch)
    items = unique_books(c, w, p.items)
    for item in items:
        book.save(c, w, book.Book(**item.model_dump(exclude={"category"}), enabled=True))
    if items:
        audit(c, w, "admin", "book.import_persona", count=len(items))
    return {"imported": len(items), "skipped": len(p.items) - len(items)}


async def generate(rt: Any, w: str, epoch: int, p: Generate) -> Row:
    """Read the verified persona via the host API and produce a model-reviewed draft."""
    await rt.identity.refresh(force=True)
    target, cfg = await rt.db.read(
        lambda c: (Target.from_row(bindings.binding(c, w, epoch)), settings(c, w)[1])
    )
    persona = rt.identity.personas.get(target.persona_name)
    if (
        not rt.identity.inventoried
        or rt.identity.source != target.host_key
        or not persona
        or not persona.reliable
        or persona.key != target.persona_key
        or not (prompt := persona.prompt.strip())
    ):
        raise Problem("当前 AstrBot 人设未核实或内容为空，请检查平台与人设。", 409)

    def check(c: DB):
        if Target.from_row(bindings.binding(c, w, epoch)) != target:
            raise Conflict("角色绑定已变化，请重新生成。")

    slot = "persona_profile" if p.kind == "profile" else "persona_books"
    names = list(
        dict.fromkeys(
            name.strip()
            for name in (
                target.persona_name,
                cfg.label,
                *re.split(r"[,，、;；\s]+", cfg.aliases),
            )
            if name.strip()
        )
    )
    fields = {
        "persona": prompt,
        "preference": p.preference
        if p.preference is not None
        else (cfg.profile_preference if p.kind == "profile" else cfg.book_preference),
    }
    if p.kind == "profile":
        fields["character_name"] = target.persona_name
    else:
        fields["character_names"] = names
    report = {}
    output = await rt.providers.run(
        w,
        slot,
        fields,
        epoch=epoch,
        umo="" if p.provider else await rt.session(w, epoch),
        provider_id=p.provider,
        check=check,
        report=report,
        deadline=120,
        budget_until=asyncio.get_running_loop().time() + 180,
    )
    await rt.identity.refresh(force=True)
    if (
        not rt.identity.inventoried
        or rt.identity.source != target.host_key
        or rt.identity.personas.get(target.persona_name) != persona
    ):
        raise Conflict("AstrBot 人设已变化，请重新生成。")
    await rt.db.read(check)
    if p.kind == "profile":
        return {**_profile_draft(output, prompt), **report}

    generated = PersonaBooks.model_validate(output).items
    source = normalize(prompt)
    name_keys = set(map(normalize, names))
    selected = [
        PersonaBook.model_validate(item.model_dump(exclude={"subject", "evidence"}))
        for item in generated
        if _external_book(item, source, name_keys)
    ]
    items = await rt.db.read(lambda c: unique_books(c, w, selected))
    return {
        "items": [item.model_dump() for item in items],
        "skipped": len(selected) - len(items),
        "filtered": len(generated) - len(selected),
        **report,
    }
