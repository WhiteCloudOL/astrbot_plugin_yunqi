"""Bounded counters for AstrBot log sampling. Never retain event or provider payloads."""

from __future__ import annotations

import time
from collections import OrderedDict

_sampled: OrderedDict[str, tuple[float, int]] = OrderedDict()


def aggregate(key: str, seconds: int = 60) -> int:
    """Report the first event immediately and aggregate repeats on the event loop.

    Args:
        key: A fixed internal operation or reason code, never a session identifier.
        seconds: Minimum spacing between messages for this code.

    Returns:
        Zero while suppressed, otherwise the event count since the previous report.
    """
    now = time.monotonic()
    until, skipped = _sampled.pop(key, (0.0, 0))
    if now < until:
        _sampled[key] = (until, skipped + 1)
        return 0
    _sampled[key] = (now + seconds, 0)
    if len(_sampled) > 256:
        _sampled.popitem(last=False)
    return skipped + 1
