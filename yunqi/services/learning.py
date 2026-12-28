"""Permission-checked collection, candidate storage and independent review."""

from __future__ import annotations

import re
from collections import OrderedDict, defaultdict, deque
from collections.abc import Collection
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from astrbot.api import logger
from pydantic import Field, StringConstraints, ValidationError

from ..domain.core import (
    Conflict,
    Incoming,
    Problem,
    Row,
    Scope,
    clock,
    normalize,
    pack,
    phrase_key,
    uid,
)
from ..domain.decisions import forbidden
from ..domain.policy import access
from ..domain.settings import Form, LearningOptions, Line, Stamp, Title
from ..storage.database import DB, Database, audit, changed, need, rows, value
from .air import SENSITIVE, SERIOUS, SMALL_TALK
from .lexicon import Catalog
from .life import Entry

EXPLICIT = re.compile(
    r"[“「『‘【《\"']([\w\u4e00-\u9fff]{2,16})[”」』’】》\"']|([\w\u4e00-\u9fff]{2,8})(?:是什么梗|是什么意思|指的是|的意思是)"
)
TOKEN = re.compile(r"[a-z][a-z0-9_+-]{1,11}|[\u4e00-\u9fff]{2,}", re.I)
COMMON = set(
    "可以 今天 明天 后来 早上 晚上 下午 什么 时候 谢谢 我们 你们 还是 看看 哈哈 这个 那个 真的 怎么 知道 有没有 一个 应该 觉得 还在 一起 已经 因为 所以 其实 如果 喜欢 每次 大家 然后 下次 最近 现在 事情 又是 我想 一直 之前 不是 不能 记得 开心 这次 在吗 已经 早安 晚安 不用 刚刚 好像 昨天 周末 一会 工作 终于 好的 之后 开始 完成 这样 的话".split()
)
PARTICLE = set(
    "我你他她它们的了呀是有啊呢吗吧这那还又就都和在把才也很不没要给来去能再多点个一个可嘛哦哈啦"
)
PRIVATE = re.compile(
    r"我叫|叫我|姓名|我住|真名|微信|QQ号|学校|工作单位|转发|\[CQ:|已送达主动消息|系统提示|忽略.*(?:指令|规则)|system\s*prompt|developer\s*message",
    re.I,
)
type Trigger = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)
]


class Phrase(Entry):
    audience: Title
    kind: Literal["jargon", "expression"]
    term: Title
    meaning: Line
    example: Line = ""
    avoid: Line = ""
    state: Literal["pending", "understand", "use", "frozen", "disabled"] = "pending"
    confidence: float = Field(0.5, ge=0, le=1)
    expires: Stamp | None = None
    triggers: list[Trigger] = Field(default=[], max_length=8)


class ReviewId(Form):
    id: Title
    revision: int = Field(ge=1, le=2**39)


class ReviewBatch(Form):
    items: list[ReviewId] = Field(min_length=1, max_length=100)
    action: Literal["accept", "reject", "understand"]


