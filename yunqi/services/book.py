"""Scoped, explainable world-book selection with deterministic one-hop expansion."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from ..domain.core import Problem, Row, normalize, pack, uid, unpack, zone
from ..domain.policy import Access
from ..domain.settings import Hour, Short, Stamp, Title, Words
from ..storage.database import DB, changed, one, rows
from .life import Entry
from .prompts import estimate


class Book(Entry):
    title: Title
    body: str = Field(min_length=1, max_length=5000)
    audience: Short = ""
    keywords: Words = []
    exclude: Words = []
    always: bool = False
    match_all: bool = False
    semantic: bool = False
    domain: Literal["any", "group", "private"] = "any"
    location: Short = ""
    life_stage: Short = ""
    relation: Short = ""
    group: Short = ""
    priority: int = Field(default=50, ge=-1000, le=1000)
    enabled: bool = True
    start: Stamp | None = None
    expires: Stamp | None = None
    from_time: Hour = "00:00"
    to_time: Hour = "00:00"


def validate(c: DB, w: str, item: Book) -> None:
    """Validate the selected scope and trigger before import or save."""
    if item.audience:
        a = one(
            c, "SELECT kind FROM audience WHERE world_id=? AND id=?", (w, item.audience)
        )
        if not a:
            raise Problem(
                "世界书条目限定的会话不存在于当前角色，请调整导入文件中的 audience。"
            )
        if item.domain not in ("any", a["kind"]):
            raise Problem("世界书会话与使用范围不一致。")
    if item.start and item.expires and item.start >= item.expires:
        raise Problem("有效期结束时间必须晚于开始时间。")
    if not (
        item.always
        or item.keywords
        or item.semantic
        or item.location
        or item.life_stage
        or item.relation
    ):
        raise Problem("请填写触发条件或明确选择始终生效。")


def save(c: DB, w: str, item: Book) -> str:
    """Store inert text. Import never grants access to another audience."""
    validate(c, w, item)
    rules = pack(
        item.model_dump(
            exclude={
                "id",
                "revision",
                "title",
                "body",
                "audience",
                "priority",
                "enabled",
                "expires",
            }
        )
    )
    args = (
        item.audience or None,
        item.title,
        item.body,
        rules,
        item.priority,
        item.enabled,
        item.expires,
    )
    ident = item.id or uid()
    if item.id:
        changed(
            c.execute(
                """UPDATE book SET audience_id=?,title=?,body=?,rules=?,priority=?,enabled=?,expires_at=?,
          revision=revision+1 WHERE world_id=? AND id=? AND revision=?""",
                (*args, w, item.id, item.revision),
            )
        )
    else:
        c.execute("INSERT INTO book VALUES(?,?,?,?,?,?,?,?,?,1)", (w, ident, *args))
    c.execute(
        "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
        (w,),
    )
    return ident


def set_enabled(c: DB, w: str, ident: str, revision: int, enabled: bool) -> Row:
    """Change only the selected entry's enabled state at the expected revision."""
    changed(
        c.execute(
            """UPDATE book SET enabled=?,revision=revision+1
            WHERE world_id=? AND id=? AND revision=?""",
            (enabled, w, ident, revision),
        )
    )
    c.execute(
        "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
        (w,),
    )
    return {"id": ident, "enabled": enabled, "revision": revision + 1}


def import_preview(raw: object) -> Row:
    """Accept common JSON world-book entries for review and enabled import."""
    native = isinstance(raw, dict) and raw.get("format") == "yunqi-world-book"
    if native and raw.get("version") != 1:
        raise Problem("不支持此版本的云栖世界书格式。")
    if isinstance(raw, dict):
        raw = raw.get("entries", raw)
        if isinstance(raw, dict):
            raw = list(raw.values())
    if not isinstance(raw, list) or len(raw) > 150:
        raise Problem("请提供不超过 150 条的世界书 JSON。")
    result = []
    unsupported = set()
    for src in raw:
        if not isinstance(src, dict):
            raise Problem("每一条世界书都应是一个对象。")
        if native:
            fields = set(Book.model_fields) - {"id", "revision"}
            unsupported.update(set(src) - fields)
            result.append(
                Book.model_validate(
                    {k: v for k, v in src.items() if k in fields}
                ).model_dump()
            )
            continue
        unsupported.update(
            set(src)
            - {
                "key",
                "keys",
                "keywords",
                "title",
                "comment",
                "name",
                "body",
                "content",
                "constant",
                "order",
                "priority",
                "always",
            }
        )
        keys = src.get("key", src.get("keys", src.get("keywords", [])))
        if isinstance(keys, str):
            keys = [t.strip() for t in keys.split(",") if t.strip()]
        content = src.get("content") or src.get("body")
        title = (
            src.get("title")
            or src.get("name")
            or src.get("comment")
            or f"导入条目 {len(result) + 1}"
        )
        item = Book(
            title=title,
            body=content,
            keywords=keys,
            priority=src.get("order", src.get("priority", 50)),
            always=bool(src.get("constant", src.get("always", False))) or not keys,
            enabled=True,
        )
        result.append(item.model_dump())
    return {"items": result, "unsupported": sorted(unsupported)[:50]}


