"""Ephemeral, bounded coalescing and local prefix observation for opted-in conversations."""

from __future__ import annotations

import asyncio
import secrets
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any

from ..domain.core import Problem, Scope, digest
from ..domain.policy import access
from ..storage.database import Database
from .bindings import binding


@dataclass
class _Batch:
    latest: Scope
    first: float
    last: float
    lines: list[tuple[str, str]] = field(default_factory=list, repr=False)
    complete: asyncio.Event = field(default_factory=asyncio.Event)
    accepted: bool = False


class Turns:
    """Keep transient state only for the active binding and short time windows."""

    def __init__(self):
        self.active = False
        self._key = secrets.token_hex(24)
        self._waiting: dict[str, _Batch] = {}
        self._last: OrderedDict[tuple, tuple[float, tuple[str, ...]]] = OrderedDict()
        self._changes: deque[tuple[float, str, str]] = deque(maxlen=512)

    def clear(self) -> None:
        """Release every waiter without suppressing its original host request."""
        for b in self._waiting.values():
            b.complete.set()
        self._waiting.clear()
        self._last.clear()
        self._changes.clear()
        self._key = secrets.token_hex(24)

    def interrupt(self, umo: str) -> None:
        """Release pending fragments before a command, withdrawal or unrelated turn."""
        if batch := self._waiting.pop(umo, None):
            batch.complete.set()

    async def join(
        self, db: Database, s: Scope, message_id: str, text: str
    ) -> tuple[tuple[str, str], ...] | None:
        """Keep source keys with earlier lines. Return None only for superseded turns."""
        now = time.monotonic()
        batch = self._waiting.get(s.umo)
        if batch is not None:
            prior = batch.latest
            if (
                (prior.world, prior.epoch, prior.subject, prior.policy)
                != (s.world, s.epoch, s.subject, s.policy)
                or s.generation != prior.generation + 1
                or now >= min(batch.last + 0.65, batch.first + 1.5)
                or len(batch.lines) >= 6
                or any(key == message_id for key, _ in batch.lines)
            ):
                self.interrupt(s.umo)
                batch = None
        if batch is None:
            if len(self._waiting) >= 128:
                return ()
            batch = _Batch(s, now, now)
            self._waiting[s.umo] = batch
        batch.latest = s
        batch.last = now
        batch.lines.append((message_id, text))

        def valid(c):
            try:
                binding(c, s.world, s.epoch)
                ctx = access(c, s.world, s.subject, int(time.time()))
            except Problem:
                return False
            return (
                ctx.version == s.policy
                and ctx.contact["generation"] == s.generation
                and ctx.contact["person_id"] == s.person
                and "merge" in ctx.config.features
                and all(ctx.allows(k) for k in ("merge", "record", "reference", "reply"))
            )

        try:
            while not batch.complete.is_set():
                delay = min(batch.last + 0.65, batch.first + 1.5) - time.monotonic()
                if delay <= 0:
                    # Only the final host request can commit a merge. Keep it
                    # discoverable until the asynchronous policy check returns.
                    if batch.latest is not s:
                        await batch.complete.wait()
                    else:
                        if len(batch.lines) > 1 and await db.read(valid):
                            batch.accepted = self._waiting.get(s.umo) is batch
                        break
                else:
                    try:
                        await asyncio.wait_for(batch.complete.wait(), delay)
                    except TimeoutError:
                        continue
            if not batch.accepted:
                return ()
            if batch.latest is not s:
                return None
            return tuple(batch.lines[:-1])
        finally:
            if self._waiting.get(s.umo) is batch:
                self.interrupt(s.umo)

    def observe(self, s: Scope, model: str, req: Any) -> None:
        """Compare the first changing request block. Never retain input text, names or tool arguments."""
        now = time.monotonic()
        self.expire(now)
        key = (s.world, s.epoch, s.subject, s.policy, digest(self._key, s.umo, model))
        previous = self._last.pop(key, None)
        tools = [
            getattr(t, "name", "") for t in (getattr(req.func_tool, "tools", None) or [])
        ]
        history = req.contexts or []
        raw = [
            req.system_prompt or "",
            tools,
            history,
            [
                req.prompt or "",
                [getattr(p, "text", "") for p in req.extra_user_content_parts or []],
            ],
        ]
        # Provider history may embed several MiB of base64 in nested content
        # parts. Bound the walk before formatting any container on the chat loop.
        remaining = 64000

        def fits(value: Any, depth: int = 0) -> bool:
            nonlocal remaining
            remaining -= len(value) if isinstance(value, str) else 1
            if remaining < 0 or depth > 16:
                return False
            if isinstance(value, dict):
                return all(
                    fits(k, depth + 1) and fits(v, depth + 1) for k, v in value.items()
                )
            if isinstance(value, (list, tuple)):
                return all(fits(v, depth + 1) for v in value)
            return value is None or isinstance(value, (str, int, float, bool))

        if not fits(raw):
            return
        total = 0
        blocks = []
        for value in raw:
            preview = str(value)
            total += len(preview)
            if total > 64000:
                return
            blocks.append(digest(self._key, preview))
        self._last[key] = (now, tuple(blocks))
        if len(self._last) > 256:
            self._last.popitem(last=False)
        if previous:
            changed = next(
                (
                    name
                    for name, x, y in zip(
                        ("system", "tools", "history", "turn"),
                        previous[1],
                        blocks,
                        strict=True,
                    )
                    if x != y
                ),
                "same",
            )
            self._changes.append((now, s.world, changed))

    def expire(self, now: float) -> None:
        """Discard stale request digests even in idle conversations.

        Args:
            now: Current time from the monotonic clock.
        """
        cutoff = now - 900
        while self._last and next(iter(self._last.values()))[0] < cutoff:
            self._last.popitem(last=False)
        while self._changes and self._changes[0][0] < cutoff:
            self._changes.popleft()

    def counters(self, w: str) -> dict[str, int]:
        """Return anonymous counts over the last fifteen minutes, restricted to one world."""
        self.expire(time.monotonic())
        return dict(Counter(k for _, world, k in self._changes if world == w))
