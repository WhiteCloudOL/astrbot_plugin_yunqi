"""Shared cancellation handling for database and media operations."""

import asyncio
from collections.abc import Awaitable


async def settle_io[T](operation: Awaitable[T]) -> T:
    """Keep the caller's locks until a started file operation or commit settles.

    Args:
        operation: Work whose effects must be known before releasing a lock.

    Returns:
        The completed operation's result.

    Raises:
        asyncio.CancelledError: After the underlying work has stopped.
    """
    pending = asyncio.ensure_future(operation)
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        # A second cancellation must not detach a still-running executor thread.
        drain = asyncio.gather(pending, return_exceptions=True)
        while not drain.done():
            try:
                await asyncio.shield(drain)
            except asyncio.CancelledError:
                continue
        raise
