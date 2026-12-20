"""Bounded model attempts and a single explicit alternative per task."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from astrbot.api import logger

from ..domain.core import Row
from .clean_output import ModelFailure


@dataclass(frozen=True, slots=True)
class ResolvedPolicy:
    """Effective request limits after independent inheritance of both fields."""

    attempts: int = 3
    fallback: str = ""


async def execute[T](
    slot: str,
    attempts: int,
    primary: str,
    fallback: str,
    operation: Callable[[str], Awaitable[T]],
    *,
    report: Row | None = None,
) -> T:
    """Try each configured model once per attempt without replaying side effects.

    Args:
        slot: Internal task name for diagnostics.
        attempts: Total attempts per candidate, including the initial one.
        primary: Primary model identifier.
        fallback: Optional explicitly selected alternative.
        operation: A single request with fresh authorization and quota checks.
        report: Optional output for the final selection and physical attempt count.

    Returns:
        The first valid model result.

    Raises:
        ModelFailure: No candidate returned a valid result.
        ValueError: Invalid attempt count.
    """
    if type(attempts) is not int or not 1 <= attempts <= 10:
        raise ValueError("Invalid model attempt limit")
    alternative = bool(fallback and fallback != primary)
    total = 0
    for index, name in enumerate((primary, fallback) if alternative else (primary,)):
        for n in range(1, attempts + 1):
            total += 1
            if report is not None:
                report.update(provider=name, attempts=total, fallback=bool(index))
            try:
                return await operation(name)
            except ModelFailure as exc:
                if exc.retryable and n < attempts:
                    # Back off outside the provider semaphore and the database transaction.
                    delay = min(4.0, 0.35 * 2 ** (n - 1))
                    if exc.reason == "http_429":
                        delay = max(delay, 1.0)
                    logger.info(
                        "Yunqi inference retry slot=%s attempt=%s/%s reason=%s alternative=%s",
                        slot,
                        n,
                        attempts,
                        exc.reason,
                        bool(index),
                    )
                    await asyncio.sleep(delay * random.uniform(0.85, 1.15))
                    continue
                if index or not alternative:
                    raise
                logger.warning(
                    "Yunqi switching model slot=%s attempts=%s reason=%s",
                    slot,
                    n,
                    exc.reason,
                )
                break
    raise RuntimeError("Missing model candidate")
