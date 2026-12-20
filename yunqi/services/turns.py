"""Ephemeral, bounded coalescing and local prefix observation for opted-in conversations."""

from __future__ import annotations

import asyncio
import secrets
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any

from ..domain.core import Scope, digest
from ..domain.policy import access
from ..storage.database import Database


@dataclass
class _Batch:
    first: float
    last: float
    lines: list[tuple[str, str]] = field(default_factory=list)
    complete: asyncio.Event = field(default_factory=asyncio.Event)
    accepted: bool = False


class Turns:
    """Keep transient state only for the active binding and short time windows."""

    def __init__(self):
        self.active = False
        self._key = secrets.token_hex(24)
        self._waiting: dict[tuple, _Batch] = {}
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

    async def join(
        self, db: Database, s: Scope, message_id: str, text: str
    ) -> tuple[str, ...] | None:
        """Return earlier lines to the last fragment, or None only to superseded fragments."""
        key = (s.world, s.epoch, s.umo, s.subject, s.policy)
        now = time.monotonic()
        batch = self._waiting.get(key)
        if batch is None:
            if len(self._waiting) >= 128:
                return ()
            batch = _Batch(now, now)
            self._waiting[key] = batch
        if len(batch.lines) >= 6 or now - batch.first >= 1.5 or batch.complete.is_set():
            return ()
        batch.last = now
        batch.lines.append((message_id, text))
        try:
            while not batch.complete.is_set():
                delay = min(batch.last + 0.65, batch.first + 1.5) - time.monotonic()
                if delay <= 0:
                    if self._waiting.get(key) is batch:
                        self._waiting.pop(key)
                        if len(batch.lines) > 1:

                            def valid(c):
                                ctx = access(c, s.world, s.subject, int(time.time()))
                                return (
                                    ctx.version == s.policy
                                    and "merge" in ctx.config.features
                                    and all(
                                        ctx.allows(k)
                                        for k in ("merge", "record", "reference", "reply")
                                    )
                                )

                            batch.accepted = await db.read(valid)
                        batch.complete.set()
                    else:
                        await batch.complete.wait()
                else:
                    try:
                        await asyncio.wait_for(batch.complete.wait(), delay)
                    except TimeoutError:
                        continue
            if not batch.accepted:
                return ()
            if batch.lines[-1][0] != message_id:
                return None
            return tuple(line for _, line in batch.lines[:-1])
        finally:
            if not batch.complete.is_set():
                if self._waiting.get(key) is batch:
                    self._waiting.pop(key)
                batch.complete.set()

    def observe(self, s: Scope, model: str, req: Any) -> None:
        """Compare the first changing request block. Never retain input text, names or tool arguments."""
        now = time.monotonic()
        key = (s.world, s.epoch, s.subject, s.policy, digest(self._key, s.umo, model))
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
        total = 0
        blocks = []
        for value in raw:
            preview = str(value)
            total += len(preview)
            if total > 64000:
                return
            blocks.append(digest(self._key, preview))
        while self._last and next(iter(self._last.values()))[0] < now - 900:
            self._last.popitem(last=False)
        previous = self._last.pop(key, None)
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

    def counters(self, w: str) -> dict[str, int]:
        """Return anonymous counts over the last fifteen minutes, restricted to one world."""
        cutoff = time.monotonic() - 900
        while self._changes and self._changes[0][0] < cutoff:
            self._changes.popleft()
        return dict(Counter(k for _, world, k in self._changes if world == w))
