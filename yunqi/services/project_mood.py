"""Short-lived tone from two realized steps of a single character project."""

from __future__ import annotations

import re

from ..domain.core import Problem, normalize, unpack
from ..domain.decisions import forbidden
from ..domain.policy import Access, access
from ..storage.database import DB, rows, value

_RECENT = 3 * 3600  # Same horizon as the current event mood in life.state.
_LOOKBACK = 48 * 3600
_BEFORE = {"sad": "有点低落", "mixed": "心情复杂", "tired": "有点累"}
_SCHEDULE_ONLY = re.compile(r"延期|延后|推迟|暂缓|改期|取消|改到|挪到|另行安排|改天再")
_UNRESOLVED = re.compile(
    r"失败|尚未|还没|未能|打算|计划中|(?:没(?:有)?|未)(?:成功|做成|烧成|完成|通过|解决|恢复)"
)


def hint(
    c: DB,
    w: str,
    now: int,
    *,
    public: bool,
    ctx: Access | None = None,
    event_id: str = "",
) -> str:
    """Describe a verified emotional transition without copying free-form facts.

    Args:
        c: Current read snapshot or transaction.
        w: Bound character world.
        now: Decision time in Unix seconds.
        public: Require public visibility for both steps.
        ctx: Current audience or member, omitted only for internal role planning.
        event_id: Optional exact recovery step selected by the current task.

    Returns:
        One optional tone cue, or an empty string if the evidence is insufficient.
    """
    if ctx:
        if (
            ctx.world != w
            or not ctx.config.chat_life_context
            or not ctx.allows("reference")
        ):
            return ""
        public = public or ctx.contact["kind"] == "group"

    # Rank before filtering by project. A more recent mood, even from an
    # unrelated activity, supersedes the previous impression.
    recent = rows(
        c,
        """SELECT e.id,e.project_id,e.ends_at,json_extract(e.detail,'$.mood') AS mood
           FROM life_event e JOIN binding_head b ON b.world_id=e.world_id AND b.state='active'
           WHERE e.world_id=? AND e.starts_at BETWEEN ? AND ?
           AND e.ends_at>? AND e.ends_at<=? AND e.visibility IN ('public',?)
           AND (e.status='finished' OR (e.status='blocked' AND EXISTS (
               SELECT 1 FROM life_step s WHERE s.world_id=e.world_id AND s.event_id=e.id
               AND s.phase='blocked')))
           ORDER BY e.ends_at DESC,e.id DESC LIMIT 12""",
        (
            w,
            now - _RECENT - 86400,
            now,
            now - _RECENT,
            now,
            "public" if public else "character",
        ),
    )
    moods = [r for r in recent if r["mood"] not in (None, "neutral")]
    if not moods:
        return ""
    current = moods[0]
    project = current["project_id"]
    if (
        not project
        or current["mood"] != "happy"
        or (event_id and current["id"] != event_id)
        or (len(moods) > 1 and moods[1]["ends_at"] == current["ends_at"])
        or value(
            c,
            """SELECT 1 FROM life_note n WHERE n.world_id=? AND n.kind='mood'
               AND n.at<=? AND (n.expires_at IS NULL OR n.expires_at>?)
               AND (coalesce(n.ref,'')='' OR EXISTS (
                   SELECT 1 FROM life_event e WHERE e.world_id=n.world_id AND e.id=n.ref
                   AND e.visibility IN ('public','character') AND e.status='finished'
                   AND e.ends_at<=?)) LIMIT 1""",
            (w, now, now, now),
        )
    ):
        return ""

    # Check adjacent steps before accepting their visibility or status. A
    # cancelled, hidden or merely delayed intervening step breaks the chain.
    since = current["ends_at"] - _LOOKBACK
    steps = rows(
        c,
        """SELECT e.id,e.starts_at,e.ends_at,e.visibility,e.status,e.milestone,e.facts,e.payload_version,
                  json_extract(e.detail,'$.topic') AS topic,json_extract(e.detail,'$.mood') AS mood,
                  s.phase,json_extract(s.proposal,'$.change') AS change,
                  json_extract(s.proposal,'$.result') AS result,
                  json_extract(s.proposal,'$.mood') AS proposed_mood,p.state,p.title
           FROM life_event e JOIN project p ON p.world_id=e.world_id AND p.id=e.project_id
           LEFT JOIN life_step s ON s.world_id=e.world_id AND s.event_id=e.id
           WHERE e.world_id=? AND e.project_id=? AND e.starts_at BETWEEN ? AND ?
             AND e.ends_at BETWEEN ? AND ?
           ORDER BY e.ends_at DESC,e.id DESC LIMIT 3""",
        (w, project, since - 86400, now, since, now),
    )
    if len(steps) < 2:
        return ""
    after, before = steps[:2]
    if (
        after["id"] != current["id"]
        or before["ends_at"] > after["starts_at"]
        or (len(steps) == 3 and steps[2]["ends_at"] == before["ends_at"])
        or (before["status"], before["phase"], before["change"])
        != ("blocked", "blocked", "setback")
        or before["mood"] not in _BEFORE
        or after["status"] != "finished"
        or after["phase"] != "applied"
        or (after["change"], after["state"])
        not in (("advance", "active"), ("complete", "completed"))
        or _UNRESOLVED.search(after["facts"])
    ):
        return ""
    for step in (before, after):
        if (
            step["visibility"] not in (("public",) if public else ("public", "character"))
            or step["payload_version"] != 2
            or not step["facts"].strip()
            or normalize(step["facts"])
            in ("无", "暂无", "待定", "未知", "无变化", "none", "null")
            or _SCHEDULE_ONLY.search(step["facts"])
            or step["facts"] != step["result"]
            or step["mood"] != step["proposed_mood"]
        ):
            return ""
    change = "完成了项目" if after["change"] == "complete" else "取得了进展"
    cue = f"同一项目受阻时{_BEFORE[before['mood']]}，这次{change}，有点开心。只作语气参考，不补写经过。"
    if ctx:
        try:
            fresh = access(c, w, ctx.contact["id"], now)
        except Problem:
            return ""
        words = [after["title"], cue]
        for item in (before, after):
            words.extend((item["milestone"], item["facts"], item["topic"] or ""))
        material = normalize(" ".join(words))
        if (
            fresh.version != ctx.version
            or not fresh.config.chat_life_context
            or not fresh.allows("reference")
            or not fresh.allows("record")
            or forbidden(c, fresh, material)
            or any(
                normalize(tag) in material
                for tag in unpack(fresh.audience["profile"]).get("avoidance", [])
            )
            or value(
                c,
                """SELECT 1 FROM audience_experience WHERE world_id=? AND project_id=?
                   AND contact_id IN (?,?) AND role='declined' LIMIT 1""",
                (w, project, fresh.contact["id"], fresh.audience["id"]),
            )
        ):
            return ""
    return cue
