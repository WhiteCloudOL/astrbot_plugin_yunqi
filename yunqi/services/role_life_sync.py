"""Durable, role-owned facts for the optional versioned memory contract."""

from __future__ import annotations

from typing import Any

from ..domain.core import Row, Target, digest, pack, unpack
from ..domain.policy import settings
from ..storage.database import DB, one, rows, value
from .air import SENSITIVE

_NO_RETRY = 253402300799  # End of year 9999 in Unix seconds.


def enabled(c: DB) -> bool:
    """Read the current installation permission, including older preferences."""
    return bool(
        value(
            c,
            """SELECT json_extract(settings,'$.enabled')=1
               AND coalesce(json_extract(settings,'$.yunjian_enabled'),1)=1
               AND coalesce(json_extract(settings,'$.role_life_memory'),1)=1
               FROM install_preferences ORDER BY revision DESC LIMIT 1""",
        )
    )


def discover(c: DB, now: int) -> None:
    """Seed recently completed sources; triggers retain later edits and new records."""
    if not enabled(c):
        return
    c.execute(
        """INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id)
           SELECT world_id,'event',id FROM life_event e
           WHERE status='finished' AND visibility IN ('character','public') AND ends_at BETWEEN ? AND ?
             AND EXISTS(SELECT 1 FROM platform_enabled p WHERE p.world_id=e.world_id)
             AND NOT EXISTS (SELECT 1 FROM role_life_sync s WHERE s.world_id=e.world_id AND s.kind='event' AND s.local_id=e.id)
           ORDER BY ends_at DESC LIMIT 32""",
        (now - 86400, now),
    )
    c.execute(
        """INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id)
           SELECT world_id,'work',id FROM asset a
           WHERE visibility IN ('public','character') AND source IN ('generate','edit') AND contact_id IS NULL AND created_at BETWEEN ? AND ?
             AND EXISTS(SELECT 1 FROM platform_enabled p WHERE p.world_id=a.world_id)
             AND NOT EXISTS (SELECT 1 FROM role_life_sync s WHERE s.world_id=a.world_id AND s.kind='work' AND s.local_id=a.id)
           ORDER BY created_at DESC LIMIT 32""",
        (now - 86400, now),
    )
    c.execute(
        """INSERT OR IGNORE INTO role_life_sync(world_id,kind,local_id)
           SELECT world_id,'diary',id FROM life_note n
           WHERE kind='diary' AND at BETWEEN ? AND ?
             AND EXISTS (SELECT 1 FROM diary_fact d WHERE d.world_id=n.world_id AND d.note_id=n.id)
             AND EXISTS(SELECT 1 FROM platform_enabled p WHERE p.world_id=n.world_id)
             AND NOT EXISTS (SELECT 1 FROM role_life_sync s WHERE s.world_id=n.world_id AND s.kind='diary' AND s.local_id=n.id)
           ORDER BY at DESC LIMIT 32""",
        (now - 86400, now),
    )


def fact(c: DB, source: Row, timezone: str, now: int) -> Row | None:
    """Project only completed, role-owned facts within their original visibility."""
    kind, key = source["kind"], (source["world_id"], source["local_id"])
    location = ""
    extra = {}
    if kind == "event":
        r = one(
            c,
            """SELECT * FROM life_event WHERE world_id=? AND id=? AND status='finished'
               AND visibility IN ('character','public')""",
            key,
        )
        if not r or not r["ends_at"] or r["ends_at"] > now:
            return None
        title, at, visibility = r["milestone"], r["ends_at"], r["visibility"]
        summary = r["facts"] or f"我完成了活动「{title}」。"
        location = unpack(r["detail"]).get("location", "")
        extra = {"start_at": r["starts_at"], "end_at": at}
    elif kind == "work":
        r = one(
            c,
            """SELECT * FROM asset WHERE world_id=? AND id=? AND visibility IN ('public','character')
               AND source IN ('generate','edit') AND contact_id IS NULL""",
            key,
        )
        if not r or r["created_at"] > now:
            return None
        detail = unpack(r["detail"])
        if detail.get("restricted") and not (
            r["visibility"] == "character"
            and r["event_id"]
            and detail.get("scene", {}).get("role_work") is True
        ):
            return None
        if r["event_id"]:
            event = one(
                c,
                """SELECT * FROM life_event WHERE world_id=? AND id=? AND status='finished'
                   AND visibility IN ('public','character') AND ends_at<=?""",
                (key[0], r["event_id"], now),
            )
            if not event or (
                r["visibility"] == "public" and event["visibility"] != "public"
            ):
                return None
            location = unpack(event["detail"]).get("location", "")
        title, at, visibility = r["title"], r["created_at"], r["visibility"]
        description = detail.get("description", "")
        summary = f"我完成了作品「{title}」。{description}"
    else:
        r = one(
            c,
            "SELECT * FROM life_note WHERE world_id=? AND id=? AND kind='diary'",
            key,
        )
        if not r or r["at"] > now or (r["expires_at"] and r["expires_at"] <= now):
            return None
        events = rows(
            c,
            """SELECT e.milestone,e.facts,e.visibility FROM diary_fact d
               JOIN life_event e ON e.world_id=d.world_id AND e.id=d.event_id
               WHERE d.world_id=? AND d.note_id=? AND e.status='finished'
                 AND e.visibility IN ('character','public') AND e.ends_at<=?
                 AND e.revision=d.event_version ORDER BY e.ends_at DESC,e.id DESC LIMIT 30""",
            (*key, now),
        )
        if not events:
            return None
        # Diary text can include private reflection. Only sync its still-valid
        # confirmed source activity facts, never the original free-form body.
        title, at = "生活日记", r["at"]
        visibility = "character"
        # Preserve the most recent outcomes, then restore chronological order.
        # A partial event could lose a cancellation or the outcome of a setback.
        summary = "我在日记中回顾了："
        remaining = 2000 - len(summary)
        entries = []
        for e in events:
            entry = e["milestone"] + ("：" + e["facts"] if e["facts"] else "")
            if len(entry) > remaining:
                break
            entries.append(entry)
            remaining -= len(entry) + 1
        if not entries:
            return None
        summary += "；".join(reversed(entries))
    text = (title, summary, location)
    if not all(isinstance(s, str) for s in text) or any(
        SENSITIVE.search(s) or any(x in s for x in ("[CQ:", "<tool", "<think", "@"))
        for s in text
    ):
        return None
    if (
        not title.strip()
        or not summary.strip()
        or at <= 0
        or len(title) > 120
        or len(location) > 120
        or len(summary) > 2000
    ):
        return None
    return {
        "source_id": source["source_id"] or digest("role-life", key[0], kind, key[1]),
        "kind": kind,
        "visibility": visibility,
        "occurred_at": at,
        "timezone": timezone,
        "title": title,
        "summary": summary,
        "location": location,
        **extra,
    }


