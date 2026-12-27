"""Sparse interaction preferences shared by all roles on a route."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy

from ..storage.database import DB, rows, value
from .core import Row, pack, unpack
from .scopes import migration_routes, platform_key, session_key
from .settings import RoleDefaults, WorldConfig

DEFAULT_FEATURES = tuple(RoleDefaults().features)
FIELDS = {
    *RoleDefaults.model_fields,
    "denied",
    "bots",
    "one_hop",
    "book_tokens",
    "chat_life_context",
    "chat_preference_context",
    "persona_hint",
}
SEPARATE = FIELDS | {
    "delivery_override",
    "creative_overrides",
    "models",
    "model_policy",
    "prices",
}


def profile(cfg: WorldConfig) -> Row:
    """Persist only identity, role content and the selected persona-specific publisher."""
    result = cfg.model_dump(exclude=SEPARATE)
    if cfg.creative.space_account:
        result["creative"] = {"space_account": cfg.creative.space_account}
    return result


def shared(cfg: WorldConfig) -> Row:
    """Separate general interaction settings from role-specific reference assets."""
    data = cfg.model_dump(include=FIELDS)
    data["creative"].pop("space_account", None)
    return data


def diff(parent: Row, current: Row, *, name: str = "") -> Row:
    """Keep changed leaves only, including independent feature membership and false values."""
    patch = {}
    for key, item in current.items():
        base = parent.get(key)
        if item == base:
            continue
        if key == "features" and isinstance(base, list):
            part = {k: k in item for k in sorted(set(base) ^ set(item))}
            if part:
                patch[key] = part
        elif key != "custom" and isinstance(base, dict) and isinstance(item, dict):
            part = diff(base, item, name=key)
            if part:
                patch[key] = part
        else:
            patch[key] = item
    # A split window can collapse to an invalid zero-length interval after an upstream edit.
    if {"space_start", "space_end"} & patch.keys():
        for key in ("space_start", "space_end"):
            if key in current:
                patch[key] = current[key]
    if name in ("contacts", "per_kind"):
        for key in parent.keys() - current.keys():
            patch[key] = None
    return patch


def changed_leaves(
    parent: Row,
    current: Row,
    updated: Row,
    previous: Row,
    *,
    inherit: list[str] | None = None,
) -> Row:
    """Preserve explicit equal-valued overrides on unrelated writes.

    Args:
        parent: Effective values directly above this scope.
        current: Resolved editor snapshot.
        updated: Validated edit, with untouched leaves unchanged.
        previous: Original sparse layer, including false and deletion markers.
        inherit: Dotted paths explicitly reset by the editor, even when values coincide.

    Returns:
        Differences from the parent plus untouched explicit preferences.
    """
    if inherit:
        previous = deepcopy(previous)
        clear = set(inherit)
        if clear & {"creative.space_start", "creative.space_end"}:
            clear.update(("creative.space_start", "creative.space_end"))
        for path in clear:
            steps = path.split(".")
            branch = previous
            parents = []
            for key in steps[:-1]:
                if not isinstance(branch.get(key), dict):
                    break
                parents.append((branch, key))
                branch = branch[key]
            else:
                branch.pop(steps[-1], None)
                for entry, key in reversed(parents):
                    if entry[key]:
                        break
                    entry.pop(key)
    result = diff(parent, updated)
    for key, prior in previous.items():
        if key not in updated:
            continue
        if key in ("space_start", "space_end") and any(
            current.get(k) != updated.get(k) for k in ("space_start", "space_end")
        ):
            continue
        if current.get(key) == updated[key]:
            result[key] = (
                apply(prior, result[key], sparse=True)
                if isinstance(prior, dict)
                and isinstance(result.get(key), dict)
                and key != "custom"
                else prior
            )
        elif key == "features":
            changed = set(current[key]) ^ set(updated[key])
            for flag, enabled in prior.items():
                if flag not in changed:
                    result.setdefault(key, {})[flag] = enabled
        elif key != "custom" and isinstance(prior, dict) and isinstance(updated[key], dict):
            part = changed_leaves(parent[key], current[key], updated[key], prior)
            # Preserve a deliberate removal from an inherited map.
            for field in prior:
                if field not in current[key] and field not in updated[key]:
                    part[field] = prior[field]
            if key in result:
                part = {**result[key], **part}
            if part:
                result[key] = part
    return result


def apply(base: Row, patch: Row, *, name: str = "", sparse: bool = False) -> Row:
    """Merge a sparse layer without mutating the caller's defaults or cached rows."""
    result = dict(base)
    for key, item in patch.items():
        if not sparse and item is None and name in ("contacts", "per_kind"):
            result.pop(key, None)
        elif (
            key == "features"
            and isinstance(item, dict)
            and isinstance(result.get(key), list)
        ):
            enabled = [k for k in result[key] if item.get(k, True)]
            result[key] = enabled + [k for k, v in item.items() if v and k not in enabled]
        elif (
            key != "custom"
            and isinstance(item, dict)
            and isinstance(result.get(key, {}), dict)
        ):
            result[key] = apply(result.get(key, {}), item, name=key, sparse=sparse)
        else:
            result[key] = item
    return result


