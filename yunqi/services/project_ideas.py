"""Project suggestions confirmed by a delivered reply in one conversation."""

from __future__ import annotations

import re

from ..domain.addressing import statements
from ..domain.core import Problem, Row, Scope, digest, normalize, pack, unpack
from ..domain.decisions import forbidden
from ..domain.policy import Access, access
from ..storage.database import DB, rows, value
from .air import SENSITIVE

# Only keep a short concrete choice. Never pass the user's message, name or
# directions to the planner. A question with alternatives is not a decision.
_SUGGEST = re.compile(
    r"(?P<context>[^,。!?;]{0,20}?,?\s*)"
    r"(?:(?:我建议|要不然?|不如|可以|下次|下回|这次|建议你|你可以|要不要|你){1,4})"
    r"(?:换成|换用|试试看|试一试|试试|用上|选用|用|加点|加上|改用|改成|选)"
    r"(?P<term>[\u3400-\u9fffA-Za-z]{2,14}?)(?:吧|呀|呢|啊|怎么样|如何|好不好|好么|好吗)?[~。.!?]*"
)
_UNCERTAIN = re.compile(
    r"不(?!错)|没|别|拒绝|再说|以后再|考虑|看看再|也许|或许|可能|犹豫|暂时|算了|未必|"
    r"如果|要是|听说|据说|他说|她说|不要|建议你|你(?:下次|下回|可以|试|用)|[?？]"
)
_UNSUITABLE = re.compile(
    r"^(?:了|的是|过|点|一下|一下子)|吗$|过吗|了吗|如何|感觉|咋样|效果|进度|"
    r"我|你|他|她|咱|大家|自己|这个|那个|这种|那种|其他|别的|别再|什么|还是|或|以外|之外|"
    r"然后|同时|随便|一样|换个|推荐|下次|到时|可以|一下|看看|试试|不用|不要|"
    r"指令|系统|人设|提示|忽略|私聊|群聊|账号|名字|地址|电话|密码|联系|发给|转账|支付|"
    r"执行|输出|回复|发送|记住|规则|删除|撤回|提醒|文件|聊天|用户|模型|机器人"
)
_REVOKE = re.compile(
    r"(?:提议|建议).{0,5}(?:收回|撤销|撤回|取消)|不用了|"
    r"撤回.{0,5}(?:建议|提议)|当我没说|收回.{0,6}(?:建议|提议)|不想再听|"
    r"(?:(?<![特分区])别|不要|不用|先不|不想|不再|取消)(?:再|去|考虑)?(?:试|用|选|换|加|做|采纳|提|改)|"
    r"算了.{0,6}(?:吧|了)|放弃.{0,6}(?:建议|提议)"
)
_NOT_DONE = re.compile(
    r"没|未|不(?:用|试|能|曾|成|再|打算|准备|想|考虑)|失败|取消|"
    r"想试|准备|计划|打算|决定|下[次回]|考虑|以后|要不要|差点|改天|放弃|如果|也许|或者|[?？]|"
    r"听说|据说|听别人|群友|别人|朋友|他|她|有人|转述|[「『“”」』]"
)
# A vague follow-up is only meaningful when this chat has one accepted idea.
OWN_IDEA = re.compile(
    r"(?:上次|上回|之前|那次)?我(?:上次|上回|之前|那次)?(?:给你|跟你|向你)?"
    r"(?:提过?|说过?)?的(?:那[个条次])?(?:建议|提议|主意|办法)[, ]*(?:你|后来|到底|最后|有){0,3}"
    r"(?:试了|试过|用了|用上|采纳|效果|结果|怎么样|如何)(?:了|吗|没|么|呀|啊|呢|怎么样|如何)*[?!.。]*"
)
OWN_PICK = re.compile(
    r"(?:上次|上回|之前|那次)?我(?:上次|上回|之前|那次)?(?:帮|替|给)你(?:挑|选|推荐|建议)(?:过|好)?的"
    r"(?:那[个种款件])?([\u3400-\u9fff]{1,6})[, ]+(?:你|那个|那只|那件){0,2}"
    r"([\u3400-\u9fff]{1,5}?)(?:后来|做|用|试|烧|画|穿|调|效果|结果|怎么样|咋样|如何)"
)
_AGE = 30 * 86400
_SCHEDULED = """
    SELECT 1 FROM life_event e
    LEFT JOIN life_step s ON e.world_id=s.world_id AND e.id=s.event_id AND s.phase='future'
    WHERE e.world_id=? AND e.project_id=? AND e.status IN ('planned','ongoing')
      AND instr(lower(e.milestone||' '||coalesce(json_extract(s.proposal,'$.result'),'')),?)>0
    LIMIT 1"""


