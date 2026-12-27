"""Summarize host routing prerequisites without accessing anyone's conversation history."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from .. import PLUGIN
from ..domain.core import Row, Target, digest
from ..host import plugin_allowed
from ..storage.database import rows

if TYPE_CHECKING:
    from ..runtime import Runtime


async def recheck(rt: Runtime) -> Row:
    """Recheck active, supported platform sessions using metadata alone.

    Args:
        rt: Active plugin instance.

    Returns:
        Count of recognized roles and whether metadata verification timed out.
    """
    await rt.refresh_routes(force=True)
    known = rt.identity
    await rt.sync_sessions()
    verified = set()
    incomplete = False
    if not rt.enabled or not known.inventoried:
        return {"matches": 0, "incomplete": True}
    recent = await rt.db.read(
        lambda c: rows(
            c,
            """
        SELECT b.*,r.umo,a.group_id FROM route r
        JOIN enabled_audience b ON b.world_id=r.world_id AND b.epoch=r.epoch AND b.audience_id=r.audience_id
        JOIN audience a ON a.world_id=r.world_id AND a.id=r.audience_id
        JOIN contact p ON p.world_id=r.world_id AND p.audience_id=r.audience_id
        WHERE b.state='active' AND p.hidden=0 AND b.host_key=? AND b.platform!='webchat'
        AND (a.kind='private' OR p.person_id IS NULL)
        ORDER BY r.seen_at DESC LIMIT 12""",
            (known.source,),
        )
    )
    try:
        async with asyncio.timeout(4):
            for item in recent:
                expected = Target.from_row(item)
                if not known.current(expected):
                    continue
                target = await known.selected(
                    expected.adapter,
                    expected.bot_account,
                    item["umo"],
                    item["group_id"] or "",
                )
                if target == expected:
                    verified.add(target)
    except (TimeoutError, AttributeError, KeyError, TypeError):
        incomplete = True
    return {"matches": len(verified), "incomplete": incomplete}


def status(rt: Runtime) -> Row:
    """Explain why registered platform instances may not yet have a confirmed persona.

    Args:
        rt: Current activation with the latest verified account and persona inventory.

    Returns:
        Sanitized reachability hints for the administrator. A profile's allowlist never
        proves that an arbitrary session uses it.
    """
    context = rt.context
    manager = getattr(context, "astrbot_config_mgr", None)
    profiles = {"default": context.get_config()}
    names = {"default": "默认配置"}
    configured = getattr(manager, "confs", None)
    if isinstance(configured, dict) and configured:
        profiles.update(configured)
        try:
            for meta in manager.get_conf_list():
                if meta["id"] != "default":
                    names[meta["id"]] = str(meta["name"] or "独立配置")[:80]
        except (AttributeError, KeyError, TypeError):
            pass
    summary = []
    for key, profile in profiles.items():
        denied = PLUGIN in (profile.get("disabled_plugins") or ())
        settings = profile.get("platform_settings") or {}
        summary.append(
            {
                "name": names.get(key, "独立配置"),
                "allowed": plugin_allowed(profile),
                "excluded": denied,
                "restricted": bool(
                    settings.get("enable_id_white_list") and settings.get("id_whitelist")
                ),
            }
        )
    known = rt.identity
    seen = {target.adapter for target in known.targets().values()}
    adapters = []
    for instance in getattr(
        getattr(context, "platform_manager", None), "platform_insts", ()
    ):
        try:
            meta = instance.meta()
            if meta.name == "webchat":
                continue
            key = str(meta.id)
            pair = known.accounts.get(key)
            adapters.append(
                {
                    "name": str(meta.name)[:80],
                    "label": key[:80],
                    "account": bool(pair and pair[0] is instance and pair[1]),
                    "verified": key in seen,
                    "avatar_key": rt.directory.avatar_key(key, pair[1])
                    if pair and pair[0] is instance and meta.name == "aiocqhttp"
                    else "",
                    "last": rt.discovery.get(key, ""),
                }
            )
        except (AttributeError, TypeError, ValueError):
            continue
    people = [p for p in known.personas.values() if not p.key.startswith("reserved:")]
    return {
        "loaded": known.inventoried,
        "personas": len(people),
        "ambiguous": sum(not p.reliable for p in people),
        "platforms": adapters,
        "profiles": summary,
    }


def present(rt: Runtime, result: Row) -> None:
    """Mark current platforms and the default persona without exposing raw bot IDs.

    Args:
        rt: Current runtime and verified active logins.
        result: Dashboard bootstrap data, updated in place.
    """
    cfg = rt.context.get_config()
    runner = cfg.get("agent", {})
    default = runner.get("config", {})
    if runner.get("runtime", "astrbot") == "astrbot":
        default = default.get("persona", {})
    preferred = default.get("persona_id") or "default"
    for role in result["worlds"]:
        role["preferred"] = role["persona_name"] == preferred and not role["group_key"]
        role["avatar_key"] = ""
        for channel in role["channels"]:
            adapter = channel["adapter"]
            login = rt.identity.accounts.get(adapter)
            active = bool(
                login
                and login[0].meta().name == channel["platform"]
                and channel.get("login_key") == digest(adapter, login[1])
            )
            channel.pop("login_key", None)
            channel["online"] = active
            key = (
                rt.directory.avatar_key(adapter, login[1])
                if active and login and channel["platform"] == "aiocqhttp"
                else ""
            )
            channel["avatar_key"] = key
            if key and not role["avatar_key"]:
                role["avatar_key"] = key
    result["worlds"].sort(
        key=lambda r: (r["state"] != "active", -r["recent"], not r["preferred"])
    )
