"""One-time, read-only extraction of explicitly configured private relationship fields."""

from __future__ import annotations

import json
import re
import sqlite3
import time
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field

from ..domain.core import (
    Conflict,
    Problem,
    Row,
    Target,
    clock,
    digest,
    normalize,
    pack,
    unpack,
)
from ..domain.policy import access
from ..domain.settings import Address, Form, Relation, Title
from ..storage.database import DB, audit, rows, value
from . import bindings, people

SOURCE = "astrbot_plugin_private_companion"
_FIELDS = {"address": "称呼", "relation": "关系名称", "purpose": "相处偏好"}
_NO_MATCH = "没有找到与此私聊、人设和登录账号唯一对应的旧关系资料。"
_MISSING = "没有找到可读取的本机旧关系资料。"
_UNSAFE = "旧资料仍在写入或格式不受支持，请在旧插件停止后重新读取。"


class Request(Form):
    contact: Title


class Selection(Request):
    revision: int = Field(ge=1)
    stamp: str = Field(pattern=r"^[0-9a-f]{64}$")
    fields: list[Literal["address", "relation", "purpose"]] = Field(
        min_length=1, max_length=3
    )
    manual: bool = False
    confirm: bool


@dataclass(frozen=True, repr=False, slots=True)
class Recipient:
    world: str
    epoch: int
    contact: str
    revision: int
    policy: int
    target: Target
    user: str
    umo: str
    empty: tuple[str, ...]


@dataclass(frozen=True, repr=False, slots=True)
class Offer:
    owner: Recipient
    fields: dict[str, str]
    stamp: str
    manual: bool

    def view(self) -> Row:
        """Expose available field names only, never source values or identifiers."""
        return {
            "matched": True,
            "manual": self.manual,
            "reason": (
                "旧人设名称缺失，请手动确认该私聊归属当前角色。"
                if self.manual
                else "已匹配当前角色和私聊，已有的设置会保留。"
            ),
            "revision": self.owner.revision,
            "stamp": self.stamp,
            "fields": [{"key": k, "title": _FIELDS[k]} for k in self.fields],
        }

    def verify(self, request: Selection) -> None:
        """Reject stale previews, field expansion and missing acknowledgements.

        Args:
            request: Operator's selection from a previous preview.

        Raises:
            Conflict: The identity, source, fields or consent changed.
        """
        if (
            not request.confirm
            or self.manual != request.manual
            or request.stamp != self.stamp
            or request.revision != self.owner.revision
            or request.contact != self.owner.contact
            or not set(request.fields) <= self.fields.keys()
            or len(set(request.fields)) != len(request.fields)
        ):
            raise Conflict("资料或选择已变化，请重新查看可补充的项目。")


