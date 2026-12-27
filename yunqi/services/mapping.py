"""Recipient-by-recipient transfer. Never infer possession from nicknames or a UMO string."""

from __future__ import annotations

from ..domain.core import Conflict, Incoming, Problem, Row, Target, phrase_key, uid, unpack
from ..domain.policy import SUPPORTED_CONTACTS, access
from ..domain.settings import Address, Relation
from ..storage.database import DB, audit, changed, need, one, rows, value
from . import bindings, people, platforms


def _apply(c: DB, transfer: Row, src: str, dst: str, now: int) -> None:
    source, w = transfer["source"], transfer["target"]
    selected = set(unpack(transfer["selection"]))
    old, new = access(c, source, src, now), access(c, w, dst, now)
    old.require("reference")
    new.require("record")
    a, b = old.contact, new.contact
    if (a["kind"], bool(a["person_id"])) != (b["kind"], bool(b["person_id"])):
        raise Problem("群聊、群成员和私聊只能在相同范围间映射。")
    if b["revision"] > 1:
        raise Conflict("新对象已有修改，不能覆盖。")
    if b["person_id"]:
        info = people.detail(c, source, src, now)
        if "addresses" in selected:
            people._address(
                c,
                b,
                Address.model_validate(info["address"]),
                "self" if info["effective_address"]["source"] == "self" else "admin",
            )
        if "relations" in selected:
            old.require("relation")
            r = Relation.model_validate(
                {k: info["relation"][k] for k in Relation.model_fields}
            )
            c.execute(
                "UPDATE contact SET profile=? WHERE world_id=? AND id=?",
                (a["profile"], w, dst),
            )
            people.update_relation(
                c,
                {**b, "profile": a["profile"]},
                r,
                now,
                kind="transfer",
                prior_stage=info["relation"]["stage"]
                if old.config.stages == new.config.stages
                else "",
            )
    elif "groups" in selected:
        c.execute(
            "UPDATE contact SET profile=?,overrides=? WHERE world_id=? AND id=?",
            (a["profile"], a["overrides"], w, dst),
        )
    # Only copy human-authored local phrases. Learned sources remain revocable in the old scope.
    if "learning" in selected and (not b["person_id"] or b["kind"] == "private"):
        copied = c.execute(
            """INSERT INTO phrase SELECT ?,p.id,?,p.kind,p.term,p.meaning,p.example,p.avoid,'pending',p.confidence,p.expires_at,?,1
            FROM phrase p WHERE p.world_id=? AND p.audience_id=? AND p.state IN ('understand','use','frozen')
            AND NOT EXISTS(SELECT 1 FROM evidence_link e WHERE e.world_id=p.world_id AND e.phrase_id=p.id)
            RETURNING id,audience_id,kind,term,meaning""",
            (w, b["audience_id"], now, source, a["audience_id"]),
        )
        c.executemany(
            """INSERT INTO phrase_meta(world_id,phrase_id,triggers,canonical)
            VALUES(?,?,coalesce((SELECT triggers FROM phrase_meta WHERE world_id=? AND phrase_id=?),'[]'),?)""",
            (
                (
                    w,
                    r["id"],
                    source,
                    r["id"],
                    phrase_key(r["audience_id"], r["kind"], r["term"], r["meaning"]),
                )
                for r in copied
            ),
        )
    # Preserve the source of a refusal so a personal opt-out never becomes an admin policy.
    denials = {
        r["action"]: r["until"]
        for r in rows(
            c,
            """SELECT action,CASE WHEN count(expires_at)=count(*) THEN max(expires_at) END AS until
            FROM policy WHERE world_id=? AND effect='deny' AND (expires_at IS NULL OR expires_at>?)
            AND (audience_id IS NULL OR audience_id=?) AND (person_id IS NULL OR person_id=?) GROUP BY action""",
            (source, now, a["audience_id"], a["person_id"]),
        )
    }
    denials.update(dict.fromkeys(old.config.denied))
    c.executemany(
        "INSERT INTO policy VALUES(?,?,?,?,?,'deny',?,1)",
        (
            (w, uid(), b["audience_id"], b["person_id"], action, until)
            for action, until in denials.items()
        ),
    )
    if "interests" in selected:
        c.execute(
            """INSERT INTO audience_experience SELECT ?,?,e.project_id,'declined',? FROM audience_experience e
            JOIN project p ON p.id=e.project_id AND p.world_id=?
            WHERE e.world_id=? AND e.contact_id=? AND e.role='declined'""",
            (w, dst, now, w, source, src),
        )
    c.execute(
        """INSERT OR IGNORE INTO consent SELECT ?,?,purpose,source,'deny',?,expires_at,1 FROM consent
          WHERE world_id=? AND contact_id=? AND effect='deny'""",
        (w, dst, now, source, src),
    )
    c.execute("UPDATE contact SET revision=revision+1 WHERE world_id=? AND id=?", (w, dst))
    changed(
        c.execute(
            "UPDATE mapping SET applied=1,revision=revision+1 WHERE transfer_id=? AND source_id=? AND source_ok AND dest_ok AND applied=0",
            (transfer["id"], src),
        )
    )
    audit(c, w, "admin", "mapping.apply", dst)