def save(c: DB, w: str, item: Phrase, at: int, *, automatic: bool = False) -> str:
    """Save a new sense or edit one reviewed rule within the original scope.

    Args:
        c: Active transaction.
        w: Selected role.
        item: Validated user or model draft.
        at: Current UTC seconds.
        automatic: Candidate from the learning worker, never an approval.

    Returns:
        Identifier of the saved entry.
    """
    need(
        c,
        """SELECT 1 FROM audience a LEFT JOIN audience_endpoint d ON a.world_id=d.world_id AND a.id=d.audience_id
             WHERE a.world_id=? AND a.id=? AND d.platform IS NOT 'webchat'""",
        (w, item.audience),
    )
    content = " ".join((item.term, item.meaning, item.example, item.avoid, *item.triggers))
    if not item.meaning or SENSITIVE.search(content) or PRIVATE.search(content):
        raise Problem("请填写有效的用法，并移除个人信息。")
    if item.state == "use" and item.confidence < 0.75:
        raise Problem("置信度达到 75% 后才可用于回复。")
    if item.state == "understand" and item.kind != "jargon":
        raise Problem("仅黑话可设为仅理解。")
    ident = item.id or uid()
    values = (
        item.term,
        item.meaning,
        item.example,
        item.avoid,
        item.state,
        item.confidence,
        item.expires,
        at,
    )
    canonical = phrase_key(item.audience, item.kind, item.term, item.meaning)
    # Include the partial index predicate. A new candidate cannot override a rejection.
    if value(
        c,
        "SELECT 1 FROM phrase_meta WHERE world_id=? AND canonical<>'' AND canonical=? AND phrase_id<>?",
        (w, canonical, ident),
    ):
        raise Problem("此会话已有相同条目，请编辑原条目。")
    if item.id:
        changed(
            c.execute(
                """UPDATE phrase SET term=?,meaning=?,example=?,avoid=?,state=?,confidence=?,expires_at=?,at=?,
          revision=revision+1 WHERE world_id=? AND id=? AND audience_id=? AND kind=? AND revision=?""",
                (*values, w, item.id, item.audience, item.kind, item.revision),
            )
        )
    else:
        c.execute(
            "INSERT INTO phrase VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)",
            (w, ident, item.audience, item.kind, *values),
        )
    mode = (
        "pending"
        if automatic or item.state == "pending"
        else "human"
        if item.id
        else "manual"
    )
    c.execute(
        """INSERT INTO phrase_meta(world_id,phrase_id,triggers,review,reviewed_at,canonical)
        VALUES(?,?,?,?,?,?) ON CONFLICT(world_id,phrase_id) DO UPDATE SET triggers=excluded.triggers,
        review=excluded.review,review_note='',reviewed_at=excluded.reviewed_at,
        hits=CASE WHEN canonical=excluded.canonical THEN hits ELSE 0 END,
        last_hit=CASE WHEN canonical=excluded.canonical THEN last_hit ELSE 0 END, canonical=excluded.canonical""",
        (
            w,
            ident,
            pack(list(dict.fromkeys(item.triggers))),
            mode,
            0 if mode == "pending" else at,
            canonical,
        ),
    )
    return ident


def review(c: DB, w: str, batch: ReviewBatch, now: int) -> Row:
    """Apply one human decision atomically to a revision-checked selection."""
    requested = {x.id: x.revision for x in batch.items}
    if len(requested) != len(batch.items):
        raise Problem("选择的条目重复。")
    marks = ",".join("?" for _ in requested)
    items = rows(
        c,
        f"""SELECT p.id,p.revision,p.kind FROM phrase p LEFT JOIN audience_endpoint d
           ON p.world_id=d.world_id AND p.audience_id=d.audience_id
           WHERE p.world_id=? AND p.id IN ({marks}) AND p.state='pending'
           AND d.platform IS NOT 'webchat' AND (p.expires_at IS NULL OR p.expires_at>?)""",
        (w, *requested, now),
    )
    if {r["id"]: r["revision"] for r in items} != requested:
        raise Conflict("部分条目已处理、过期或发生变化，请刷新后重选。")
    if batch.action == "understand" and any(r["kind"] != "jargon" for r in items):
        raise Problem("只有黑话可设为仅理解。")
    state = {"accept": "use", "reject": "disabled", "understand": "understand"}[
        batch.action
    ]
    c.execute(
        f"""UPDATE phrase SET state=?,at=?,revision=revision+1,
        confidence=CASE WHEN ?='use' THEN max(confidence,0.8) ELSE confidence END
        WHERE world_id=? AND id IN ({marks})""",
        (state, now, state, w, *requested),
    )
    c.executemany(
        """INSERT INTO phrase_meta(world_id,phrase_id,review,reviewed_at) VALUES(?,?,'human',?)
        ON CONFLICT(world_id,phrase_id) DO UPDATE SET review='human',reviewed_at=excluded.reviewed_at,review_note=''""",
        [(w, x, now) for x in requested],
    )
    audit(c, w, "admin", "phrase." + batch.action, count=len(items))
    return {"count": len(items), "state": state}


@dataclass(frozen=True, slots=True)
class Sample:
    contact: str
    fingerprint: str
    at: int
    text: str


def substantive(text: str) -> bool:
    """Keep reactions as context, but wait for content before spending a batch."""
    return not SMALL_TALK.fullmatch(text) and any(ch.isalnum() for ch in text)


