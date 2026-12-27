"""Scoped recall and read models for reviewed dialogue expressions and local jargon."""

from __future__ import annotations

import json
import re
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from threading import Lock

from ..domain.core import Row, normalize
from ..domain.decisions import forbidden
from ..domain.policy import Access, access
from ..domain.settings import WorldConfig
from ..storage.database import DB, need, rows, value
from .air import SENSITIVE, SERIOUS

CONTEXTS = (
    ("道谢", "感谢", "谢谢", "多谢", "谢啦", "辛苦你", "感激"),
    ("问候", "打招呼", "嗨", "你好", "早上好", "早安", "晚上好", "午好", "哈喽"),
    ("夸奖", "赞美", "称赞", "真厉害", "真棒", "好看", "好美", "太棒", "超赞"),
    ("开心", "庆祝", "喜悦", "好消息", "终于", "成功", "笑死", "哈哈"),
    ("惊讶", "惊喜", "没想到", "竟然", "哇", "居然", "震惊"),
    ("告别", "晚安", "睡觉", "先走了", "明天见", "下次聊", "拜拜", "再见"),
    ("忙碌", "赶工", "加班", "忙完", "下班", "累了"),
    ("吃饭", "美食", "好吃", "吃啥", "吃什么", "晚饭", "午饭", "早餐"),
    ("征求意见", "建议", "怎么选", "觉得呢", "怎么办", "推荐", "哪个好"),
    ("安慰", "失落", "失望", "不开心", "沮丧", "没通过", "好烦"),
)
SUPPORT = len(CONTEXTS) - 1
NEGATED = re.compile(
    r"(?:不|没(?:有|能)?|未)(?:太|很|那么)?(?:开心|高兴|成功|好看|通过)|不太好"
)
SEPARATORS = re.compile(r"[，、。；：,;:/\s]+")
WORD = re.compile(r"[a-z0-9_]+", re.ASCII)
MAX_MATCHES = 3


@dataclass(frozen=True, slots=True)
class MatchKey:
    ident: str
    kind: str
    term: str
    triggers: tuple[str, ...]
    avoid: tuple[str, ...]
    contexts: tuple[int, ...]
    expires: int
    confidence: float
    learned: bool


def _contains(text: str, phrase: str) -> bool:
    if not phrase or phrase not in text:
        return False
    if phrase.isascii() and WORD.fullmatch(phrase):
        return bool(
            re.search(r"(?<![a-z0-9_])" + re.escape(phrase) + r"(?![a-z0-9_])", text)
        )
    return True


def _contexts(text: str) -> tuple[int, ...]:
    # Negations can otherwise make apologies or disappointment sound celebratory.
    if NEGATED.search(text):
        return (SUPPORT,)
    return tuple(i for i, group in enumerate(CONTEXTS) if any(k in text for k in group))


class Catalog:
    """Hold match keys only. Meanings, evidence and permissions are read at the point of use."""

    def __init__(self) -> None:
        self._entries: OrderedDict[
            tuple[str, str], tuple[int, int, int, tuple[MatchKey, ...]]
        ] = OrderedDict()
        self._lock = Lock()
        self._size = 0

    def clear(self, world: str = "") -> None:
        """Invalidate cached keys for a role or after a database replacement."""
        with self._lock:
            for key in list(self._entries):
                if not world or key[0] == world:
                    self._size -= len(self._entries.pop(key)[-1])

    def entries(self, c: DB, ctx: Access, now: int) -> tuple[MatchKey, ...]:
        """Load normalized cues once per audience generation and policy version."""
        key = (ctx.world, ctx.contact["audience_id"])
        generation = value(
            c,
            "SELECT generation FROM phrase_generation WHERE world_id=? AND audience_id=?",
            key,
            0,
        )
        with self._lock:
            old = self._entries.get(key)
            if (
                old
                and old[0] == generation
                and old[1] == ctx.version
                and 0 <= now - old[2] < 300
            ):
                self._entries.move_to_end(key)
                return old[-1]
        records = rows(
            c,
            """SELECT p.id,p.kind,p.term,p.avoid,p.expires_at,p.confidence,m.triggers,
            EXISTS(SELECT 1 FROM evidence_link e WHERE e.world_id=p.world_id AND e.phrase_id=p.id) AS learned
            FROM phrase p LEFT JOIN phrase_meta m ON m.world_id=p.world_id AND m.phrase_id=p.id
            WHERE p.world_id=? AND p.audience_id=? AND (p.state='use' OR (p.state='understand' AND p.kind='jargon'))
            AND (p.expires_at IS NULL OR p.expires_at>?) ORDER BY p.at DESC,p.id""",
            (*key, now),
        )
        keys = tuple(
            MatchKey(
                row["id"],
                row["kind"],
                normalize(row["term"]),
                tuple(normalize(x) for x in json.loads(row["triggers"] or "[]") if x),
                tuple(x for x in SEPARATORS.split(normalize(row["avoid"])) if x),
                _contexts(row["term"]) if row["kind"] == "expression" else (),
                row["expires_at"] or 0,
                row["confidence"],
                bool(row["learned"]),
            )
            for row in records
        )
        with self._lock:
            if old := self._entries.pop(key, None):
                self._size -= len(old[-1])
            if len(keys) <= 4096:
                self._size += len(keys)
                self._entries[key] = (generation, ctx.version, now, keys)
                while len(self._entries) > 128 or self._size > 8192:
                    self._size -= len(self._entries.popitem(last=False)[1][-1])
        return keys