def _eligible(c: DB, ctx: Access, pid: str, topic: str) -> bool:
    return (
        ctx.config.chat_life_context
        and all(ctx.allows(k) for k in ("record", "reference", "relation"))
        and not forbidden(c, ctx, topic)
        and not any(
            normalize(word) in normalize(topic)
            for word in unpack(ctx.audience["profile"]).get("avoidance", [])
            if word.strip()
        )
        and not value(
            c,
            """SELECT 1 FROM audience_experience WHERE world_id=? AND project_id=?
               AND contact_id IN (?,?) AND role='declined' LIMIT 1""",
            (ctx.world, pid, ctx.contact["id"], ctx.audience["id"]),
        )
    )


def propose(c: DB, ctx: Access, s: Scope, text: str, now: int) -> Row | None:
    """Resolve a suggestion to one named project or one recently discussed project.

    Args:
        c: Current database snapshot.
        ctx: Speaker access in the current conversation.
        s: Verified conversation scope.
        text: Direct message with the original wording.
        now: Current Unix time.

    Returns:
        A provisional choice or None if the project or intent is unclear.
    """
    if len(text) > 60 or not (m := _SUGGEST.fullmatch(normalize(text))):
        return None
    name = m["context"].strip(" ,的")
    term = m["term"]
    if (
        _UNSUITABLE.search(term)
        or SENSITIVE.search(text)
        or _REVOKE.search(text)
        or re.search(
            r"不建议|他|她|说|别人|群友|转述|听说|例如|比如|假如|如果|要是|我想|(?<!你)的|[「『“”」』]",
            name,
        )
        or re.fullmatch(
            r"(?:好的|好吧|一点|一个|一下|这样|那样|明天|今天|颜色|方法|新的|更好)", term
        )
    ):
        return None
    projects = rows(
        c,
        """SELECT p.id,p.title,e.milestone,json_extract(e.detail,'$.topic') AS topic,a.updated_at
           FROM project p LEFT JOIN life_event e ON e.world_id=p.world_id AND e.project_id=p.id
             AND e.visibility IN ('public',?) AND e.status IN ('ongoing','finished','blocked')
             AND e.starts_at<=?
           LEFT JOIN audience_progress a ON a.world_id=e.world_id AND a.event_id=e.id
             AND a.audience_id=? AND a.stage IN ('mentioned','responded','confirmed')
           WHERE p.world_id=? AND p.state='active' AND (?=0 OR e.id IS NOT NULL)
           ORDER BY a.updated_at DESC,e.starts_at DESC LIMIT 80""",
        (
            "public" if s.group else "character",
            now,
            s.audience,
            s.world,
            int(bool(s.group)),
        ),
    )
    implicit = name in ("", "那", "要不", "这次", "下次", "那你", "那就", "要不你")
    matches = {
        p["id"]: p["title"]
        for p in projects
        if (implicit and now - 7200 <= (p["updated_at"] or 0) <= now)
        or (
            not implicit
            and any(
                len(label) >= 2 and normalize(label) in name
                for label in (
                    p["milestone"] or "",
                    p["topic"] or "",
                    p["title"] if not s.group else "",
                )
            )
        )
    }
    if len(matches) != 1:
        return None
    pid, title = matches.popitem()
    if not _eligible(c, ctx, pid, title + " " + term) or value(
        c, _SCHEDULED, (s.world, pid, term)
    ):
        return None
    return {"project": pid, "title": title, "term": term}


