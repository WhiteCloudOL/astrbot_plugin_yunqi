"""City-level public coordinates used by the optional weather service."""

from __future__ import annotations

import json
from functools import lru_cache

from .. import RESOURCES


@lru_cache(maxsize=1)
def cities() -> dict[str, dict]:
    """Load the bundled city list once for settings, the dashboard and weather.

    Returns:
        Shared read-only catalog keyed by a six-digit selection code. Coordinates
        represent a city center and never come from an account or a conversation.
    """
    return json.loads((RESOURCES / "cities.json").read_text(encoding="utf-8"))
