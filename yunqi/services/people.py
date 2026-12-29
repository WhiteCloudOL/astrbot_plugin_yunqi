"""Domain-scoped membership, consent, self-service and reversible relationship evidence."""

from __future__ import annotations

from ..domain import layers
from ..domain.core import (
    FOREVER,
    Conflict,
    Incoming,
    Problem,
    Row,
    Scope,
    Target,
    clock,
    day_bounds,
    digest,
    normalize,
    pack,
    uid,
    unpack,
)
from ..domain.decisions import intensity
from ..domain.policy import access, address, contact_row, policy_version, relation, settings
from ..domain.scopes import row_keys
from ..domain.settings import (
    ACTIONS,
    KINDS,
    Action,
    Address,
    Form,
    Kind,
    Permission,
    Profile,
    Relation,
    Rules,
    Title,
)
from ..storage.database import DB, audit, changed, need, one, rows, value
from . import platforms
from .bindings import locate, lookup


class Edit(Form):
    contact: Title
    revision: int
    profile: Profile | None = None
    address: Address | None = None
    relation: Relation | None = None
    rules: Rules | None = None
    kind_pins: list[Kind] | None = None
    permissions: dict[Action, Permission] | None = None
    account_denied: list[Action] | None = None
    clear_overrides: bool = False


def _touch(
    c: DB, w: str, aid: str, pid: str | None, name: str, at: int, *, reopen: bool = False
) -> Row:
    t = one(
        c,
        "SELECT * FROM contact WHERE world_id=? AND audience_id=? AND person_id IS ?",
        (w, aid, pid),
    )
    if t is None:
        ident = uid() if pid else aid
        c.execute(
            "INSERT INTO contact(world_id,id,audience_id,person_id,name,seen_at,last_in,generation) VALUES(?,?,?,?,?,?,?,1)",
            (w, ident, aid, pid, name, at, at),
        )
    else:
        ident = t["id"]
        if t["hidden"] and not reopen:
            return t
        c.execute(
            """UPDATE contact SET seen_at=max(seen_at,?),last_in=max(last_in,?),generation=generation+1,
            name=CASE WHEN ?<last_in OR ?='' THEN name ELSE ? END,hidden=0 WHERE world_id=? AND id=?""",
            (at, at, at, name, name, w, ident),
        )
    return need(c, "SELECT * FROM contact WHERE world_id=? AND id=?", (w, ident))


def ingest(
    c: DB,
    inc: Incoming,
    *,
    register: bool = False,
    observing: bool = False,
    restore: bool = False,
) -> Scope | None:
    """Resolve one immutable real route, avoiding private names in group membership."""
    if inc.target.platform == "webchat":
        return None
    b = locate(c, inc)
    if b is None or b["state"] not in ("active", "paused") or inc.bot:
        return None
    if b["state"] == "paused" and not register:
        return None
    w = b["world_id"]
    if not platforms.enabled(c, w, inc.target.adapter):
        return None
    s, cfg = settings(
        c,
        w,
        now=inc.at,
        contact={
            "kind": "group" if inc.group else "private",
            "platform": inc.target.platform,
            "adapter": inc.target.adapter,
            "bot_account": inc.target.bot_account,
            "umo": inc.umo,
        },
    )
    if inc.user in cfg.bots:
        return None
    if not inc.wake and not inc.command and not observing:
        return None
    endpoint = (inc.target.platform, inc.target.adapter, inc.target.bot_account)
    aid = value(
        c,
        """SELECT a.audience_id FROM audience_endpoint a
        WHERE a.world_id=? AND a.platform=? AND a.adapter=? AND a.bot_account=? AND a.umo=?""",
        (w, *endpoint, inc.umo),
    )
    if not aid and inc.group:
        aid = value(
            c,
            """SELECT a.id FROM audience a JOIN audience_endpoint d ON d.world_id=a.world_id AND d.audience_id=a.id
            WHERE a.world_id=? AND d.platform=? AND d.adapter=? AND d.bot_account=? AND a.group_id=?
            ORDER BY a.id LIMIT 1""",
            (w, *endpoint, inc.group),
        )
    pid = value(
        c,
        """SELECT id FROM person_source WHERE world_id=? AND platform=? AND adapter=? AND bot_account=? AND account_id=?""",
        (w, *endpoint, inc.user),
    )
    if aid:
        existing = need(c, "SELECT * FROM audience WHERE world_id=? AND id=?", (w, aid))
        if (existing["group_id"] or "") != inc.group or (
            not inc.group and existing["private_person"] != pid
        ):
            raise Problem("会话归属发生变化，已停止自动关联。", 409)
    if (
        inc.group
        and aid
        and value(c, "SELECT hidden FROM contact WHERE world_id=? AND id=?", (w, aid))
    ):
        return None
    control = need(c, "SELECT * FROM control WHERE id=1")
    former = (
        one(
            c,
            """SELECT id,hidden,generation,last_in FROM contact WHERE world_id=? AND audience_id=? AND person_id=?""",
            (w, aid, pid),
        )
        if aid and pid
        else None
    )
    if former and former["hidden"] and not restore:
        return None
    denied = (
        "record" in cfg.denied
        or "record" in unpack(control["permits"]).get("deny", [])
        or value(
            c,
            """SELECT 1 FROM policy WHERE world_id=? AND (audience_id IS NULL OR audience_id=?)
          AND (person_id IS NULL OR person_id=?) AND action='record' AND effect='deny'
          AND (expires_at IS NULL OR expires_at>?) AND (?=0 OR id NOT LIKE 'privacy-stop-%') LIMIT 1""",
            (w, aid, pid, inc.at, int(restore)),
        )
    )
    if denied:
        if not former or not inc.command or register or restore:
            return None
        # Allow self-service refusals and erasure without refreshing names, sessions or timestamps.
        return Scope(
            w,
            b["epoch"],
            aid,
            aid if inc.group else former["id"],
            former["id"] if inc.group else "",
            pid,
            inc.group,
            inc.umo,
            former["generation"],
            policy_version(s, control),
            inc.at,
        )
    if not c.execute(
        "INSERT OR IGNORE INTO inbox_seen VALUES(?,?,?)", (w, inc.fingerprint, inc.at)
    ).rowcount:
        return None
    if not pid:
        pid = uid()
        c.execute(
            "INSERT INTO person VALUES(?,?,?,?)", (w, pid, digest(*endpoint, inc.user), "")
        )
        c.execute(
            "INSERT INTO person_source VALUES(?,?,?,?,?,?)", (w, pid, *endpoint, inc.user)
        )
    if not aid:
        aid = uid()
        c.execute(
            "INSERT INTO audience VALUES(?,?,?,?,?,?)",
            (
                w,
                aid,
                digest(*endpoint, inc.umo),
                "group" if inc.group else "private",
                inc.group or None,
                None if inc.group else pid,
            ),
        )
        c.execute(
            "INSERT INTO audience_endpoint VALUES(?,?,?,?,?,?)",
            (w, aid, *endpoint, inc.umo),
        )
    attached = c.execute(
        """INSERT INTO route VALUES(?,?,?,?,?) ON CONFLICT(world_id,umo) DO UPDATE SET
        seen_at=max(seen_at,excluded.seen_at),epoch=excluded.epoch
        WHERE route.audience_id=excluded.audience_id""",
        (w, inc.umo, aid, inc.at, b["epoch"]),
    )
    if not attached.rowcount:
        # A new login can reuse the very same UMO. Retire work for its previous
        # recipient before logging back in could make an old job eligible again.
        c.execute(
            "UPDATE route SET audience_id=?,seen_at=?,epoch=? WHERE world_id=? AND umo=?",
            (aid, inc.at, b["epoch"], w, inc.umo),
        )
        c.execute(
            "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
            (w,),
        )
        s["security_version"] += 1
        platforms.retire(c, w, inc.at, reason="binding_changed")
    if inc.group:
        group = _touch(c, w, aid, None, inc.group_name, inc.at)
        if group["hidden"]:
            return None
    # Persona resolution can finish out of order. A late message is still
    # evidence, but cannot replace a newer display name or administrator flag.
    latest = not former or inc.at >= former["last_in"]
    c.execute(
        """INSERT INTO membership VALUES(?,?,?,?,1) ON CONFLICT(world_id,audience_id,person_id) DO UPDATE SET
       local_name=CASE WHEN ? AND excluded.local_name<>'' THEN excluded.local_name ELSE local_name END,active=1""",
        (w, aid, pid, inc.name, latest),
    )
    t = _touch(c, w, aid, pid, inc.name, inc.at, reopen=restore)
    if inc.host_admin is not None and latest:
        # Pin the member's actual origin even in a session-isolated group.
        prior = one(
            c, "SELECT * FROM primary_host WHERE world_id=? AND contact_id=?", (w, t["id"])
        )
        if (
            prior is None
            or prior["umo"] != inc.umo
            or prior["epoch"] != b["epoch"]
            or bool(prior["admin"]) != inc.host_admin
            or (inc.host_admin and prior["valid_until"] < inc.at + 60)
        ):
            c.execute(
                """INSERT INTO primary_host VALUES(?,?,?,?,?,?)
                ON CONFLICT(world_id,contact_id) DO UPDATE SET umo=excluded.umo,epoch=excluded.epoch,
                admin=excluded.admin,valid_until=excluded.valid_until""",
                (
                    w,
                    t["id"],
                    inc.umo,
                    b["epoch"],
                    inc.host_admin,
                    inc.at + 150 if inc.host_admin else 0,
                ),
            )
            if bool(prior and prior["admin"]) != inc.host_admin:
                c.execute(
                    "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
                    (w,),
                )
                s["security_version"] += 1
        initialize_primary_relation(c, w, t["id"], inc.at)
    primary = group if inc.group else t
    c.execute(
        "UPDATE world_settings SET last_seen=max(last_seen,?) WHERE world_id=? AND last_seen<?",
        (inc.at, w, inc.at - 30),
    )
    return Scope(
        w,
        b["epoch"],
        aid,
        primary["id"],
        t["id"] if inc.group else "",
        pid,
        inc.group,
        inc.umo,
        primary["generation"],
        policy_version(s, control),
        inc.at,
        former["last_in"] if former else 0,
    )