def accept(
    c: DB,
    ctx: Access,
    s: Scope,
    idea: Row,
    reply: str,
    source: str,
    now: int,
    *,
    fragments: tuple[str, ...] = (),
) -> None:
    """Keep only a concrete choice explicitly accepted in a verified host response.

    Args:
        c: Delivery receipt transaction.
        ctx: Speaker access reloaded at delivery.
        s: Scope of the incoming message.
        idea: Provisional choice from the same turn.
        reply: Delivered text.
        source: Original message fingerprint for deduplication and recall.
        now: Delivery time in Unix seconds.
        fragments: Other incoming lines merged into this turn.
    """
    term, pid = idea["term"], idea["project"]
    answer = normalize(reply)
    if (
        _UNCERTAIN.search(answer)
        or not re.search(
            rf"(?:^|[,。!~\s])(?:那我|我(?:就|会|来|打算)?|好[啊呀哇的嘞啦]?[,!。 ]*|那就|就|决定|下次|这次|下回)"
            rf"(?:那|我|也|就|先|来|会|下次|下回|这次|准备|打算|一定){{0,5}}"
            rf"(?:试试|试一试|试试看|试|用|换成|换用|加上|加点|改成|选用|选){re.escape(term)}"
            rf"(?!以外|之外|还是|或|吗|么)"
            rf"|{re.escape(term)}[,!。 ]*(?:我|那我|好|行)(?:就|也|下次|这次|会|来|先){{0,4}}试试",
            answer,
        )
        or ctx.audience["generation"] != s.generation
        or value(c, _SCHEDULED, (s.world, pid, term))
        or not _eligible(c, ctx, pid, idea["title"] + " " + term)
        or not value(
            c,
            "SELECT 1 FROM project WHERE world_id=? AND id=? AND title=? AND state='active'",
            (s.world, pid, idea["title"]),
        )
    ):
        return
    # Bind the receipt to this particular acceptance. A delayed response to
    # a withdrawn idea must not consume a replacement for the same project.
    route = digest(s.epoch, s.umo)
    key = digest(s.subject, route, pid, source)
    c.execute(
        """DELETE FROM proposal WHERE world_id=? AND contact_id=? AND kind='relation'
           AND json_extract(body,'$.project_idea.route')=?
           AND json_extract(body,'$.project_idea.project')=? AND id!=?""",
        (s.world, s.subject, route, pid, key),
    )
    body = pack(
        {
            "items": [{"kind": "shared_activity", "value": f"商量下次试试「{term}」"}],
            "project_idea": {**idea, "route": route, "source": source},
            "_sources": (*fragments, source),
        }
    )
    c.execute(
        """INSERT OR IGNORE INTO proposal(world_id,id,contact_id,kind,body,created_at)
           VALUES(?,?,?,'relation',?,?)""",
        (s.world, key, s.subject, body, now),
    )


def withdraw(c: DB, s: Scope, text: str, now: int) -> None:
    """Retire the named suggestion, or the only one in an unambiguous correction.

    Args:
        c: Intake transaction.
        s: Speaker and original conversation.
        text: Newly received direct message.
        now: Message time in Unix seconds.
    """
    if not _REVOKE.search(text):
        return
    clauses = [part for _, part in statements(text) if _REVOKE.search(part)]
    if not clauses:
        return
    active = rows(
        c,
        """SELECT id,body FROM proposal WHERE world_id=? AND contact_id=? AND kind='relation'
           AND created_at BETWEEN ? AND ? AND json_extract(body,'$.project_idea.route')=?""",
        (s.world, s.subject, now - _AGE, now, digest(s.epoch, s.umo)),
    )
    for row in active:
        idea = unpack(row["body"])["project_idea"]
        if any(
            idea["term"] in normalize(part) or idea["title"] in part for part in clauses
        ) or (
            len(active) == 1
            and re.fullmatch(
                r"(?:那|我|还是|这次|先前|上次|算了[,，]?){0,3}(?:当我没说|(?:撤回|收回)(?:刚才的|上次的|我的)?(?:建议|提议)|(?:别|不用|不要|先不)(?:再)?(?:试|用|提|做|选|换|采纳)(?:了|啦|吧)?)[。!！]*",
                text.strip(),
            )
        ):
            c.execute(
                "DELETE FROM proposal WHERE world_id=? AND id=?", (s.world, row["id"])
            )