def prepare(c: DB, identity: Any, now: int) -> Row | None:
    """Durably prepare one revision before network I/O, or defer an unavailable source."""
    if not enabled(c):
        return None
    item = one(
        c,
        """SELECT r.* FROM role_life_sync r WHERE r.next_at<=? AND r.suppressed=0
           AND EXISTS (SELECT 1 FROM platform_enabled p JOIN instance_binding b USING(world_id)
             WHERE p.world_id=r.world_id AND b.bound_adapter IN ('',p.adapter)
             AND p.adapter=coalesce(json_extract(r.role,'$.adapter_id'),p.adapter))
           ORDER BY r.next_at,r.world_id,r.kind,r.local_id LIMIT 1""",
        (now,),
    )
    if not item:
        return None
    key = (item["world_id"], item["kind"], item["local_id"])
    if item["state"] == "revoked":
        # Contract v1 keeps a permanent tombstone, even after a local edit.
        # Move it beyond the due queue instead of retrying it on every scan.
        c.execute(
            "UPDATE role_life_sync SET next_at=? WHERE world_id=? AND kind=? AND local_id=?",
            (_NO_RETRY, *key),
        )
        return {"skip": True}
    w = key[0]
    # Time passing does not fire the SQLite triggers for edits. Wake up when
    # a future diary becomes eligible or an already shared one expires.
    recheck = now + 86400
    if item["kind"] == "diary":
        note = one(
            c, "SELECT at, expires_at FROM life_note WHERE world_id=? AND id=?", (w, key[2])
        )
        if note:
            for stamp in (note["at"], note["expires_at"]):
                if stamp and now < stamp < recheck:
                    recheck = stamp
    old_role = unpack(item["role"])
    b = one(c, "SELECT * FROM instance_binding WHERE world_id=?", (w,))
    role = None
    payload = None
    if b and b["state"] in ("active", "paused", "review"):
        # Withdraw deleted, private or expired sources with the recorded
        # owner even if that identity has since disappeared. Only new writes
        # need a live persona and account.
        _, cfg = settings(c, w, adapter=old_role.get("adapter_id") or b["bound_adapter"])
        denied = unpack(value(c, "SELECT permits FROM control WHERE id=1")).get("deny", [])
        if (
            not b["group_key"]
            and "memory" in cfg.features
            and "memory" not in cfg.denied
            and "memory" not in denied
        ):
            payload = fact(c, item, cfg.timezone, now)
        if payload:
            target = Target.from_row(b)
            person = identity.personas.get(target.persona_name)
            if (
                b["state"] != "active"
                or not identity.inventoried
                or identity.source != target.host_key
                or not person
                or not person.reliable
                or person.key != target.persona_key
            ):
                c.execute(
                    "UPDATE role_life_sync SET next_at=? WHERE world_id=? AND kind=? AND local_id=?",
                    (now + 300, *key),
                )
                return {"skip": True}
            # Migration 016 retained the old adapter in a persona home's revision.
            # Keep previously synced facts on their original login.
            account = bool(b["bound_adapter"]) or old_role.get("scope") == "bot"
            role = {
                "persona_name": target.persona_name,
                "persona_key": target.persona_key,
                "source_world": w,
                "scope": "bot" if account else "persona",
            }
            if account:
                if not identity.current(target):
                    c.execute(
                        "UPDATE role_life_sync SET next_at=? WHERE world_id=? AND kind=? AND local_id=?",
                        (now + 300, *key),
                    )
                    return {"skip": True}
                role.update(
                    platform_id=target.platform,
                    adapter_id=target.adapter,
                    bot_id=target.bot_account,
                )
            # A source cannot silently become another persona's fact after a
            # rebind or account replacement. Renames keep the same key.
            if old_role and any(
                role.get(field) != old_role.get(field)
                for field in ("persona_key", "scope", "platform_id", "adapter_id", "bot_id")
            ):
                payload = None

    source_id = item["source_id"] or digest("role-life", w, key[1], key[2])
    if payload:
        action = "write"
        fingerprint = digest(role, payload)
    elif old_role and item["revision"]:
        role = old_role
        action = "revoke"
        fingerprint = digest(action, role, source_id)
    else:
        c.execute(
            """UPDATE role_life_sync SET state='local',next_at=?
               WHERE world_id=? AND kind=? AND local_id=?""",
            (recheck, *key),
        )
        return {"skip": True}

    unchanged = item["fingerprint"] == fingerprint
    if unchanged and item["state"] in ("synced", "blocked"):
        c.execute(
            "UPDATE role_life_sync SET next_at=? WHERE world_id=? AND kind=? AND local_id=?",
            (recheck, *key),
        )
        return {"skip": True}
    revision = item["revision"] if unchanged else item["revision"] + 1
    attempts = item["attempts"] if unchanged else 0
    c.execute(
        """UPDATE role_life_sync SET source_id=?,revision=?,role=?,fingerprint=?,action=?,
           state='pending',attempts=?,next_at=? WHERE world_id=? AND kind=? AND local_id=?""",
        (source_id, revision, pack(role), fingerprint, action, attempts, now + 60, *key),
    )
    return {
        **item,
        "source_id": source_id,
        "revision": revision,
        "role": role,
        "action": action,
        "recheck": recheck,
        "attempts": attempts,
        "fact": {**payload, "revision": revision} if payload else None,
    }