def attach(c: DB, recent: list[tuple[Target, str, str, str, int]], tz: str) -> int:
    """Attach verified metadata without simulating a message or granting permission.

    Args:
        c: Current writer connection.
        tz: Default time zone for new roles.
        recent: Host-selected conversations for a currently verified login.

    Returns:
        Number of previously unknown contacts. Existing records are never refreshed
        here, including hidden contacts and records owned by a previous login.
    """
    now = clock()
    denied = unpack(need(c, "SELECT permits FROM control WHERE id=1")["permits"]).get(
        "deny", []
    )
    if "record" in denied:
        return 0
    added = 0
    for target, umo, group, user, seen_at in recent:
        if target.platform == "webchat":
            continue
        endpoint = target.platform, target.adapter, target.bot_account
        if value(
            c,
            """SELECT 1 FROM audience_endpoint d JOIN current_binding b USING(world_id)
        WHERE b.host_key=? AND d.adapter=? AND d.umo=? AND (d.bot_account<>? OR d.platform<>?) LIMIT 1""",
            (target.host_key, target.adapter, umo, target.bot_account, target.platform),
        ):
            continue
        b = lookup(c, target, group)
        if (
            not b
            or b["state"] != "active"
            or not platforms.enabled(c, b["world_id"], target.adapter)
        ):
            continue
        w = b["world_id"]
        # Switching off per-member group sessions changes the origin string
        # without changing the group or its existing contact policy.
        if value(
            c,
            """SELECT 1 FROM audience_endpoint d JOIN audience a
               ON a.world_id=d.world_id AND a.id=d.audience_id
               WHERE d.world_id=? AND d.platform=? AND d.adapter=? AND d.bot_account=?
               AND (d.umo=? OR (?<>'' AND a.group_id=?)) LIMIT 1""",
            (w, *endpoint, umo, group, group),
        ):
            continue
        _, cfg = settings(c, w, adapter=target.adapter)
        if "record" in cfg.denied or (user and user in cfg.bots):
            continue
        pid = (
            value(
                c,
                "SELECT id FROM person_source WHERE world_id=? AND platform=? AND adapter=? AND bot_account=? AND account_id=?",
                (w, *endpoint, user),
            )
            if user
            else None
        )
        if value(
            c,
            """SELECT 1 FROM policy WHERE world_id=? AND audience_id IS NULL AND (person_id IS NULL OR person_id=?)
                  AND action='record' AND effect='deny' AND (expires_at IS NULL OR expires_at>?) LIMIT 1""",
            (w, pid, now),
        ):
            continue
        if user and not pid:
            pid = uid()
            c.execute(
                "INSERT INTO person VALUES(?,?,?,?)", (w, pid, digest(*endpoint, user), "")
            )
            c.execute(
                "INSERT INTO person_source VALUES(?,?,?,?,?,?)", (w, pid, *endpoint, user)
            )
        aid = uid()
        c.execute(
            "INSERT INTO audience VALUES(?,?,?,?,?,?)",
            (
                w,
                aid,
                digest(*endpoint, umo),
                "group" if group else "private",
                group or None,
                pid,
            ),
        )
        c.execute(
            "INSERT INTO audience_endpoint VALUES(?,?,?,?,?,?)", (w, aid, *endpoint, umo)
        )
        if pid:
            c.execute("INSERT INTO membership VALUES(?,?,?,?,1)", (w, aid, pid, ""))
        ident = uid() if pid else aid
        c.execute(
            "INSERT INTO contact(world_id,id,audience_id,person_id,seen_at) VALUES(?,?,?,?,?)",
            (w, ident, aid, pid, seen_at),
        )
        c.execute(
            "INSERT OR IGNORE INTO route VALUES(?,?,?,?,?)",
            (w, umo, aid, seen_at, b["epoch"]),
        )
        if pid:
            initialize_primary_relation(c, w, ident, now)
        added += 1
    return added


