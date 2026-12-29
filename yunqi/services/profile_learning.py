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
from .air import SENSITIVE
from .bindings import binding
from .learning import Sample, substantive

# Keep whole utterances within the original ten-by-240-character budget.
# Host input at its 1600-character ceiling may already have lost a correction.
_WINDOW = 2400
_CAPTURE_LIMIT = 1600
_WINDOW_SECONDS = 1800
PERSONAL = re.compile(
    r"我(?:平时|最近|现在|一直|以前)?(?:也|更|最)?"
    r"(?:喜欢|爱好|擅长|习惯|不喜欢|讨厌|在学|是做|做的是|正在|希望|想要|比较|一般|觉得|是|叫|学|工作|读|上班|在|玩|有|不太)"
    r"|我不希望|平常我|我的(?:兴趣|爱好|工作|职业|生日|专业)"
    r"|\bi (?:like|love|prefer|work|study|usually|enjoy|dislike|am)\b",
    re.I,
)
SELF_CORRECTION = re.compile(
    r"^(?:我(?:现在|最近|已经|以后)?|现在|最近|以后)(?:改喝|改用|改成|不再|更喜欢)"
)
_NON_REPORT = re.compile(
    r"[?？吗]|(?:什么|哪[个里种]|怎么[样办]?|谁|多少|啥)[呀呢啊]?$|"
    r"我(?:是不是|有没有|在想|有一?个问题|有事想问)|猜猜|[他她]说|你说我|你觉得我|听说|据说|"
    r"如果|假设|假如|要是|例如|比如|[“「『]|"
    r"\b(?:if|whether|suppose|imagine|do i|said|told me)\b",
    re.I,
)
CORRECTION = re.compile(
    r"更正|说错了|改成|改喝|改用|改为|换成|不再|变成|不是.{1,32}而是|以前.{1,64}现在"
    r"|\b(?:no longer|instead of|switched (?:from|to)|changed (?:from|to)|correction)\b",
    re.I,
)
RETIRED = re.compile(
    r"(?:^|[，,。！？!?;；\n])\s*(?:其实|不过|但是|但)?"
    r"(?:我(?:(?:以前|原来|之前)(?:喜欢|爱|经常|常)[^，,。！？!?;；\n]{1,48}[，,]\s*(?:但我?)?)?"
    r"(?:现在|最近|已经|以后|从今天起){0,2}|i\s+)"
    r"(?:(?:不再(?:喜欢|爱|玩|用|喝|吃|练|学)|不喜欢|不爱|放弃|戒掉|no longer (?:like|love|enjoy)\b)"
    r"((?:(?!但是|不过|依旧|依然|仍然|而是|还是)[^，。！？,;；.!?\n]){1,120})"
    r"|(?:以前|之前|原来|从|(?:changed|switched) from\b)([^，。！？,;；.!?\n]{1,120}?)"
    r"(?:[，,]?\s*(?:现在)?(?:改成|改为|换成|改喝|改用)|\bto\b))",
    re.I,
)


def worthwhile(text: str) -> bool:
    """Spend an immediate sample only on a statement, retaining questions as context."""
    text = text.strip()
    if len(text) < 4 or (len(text) == 4 and not text.isalnum()) or SENSITIVE.search(text):
        return False
    return any(
        (PERSONAL.search(part) or SELF_CORRECTION.match(part))
        and not _NON_REPORT.search(part)
        for part in map(str.strip, re.split(r"[，,。！!；;\n]|(?<=[?？])", text))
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
        binding(c, s.world, s.epoch)
        ctx = access(c, s.world, ident, now)
        if (
            ctx.version != s.policy
            or not ctx.contact["platform_enabled"]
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
    """Reserve a bounded interval and snapshot only the profile being learned."""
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
        # Relationship evidence from the same turn also bumps contact.revision.
        # Only edits to the profile itself or policy should cancel extraction.
        "profile": ctx.contact["profile"],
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
    if not ctx or ctx.contact["profile"] != task["profile"]:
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
            retained = existing
            if key in {"interest", "likes"} and not task["group"]:
                # Replacing one preference is not evidence against every other
                # tag. A disliked tutorial does not retire the hobby itself.
                retired = {
                    normalize(term).removesuffix("了")
                    for _, text in evidence
                    for match in RETIRED.finditer(text)
                    if not _NON_REPORT.search(text[match.start() : match.end() + 1])
                    for term in re.split(
                        r"[、]|以及|\s+and\s+", match[1] or match[2], flags=re.I
                    )
                }
                if retired:
                    retired.update(
                        {
                            re.sub(
                                r"^(?:喜欢|喜爱|爱好)?(?:喝|吃|玩|用)?(?=.{2})", "", term
                            )
                            for term in retired
                        }
                    )
                    value = [item for item in value if normalize(item) not in retired]
                    if change["operation"] == "replace" and change["confidence"] >= 0.95:
                        retained = [
                            item for item in existing if normalize(item) not in retired
                        ]
            next_value = list(dict.fromkeys([*retained, *value]))[:48]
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
                and (
                    change["operation"] != "replace"
                    or not any(CORRECTION.search(text) for _, text in evidence)
                )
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
        # These are descriptive fields only. Revoking the world's policy here
        # would discard live chats and reschedule unrelated pending messages.
        if not c.execute(
            """UPDATE contact SET profile=?,revision=revision+1
            WHERE world_id=? AND id=? AND profile=?""",
            (pack(verified.model_dump()), s.world, task["id"], task["profile"]),
        ).rowcount:
            return 0
        audit(c, s.world, "system", "profile.learned", task["id"], fields=updated)
    return updated