def lookup(c: DB, keys: list[str]) -> dict[str, Row]:
    """Load the bounded path in one query, even for a member of a large group."""
    return {
        r["scope"]: {"revision": r["revision"], "patch": unpack(r["patch"])}
        for r in rows(
            c,
            "SELECT scope,revision,patch FROM policy_layer WHERE scope IN ("
            + ",".join("?" for _ in keys)
            + ")",
            keys,
        )
    }


def store(
    c: DB, key: str, patch: Row, adapter: str = "", endpoint: Row | None = None
) -> None:
    """Retain an empty, revisioned row on reset so a stale editor cannot recreate it."""
    t = endpoint or {}
    c.execute(
        """INSERT INTO policy_layer(scope,adapter,platform,bot_account,umo,patch)
             VALUES(?,?,?,?,?,?) ON CONFLICT(scope) DO UPDATE
             SET patch=excluded.patch,revision=revision+1""",
        (
            key,
            adapter,
            t.get("platform", ""),
            t.get("bot_account", ""),
            t.get("umo", ""),
            pack(patch),
        ),
    )


def defaults(c: DB) -> Row:
    """Read the installation values used by both the wizard and the live resolver."""
    permits = unpack(value(c, "SELECT permits FROM control WHERE id=1"))
    return RoleDefaults.model_validate(permits.get("role_defaults", {})).model_dump()


def bind_pending(c: DB, w: str, adapters: set[str]) -> None:
    """Claim an unbound legacy policy once, keeping subsequently edited settings intact."""
    old = value(c, "SELECT patch FROM policy_pending WHERE world_id=?", (w,))
    if not old or not adapters:
        return
    for adapter in sorted(adapters):
        key = platform_key(adapter)
        entry = lookup(c, [key]).get(key)
        if not entry:
            store(c, key, unpack(old), adapter)
        elif entry["patch"]:
            merged = apply(unpack(old), entry["patch"], sparse=True)
            if merged != entry["patch"]:
                store(c, key, merged, adapter)
    c.execute("DELETE FROM policy_pending WHERE world_id=?", (w,))