def watched_groups(c: DB, now: int) -> list[Row]:
    """Find active observation routes, including groups following a role default.

    Args:
        c: Current read transaction.
        now: Current UTC seconds for temporary grants and overrides.

    Returns:
        A dispatch index only. Every arrival still checks group and member access.
    """
    groups = rows(
        c,
        """SELECT b.world_id,b.adapter,a.group_id,t.id FROM enabled_audience b
        JOIN audience a ON a.world_id=b.world_id AND a.id=b.audience_id
        JOIN contact t ON t.world_id=b.world_id AND t.id=b.audience_id
        WHERE b.state='active' AND b.platform!='webchat' AND a.kind='group' AND t.hidden=0""",
    )
    active = {}
    for group in groups:
        ctx = access(c, group["world_id"], group["id"], now)
        if (
            ctx.allows("observe")
            and ctx.allows("record")
            and (ctx.rules.air != "off" or ctx.allows("group_reply"))
        ):
            key = group["adapter"], group["group_id"]
            active[key] = {"adapter": key[0], "group_id": key[1]}
    return list(active.values())


def display(t: Row) -> str:
    """Show an explicit local label or a name from the same contact scope."""
    return (
        unpack(t.get("profile")).get("label")
        or (
            t.get("name")
            if t.get("name")
            not in (t.get("account_id"), t.get("group_id"), "N/A", "unknown")
            else ""
        )
        or ("未命名群聊" if not t["person_id"] else "未命名用户")
    )


def list_people(
    c: DB,
    w: str,
    q: str = "",
    kind: str = "",
    after: str = "",
    group: str = "",
    limit: int = 30,
    modified: bool = False,
    adapter: str = "",
    linked_from: str = "",
) -> Row:
    """Search only management identifiers, local labels and recognition aliases."""
    where = ["t.world_id=?", "t.hidden=0", "d.platform IS NOT 'webchat'"]
    args: list = [w]
    if linked_from:
        source = contact_row(c, w, linked_from)
        where.append("t.person_id=? AND t.id<>? AND (a.kind='private' OR ?=0)")
        args.extend(
            (source["person_id"] or "", linked_from, int(source["kind"] == "group"))
        )
    if adapter:
        where.append("d.adapter=?")
        args.append(adapter)
    if kind in ("private", "group", "member", "target"):
        where.append(
            {
                "private": "a.kind='private'",
                "group": "t.person_id IS NULL",
                "member": "a.kind='group' AND t.person_id IS NOT NULL",
                "target": "(a.kind='private' OR t.person_id IS NULL)",
            }[kind]
        )
    if group:
        where.append("t.audience_id=?")
        args.append(group)
    if q:
        where.append("""(instr(lower(t.name),lower(?)) OR instr(lower(json_extract(t.profile,'$.label')),lower(?))
            OR instr(a.group_id,?) OR instr(p.account_id,?) OR instr(lower(g.name),lower(?)) OR instr(lower(json_extract(g.profile,'$.label')),lower(?)) OR EXISTS(SELECT 1 FROM person_alias al
            WHERE al.world_id=t.world_id AND al.audience_id=t.audience_id AND al.person_id=t.person_id
            AND al.role='recognize' AND instr(al.normalized,?)))""")
        args.extend((q, q, q, q, q, q, normalize(q)))
    if modified:
        where.append("(t.revision>1 OR t.mute_until>0 OR t.overrides<>'{}')")
    if after:
        cursor = need(
            c,
            "SELECT t.seen_at,t.id,(a.kind='group' AND t.person_id IS NOT NULL) AS member FROM contact t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id WHERE t.world_id=? AND t.id=?",
            (w, after),
        )
        where.append("""((a.kind='group' AND t.person_id IS NOT NULL)>? OR
            ((a.kind='group' AND t.person_id IS NOT NULL)=? AND (t.seen_at<? OR (t.seen_at=? AND t.id>?))))""")
        args.extend(
            (
                cursor["member"],
                cursor["member"],
                cursor["seen_at"],
                cursor["seen_at"],
                after,
            )
        )
    items = rows(
        c,
        f"""SELECT t.*,a.kind,a.group_id,p.account_id,d.platform,d.adapter,g.name AS group_name,g.profile AS group_profile
        FROM contact t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
        LEFT JOIN audience_endpoint d ON d.world_id=t.world_id AND d.audience_id=t.audience_id
        LEFT JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
        LEFT JOIN contact g ON g.world_id=t.world_id AND g.id=t.audience_id
        WHERE {" AND ".join(where)} ORDER BY (a.kind='group' AND t.person_id IS NOT NULL),t.seen_at DESC,t.id LIMIT ?""",
        [*args, limit + 1],
    )
    result = []
    for t in items[:limit]:
        k = "member" if t["kind"] == "group" and t["person_id"] else t["kind"]
        result.append(
            {
                "id": t["id"],
                "label": display(t),
                "remark": unpack(t["profile"]).get("label", ""),
                "group_remark": unpack(t["group_profile"]).get("label", ""),
                "platform": t["platform"] or "",
                "adapter": t["adapter"] or "",
                "kind": k,
                "audience": t["audience_id"],
                "person": t["person_id"] or "",
                "group": unpack(t["group_profile"]).get("label")
                or (t["group_name"] if t["group_name"] != t["group_id"] else "")
                or ("未命名群聊" if t["group_id"] else ""),
                "revision": t["revision"],
                "modified": t["revision"] > 1,
                "muted": t["mute_until"],
                "seen": t["seen_at"],
            }
        )
    platforms = rows(
        c,
        """SELECT d.platform,d.adapter,count(*) AS count
        FROM audience_endpoint d JOIN contact t USING(world_id,audience_id)
        JOIN audience a ON d.world_id=a.world_id AND d.audience_id=a.id
        WHERE d.world_id=? AND d.platform!='webchat' AND t.hidden=0 AND (a.kind='private' OR t.person_id IS NULL)
        GROUP BY d.platform,d.adapter ORDER BY max(t.seen_at) DESC""",
        (w,),
    )
    return {
        "items": result,
        "next": result[-1]["id"] if len(items) > limit else "",
        "platforms": platforms,
    }