def select(
    c: DB, ctx: Access, text: str, now: int, generation: int, catalog: Catalog | None = None
) -> list[tuple[str, int, Row]]:
    """Rank terms within one conversation and verify every contributing speaker.

    Args:
        c: Current transaction.
        ctx: Active audience or member policy.
        text: Current conversation cue, never used as a cache key.
        now: UTC seconds.
        generation: Current incoming turn number.
        catalog: Optional runtime-owned match cache.

    Returns:
        Entry identifiers, revisions and minimal model-facing hints.
    """
    if (
        not text
        or not ctx.allows("reference")
        or not (ctx.allows("jargon") or ctx.allows("imitate"))
        or SERIOUS.search(text)
        or SENSITIVE.search(text)
    ):
        return []
    text = normalize(text[:1800])
    w = ctx.world
    audience = ctx.contact["audience_id"]
    keys = (catalog or Catalog()).entries(c, ctx, now)
    if not keys:
        return []
    enabled = (
        {"expression": ctx.config.study.expression, "jargon": ctx.config.study.jargon}
        if "learning" in ctx.config.features
        else {}
    )
    cues = set(_contexts(text))
    support_only = cues == {SUPPORT}
    ranked: dict[str, list[tuple[int, float, str]]] = defaultdict(list)
    for k in keys:
        if k.learned and not enabled.get(k.kind):
            continue
        if k.expires and k.expires <= now:
            continue
        if any(_contains(text, x) for x in k.avoid):
            continue
        triggers = sum(_contains(text, t) for t in k.triggers)
        if k.kind == "jargon":
            if not ctx.allows("jargon") or not _contains(text, k.term):
                continue
            score = 5 + triggers * 8 + min(5, len(k.term))
            group = k.term
        else:
            if not ctx.allows("imitate") or k.confidence < 0.75:
                continue
            # A literal trigger like 成功 also occurs in 没成功. Do not let it
            # override a clearly negative context with a conflicting style.
            if support_only and k.contexts and SUPPORT not in k.contexts:
                continue
            score = (
                triggers * 6
                + 4 * int(_contains(text, k.term))
                + 3 * len(cues.intersection(k.contexts))
            )
            if (
                not score
                and k.term in {"日常闲聊", "闲聊", "聊天", "日常"}
                and len(text) <= 50
                and not cues
            ):
                score = 1
            if not score:
                continue
            group = ""
        ranked[group].append((score, k.confidence, k.ident))
    chosen = []
    for group, choices in ranked.items():
        choices.sort(reverse=True)
        if group and len(choices) > 1 and choices[0][0] == choices[1][0]:
            # Ambiguous meanings need discriminating context, not a higher numerical confidence.
            continue
        chosen.append(choices[0])
    if not chosen:
        return []
    ids = [x[2] for x in sorted(chosen, reverse=True)[:8]]
    placeholders = ",".join("?" for _ in ids)
    details = {
        r["id"]: r
        for r in rows(
            c,
            f"""SELECT p.*,m.triggers FROM phrase p LEFT JOIN phrase_meta m
         ON m.world_id=p.world_id AND m.phrase_id=p.id WHERE p.world_id=? AND p.audience_id=? AND p.id IN ({placeholders})
         AND p.state IN ('use','understand') AND (p.expires_at IS NULL OR p.expires_at>?)""",
            (w, audience, *ids, now),
        )
    }
    sources: dict[str, list[str]] = defaultdict(list)
    for link in rows(
        c,
        f"""SELECT DISTINCT phrase_id,contact_id FROM evidence_link
           WHERE world_id=? AND phrase_id IN ({placeholders})""",
        (w, *ids),
    ):
        sources[link["phrase_id"]].append(link["contact_id"])
    verified = {}
    result = []
    for ident in ids:
        item = details.get(ident)
        if not item:
            continue
        if sources[ident] and not enabled.get(item["kind"]):
            continue
        if forbidden(c, ctx, item["term"] + " " + item["meaning"] + " " + item["example"]):
            continue
        for person in sources[ident]:
            if person not in verified:
                speaker = ctx if person == ctx.contact["id"] else access(c, w, person, now)
                verified[person] = speaker.contact["audience_id"] == audience and all(
                    speaker.allows(p) for p in ("learn", "record", "reference")
                )
        if not all(verified[x] for x in sources[ident]):
            continue
        active = (
            item["state"] == "use" and ctx.allows("imitate") and item["confidence"] >= 0.75
        )
        if item["kind"] == "jargon":
            hint = {
                "term": item["term"],
                "meaning": item["meaning"],
                "use": "可使用" if active else "仅理解，不复述",
            }
        else:
            if not active or not generation:
                continue
            last = value(
                c,
                "SELECT last_style FROM phrase_generation WHERE world_id=? AND audience_id=?",
                (w, audience),
                0,
            )
            if 0 < last <= generation and generation - last < ctx.config.study.spacing:
                continue
            hint = {"situation": item["term"], "style": item["meaning"]}
        if item["avoid"]:
            hint["avoid"] = item["avoid"]
        result.append((ident, item["revision"], hint))
        if len(result) >= MAX_MATCHES:
            break
    return result


