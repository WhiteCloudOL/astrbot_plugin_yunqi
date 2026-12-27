"""Resolve model choices by platform and stable conversation identity."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from ..domain.core import Conflict, Problem, Row, clock, digest, pack, unpack
from ..domain.limits import person_key
from ..domain.outputs import SCHEMAS
from ..domain.scopes import (
    contact_keys,
    contact_route,
    migration_routes,
    platform_key,
    row_keys,
    session_key,
)
from ..domain.settings import Form, ModelRates, ModelRule, Short, Title, WorldConfig
from ..storage.database import DB, audit, need, one, rows, value

KINDS = {
    "text": "get_all_providers",
    "embedding": "get_all_embedding_providers",
    "rerank": "get_all_rerank_providers",
    "tts": "get_all_tts_providers",
    "stt": "get_all_stt_providers",
}
SLOTS = {*SCHEMAS, *KINDS, "background"}
BACKGROUND = {
    "background",
    "plan",
    "reschedule",
    "project",
    "feeling",
    "diary",
    "moment",
    "space_comment",
    "image_brief",
    "persona_profile",
    "persona_books",
    "contact_profile",
}


def cascade(slot: str) -> list[str]:
    """Use one override order for generation and for previewing unsaved choices."""
    order = [slot]
    if slot in BACKGROUND and slot != "background":
        order.append("background")
    if slot not in KINDS:
        order.append("text")
    return order


class Scope(Form):
    """Select a platform instance or a contact without exposing route credentials."""

    level: Literal["global", "adapter", "contact"] = "global"
    endpoint: str = Field(default="", max_length=256)
    contact: Short = ""

    def keys(self, c: DB, w: str) -> list[str]:
        """Resolve only the requested layer, even when a previous picker kept a value."""
        if self.level == "global":
            return ["global"]
        if self.level == "adapter" and self.endpoint:
            return ["global", platform_key(self.endpoint)]
        if self.level == "contact" and self.contact:
            keys = contact_keys(c, w, self.contact)
            if len(keys) >= 3:
                return keys
        raise Problem("请先选择平台实例或目标会话。")


class Choices(Form):
    """Store sparse choices, including explicit exclusions of inherited fallbacks."""

    models: dict[Title, Title] = Field(default={}, max_length=40)
    model_policy: dict[Title, ModelRule] = Field(default={}, max_length=41)
    prices: dict[Title, ModelRates] = Field(default={}, max_length=100)


class Change(Scope):
    """A revision-checked replacement of exactly one scope."""

    revision: int = Field(ge=0)
    config: Choices


def _layers(c: DB, keys: list[str]) -> dict[str, Row]:
    return {
        r["scope"]: r
        for r in rows(
            c,
            "SELECT * FROM model_choice WHERE scope IN ("
            + ",".join("?" for _ in keys)
            + ")",
            keys,
        )
    }


def generation_version(c: DB, w: str) -> tuple[int, int]:
    """Guard a running request against both profile edits and route-wide changes."""
    row = need(
        c,
        """SELECT s.security_version,g.revision FROM world_settings s
           JOIN control g ON g.id=1 WHERE s.world_id=?""",
        (w,),
    )
    return row["security_version"], row["revision"]


def apply(c: DB, cfg: WorldConfig, keys: list[str]) -> WorldConfig:
    """Apply the most specific layer before trying each task's parents.

    Args:
        c: Current read transaction.
        cfg: Fresh, request-local view of the role's non-model settings.
        keys: Global, platform, conversation and optional member keys, in that order.

    Returns:
        Request-local choices. Providers add installation defaults at resolution time.
    """
    cfg.models = {}
    cfg.model_policy = {}
    cfg.prices = {}
    found = _layers(c, keys)
    if not found:
        return cfg
    for key in keys:
        if key not in found:
            continue
        row = unpack(found[key]["config"])
        cfg.prices.update(
            {k: ModelRates.model_validate(v) for k, v in row.get("prices", {}).items()}
        )
        if key == "global":
            continue
        picks = row.get("models", {})
        policy = row.get("model_policy", {})
        if not picks and not policy:
            continue
        # A private text override beats an adapter's more specific task override.
        for slot in (*SLOTS, "default"):
            chain = cascade(slot) if slot != "default" else []
            choice = next((picks[k] for k in chain if picks.get(k)), "")
            if choice:
                cfg.models[slot] = choice
            if not policy:
                continue
            rule = cfg.model_policy.get(slot)
            attempts = next(
                (
                    policy[k]["attempts"]
                    for k in [*chain, "default"]
                    if policy.get(k, {}).get("attempts") is not None
                ),
                None,
            )
            fallback = next(
                (
                    policy[k]["fallback"]
                    for k in chain
                    if policy.get(k, {}).get("fallback") is not None
                ),
                None,
            )
            if attempts is not None or fallback is not None:
                cfg.model_policy[slot] = ModelRule(
                    attempts=attempts if attempts is not None else rule and rule.attempts,
                    fallback=fallback if fallback is not None else rule and rule.fallback,
                )
    return cfg


def price(c: DB, keys: list[str], model: str) -> ModelRates | None:
    """Read only the price for the route captured at reservation time."""
    found = _layers(c, keys)
    for key in reversed(keys):
        if key in found:
            prices = unpack(found[key]["config"]).get("prices", {})
            if model in prices:
                return ModelRates.model_validate(prices[model])
    return None


def snapshot(c: DB, w: str, scope: Scope) -> Row:
    """Read local and inherited values separately for the scope editor."""
    keys = scope.keys(c, w)
    found = _layers(c, keys)
    own = found.get(keys[-1], {})
    return {
        "key": keys[-1],
        "revision": own.get("revision", 0),
        "config": {**Choices().model_dump(), **unpack(own.get("config"))},
        "parents": [
            {
                "source": "本群" if i == 2 else "平台" if i == 1 else "全局",
                **unpack(found[key]["config"]),
            }
            for i, key in reversed(list(enumerate(keys[:-1])))
            if key in found
        ],
    }


def save(c: DB, w: str, item: Change) -> Row:
    """Check and write one override without changing the selected role's profile."""
    current = snapshot(c, w, item)
    if current["revision"] != item.revision:
        raise Conflict("本范围模型已更新，请重新载入后再保存。")
    if item.level == "global" and (item.config.models or item.config.model_policy):
        raise Problem("请在全局模型页编辑全局服务和重试策略。")
    payload = item.config.model_dump(exclude_none=True)
    c.execute(
        """INSERT INTO model_choice(scope,revision,config) VALUES(?,1,?)
           ON CONFLICT(scope) DO UPDATE SET config=excluded.config,revision=revision+1""",
        (current["key"], pack(payload)),
    )
    c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
    audit(c, w or None, "admin", "models.save", item.level)
    return snapshot(c, w, item)


