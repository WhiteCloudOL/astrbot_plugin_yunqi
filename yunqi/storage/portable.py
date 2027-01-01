"""Portable character archives. SQL, contact identities, keys and delivery grants never cross hosts."""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from ..domain import layers
from ..domain.core import Conflict, Problem, Row, Target, clock, digest, pack, unpack
from ..domain.outputs import Outcome
from ..domain.policy import settings
from ..domain.settings import WorldConfig
from ..services import bindings, book, life, media, model_scope
from ..services.prompts import Prompts
from .database import DB, audit, changed, need, rows, value

MAX_BYTES = 48 * 1024 * 1024
# Highly compressible images can otherwise bypass the byte budget by orders of magnitude.
MAX_ARCHIVE_PIXELS = 16 * media.MAX_PIXELS
SCHEMA = "yunqi.portable.v1"
SECTIONS = ("projects", "events", "notes", "books", "works", "prompts")
CREDENTIAL = re.compile(
    r"同意跟进 [0-9a-f]{10}|\bsk-[a-zA-Z0-9_-]{16,}|\bBearer\s+[a-zA-Z0-9_.-]{20,}", re.I
)
SAFE_NOTES = ("habit", "item", "anniversary", "outfit", "diary", "mood", "idea")


def files(root: Path) -> Path:
    """Remove expired artifacts while listing the plugin's own transfer directory."""
    directory = root / "exchange"
    directory.mkdir(exist_ok=True, parents=True)
    cutoff = clock() - 1800
    for p in directory.glob("*.zip"):
        if not re.fullmatch(r"[0-9a-f]{32}\.zip", p.name) or p.is_symlink():
            continue
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
        except OSError:
            # Another transfer may have consumed the handle or still hold it open.
            continue
    return directory


def version(c: DB, w: str) -> str:
    """Guard a staged archive against concurrent edits, authority changes or a binding switch."""
    row = need(
        c,
        """SELECT w.revision,b.epoch,b.state,s.security_version,s.export_version,g.revision AS global_revision
       FROM world w JOIN world_settings s ON w.id=s.world_id JOIN binding_head b ON w.id=b.world_id
       JOIN control g ON g.id=1 WHERE w.id=?""",
        (w,),
    )
    return digest(w, row)


def pause_source(c: DB, w: str, epoch: int, stamp: str) -> None:
    """Commit a portable move only after the archive was successfully verified and stored."""
    bindings.binding(c, w, epoch)
    if version(c, w) != stamp or value(
        c, "SELECT 1 FROM background_task WHERE world_id=? AND state='running'", (w,)
    ):
        raise Conflict("导出期间资料有更新，请重新导出。")
    bindings.suspend(c, w, clock(), reason="migration")
    changed(
        c.execute(
            "UPDATE binding_head SET state='paused' WHERE world_id=? AND epoch=? AND state='active'",
            (w, epoch),
        )
    )
    c.execute("UPDATE world SET revision=revision+1 WHERE id=?", (w,))