def export_json(c: DB, w: str, q: str, audience: str, ids: list[str]) -> Row:
    """Export editable world-book fields inside the current role's supported scope."""
    terms = [
        "world_id=?",
        "NOT EXISTS(SELECT 1 FROM audience_endpoint d WHERE d.world_id=book.world_id AND d.audience_id=book.audience_id AND d.platform='webchat')",
    ]
    args = [w]
    if q:
        terms.append("instr(lower(title),lower(?))")
        args.append(q)
    if audience:
        terms.append("audience_id=?")
        args.append(audience)
    if ids:
        terms.append(f"id IN ({','.join('?' for _ in ids)})")
        args.extend(ids)
    entries = []
    for row in rows(
        c,
        f"SELECT * FROM book WHERE {' AND '.join(terms)} ORDER BY priority DESC,id LIMIT 151",
        args,
    ):
        entry = Book.model_validate(
            {
                **unpack(row["rules"]),
                "title": row["title"],
                "body": row["body"],
                "audience": row["audience_id"] or "",
                "priority": row["priority"],
                "enabled": bool(row["enabled"]),
                "expires": row["expires_at"],
            }
        )
        entries.append(entry.model_dump(exclude={"id", "revision"}))
    if ids and len(entries) != len(set(ids)):
        raise Problem("部分所选条目已更新，请重新选择。")
    data = {"format": "yunqi-world-book", "version": 1, "entries": entries}
    if len(entries) > 150 or len(pack(data).encode("utf-8")) > 950000:
        raise Problem("导出范围超过单份 JSON 上限，请缩小筛选范围或批量选择条目后导出。")
    return data


def choose(
    c: DB,
    ctx: Access,
    text: str,
    now: int,
    activity: Row | None = None,
    relation: str = "",
    *,
    similar: list[str] | None = None,
) -> Row:
    """Filter audience and conditions before any optional semantic processing."""
    if not ctx.allows("reference"):
        return {"hits": [], "explain": [], "semantic": [], "tokens": 0}
    audience = ctx.contact["audience_id"]
    source = rows(
        c,
        """SELECT * FROM book WHERE world_id=? AND enabled=1
        AND (audience_id IS NULL OR audience_id=?) AND (expires_at IS NULL OR expires_at>?)
        ORDER BY priority DESC,id LIMIT 300""",
        (ctx.world, audience, now),
    )
    hits = []
    groups = set()
    diagnostics = []
    semantic = []
    budget = ctx.config.book_tokens
    used = 0
    words = normalize(text)[:2000]
    # World-book time windows follow the character, not a recipient's quiet hours.
    hm = datetime.fromtimestamp(now, zone(ctx.config.timezone)).strftime("%H:%M")
    for step in range(2 if ctx.config.one_hop else 1):
        added = []
        for r in source:
            if any(h["id"] == r["id"] for h in hits):
                continue
            rules = unpack(r["rules"])
            start, end = rules["from_time"], rules["to_time"]
            group = rules.get("group")
            reason = ""
            if rules["domain"] not in ("any", ctx.contact["kind"]):
                continue
            if rules["start"] and rules["start"] > now:
                reason = "尚未生效"
            elif start != end and not (
                (start <= hm < end) if start < end else (hm >= start or hm < end)
            ):
                reason = "时间不符"
            elif rules["location"] and rules["location"] != (activity or {}).get(
                "location"
            ):
                reason = "地点不符"
            elif rules["life_stage"] and rules["life_stage"] != (activity or {}).get(
                "status"
            ):
                reason = "阶段不符"
            elif rules["relation"] and (
                not ctx.allows("relation") or rules["relation"] != relation
            ):
                reason = "关系不符"
            elif any(normalize(k) in words for k in rules["exclude"]):
                reason = "命中排除词"
            elif group and group in groups:
                reason = "同组已有高优先级条目"
            else:
                matches = [normalize(k) in words for k in rules["keywords"]]
                enabled = (
                    rules["semantic"]
                    and "semantic" in ctx.config.features
                    and ctx.allows("semantic")
                )
                if enabled and not step:
                    semantic.append(
                        {
                            "id": r["id"],
                            "title": r["title"],
                            "body": r["body"],
                            "revision": r["revision"],
                        }
                    )
                hit = (
                    rules["always"]
                    or (matches and (all(matches) if rules["match_all"] else any(matches)))
                    or (not matches and not rules["semantic"])
                    or (enabled and r["id"] in (similar or []))
                )
                cost = estimate(r["body"])
                if not hit:
                    reason = "未命中"
                elif budget is not None and used + cost > budget:
                    reason = "超出篇幅"
                else:
                    used += cost
                    hits.append({"id": r["id"], "body": r["body"], "title": r["title"]})
                    added.append(normalize(r["body"]))
                    if group:
                        groups.add(group)
            if not step or not reason:
                diagnostics.append(
                    {
                        "id": r["id"],
                        "title": r["title"],
                        "reason": reason or ("关联命中" if step else "命中"),
                    }
                )
            if len(hits) >= 24:
                break
        if not added or len(hits) >= 24:
            break
        words += " " + " ".join(added)[:8000]
    return {"hits": hits, "explain": diagnostics, "tokens": used, "semantic": semantic}