def current(c: DB, item: Row) -> bool:
    """Reject a dispatch whose local source changed after preparation."""
    valid = enabled(c) and bool(
        value(
            c,
            """SELECT 1 FROM role_life_sync r WHERE world_id=? AND kind=? AND local_id=?
           AND EXISTS(SELECT 1 FROM platform_enabled p WHERE p.world_id=r.world_id
             AND p.adapter=coalesce(json_extract(r.role,'$.adapter_id'),p.adapter))
            AND revision=? AND generation=? AND action=? AND state='pending' AND suppressed=0""",
            (
                item["world_id"],
                item["kind"],
                item["local_id"],
                item["revision"],
                item["generation"],
                item["action"],
            ),
        )
    )
    if not valid or item["action"] == "revoke":
        return valid
    # A platform change can alter a persona's effective settings without
    # touching its source. Withdrawals still belong to the recorded owner.
    _, cfg = settings(c, item["world_id"], adapter=item["role"].get("adapter_id", ""))
    denied = unpack(value(c, "SELECT permits FROM control WHERE id=1")).get("deny", [])
    return (
        "memory" in cfg.features and "memory" not in cfg.denied and "memory" not in denied
    )


def settle(c: DB, item: Row, result: Row, now: int) -> None:
    """Acknowledge only a validated receipt for the prepared, unchanged revision."""
    key = (
        item["world_id"],
        item["kind"],
        item["local_id"],
        item["revision"],
        item["generation"],
    )
    status = result.get("status")
    disposition = result.get("disposition")
    receipt = result.get("receipt")
    valid = (
        status == "ok"
        and type(result.get("revision")) is int
        and result["revision"] == item["revision"]
        and isinstance(receipt, str)
        and 0 < len(receipt) <= 256
        and disposition
        in (
            ("created", "updated", "duplicate")
            if item["action"] == "write"
            else ("revoked", "duplicate")
        )
    )
    if valid:
        state = "synced" if item["action"] == "write" else "revoked"
        attempts, due = 0, item["recheck"] if state == "synced" else _NO_RETRY
    elif status == "unavailable" and result.get("reason") == "withdrawn":
        state, attempts, due = "revoked", 0, _NO_RETRY
    elif (
        status in ("conflict", "stale", "invalid")
        or status == "unavailable"
        and result.get("reason") == "unknown_source"
    ):
        state, attempts, due = "blocked", item["attempts"], item["recheck"]
    else:
        attempts = item["attempts"] + 1
        state, due = (
            "pending",
            min(item["recheck"], now + min(21600, 300 * 2 ** min(attempts - 1, 7))),
        )
    c.execute(
        """UPDATE role_life_sync SET state=?,receipt=?,attempts=?,next_at=?
           WHERE world_id=? AND kind=? AND local_id=? AND revision=? AND generation=?
           AND state='pending' AND suppressed=0""",
        (state, receipt if valid else item["receipt"], attempts, due, *key),
    )
