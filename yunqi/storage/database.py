"""Bounded async repository: one writer, independent read lanes and online snapshots."""

from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import Any

from ..domain.core import (
    Conflict,
    Problem,
    Row,
    clock,
    digest,
    pack,
    phrase_key,
    uid,
    unpack,
)

MIGRATIONS = Path(__file__).with_name("migrations")
type DB = sqlite3.Connection
type Params = tuple[Any, ...] | list[Any] | Row


def one(c: DB, sql: str, args: Params = ()) -> Row | None:
    """Fetch one row as a detached projection."""
    row = c.execute(sql, args).fetchone()
    return None if row is None else dict(row)


def need(c: DB, sql: str, args: Params = ()) -> Row:
    """Read one object or fail without revealing a foreign scope."""
    row = one(c, sql, args)
    if row is None:
        raise Problem("对象不存在、已停用或不属于当前角色。", 404)
    return row


def rows(c: DB, sql: str, args: Params = ()) -> list[Row]:
    """Fetch a bounded result set without exposing a live cursor."""
    return [dict(r) for r in c.execute(sql, args)]


def value(c: DB, sql: str, args: Params = (), default: Any = None) -> Any:
    """Fetch a scalar, preserving a stored zero and null."""
    row = c.execute(sql, args).fetchone()
    return default if row is None else row[0]


def changed(cursor: sqlite3.Cursor) -> None:
    """Require one successful compare-and-set."""
    if cursor.rowcount != 1:
        raise Conflict()


def audit(
    c: DB, world: str | None, actor: str, action: str, subject: str = "", **counts: int
) -> None:
    """Keep operational audit records free of names, text, credentials and routing keys."""
    c.execute(
        "INSERT INTO audit(world_id,actor,action,subject,at,details) VALUES(?,?,?,?,?,?)",
        (world, actor, action, subject, clock(), pack(counts)),
    )


def _connect(path: Path, *, reader: bool = False) -> DB:
    conn = sqlite3.connect(path, isolation_level=None, timeout=3)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=3000")
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    if reader:
        conn.execute("PRAGMA query_only=ON")
    return conn


def _statements(raw: bytes) -> Iterable[str]:
    pending = ""
    for line in raw.decode("utf-8").splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip():
        raise Problem("迁移文件不完整，已停止升级。")


def _snapshot(c: DB, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".part")
    try:
        with closing(_connect(temp)) as copy:
            c.backup(copy, pages=256, sleep=0.05)
            copy.execute("PRAGMA journal_mode=DELETE")
            if value(copy, "PRAGMA integrity_check") != "ok" or one(
                copy, "PRAGMA foreign_key_check"
            ):
                raise Problem("数据副本未通过完整性检查。")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return path