def recipient(c: DB, w: str, epoch: int, contact: str) -> Recipient:
    """Select one verified private endpoint and find fields the user has left untouched.

    Args:
        c: Read transaction on the local Yunqi database.
        w: Selected role.
        epoch: Expected active binding.
        contact: Existing private contact selected by the administrator.

    Returns:
        Internal proof for revalidation without exposing any identifiers to the browser.

    Raises:
        Problem: Inactive or ambiguous endpoint, refusal, or nothing to supplement.
    """
    bindings.binding(c, w, epoch)
    ctx = access(c, w, contact, clock())
    ctx.require("record")
    ctx.require("reference")
    t = ctx.contact
    if (
        t["kind"] != "private"
        or not t["person_id"]
        or t["private_person"] != t["person_id"]
        or not t["active"]
    ):
        raise Problem("旧关系资料只适用于本人私聊，请选择已接入的私聊。")
    aid = t["audience_id"]
    target = bindings.audience_target(c, w, aid, epoch)
    origins = rows(
        c,
        """SELECT r.umo FROM route r JOIN person_source p ON p.world_id=r.world_id
        WHERE r.world_id=? AND r.epoch=? AND r.audience_id=? AND p.id=?
        AND p.platform=? AND p.adapter=? AND p.bot_account=? AND p.account_id=? LIMIT 2""",
        (
            w,
            epoch,
            aid,
            t["person_id"],
            target.platform,
            target.adapter,
            target.bot_account,
            t["account_id"],
        ),
    )
    if (
        not t["account_id"]
        or len(origins) != 1
        or origins[0]["umo"] != t["umo"]
        or t["umo"] != f"{target.adapter}:FriendMessage:{t['account_id']}"
    ):
        raise Problem(_NO_MATCH)
    key = (w, aid, t["person_id"])
    profile = unpack(t["profile"])
    imported = rows(
        c,
        """SELECT details FROM audit WHERE world_id=? AND subject=? AND action='profile.import'""",
        (w, contact),
    )
    used = {
        field
        for item in imported
        for field, flag in unpack(item["details"]).items()
        if flag
    }
    empty = []
    if not profile.get("address_lock") and not value(
        c,
        """SELECT 1 FROM address_preference WHERE world_id=? AND audience_id=? AND person_id=?
        UNION ALL SELECT 1 FROM person_alias WHERE world_id=? AND audience_id=? AND person_id=? LIMIT 1""",
        key + key,
    ):
        empty.append("address")
    if ctx.allows("relation"):
        if not value(
            c,
            """SELECT 1 FROM relationship WHERE world_id=? AND audience_id=? AND person_id=?
            UNION ALL SELECT 1 FROM relation_evidence WHERE world_id=? AND contact_id=? LIMIT 1""",
            (*key, w, contact),
        ):
            empty.append("relation")
        if not profile.get("purpose"):
            empty.append("purpose")
    pending = tuple(k for k in empty if k not in used)
    if not pending:
        raise Problem("当前私聊没有可补充的空缺项目。")
    return Recipient(
        w,
        epoch,
        contact,
        t["revision"],
        ctx.version,
        target,
        t["account_id"],
        t["umo"],
        pending,
    )


def _database(path: Path) -> DB:
    # Immutable prevents SQLite from creating sidecars next to the source. A
    # nonempty journal is rejected before opening; its content must not be ignored.
    c = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=1)
    try:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA query_only=ON")
        c.execute("PRAGMA trusted_schema=OFF")
        c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1 << 20)
        deadline = time.monotonic() + 3
        c.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        return c
    except BaseException:
        c.close()
        raise


def _valid(record: Row, start: str, end: str, now: int) -> bool:
    first = datetime.fromisoformat(record[start])
    last = datetime.fromisoformat(record[end]) if record.get(end) else None
    return bool(
        first.tzinfo
        and first.timestamp() <= now
        and (last is None or (last.tzinfo and last.timestamp() > now))
    )