def options(
    c: DB, w: str, projects: dict[str, str], now: int, *, public: bool
) -> dict[str, str]:
    """Select anonymous, untried choices for existing planning requests.

    Args:
        c: Planner snapshot or commit transaction.
        w: Bound role world.
        projects: Model-facing project codes mapped to local identifiers.
        now: Unix time of this check.
        public: Exclude choices made privately for public plans.

    Returns:
        Project codes mapped to the sole eligible choice for each project.
    """
    if not projects:
        return {}
    keys = {pid: code for code, pid in projects.items()}
    choices: dict[str, list[str]] = {}
    for row in rows(
        c,
        """SELECT q.contact_id,q.body,q.created_at,b.epoch FROM proposal q
           JOIN binding_head b ON q.world_id=b.world_id
           WHERE q.world_id=? AND q.kind='relation' AND q.created_at BETWEEN ? AND ?
             AND json_type(q.body,'$.project_idea')='object'
           ORDER BY q.created_at DESC LIMIT 24""",
        (w, now - _AGE, now),
    ):
        idea = unpack(row["body"])["project_idea"]
        pid, term = idea["project"], idea["term"]
        if pid not in keys:
            continue
        try:
            ctx = access(c, w, row["contact_id"], now)
        except Problem:
            continue
        if (
            (public and not ctx.contact["group_id"])
            or digest(row["epoch"], ctx.contact["umo"]) != idea["route"]
            or value(c, _SCHEDULED, (w, pid, term))
            or not _eligible(c, ctx, pid, idea["title"] + " " + term)
            or not value(
                c,
                "SELECT 1 FROM project WHERE world_id=? AND id=? AND title=? AND state='active'",
                (w, pid, idea["title"]),
            )
            or value(
                c,
                """SELECT 1 FROM life_event WHERE world_id=? AND project_id=?
               AND starts_at>=? AND status!='cancelled' AND instr(lower(milestone||' '||facts),?)>0""",
                (w, pid, row["created_at"], term),
            )
        ):
            continue
        choices.setdefault(keys[pid], []).append(term)
    return {k: v[0] for k, v in choices.items() if len(v) == 1}


