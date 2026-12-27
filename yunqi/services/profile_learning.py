"""Learn descriptive profile fields from authorized, short-lived conversation evidence."""

from __future__ import annotations

import re
from collections import OrderedDict

from ..domain.contact_profile import learned_fields
from ..domain.core import (
    Incoming,
    Problem,
    Row,
    Scope,
    normalize,
    pack,
    speaker_identity,
    unpack,
)
from ..domain.policy import access, contact_row
from ..domain.settings import Profile
from ..storage.database import DB, audit
from . import people
from .air import SENSITIVE
from .learning import Sample

PERSONAL = re.compile(
    r"我(?:最|平时|最近|现在|一直|以前)?(?:喜欢|爱好|擅长|习惯|不喜欢|讨厌|在学|是做|做的是|正在|希望|想要|比较|一般|觉得|是|叫|学|工作|读|上班|在|玩|有|不太)|我(?:不|更)希望|平常我|我的(?:兴趣|爱好|工作|职业|生日|专业)|i (?:like|love|prefer|work|study|usually|enjoy|dislike|am)",
    re.I,
)
CORRECTION = re.compile(
    r"现在|已经|其实|改成|不再|更喜欢|以前|不是|变成|now|actually", re.I
)


def worthwhile(text: str) -> bool:
    return bool(len(text) >= 5 and not SENSITIVE.search(text) and PERSONAL.search(text))


class ProfileSamples:
    """Bound short-lived evidence per verified member or group, independently of slang learning."""

    def __init__(self):
        self.windows: OrderedDict[tuple, tuple[int, list[Sample], int]] = OrderedDict()

    def clear(self, world: str = "") -> None:
        if not world:
            self.windows.clear()
        else:
            for key in tuple(self.windows):
                if key[0] == world:
                    self.windows.pop(key)

    def retract(self, source: str) -> None:
        """Remove a withdrawn line from individual and group windows."""
        for _, samples, _ in self.windows.values():
            samples[:] = [item for item in samples if item.fingerprint != source]

    def collect(self, s: Scope, inc: Incoming, *, group: bool = False) -> list[Sample]:
        if (
            inc.command
            or inc.bot
            or len(inc.text.strip()) < 4
            or SENSITIVE.search(inc.text)
        ):
            return []
        key = (s.world, s.epoch, s.policy, s.contact if group else s.subject, group)
        start, samples, last = self.windows.pop(key, (inc.at, [], 0))
        if inc.at - start > 1800:
            start, samples = inc.at, []
        sample = Sample(s.subject, inc.fingerprint, inc.at, inc.text[:240])
        if not any(x.contact == sample.contact and x.text == sample.text for x in samples):
            samples.append(sample)
        samples = samples[-10:]
        enough = (
            len(samples) >= 5 and len({item.contact for item in samples}) >= 2
            if group
            else worthwhile(inc.text) or len(samples) >= 4
        )
        interval = 1800 if group else 900
        ready = enough and (not last or inc.at - last >= interval)
        self.windows[key] = (start, [] if ready else samples, inc.at if ready else last)
        while len(self.windows) > 256:
            self.windows.popitem(last=False)
        return samples if ready else []


def permitted(c: DB, s: Scope, ident: str, members: tuple[str, ...], now: int):
    try:
        ctx = access(c, s.world, ident, now)
        if ctx.version != s.policy or ctx.effects["analysis"]["hard"]:
            return None
        if not all(ctx.allows(x) for x in ("learn", "record", "reference", "relation")):
            return None
        if s.group:
            for member in (s.contact, *members):
                participant = access(c, s.world, member, now)
                if participant.contact["audience_id"] != s.audience or not all(
                    participant.allows(x)
                    for x in ("observe", "air_model", "learn", "record", "reference")
                ):
                    return None
        return ctx
    except Problem:
        return None