def migrate(c: DB) -> None:
    """Move legacy settings to verified instances in the same transaction as the schema.

    Args:
        c: Migration writer. Explicit adapter preferences outrank fallback roles.
            A conflicting role keeps its old effective values for existing conversations.
    """
    from ..services.bindings import stage_profile
    from ..services.primary import Options

    common = defaults(c)
    baseline = WorldConfig.model_validate(common)
    factory = shared(baseline)
    # A paused source can be a normal export. Only an outstanding destination
    # has a transfer receipt or an import without a subsequent activation.
    staged = {
        row["world_id"]: row["since"]
        for row in rows(
            c,
            """
            SELECT b.world_id,b.changed_at AS since FROM current_binding b
            WHERE b.state IN ('paused','review') AND (
                EXISTS (SELECT 1 FROM transfer t WHERE t.target=b.world_id AND t.status='staged')
                OR EXISTS (SELECT 1 FROM audit a WHERE a.world_id=b.world_id AND a.action='portable.import'
                    AND NOT EXISTS (SELECT 1 FROM audit x WHERE x.world_id=a.world_id
                                    AND x.id>a.id AND x.action='binding.activate'))
            )""",
        )
    }
    factory["primary"] = Options().model_dump()
    previous = {}
    patches = {}
    for record in rows(
        c, "SELECT world_id,settings,delivery,pause_until FROM world_settings"
    ):
        w = record["world_id"]
        raw = unpack(record["settings"])
        cfg = WorldConfig.model_validate(raw)
        if w in staged:
            # Empty grants on an unclaimed profile are temporary. Applying
            # them to an adapter would disable unrelated, already live roles.
            if "timezone" not in raw:
                cfg.timezone = value(c, "SELECT timezone FROM world WHERE id=?", (w,))
            stage_profile(c, w, cfg, baseline, staged[w])
            continue
        current = shared(cfg)
        current["proactive_delivery"] = bool(record["delivery"])
        primary = c.execute(
            "SELECT * FROM primary_policy WHERE world_id=?", (w,)
        ).fetchone()
        current["primary"] = (
            {
                k: (
                    primary[k] if k in ("weight", "starting_intimacy") else bool(primary[k])
                )
                for k in Options.model_fields
            }
            if primary
            else factory["primary"]
        )
        previous[w] = current
        patch = diff(factory, current)
        if record["pause_until"]:
            patch["pause_until"] = record["pause_until"]
        if cfg.delivery_override is not None:
            patch["proactive_delivery"] = current["proactive_delivery"]
        for k, setting in cfg.creative_overrides.items():
            if k == "public_wall":
                patch.setdefault("features", {})[k] = setting
            else:
                patch.setdefault("creative", {})[k] = setting
        patches[w] = patch
        c.execute(
            "UPDATE world_settings SET settings=?,delivery=?,pause_until=0 WHERE world_id=?",
            (
                pack(
                    {k: v for k, v in raw.items() if k not in SEPARATE}
                    | (
                        {"creative": {"space_account": cfg.creative.space_account}}
                        if cfg.creative.space_account
                        else {}
                    )
                ),
                common["proactive_delivery"],
                w,
            ),
        )
    routes = [r for r in migration_routes(c) if r["world_id"] not in staged]
    assigned: dict[str, Row] = {}
    owners = Counter(r["adapter"] for r in routes)
    for r in routes:
        w, adapter = r["world_id"], r["adapter"]
        # Merge independent settings first. A higher priority route wins per leaf.
        assigned[adapter] = apply(patches[w], assigned.get(adapter, {}), sparse=True)
        if until := patches[w].get("pause_until"):
            assigned[adapter]["pause_until"] = max(
                until, assigned[adapter].get("pause_until", 0)
            )
    for adapter, patch in assigned.items():
        if patch:
            store(c, platform_key(adapter), patch, adapter)
    claimed: set[str] = set()
    for r in routes:
        w, adapter = r["world_id"], r["adapter"]
        base = apply(factory, assigned[adapter])
        specific = diff(base, previous[w]) if owners[adapter] > 1 else {}
        for t in rows(
            c,
            """SELECT d.*,t.id AS contact_id,t.overrides FROM audience_endpoint d
                  JOIN audience a ON a.world_id=d.world_id AND a.id=d.audience_id
                  LEFT JOIN contact t ON t.world_id=d.world_id AND t.audience_id=d.audience_id
                    AND t.person_id IS a.private_person
                  WHERE d.world_id=? AND d.adapter=?
                  AND d.platform NOT IN ('webchat','astrbot.persona') AND d.bot_account<>'' AND d.umo<>''
                  AND (? OR t.overrides<>'{}')""",
            (w, adapter, owners[adapter] > 1),
        ):
            key = session_key(t["platform"], adapter, t["bot_account"], t["umo"])
            own = unpack(t["overrides"] or "{}")
            own.pop("contacts", None)
            if key not in claimed:
                claimed.add(key)
                final = apply(specific, {"rules": own}, sparse=True) if own else specific
                if final:
                    store(c, key, final, adapter, t)
            elif own:
                existing = lookup(c, [key]).get(key, {}).get("patch", {})
                merged = apply({"rules": own}, existing, sparse=True)
                if merged != existing:
                    store(c, key, merged, adapter, t)
            if own:
                c.execute(
                    "UPDATE contact SET overrides='{}' WHERE world_id=? AND id=?",
                    (w, t["contact_id"]),
                )
    assigned_worlds = {r["world_id"] for r in routes}
    c.executemany(
        "INSERT INTO policy_pending VALUES(?,?)",
        (
            (w, pack(patch))
            for w, patch in patches.items()
            if patch and w not in assigned_worlds
        ),
    )
    # The old table now tracks directory revisions only.
    c.execute("""UPDATE primary_policy SET inherit_admin=1,weight=135,relay=1,receive=1,
                 voice=1,vision=1,proactive=1,starting_intimacy=50""")