def snapshot(c: DB, w: str, epoch: int, revision: int) -> Row:
    """Read a consistent snapshot. Taking the snapshot alone never changes delivery rights."""
    b = bindings.binding(c, w, epoch)
    s, cfg = settings(c, w)
    if revision != s["revision"]:
        raise Conflict()
    if value(c, "SELECT 1 FROM background_task WHERE world_id=? AND state='running'", (w,)):
        raise Conflict("请等待正在进行的任务结束后再导出。")
    selected = model_scope.transferable(c, w)
    public_config = layers.profile(cfg)
    public_config.pop("creative", None)
    public_config.pop("plan_visibility", None)
    # No general settings or login follows the archive. Carry only the
    # restrictions needed to review the imported material before activation.
    public_config.update(
        denied=cfg.denied,
        study=cfg.study.model_dump(include={"expression", "jargon", "review", "lifetime"}),
        rules={"contacts": {k: False for k, v in cfg.rules.contacts.items() if not v}},
    )
    bundle = {
        "format_version": SCHEMA,
        "world": w,
        "exported_at": clock(),
        "timezone": cfg.timezone,
        "config": public_config,
        "platform": b["platform"],
        "adapter": "AstrBot" if b["platform"] == "astrbot.persona" else b["adapter"],
        "account": ""
        if b["platform"] == "astrbot.persona"
        else "••" + b["bot_account"][-4:],
        "persona": b["persona_name"],
        "config_version": 1,
        "event_version": 2,
        "paused": True,
        "model_slots": sorted(selected.get("settings", {}).get("models", {})),
    }
    data = {}
    data["projects"] = [
        {
            "id": r["id"],
            "title": r["title"],
            "goal": r["goal"],
            "state": r["state"],
            **unpack(r["detail"]),
        }
        for r in rows(c, "SELECT * FROM project WHERE world_id=?", (w,))
    ]
    data["events"] = [
        life.event_data(r)
        for r in rows(
            c,
            "SELECT * FROM life_event WHERE world_id=? AND visibility IN ('character','public') ORDER BY starts_at",
            (w,),
        )
    ]
    included = {r["id"] for r in data["events"]}
    steps = {
        r["event_id"]: (r["phase"], unpack(r["proposal"]))
        for r in rows(
            c,
            "SELECT event_id,phase,proposal FROM life_step WHERE world_id=? AND phase IN ('future','blocked')",
            (w,),
        )
        if r["event_id"] in included
    }
    for row in data["events"]:
        if row["id"] in steps:
            phase, outcome = steps[row["id"]]
            if phase == "future" and row["status"] in ("planned", "ongoing", "blocked"):
                row["proposal"] = outcome
            elif (
                phase == "blocked"
                and row["status"] == "blocked"
                and row["facts"] == outcome["result"]
            ):
                row["obstacle"] = outcome
        if row.get("depends_on") and row["depends_on"] not in included:
            row["depends_on"] = ""
            if row["status"] in ("planned", "ongoing"):
                row["status"] = "blocked"
            row.pop("proposal", None)
    data["notes"] = [
        {
            "id": r["id"],
            "title": r["title"],
            "kind": r["kind"],
            "body": r["body"],
            "at": r["at"],
            "expires_at": r["expires_at"],
            **unpack(r["detail"]),
        }
        for r in rows(c, "SELECT * FROM life_note WHERE world_id=?", (w,))
        if r["kind"] in SAFE_NOTES
        and not r["ref"]
        and not value(
            c,
            """SELECT 1 FROM diary_fact d LEFT JOIN life_event e ON d.world_id=e.world_id AND d.event_id=e.id
              WHERE d.world_id=? AND d.note_id=? AND (e.id IS NULL OR e.visibility='private' OR e.revision<>d.event_version) LIMIT 1""",
            (w, r["id"]),
        )
    ]
    links = {}
    for link in rows(c, "SELECT * FROM diary_fact WHERE world_id=?", (w,)):
        if link["event_id"] in included:
            links.setdefault(link["note_id"], []).append(
                [link["event_id"], link["event_version"]]
            )
    for note in data["notes"]:
        if note["id"] in links:
            note["facts"] = links[note["id"]]
    data["books"] = [
        {
            "id": r["id"],
            "title": r["title"],
            "body": r["body"],
            "priority": r["priority"],
            "expires": r["expires_at"],
            "enabled": False,
            **unpack(r["rules"]),
        }
        for r in rows(
            c, "SELECT * FROM book WHERE world_id=? AND audience_id IS NULL", (w,)
        )
    ]
    data["works"] = [
        {
            "id": r["id"],
            "title": r["title"],
            "event": r["event_id"] or "",
            "hash": r["hash"],
            "description": unpack(r["detail"]).get("description", ""),
        }
        for r in rows(
            c,
            "SELECT * FROM asset WHERE world_id=? AND visibility='public' AND contact_id IS NULL AND (event_id IS NULL OR EXISTS (SELECT 1 FROM life_event e WHERE e.world_id=asset.world_id AND e.id=asset.event_id AND e.visibility='public' AND e.status='finished'))",
            (w,),
        )
        if not r["event_id"] or r["event_id"] in included
    ]
    # Only exported, role-owned works can retain an explicitly configured reference.
    referenced = {
        ident
        for ident in {
            cfg.self_reference,
            *(ref for preset in cfg.scene_presets for ref in preset.references),
        }
        if ident
        and (asset := media.self_reference_asset(c, w, ident))
        and asset["public_reference"]
    } & {item["id"] for item in data["works"]}
    public_config["self_reference"] = (
        cfg.self_reference if cfg.self_reference in referenced else ""
    )
    public_config["scene_presets"] = [
        {"name": p.name, "prompt": p.prompt, "references": eligible}
        for p in cfg.scene_presets
        if (eligible := [ident for ident in p.references if ident in referenced])
        or p.prompt
    ]
    data["prompts"] = [
        {"slot": p["slot"], "instruction": p["instruction"]}
        for p in selected.get("prompts", [])
        if p["instruction"] and not p["scope"]
    ]
    bundle["counts"] = {k: len(v) for k, v in data.items()}
    if data["works"]:
        media.allowed(c, w, "publish")
    return {"manifest": bundle, "data": data, "stamp": version(c, w)}


