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
    digest,
    normalize,
    pack,
    speaker_identity,
    unpack,
)
from ..domain.evidence import named_inputs
from ..domain.policy import access, contact_row
from ..domain.settings import Profile
from ..storage.database import DB, audit
from . import people
from .air import SENSITIVE
from .learning import Sample, substantive

# Keep whole utterances within the original ten-by-240-character budget.
# Host input at its 1600-character ceiling may already have lost a correction.
_WINDOW = 2400
_CAPTURE_LIMIT = 1600
_WINDOW_SECONDS = 1800
PERSONAL = re.compile(
    r"我(?:最|平时|最近|现在|一直|以前)?(?:喜欢|爱好|擅长|习惯|不喜欢|讨厌|在学|是做|做的是|正在|希望|想要|比较|一般|觉得|是|叫|学|工作|读|上班|在|玩|有|不太)|我(?:不|更)希望|平常我|我的(?:兴趣|爱好|工作|职业|生日|专业)|i (?:like|love|prefer|work|study|usually|enjoy|dislike|am)",
    re.I,
)
SELF_CORRECTION = re.compile(
    r"^(?:我(?:现在|最近|已经|以后)?|现在|最近|以后)(?:改喝|改用|改成|不再|更喜欢)"
)
CORRECTION = re.compile(
    r"现在|已经|其实|改成|改喝|改用|不再|更喜欢|以前|不是|变成|now|actually", re.I
)


def worthwhile(text: str) -> bool:
    """Include short self-reports without promoting a fragment padded by punctuation."""
    text = text.strip()
    return bool(
        (len(text) >= 5 or (len(text) == 4 and text.isalnum()))
        and not SENSITIVE.search(text)
        and (PERSONAL.search(text) or SELF_CORRECTION.match(text))
    )


class ProfileSamples:
    """Bound short-lived evidence per verified member or group, independently of slang learning."""

    def __init__(self):
        self.windows: OrderedDict[tuple, tuple[list[Sample], int]] = OrderedDict()
        self._empty: OrderedDict[tuple, tuple[int, str]] = OrderedDict()

    @staticmethod
    def _key(s: Scope, group: bool) -> tuple:
        return (
            s.world,
            s.epoch,
            s.policy,
            s.audience,
            s.contact if group else s.subject,
            group,
        )

    def unchanged(
        self, s: Scope, group: bool, samples: list[tuple[str, str]], now: int
    ) -> bool:
        """Match only a recent, identical batch with a successful empty result."""
        entry = self._empty.get(self._key(s, group))
        return bool(entry and now < entry[0] and entry[1] == digest(samples))

    def remember(
        self,
        s: Scope,
        group: bool,
        samples: list[tuple[str, str]],
        now: int,
        *,
        empty: bool,
    ) -> None:
        """Keep one digest per contact until new evidence, a settings edit or expiry."""
        key = self._key(s, group)
        self._empty.pop(key, None)
        if empty:
            self._empty[key] = now + 90 * 60, digest(samples)
            if len(self._empty) > 256:
                self._empty.popitem(last=False)

    def expire(self, now: int) -> None:
        """Expire idle source text and duplicate keys even when nobody speaks again."""
        for key, (until, _) in tuple(self._empty.items()):
            if until <= now:
                del self._empty[key]
        for key, (samples, last) in tuple(self.windows.items()):
            samples[:] = [x for x in samples if now - x.at <= _WINDOW_SECONDS]
            if not samples and now - last > _WINDOW_SECONDS:
                del self.windows[key]

    def clear(self, world: str = "") -> None:
        for cache in (self.windows, self._empty):
            for key in tuple(cache):
                if not world or key[0] == world:
                    del cache[key]

    def retract(self, source: str) -> None:
        """Remove a withdrawn line from individual and group windows."""
        self._empty.clear()
        for samples, _ in self.windows.values():
            samples[:] = [item for item in samples if item.fingerprint != source]

    def collect(self, s: Scope, inc: Incoming, *, group: bool = False) -> list[Sample]:
        if (
            inc.command
            or inc.bot
            or len(inc.text) >= _CAPTURE_LIMIT
            or len(inc.text.strip()) < 4
            or SENSITIVE.search(inc.text)
        ):
            return []
        key = self._key(s, group)
        samples, last = self.windows.pop(key, ([], 0))
        samples = [x for x in samples if inc.at - x.at <= _WINDOW_SECONDS]
        sample = Sample(s.subject, inc.fingerprint, inc.at, inc.text.strip())
        if not any(x.contact == sample.contact and x.text == sample.text for x in samples):
            samples.append(sample)
        samples = samples[-10:]
        while sum(len(x.text) for x in samples) > _WINDOW:
            samples.pop(0)
        enough = (
            len(samples) >= 5 and len({item.contact for item in samples}) >= 2
            if group
            else worthwhile(inc.text) or len(samples) >= 4
        )
        interval = 1800 if group else 900
        ready = (
            enough
            and (not last or inc.at - last >= interval)
            and any(substantive(x.text) for x in samples)
            and not self.unchanged(s, group, [(x.contact, x.text) for x in samples], inc.at)
        )
        self.windows[key] = ([] if ready else samples, inc.at if ready else last)
        while len(self.windows) > 256:
            self.windows.popitem(last=False)
        return samples if ready else []