def ledger_keys(c: DB, w: str, contact: str, adapter: str = "") -> Row:
    """Capture the actual call's immutable scope keys before any later account change."""
    result = {
        "platform_scope": platform_key(adapter) if adapter else "",
        "session_scope": "",
        "member_scope": "",
        "person_scope": "",
    }
    if contact:
        r = contact_route(c, w, contact)
        if adapter and r["adapter"] != adapter:
            raise Problem("所选会话不属于此平台实例。")
        keys = row_keys(r)
        if len(keys) < 3:
            raise Problem("当前会话没有可用的平台路由。")
        result.update(
            audience_id=r["audience_id"],
            person_id=r["person_id"],
            platform_scope=keys[1],
            session_scope=keys[2],
            member_scope=keys[3] if len(keys) > 3 else "",
            person_scope=person_key(r) if r.get("account_id") else "",
        )
    return result


def _sessions(c: DB, w: str, adapter: str) -> dict[str, str]:
    return {
        row["audience_id"]: session_key(
            row["platform"], row["adapter"], row["bot_account"], row["umo"]
        )
        for row in rows(
            c,
            """SELECT d.* FROM audience_endpoint d WHERE d.world_id=? AND d.adapter=?
               AND d.platform NOT IN ('webchat','astrbot.persona') AND d.bot_account!='' AND d.umo!=''
               AND EXISTS (SELECT 1 FROM contact t WHERE t.world_id=d.world_id
                           AND t.audience_id=d.audience_id AND t.hidden=0)""",
            (w, adapter),
        )
    }