def update_relation(
    c: DB,
    t: Row,
    r: Relation,
    at: int,
    *,
    kind: str = "manual",
    prior_stage: str = "",
    key: str = "",
    note: str = "",
    confidence: float = 1,
) -> bool:
    """Apply one evidenced change with hysteresis. Silence and elapsed time are not evidence."""
    w = t["world_id"]
    before = relation(c, t)
    _, cfg = settings(c, w)
    if key and value(
        c,
        "SELECT 1 FROM relation_evidence WHERE world_id=? AND contact_id=? AND evidence_key=?",
        (w, t["id"], key),
    ):
        return False
    profile = unpack(t.get("profile"))
    score = max(
        profile.get("relation_min", 0),
        min(
            profile.get("relation_max", 100),
            (9 * r.familiarity + 7 * r.trust + 4 * r.shared) / 20,
        ),
    )
    stage = next(s for s in cfg.stages if s.start <= int(score) <= s.end)
    if kind == "transfer":
        stage = next(
            (
                item
                for item in cfg.stages
                if item.key == prior_stage
                and item.end >= profile.get("relation_min", 0)
                and item.start <= profile.get("relation_max", 100)
            ),
            stage,
        )
    elif kind not in ("manual", "undo", "primary_start"):
        if before["locked"] or confidence < 0.75:
            return False
        current = before["attitude"]
        if stage.start > current["start"]:
            last = one(
                c,
                "SELECT after_json FROM relation_evidence WHERE world_id=? AND contact_id=? AND revoked_at IS NULL ORDER BY created_at DESC,rowid DESC LIMIT 1",
                (w, t["id"]),
            )
            if (
                score < min(stage.end, stage.start + stage.rise)
                or not last
                or unpack(last["after_json"]).get("score", 0) < stage.start
            ):
                stage = next(s for s in cfg.stages if s.key == current["key"])
        elif score >= current["start"] - current["fall"]:
            stage = next(s for s in cfg.stages if s.key == current["key"])
    c.execute(
        """INSERT INTO relationship VALUES(?,?,?,?,?,?,?,?,?,1) ON CONFLICT(world_id,audience_id,person_id) DO UPDATE SET
        template=excluded.template,familiarity=excluded.familiarity,trust=excluded.trust,shared=excluded.shared,
        stage=excluded.stage,locked=excluded.locked,revision=revision+1""",
        (
            w,
            t["audience_id"],
            t["person_id"],
            r.template,
            r.familiarity,
            r.trust,
            r.shared,
            stage.key,
            r.locked,
        ),
    )
    after = relation(c, t)
    c.execute(
        "INSERT INTO relation_evidence VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",
        (
            w,
            uid(),
            t["id"],
            key or uid(),
            kind,
            note[:120],
            confidence,
            pack(before),
            pack(after),
            at,
        ),
    )
    return True


def initialize_primary_relation(c: DB, w: str, ident: str, now: int) -> None:
    """Seed a newly eligible scoped relationship without overwriting any prior evidence."""
    start = one(
        c,
        """SELECT x.starting_intimacy AS score
        FROM contact t JOIN primary_access x ON x.world_id=t.world_id AND x.contact_id=t.id
        JOIN membership m ON (m.world_id,m.audience_id,m.person_id)=(t.world_id,t.audience_id,t.person_id)
        JOIN audience_endpoint d ON (d.world_id,d.audience_id)=(t.world_id,t.audience_id)
        LEFT JOIN contact g ON g.world_id=t.world_id AND g.id=t.audience_id
        WHERE t.world_id=? AND t.id=? AND x.is_primary=1 AND m.active=1
          AND d.platform!='webchat' AND coalesce(g.hidden,0)=0
          AND NOT EXISTS (SELECT 1 FROM relationship r WHERE (r.world_id,r.audience_id,r.person_id)=
                           (t.world_id,t.audience_id,t.person_id))
          AND NOT EXISTS (SELECT 1 FROM relation_evidence e WHERE e.world_id=t.world_id AND e.contact_id=t.id)""",
        (w, ident),
    )
    if start is None:
        return
    ctx = access(c, w, ident, now)
    if not all(ctx.allows(action) for action in ("record", "reference", "relation")):
        return
    profile = unpack(ctx.contact["profile"])
    score = max(
        profile.get("relation_min", 0),
        min(profile.get("relation_max", 100), start["score"]),
    )
    update_relation(
        c,
        ctx.contact,
        Relation(familiarity=score, trust=score, shared=score),
        now,
        kind="primary_start",
        note="主要用户起始亲密度",
    )
    c.execute(
        "UPDATE contact SET revision=revision+1 WHERE world_id=? AND id=?", (w, ident)
    )