def migrate(path: Path, directory: Path = MIGRATIONS) -> DB:
    """Validate the entire migration chain before starting the runtime.

    Args:
        path: Plugin-owned local database.
        directory: Ordered, immutable migrations.

    Returns:
        An open connection owned by its calling thread.

    Raises:
        Problem: Existing schema is unknown or checksums have changed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    steps = sorted(directory.glob("[0-9][0-9][0-9]_*.sql"))
    if not steps or any(int(p.name[:3]) != i for i, p in enumerate(steps, 1)):
        raise Problem("数据库迁移编号不连续。")
    c = _connect(path)
    try:
        c.execute("BEGIN IMMEDIATE")
        known = value(
            c,
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='schema_migration'",
        )
        if not known and value(c, "SELECT count(*) FROM sqlite_master WHERE type='table'"):
            raise Problem("不是云栖数据库，已拒绝写入。")
        c.execute(
            "CREATE TABLE IF NOT EXISTS schema_migration (version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, installed_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        done = rows(
            c, "SELECT version,name,checksum FROM schema_migration ORDER BY version"
        )
        files = [(i, p.name, p.read_bytes()) for i, p in enumerate(steps, 1)]
        chain = [(i, n, hashlib.sha256(raw).hexdigest()) for i, n, raw in files]
        if (
            len(done) > len(steps)
            or [tuple(r.values()) for r in done] != chain[: len(done)]
        ):
            raise Problem("数据库比插件更新、迁移记录缺失或校验值变化，请恢复匹配版本。")
        if done and len(done) < len(steps):
            # A second read connection snapshots the last committed state under the writer reservation.
            with closing(_connect(path, reader=True)) as source:
                _snapshot(
                    source,
                    path.parent / "backups" / f"upgrade-{clock()}-{uid()[:8]}.sqlite",
                )
        for i, name, raw in files[len(done) :]:
            for sql in _statements(raw):
                c.execute(sql)
            if name == "037_settings_scopes.sql":
                from ..domain import layers
                from ..services import model_scope, output_settings

                model_scope.migrate(c)
                output_settings.migrate(c)
                layers.migrate(c)
            if name == "019_learning.sql":
                # Keep Unicode normalization in Python and the backfill in this transaction.
                c.executemany(
                    "UPDATE phrase_meta SET canonical=? WHERE world_id=? AND phrase_id=?",
                    (
                        (
                            phrase_key(
                                r["audience_id"], r["kind"], r["term"], r["meaning"]
                            ),
                            r["world_id"],
                            r["id"],
                        )
                        for r in c.execute(
                            "SELECT world_id,id,audience_id,kind,term,meaning FROM phrase"
                        )
                    ),
                )
            c.execute(
                "INSERT INTO schema_migration(version,name,checksum) VALUES(?,?,?)",
                chain[i - 1],
            )
        if one(c, "PRAGMA foreign_key_check"):
            raise Problem("升级后外键校验失败，已回滚。")
        c.commit()
        if sqlite3.sqlite_version_info >= (3, 51, 3) and not str(path.resolve()).startswith(
            ("//", "\\\\")
        ):
            try:
                c.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:
                pass
        elif value(c, "PRAGMA journal_mode") == "wal":
            c.execute("PRAGMA journal_mode=DELETE")
        return c
    except BaseException:
        c.rollback()
        c.close()
        raise


class _Lane:
    def __init__(self, writable: bool):
        self.writable = writable
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="yunqi-sql")
        self.conn: DB | None = None

    def _open(self, path: Path) -> None:
        self.conn = migrate(path) if self.writable else _connect(path, reader=True)

    def _transaction[T](self, fn: Callable[[DB], T]) -> T:
        c = self.conn
        if c is None:
            raise Problem("数据连接未就绪。", 503)
        c.execute("BEGIN IMMEDIATE" if self.writable else "BEGIN")
        try:
            result = fn(c)
            c.commit()
            return result
        except BaseException:
            c.rollback()
            raise

    def _close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    async def run[T](self, fn: Callable[..., T], *args: Any) -> T:
        """Finish a pending transaction even if the initiating request disconnects."""
        wait = asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)
        try:
            return await asyncio.shield(wait)
        except asyncio.CancelledError:
            await asyncio.gather(wait, return_exceptions=True)
            raise


class Database:
    """Own SQL connections and serialize writes away from the host event loop."""

    def __init__(self, root: Path):
        self.root = root
        self.path = root / "yunqi.sqlite"
        self.writer = _Lane(True)
        self.readers = [_Lane(False), _Lane(False)]
        self._slots = asyncio.Semaphore(48)
        self._turn = 0
        self.live = False

    async def open(self) -> None:
        """Apply migrations off-loop before opening read lanes."""
        try:
            for lane in [self.writer, *self.readers]:
                await lane.run(lane._open, self.path)
            self.live = True
        except BaseException:
            await self.close()
            raise

    async def _use[T](self, lane: _Lane, fn: Callable[[DB], T]) -> T:
        async with self._slots:
            if not self.live:
                raise Problem("数据维护中，请稍后刷新。", 503)
            return await lane.run(lane._transaction, fn)

    async def read[T](self, fn: Callable[[DB], T]) -> T:
        """Run one bounded, consistent read snapshot on a query-only connection."""
        self._turn = (self._turn + 1) % len(self.readers)
        return await self._use(self.readers[self._turn], fn)

    async def write[T](self, fn: Callable[[DB], T]) -> T:
        """Apply an atomic local operation without awaiting external services."""
        return await self._use(self.writer, fn)

    async def backup(self, label: str = "manual") -> Path:
        """Make an integrity-checked online SQLite backup under the data root."""
        if label not in {"manual", "restore", "portable"}:
            raise Problem("无效备份名称。")
        path = self.root / "backups" / f"{label}-{clock()}-{uid()[:8]}.sqlite"
        lane = self.readers[0]
        if not self.live or not lane.conn:
            raise Problem("数据维护中。", 503)
        return await lane.run(_snapshot, lane.conn, path)

    async def close(self) -> None:
        """Drain scheduled work and release readers before the writer."""
        self.live = False
        for lane in [*self.readers, self.writer]:
            if lane.conn is not None:
                await lane.run(lane._close)
            lane.pool.shutdown(wait=False)


def restore_file(root: Path, name: str) -> None:
    """Replace an offline database with a separately checked and upgraded copy."""
    from ..domain import layers
    from ..domain.scopes import migration_routes, platform_key
    from ..domain.settings import DEFAULT_ACTIONS, WorldConfig
    from ..services import bindings, people, preferences, usage

    source = root / "backups" / name
    if (
        not name.endswith(".sqlite")
        or source.resolve().parent != (root / "backups").resolve()
        or not source.is_file()
        or source.is_symlink()
    ):
        raise Problem("找不到指定的本地备份。")
    dest = root / "yunqi.sqlite"
    stage = root / f"restore-{uid()}.sqlite"
    withdrawals = []
    restrictions = []
    holds = []
    policies = []
    declined = []
    local_layers: list[Row] | None = None
    local_tables: dict[str, list[Row]] = {}
    old_roles: dict[str, Row] = {}
    local_revision = 0
    priority_options = []
    priority_exclusions = []
    live_role_sync = []
    live_platforms = []
    local_roles = {}
    local_permits = {}
    live_prefs = None
    now = clock()
    if dest.is_file():
        with closing(_connect(dest, reader=True)) as current:
            withdrawals = rows(current, "SELECT * FROM revocation")
            restrictions = rows(
                current,
                "SELECT * FROM consent WHERE effect='deny' AND (expires_at IS NULL OR expires_at>?)",
                (now,),
            )
            policies = rows(
                current,
                "SELECT * FROM policy WHERE effect='deny' AND (expires_at IS NULL OR expires_at>?)",
                (now,),
            )
            if value(
                current,
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='primary_identity'",
            ):
                priority_options = [
                    {"proactive": 1, "starting_intimacy": 50, **r}
                    for r in rows(current, "SELECT * FROM primary_policy")
                ]
                priority_exclusions = rows(
                    current,
                    "SELECT world_id,person_id FROM primary_identity WHERE mode='exclude'",
                )
            holds = rows(
                current,
                """SELECT world_id,id,busy_until,mute_until FROM contact
                WHERE busy_until>? OR mute_until>?""",
                (now, now),
            )
            declined = rows(
                current, "SELECT * FROM audience_experience WHERE role='declined'"
            )
            if value(
                current,
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='role_life_sync'",
            ):
                live_role_sync = rows(
                    current, "SELECT * FROM role_life_sync WHERE revision>0"
                )
            if value(
                current,
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='platform_scope'",
            ):
                live_platforms = rows(
                    current,
                    """SELECT b.host_key,b.persona_key,p.world_id,p.revision,e.adapter
                       FROM platform_scope p JOIN current_binding b USING(world_id)
                       LEFT JOIN platform_enabled e USING(world_id)""",
                )
            for r in current.execute(
                "SELECT world_id,settings,pause_until,follow_rename FROM world_settings"
            ):
                role = unpack(r["settings"])
                local_roles[r["world_id"]] = {
                    k: role[k]
                    for k in ("denied", "features", "rules", "study")
                    if k in role
                }
                local_roles[r["world_id"]].update(
                    pause_until=r["pause_until"], follow_rename=r["follow_rename"]
                )
            if value(current, "SELECT 1 FROM sqlite_master WHERE name='policy_layer'"):
                local_layers = rows(current, "SELECT * FROM policy_layer")
                for table in (
                    "policy_pending",
                    "model_pending",
                    "model_choice",
                    "template_revision",
                    "delivery_settings",
                    "quota_rule",
                ):
                    local_tables[table] = rows(current, f"SELECT * FROM {table}")
            local_revision = value(current, "SELECT revision FROM control WHERE id=1")
            local_permits = unpack(value(current, "SELECT permits FROM control WHERE id=1"))
            live_prefs = preferences._read(current)
    try:
        with closing(_connect(source, reader=True)) as c:
            # Read legacy restrictions before migration moves them to shared scopes.
            if value(
                c,
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_settings'",
            ):
                for record in c.execute("SELECT world_id,settings FROM world_settings"):
                    role = unpack(record["settings"])
                    limits = {
                        k: role[k]
                        for k in ("denied", "features", "rules", "study")
                        if k in role
                    }
                    if limits:
                        old_roles[record["world_id"]] = limits
            _snapshot(c, stage)
        with closing(migrate(stage)) as c:
            c.execute("PRAGMA journal_mode=DELETE")
            c.execute("BEGIN IMMEDIATE")
            # Platform choices are local to the receiving installation. Never
            # reactivate an adapter merely because an older backup used it.
            c.execute("DELETE FROM platform_enabled")
            c.execute("UPDATE platform_scope SET revision=revision+1")
            for grant in live_platforms:
                if value(
                    c,
                    """SELECT 1 FROM instance_binding WHERE world_id=:world_id
                           AND host_key=:host_key AND persona_key=:persona_key
                           AND (:adapter IS NULL OR bound_adapter IN ('',:adapter))""",
                    grant,
                ):
                    c.execute(
                        """INSERT INTO platform_scope VALUES(:world_id,:revision+1)
                               ON CONFLICT(world_id) DO UPDATE SET revision=max(revision,excluded.revision)""",
                        grant,
                    )
                    if grant["adapter"]:
                        c.execute(
                            "INSERT INTO platform_enabled VALUES(:world_id,:adapter)", grant
                        )
            restored_permits = unpack(value(c, "SELECT permits FROM control WHERE id=1"))
            global_denials = set(restored_permits.get("deny", [])) | set(
                local_permits.get("deny", [])
            )
            # Keep the receiving installation's deliberate scope choices, including clears.
            permits = {**local_permits, "deny": sorted(global_denials)}
            if permits.get("role_defaults", {}).get("proactive_delivery"):
                permits["role_defaults"]["proactive_delivery"] = False
            c.execute(
                "UPDATE control SET permits=?,paused_until=253402214400,revision=max(revision,?)+1",
                (pack(permits), local_revision),
            )
            if local_layers is None:
                local_layers = rows(c, "SELECT * FROM policy_layer")
            c.execute("DELETE FROM policy_layer")
            for layer in local_layers:
                patch = unpack(layer["patch"])
                if patch.get("proactive_delivery"):
                    patch["proactive_delivery"] = False
                c.execute(
                    """INSERT INTO policy_layer VALUES(
                       :scope,:adapter,:platform,:bot_account,:umo,:patch,:revision+1)""",
                    {**layer, "patch": pack(patch)},
                )
            worlds = {r["id"] for r in c.execute("SELECT id FROM world")}
            staged = {
                r["world_id"]
                for r in c.execute(
                    "SELECT world_id FROM config_version WHERE namespace='staging'"
                )
            }
            for table, entries in local_tables.items():
                c.execute(f"DELETE FROM {table}")
                if not entries:
                    continue
                columns = ",".join(entries[0])
                args = ",".join(
                    ":" + k + ("+1" if k == "revision" else "") for k in entries[0]
                )
                for item in entries:
                    if item.get("world_id") and item["world_id"] not in worlds:
                        continue
                    if item.get("contact_id") and not value(
                        c,
                        "SELECT 1 FROM contact WHERE world_id=:world_id AND id=:contact_id",
                        item,
                    ):
                        continue
                    c.execute(f"INSERT INTO {table} ({columns}) VALUES({args})", item)
            c.execute(
                """UPDATE policy_pending SET patch=json_set(patch,'$.proactive_delivery',json('false'))
                   WHERE json_extract(patch,'$.proactive_delivery')=1"""
            )
            # Restored calls belong to the restored ledger. Rebuild any current
            # cap introduced since that snapshot against its captured routes.
            for rule in local_tables.get("quota_rule", []):
                if rule["period"] != "call":
                    bucket = usage._bucket(c, rule, now)
                    c.execute(
                        "UPDATE quota_bucket SET max_tokens=? WHERE id=?",
                        (rule["cap"], bucket["id"]),
                    )
            adapters: dict[str, set[str]] = {}
            for route in migration_routes(c):
                adapters.setdefault(route["world_id"], set()).add(route["adapter"])
            base = layers.apply(layers.shared(WorldConfig()), layers.defaults(c))
            base = layers.apply(
                base, layers.lookup(c, ["global"]).get("global", {}).get("patch", {})
            )
            air = ("off", "watch", "quiet", "natural", "active")
            for record in rows(c, "SELECT world_id,settings FROM world_settings"):
                world = record["world_id"]
                raw = unpack(record["settings"])
                cfg = WorldConfig.model_validate(raw)
                profile = {k: v for k, v in layers.profile(cfg).items() if k in raw}
                local = local_roles.get(world, {})
                c.execute(
                    """UPDATE world_settings SET settings=?,delivery=0,pause_until=max(pause_until,?),
                       follow_rename=(follow_rename AND ?),security_version=security_version+1 WHERE world_id=?""",
                    (
                        pack(profile),
                        local.get("pause_until", 0),
                        local.get("follow_rename", 1),
                        world,
                    ),
                )
                if world in staged or (
                    world not in old_roles and not layers.FIELDS.intersection(local)
                ):
                    continue
                # Older backups may store explicit refusals on roles. Project
                # only restrictions to verified destinations, never new grants.
                for adapter in adapters.get(world, {""}):
                    key = platform_key(adapter)
                    if adapter:
                        patch = layers.lookup(c, [key]).get(key, {}).get("patch", {})
                    else:
                        patch = unpack(
                            value(
                                c,
                                "SELECT patch FROM policy_pending WHERE world_id=?",
                                (world,),
                            )
                        )
                    before = {
                        k: v
                        for k, v in layers.apply(base, patch).items()
                        if k in layers.FIELDS
                    }
                    source = WorldConfig.model_validate(
                        layers.apply(before, old_roles.get(world, {}))
                    )
                    receiver = WorldConfig.model_validate(
                        layers.apply(
                            before,
                            {k: v for k, v in local.items() if k in layers.FIELDS},
                        )
                    )
                    after = WorldConfig.model_validate(before)
                    for side in (source, receiver):
                        after.denied = sorted(set(after.denied).union(side.denied))
                        after.features = [f for f in after.features if f in side.features]
                        after.study = bindings.restricted_study(after.study, side.study)
                        after.rules.air = min(
                            after.rules.air, side.rules.air, key=air.index
                        )
                        after.rules.voice &= side.rules.voice
                        after.rules.use_timing &= side.rules.use_timing
                        present, incoming = after.rules.contacts, side.rules.contacts
                        after.rules.contacts = {
                            k: present.get(k, k in DEFAULT_ACTIONS)
                            and incoming.get(k, k in DEFAULT_ACTIONS)
                            for k in present.keys() | incoming.keys()
                        }
                    delta = layers.diff(before, layers.shared(after))
                    if not delta:
                        continue
                    patch = layers.apply(patch, delta, sparse=True)
                    if adapter:
                        layers.store(c, key, patch, adapter)
                    else:
                        c.execute(
                            "INSERT OR REPLACE INTO policy_pending VALUES(?,?)",
                            (world, pack(patch)),
                        )
            c.executemany(
                """UPDATE contact SET busy_until=max(busy_until,:busy_until),
                mute_until=max(mute_until,:mute_until) WHERE world_id=:world_id AND id=:id""",
                holds,
            )
            saved = preferences._read(c)
            if live_prefs or saved:
                # Never undo a newer installation-wide pause, even for a pre-1.1 snapshot.
                live = live_prefs[1] if live_prefs else preferences.Preferences()
                restored = saved[1] if saved else live
                prefs = (live if live_prefs else restored).model_copy(
                    update={
                        "enabled": live.enabled and restored.enabled,
                        "outbound_guard": live.outbound_guard or restored.outbound_guard,
                        "background_guard": live.background_guard
                        or restored.background_guard,
                        "auto_plan": live.auto_plan and restored.auto_plan,
                        "yunjian_enabled": live.yunjian_enabled
                        and restored.yunjian_enabled,
                        "role_life_memory": live.role_life_memory
                        and restored.role_life_memory,
                    }
                )
                body = pack(prefs.model_dump())
                schema = preferences.SCHEMA
                next_rev = (
                    max(live_prefs[0] if live_prefs else 0, saved[0] if saved else 0) + 1
                )
                c.execute(
                    "INSERT INTO install_preferences VALUES(?,?,?,?,?)",
                    (next_rev, schema, body, digest(schema, body), now),
                )
                if not saved:
                    c.execute(
                        "INSERT INTO config_import VALUES(?,?,?,?)",
                        (schema, "restored", now, next_rev),
                    )
            c.execute("""UPDATE binding_head SET state=CASE WHEN EXISTS
                (SELECT 1 FROM transfer t WHERE t.target=binding_head.world_id AND t.status='staged')
                THEN 'paused' ELSE 'review' END WHERE state<>'retired'""")
            c.execute("DELETE FROM mapping WHERE applied=0")
            c.execute(
                "UPDATE job SET state='reconfirm',revision=revision+1 WHERE state IN ('waiting','ready','running','prepared')"
            )
            c.execute(
                "UPDATE commitment SET state='paused',schedule_at=NULL WHERE state!='cancelled'"
            )
            c.execute(
                "UPDATE draft SET state='draft' WHERE state IN ('approved','scheduled')"
            )
            c.execute("DELETE FROM approval")
            c.execute("DELETE FROM consent WHERE effect='allow'")
            c.execute("DELETE FROM policy WHERE effect='allow'")
            # A restored backup must not grant a former user cross-session privileges.
            c.execute("DELETE FROM primary_host")
            c.execute("DELETE FROM primary_identity WHERE mode='add'")
            c.executemany(
                """INSERT OR IGNORE INTO primary_identity
                  SELECT :world_id,:person_id,'exclude' WHERE EXISTS(
                    SELECT 1 FROM person_source WHERE world_id=:world_id AND id=:person_id)""",
                priority_exclusions,
            )
            c.executemany(
                """INSERT INTO primary_policy(world_id,revision,inherit_admin,weight,relay,receive,voice,vision,proactive,starting_intimacy)
                  SELECT :world_id,:revision+1,:inherit_admin,:weight,:relay,:receive,:voice,:vision,:proactive,:starting_intimacy
                  WHERE EXISTS(SELECT 1 FROM world WHERE id=:world_id)
                  ON CONFLICT(world_id) DO UPDATE SET
                  revision=max(primary_policy.revision,excluded.revision)+1,
                  inherit_admin=min(primary_policy.inherit_admin,excluded.inherit_admin),
                  weight=min(primary_policy.weight,excluded.weight),
                  relay=min(primary_policy.relay,excluded.relay), receive=min(primary_policy.receive,excluded.receive),
                  voice=min(primary_policy.voice,excluded.voice), vision=min(primary_policy.vision,excluded.vision),
                  proactive=min(primary_policy.proactive,excluded.proactive),
                  starting_intimacy=min(primary_policy.starting_intimacy,excluded.starting_intimacy)""",
                priority_options,
            )
            c.execute("DELETE FROM route")
            c.execute(
                """UPDATE background_task SET payload='{}',state=CASE WHEN state='running' THEN 'unknown' ELSE 'cancelled' END
                WHERE state IN ('ready','running')"""
            )
            c.execute("UPDATE usage_request SET state='unknown' WHERE state='reserved'")
            c.execute("DELETE FROM proposal")
            c.execute("DELETE FROM service_setting")
            c.execute(
                "DELETE FROM phrase WHERE EXISTS(SELECT 1 FROM evidence_link e WHERE e.world_id=phrase.world_id AND e.phrase_id=phrase.id)"
            )
            if withdrawals:
                applied = {
                    r["subject"]: r["at"]
                    for r in rows(
                        c, "SELECT subject,at FROM revocation WHERE action='erase'"
                    )
                }
                erased = {
                    r["subject"]
                    for r in withdrawals
                    if r["action"] == "erase" and r["at"] > applied.get(r["subject"], -1)
                }
                for t in rows(
                    c,
                    "SELECT world_id,id,revision FROM contact WHERE hidden=0 AND person_id IS NOT NULL",
                ):
                    if digest(t["world_id"], t["id"]) in erased:
                        people.erase(
                            c,
                            t["world_id"],
                            t["id"],
                            t["revision"],
                            clock(),
                            actor="restore",
                        )
                c.executemany(
                    """INSERT INTO revocation VALUES(:subject,:at,:action)
                    ON CONFLICT(subject,action) DO UPDATE SET at=max(at,excluded.at)""",
                    withdrawals,
                )
            for r in restrictions:
                if value(
                    c,
                    "SELECT 1 FROM contact WHERE world_id=? AND id=?",
                    (r["world_id"], r["contact_id"]),
                ):
                    c.execute(
                        """INSERT INTO consent VALUES(:world_id,:contact_id,:purpose,:source,:effect,:changed_at,:expires_at,:revision)
                        ON CONFLICT DO UPDATE SET changed_at=max(changed_at,excluded.changed_at),revision=revision+1,
                        expires_at=max(expires_at,excluded.expires_at)""",
                        r,
                    )
            # NULL expiry is permanent. SQLite max(NULL, timestamp) intentionally returns NULL.
            c.executemany(
                """INSERT INTO policy SELECT :world_id,:id,:audience_id,:person_id,:action,'deny',:expires_at,:revision
                WHERE EXISTS(SELECT 1 FROM world WHERE id=:world_id)
                  AND (:audience_id IS NULL OR EXISTS(SELECT 1 FROM audience WHERE world_id=:world_id AND id=:audience_id))
                  AND (:person_id IS NULL OR EXISTS(SELECT 1 FROM person WHERE world_id=:world_id AND id=:person_id))
                  AND (:audience_id IS NULL OR :person_id IS NULL OR EXISTS(
                       SELECT 1 FROM membership WHERE world_id=:world_id AND audience_id=:audience_id AND person_id=:person_id))
                ON CONFLICT DO UPDATE SET expires_at=max(expires_at,excluded.expires_at),revision=revision+1""",
                policies,
            )
            c.executemany(
                """INSERT INTO audience_experience SELECT :world_id,:contact_id,:project_id,'declined',:updated_at
                WHERE EXISTS(SELECT 1 FROM contact WHERE world_id=:world_id AND id=:contact_id AND hidden=0)
                  AND EXISTS(SELECT 1 FROM project WHERE world_id=:world_id AND id=:project_id)
                ON CONFLICT DO UPDATE SET role='declined',updated_at=max(updated_at,excluded.updated_at)""",
                declined,
            )
            # Restoring an earlier local snapshot must not replay old partner facts.
            # Preserve live remote revisions, and wait for a subsequent source edit
            # before synchronizing an already known fact again.
            c.executemany(
                """INSERT INTO role_life_sync(world_id,kind,local_id,source_id,revision,role,
                   fingerprint,action,state,receipt,attempts,next_at,generation,suppressed)
                   VALUES(:world_id,:kind,:local_id,:source_id,:revision,:role,:fingerprint,
                          :action,:state,:receipt,:attempts,0,:generation,1)
                   ON CONFLICT(world_id,kind,local_id) DO UPDATE SET
                     source_id=excluded.source_id,revision=excluded.revision,role=excluded.role,
                     fingerprint=excluded.fingerprint,action=excluded.action,state=excluded.state,
                     receipt=excluded.receipt,attempts=excluded.attempts,next_at=0,
                     generation=max(role_life_sync.generation,excluded.generation)+1,suppressed=1
                   WHERE excluded.revision>=role_life_sync.revision""",
                live_role_sync,
            )
            c.execute("UPDATE role_life_sync SET suppressed=1 WHERE revision>0")
            if one(c, "PRAGMA foreign_key_check"):
                raise Problem("恢复后引用关系异常，原数据库已保留。")
            audit(c, None, "admin", "backup.restore")
            c.commit()
        if any(
            Path(str(dest) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")
        ):
            raise Problem("仍有连接占用数据库，请停用其他实例后重试。")
        os.replace(stage, dest)
    finally:
        stage.unlink(missing_ok=True)
