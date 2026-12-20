"""Role-scoped priority settings and per-login primary user assignments."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from ..domain.core import Conflict, Problem, Row, clock, normalize, unpack
from ..domain.policy import contact_row
from ..domain.settings import Form, Short
from ..storage.database import DB, audit, one, rows
from .people import display, initialize_primary_relation


class Options(Form):
    """These defaults never include administration, publication or private memory."""

    inherit_admin: bool = True
    weight: int = Field(135, ge=0, le=200)
    starting_intimacy: int = Field(50, ge=0, le=100)
    relay: bool = True
    receive: bool = True
    voice: bool = True
    vision: bool = True
    proactive: bool = True


class Query(Form):
    q: Short = ""
    kind: Literal["active", "candidate", "excluded"] = "active"
    after: Short = ""
    limit: int = Field(30, ge=1, le=100)


class Change(Form):
    revision: int = Field(ge=1)
    settings: Options | None = None
    contact: Short = ""
    mode: Literal["add", "exclude", "inherit", ""] = ""

    @model_validator(mode="after")
    def _exclusive(self):
        if self.settings is not None:
            if self.mode or self.contact:
                raise Problem("请分别保存主要用户设置和名单。")
        elif not self.mode or not self.contact:
            raise Problem("请选择要修改的用户。")
        return self


def roster(c: DB, w: str, query: Query) -> Row:
    """Return one visible profile per account, preferring its private contact.

    Args:
        c: Current read transaction.
        w: Role verified by the dashboard.
        query: Search, filtering and keyset pagination.

    Returns:
        Display rows for the existing directory and versioned policy settings.
    """
    prefs = one(c, "SELECT * FROM primary_policy WHERE world_id=?", (w,)) or {}
    settings = Options()
    if prefs:
        settings = Options.model_validate(
            {
                k: prefs[k] if k in ("weight", "starting_intimacy") else bool(prefs[k])
                for k in Options.model_fields
            }
        )
    clauses = {
        "active": "selected=1",
        "candidate": "selected=0",
        "excluded": "mode='exclude'",
    }
    ids = [w]
    match = "1"
    if query.q.strip():
        q = query.q.strip()
        match = """instr(lower(t.name),lower(?))>0 OR instr(lower(coalesce(json_extract(t.profile,'$.label'),'')),lower(?))>0
                   OR instr(p.account_id,?)>0 OR EXISTS (SELECT 1 FROM person_alias x
                WHERE x.world_id=t.world_id AND x.person_id=t.person_id AND x.audience_id=t.audience_id
                AND x.role='recognize' AND instr(x.normalized,?))"""
        ids = [q, q, q, normalize(q), w]
    # The summary row survives a filter with zero matches. Filtering follows
    # identity grouping so that a group nickname never produces a duplicate.
    data = rows(
        c,
        f"""WITH members AS (
        SELECT t.id,t.name,t.profile,t.person_id,t.seen_at,t.audience_id,t.revision,t.mute_until,
               a.kind,a.group_id,p.account_id,d.platform,d.adapter,d.bot_account,
               h.name AS group_name,h.profile AS group_profile,
               coalesce(x.mode,'') AS mode,max(x.is_primary) OVER all_profiles AS selected,
               max(x.admin) OVER all_profiles AS admin,sum(x.admin) OVER all_profiles AS admin_contexts,count(*) OVER all_profiles AS contexts,
               max(CASE WHEN {match} THEN 1 ELSE 0 END) OVER all_profiles AS matches,
               row_number() OVER (PARTITION BY t.person_id ORDER BY (a.kind='private') DESC,t.seen_at DESC,t.id) AS pick
        FROM contact t JOIN audience a ON a.world_id=t.world_id AND a.id=t.audience_id
        JOIN membership m ON m.world_id=t.world_id AND m.person_id=t.person_id AND m.audience_id=t.audience_id
        JOIN audience_endpoint d ON d.world_id=t.world_id AND d.audience_id=t.audience_id
        JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
             AND (p.platform,p.adapter,p.bot_account)=(d.platform,d.adapter,d.bot_account)
        JOIN primary_access x ON x.world_id=t.world_id AND x.contact_id=t.id
        LEFT JOIN contact h ON h.world_id=t.world_id AND h.id=t.audience_id
        WHERE t.world_id=? AND t.hidden=0 AND t.person_id IS NOT NULL AND m.active=1
              AND d.platform!='webchat' AND coalesce(h.hidden,0)=0
        WINDOW all_profiles AS (PARTITION BY t.person_id)
    ), people AS (SELECT * FROM members WHERE pick=1),
    results AS (SELECT * FROM people WHERE matches=1 AND {clauses[query.kind]}),
    counts AS (SELECT (SELECT count(*) FROM people WHERE selected=1) AS active,
                      (SELECT count(*) FROM results) AS total)
    SELECT counts.*,r.* FROM counts LEFT JOIN results r ON r.person_id>?
    ORDER BY r.person_id LIMIT ?""",
        (*ids, query.after, query.limit + 1),
    )
    items = []
    for t in data[: query.limit]:
        if not t["id"]:
            break
        mode = {"add": "custom", "exclude": "excluded"}.get(
            t["mode"], "admin" if t["selected"] else "ordinary"
        )
        group_remark = unpack(t["group_profile"]).get("label", "")
        items.append(
            {
                "id": t["id"],
                "person": t["person_id"],
                "label": display(t),
                "remark": unpack(t["profile"]).get("label", ""),
                "kind": "member" if t["kind"] == "group" else "private",
                "audience": t["audience_id"],
                "platform": t["platform"],
                "adapter": t["adapter"],
                "login": "••" + t["bot_account"][-4:],
                "revision": t["revision"],
                "muted": t["mute_until"],
                "group": group_remark or t["group_name"] or "",
                "group_remark": group_remark,
                "seen": t["seen_at"],
                "source": mode,
                "admin": bool(t["admin"]),
                "contexts": t["contexts"],
                "admin_contexts": t["admin_contexts"],
            }
        )
    return {
        "summary": {
            "revision": prefs.get("revision", 1),
            "settings": settings.model_dump(),
            "total": data[0]["total"],
            "active": data[0]["active"],
        },
        "items": items,
        "next": items[-1]["person"] if len(data) > query.limit else "",
    }


def change(c: DB, w: str, edit: Change) -> Row:
    """Persist an explicit administrator choice without mutating AstrBot roles.

    Args:
        c: Current write transaction.
        w: Authenticated role.
        edit: Revision-checked settings or a single known identity.

    Returns:
        New revision of the role's primary list.
    """
    c.execute("INSERT OR IGNORE INTO primary_policy(world_id) VALUES(?)", (w,))
    if (
        c.execute(
            "UPDATE primary_policy SET revision=revision+1 WHERE world_id=? AND revision=?",
            (w, edit.revision),
        ).rowcount
        != 1
    ):
        raise Conflict()
    if edit.settings is not None:
        opts = edit.settings
        previous = one(c, "SELECT * FROM primary_policy WHERE world_id=?", (w,))
        proactive = (
            opts.proactive
            if "proactive" in opts.model_fields_set
            else previous["proactive"]
        )
        starting_intimacy = (
            opts.starting_intimacy
            if "starting_intimacy" in opts.model_fields_set
            else previous["starting_intimacy"]
        )
        c.execute(
            """UPDATE primary_policy SET inherit_admin=?, weight=?, relay=?, receive=?, voice=?, vision=?, proactive=?, starting_intimacy=?
        WHERE world_id=?""",
            (
                opts.inherit_admin,
                opts.weight,
                opts.relay,
                opts.receive,
                opts.voice,
                opts.vision,
                proactive,
                starting_intimacy,
                w,
            ),
        )
        if opts.inherit_admin and not previous["inherit_admin"]:
            for person in rows(
                c,
                "SELECT contact_id FROM primary_access WHERE world_id=? AND is_primary=1 AND mode=''",
                (w,),
            ):
                initialize_primary_relation(c, w, person["contact_id"], clock())
    else:
        item = contact_row(c, w, edit.contact)
        if not item["person_id"] or not item["account_id"] or not item["adapter"]:
            raise Problem("请选择已接入的用户或群成员。")
        if edit.mode == "inherit":
            c.execute(
                "DELETE FROM primary_identity WHERE world_id=? AND person_id=?",
                (w, item["person_id"]),
            )
        else:
            c.execute(
                """INSERT INTO primary_identity VALUES(?,?,?)
                ON CONFLICT(world_id,person_id) DO UPDATE SET mode=excluded.mode""",
                (w, item["person_id"], edit.mode),
            )
        if edit.mode != "exclude":
            for person in rows(
                c,
                "SELECT id FROM contact WHERE world_id=? AND person_id=?",
                (w, item["person_id"]),
            ):
                initialize_primary_relation(c, w, person["id"], clock())
    c.execute(
        "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
        (w,),
    )
    audit(c, w, "admin", "primary." + (edit.mode or "settings"), edit.contact)
    return {"revision": edit.revision + 1}


def origins(c: DB, world: str) -> list[Row]:
    """Read live routes only. Several group members can use separate host profiles."""
    return rows(
        c,
        """SELECT d.*,r.umo,coalesce(a.group_id,'') AS group_id
       FROM routed_audience d JOIN route r ON d.world_id=r.world_id AND d.audience_id=r.audience_id AND d.epoch=r.epoch
       JOIN audience a ON a.world_id=d.world_id AND a.id=d.audience_id
       WHERE d.state='active' AND d.platform!='webchat' AND r.umo!='' """
        + ("AND d.world_id=?" if world else ""),
        (world,) if world else (),
    )


def sync(c: DB, w: str, origin_admins: list[tuple[str, int, str, str]], now: int) -> None:
    """Replace only inherited roles. Never apply a sibling UMO's administrator list.

    Args:
        c: Current transaction.
        w: World scope or an empty string for all current bindings.
        origin_admins: Verified world, epoch, origin and exact account combinations.
        now: Time of the host configuration snapshot.
    """
    from ..domain.core import pack

    incoming = (
        rows(
            c,
            """WITH host AS (
       SELECT value->>0 AS world,value->>1 AS epoch,value->>2 AS umo,value->>3 AS account
       FROM json_each(?)
    )
    SELECT DISTINCT t.world_id,t.id,r.umo,r.epoch
    FROM host k JOIN route r ON r.world_id=k.world AND r.umo=k.umo AND r.epoch=k.epoch
    JOIN routed_audience d ON d.audience_id=r.audience_id AND d.world_id=k.world AND d.epoch=k.epoch
    JOIN person_source p ON (p.world_id,p.platform,p.adapter,p.bot_account,p.account_id)
                         =(d.world_id,d.platform,d.adapter,d.bot_account,k.account)
    JOIN contact t ON t.world_id=d.world_id AND t.audience_id=r.audience_id AND t.person_id=p.id
    JOIN membership m ON (m.world_id,m.audience_id,m.person_id)=(t.world_id,t.audience_id,t.person_id)
    LEFT JOIN primary_host h ON h.world_id=t.world_id AND h.contact_id=t.id AND h.epoch=r.epoch
    WHERE t.hidden=0 AND m.active=1 AND d.state='active' AND (
       h.umo=r.umo OR (h.umo IS NULL AND NOT EXISTS(
           SELECT 1 FROM route sibling WHERE sibling.world_id=r.world_id AND sibling.epoch=r.epoch
           AND sibling.audience_id=r.audience_id AND sibling.umo<>r.umo
       )))""",
            (pack(origin_admins),),
        )
        if origin_admins
        else []
    )
    current = {(r["world_id"], r["id"]): (r["umo"], r["epoch"]) for r in incoming}
    before = {
        (r["world_id"], r["contact_id"]): (r["umo"], r["epoch"])
        for r in rows(
            c,
            "SELECT world_id,contact_id,umo,epoch FROM primary_host WHERE admin=1"
            + (" AND world_id=?" if w else ""),
            (w,) if w else (),
        )
    }
    affected = {
        key[0]
        for key in current.keys() | before.keys()
        if current.get(key) != before.get(key)
    }
    c.executemany(
        "UPDATE primary_host SET admin=0,valid_until=0 WHERE world_id=? AND contact_id=?",
        before.keys() - current.keys(),
    )
    c.executemany(
        """INSERT INTO primary_host VALUES(?,?,?,?,1,?)
         ON CONFLICT(world_id,contact_id) DO UPDATE SET admin=1,valid_until=excluded.valid_until,epoch=excluded.epoch,umo=excluded.umo
         WHERE primary_host.admin=0 OR primary_host.valid_until<? OR primary_host.epoch!=excluded.epoch OR primary_host.umo!=excluded.umo""",
        (
            (world, ident, umo, epoch, now + 150, now + 95)
            for (world, ident), (umo, epoch) in current.items()
        ),
    )
    for world, ident in current:
        initialize_primary_relation(c, world, ident, now)
    c.executemany(
        "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
        [(world,) for world in affected],
    )