def evidence(c: DB, w: str, contact: str, key: str, kind: str, at: int) -> bool:
    """Increase bounded axes only on verified interactions, not on message counts."""
    ctx = access(c, w, contact, at)
    t = ctx.contact
    if not t["person_id"] or not all(
        ctx.allows(k) for k in ("relation", "record", "reference")
    ):
        return False
    old = relation(c, t)
    if old["locked"]:
        return False
    profile = Profile.model_validate(unpack(t["profile"]))
    r = Relation.model_validate({k: old[k] for k in Relation.model_fields})
    if kind == "conversation":
        start, _ = day_bounds(at, ctx.tz)
        if (
            value(
                c,
                "SELECT count(*) FROM relation_evidence WHERE world_id=? AND contact_id=? AND kind='conversation' AND created_at>=?",
                (w, contact, start),
            )
            >= 4
        ):
            return False
        r.familiarity = min(r.familiarity + 3, profile.relation_max)
    elif kind == "project":
        r.shared = min(r.shared + 3, profile.relation_max)
    elif kind == "feedback":
        start, _ = day_bounds(at, ctx.tz)
        if (
            value(
                c,
                "SELECT count(*) FROM relation_evidence WHERE world_id=? AND contact_id=? AND kind='feedback' AND created_at>=?",
                (w, contact, start),
            )
            >= 2
        ):
            return False
        r.trust = min(r.trust + 1, profile.relation_max)
    else:
        return False
    if any(getattr(r, k) < old[k] for k in ("familiarity", "shared", "trust")):
        return False
    if (
        all(getattr(r, k) == old[k] for k in ("familiarity", "shared", "trust"))
        and old["attitude"]["start"] <= old["score"] <= old["attitude"]["end"]
    ):
        return False
    if not update_relation(c, t, r, at, kind=kind, key=key):
        return False
    c.execute(
        "UPDATE contact SET revision=revision+1 WHERE world_id=? AND id=?", (w, contact)
    )
    return True


def detail(c: DB, w: str, ident: str, now: int) -> Row:
    """Return management data with effective values, provenance and masked identity."""
    ctx = access(c, w, ident, now)
    t = ctx.contact
    p = t["person_id"]
    key = (w, t["audience_id"], p)
    aliases = rows(
        c,
        "SELECT role,original FROM person_alias WHERE world_id=? AND audience_id=? AND person_id=? ORDER BY normalized",
        key,
    )
    pref = (
        one(
            c,
            "SELECT mode,preferred,source FROM address_preference WHERE world_id=? AND audience_id=? AND person_id=?",
            key,
        )
        or {}
    )
    history = rows(
        c,
        """SELECT id,kind,note,confidence,created_at,revoked_at,before_json,after_json FROM relation_evidence
        WHERE world_id=? AND contact_id=? ORDER BY created_at DESC,rowid DESC LIMIT 15""",
        (w, ident),
    )
    for r in history:
        for attr in ("before", "after"):
            r[attr] = unpack(r.pop(attr + "_json")).get("score")
    group = t["kind"] == "group"
    parent = access(c, w, t["audience_id"], now) if group and p else None
    rel = relation(c, t) if p else None
    other_primary = bool(
        p
        and not ctx.primary
        and value(
            c,
            """SELECT 1 FROM primary_access pa JOIN contact peer ON peer.world_id=pa.world_id AND peer.id=pa.contact_id
         JOIN membership m ON m.world_id=peer.world_id AND m.audience_id=peer.audience_id AND m.person_id=peer.person_id
         WHERE pa.world_id=? AND pa.person_id=? AND pa.is_primary=1 AND m.active=1 LIMIT 1""",
            (w, p),
        )
    )
    linked = []
    linked_total = 0
    if p:
        linked_total = value(
            c,
            "SELECT count(*) FROM contact peer JOIN audience a ON a.world_id=peer.world_id AND a.id=peer.audience_id WHERE peer.world_id=? AND peer.person_id=? AND peer.id<>? AND peer.hidden=0 AND (a.kind='private' OR ?=0)",
            (w, p, ident, int(group)),
        )
        for peer in rows(
            c,
            """SELECT peer.id,peer.audience_id,peer.name,peer.profile,a.kind,group_contact.name AS group_name,
            group_contact.profile AS group_profile FROM contact peer JOIN audience a ON a.world_id=peer.world_id AND a.id=peer.audience_id
            LEFT JOIN contact group_contact ON group_contact.world_id=peer.world_id AND group_contact.id=peer.audience_id
            WHERE peer.world_id=? AND peer.person_id=? AND peer.id<>? AND peer.hidden=0
            AND (a.kind='private' OR ?=0) ORDER BY (a.kind='private') DESC, peer.last_in DESC,peer.id LIMIT 3""",
            (w, p, ident, int(group)),
        ):
            linked.append(
                {
                    "id": peer["id"],
                    "audience": peer["audience_id"],
                    "kind": "private" if peer["kind"] == "private" else "member",
                    "name": unpack(peer["profile"]).get("label") or peer["name"],
                    "group": unpack(peer["group_profile"]).get("label")
                    or peer["group_name"]
                    or "",
                }
            )
    return {
        "id": ident,
        "revision": t["revision"],
        "name": display(t),
        "remark": unpack(t["profile"]).get("label", ""),
        "platform": t["platform"] or "",
        "adapter": t["adapter"] or "",
        "group_remark": unpack(ctx.audience["profile"]).get("label", "") if group else "",
        "display": t["name"],
        "audience": t["audience_id"],
        "kind": "member" if group and p else t["kind"],
        "group": display(ctx.audience) if group else "",
        "person": p,
        "profile": Profile.model_validate(unpack(t["profile"])).model_dump(),
        "linked_profiles": linked,
        "linked_profiles_total": linked_total,
        "address": {
            "mode": pref.get("mode", "inherit"),
            "preferred": pref.get("preferred") or "",
            "aliases": [r["original"] for r in aliases if r["role"] == "recognize"],
            "forbidden": [r["original"] for r in aliases if r["role"] == "forbid_address"],
        },
        "address_source": pref.get("source", ""),
        "effective_address": address(c, ctx),
        "primary": ctx.primary,
        "primary_elsewhere": other_primary,
        "initiative_weight": ctx.initiative_weight,
        "interaction_strength": intensity(c, ctx, record=rel).weight if p else 100,
        "primary_excluded": bool(
            p
            and value(
                c,
                "SELECT mode='exclude' FROM primary_identity WHERE world_id=? AND person_id=?",
                (w, p),
            )
        ),
        "relation": rel,
        "history": history,
        "rules": unpack(t["overrides"]),
        "kind_pins": sorted(ctx.settings.get("session_rules", {}).get("per_kind", {}))
        if len(row_keys(t)) == 3 and not (group and p)
        else None,
        "effective_rules": ctx.rules.model_dump(),
        "inherited": (
            parent.rules if parent else ctx.settings.get("parent_rules", ctx.windows[0])
        ).model_dump(),
        "parent_effects": parent.effects if parent else {},
        "delivery": bool(ctx.settings["delivery"]),
        "platform_enabled": bool(t["platform_enabled"]),
        "paused_until": ctx.paused_until,
        "permissions": ctx.local,
        "effects": ctx.effects,
        "grants": ctx.grants,
        "account_denied": [
            r["action"]
            for r in rows(
                c,
                "SELECT action FROM policy WHERE world_id=? AND person_id=? AND audience_id IS NULL AND effect='deny'",
                (w, p),
            )
        ],
        "pause": t["mute_until"],
        "busy": t["busy_until"],
        "last_in": t["last_in"],
        "last_out": t["last_out"],
        "members": value(
            c,
            "SELECT count(*) FROM contact WHERE world_id=? AND audience_id=? AND person_id IS NOT NULL AND hidden=0",
            (w, t["audience_id"]),
        )
        if not p
        else 0,
    }