def count_injection(
    c: DB,
    w: str,
    audience: str,
    generation: int,
    now: int,
    selected: list[tuple[str, int, Row]],
) -> None:
    """Record only references retained after budgeting, independently of delivery."""
    if not selected:
        return
    c.executemany(
        """INSERT INTO phrase_meta(world_id,phrase_id,hits,last_hit) VALUES(?,?,1,?)
        ON CONFLICT(world_id,phrase_id) DO UPDATE SET hits=hits+1,last_hit=excluded.last_hit""",
        [(w, ident, now) for ident, _, _ in selected],
    )
    if any("style" in item for _, _, item in selected):
        c.execute(
            "UPDATE phrase_generation SET last_style=? WHERE world_id=? AND audience_id=?",
            (generation, w, audience),
        )


def summary(c: DB, w: str, cfg: WorldConfig, now: int) -> Row:
    """Return dashboard totals without loading example text or message identifiers."""
    stats = need(
        c,
        """SELECT
        count(*) FILTER (WHERE p.kind='expression') AS expression,
        count(*) FILTER (WHERE p.kind='jargon') AS jargon,
        count(*) FILTER (WHERE p.state='pending' AND (p.expires_at IS NULL OR p.expires_at>?)) AS pending,
        count(*) FILTER (WHERE p.kind='expression' AND p.state='pending'
            AND (p.expires_at IS NULL OR p.expires_at>?)) AS pending_expression,
        count(*) FILTER (WHERE p.kind='jargon' AND p.state='pending'
            AND (p.expires_at IS NULL OR p.expires_at>?)) AS pending_jargon,
        count(*) FILTER (WHERE p.state IN ('understand','use') AND (p.expires_at IS NULL OR p.expires_at>?)) AS active,
        count(*) FILTER (WHERE p.state IN ('disabled','frozen') AND (p.expires_at IS NULL OR p.expires_at>?)) AS disabled,
        count(*) FILTER (WHERE p.expires_at<=?) AS expired,
        coalesce(sum(m.hits),0) AS hits,coalesce((SELECT max(e.at) FROM evidence_link e
        JOIN phrase learned ON learned.world_id=e.world_id AND learned.id=e.phrase_id
        LEFT JOIN audience_endpoint src ON learned.world_id=src.world_id AND learned.audience_id=src.audience_id
        WHERE e.world_id=? AND src.platform IS NOT 'webchat'),0) AS last_seen
        FROM phrase p LEFT JOIN phrase_meta m ON p.world_id=m.world_id AND p.id=m.phrase_id
        LEFT JOIN audience_endpoint d ON p.world_id=d.world_id AND p.audience_id=d.audience_id
        WHERE p.world_id=? AND d.platform IS NOT 'webchat'""",
        (now, now, now, now, now, now, w, w),
    )
    denied = set(
        json.loads(value(c, "SELECT permits FROM control WHERE id=1")).get("deny", ())
    ) | set(cfg.denied)
    enabled = "learning" in cfg.features and not denied.intersection(
        ("learn", "record", "reference")
    )
    return {
        **stats,
        "review": cfg.study.review,
        "enabled": bool(enabled and (cfg.study.expression or cfg.study.jargon)),
        "expression_enabled": enabled and cfg.study.expression,
        "jargon_enabled": enabled and cfg.study.jargon,
    }


def annotate(c: DB, w: str, items: list[Row]) -> None:
    """Join metadata for just this page, without an extra query for each result."""
    if not items:
        return
    identifiers = [x["id"] for x in items]
    marks = ",".join("?" for _ in identifiers)
    meta = {
        row.pop("phrase_id"): row
        for row in rows(
            c,
            f"""SELECT p.id AS phrase_id,
        m.review,m.review_note,m.reviewed_at,m.triggers,m.hits,m.last_hit,
        count(e.source_key) AS sources,count(DISTINCT e.contact_id) AS speakers,max(e.at) AS last_seen
        FROM phrase p LEFT JOIN phrase_meta m ON p.world_id=m.world_id AND p.id=m.phrase_id
        LEFT JOIN evidence_link e ON p.world_id=e.world_id AND p.id=e.phrase_id
        WHERE p.world_id=? AND p.id IN ({marks}) GROUP BY p.id""",
            (w, *identifiers),
        )
    }
    for item in items:
        info = meta[item["id"]]
        info["triggers"] = json.loads(info["triggers"] or "[]")
        info["review"] = info["review"] or (
            "pending" if item["state"] == "pending" else "manual"
        )
        info["review_note"] = info["review_note"] or ""
        for key in ("reviewed_at", "hits", "last_hit", "last_seen"):
            info[key] = info[key] or 0
        item.update(info)