def _install(c: DB, w: str, adapter: str, payload: Row) -> None:
    """Install one prioritized legacy snapshot without replacing a previous winner."""
    key = platform_key(adapter)
    sessions = _sessions(c, w, adapter)
    settings = payload.get("settings", {})
    if any(settings.values()):
        existing = one(c, "SELECT config,revision FROM model_choice WHERE scope=?", (key,))
        previous = unpack(existing["config"]) if existing else {}
        merged = {}
        for section in ("models", "prices", "model_policy"):
            merged[section] = {**settings.get(section, {}), **previous.get(section, {})}
        if not existing or previous != merged:
            c.execute(
                """INSERT INTO model_choice VALUES(?,1,?)
                ON CONFLICT(scope) DO UPDATE SET config=excluded.config,revision=revision+1""",
                (key, pack(merged)),
            )
        if existing and merged != settings:
            c.executemany(
                "INSERT OR IGNORE INTO model_choice VALUES(?,1,?)",
                [(destination, pack(settings)) for destination in sessions.values()],
            )
    for prompt in payload.get("prompts", []):
        destination = sessions.get(prompt["scope"]) if prompt["scope"] else key
        if not destination:
            continue
        args = (prompt["slot"], prompt["revision"], prompt["instruction"], prompt["at"])
        sql = "INSERT OR IGNORE INTO template_revision VALUES(?,?,?,?,?,1)"
        if not c.execute(sql, (destination, *args)).rowcount and not prompt["scope"]:
            current = value(
                c,
                "SELECT instruction FROM template_revision WHERE scope=? AND slot=?",
                (destination, prompt["slot"]),
            )
            if prompt["instruction"] and prompt["instruction"] != current:
                c.executemany(sql, [(session, *args) for session in sessions.values()])
    if not payload.get("quotas"):
        return
    from .usage import _bucket

    for old in payload["quotas"]:
        dimension, selector, destination = old["dimension"], old["selector"], key
        if dimension in ("member", "group", "contact", "person"):
            if dimension == "person":
                source = one(
                    c,
                    "SELECT * FROM person_source WHERE world_id=? AND id=? AND adapter=?",
                    (w, selector, adapter),
                )
                if not source:
                    continue
                destination = person_key(source)
            else:
                try:
                    t = contact_route(c, w, selector)
                except Problem as exc:
                    if exc.code != 404:
                        raise
                    continue
                path = row_keys(t)
                if t["adapter"] != adapter or len(path) < (
                    4 if dimension == "member" else 3
                ):
                    continue
                destination = path[-1]
                dimension = "global"
            selector = ""
        elif dimension == "world":
            dimension = "global"
        existing = one(
            c,
            """SELECT * FROM quota_rule WHERE scope=? AND dimension=?
                    AND selector=? AND metric=? AND period=? AND anchor=?""",
            (destination, dimension, selector, old["metric"], old["period"], old["anchor"]),
        )
        targets = [destination]
        if existing:
            if destination != key or all(
                existing[k] == old[k] for k in ("cap", "mode", "period_days", "timezone")
            ):
                continue
            targets = list(sessions.values())
        for target in targets:
            ident = digest(old["id"], target)
            r = {
                **old,
                "scope": target,
                "id": ident,
                "dimension": dimension,
                "selector": selector,
                "world_id": None,
            }
            if (
                c.execute(
                    """INSERT OR IGNORE INTO quota_rule
                (id,world_id,dimension,selector,metric,period,period_days,anchor,timezone,cap,mode,revision,scope)
                VALUES(:id,NULL,:dimension,:selector,:metric,:period,:period_days,:anchor,:timezone,
                :cap,:mode,:revision,:scope)""",
                    r,
                ).rowcount
                and r["period"] != "call"
            ):
                _bucket(c, r, clock())