def _identity(host: DB, owner: Recipient, now: int) -> tuple[str, str, str, set[str]]:
    target = owner.target
    login = (target.adapter, target.bot_account, owner.user)
    matches = []
    identities = rows(
        host,
        """SELECT host_id,platform,account_id,native_account_id,installation_id,bot_id,payload_json
        FROM identity_bindings WHERE platform=? AND account_id=? AND native_account_id=? LIMIT 65""",
        login,
    )
    if len(identities) > 64:
        raise Problem(_NO_MATCH)
    for row in identities:
        binding = json.loads(row.pop("payload_json"))
        subject = binding["subject"]
        if (
            binding["state"] == "active"
            and not binding.get("replaced_by")
            and not binding.get("revoked_at")
            and _valid(binding, "valid_from", "expires_at", now)
            and subject["kind"] == "human"
            and subject["installation_id"] == row["installation_id"]
            and all(v and binding["principal"].get(k) == v for k, v in row.items())
        ):
            matches.append((row["installation_id"], row["bot_id"], subject["subject_id"]))
    if len(matches) != 1 or not matches[0][2]:
        raise Problem(_NO_MATCH)
    install, bot, subject = matches[0]
    # The legacy runtime identifies the adapter in "platform" and the bot's
    # signed-in account in "account_id". Neither is the private user's id.
    route_keys = set()
    candidates = rows(
        host,
        """SELECT record_json FROM conversation_routes
        WHERE json_extract(record_json,'$.scope.kind')='private'
        AND json_extract(record_json,'$.scope.platform')=?
        AND json_extract(record_json,'$.scope.account_id')=?
        AND json_extract(record_json,'$.scope.native_scope_id')=? LIMIT 257""",
        login,
    )
    if len(candidates) > 256:
        raise Problem(_NO_MATCH)
    for item in candidates:
        record = json.loads(item["record_json"])
        scope, user = record["scope"], record.get("user") or {}
        if (
            not record.get("group_id")
            and scope["installation_id"] == install
            and scope["bot_id"] == bot
            and scope["session_id"] == owner.user
            and user.get("kind") == "human"
            and user.get("installation_id") == install
            and user.get("subject_id") == subject
            and scope.get("conversation_id")
        ):
            route_keys.add(scope["conversation_id"])
    if not route_keys:
        raise Problem(_NO_MATCH)
    roles = set()
    events = rows(
        host,
        """SELECT e.record_json FROM persona_binding_events e
        WHERE json_extract(e.record_json,'$.selector.platform')=?
        AND json_extract(e.record_json,'$.selector.account_id')=?
        AND json_extract(e.record_json,'$.selector.session_id')=?
        AND NOT EXISTS(SELECT 1 FROM persona_binding_events newer
           WHERE newer.binding_id=e.binding_id AND newer.revision>e.revision)
        LIMIT 513""",
        login,
    )
    if len(events) > 512:
        raise Problem(_NO_MATCH)
    for entry in events:
        event = json.loads(entry["record_json"])
        sel, role = event["selector"], event["role"]
        if (
            not event["revoked"]
            and _valid(event, "effective_from", "effective_until", now)
            and sel["kind"] == "session"
            and sel["conversation_kind"] == "private"
            and not sel.get("group_id")
            and sel.get("user_id") in (None, "", owner.user)
            and sel["conversation_id"] in route_keys
            and sel["bot_id"] == bot
            and sel["installation_id"] == install == role["installation_id"]
            and role["kind"] == "bot"
            and role["subject_id"]
        ):
            roles.add(role["subject_id"])
    if not roles:
        raise Problem(_NO_MATCH)
    return install, bot, subject, roles


def _settings(
    config: DB, binding: tuple[str, str, str, set[str]], owner: Recipient
) -> tuple[Row, bool, str]:
    install, bot, subject, roles = binding
    # Read a fixed allow-list of operator-authored entries, never role prompts,
    # free-form notes, permissions, provider settings, or any conversation text.
    data = rows(
        config,
        """SELECT t.target_key,json_extract(t.target_json,'$.role_id') AS role,
        v.field_id,v.value_json FROM configuration_targets t
        JOIN configuration_values v USING(target_key)
        WHERE json_extract(t.target_json,'$.installation_id')=?
        AND json_extract(t.target_json,'$.bot_id')=?
        AND json_extract(t.target_json,'$.scope') IS NULL AND (
            (json_extract(t.target_json,'$.layer')='relationship'
            AND json_extract(t.target_json,'$.subject_id')=?
            AND v.field_id IN ('relationship.profile.default_nickname','relationship.profile.role_relation','relationship.profile.interaction'))
            OR (json_extract(t.target_json,'$.layer')='role'
                AND json_extract(t.target_json,'$.subject_id') IS NULL
                AND v.field_id='role.profile.name')
        ) LIMIT 513""",
        (install, bot, subject),
    )
    if len(data) > 512:
        raise Problem(_NO_MATCH)
    names, profiles = {}, {}
    for row in data:
        role = row["role"]
        if role not in roles:
            continue
        val = json.loads(row["value_json"])
        if not isinstance(val, str) or not val.strip():
            continue
        if row["field_id"] == "role.profile.name":
            if role in names:
                raise Problem(_NO_MATCH)
            names[role] = unicodedata.normalize("NFKC", val.strip())
        else:
            profiles.setdefault((role, row["target_key"]), {})[
                row["field_id"].split(".")[-1]
            ] = val.strip()
    matches = []
    manual = []
    for (role, key), profile in profiles.items():
        name = names.get(role, "")
        expected = unicodedata.normalize("NFKC", owner.target.persona_name.strip())
        if not name:
            manual.append((profile, True, key))
        elif name == expected or re.fullmatch(
            re.escape(expected) + r"\s*\([^()]{1,100}\)", name
        ):
            matches.append((profile, False, key))
    eligible = matches or (manual if len(roles) == 1 else [])
    if len(eligible) != 1:
        raise Problem(_NO_MATCH)
    return eligible[0]