def propose(c: DB, w: str, source: str, target: str, now: int) -> str:
    """Require explicit selection for each pair and bilateral confirmation across logins."""
    tx = need(c, "SELECT * FROM transfer WHERE target=? AND status='staged'", (w,))
    old = bindings.binding(c, tx["source"], editable=False)
    new = bindings.binding(c, w, editable=False)
    if old["state"] != "retired" or new["state"] != "paused":
        raise Conflict()
    a = access(c, tx["source"], source, now).contact
    b = access(c, w, target, now).contact
    if a["kind"] != b["kind"] or bool(a["person_id"]) != bool(b["person_id"]):
        raise Problem("请匹配相同类型的对象。")
    if not set(unpack(tx["selection"])) & (
        {"relations", "addresses", "learning"} if a["person_id"] else {"groups", "learning"}
    ):
        raise Problem("本次未选择相应类别的迁移。")
    if (
        a["group_id"]
        and a["person_id"]
        and not value(
            c,
            "SELECT 1 FROM mapping WHERE transfer_id=? AND source_id=? AND dest_id=? AND applied=1",
            (tx["id"], a["audience_id"], b["audience_id"]),
        )
    ):
        raise Problem("请先确认该群聊的映射。")
    match = bool(
        old["host_key"] == new["host_key"]
        and value(
            c,
            """SELECT 1 FROM audience_endpoint x JOIN audience_endpoint y USING(platform,adapter,bot_account)
        WHERE x.world_id=? AND x.audience_id=? AND y.world_id=? AND y.audience_id=?""",
            (tx["source"], a["audience_id"], w, b["audience_id"]),
        )
        and a["group_id"] == b["group_id"]
        and a["account_id"] == b["account_id"]
    )
    if not match and not platforms.enabled(c, w, b["adapter"]):
        raise Conflict("请先为新角色开启目标会话的平台实例，再创建跨账号映射。")
    if value(
        c,
        "SELECT 1 FROM mapping WHERE transfer_id=? AND (source_id=? OR dest_id=?)",
        (tx["id"], source, target),
    ):
        raise Conflict("原对象或目标已有映射。")
    code = uid()[:10]
    c.execute(
        "INSERT INTO mapping(transfer_id,source_id,dest_id,source_ok,dest_ok,code,created_at) VALUES(?,?,?,?,?,?,?)",
        (tx["id"], source, target, match, match, code, now),
    )
    if match:
        _apply(c, tx, source, target, now)
    return code


def pending_confirmations(c: DB, now: int) -> dict[str, dict[str, int]]:
    """Index only the original sessions awaiting an explicit migration confirmation."""
    pending: dict[str, dict[str, int]] = {}
    for r in rows(
        c,
        """SELECT d.umo,m.code,m.created_at FROM mapping m
               JOIN transfer t ON t.id=m.transfer_id
               JOIN contact a ON a.world_id=t.source AND a.id=m.source_id
               JOIN audience_endpoint d ON d.world_id=a.world_id AND d.audience_id=a.audience_id
               JOIN contact b ON b.world_id=t.target AND b.id=m.dest_id
               JOIN audience_endpoint e ON e.world_id=b.world_id AND e.audience_id=b.audience_id
               JOIN platform_enabled p ON p.world_id=t.target AND p.adapter=e.adapter
               WHERE t.status='staged' AND m.source_ok=0 AND m.applied=0 AND m.created_at>=?""",
        (now - 86400,),
    ):
        pending.setdefault(r["umo"], {})[r["code"]] = r["created_at"] + 86400
    return pending