def prepare(
    c: DB, s: Scope, samples: list[tuple[str, str]], group: bool, now: int
) -> Row | None:
    """Reserve one bounded inference interval and capture the editable revision."""
    clean = [
        (member, text[:240])
        for member, text in samples
        if text
        and not SENSITIVE.search(text)
        and not text.startswith("/")
        and (group or member == s.subject)
    ]
    members = tuple(dict.fromkeys(member for member, _ in clean))
    if (
        group
        and (len(members) < 2 or len(clean) < 3)
        or not group
        and not (any(worthwhile(text) for _, text in clean) or len(clean) >= 4)
    ):
        return None
    ident = s.contact if group else s.subject
    ctx = permitted(c, s, ident, members, now)
    if not ctx:
        return None
    profile = Profile.model_validate(unpack(ctx.contact["profile"]))
    fields = learned_fields(profile, group) if profile.auto_update else {}
    if not fields:
        return None
    interval = 1800 if group else 900
    reserved = c.execute(
        """INSERT INTO contact_profile_learning VALUES(?,?,?)
        ON CONFLICT(world_id,contact_id) DO UPDATE SET last_attempt=excluded.last_attempt
        WHERE contact_profile_learning.last_attempt<=?""",
        (s.world, ident, now, now - interval),
    ).rowcount
    if not reserved:
        return None
    identities = {}
    for member in members:
        contact = contact_row(c, s.world, member)
        identities[member] = {
            **speaker_identity(contact["account_id"], contact["name"]),
            "platform": contact["platform"],
            "platform_instance": contact["adapter"],
        }
    turns = [
        [f"m{i + 1}", identities[member], text]
        for i, (member, text) in enumerate(clean[-10:])
    ]
    known = {k: getattr(profile, k) for k in fields if getattr(profile, k)}
    return {
        "id": ident,
        "revision": ctx.contact["revision"],
        "members": members,
        "group": group,
        "data": {
            "kind": "group" if group else "user",
            "fields": fields,
            "known": known,
            "turns": turns,
        },
    }


def apply(c: DB, s: Scope, task: Row, result: Row, now: int) -> int:
    """Apply high-confidence changes only while scope, edit revision and locks still match."""
    ctx = permitted(c, s, task["id"], task["members"], now)
    if not ctx or ctx.contact["revision"] != task["revision"]:
        return 0
    p = Profile.model_validate(unpack(ctx.contact["profile"]))
    if not p.auto_update:
        return 0
    allowed = learned_fields(p, task["group"])
    turns = {ref: (name, text) for ref, name, text in task["data"]["turns"]}
    values = p.model_dump()
    updated = 0
    for change in result["changes"]:
        key, value, refs = change["field"], change["value"], change["refs"]
        if (
            key not in allowed
            or not refs
            or not set(refs) <= turns.keys()
            or change["confidence"] < 0.86
        ):
            continue
        evidence = [turns[ref] for ref in refs]
        if (
            task["group"]
            and len(
                {
                    speaker.get("user_id")
                    for speaker, _ in evidence
                    if speaker.get("user_id")
                }
            )
            < 2
        ):
            continue
        existing = values[key]
        if isinstance(existing, list):
            if (
                not isinstance(value, list)
                or not value
                or any(not x or SENSITIVE.search(x) for x in value)
            ):
                continue
            if (
                change["operation"] == "replace"
                and change["confidence"] >= 0.95
                and any(CORRECTION.search(text) for _, text in evidence)
            ):
                next_value = list(dict.fromkeys(value))[:48]
            else:
                next_value = list(dict.fromkeys([*existing, *value]))[:48]
        else:
            if not isinstance(value, str) or not value or SENSITIVE.search(value):
                continue
            if (
                existing
                and normalize(existing) != normalize(value)
                and change["confidence"] < 0.94
            ):
                continue
            if (
                existing
                and key not in p.model_updated
                and not any(CORRECTION.search(text) for _, text in evidence)
            ):
                continue
            next_value = value[:120] if key == "language" else value[:600]
        if next_value == existing:
            continue
        values[key] = next_value
        values["model_updated"][key] = now
        updated += 1
    if updated:
        verified = Profile.model_validate(values)
        c.execute(
            "UPDATE contact SET profile=? WHERE world_id=? AND id=? AND revision=?",
            (pack(verified.model_dump()), s.world, task["id"], task["revision"]),
        )
        people.invalidate(c, s.world, task["id"], now)
        audit(c, s.world, "system", "profile.learned", task["id"], fields=updated)
    return updated
