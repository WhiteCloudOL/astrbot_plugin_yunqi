"""Meter provider observations separately from injection estimates and host aggregates."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from ..domain.core import Conflict, Problem, Row, uid, zone
from ..domain.limits import counter, counter_key, matches, period
from ..domain.policy import SUPPORTED_CONTACTS, settings
from ..domain.settings import Form, Short, Title
from ..storage.database import DB, audit, changed, need, one, rows

MAX = 10**13


class BudgetExceeded(Problem):
    """No provider call has been made."""

    def __init__(self, reason: str = "已达到用量限制，普通聊天仍可用。"):
        super().__init__(reason, 429)


class Quota(Form):
    id: Short = ""
    revision: int = 0
    dimension: Literal[
        "global", "world", "module", "model", "contact", "person", "group", "member"
    ]
    selector: Short = ""
    period: Literal["day", "month", "cycle", "total", "call"] = "day"
    metric: Literal["total", "uncached", "output", "injection"] = "total"
    cap: int | None = Field(default=None, ge=0, le=MAX)
    mode: Literal["strict", "estimate", "notify"] = "estimate"
    period_days: int = Field(default=30, ge=1, le=3660)
    anchor: Title = "2026-01-01"
    timezone: Title = "Asia/Shanghai"

    @model_validator(mode="after")
    def _check(self):
        zone(self.timezone)
        date.fromisoformat(self.anchor)
        if self.dimension not in ("global", "world") and not self.selector:
            raise Problem("请选择明确的限额对象。")
        if self.dimension in ("global", "world"):
            self.selector = ""
        if self.period != "cycle":
            self.anchor = "2026-01-01"
        return self


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached: int | None = None
    cache_state: str = "unknown"
    cache_write: int | None = None
    reasoning: int | None = None
    units: float | None = None
    output_cached: int | None = None

    def complete(self, previous: Usage | None) -> Usage:
        """Fill missing fields from an earlier snapshot of this same invocation.

        Args:
            previous: Earlier cumulative report from the current response stream.

        Returns:
            A single observation without summing snapshots or double-counting cache reads.
        """
        if previous is None:
            return self
        total = (
            self.input_tokens if self.input_tokens is not None else previous.input_tokens
        )
        same_input = total == previous.input_tokens
        output = (
            self.output_tokens if self.output_tokens is not None else previous.output_tokens
        )
        cached, state = self.cached, self.cache_state
        if same_input and cached is None and state == "unknown":
            cached, state = previous.cached, previous.cache_state
        return Usage(
            total,
            output,
            cached,
            state,
            self.cache_write
            if self.cache_write is not None or not same_input
            else previous.cache_write,
            self.reasoning if self.reasoning is not None else previous.reasoning,
            self.units if self.units is not None else previous.units,
            self.output_cached
            if self.output_cached is not None or output != previous.output_tokens
            else previous.output_cached,
        )


@dataclass(frozen=True)
class Call:
    world: str
    module: str
    provider: str
    model: str
    started: int
    estimate: int
    output: int = 0
    contact: str = ""
    category: str = "plugin"
    version: int = 0
    trace: str = ""
    bounded: bool = False


def _get(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _number(x: Any) -> int | None:
    return x if type(x) is int and 0 <= x <= MAX else None


def normalize_usage(resp: Any) -> Usage:
    """Prefer host totals and keep the evidence for a cache miss distinct from defaults.

    Args:
        resp: Host response or an equivalent mapping supplied by an adapter.

    Returns:
        Input includes cache reads and writes once. Reasoning is an output detail.
    """
    usage = _get(resp, "usage")
    raw_response = _get(resp, "raw_completion")
    raw = _get(raw_response, "usage")
    if raw is None:
        # AstrBot also accepts gateways that put usage on the first choice.
        # These can leave the response's normalized TokenUsage at its defaults.
        choices = _get(raw_response, "choices")
        if isinstance(choices, (list, tuple)) and choices:
            raw = _get(choices[0], "usage")
    if raw is None and any(
        _get(usage, key) is not None
        for key in (
            "input_tokens",
            "output_tokens",
            "prompt_tokens",
            "completion_tokens",
            "prompt_cache_hit_tokens",
        )
    ):
        raw = usage
    metadata = _get(raw_response, "usage_metadata") or _get(resp, "usage_metadata")
    other = _number(_get(usage, "input_other"))
    cached = _number(_get(usage, "input_cached"))
    total = _number(_get(usage, "input"))
    if total is None and other is not None:
        total = other + (cached or 0)
    output = _number(_get(usage, "output"))
    if not total and not output:
        total = output = None
    details = _get(raw, "prompt_tokens_details") or _get(raw, "input_tokens_details")
    origin = [
        _get(raw, "prompt_cache_hit_tokens"),
        _get(details, "cached_tokens"),
        _get(raw, "cache_read_input_tokens"),
        _get(metadata, "cached_content_token_count"),
    ]
    reported = next((n for n in origin if _number(n) is not None), None)
    write = _number(_get(raw, "cache_creation_input_tokens"))
    miss = _number(_get(raw, "prompt_cache_miss_tokens"))
    if not total:
        raw_total = _number(_get(raw, "prompt_tokens"))
        if raw_total is None:
            raw_total = _number(_get(raw, "input_tokens"))
            if raw_total is not None:
                # Anthropic raw input excludes cache reads and creation; the host
                # has already included both in TokenUsage.input.
                raw_total += (_number(_get(raw, "cache_read_input_tokens")) or 0) + (
                    write or 0
                )
        if raw_total is None and reported is not None and miss is not None:
            raw_total = reported + miss
        if raw_total is None:
            raw_total = _number(_get(metadata, "prompt_token_count"))
            if raw_total is not None:
                raw_total += _number(_get(metadata, "tool_use_prompt_token_count")) or 0
        if raw_total is not None:
            total = _number(raw_total)
    if not output:
        raw_output = _number(_get(raw, "completion_tokens"))
        if raw_output is None:
            raw_output = _number(_get(raw, "output_tokens"))
        if raw_output is None:
            raw_output = _number(_get(metadata, "candidates_token_count"))
            if raw_output is not None:
                raw_output += _number(_get(metadata, "thoughts_token_count")) or 0
        if raw_output is not None:
            output = _number(raw_output)
    # TokenUsage.input_cached defaults to zero, including after conversion to a
    # mapping. Only a native cache field proves an actual zero.
    hit = reported if reported is not None else cached or None
    if hit is None and total is not None and miss is not None and miss <= total:
        hit = total - miss
    if total is None or (
        hit is not None and (hit > total or (miss is not None and hit + miss != total))
    ):
        hit = None
    state = (
        "reported"
        if hit is not None
        else "unsupported"
        if _get(resp, "cache_supported") is False
        else "unknown"
    )
    reasoning = _get(
        _get(raw, "completion_tokens_details") or _get(raw, "output_tokens_details"),
        "reasoning_tokens",
    )
    if reasoning is None:
        reasoning = _get(metadata, "thoughts_token_count")
    completion = _get(raw, "completion_tokens_details") or _get(
        raw, "output_tokens_details"
    )
    reported_output = next(
        (
            x
            for x in (
                _get(completion, "cached_tokens"),
                _get(raw, "output_cache_hit_tokens"),
                _get(raw, "cache_read_output_tokens"),
            )
            if _number(x) is not None
        ),
        None,
    )
    if output is None or (reported_output is not None and reported_output > output):
        reported_output = None
    return Usage(
        total,
        output,
        hit,
        state,
        write,
        _number(reasoning),
        output_cached=reported_output,
    )


def _amount(item: Row, metric: str, estimate: bool = False) -> int:
    if metric == "injection":
        return item["estimate"] or 0
    inp = item.get("input_tokens") or 0
    out = item.get("output_tokens") or 0
    if estimate:
        inp = max(inp, item.get("estimate") or 0)
        out = max(out, item.get("output_bound") or 0)
    return {
        "total": inp + out,
        "output": out,
        "uncached": max(0, inp - (item.get("cached") or 0)),
    }[metric]


def _bucket(c: DB, rule: Row, now: int) -> Row:
    start, end = period(rule, now)
    scope = counter_key(rule)
    existing = counter(c, rule, now)
    if existing:
        return existing
    key = uid()
    c.execute(
        "INSERT INTO quota_bucket VALUES(?,?,?,?,0,0)", (key, scope, start, rule["cap"])
    )
    # Seed from pre-existing usage when enabling/changing a limit mid-period.
    args: list = [start, end]
    where = "started_at>=? AND started_at<? AND category IN ('plugin','trial','injection') AND state!='released'"
    if rule["world_id"]:
        where += " AND world_id=?"
        args.append(rule["world_id"])
    used, held = 0, 0
    for raw in c.execute("SELECT * FROM usage_request WHERE " + where, args):
        item = dict(raw)
        if matches(rule, item):
            if item["state"] == "settled":
                used += _amount(item, rule["metric"])
            else:
                amount = _amount(item, rule["metric"], True)
                held += amount
                c.execute(
                    "INSERT OR IGNORE INTO quota_hold VALUES(?,?,?,?)",
                    (item["id"], key, amount, rule["metric"]),
                )
    c.execute("UPDATE quota_bucket SET used=?,reserved=? WHERE id=?", (used, held, key))
    return need(c, "SELECT * FROM quota_bucket WHERE id=?", (key,))


def save_quota(c: DB, w: str, form: Quota, now: int, *, remove: bool = False) -> str:
    """Preserve past spend; a revised cap never resets the matching counter."""
    world = None if form.dimension == "global" else w
    if form.dimension in ("member", "contact"):
        t = need(
            c,
            f"SELECT * FROM {SUPPORTED_CONTACTS} WHERE world_id=? AND id=? AND hidden=0",
            (w, form.selector),
        )
        if form.dimension == "member" and (
            not t["person_id"]
            or not one(
                c,
                "SELECT 1 FROM audience WHERE world_id=? AND id=? AND kind='group'",
                (w, t["audience_id"]),
            )
        ):
            raise Problem("请选择具体群成员。")
    if form.dimension == "person":
        need(
            c,
            "SELECT 1 FROM person_source WHERE world_id=? AND id=? AND platform!='webchat'",
            (w, form.selector),
        )
    if form.dimension == "group":
        need(
            c,
            f"""SELECT 1 FROM {SUPPORTED_CONTACTS} t JOIN audience a
            ON a.world_id=t.world_id AND a.id=t.audience_id
            WHERE t.world_id=? AND t.id=? AND a.kind='group' AND t.person_id IS NULL""",
            (w, form.selector),
        )
    ident = form.id or uid()
    if form.id:
        old = need(
            c, "SELECT * FROM quota_rule WHERE id=? AND world_id IS ?", (ident, world)
        )
        if form.revision != old["revision"] or (form.dimension, form.selector) != (
            old["dimension"],
            old["selector"],
        ):
            raise Conflict()
        # A later return to a former period must include calls made while it was disabled.
        if remove or counter_key(old) != counter_key(form.model_dump()):
            c.execute(
                "UPDATE quota_bucket SET scope_key=? WHERE scope_key=?",
                ("retired:" + uid(), counter_key(old)),
            )
        changed(
            c.execute(
                "DELETE FROM quota_rule WHERE id=? AND revision=?", (ident, form.revision)
            )
        )
    if not remove:
        c.execute(
            "INSERT INTO quota_rule VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                ident,
                world,
                form.dimension,
                form.selector,
                form.metric,
                form.period,
                form.period_days,
                form.anchor,
                form.timezone,
                form.cap,
                form.mode,
                form.revision + 1,
            ),
        )
        if form.period != "call":
            b = _bucket(c, need(c, "SELECT * FROM quota_rule WHERE id=?", (ident,)), now)
            c.execute(
                "UPDATE quota_bucket SET max_tokens=? WHERE id=?", (form.cap, b["id"])
            )
    if world:
        c.execute(
            "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
            (w,),
        )
    else:
        c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
    audit(c, world, "admin", "quota.remove" if remove else "quota.save", ident)
    return ident


def reserve(c: DB, call: Call, ident: str = "") -> str:
    """Intersect all applicable limits in one write transaction. NULL and zero are distinct."""
    ident = ident or uid()
    t = (
        need(
            c,
            f"SELECT audience_id,person_id FROM {SUPPORTED_CONTACTS} WHERE world_id=? AND id=?",
            (call.world, call.contact),
        )
        if call.contact
        else {}
    )
    req = {
        "world_id": call.world,
        "module": call.module,
        "model": call.model,
        "contact_id": call.contact or None,
        "estimate": call.estimate,
        "output_bound": call.output,
        "category": call.category,
        **t,
    }
    holds = []
    if call.category != "host":
        rules = rows(
            c,
            "SELECT * FROM quota_rule WHERE world_id IS NULL OR world_id=?",
            (call.world,),
        )
        for rule in rules:
            if not matches(rule, req):
                continue
            cap = rule["cap"]
            cost = _amount(req, rule["metric"], True)
            b = None if rule["period"] == "call" else _bucket(c, rule, call.started)
            if cap is not None:
                remaining = cap - ((b["used"] + b["reserved"]) if b else 0)
                if cap == 0 or (
                    rule["mode"] != "notify" and (remaining <= 0 or cost > remaining)
                ):
                    raise BudgetExceeded()
                if rule["mode"] == "strict" and not call.bounded:
                    raise BudgetExceeded(
                        "当前服务无法保证输入、输出及内部重试的上界，已按硬限制阻止调用。"
                    )
            if b:
                holds.append((ident, b["id"], cost, rule["metric"]))
    day = (
        datetime.fromtimestamp(call.started, zone(settings(c, call.world)[1].timezone))
        .date()
        .isoformat()
    )
    c.execute(
        """INSERT INTO usage_request(id,world_id,audience_id,module,provider_id,model,started_at,state,contact_id,
            person_id,category,estimate,output_bound,template_version,trace,local_day) VALUES(?,?,?,?,?,?,?,'reserved',?,?,?,?,?,?,?,?)""",
        (
            ident,
            call.world,
            t.get("audience_id"),
            call.module,
            call.provider,
            call.model,
            call.started,
            call.contact or None,
            t.get("person_id"),
            call.category,
            call.estimate,
            call.output,
            call.version,
            call.trace or None,
            day,
        ),
    )
    for hold in holds:
        c.execute(
            "UPDATE quota_bucket SET reserved=reserved+? WHERE id=?", (hold[2], hold[1])
        )
        c.execute("INSERT INTO quota_hold VALUES(?,?,?,?)", hold)
    return ident


def settle(
    c: DB,
    ident: str,
    usage: Usage | None,
    latency: int,
    error: str = "",
    *,
    reconcile: bool = False,
    release: bool = False,
) -> None:
    """Idempotently settle a physical call. Keep uncertain reservations frozen for reconciliation."""
    req = need(c, "SELECT * FROM usage_request WHERE id=?", (ident,))
    if req["state"] != ("unknown" if reconcile else "reserved"):
        return
    measure = usage or Usage()
    data = {**req, **asdict(measure)}
    inp, out = measure.input_tokens, measure.output_tokens
    known = (inp is not None and out is not None) or req["category"] == "injection"
    state = "released" if release else "settled" if known else "unknown"
    _, cfg = settings(c, req["world_id"])
    rate = cfg.prices.get(req["model"])
    cost = None
    if rate and measure.units is not None and rate.unit is not None:
        cost = round(rate.unit * measure.units, 8)
    elif (
        rate
        and known
        and inp is not None
        and out is not None
        and rate.input is not None
        and rate.output is not None
    ):
        if rate.cached is None or measure.cached is not None:
            cached = measure.cached or 0
            cost = round(
                (
                    (inp - cached) * rate.input
                    + cached * (rate.cached if rate.cached is not None else rate.input)
                    + out * rate.output
                )
                / 1e6,
                8,
            )
    c.execute(
        """UPDATE usage_request SET state=?,input_tokens=?,output_tokens=?,cached=?,cache_state=?,cache_write=?,
       reasoning=?,latency=?,error=?,units=?,cost=?,output_cached=? WHERE id=?""",
        (
            state,
            inp,
            out,
            measure.cached,
            measure.cache_state,
            measure.cache_write,
            measure.reasoning,
            latency,
            error or None,
            measure.units,
            cost,
            measure.output_cached,
            ident,
        ),
    )
    if state == "unknown":
        for h in rows(c, "SELECT * FROM quota_hold WHERE request_id=?", (ident,)):
            extra = _amount(data, h["metric"], True) - h["reserved"]
            if extra > 0:
                c.execute(
                    "UPDATE quota_bucket SET reserved=reserved+? WHERE id=?",
                    (extra, h["bucket_id"]),
                )
                c.execute(
                    "UPDATE quota_hold SET reserved=reserved+? WHERE request_id=? AND bucket_id=?",
                    (extra, ident, h["bucket_id"]),
                )
    else:
        for h in rows(c, "SELECT * FROM quota_hold WHERE request_id=?", (ident,)):
            used = 0 if release else _amount(data, h["metric"])
            c.execute(
                "UPDATE quota_bucket SET reserved=reserved-?,used=used+? WHERE id=?",
                (h["reserved"], used, h["bucket_id"]),
            )
        c.execute("DELETE FROM quota_hold WHERE request_id=?", (ident,))
    day = (
        req["local_day"]
        or datetime.fromtimestamp(req["started_at"], zone(cfg.timezone)).date().isoformat()
    )
    if reconcile:
        c.execute(
            """UPDATE daily_usage SET missing=max(0,missing-1),known_input=max(0,known_input-?),
                 known_output=max(0,known_output-?),verified_input=max(0,verified_input-?),cached=max(0,cached-?)
                 WHERE world_id=? AND day=? AND category=? AND module=? AND model=?""",
            (
                req["input_tokens"] or 0,
                req["output_tokens"] or 0,
                (req["input_tokens"] or 0) if req["cached"] is not None else 0,
                req["cached"] or 0,
                req["world_id"],
                day,
                req["category"],
                req["module"],
                req["model"],
            ),
        )
    c.execute(
        """INSERT INTO daily_usage VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(world_id,day,category,module,model)
       DO UPDATE SET requests=requests+excluded.requests,known_input=known_input+excluded.known_input,known_output=known_output+excluded.known_output,
       verified_input=verified_input+excluded.verified_input,cached=cached+excluded.cached,missing=missing+excluded.missing""",
        (
            req["world_id"],
            day,
            req["category"],
            req["module"],
            req["model"],
            int(not reconcile),
            inp or 0,
            out or 0,
            (inp or 0) if measure.cached is not None else 0,
            measure.cached or 0,
            int(state == "unknown"),
        ),
    )
    if reconcile:
        audit(c, req["world_id"], "admin", "quota.reconcile", ident)


def quotas(c: DB, w: str, now: int) -> list[Row]:
    """Show a scope once, preserving unbounded, in-flight and cumulative values separately."""
    result = []
    for r in rows(
        c,
        "SELECT * FROM quota_rule WHERE world_id IS NULL OR world_id=? ORDER BY dimension,selector",
        (w,),
    ):
        start, end = period(r, now)
        b = counter(c, r, now) or {"used": 0, "reserved": 0}
        cap = r["cap"]
        remain = None if cap is None else max(0, cap - b["used"] - b["reserved"])
        label = r["selector"]
        if r["dimension"] in ("contact", "member", "group"):
            label = one(
                c,
                """SELECT coalesce(nullif(json_extract(t.profile,'$.label'),''),t.name) AS label,d.platform
                FROM contact t LEFT JOIN audience_endpoint d USING(world_id,audience_id)
                WHERE t.world_id=? AND t.id=? AND t.hidden=0""",
                (w, r["selector"]),
            )
            if label and label["platform"] == "webchat":
                continue
            label = (label or {}).get("label") or "已移除"
        elif r["dimension"] == "person":
            account = one(
                c,
                "SELECT account_id,platform FROM person_source WHERE world_id=? AND id=?",
                (w, r["selector"]),
            )
            if account and account["platform"] == "webchat":
                continue
            label = "••" + str((account or {}).get("account_id") or "")[-4:]
        result.append(
            {
                **r,
                "label": label,
                "start": start,
                "end": end,
                "remaining": remain,
                "used": b["used"],
                "reserved": b["reserved"],
                "warning": max(
                    (
                        x
                        for x in (80, 95, 100)
                        if cap and (b["used"] + b["reserved"]) * 100 >= x * cap
                    ),
                    default=0,
                ),
            }
        )
    return result


def report(
    c: DB, w: str, start: int, end: int, filters: Row, *, after: str = "", limit: int = 30
) -> Row:
    """Calculate rates only over verifiable inputs. Filters are exact scoped identities."""
    where = ["world_id=?", "started_at>=?", "started_at<?"]
    args: list = [w, start, end]
    for key in (
        "module",
        "model",
        "category",
        "contact_id",
        "audience_id",
        "person_id",
        "state",
    ):
        if filters.get(key):
            where.append(f"{key}=?")
            args.append(filters[key])
    if filters.get("failure"):
        where.append("error IS NOT NULL AND error<>'cancelled'")
    sql = " AND ".join(where)
    totals = {}
    if not after:
        totals = need(
            c,
            f"""SELECT count(*) AS requests,sum(input_tokens) AS input,sum(output_tokens) AS output,
             sum(cached) AS cached,sum(CASE WHEN cached IS NOT NULL THEN input_tokens END) AS verified,
             sum(input_tokens-cached) AS uncached,sum(cache_write) AS cache_write,sum(reasoning) AS reasoning,
             sum(output_cached) AS output_cached,count(output_cached) AS output_cache_reported,
             sum(cached=0) AS zero_hits,sum(cached=0 AND input_tokens>=1024) AS long_zero,
             count(cached) AS verified_requests,
             sum(cached IS NULL AND category!='injection') AS missing_cache,sum(cache_state='unsupported') AS unsupported,
             sum(estimate) AS estimated,sum(state='unknown') AS missing,
             count(CASE WHEN error IS NOT NULL AND error<>'cancelled' THEN 1 END) AS failures,
             count(CASE WHEN error='cancelled' THEN 1 END) AS cancelled,
             sum(cost) AS cost,count(cost) AS priced,sum(units) AS units FROM usage_request WHERE {sql}""",
            args,
        )
        totals["hit_rate"] = (
            totals["cached"] / totals["verified"] if totals["verified"] else None
        )
        totals["coverage"] = (
            (totals["verified"] or 0) / totals["input"] if totals["input"] else None
        )
        totals["zero_rate"] = (
            totals["zero_hits"] / totals["verified_requests"]
            if totals["verified_requests"]
            else None
        )
        samples = rows(
            c,
            f"SELECT latency FROM usage_request WHERE {sql} AND latency IS NOT NULL AND category!='injection' ORDER BY started_at DESC LIMIT 1000",
            args,
        )
        times = sorted(r["latency"] for r in samples)
        totals["p95"] = times[(len(times) * 95 - 1) // 100] if times else None
    _, cfg = settings(c, w)
    trend = []
    services = []
    if not after:
        services = rows(
            c,
            f"""SELECT provider_id,model,count(*) AS calls,
            sum(input_tokens) AS input,sum(output_tokens) AS output,
            sum(cached) AS cached,sum(output_cached) AS output_cached,
            sum(cache_write) AS cache_write,sum(state='unknown') AS missing
            FROM usage_request WHERE {sql} GROUP BY provider_id,model ORDER BY calls DESC,provider_id,model""",
            args,
        )

        # Quarter-hour buckets preserve day boundaries for non-whole-hour time zones.
        tz = zone(cfg.timezone)
        for r in rows(
            c,
            f"""SELECT started_at/900 AS tick,count(*) AS calls,sum(input_tokens) AS input,
               sum(output_tokens) AS output,sum(cached) AS cached,sum(output_cached) AS output_cached,
               sum(cache_write) AS cache_write,sum(estimate) AS estimate FROM usage_request WHERE {sql}
               GROUP BY tick ORDER BY tick DESC LIMIT 35137""",
            args,
        ):
            day = datetime.fromtimestamp(r["tick"] * 900, tz).date().isoformat()
            if not trend or trend[-1]["day"] != day:
                trend.append(
                    {
                        "day": day,
                        "input": None,
                        "output": None,
                        "cached": None,
                        "output_cached": None,
                        "cache_write": None,
                        "estimate": None,
                        "calls": 0,
                    }
                )
            for k in (
                "input",
                "output",
                "cached",
                "output_cached",
                "cache_write",
                "estimate",
                "calls",
            ):
                if r[k] is not None:
                    trend[-1][k] = (trend[-1][k] or 0) + r[k]
    if after:
        last = need(
            c,
            "SELECT id,started_at FROM usage_request WHERE world_id=? AND id=?",
            (w, after),
        )
        sql += " AND (started_at,id)<(?,?)"
        args.extend([last["started_at"], after])
    items = rows(
        c,
        f"""SELECT id,module,provider_id,model,started_at,state,input_tokens,cached,cache_state,cache_write,
           reasoning,output_tokens,output_cached,estimate,latency,error,cost,units,category,template_version,trace
           FROM usage_request WHERE {sql} ORDER BY started_at DESC,id DESC LIMIT ?""",
        [*args, limit + 1],
    )
    return {
        "totals": totals,
        "trend": list(reversed(trend)),
        "services": services,
        "items": items[:limit],
        "next": items[limit - 1]["id"] if len(items) > limit else "",
    }