def read(source: Path, owner: Recipient, activation: str = "") -> Offer:
    """Inspect fixed read-only databases of a stopped, local installation.

    Args:
        source: Old plugin data directory, never a path from an HTTP request.
        owner: Verified destination and available fields.
        activation: Fresh runtime identifier to invalidate outstanding previews.

    Returns:
        A short-lived offer with only the verified, still-empty fields.

    Raises:
        Problem: No unique match, invalid storage, or no usable settings.
    """
    base = source / "companion-7" / "installations" / "main" / "runtime"
    paths = (base / "companion-v2.sqlite3", base / "configuration" / "companion-v2.sqlite3")

    def state():
        result = []
        for p in paths:
            if not p.is_file():
                raise Problem(_MISSING)
            if p.resolve() != source.parent.resolve() / p.relative_to(source.parent):
                raise Problem(_UNSAFE)
            for suffix in ("-wal", "-journal"):
                side = p.with_name(p.name + suffix)
                if side.exists() and side.stat().st_size:
                    raise Problem(_UNSAFE)
            stat = p.stat()
            result.append((stat.st_ino, stat.st_size, stat.st_mtime_ns))
        return result

    try:
        before = state()
        with closing(_database(paths[0])) as host, closing(_database(paths[1])) as config:
            binding = _identity(host, owner, clock())
            data, manual, key = _settings(config, binding, owner)
        if state() != before:
            raise Conflict("旧资料已变化，请重新查看。")
    except (
        OSError,
        sqlite3.Error,
        TypeError,
        ValueError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        raise Problem(_UNSAFE) from None
    fields = {}
    for field, old, limit in (
        ("address", "default_nickname", 100),
        ("relation", "role_relation", 120),
        ("purpose", "interaction", 600),
    ):
        label = data.get(old, "")
        canonical = normalize(label)
        if (
            field in owner.empty
            and label
            and len(label) <= limit
            and label.isprintable()
            and not canonical.isdecimal()
            and not re.search(r"@|[<>]|\[cq:|\{\{|^/", canonical)
            and canonical
            not in {
                "未知",
                "默认",
                "未设置",
                "无",
                "none",
                "null",
                "unknown",
                "n/a",
                "用户",
            }
            and label
            not in (owner.target.bot_account, owner.user, owner.target.persona_name)
        ):
            fields[field] = label
    if not fields:
        raise Problem("此私聊的旧资料没有可补充的项目，已有设置会保留。")
    stamp = digest(
        activation,
        owner.world,
        owner.epoch,
        owner.contact,
        owner.revision,
        owner.policy,
        owner.target.key,
        owner.umo,
        key,
        manual,
        fields,
        before,
    )
    return Offer(owner, fields, stamp, manual)


def apply(c: DB, offer: Offer, request: Selection) -> Row:
    """Fill selected gaps in one existing Yunqi write transaction.

    Args:
        c: Destination transaction enclosing final checks and local writes.
        offer: Read-only source proof rebuilt after preview.
        request: Explicit field selection, revision and preview stamp.

    Returns:
        Field names and number of local updates, without private values.

    Raises:
        Conflict: Either the preview or the destination is stale.
    """
    offer.verify(request)
    target = offer.owner
    w, contact = target.world, target.contact
    if recipient(c, w, target.epoch, contact) != target:
        raise Conflict("会话或权限已变化，请重新查看资料。")
    now = clock()
    t = access(c, w, contact, now).contact
    selected = {k: offer.fields[k] for k in request.fields}
    if "address" in selected:
        people._address(
            c, t, Address(mode="custom", preferred=selected["address"]), "admin"
        )
    if "relation" in selected:
        if not people.update_relation(
            c,
            t,
            Relation(template=selected["relation"]),
            now,
            kind="transfer",
            key=digest("profile.import", w, contact),
            note="从本机旧资料补充关系名称",
        ):
            raise Conflict()
    if "purpose" in selected:
        profile = unpack(t["profile"])
        profile["purpose"] = selected["purpose"]
        c.execute(
            "UPDATE contact SET profile=? WHERE world_id=? AND id=?",
            (pack(profile), w, contact),
        )
    people.invalidate(c, w, contact, now)
    audit(
        c,
        w,
        "admin",
        "profile.import",
        contact,
        manual=int(offer.manual),
        **dict.fromkeys(selected, 1),
    )
    return {"updated": len(selected), "fields": list(selected)}


def migrate_profiles(
    c: DB,
    source: Path,
    *,
    persona_name: str,
    confirm: bool = False,
    contact: str = "",
    manual: bool = False,
    fields: tuple[str, ...] = tuple(_FIELDS),
) -> Row:
    """Inspect or apply verified matches to a local, operator-selected role.

    Args:
        c: Offline destination connection opened by Yunqi's migration service.
        source: Old plugin's data directory, not its Python package.
        persona_name: Exact, current host persona explicitly selected by the operator.
        confirm: Write only when true. The caller retains the original backup.
        contact: Optional existing destination contact id to restrict the operation.
        manual: Confirm an unnamed legacy role only for one explicitly selected contact.
        fields: Allowed setting keys for this run.

    Returns:
        Aggregate counts only. No old values, routing keys, or account identifiers.

    Raises:
        Problem: Invalid selection, unsupported installation, or inconsistent snapshot.
    """
    if (
        not persona_name
        or manual
        and not contact
        or not fields
        or not set(fields) <= _FIELDS.keys()
    ):
        raise Problem("请指定当前角色及要补充的项目。手动对应时只可指定一个私聊。")
    candidates = rows(
        c,
        """SELECT t.world_id,d.epoch,t.id FROM routed_audience d
        JOIN contact t ON t.world_id=d.world_id AND t.audience_id=d.audience_id
        JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
        WHERE d.state='active' AND d.persona_name=? AND a.kind='private' AND t.hidden=0
            AND (?='' OR t.id=?) ORDER BY t.world_id,t.id""",
        (persona_name, contact, contact),
    )
    if contact and len(candidates) != 1:
        raise Problem("请选择一个已接入的私聊。")
    report = {
        "scanned": len(candidates),
        "matched": 0,
        "manual": 0,
        "updated": 0,
        "fields": {},
    }
    for row in candidates:
        try:
            owner = recipient(c, row["world_id"], row["epoch"], row["id"])
            offer = read(source, owner)
        except Problem as exc:
            if exc.message in (_UNSAFE, _MISSING) or isinstance(exc, Conflict):
                raise
            continue
        if offer.manual:
            report["manual"] += 1
            if not manual:
                continue
        selected = [k for k in offer.fields if k in fields]
        if not selected:
            continue
        report["matched"] += 1
        for k in selected:
            report["fields"][k] = report["fields"].get(k, 0) + 1
        if confirm:
            request = Selection(
                contact=owner.contact,
                revision=owner.revision,
                fields=selected,
                manual=offer.manual,
                stamp=offer.stamp,
                confirm=True,
            )
            c.execute("SAVEPOINT local_profile")
            try:
                result = apply(c, offer, request)
            except BaseException:
                c.execute("ROLLBACK TO local_profile")
                raise
            finally:
                c.execute("RELEASE local_profile")
            report["updated"] += result["updated"]
    return report
