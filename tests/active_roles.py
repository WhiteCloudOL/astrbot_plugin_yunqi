"""Explicit adapter opt-in for existing conversational test fixtures."""

from yunqi.domain.core import Target
from yunqi.services import bindings
from yunqi.storage.database import DB


def enable(c: DB, world: str, *adapters: str) -> None:
    """Enable only the listed synthetic instances without running the background scheduler."""
    # Migration fixtures create old databases with today's event builders.
    # A connection-local grant leaves the historical schema unchanged on disk.
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='policy_layer'").fetchone():
        c.execute(
            "CREATE TEMP TABLE IF NOT EXISTS policy_layer(scope TEXT,revision INTEGER,patch TEXT)"
        )
        c.execute(
            "CREATE TEMP TABLE IF NOT EXISTS model_choice(scope TEXT,revision INTEGER,config TEXT)"
        )
        c.execute("""CREATE TEMP VIEW IF NOT EXISTS primary_access AS
                    SELECT x.*,50 AS starting_intimacy,1 AS proactive FROM main.primary_access x""")
    if not c.execute(
        "SELECT 1 FROM sqlite_master WHERE name='platform_enabled'"
    ).fetchone():
        c.execute(
            "CREATE TEMP TABLE IF NOT EXISTS platform_enabled(world_id TEXT, adapter TEXT)"
        )
    else:
        c.execute("INSERT OR IGNORE INTO platform_scope VALUES(?,1)", (world,))
    c.executemany(
        "INSERT INTO platform_enabled(world_id,adapter) VALUES(?,?)",
        ((world, adapter) for adapter in adapters),
    )


def create_active(c: DB, target: Target, group: str, tz: str, now: int) -> str:
    """Create a role opted into the fixture's known instance."""
    world = bindings.create(c, target, group, tz, now)
    enable(
        c, world, "test-login" if target.platform == bindings.PERSONA else target.adapter
    )
    return world