def transferable(c: DB, w: str, adapter: str = "") -> Row:
    """Return only the source adapter's explicit settings for an unambiguous transfer."""
    pending = value(c, "SELECT payload FROM model_pending WHERE world_id=?", (w,))
    if pending:
        return unpack(pending)
    options = [r["adapter"] for r in migration_routes(c) if r["world_id"] == w]
    if adapter not in options:
        if len(options) != 1:
            return {}
        adapter = options[0]
    key = platform_key(adapter)
    return {
        "settings": unpack(
            value(c, "SELECT config FROM model_choice WHERE scope=?", (key,))
        ),
        "prompts": rows(
            c,
            """SELECT '' AS scope,slot,instruction,at,revision FROM template_revision
                           WHERE scope=? AND instruction!='' ORDER BY slot""",
            (key,),
        ),
    }


def stage(c: DB, w: str, payload: Row, adapter: str = "") -> None:
    """Stage an imported profile until its real platform is known."""
    if not (
        any(payload.get("settings", {}).values())
        or payload.get("prompts")
        or payload.get("quotas")
    ):
        return
    if adapter:
        _install(c, w, adapter, payload)
        c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
        return
    c.execute("INSERT OR REPLACE INTO model_pending VALUES(?,?)", (w, pack(payload)))


def bind_pending(c: DB, w: str, adapter: str) -> bool:
    """Move an orphaned snapshot exactly once to its first selected platform set."""
    raw = value(c, "SELECT payload FROM model_pending WHERE world_id=?", (w,))
    if not raw or not adapter:
        return False
    payload = unpack(raw)
    for target in {
        adapter,
        *(
            r["adapter"]
            for r in rows(c, "SELECT adapter FROM platform_enabled WHERE world_id=?", (w,))
        ),
    }:
        _install(c, w, target, payload)
    c.execute("DELETE FROM model_pending WHERE world_id=?", (w,))
    c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
    return True