def _address(c: DB, t: Row, address: Address, source: str) -> None:
    key = (t["world_id"], t["audience_id"], t["person_id"])
    old = one(
        c,
        "SELECT source,mode,preferred FROM address_preference WHERE world_id=? AND audience_id=? AND person_id=?",
        key,
    )
    if source == "admin" and old and old["source"] == "self":
        bans = {
            r["original"]
            for r in rows(
                c,
                "SELECT original FROM person_alias WHERE world_id=? AND audience_id=? AND person_id=? AND role='forbid_address'",
                key,
            )
        }
        if (address.mode, address.preferred) != (
            old["mode"],
            old["preferred"] or "",
        ) or not bans <= set(address.forbidden):
            raise Problem("本人已明确设置称呼，请由本人在原会话中更改。", 403)
        source = "self"
    c.execute(
        """INSERT INTO address_preference VALUES(?,?,?,?,?,?,1) ON CONFLICT(world_id,audience_id,person_id)
        DO UPDATE SET mode=excluded.mode,preferred=excluded.preferred,source=excluded.source,revision=revision+1""",
        (*key, address.mode, address.preferred or None, source),
    )
    c.execute(
        "DELETE FROM person_alias WHERE world_id=? AND audience_id=? AND person_id=?", key
    )
    for role, items in (
        ("recognize", address.aliases),
        ("forbid_address", address.forbidden),
    ):
        c.executemany(
            "INSERT OR IGNORE INTO person_alias VALUES(?,?,?,?,?,?)",
            [(*key, normalize(x), x, role) for x in items],
        )


def invalidate(
    c: DB,
    w: str,
    ident: str,
    now: int,
    *,
    cancel: bool = False,
    reason: str = "policy_changed",
) -> None:
    """Revoke pending generation rights before a policy write can return."""
    c.execute(
        "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
        (w,),
    )
    c.execute(
        "UPDATE contact SET revision=revision+1 WHERE world_id=? AND id=?", (w, ident)
    )
    pending = rows(
        c,
        """SELECT j.id,j.origin FROM candidate k JOIN job j ON j.world_id=k.world_id AND j.id=k.job_id
             WHERE k.world_id=? AND (k.contact_id=? OR json_extract(k.details,'$.mention')=?)
             AND j.state IN ('ready','waiting','running') AND NOT EXISTS
             (SELECT 1 FROM outbox o WHERE o.world_id=j.world_id AND o.job_id=j.id)""",
        (w, ident, ident),
    )
    for r in pending:
        state = (
            "cancelled"
            if cancel
            else ("reconfirm" if r["origin"] == "yunjian" else "ready")
        )
        c.execute(
            """UPDATE job SET state=?,next_at=min(next_at,?),revision=revision+1,worker_id=NULL,lease_until=NULL
               WHERE world_id=? AND id=?""",
            (state, now, w, r["id"]),
        )
        c.execute(
            "UPDATE candidate SET reason=? WHERE world_id=? AND job_id=?",
            (reason, w, r["id"]),
        )
        c.execute(
            "INSERT INTO decision_log VALUES(?,?,?,?,?,(SELECT security_version FROM world_settings WHERE world_id=?))",
            (w, uid(), r["id"], now, reason, w),
        )
    if cancel:
        c.execute(
            "UPDATE commitment SET state='cancelled',schedule_at=NULL WHERE world_id=? AND contact_id=?",
            (w, ident),
        )