def permitted(c: DB, s: Scope, ident: str, members: tuple[str, ...], now: int):
    try:
        ctx = access(c, s.world, ident, now)
        if (
            ctx.version != s.policy
            or ctx.effects["analysis"]["hard"]
            or ctx.contact["audience_id"] != s.audience
            or ident not in {s.subject, s.contact}
            or (ident == s.subject and any(member != ident for member in members))
        ):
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
    if group and not s.group:
        return None
    clean = []
    remaining = _WINDOW
    for member, text in reversed(samples):
        if len(text) >= _CAPTURE_LIMIT:
            continue
        text = text.strip()
        if (
            not text
            or SENSITIVE.search(text)
            or text.startswith("/")
            or (not group and member != s.subject)
            or (member, text) in clean
        ):
            continue
        if len(text) > remaining or len(clean) == 10:
            break
        clean.append((member, text))
        remaining -= len(text)
    clean.reverse()
    members = tuple(dict.fromkeys(member for member, _ in clean))
    if (
        not any(substantive(text) for _, text in clean)
        or (group and (len(members) < 2 or len(clean) < 3))
        or (not group and len(clean) < 4 and not any(worthwhile(text) for _, text in clean))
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
        [f"m{i + 1}", identities[member], text] for i, (member, text) in enumerate(clean)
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
    if (
        task["id"] != (s.contact if task["group"] else s.subject)
        or task["data"]["kind"] != ("group" if task["group"] else "user")
        or (task["group"] and not s.group)
    ):
        return 0
    ctx = permitted(c, s, task["id"], task["members"], now)
    if not ctx or ctx.contact["revision"] != task["revision"]:
        return 0
    p = Profile.model_validate(unpack(ctx.contact["profile"]))
    if not p.auto_update:
        return 0
    allowed = learned_fields(p, task["group"])
    try:
        rows = named_inputs("contact_profile", task["data"])["turns"]
    except (TypeError, ValueError, KeyError):
        return 0
    # Names can collide, including inside one group. Recheck each cited ID
    # against the original scope instead of treating a nickname as proof.
    accounts = (
        {contact_row(c, s.world, member)["account_id"] for member in task["members"]}
        if task["group"]
        else {ctx.contact["account_id"]}
    )
    turns = {}
    for row in rows:
        sender = row["sender"]
        if (
            isinstance(sender, dict)
            and isinstance(sender.get("user_id"), str)
            and sender["user_id"]
            and sender["user_id"] in accounts
            and sender.get("platform", ctx.contact["platform"]) == ctx.contact["platform"]
            and sender.get("platform_instance", ctx.contact["adapter"])
            == ctx.contact["adapter"]
        ):
            turns[row["ref"]] = (sender["user_id"], row["text"])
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
        if task["group"] and len({speaker for speaker, _ in evidence}) < 2:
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