def migrate(c: DB) -> None:
    """Upgrade overrides and in-flight accounting in the caller's migration transaction."""
    c.execute("""CREATE TABLE model_choice(
       scope TEXT PRIMARY KEY,revision INTEGER NOT NULL,config TEXT NOT NULL)""")
    c.execute("""CREATE TABLE model_pending(
       world_id TEXT PRIMARY KEY REFERENCES world(id) ON DELETE CASCADE,payload TEXT NOT NULL)""")
    c.execute("ALTER TABLE template_revision RENAME TO old_template_revision")
    c.execute("""CREATE TABLE template_revision(
       scope TEXT NOT NULL, slot TEXT NOT NULL, revision INTEGER NOT NULL,
       instruction TEXT NOT NULL, at INTEGER NOT NULL, schema_version INTEGER NOT NULL,
       PRIMARY KEY(scope,slot))""")
    c.execute("DROP INDEX rule_scope")
    c.execute("ALTER TABLE quota_rule ADD COLUMN scope TEXT NOT NULL DEFAULT 'global'")
    c.execute("ALTER TABLE quota_rule RENAME TO old_quota_rule")
    c.execute("""CREATE TABLE quota_rule(
       id TEXT PRIMARY KEY,world_id TEXT REFERENCES world(id),dimension TEXT NOT NULL,
       selector TEXT NOT NULL,metric TEXT NOT NULL,period TEXT NOT NULL,period_days INTEGER,
       anchor TEXT NOT NULL,timezone TEXT NOT NULL,cap INTEGER CHECK(cap>=0),
       mode TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1,scope TEXT NOT NULL DEFAULT 'global')""")
    c.execute(
        "CREATE UNIQUE INDEX rule_scope ON quota_rule(scope,dimension,selector,metric,period,anchor)"
    )
    c.execute("INSERT INTO quota_rule SELECT * FROM old_quota_rule WHERE world_id IS NULL")

    for name in ("platform", "session", "member", "person"):
        c.execute(
            f"ALTER TABLE usage_request ADD COLUMN {name}_scope TEXT NOT NULL DEFAULT ''"
        )
        c.execute(
            f"CREATE INDEX usage_{name}_scope ON usage_request({name}_scope, started_at) WHERE {name}_scope!=''"
        )
    # One linear join for historical requests, rather than scanning the ledger per contact.
    c.execute("""CREATE TEMP TABLE old_usage_keys(
        world_id TEXT, contact_id TEXT, platform_scope TEXT, session_scope TEXT,
        member_scope TEXT, person_scope TEXT, PRIMARY KEY(world_id,contact_id))""")
    for r in c.execute("""SELECT t.world_id,t.id,t.person_id,d.platform,d.adapter,d.bot_account,d.umo,a.kind,p.account_id
        FROM contact t JOIN audience_endpoint d USING(world_id,audience_id)
        JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
        LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
        WHERE d.platform NOT IN ('webchat','astrbot.persona') AND d.bot_account!='' AND d.adapter!='' AND d.umo!=''"""):
        row = dict(r)
        keys = row_keys(row)
        c.execute(
            "INSERT INTO old_usage_keys VALUES(?,?,?,?,?,?)",
            (
                row["world_id"],
                row["id"],
                keys[1],
                keys[2],
                keys[3] if len(keys) > 3 else "",
                person_key(row) if row.get("account_id") else "",
            ),
        )
    c.execute("""UPDATE usage_request AS u SET
        platform_scope=t.platform_scope, session_scope=t.session_scope,
        member_scope=t.member_scope, person_scope=t.person_scope
        FROM old_usage_keys t WHERE u.world_id=t.world_id
          AND coalesce(u.contact_id,u.audience_id)=t.contact_id""")
    c.execute("DROP TABLE old_usage_keys")

    payloads: dict[str, Row] = {}
    for r in rows(c, "SELECT world_id,settings FROM world_settings"):
        w = r["world_id"]
        data = unpack(r["settings"])
        settings = {k: data.pop(k, {}) for k in ("models", "model_policy", "prices")}
        payloads[w] = {
            "settings": settings,
            "prompts": rows(
                c,
                "SELECT * FROM old_template_revision WHERE world_id=? ORDER BY scope DESC",
                (w,),
            ),
            "quotas": rows(c, "SELECT * FROM old_quota_rule WHERE world_id=?", (w,)),
        }
        c.execute("UPDATE world_settings SET settings=? WHERE world_id=?", (pack(data), w))
    c.execute("DROP TABLE old_template_revision")
    c.execute("DROP TABLE old_quota_rule")

    routes = migration_routes(c)
    known: dict[str, set[str]] = {}
    for route in routes:
        known.setdefault(route["world_id"], set()).add(route["adapter"])
    # An old role-only background call had no contact. Charge an adapter only
    # when that role had a single unambiguous destination before this upgrade.
    c.executemany(
        """UPDATE usage_request SET platform_scope=?
        WHERE world_id=? AND platform_scope='' AND coalesce(contact_id,audience_id,'')=''""",
        [
            (platform_key(next(iter(options))), world)
            for world, options in known.items()
            if len(options) == 1
        ],
    )
    routed = set()
    for route in routes:
        w = route["world_id"]
        if w in payloads and (w, route["adapter"]) not in routed:
            _install(c, w, route["adapter"], payloads[w])
            routed.add((w, route["adapter"]))
    for w in payloads.keys() - {k for k, _ in routed}:
        stage(c, w, payloads[w])
