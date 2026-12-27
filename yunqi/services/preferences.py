"""Installation-wide configuration, independent of host form loading and world discovery."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from ..domain.core import Conflict, Problem, Row, clock, digest, pack, zone
from ..domain.settings import DrawingLimits, Form, ModelRule, Title
from ..storage.database import DB, Database, audit, one, value
from .outreach import retire_followups

LEGACY_KEYS = frozenset({"enabled", "outbound_guard", "background_guard", "timezone"})
SCHEMA = 1


class Preferences(Form):
    """Public installation settings. Credentials belong to the host or the drawing vault."""

    enabled: bool = True
    auto_plan: bool = True
    drawing_limits: DrawingLimits = DrawingLimits()
    yunjian_enabled: bool = True
    role_life_memory: bool = True
    memory_scope: Literal["conversation", "persona"] = "persona"
    timezone: Title = "Asia/Shanghai"
    outbound_guard: bool = False
    background_guard: bool = False
    models: dict[Title, Title] = Field(default={}, max_length=40)
    model_policy: dict[Title, ModelRule] = Field(default={}, max_length=41)
    guide: Literal["new", "saved", "later", "existing"] = "new"

    @model_validator(mode="after")
    def _zone(self):
        zone(self.timezone)
        return self


class Change(Form):
    """A sparse patch, so a model form cannot enable a paused installation."""

    revision: int = Field(ge=1)
    models: dict[Title, Title] | None = Field(None, max_length=40)
    model_policy: dict[Title, ModelRule] | None = Field(None, max_length=41)
    guide: Literal["saved", "later"] | None = None
    timezone: Title | None = None
    enabled: bool | None = None
    auto_plan: bool | None = None
    drawing_limits: DrawingLimits | None = None
    yunjian_enabled: bool | None = None
    role_life_memory: bool | None = None
    memory_scope: Literal["conversation", "persona"] | None = None
    outbound_guard: bool | None = None
    background_guard: bool | None = None
    confirm: bool = False


def _read(c: DB) -> tuple[int, Preferences] | None:
    r = one(c, "SELECT * FROM install_preferences ORDER BY revision DESC LIMIT 1")
    if not r:
        return None
    if r["schema_version"] != SCHEMA or digest(SCHEMA, r["settings"]) != r["checksum"]:
        raise Problem("云栖配置版本或摘要不匹配，已停止启动。请恢复匹配的备份。", 409)
    return r["revision"], Preferences.model_validate_json(r["settings"])


def set_plan_default(c: DB, auto_plan: bool, now: int) -> None:
    """Save the installation plan switch within a global settings transaction."""
    current = _read(c)
    if current and current[1].auto_plan != auto_plan:
        revision, prior = current
        updated = prior.model_copy(update={"auto_plan": auto_plan})
        body = pack(updated.model_dump())
        c.execute(
            "INSERT INTO install_preferences VALUES(?,?,?,?,?)",
            (revision + 1, SCHEMA, body, digest(SCHEMA, body), now),
        )
        audit(c, None, "admin", "config.update", revision=revision + 1)


def _legacy(path: Path, root: Path) -> tuple[Row, str]:
    if not path.exists():
        return {}, ""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise Problem("请检查原云栖配置文件类型和大小。")
    payload = path.read_bytes()
    fingerprint = hashlib.sha256(payload).hexdigest()
    folder = root / "backups" / "config"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    backup = folder / f"native-v1-{fingerprint}.json"
    if not backup.exists():
        with backup.open("xb") as f:
            backup.chmod(0o600)
            f.write(payload)
    if (
        backup.is_symlink()
        or backup.read_bytes() != payload
        or path.read_bytes() != payload
    ):
        raise Conflict("保存旧配置副本时内容发生变化，未执行迁移。")
    try:
        raw = json.loads(payload.decode("utf-8-sig"))
        if not isinstance(raw, dict) or set(raw) - LEGACY_KEYS:
            raise ValueError
        prefs = Preferences.model_validate(raw)
    except (UnicodeError, ValueError, ValidationError, Problem):
        raise Problem("配置版本不兼容，原文件已保留。请查看升级说明。", 409) from None
    return prefs.model_dump(include=LEGACY_KEYS), fingerprint


def initialize(c: DB, legacy: Row, fingerprint: str, now: int) -> tuple[int, Preferences]:
    """Import the v1.0 host fields exactly once, without rewriting existing business data."""
    current = _read(c)
    if current and "yunjian_enabled" in current[1].model_fields_set:
        return current
    # A missing setting follows the new installation default. An explicitly
    # saved switch continues to take precedence on later starts.
    linked = True
    if current:
        revision, prior = current
        prefs = prior.model_copy(update={"yunjian_enabled": linked})
        body = pack(prefs.model_dump())
        c.execute(
            "INSERT INTO install_preferences VALUES(?,?,?,?,?)",
            (revision + 1, SCHEMA, body, digest(SCHEMA, body), now),
        )
        if not linked:
            retire_followups(c, now)
        audit(c, None, "system", "config.yunjian", revision=revision + 1)
        return revision + 1, prefs
    existing = value(
        c,
        """SELECT EXISTS (SELECT 1 FROM binding_head WHERE state='active')
               OR EXISTS (SELECT 1 FROM model_choice m,json_each(m.config,'$.models') j
                          WHERE j.value!='')
               OR EXISTS (SELECT 1 FROM model_pending m,json_each(m.payload,'$.settings.models') j
                          WHERE j.value!='')""",
    )
    prefs = Preferences.model_validate(
        {**legacy, "guide": "existing" if existing else "new", "yunjian_enabled": linked}
    )
    body = pack(prefs.model_dump())
    c.execute(
        "INSERT INTO install_preferences VALUES(1,?,?,?,?)",
        (SCHEMA, body, digest(SCHEMA, body), now),
    )
    c.execute("INSERT INTO config_import VALUES(?,?,?,1)", (SCHEMA, fingerprint, now))
    audit(c, None, "system", "config.import", fields=len(legacy))
    if _read(c) != (1, prefs):
        raise Conflict("云栖配置校验失败。")
    return 1, prefs


class Store:
    """Keep a single live, versioned view for WebUI, chat and workers."""

    def __init__(self, db: Database, legacy: Path | None):
        self.db = db
        self.legacy = legacy
        self.current = Preferences()
        self.revision = 0
        self.lock = asyncio.Lock()

    async def open(self) -> bool:
        """Back up the unmodified v1.0 file before the first transactional import."""
        previous = await self.db.read(_read)
        if previous:
            if "yunjian_enabled" not in previous[1].model_fields_set:
                previous = await self.db.write(lambda c: initialize(c, {}, "", clock()))
            self.revision, self.current = previous
            return False
        raw, key = (
            await asyncio.to_thread(_legacy, self.legacy, self.db.root)
            if self.legacy
            else ({}, "")
        )
        self.revision, self.current = await self.db.write(
            lambda c: initialize(c, raw, key, clock())
        )
        return bool(key)

    def public(self) -> Row:
        """Return a detached snapshot, even before discovery of the first world."""
        return {**self.current.model_dump(), "revision": self.revision}

    async def save(
        self,
        change: Change,
        *,
        finish_setup: Callable[[DB, int], None] | None = None,
    ) -> Row:
        """Commit an optimistic change and invalidate all older outstanding work atomically."""
        async with self.lock:
            if self.revision != change.revision:
                raise Conflict()
            patch = change.model_dump(exclude_none=True, exclude={"revision", "confirm"})
            if not patch or (
                "guide" in patch
                and not patch.keys() <= {"guide", "models", "model_policy", "auto_plan"}
            ):
                raise Problem("请将模型和运行开关分开保存。")
            if finish_setup is not None:
                patch["guide"] = "saved"
            prefs = Preferences.model_validate({**self.current.model_dump(), **patch})
            if not change.confirm and (
                (prefs.enabled and not self.current.enabled)
                or (self.current.outbound_guard and not prefs.outbound_guard)
                or (self.current.background_guard and not prefs.background_guard)
            ):
                raise Problem("请确认恢复运行后可能产生调用或对外联系。")
            now = clock()
            retire = (
                not prefs.enabled
                or not prefs.yunjian_enabled
                or prefs.outbound_guard
                or prefs.background_guard
            )
            rev = self.revision + 1
            body = pack(prefs.model_dump())

            def commit(c: DB):
                if (
                    value(c, "SELECT max(revision) FROM install_preferences")
                    != change.revision
                ):
                    raise Conflict()
                if finish_setup is not None:
                    finish_setup(c, now)
                c.execute(
                    "INSERT INTO install_preferences VALUES(?,?,?,?,?)",
                    (rev, SCHEMA, body, digest(SCHEMA, body), now),
                )
                c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
                c.execute(
                    """UPDATE job SET state='ready',revision=revision+1,worker_id=NULL,lease_until=NULL,
                        next_at=min(?,expires_at-1) WHERE state IN ('running','ready','waiting')""",
                    (now,),
                )
                if retire:
                    retire_followups(c, now)
                if not prefs.enabled or prefs.outbound_guard:
                    c.execute(
                        "UPDATE draft SET state='draft',revision=revision+1 WHERE target!='wall' AND state='scheduled'"
                    )
                audit(c, None, "admin", "config.update", revision=rev)
                if _read(c) != (rev, prefs):
                    raise Conflict("配置读回校验失败。")

            try:
                await self.db.write(commit)
            except asyncio.CancelledError:
                if current := await self.db.read(_read):
                    self.revision, self.current = current
                raise
            self.revision, self.current = rev, prefs
            return self.public()
