"""Session rules shared by host hooks, diagnostics and optional integrations."""

from typing import Any

from .. import PLUGIN


def supported_event(event: Any) -> bool:
    """Check the adapter type before reading or mutating any event state.

    Args:
        event: Incoming native AstrBot event.

    Returns:
        Whether the event may enter Yunqi's handlers and output hooks.
    """
    return event.get_platform_name() != "webchat"


def provider_trigger(cfg: Any) -> str:
    """Return the extra provider prefix after AstrBot consumes host prefixes.

    Args:
        cfg: Effective host configuration for this conversation.

    Returns:
        The remaining prefix, or an empty string for unrestricted activation.
    """
    trigger = cfg.get("provider_settings", {}).get("wake_prefix") or ""
    for prefix in cfg.get("wake_prefix") or ():
        trigger = trigger.removeprefix(prefix)
    return trigger


def plugin_allowed(cfg: Any, name: str = PLUGIN) -> bool:
    """Match the host's waking stage and event handler registry.

    Args:
        cfg: Effective session configuration or an individual dashboard profile.
        name: Registered name of a non-reserved plugin.

    Returns:
        Whether the plugin is in scope before per-session access checks.
    """
    enabled = cfg.get("plugin_set", ["*"])
    disabled = cfg.get("disabled_plugins") or ()
    if not isinstance(enabled, list) or name in disabled:
        return False
    # Only the disabled-plugin branch expands a wildcard embedded in a list.
    return name in enabled or enabled == ["*"] or (bool(disabled) and "*" in enabled)