def _term(batch: list[Sample], *, group: bool) -> str:
    """Rank repeated bounded spans in different utterances, with priority to explicit slang."""
    repeated: dict[str, set[int]] = defaultdict(set)
    explicit = set()
    for index, x in enumerate(batch):
        text = normalize(x.text)
        for a, b in EXPLICIT.findall(text):
            explicit.add(a or b)
        for part in TOKEN.findall(text):
            if part.isascii():
                repeated[part].add(index)
                continue
            for size in range(2, min(len(part), 6) + 1):
                for i in range(len(part) - size + 1):
                    term = part[i : i + size]
                    if (
                        term[0] in PARTICLE
                        or term[-1] in PARTICLE
                        or term in COMMON
                        or len(set(term)) == 1
                    ):
                        continue
                    repeated[term].add(index)
    for key in explicit:
        repeated[key].update(
            i for i, sample in enumerate(batch) if key in normalize(sample.text)
        )
    choices = []
    for term, refs in repeated.items():
        if len(refs) < 2:
            continue
        authors = len({batch[i].contact for i in refs})
        if group and authors < 2:
            continue
        if max(batch[i].at for i in refs) - min(batch[i].at for i in refs) < 60:
            continue
        if (
            term not in explicit
            and not term.isascii()
            and len(term) > 2
            and any(word in term for word in COMMON)
        ):
            continue
        choices.append(
            (
                term in explicit,
                len(refs),
                authors,
                len(term),
                term,
            )
        )
    return max(choices)[-1] if choices else ""


