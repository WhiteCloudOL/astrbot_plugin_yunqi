"""Read-only limit checks for the scheduler, the usage ledger and the control panel."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from ..storage.database import DB, one, rows
from .core import FOREVER, Row, day_bounds, digest, zone
from .scopes import row_keys


def period(rule: Row, now: int) -> tuple[int, int]:
    """Anchor periods in the configured local calendar instead of fixed 24-hour offsets."""
    kind = rule["period"]
    tz = zone(rule["timezone"])
    dt = datetime.fromtimestamp(now, tz)
    if kind == "day":
        return day_bounds(now, rule["timezone"])
    if kind == "month":
        start = dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = (start + timedelta(days=32)).replace(day=1)
        return int(start.timestamp()), int(end.timestamp())
    if kind == "cycle":
        anchor = date.fromisoformat(rule["anchor"])
        days = rule["period_days"]
        begin = anchor + timedelta(days=((dt.date() - anchor).days // days) * days)
        start = datetime.combine(begin, time.min, tz)
        return int(start.timestamp()), int((start + timedelta(days=days)).timestamp())
    return 0, FOREVER


def person_key(row: Row) -> str:
    """Keep a person's aggregate distinct from the same user on another login."""
    return "person:" + digest(
        row["platform"], row["adapter"], row["bot_account"], row["account_id"]
    )


def matches(rule: Row, req: Row) -> bool:
    """Check a task discriminator after selecting applicable scope keys."""
    if (rule["metric"] == "injection") != (req["category"] == "injection"):
        return False
    return rule["dimension"] in ("global", "person") or rule["selector"] == req.get(
        rule["dimension"]
    )


def scoped_rules(c: DB, keys: list[str]) -> list[Row]:
    """Intersect all applicable levels, independently of the active persona."""
    terms = ",".join("?" for _ in keys)
    return rows(
        c,
        f"SELECT * FROM quota_rule WHERE scope IN ({terms}) ORDER BY dimension,selector",
        keys,
    )


def counter_key(rule: Row) -> str:
    """Identify the accounting window independently of edits to the cap amount."""
    return digest(
        rule["id"],
        rule["timezone"],
        rule["period"],
        rule["anchor"],
        rule["period_days"],
        rule["metric"],
        rule["selector"],
    )


def counter(c: DB, rule: Row, now: int) -> Row | None:
    """Read the period's existing counter without opening a new account."""
    start, _ = period(rule, now)
    return one(
        c,
        "SELECT * FROM quota_bucket WHERE scope_key=? AND period_start=?",
        (counter_key(rule), start),
    )


def blocked(
    c: DB, w: str, contact: Row, modules: list[str], now: int, model: str = ""
) -> bool:
    """Stop known exhausted calls. Provider resolution and exact reservation still run later."""
    if not modules:
        return False
    scopes = row_keys(contact)
    if contact.get("account_id") and len(scopes) >= 3:
        scopes.append(person_key(contact))
    keys = {"category": "plugin", "model": model}
    for rule in scoped_rules(c, scopes):
        if rule["cap"] is None or rule["mode"] == "notify":
            continue
        if not any(matches(rule, {**keys, "module": m}) for m in modules):
            continue
        if rule["cap"] == 0 or rule["mode"] == "strict":
            return True
        if rule["period"] != "call":
            b = counter(c, rule, now)
            if b and b["used"] + b["reserved"] >= rule["cap"]:
                return True
    return False