def edit(c: DB, w: str, form: Edit, now: int, *, actor: str = "admin") -> Row:
    """Apply sparse overrides and verify every resource against the operator's scope."""
    t = contact_row(c, w, form.contact)
    pid = t["person_id"]
    if t["revision"] != form.revision:
        raise Conflict()
    if actor != "admin" and (
        actor != "group_admin" or pid or form.account_denied is not None
    ):
        raise Problem("无权修改此对象。", 403)
    key = (w, t["audience_id"], pid)
    if not pid and (form.address or form.relation or form.account_denied is not None):
        raise Problem("请选择具体成员。")
    old_profile = Profile.model_validate(unpack(t["profile"]))
    profile = form.profile or old_profile
    if form.address and old_profile.address_lock and profile.address_lock:
        raise Problem("称呼已锁定，请先解锁再修改。")
    if (
        pid
        and profile.address_lock
        and not old_profile.address_lock
        and (not form.address or form.address.mode == "inherit")
    ):
        prior = detail(c, w, t["id"], now)
        if prior["address_source"] != "self" and (
            form.address or prior["address"]["mode"] == "inherit"
        ):
            label = prior["effective_address"]["name"]
            proposed = form.address or Address.model_validate(prior["address"])
            form.address = Address.model_validate(
                {
                    **proposed.model_dump(),
                    "preferred": label,
                    "mode": "custom" if label else "omit",
                }
            )
    if form.profile:
        profile.model_updated = {
            key: stamp
            for key, stamp in old_profile.model_updated.items()
            if key in Profile.model_fields
            and getattr(profile, key) == getattr(old_profile, key)
        }
        c.execute(
            "UPDATE contact SET profile=? WHERE world_id=? AND id=?",
            (pack(form.profile.model_dump()), w, form.contact),
        )
    if form.address:
        _address(c, t, form.address, "admin")
    if form.relation:
        update_relation(c, {**t, "profile": pack(profile.model_dump())}, form.relation, now)
    keys = row_keys(t)
    route = len(keys) == 3 and (t["kind"] != "group" or not pid)
    shared = route and bool(form.rules or form.permissions or form.clear_overrides)
    patch = layers.lookup(c, keys[-1:]).get(keys[-1], {}).get("patch", {}) if shared else {}
    personal = dict(patch.get("rules", {}))
    contacts = {} if form.clear_overrides else dict(personal.pop("contacts", {}))
    if form.rules or form.clear_overrides:
        overrides = (
            {} if form.clear_overrides else form.rules.model_dump(exclude_unset=True)
        )
        if overrides.pop("contacts", None):
            raise Problem("请通过联系权限设置单项开关。")
        if shared:
            if form.kind_pins is not None and not form.clear_overrides:
                # The editor displays the resolved map. Only explicitly selected
                # categories belong to this conversation, even for equal limits.
                limits = overrides.pop("per_kind", {})
                if form.kind_pins:
                    overrides["per_kind"] = {
                        kind: limits.get(kind) for kind in sorted(set(form.kind_pins))
                    }
            personal = overrides
            if t["overrides"] != "{}":
                c.execute(
                    "UPDATE contact SET overrides='{}' WHERE world_id=? AND id=?",
                    (w, form.contact),
                )
        else:
            c.execute(
                "UPDATE contact SET overrides=? WHERE world_id=? AND id=?",
                (pack(overrides), w, form.contact),
            )
    if form.clear_overrides:
        c.execute(
            "DELETE FROM policy WHERE world_id=? AND audience_id=? AND person_id IS ?", key
        )
    for action, pref in (form.permissions or {}).items():
        c.execute(
            "DELETE FROM policy WHERE world_id=? AND audience_id=? AND person_id IS ? AND action=?",
            (*key, action),
        )
        if shared and action in {"private", "observe", "air_model", *KINDS}:
            contacts.pop(action, None)
            if pref.expires_at is None:
                if pref.effect != "inherit":
                    contacts[action] = pref.effect == "allow"
                continue
        if pref.effect != "inherit":
            c.execute(
                "INSERT INTO policy VALUES(?,?,?,?,?,?,?,1)",
                (w, uid(), t["audience_id"], pid, action, pref.effect, pref.expires_at),
            )
        if pref.effect == "deny" and action in ("learn", "record", "reference"):
            purge_learning(c, w, t)
    if shared:
        if contacts:
            personal["contacts"] = contacts
        if personal != patch.get("rules", {}):
            if personal:
                patch["rules"] = personal
            else:
                patch.pop("rules", None)
            layers.store(c, keys[-1], patch, t["adapter"], t)
            for peer in rows(
                c,
                """SELECT t.world_id,t.id FROM audience_endpoint d
                       JOIN audience a ON a.world_id=d.world_id AND d.audience_id=a.id
                       JOIN contact t ON t.world_id=d.world_id AND t.audience_id=d.audience_id
                        AND t.person_id IS a.private_person
                       WHERE d.adapter=? AND d.platform=? AND d.bot_account=? AND d.umo=? AND d.world_id<>?""",
                (t["adapter"], t["platform"], t["bot_account"], t["umo"], w),
            ):
                invalidate(c, peer["world_id"], peer["id"], now)
    if form.account_denied is not None:
        if set(form.account_denied) & {"learn", "record", "reference"}:
            for related in rows(
                c, "SELECT * FROM contact WHERE world_id=? AND person_id=?", (w, pid)
            ):
                purge_learning(c, w, related)
        c.execute(
            "DELETE FROM policy WHERE world_id=? AND person_id=? AND audience_id IS NULL",
            (w, pid),
        )
        for action in set(form.account_denied):
            c.execute(
                "INSERT INTO policy VALUES(?,?,NULL,?,?, 'deny',NULL,1)",
                (w, uid(), pid, action),
            )
        for peer in rows(
            c,
            "SELECT id FROM contact WHERE world_id=? AND person_id=? AND id<>?",
            (w, pid, t["id"]),
        ):
            invalidate(c, w, peer["id"], now)
    invalidate(c, w, t["id"], now)
    audit(c, w, actor, "profile.edit", t["id"])
    return detail(c, w, t["id"], now)


def consent(
    c: DB,
    w: str,
    ident: str,
    purpose: str,
    allowed: bool,
    now: int,
    *,
    expires: int | None = None,
    group_admin: bool = False,
) -> None:
    """Record an authenticated speaker's consent or a group relay decision."""
    t = contact_row(c, w, ident)
    if not t["person_id"] and not (
        group_admin and purpose == "relay_receive" and t["kind"] == "group"
    ):
        raise Problem("个人同意必须来自本人。", 403)
    # Keep privacy commands and internal callers on the same editable settings.
    key = (w, t["audience_id"], t["person_id"])
    if purpose == "all" and allowed:
        c.execute(
            "DELETE FROM policy WHERE world_id=? AND audience_id=? AND person_id IS ? AND id LIKE 'privacy-stop-%'",
            key,
        )
    else:
        if purpose == "all":
            # Preserve independent refusals and their original expiry. Only
            # the record switch itself is explicitly restored by the user.
            c.execute(
                """DELETE FROM policy WHERE world_id=? AND audience_id=? AND person_id IS ?
                   AND (action='record' OR effect='allow' OR expires_at<=?)""",
                (*key, now),
            )
        else:
            c.execute(
                "DELETE FROM policy WHERE world_id=? AND audience_id=? AND person_id IS ? AND action=?",
                (*key, purpose),
            )
        for action in ACTIONS if purpose == "all" else (purpose,):
            c.execute(
                "INSERT OR IGNORE INTO policy VALUES(?,?,?,?,?,?,?,1)",
                (
                    w,
                    ("privacy-stop-" if purpose == "all" else "") + uid(),
                    t["audience_id"],
                    t["person_id"],
                    action,
                    "allow" if allowed else "deny",
                    expires,
                ),
            )
    if not allowed and purpose in ("analysis", "relation", "all", "record", "reference"):
        c.execute("DELETE FROM proposal WHERE world_id=? AND contact_id=?", (w, ident))
        c.execute(
            "DELETE FROM audience_experience WHERE world_id=? AND contact_id=? AND role!='declined'",
            (w, ident),
        )
    if not allowed and purpose in ("learn", "all", "record", "reference"):
        purge_learning(c, w, t)
    invalidate(
        c,
        w,
        ident,
        now,
        cancel=not allowed and purpose in ("private", "all", "record"),
        reason="consent" if allowed else "revoked",
    )
    if not allowed:
        c.execute(
            """UPDATE commitment SET state='cancelled',schedule_at=NULL,revision=revision+1
             WHERE world_id=? AND contact_id=? AND state IN ('active','proposed')
             AND (kind=? OR (?='reference' AND coalesce(json_extract(details,'$.plan.shared'),'')!=''))""",
            (w, ident, purpose, purpose),
        )
        c.execute(
            """UPDATE job SET state='cancelled',worker_id=NULL,lease_until=NULL,revision=revision+1
             WHERE world_id=? AND state IN ('ready','running','waiting') AND id IN
             (SELECT job_id FROM candidate WHERE world_id=? AND ((contact_id=? AND
              (kind=? OR (?='reference' AND coalesce(json_extract(details,'$.shared'),'')!=''))) OR
              (?='mention' AND json_extract(details,'$.mention')=?)))""",
            (w, w, ident, purpose, purpose, purpose, ident),
        )
        c.execute(
            "INSERT OR REPLACE INTO revocation VALUES(?,?,?)",
            (digest(w, ident), now, purpose),
        )
    audit(c, w, "self", "consent." + purpose, ident, allowed=int(allowed))