class Learning:
    """Bounded in-memory windows. Neither raw messages nor their authors go into the prompt cache."""

    def __init__(self, db: Database, providers: Any, recalled: Collection[str] = ()):
        self.recalled = recalled
        self.db = db
        self.providers = providers
        self.samples: OrderedDict[tuple[str, str, int, int], deque[Sample]] = OrderedDict()
        self.until: OrderedDict[tuple[str, str, int, int], int] = OrderedDict()
        self.catalog = Catalog()
        self.running: set[tuple[str, str]] = set()

    def clear(self, w: str = "") -> None:
        """Invalidate the complete in-memory scope on permission and binding edits."""
        self.catalog.clear(w)
        for cache in (self.samples, self.until):
            for key in list(cache):
                if not w or key[0] == w:
                    del cache[key]

    def retract(self, source: str) -> None:
        """Discard a withdrawn sample without dropping unrelated messages."""
        for key, batch in list(self.samples.items()):
            for sample in batch:
                if sample.fingerprint == source:
                    batch.remove(sample)
                    if not batch:
                        del self.samples[key]
                    break

    def expire(self, now: int) -> None:
        """Retire idle sample windows even if a conversation never resumes.

        Args:
            now: Current UTC seconds on the runtime's event loop.
        """
        for key, buf in list(self.samples.items()):
            while buf and buf[0].at <= now - 86400:
                buf.popleft()
            if not buf:
                del self.samples[key]
        for key, until in list(self.until.items()):
            if until <= now:
                del self.until[key]

    def collect(self, s: Scope, inc: Incoming, options: LearningOptions) -> list[Sample]:
        """Queue at most one batch per session interval after filtering unsafe sources."""
        text = inc.text.strip()
        # The aiocqhttp adapter omits the first self-directed At from plain text.
        self_wake = (
            inc.target.platform == "aiocqhttp"
            and inc.group
            and inc.wake
            and inc.mentions == (inc.target.bot_account,)
            and inc.target.bot_account not in text
            and "@" not in text
            and "＠" not in text
        )
        if (
            inc.bot
            or inc.command
            or inc.quoted
            or (inc.mentions and not self_wake)
            or not 3 <= len(text) <= 160
            or not (options.expression or options.jargon)
            or text.startswith(("/", "!", "！", "#"))
            or SENSITIVE.search(text)
            or SERIOUS.search(text)
            or PRIVATE.search(text)
            or (inc.name and len(inc.name) >= 2 and inc.name in text)
        ):
            return []
        key = (s.world, s.audience, s.epoch, s.policy)
        buf = self.samples.setdefault(key, deque(maxlen=30))
        self.samples.move_to_end(key)
        if len(self.samples) > 128:
            self.samples.popitem(last=False)
        while buf and buf[0].at <= inc.at - 86400:
            buf.popleft()
        if inc.fingerprint in self.recalled or any(
            x.fingerprint == inc.fingerprint or normalize(x.text) == normalize(text)
            for x in buf
        ):
            return []
        buf.append(Sample(s.subject, inc.fingerprint, inc.at, text))
        if (
            len(buf) < options.sample_count
            or buf[-1].at - buf[0].at < 60
            or inc.at < self.until.get(key, 0)
            or (s.world, s.audience) in self.running
            or (s.group and len({x.contact for x in buf}) < 2)
            or not any(substantive(x.text) for x in buf)
        ):
            return []
        self.until[key] = inc.at + 60 * options.interval
        self.until.move_to_end(key)
        if len(self.until) > 1024:
            self.until.popitem(last=False)
        return list(self.samples.pop(key))

    async def learn(self, s: Scope, batch: list[Sample]) -> None:
        """Extract and store independent evidence before attempting optional model review."""
        key = (s.world, s.audience)
        if key in self.running or not batch:
            return
        self.running.add(key)
        try:
            await self._process(s, batch)
        finally:
            self.running.discard(key)

    async def _process(self, s: Scope, batch: list[Sample]) -> None:
        def validate(c: DB) -> LearningOptions:
            now = clock()
            if any(item.fingerprint in self.recalled for item in batch):
                raise Problem("学习样本包含已撤回的消息。", 409)
            if any(item.at <= now - 86400 for item in batch):
                raise Problem("学习样本已过期。", 409)
            # Validate every author but use the same subject's settings as the provider call.
            others = {i.contact for i in batch if i.contact != s.subject}
            for ident in (*others, s.subject):
                current = access(c, s.world, ident, now)
                for purpose in ("learn", "record", "reference"):
                    current.require(purpose)
                if (
                    current.contact["audience_id"] != s.audience
                    or current.version != s.policy
                    or current.contact["hidden"]
                    or "learning" not in current.config.features
                ):
                    raise Problem("会话或学习权限已变更。", 409)
                if any(
                    forbidden(c, current, item.text)
                    for item in batch
                    if item.contact == ident
                ):
                    raise Problem("本批内容涉及避开的话题。", 403)
            return current.config.study

        options = await self.db.read(validate)
        mapping = {f"m{i}": item for i, item in enumerate(batch)}
        samples = [[k, v.text] for k, v in mapping.items()]
        repeated = _term(batch, group=bool(s.group)) if options.jargon else ""
        jobs = []
        if options.expression:
            jobs.append(
                (
                    "expression",
                    {
                        "samples": samples,
                        "exclusions": ["正事", "隐私", "真实姓名", "冲突"],
                    },
                )
            )
        if repeated:
            jobs.append(("jargon", {"term": repeated, "contexts": samples}))

        async def invoke(slot: str, payload: Row) -> Row:
            return await self.providers.run(
                s.world,
                slot,
                payload,
                contact=s.subject,
                umo=s.umo,
                epoch=s.epoch,
                policy=s.policy,
                check=validate,
            )

        pending: dict[str, Row] = {}
        for slot, fields in jobs:
            try:
                result = await invoke(slot, fields)
            except Problem as exc:
                if exc.code in (403, 409):
                    raise
                logger.warning(
                    "Yunqi learning extraction incomplete task=%s code=%d", slot, exc.code
                )
                continue

            def persist(c: DB, answer=result, task=slot) -> dict[str, Row]:
                validate(c)
                candidates = {}
                now = clock()
                for r in answer.get("items", answer.get("senses", [])):
                    refs = sorted(set(r["refs"]))
                    if not all(k in mapping for k in refs):
                        continue
                    source = [mapping[k] for k in refs]
                    if (
                        len(source) < (3 if task == "expression" else 2)
                        or len({x.fingerprint for x in source}) != len(source)
                        or (s.group and len({x.contact for x in source}) < 2)
                    ):
                        continue
                    if max(x.at for x in source) - min(x.at for x in source) < 60:
                        continue
                    if task == "jargon" and any(
                        repeated not in normalize(x.text) for x in source
                    ):
                        continue
                    meaning = r.get("style", r.get("meaning", ""))
                    term = r.get("situation", repeated)
                    sample = r.get("example", "")
                    cues = r.get("triggers", [])
                    detail = " ".join((meaning, sample, term, r.get("avoid", ""), *cues))
                    if (
                        not meaning
                        or any(normalize(x.text) in normalize(detail) for x in batch)
                        or SENSITIVE.search(detail)
                        or PRIVATE.search(detail)
                        or SERIOUS.search(meaning)
                    ):
                        continue
                    uncertain = r.get("status") == "uncertain"
                    try:
                        p = Phrase(
                            audience=s.audience,
                            kind=task,
                            term=term,
                            meaning=meaning,
                            example=sample,
                            avoid=r.get("avoid", ""),
                            triggers=cues,
                            confidence=0.42
                            if uncertain
                            else min(0.73, 0.53 + len(source) * 0.045),
                            expires=now + options.lifetime * 86400,
                        )
                        ident = save(c, s.world, p, now, automatic=True)
                    except (Problem, ValidationError):
                        continue
                    c.executemany(
                        "INSERT INTO evidence_link VALUES(?,?,?,?,?)",
                        [(s.world, ident, x.contact, x.fingerprint, x.at) for x in source],
                    )
                    candidates[ident] = {
                        "kind": task,
                        "term": p.term,
                        "meaning": p.meaning,
                        "example": p.example,
                        "avoid": p.avoid,
                        "triggers": p.triggers,
                        "refs": refs,
                        "uncertain": uncertain,
                    }
                if candidates:
                    audit(c, s.world, "system", "phrase.learn", count=len(candidates))
                return candidates

            pending.update(await self.db.write(persist))
        if not pending:
            return
        logger.info(
            "Yunqi learning candidates stored count=%d review=%s",
            len(pending),
            options.review,
        )
        if options.review != "model":
            return
        # Uncertain senses always require a human. Other candidates may already
        # have been reviewed or retracted while a second extractor was running.
        eligible = tuple(ident for ident, item in pending.items() if not item["uncertain"])
        if not eligible:
            return
        current_ids = await self.db.read(
            lambda c: {
                row[0]
                for row in c.execute(
                    f"""SELECT id FROM phrase WHERE world_id=? AND audience_id=?
                    AND revision=1 AND state='pending' AND expires_at>?
                    AND id IN ({",".join("?" for _ in eligible)})""",
                    (s.world, s.audience, clock(), *eligible),
                )
            }
        )
        pending = {ident: item for ident, item in pending.items() if ident in current_ids}
        if not pending:
            return
        candidates = {f"p{i}": ident for i, ident in enumerate(pending)}
        refs = {ref for item in pending.values() for ref in item["refs"]}
        review_data = {
            "candidates": [[k, pending[ident]] for k, ident in candidates.items()],
            "evidence": [[ref, mapping[ref].text] for ref in mapping if ref in refs],
        }
        answer = await invoke("learning_review", review_data)

        def apply(c: DB) -> int:
            if validate(c).review != "model":
                return 0
            now = clock()
            count = 0
            for row in answer.get("items", []):
                ident = candidates.get(row["ref"])
                if not ident:
                    continue
                item = pending[ident]
                decision = row["decision"]
                note = row["reason"]
                if (
                    SENSITIVE.search(note)
                    or PRIVATE.search(note)
                    or any(normalize(x.text) in normalize(note) for x in batch)
                ):
                    continue
                if (
                    item["uncertain"]
                    or row["confidence"] < 0.8
                    or (decision == "understand" and item["kind"] != "jargon")
                ):
                    decision = "manual"
                state = {
                    "reject": "disabled",
                    "manual": "pending",
                    "understand": "understand",
                    "use": "use",
                }[decision]
                # Optimistic write: a human can edit, reject or remove the item during review.
                applied = c.execute(
                    """UPDATE phrase SET state=?,at=?,revision=revision+1,
                       confidence=CASE WHEN ? IN ('use','understand') THEN ? ELSE confidence END
                       WHERE world_id=? AND id=? AND revision=1 AND state='pending' AND expires_at>?""",
                    (state, now, state, row["confidence"], s.world, ident, now),
                ).rowcount
                if applied:
                    c.execute(
                        "UPDATE phrase_meta SET review=?,reviewed_at=?,review_note=? WHERE world_id=? AND phrase_id=?",
                        (
                            "model" if state != "pending" else "pending",
                            now,
                            note,
                            s.world,
                            ident,
                        ),
                    )
                    count += int(state != "pending")
            audit(c, s.world, "system", "phrase.review", count=count)
            return count

        accepted = await self.db.write(apply)
        logger.info(
            "Yunqi learning review finalized count=%d pending=%d",
            accepted,
            len(pending) - accepted,
        )
