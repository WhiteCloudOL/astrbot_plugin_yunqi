"""Stable installation, adapter and conversation addresses, independent of personas."""

from __future__ import annotations

from ..storage.database import DB, need, rows
from .core import Row, digest


def platform_key(adapter: str) -> str:
    """Use the exact adapter instance ID, including before the first login."""
    return "platform:" + digest(adapter)


def session_key(
    platform: str, adapter: str, bot_account: str, umo: str, member: str = ""
) -> str:
    """Keep logins separate even if an adapter is reused by another bot."""
    return "session:" + digest(platform, adapter, bot_account, umo, member)


def row_keys(t: Row) -> list[str]:
    """Return the inheritance path of a resolved contact, broadest first."""
    keys = ["global"]
    if not t.get("adapter") or t.get("platform") in ("webchat", "astrbot.persona"):
        return keys
    keys.append(platform_key(t["adapter"]))
    if not all(t.get(k) for k in ("platform", "bot_account", "umo")):
        return keys
    address = t["platform"], t["adapter"], t["bot_account"], t["umo"]
    keys.append(session_key(*address))
    if t["kind"] == "group" and t.get("person_id") and t.get("account_id"):
        keys.append(session_key(*address, t["account_id"]))
    return keys


def contact_route(c: DB, w: str, contact: str) -> Row:
    """Select a visible contact's route without broadening a lost member ID to the group."""
    return need(
        c,
        """SELECT d.platform,d.adapter,d.bot_account,d.umo,a.kind,t.person_id,p.account_id,t.audience_id
           FROM contact t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
           JOIN audience_endpoint d USING(world_id,audience_id)
           LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
           WHERE t.world_id=? AND t.id=? AND t.hidden=0
             AND d.platform NOT IN ('webchat','astrbot.persona')
             AND (a.kind!='group' OR t.person_id IS NULL OR coalesce(p.account_id,'')!='')""",
        (w, contact),
    )


def contact_keys(c: DB, w: str, contact: str) -> list[str]:
    """Resolve the real route, including the parent conversation for a group member."""
    return row_keys(contact_route(c, w, contact))


def migration_routes(c: DB) -> list[Row]:
    """Order verified destinations by opt-in and recent use, never by directory sync."""
    return rows(
        c,
        """WITH destinations(world_id,adapter,enabled,last_use) AS (
             SELECT world_id,adapter,1,0 FROM platform_enabled
             UNION ALL
             SELECT world_id,bound_adapter,0,0 FROM instance_binding
             WHERE bound_adapter<>'' AND platform NOT IN ('webchat','astrbot.persona')
             UNION ALL
             SELECT d.world_id,d.adapter,0,max(t.last_in,t.last_out)
             FROM audience_endpoint d JOIN contact t USING(world_id,audience_id)
             WHERE d.platform NOT IN ('webchat','astrbot.persona') AND d.bot_account<>''
               AND ((t.generation>0 AND t.last_in>0) OR t.last_out>0)
        ) SELECT s.world_id,s.adapter,max(s.enabled) AS enabled,max(s.last_use) AS last_use
          FROM destinations s JOIN instance_binding b USING(world_id)
          WHERE b.state!='retired' AND b.persona_name!='_chatui_default_' AND s.adapter<>''
          GROUP BY s.world_id,s.adapter
          ORDER BY enabled DESC,last_use DESC,s.world_id,s.adapter""",
    )