def confirmation(
    c: DB, inc: Incoming, code: str, group_admin: bool
) -> tuple[Row, Row, str]:
    """Verify both the opted-in destination and the live session of the confirming side."""
    m = need(
        c,
        "SELECT * FROM mapping WHERE code=? AND applied=0 AND created_at>=?",
        (code, inc.at - 86400),
    )
    tx = need(
        c, "SELECT * FROM transfer WHERE id=? AND status='staged'", (m["transfer_id"],)
    )
    if (
        bindings.binding(c, tx["source"], editable=False)["state"] != "retired"
        or bindings.binding(c, tx["target"], editable=False)["state"] != "paused"
    ):
        raise Conflict("目标角色已变更，请重新选择。")
    destination = access(c, tx["target"], m["dest_id"], inc.at).contact
    if not platforms.enabled(c, tx["target"], destination["adapter"]):
        raise Conflict("新角色的平台实例已关闭，请先开启后再确认映射。")
    for key, contact, flag in (
        ("source", "source_id", "source_ok"),
        ("target", "dest_id", "dest_ok"),
    ):
        w = tx[key]
        # An archived source cannot be switched on. Only the outstanding
        # confirmation for its exact original session is allowed through.
        if key == "source" and m["source_ok"]:
            continue
        t = destination if key == "target" else access(c, w, m[contact], inc.at).contact
        if (
            Target.from_row(
                need(
                    c,
                    """SELECT b.host_key,d.platform,d.adapter,d.bot_account,b.persona_key,b.persona_name FROM current_binding b JOIN audience_endpoint d USING(world_id) WHERE b.world_id=? AND d.audience_id=?""",
                    (w, t["audience_id"]),
                )
            )
            != inc.target
            or (t["group_id"] or "") != inc.group
            or not value(
                c,
                "SELECT 1 FROM audience_endpoint WHERE world_id=? AND audience_id=? AND umo=?",
                (w, t["audience_id"], inc.umo),
            )
            or (t["person_id"] and t["account_id"] != inc.user)
            or (not t["person_id"] and not group_admin)
        ):
            continue
        return m, tx, flag
    raise Problem("请在映射对应的真实会话由本人或本群管理员确认。", 403)


def confirm(c: DB, inc: Incoming, code: str, group_admin: bool) -> str:
    """Confirm a single endpoint directly from its corresponding live platform session."""
    m, tx, flag = confirmation(c, inc, code, group_admin)
    if m[flag]:
        return "这一侧已经确认。"
    changed(
        c.execute(
            f"UPDATE mapping SET {flag}=1,revision=revision+1 WHERE code=? AND revision=?",
            (code, m["revision"]),
        )
    )
    if m["dest_ok" if flag == "source_ok" else "source_ok"]:
        _apply(c, tx, m["source_id"], m["dest_id"], inc.at)
        return "两侧均已确认。资料已映射，外发许可未转移。"
    return "已确认本侧，请在对应的另一会话确认。"


def listing(c: DB, w: str) -> Row:
    """Expose masked pairs, outstanding approvals and the transfer's selected sections."""
    tx = one(c, "SELECT * FROM transfer WHERE target=? AND status='staged'", (w,))
    if not tx:
        return {}
    pairs = rows(
        c,
        f"""SELECT m.code,m.revision,m.source_ok,m.dest_ok,m.applied,m.created_at,
           a.name AS old_name,b.name AS new_name FROM mapping m
           JOIN {SUPPORTED_CONTACTS} a ON a.world_id=? AND a.id=m.source_id
           JOIN {SUPPORTED_CONTACTS} b ON b.world_id=? AND b.id=m.dest_id
           WHERE m.transfer_id=? ORDER BY m.created_at DESC LIMIT 100""",
        (tx["source"], w, tx["id"]),
    )
    return {"source": tx["source"], "selection": unpack(tx["selection"]), "pairs": pairs}