def build(root: Path, source: Row) -> bytes:
    """Package deterministic JSON Lines names, checksums and public media."""
    obj = source["manifest"]
    if CREDENTIAL.search(pack(obj)):
        raise Problem("角色配置可能包含凭据或确认语，已停止导出。")
    out = io.BytesIO()
    sums = {}
    total = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as archive:

        def add(name: str, raw: bytes):
            nonlocal total
            total += len(raw)
            if total > MAX_BYTES * 2 or len(sums) > 800:
                raise Problem("数据量超出便携包限制，请减少公开素材后重试。")
            sums[name] = hashlib.sha256(raw).hexdigest()
            archive.writestr(name, raw)

        for key in SECTIONS:
            entries = source["data"][key]
            if len(entries) > 10000:
                raise Problem("单类条目超过一万条，请先整理后导出。")
            content = "".join(pack(r) + "\n" for r in entries)
            if CREDENTIAL.search(content):
                raise Problem("条目可能包含凭据或确认语，已停止导出。")
            add(key + ".jsonl", content.encode())
        for image in source["data"]["works"]:
            name = "media/" + image["hash"] + ".png"
            if name not in sums:
                path = media.image_path(root, image["hash"])
                if not path.is_file() or path.is_symlink():
                    raise Problem("公开素材文件缺失，已停止导出。")
                if path.stat().st_size > media.PNG_LIMIT:
                    raise Problem("公开素材超过单张 PNG 大小限制，已停止导出。")
                raw = path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != image["hash"]:
                    raise Problem("配图已变更，请重新选择作品。")
                add(name, raw)
        archive.writestr("manifest.json", pack({**obj, "sha256": sums}).encode())
    if out.tell() > MAX_BYTES:
        raise Problem("文件已超过 48 MB，请减少公开素材后重试。")
    return out.getvalue()