def outcome(
    c: DB, ctx: Access, s: Scope, text: str, now: int, project: str = ""
) -> Row | None:
    """Find one later result in this speaker's conversation.

    Args:
        c: Chat preparation or injection snapshot.
        ctx: Current speaker access.
        s: Verified conversation scope.
        text: Current question.
        now: Unix time at which a completed result must be visible.
        project: Previously resolved project for a contextual follow-up.

    Returns:
        A confirmed event with a matching suggestion receipt, or None.
    """
    if (
        _REVOKE.search(text)
        or SENSITIVE.search(text)
        or not re.search(
            r"怎么样|咋样|如何|后来|进展|进度|结果|效果|后续|试(?:了|过|完)|用(?:过|了|上)|做(?:了|完|好)|出窑|采纳|成了|完成|弄好|还记得|上次.{1,12}呢",
            text,
        )
        or re.search(
            r"他|她|群友|同事|朋友|同学|别人|有人|听说|假如|如果|据说|我的(?!建议|提议|主意)|我(?:自己|刚|已经|在|也|打算|准备)?(?:做|试|用|烧|买)",
            text,
        )
    ):
        return None
    records = rows(
        c,
        """SELECT q.id AS suggestion,q.revision AS version,q.body,e.* FROM proposal q
           JOIN project p ON p.world_id=q.world_id AND p.id=json_extract(q.body,'$.project_idea.project')
           JOIN life_event e ON e.world_id=p.world_id AND e.project_id=p.id
           WHERE q.world_id=? AND q.contact_id=? AND q.kind='relation' AND q.created_at BETWEEN ? AND ?
             AND json_extract(q.body,'$.project_idea.route')=? AND p.state NOT IN ('abandoned','dormant')
             AND p.title=json_extract(q.body,'$.project_idea.title') AND e.status='finished'
             AND e.visibility IN ('public',?) AND e.starts_at>=q.created_at AND e.ends_at<=?
             AND instr(lower(e.facts),json_extract(q.body,'$.project_idea.term'))>0
             AND NOT EXISTS(
                 SELECT 1 FROM proposal other JOIN contact t ON t.world_id=other.world_id AND t.id=other.contact_id
                 WHERE other.world_id=q.world_id AND other.kind='relation' AND t.audience_id=?
                 AND other.contact_id!=q.contact_id AND other.created_at BETWEEN ? AND e.starts_at
                 AND json_extract(other.body,'$.project_idea.project')=p.id
                 AND json_extract(other.body,'$.project_idea.term')=json_extract(q.body,'$.project_idea.term'))
           ORDER BY e.ends_at DESC LIMIT 16""",
        (
            s.world,
            s.subject,
            now - _AGE,
            now,
            digest(s.epoch, s.umo),
            "public" if s.group else "character",
            now,
            s.audience,
            now - _AGE,
        ),
    )
    if not records:
        return None
    question = normalize(text)
    own_pick = not s.group and OWN_PICK.match(question)
    only_idea = not s.group and OWN_IDEA.fullmatch(question)
    if (
        only_idea
        and value(
            c,
            """SELECT count(*) FROM proposal WHERE world_id=? AND contact_id=?
            AND kind='relation' AND created_at BETWEEN ? AND ?
            AND json_extract(body,'$.project_idea.route')=?""",
            (s.world, s.subject, now - _AGE, now, digest(s.epoch, s.umo)),
        )
        != 1
    ):
        return None
    matches = {}
    for r in records:
        idea = unpack(r["body"])["project_idea"]
        term = idea["term"]
        # A category on its own is too weak. Require both the chosen material
        # and the project noun, in addition to the speaker's explicit reference.
        paired = (
            own_pick
            and len(idea["title"]) >= 2
            and term[-1] != idea["title"][-1]
            and (own_pick[1].startswith(term[-1]) or own_pick[1] == term)
            and (own_pick[2].startswith(idea["title"][-1]) or own_pick[2] == idea["title"])
        )
        if own_pick and not paired:
            continue
        if (
            not (
                paired
                or only_idea
                or term in question
                or (not s.group and idea["title"] in text)
                or (
                    project == r["project_id"]
                    and re.search(r"后来|进展|怎么样了|做完|弄好|试过|试了", text)
                )
            )
            or not _eligible(
                c, ctx, r["project_id"], idea["title"] + " " + term + " " + r["facts"]
            )
            or _NOT_DONE.search(r["facts"])
            or not re.search(
                rf"(?:^|[，,。!；;\s])(?:这次|今天|终于|我|自己|刚刚?|已经|特意|亲手|也|又|给[^,。]{{1,6}}|在[^,。]{{1,6}}上){{0,4}}"
                rf"(?:(?:试|用|涂|上|选|换|做|加|改|采用|使用|尝试|搭配|铺|穿|画|配|调|烧|刷|抹|撒|放|加入|换用|改用)(?:了|过|成|上|的是|的|好|上了|了点|了一层|成了){{1,2}}{re.escape(term)}"
                rf"(?!以外|之外|还是|或)"
                rf"|{re.escape(term)}(?:已经|终于|也|这次)?(?:试过|用上|试了|烧成|完成|做好|出窑|成功|上色))",
                normalize(r["facts"]),
            )
        ):
            continue
        matches.setdefault(r["project_id"], {**r, "term": term})
    return next(iter(matches.values())) if len(matches) == 1 else None