def purge_learning(c: DB, w: str, t: Row) -> None:
    """Remove derived senses and expressions when any required evidence is withdrawn."""
    if t["person_id"]:
        c.execute(
            "DELETE FROM phrase WHERE world_id=? AND id IN (SELECT phrase_id FROM evidence_link WHERE world_id=? AND contact_id=?)",
            (w, w, t["id"]),
        )
    else:
        c.execute(
            """DELETE FROM phrase WHERE world_id=? AND audience_id=?
            AND EXISTS(SELECT 1 FROM evidence_link e WHERE e.world_id=phrase.world_id AND e.phrase_id=phrase.id)""",
            (w, t["audience_id"]),
        )


def erase(
    c: DB, w: str, ident: str, revision: int, now: int, *, actor: str = "self"
) -> None:
    """Clear personal data and pending payloads while retaining tombstones and accounting."""
    t = contact_row(c, w, ident)
    if not t["person_id"] or t["revision"] != revision:
        raise Conflict("资料已更新，请刷新后再删除。")
    key = (w, t["audience_id"], t["person_id"])
    invalidate(c, w, ident, now, cancel=True, reason="revoked")
    c.execute("DELETE FROM primary_host WHERE world_id=? AND contact_id=?", (w, ident))
    if not value(
        c,
        "SELECT 1 FROM contact WHERE world_id=? AND person_id=? AND hidden=0 AND id<>? LIMIT 1",
        (w, t["person_id"], ident),
    ):
        c.execute(
            "DELETE FROM primary_identity WHERE world_id=? AND person_id=?",
            (w, t["person_id"]),
        )
    purge_learning(c, w, t)
    from . import output_settings

    output_settings.erase(c, w, t)
    keys = row_keys(t)
    if len(keys) == (4 if t["kind"] == "group" else 3):
        removed = sum(
            c.execute(f"DELETE FROM {table} WHERE scope=?", (keys[-1],)).rowcount
            for table in ("policy_layer", "model_choice", "template_revision")
        )
        if removed:
            c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
    c.execute("DELETE FROM delivery_plan WHERE world_id=? AND contact_id=?", (w, ident))
    if t["kind"] == "private":
        for table in ("book", "phrase", "audience_progress"):
            c.execute(
                f"DELETE FROM {table} WHERE world_id=? AND audience_id=?",
                (w, t["audience_id"]),
            )
        c.execute(
            "DELETE FROM route WHERE world_id=? AND audience_id=?", (w, t["audience_id"])
        )
    c.execute(
        """UPDATE background_task SET payload='{}',state=CASE WHEN state IN ('ready','running') THEN 'cancelled' ELSE state END,
        revision=revision+1 WHERE world_id=? AND json_extract(payload,'$.draw.contact')=?""",
        (w, ident),
    )
    for table in ("person_alias", "address_preference", "relationship", "policy"):
        c.execute(
            f"DELETE FROM {table} WHERE world_id=? AND audience_id=? AND person_id=?", key
        )
    c.execute(
        "DELETE FROM life_note WHERE world_id=? AND kind IN ('topic','ritual','anniversary') AND ref=?",
        (w, ident),
    )
    for table in ("consent", "relation_evidence", "proposal", "audience_experience"):
        c.execute(f"DELETE FROM {table} WHERE world_id=? AND contact_id=?", (w, ident))
    c.execute(
        "UPDATE membership SET active=0,local_name=NULL WHERE world_id=? AND audience_id=? AND person_id=?",
        key,
    )
    c.execute(
        "UPDATE contact SET hidden=1,name='',profile='{}',overrides='{}',mute_until=?,busy_until=0,last_in=0,last_out=0,seen_at=0 WHERE world_id=? AND id=?",
        (FOREVER, w, ident),
    )
    c.execute(
        "UPDATE candidate SET topic='',details='{}',asset_id=NULL WHERE world_id=? AND contact_id=?",
        (w, ident),
    )
    c.execute(
        "UPDATE commitment SET topic='',details='{}',schedule_at=NULL WHERE world_id=? AND contact_id=?",
        (w, ident),
    )
    c.execute(
        "UPDATE asset SET visibility='removed',title='',detail='{}',hash='',revision=revision+1 WHERE world_id=? AND contact_id=?",
        (w, ident),
    )
    c.execute(
        "INSERT OR REPLACE INTO revocation VALUES(?,?,'erase')", (digest(w, ident), now)
    )
    c.execute(
        "INSERT INTO consent VALUES(?,?,'all','self','deny',?,NULL,1)", (w, ident, now)
    )
    audit(c, w, actor, "profile.erase", ident)


def undo(c: DB, w: str, ident: str, revision: int, now: int) -> Row:
    """Undo only the most recent evidence to avoid silently overwriting later edits."""
    t = contact_row(c, w, ident)
    if t["revision"] != revision:
        raise Conflict()
    last = need(
        c,
        """SELECT * FROM relation_evidence WHERE world_id=? AND contact_id=? AND revoked_at IS NULL
              AND kind!='undo' ORDER BY created_at DESC,rowid DESC LIMIT 1""",
        (w, ident),
    )
    before = unpack(last["before_json"])
    changed(
        c.execute(
            "UPDATE relation_evidence SET revoked_at=? WHERE world_id=? AND id=? AND revoked_at IS NULL",
            (now, w, last["id"]),
        )
    )
    update_relation(
        c,
        t,
        Relation.model_validate({k: before[k] for k in Relation.model_fields}),
        now,
        kind="undo",
    )
    invalidate(c, w, ident, now)
    return detail(c, w, ident, now)