def read(root: Path, token: str, *, retain_images: bool = False) -> Row:
    """Validate the complete manifest and public work scope without installing assets.

    Args:
        root: Plugin data directory.
        token: Short-lived archive handle, never a client-supplied path.
        retain_images: Keep verified bytes for a subsequent confirmed import.

    Returns:
        Validated metadata, snapshot digest and optional in-memory PNG members.
    """
    if not re.fullmatch("[0-9a-f]{32}", token):
        raise Problem("无效的导入文件标识。")
    path = files(root) / (token + ".zip")
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BYTES:
        raise Problem("文件无效或已过期，请重新上传。")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if (
            len(names) > 810
            or len(names) != len(set(names))
            or "manifest.json" not in names
            or any(
                member.flag_bits & 1
                or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                for member in z.infolist()
            )
            or sum(x.file_size for x in z.infolist()) > MAX_BYTES * 2 + 512 * 1024
            or z.getinfo("manifest.json").file_size > 512 * 1024
        ):
            raise Problem("便携包大小、重复文件或目录结构异常。")
        man = json.loads(z.read("manifest.json"))
        if (
            not isinstance(man, dict)
            or man.get("format_version") != SCHEMA
            or man.get("config_version") != 1
            or man.get("event_version") not in (1, 2)
            or not man.get("paused")
            or not re.fullmatch("[0-9a-f]{32}", man["world"])
        ):
            raise Problem("不支持此版本或角色编号。")
        cfg = WorldConfig.model_validate(man["config"])
        cfg.models = {}
        cfg.model_policy = {}
        cfg.preset = "custom"
        cfg.custom = None
        cfg.features = []
        cfg.creative.space_account = ""
        cfg.creative.space_watch = []
        cfg.creative.space_timed = False
        cfg.creative.space_read_own = False
        cfg.creative.space_read_friends = False
        cfg.creative.space_reply_mode = "off"
        cfg.creative.space_actions = "comment"
        cfg.bots = []
        cfg.prices = {}
        cfg.plan_visibility = "character"
        cfg.rules.contacts = {k: False for k, v in cfg.rules.contacts.items() if not v}
        cfg.rules.air = "off"
        cfg.rules.voice = False
        cfg.rules.use_timing = False
        checks = man["sha256"]
        if not isinstance(checks, dict) or set(names) != {*checks, "manifest.json"}:
            raise Problem("便携包清单与实际文件不一致。")
        data = {}
        images = {}
        addresses = set()
        pixels = 0
        sections = {k + ".jsonl" for k in SECTIONS}
        for name, expected in checks.items():
            if name not in sections:
                if not re.fullmatch(r"media/[a-f0-9]{64}\.png", name):
                    raise Problem("便携包包含未支持的条目。")
                if expected != name[6:-4] or z.getinfo(name).file_size > media.PNG_LIMIT:
                    raise Problem("作品与文件摘要不一致或图片过大。")
            raw = z.read(name)
            if hashlib.sha256(raw).hexdigest() != expected:
                raise Problem("文件完整性校验失败。")
            if name in sections:
                entries = []
                for line in io.BytesIO(raw):
                    if len(entries) >= 10000 or len(line.rstrip(b"\r\n")) > 30000:
                        raise Problem("部分条目超过限制。")
                    entry = json.loads(line)
                    if not isinstance(entry, dict):
                        raise Problem("便携包条目格式无效。")
                    entries.append(entry)
                data[name[:-6]] = entries
            else:
                pixels += media.archive_pixels(raw)
                if pixels > MAX_ARCHIVE_PIXELS:
                    raise Problem("作品总像素过多，请减少公开素材后重新导出。")
                addresses.add(expected)
                if retain_images:
                    images[expected] = raw
        if (
            set(data) != set(SECTIONS)
            or {k: len(v) for k, v in data.items()} != man["counts"]
        ):
            raise Problem("数据表数量或条目计数不符。")
        for section in SECTIONS:
            if section == "prompts":
                continue
            ids = [r["id"] for r in data[section]]
            if len(set(ids)) != len(ids) or any(
                not re.fullmatch("[a-f0-9]{32}", s) for s in ids
            ):
                raise Problem("存在重复或无效的对象标识。")
        now = clock()
        public_events = {
            e["id"]
            for e in data["events"]
            if e.get("visibility") == "public"
            and e.get("status") == "finished"
            and e["end"] <= now
        }
        works = set()
        for item in data["works"]:
            if item.keys() - {"id", "title", "description", "event", "hash"}:
                raise Problem("作品包含未支持的私有字段。")
            asset = media.Asset.model_validate(
                {k: v for k, v in item.items() if k != "hash"}
            )
            if asset.event and asset.event not in public_events:
                raise Problem("作品关联的活动未公开、未完成或不存在。")
            works.add(item["hash"])
        if works != addresses:
            raise Problem("便携包内的图片与所选作品范围不一致。")
        if CREDENTIAL.search(pack(man)) or any(
            CREDENTIAL.search(pack(entry)) for entries in data.values() for entry in entries
        ):
            raise Problem("文件包含疑似凭据或确认语，无法迁移。")
        return {
            "header": man,
            "data": data,
            "files": {},
            "images": images,
            "cfg": cfg,
            "hash": digest(man),
        }


def check_target(c: DB, content: Row, t: Target, group: str, stamp: str) -> Row:
    """Check the same target before file installation and inside the final transaction.

    Args:
        c: Current database transaction.
        content: A fully checked portable package.
        t: Observed host target.
        group: Selected scope.
        stamp: Preview digest, empty only when requesting the preview.

    Returns:
        Source summary, target conflicts and confirmation digest.

    Raises:
        Conflict: The submitted confirmation is stale or the destination is occupied.
    """
    man = content["header"]
    w = man["world"]
    existing = value(c, "SELECT 1 FROM world WHERE id=?", (w,))
    occupied, placeholder = bindings.destination(c, t, group)
    signature = digest(content["hash"], t.key, group, occupied, placeholder, bool(existing))
    if stamp and stamp != signature:
        raise Conflict("迁移包、目标或会话范围已变化，请重新预览并确认。")
    if stamp and (existing or occupied):
        raise Conflict("同一角色已导入或目标已有资料，请选择空角色。")
    return {
        "stamp": signature,
        "existing": bool(existing),
        "occupied": bool(occupied),
        "placeholder": placeholder,
        "source": {
            k: man[k]
            for k in (
                "counts",
                "platform",
                "account",
                "adapter",
                "persona",
                "timezone",
                "model_slots",
                "exported_at",
            )
        },
    }


