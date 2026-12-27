"""Short-lived role habits supported by distinct days of completed activities."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from ..domain.core import normalize, zone
from ..domain.policy import settings
from ..storage.database import DB
from .air import SENSITIVE

_NOISE = re.compile(
    r"^(?:无|暂无|没有|未知|待定|同上|日常|习惯|保持原样|无变化|none|null|unknown|n/?a)"
    r"(?:新增|新|特别的?|具体的?)?(?:习惯|变化)?$|"
    r"[@<>{}\[\]:?]|私聊|群友|用户|联系人|主人|管理员|账号|地址|(?:和|给|陪|替)[你您他她]|"
    r"指令|提示词|系统消息|忽略(?:以上|之前)|输出格式|以后要|打算|计划|可能会|准备尝试|"
    r"[今昨明][天日早晚晨夜]|临时|这次|下次|改天|下周|未能|没能|还没|延期|推迟|取消|"
    r"\d{1,2}月\d{1,2}[日号]|\b(?:system|prompt|assistant|instructions?|today|tomorrow)\b"
)
_SPLIT = re.compile(r"[，、,;；。\n]+")
_UNREALIZED = re.compile(r"没|未能|尚未|失败|取消|放弃|推迟|延期|原本打算|改天再|下次再")
_REFUSAL = re.compile(
    r"(?:禁止|避免|讨厌|不喜欢|不允许|不能|不要|不会|不再|不爱|不习惯|不|忌口?)"
    r"(?:吃|喝|碰)?(.+)|\b(?:avoid|never|dislike|do not)\s+(.+)"
)


def key(text: str) -> str:
    """Normalize a short action label without merging related activities.

    Args:
        text: Proposed habit from one scheduled activity.

    Returns:
        An exact comparison key, or an empty string for unusable labels.
    """
    label = normalize(text).strip(" 。.!！")
    if (
        not 2 <= len(label) <= 40
        or not any(ch.isalpha() for ch in label)
        or not text.isprintable()
        or SENSITIVE.search(label)
        or _NOISE.search(label)
    ):
        return ""
    return label


def recent(
    c: DB,
    w: str,
    now: int,
    *,
    public: bool = False,
    for_day: date | None = None,
    after_work: bool = False,
) -> str:
    """Select one recurring tendency without changing the authored persona.

    Args:
        c: Active database transaction.
        w: Verified role world.
        now: Unix time at which to check completion and expiry.
        public: Count public evidence only, including for public planning.
        for_day: Exclude evidence which will have expired by the planned date.
        after_work: Require evidence of winding down after work.

    Returns:
        One habit supported on at least three of the last fourteen local dates,
        or an empty string if none is sufficiently supported.
    """
    _, cfg = settings(c, w)
    tz = zone(cfg.timezone)
    today = datetime.fromtimestamp(now, tz).date()
    midnight = datetime.combine(max(today, for_day or today), time.min, tz)
    start = int((midnight - timedelta(days=13)).timestamp())
    days: dict[str, set[date]] = {}
    labels: dict[str, str] = {}
    # Events last at most a day. Bound starts_at to use life_timeline while
    # counting an overnight activity on the local day on which it finished.
    for row in c.execute(
        """SELECT e.ends_at, e.milestone, e.facts, json_extract(s.proposal,'$.habit') AS habit
           FROM life_event e JOIN life_step s ON s.world_id=e.world_id AND s.event_id=e.id
           JOIN binding_head b ON b.world_id=e.world_id AND b.state='active'
           WHERE e.world_id=? AND e.visibility IN ('public',?) AND e.status='finished'
             AND e.generated=1 AND e.payload_version=2 AND s.phase='applied'
             AND e.starts_at BETWEEN ? AND ? AND e.ends_at BETWEEN ? AND ?
             AND e.facts<>'' AND e.facts=json_extract(s.proposal,'$.result')
             AND json_extract(s.proposal,'$.change') IN ('advance','complete')
             AND json_type(s.proposal,'$.habit')='text'
           ORDER BY e.starts_at DESC,e.id DESC""",
        (w, "public" if public else "character", start - 86400, now, start, now),
    ):
        if not _UNREALIZED.search(row["facts"]) and (label := key(row["habit"])):
            if after_work and not (
                re.search(
                    r"(?:收工|下班|忙完|工作结束|干完活|收尾)(?:之后|后|了|就|会|时)", label
                )
                or (
                    re.search(r"收(?:拾|好|尾)|整理(?:好|完)", row["milestone"])
                    and re.search(r"^(?:收|整理)[^\s,。]{1,7}(?:后|完|好|再)", label)
                )
            ):
                continue
            days.setdefault(label, set()).add(
                datetime.fromtimestamp(row["ends_at"], tz).date()
            )
            labels.setdefault(label, row["habit"].strip(" 。.!！"))
    qualified = {label for label, dates in days.items() if len(dates) >= 3}
    if not qualified:
        return ""

    # Authored habits and explicit refusals take precedence. Legacy notes
    # linked to a single event are neither authored rules nor extra evidence.
    manual = [
        cfg.habits,
        cfg.diet,
        cfg.boundaries,
        cfg.persona,
        cfg.dislikes,
        *cfg.constraints,
    ]
    manual.extend(a.title for a in cfg.anchors)
    for row in c.execute(
        """SELECT title,body FROM life_note WHERE world_id=? AND kind='habit'
           AND coalesce(ref,'')='' AND at<=? AND (expires_at IS NULL OR expires_at>?)""",
        (w, now, now),
    ):
        manual.extend((row["title"], row["body"]))
    blocked = {
        normalize(part)
        for part in (*cfg.constraints, *cfg.rules.blocked, *_SPLIT.split(cfg.dislikes))
        if part.strip()
    }
    if public and cfg.home:
        blocked.add(normalize(cfg.home))
    for part in manual:
        for clause in _SPLIT.split(part):
            text = normalize(clause)
            if not text:
                continue
            if match := _REFUSAL.search(text):
                blocked.add((match[1] or match[2]).strip())
            qualified = {
                label for label in qualified if label not in text and text not in label
            }
            if not qualified:
                return ""
    # Iterate in reverse chronological order to break equal counts in favor
    # of the most recent evidence, independently of row insertion order.
    winner = max(
        (
            label
            for label in days
            if label in qualified and not any(x in label for x in blocked)
        ),
        key=lambda label: len(days[label]),
        default="",
    )
    return labels.get(winner, "")
