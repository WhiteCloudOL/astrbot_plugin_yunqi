"""Shared values. No host objects or database handles cross the service boundary."""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

type Row = dict[str, Any]
FOREVER = 253402214400


SPEAKER_GUIDANCE = (
    "同一平台实例按 user_id 认人，不同 ID 即使同名也分开。self 和 assistant 指角色，"
    "每句的“我”指该句发言者。昵称只供辨认，不说账号。"
)
IDENTITY_GUIDANCE = SPEAKER_GUIDANCE + (
    "群里按 sender、引用和点名分清对象。address 为 peer、peer_answer 或 peer_followup 时是群友之间的交流，"
    "public 面向全群。同一人连说的“你”通常沿用前一个对象，角色刚插过话不代表别人转向了你。"
)


def speaker_identity(user_id: str | None, nickname: str | None) -> Row:
    """Represent a platform sender for a model without treating a name as a key."""
    user = str(user_id or "").strip()
    name = str(nickname or "").strip()[:100]
    result: Row = {}
    if (
        user
        and len(user) <= 256
        and user.casefold()
        not in (
            "none",
            "null",
            "unknown",
            "unknown_selfid",
            "0",
        )
    ):
        result["user_id"] = user
    if name:
        result["nickname"] = name
    if "user_id" not in result:
        result["identity_source"] = "nickname_only" if name else "unknown"
    return result


class Problem(Exception):
    """A client-safe error. Do not pass provider messages or database details."""

    def __init__(self, message: str, code: int = 400):
        self.message = message
        self.code = code
        super().__init__(message)


class Conflict(Problem):
    """An optimistic update lost a race."""

    def __init__(self, message: str = "内容已有变化。请刷新对照最新版本，当前草稿会保留。"):
        super().__init__(message, 409)


def uid() -> str:
    """Allocate a portable business identifier, independent of database row numbers."""
    return uuid4().hex


def pack(value: Any) -> str:
    """Serialize structured data in a stable order, without templates or evaluation."""
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
    )


def unpack(value: str | None) -> Row:
    """Decode an object stored by the repository."""
    return json.loads(value or "{}")


def digest(*parts: Any) -> str:
    """Derive an opaque lookup key from an unambiguous tuple."""
    return hashlib.sha256(pack(parts).encode()).hexdigest()


def normalize(text: str) -> str:
    """Normalize lookup keys without changing stored display strings."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def mentions_topic(vocabulary: str, topic: str) -> bool:
    """Match a topic without treating an ASCII fragment as a shared interest.

    Args:
        vocabulary: Normalized conversation text or event subjects.
        topic: One configured term or activity name.

    Returns:
        Whether the term occurs, including next to Chinese punctuation or words.
    """
    key = normalize(topic)
    if not key or key not in vocabulary:
        return False
    if key.isascii() and any(ch.isalnum() for ch in key):
        return bool(
            re.search(r"(?<![a-z0-9_])" + re.escape(key) + r"(?![a-z0-9_])", vocabulary)
        )
    return True


def phrase_key(audience: str, kind: str, term: str, meaning: str) -> str:
    """Identify a phrase sense consistently across upgrades, transfers and reviews.

    Args:
        audience: Destination conversation.
        kind: Expression or jargon.
        term: Cue or term being defined.
        meaning: The distinct sense or style associated with the cue.

    Returns:
        A conversation-scoped key insensitive to spacing and punctuation.
    """
    return digest(
        audience,
        kind,
        *(re.sub(r"[\s，。；,.;！!？?]", "", normalize(v)) for v in (term, meaning)),
    )


def zone(name: str) -> ZoneInfo:
    """Resolve a named time zone, refusing an ambiguous fallback."""
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError, TypeError):
        raise Problem("时区无效，请使用 Asia/Shanghai 等 IANA 名称。") from None


def day_bounds(now: int, tz: str) -> tuple[int, int]:
    """Return local midnight boundaries, including short and long days."""
    start = datetime.fromtimestamp(now, zone(tz)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return int(start.timestamp()), int((start + timedelta(days=1)).timestamp())


def clock() -> int:
    """Return current UTC epoch seconds."""
    return int(time.time())


@dataclass(frozen=True, slots=True)
class Target:
    """Observed bot login and effective host persona, never supplied by a Web form."""

    host_key: str
    platform: str
    adapter: str
    bot_account: str
    persona_key: str
    persona_name: str

    @property
    def identity(self) -> tuple[str, ...]:
        """Return stable routing coordinates excluding the display name."""
        return (
            self.host_key,
            self.platform,
            self.adapter,
            self.bot_account,
            self.persona_key,
        )

    @property
    def key(self) -> str:
        """Expose a revocable selection id to the dashboard."""
        return digest(*self.identity, self.persona_name)

    @classmethod
    def from_row(cls, row: Row) -> Target:
        """Read the identity fields of a binding projection."""
        return cls(*(row[field] for field in cls.__dataclass_fields__))


@dataclass(frozen=True, slots=True)
class Scope:
    """A verified contact in one conversation and binding epoch."""

    world: str
    epoch: int
    audience: str
    contact: str
    member: str
    person: str
    group: str
    umo: str
    generation: int
    policy: int
    at: int
    previous: int = 0

    @property
    def subject(self) -> str:
        """Return the speaking member or the owner of a private conversation."""
        return self.member or self.contact


@dataclass(frozen=True, slots=True)
class Incoming:
    """Short-lived, bounded snapshot captured while the host is dispatching."""

    target: Target
    umo: str
    user: str
    name: str
    group: str
    group_name: str
    fingerprint: str
    at: int
    text: str = ""
    wake: bool = True
    reply_to: str = ""
    mentions: tuple[str, ...] = ()
    quoted: bool = False
    command: bool = False
    bot: bool = False
    addressable: bool = True
    reply_key: str = ""
    host_admin: bool | None = None
    native_reply: bool = False