def apply(
    c: DB, content: Row, t: Target, group: str, stamp: str, prompts: Prompts, now: int
) -> Row:
    """Stage only into a vacant target and preserve the exported business identifiers."""
    preview = check_target(c, content, t, group, stamp)
    if not stamp:
        return preview
    man = content["header"]
    w = man["world"]
    cfg = content["cfg"].model_copy(deep=True)
    if preview["placeholder"]:
        bindings.retire_placeholder(c, preview["placeholder"])
    bindings.create(c, t, group, cfg.timezone, now, world_id=w)
    local = settings(c, w, adapter=t.adapter if t.platform != bindings.PERSONA else "")[1]
    cfg.denied = sorted(set(cfg.denied).union(local.denied))
    data = content["data"]
    available = {item["id"] for item in data["works"]}
    # Imported works are private. Retain only consent already expressed in the
    # exported role configuration and subject to local reference restrictions.
    if "reference" in cfg.denied or "reference" in unpack(
        value(c, "SELECT permits FROM control WHERE id=1")
    ).get("deny", []):
        available.clear()
    if cfg.self_reference not in available:
        cfg.self_reference = ""
    cfg.scene_presets = [
        p.model_copy(update={"references": eligible})
        for p in cfg.scene_presets
        if (eligible := [ident for ident in p.references if ident in available]) or p.prompt
    ]
    referenced = {
        cfg.self_reference,
        *(ref for p in cfg.scene_presets for ref in p.references),
    } - {""}
    bindings.stage_profile(c, w, cfg, local, now)
    project_ids = set()
    for item in data["projects"]:
        p = life.Project.model_validate(item)
        project_ids.add(p.id)
        meta = pack(
            p.model_dump(include={"next", "progress", "skill", "resources", "interests"})
        )
        c.execute(
            "INSERT INTO project VALUES(?,?,?,?,?,?,?,1)",
            (w, p.id, p.title, p.goal, p.state, meta, now),
        )
    deps = []
    for item in data["events"]:
        proposal = item.get("proposal")
        obstacle = item.get("obstacle")
        e = life.Event.model_validate(
            {k: v for k, v in item.items() if k not in ("proposal", "obstacle")}
        )
        if (
            e.visibility == "private"
            or (e.project and e.project not in project_ids)
            or (e.status == "finished" and e.end > now)
            or not 1 <= e.revision < 2**39
            or (
                proposal is not None
                and (
                    man["event_version"] != 2
                    or e.status not in ("planned", "ongoing", "blocked")
                    or e.facts
                )
            )
        ):
            raise Problem("活动的范围、项目或实际发生时间无效。")
        tick = (
            e.start if e.status == "planned" else e.end if e.status == "ongoing" else None
        )
        if e.depends_on:
            deps.append((w, e.id, e.depends_on))
        e.share = False
        detail = pack(
            e.model_dump(
                include={
                    "depends_on",
                    "location",
                    "outfit",
                    "mood",
                    "energy",
                    "topic",
                    "importance",
                    "share",
                    "image",
                }
            )
        )
        c.execute(
            """INSERT INTO life_event(world_id,id,project_id,milestone,starts_at,ends_at,status,visibility,facts,locked,detail,next_tick,revision)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                w,
                e.id,
                e.project or None,
                e.title,
                e.start,
                e.end,
                e.status,
                e.visibility,
                e.facts,
                e.locked,
                detail,
                tick,
                e.revision,
            ),
        )
        if obstacle is not None:
            prior = Outcome.model_validate(obstacle)
            if (
                man["event_version"] != 2
                or proposal is not None
                or e.status != "blocked"
                or e.end > now
                or prior.change not in ("delay", "setback")
                or prior.result != e.facts
            ):
                raise Problem("活动受阻记录与实际结果不一致。")
            c.execute(
                "INSERT INTO life_step VALUES(?,?,?,'blocked')",
                (w, e.id, pack(prior.model_dump())),
            )
        if proposal is not None:
            pending = Outcome.model_validate(proposal)
            c.execute(
                "INSERT INTO life_step VALUES(?,?,?,'future')",
                (w, e.id, pack(pending.model_dump())),
            )
    c.executemany("INSERT INTO event_dependency VALUES(?,?,?)", deps)
    for item in data["notes"]:
        n = life.Note.model_validate({k: v for k, v in item.items() if k != "facts"})
        if n.kind not in SAFE_NOTES or n.ref:
            raise Problem("不支持迁移这类私人记录。")
        c.execute(
            "INSERT INTO life_note VALUES(?,?,?,?,?,NULL,?,?,?,1)",
            (
                w,
                n.id,
                n.kind,
                n.title,
                n.body,
                pack({"location": n.location, "activity": n.activity}),
                n.at,
                n.expires_at,
            ),
        )
        if item.get("facts"):
            if n.kind != "diary" or man["event_version"] != 2 or len(item["facts"]) > 40:
                raise Problem("日记来源与可迁移活动不匹配。")
            for source, revision in item["facts"]:
                need(
                    c,
                    "SELECT 1 FROM life_event WHERE world_id=? AND id=? AND revision=? AND status='finished'",
                    (w, source, revision),
                )
                c.execute(
                    "INSERT INTO diary_fact VALUES(?,?,?,?)", (w, n.id, source, revision)
                )
    for item in data["books"]:
        entry = book.Book.model_validate(item)
        ident = book.save(
            c, w, entry.model_copy(update={"enabled": False, "id": "", "audience": ""})
        )
        c.execute("UPDATE book SET id=? WHERE world_id=? AND id=?", (entry.id, w, ident))
    for item in data["works"]:
        a = media.Asset.model_validate({k: v for k, v in item.items() if k != "hash"})
        ident = media.save_asset(
            c,
            w,
            a.model_copy(
                update={
                    "id": "",
                    "contact": "",
                    "visibility": "private",
                    "reference": a.id in referenced,
                }
            ),
            now,
            file=content["files"][item["hash"]],
            source="import",
        )
        c.execute("UPDATE asset SET id=? WHERE world_id=? AND id=?", (a.id, w, ident))
    prepared = []
    for row in data["prompts"]:
        prompts.validate(row.get("slot"), row.get("instruction"))
        prepared.append(
            {
                "scope": "",
                "slot": row["slot"],
                "instruction": row["instruction"],
                "revision": 1,
                "at": now,
            }
        )
    model_scope.stage(
        c, w, {"prompts": prepared}, t.adapter if t.platform != bindings.PERSONA else ""
    )
    c.execute("UPDATE binding_head SET state='paused' WHERE world_id=?", (w,))
    audit(c, w, "admin", "portable.import")
    return {"id": w}


def downloads(root: Path, kind: str, info: Row) -> bytes:
    """Create a local-only artifact with a fixed, nonexecutable entry set."""
    if kind == "portable":
        return build(root, info)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        if kind == "moment":
            z.writestr("moment.txt", info["body"].encode())
            images = info.get("hashes") or ([info["hash"]] if info.get("hash") else [])
            remaining = media.QZONE_LIMIT if len(images) > 1 else media.PNG_LIMIT
            if len(images) > 9:
                raise Problem("单篇动态最多导出 9 张图片。")
            for offset, sha in enumerate(images, start=1):
                path = media.image_path(root, sha)
                if (
                    path.is_symlink()
                    or path.resolve().parent != root.resolve() / "assets"
                    or not path.is_file()
                    or path.stat().st_size > remaining
                ):
                    raise Problem("图片不可用或超过导出大小限制。")
                with path.open("rb") as source:
                    raw = source.read(remaining + 1)
                if len(raw) > remaining or hashlib.sha256(raw).hexdigest() != sha:
                    raise Problem("图片内容有变，请重新选择配图。")
                remaining -= len(raw)
                z.writestr("picture.png" if offset == 1 else f"picture-{offset}.png", raw)
        else:
            z.writestr(
                kind + ".json", json.dumps(info, ensure_ascii=False, indent=2).encode()
            )
    return buffer.getvalue()
