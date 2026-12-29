"""Validated, immutable image bytes and scoped, versioned editorial metadata."""

from __future__ import annotations

import hashlib
import io
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps
from pydantic import Field

from ..domain.core import Conflict, Problem, Row, Target, normalize, pack, uid, unpack
from ..domain.decisions import autonomous_art_allowed
from ..domain.persona import persona_context
from ..domain.policy import access, settings
from ..domain.settings import Form, Line, Short, Stamp, Title, WorldConfig
from ..storage.database import DB, audit, changed, need, one, rows, value
from .air import SENSITIVE
from .bindings import binding
from .life import Entry
from .prompts import public_voice

LIMIT = 12 * 1024 * 1024
PNG_LIMIT = 2 * LIMIT
MAX_PIXELS = 18_000_000
QZONE_LIMIT = 12 * 1024 * 1024
VISIBILITY = {
    "wall": ("private", "followers", "public"),
    "qzone": ("private", "friends", "public"),
}


class Asset(Entry):
    title: Title
    visibility: Literal["private", "contact", "character", "public", "removed"] = "private"
    contact: Short = ""
    event: Short = ""
    description: Line = ""
    favorite: bool = False
    reference: bool = False


class Drawing(Form):
    title: Title
    scene: str = Field(default="", max_length=3000)
    framing: Short = ""
    mode: Literal["自由创作", "角色肖像", "作品静物", "第一视角", "表情贴纸"] = "自由创作"
    exclusions: Line = ""
    references: list[Title] = Field(default=[], max_length=4)
    mask: Short = ""
    event: Short = ""
    contact: Short = ""
    brief: bool = False
    use_self_reference: bool = True
    preset: Short = ""
    preview_stamp: Short = ""
    revision: int


class Moment(Entry):
    body: str = Field(min_length=1, max_length=1500)
    event: Short = ""
    asset: Short = ""
    extra_assets: list[Title] = Field(default_factory=list, max_length=8)
    visibility: Literal["private", "friends", "followers", "public"] = "private"
    target: Literal["wall", "qzone"] = "wall"
    publisher_key: str = Field(default="", pattern=r"^(?:[0-9a-f]{64})?$")
    schedule_at: Stamp | None = None


def image_path(root: Path, key: str, small: bool = False) -> Path:
    """Resolve only content addresses, never names or URLs supplied by a model."""
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise Problem("素材不存在。", 404)
    return root / "assets" / (key + (".thumb.png" if small else ".png"))


@contextmanager
def _source(raw: bytes, archived_png: bool) -> Iterator[Image.Image]:
    if archived_png and (not raw or len(raw) > PNG_LIMIT):
        raise Problem("便携包内的单张 PNG 不能超过 24 MB。")
    if not archived_png and (not raw or len(raw) > LIMIT):
        raise Problem("请选择不超过 12 MB 的图片。")
    formats = ("PNG",) if archived_png else ("JPEG", "PNG", "WEBP")
    try:
        with Image.open(io.BytesIO(raw), formats=formats) as source:
            if (
                source.width * source.height > MAX_PIXELS
                or max(source.size) > 8192
                or getattr(source, "n_frames", 1) > 1
            ):
                raise Problem("仅支持 1800 万像素以内的单张静态图。")
            yield source
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError, EOFError):
        if archived_png:
            raise Problem("便携包内的作品必须是完整的静态 PNG 图片。") from None
        raise Problem("无法读取图片，请使用 PNG、JPEG 或 WebP。") from None


def archive_pixels(raw: bytes) -> int:
    """Check PNG chunks before admitting a work to the package's decode budget.

    Args:
        raw: A checksummed PNG member.

    Returns:
        The number of pixels that importing the image will decode.
    """
    with _source(raw, True) as source:
        source.verify()
        return source.width * source.height


def verify(raw: bytes, *, archived_png: bool = False) -> Image.Image:
    """Decode bounded pixels and remove EXIF, comments and profiles.

    Args:
        raw: Untrusted image bytes.
        archived_png: Require PNG and use the normalized output size limit.

    Returns:
        A detached, upright RGB or RGBA image.
    """
    with _source(raw, archived_png) as source:
        upright = ImageOps.exif_transpose(source)
        result = upright.convert(
            "RGBA" if "A" in upright.mode or "transparency" in upright.info else "RGB"
        )
        result.info.clear()
        return result


def store_image(
    root: Path,
    raw: bytes,
    *,
    archived_png: bool = False,
    staged: set[str] | None = None,
) -> Row:
    """Write full and thumbnail PNGs atomically on the bounded image executor.

    Args:
        root: Plugin data directory.
        raw: Image bytes to normalize even when supplied by a portable package.
        archived_png: Accept only a normalized-size PNG from the archive reader.
        staged: Track new files for reference-aware cleanup if the transaction fails.

    Returns:
        The content address, pixel dimensions and normalized size.
    """
    im = verify(raw, archived_png=archived_png)
    output = io.BytesIO()
    im.save(output, format="PNG", compress_level=4)
    if output.tell() > PNG_LIMIT:
        raise Problem("处理后的文件过大，请减小图片尺寸。")
    key = hashlib.sha256(output.getbuffer()).hexdigest()
    info = {"hash": key, "width": im.width, "height": im.height, "size": output.tell()}
    for small in (False, True):
        dest = image_path(root, key, small)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file():
            continue
        if small:
            output = io.BytesIO()
            im.thumbnail((440, 440), Image.Resampling.LANCZOS)
            im.save(output, format="PNG")
        tmp = dest.with_suffix("." + uid() + ".tmp")
        try:
            tmp.write_bytes(output.getbuffer())
            tmp.replace(dest)
            if staged is not None:
                staged.add(key)
        finally:
            tmp.unlink(missing_ok=True)
    return info


def allowed(
    c: DB, w: str, purpose: str, *, adapter: str = "", cfg: WorldConfig | None = None
) -> WorldConfig:
    """Check the operation against the verified route or its resolved conversation policy."""
    if cfg is None:
        _, cfg = settings(c, w, adapter=adapter)
    if purpose == "draw":
        return cfg
    if purpose in cfg.denied or purpose in unpack(
        value(c, "SELECT permits FROM control WHERE id=1")
    ).get("deny", []):
        raise Problem("当前设置范围不允许此操作。", 403)
    return cfg


def space_settings(c: DB, w: str, account: str | None = None) -> tuple[Row, WorldConfig]:
    """Resolve the posting account before reading its inherited platform preferences.

    Args:
        c: Current transaction.
        w: Role owning the publication.
        account: Explicit draft account, or the role's selected login if omitted.

    Returns:
        Runtime state and the configuration of the account's actual adapter.

    Raises:
        Problem: No active publishing route matches the account.
    """
    if account is None:
        account = value(
            c,
            "SELECT json_extract(settings,'$.creative.space_account') FROM world_settings WHERE world_id=?",
            (w,),
        )
    if account:
        for route in publication_routes(c, w, None):
            if Target.from_row(route).key == account:
                return settings(c, w, adapter=route["adapter"])
    raise Problem("请选择已关联当前角色的 AiocqHttp 空间账号。", 409)


def space_cover_allowed(
    c: DB, w: str, event: Row | None, *, cfg: WorldConfig | None = None
) -> bool:
    """Check whether an independent space publication can use a generated cover."""
    if not event or event["status"] != "finished" or event["visibility"] != "public":
        return False
    try:
        if cfg is None:
            _, cfg = space_settings(c, w)
        allowed(c, w, "publish", cfg=cfg)
    except Problem:
        return False
    policy = cfg.creative
    return bool(
        policy.auto_space
        and policy.space_image
        and policy.space_image_probability > 0
        and policy.space_account
        and "public_wall" in cfg.features
    )


def asset(c: DB, w: str, ident: str, now: int) -> Row:
    """Read an asset only if its source still permits use."""
    row = need(
        c,
        "SELECT * FROM asset WHERE world_id=? AND id=? AND visibility!='removed'",
        (w, ident),
    )
    if row["contact_id"]:
        access(c, w, row["contact_id"], now).require("reference")
    return row


def self_reference_asset(c: DB, w: str, ident: str) -> Row | None:
    """Resolve a role-owned work that is still approved for drawing reference."""
    if not ident:
        return None
    return one(
        c,
        """SELECT id,title,hash,revision,visibility,
        visibility='public' AND NOT coalesce(json_extract(detail,'$.restricted'),0)
        AND (event_id IS NULL OR EXISTS (SELECT 1 FROM life_event e WHERE e.world_id=asset.world_id
        AND e.id=asset.event_id AND e.status='finished' AND e.visibility='public')) AS public_reference
        FROM asset WHERE world_id=? AND id=?
        AND contact_id IS NULL AND visibility IN ('private','character','public')
        AND json_extract(detail,'$.reference')=1""",
        (w, ident),
    )


def save_asset(
    c: DB,
    w: str,
    a: Asset,
    now: int,
    *,
    file: Row | None = None,
    source: str = "upload",
    scene: Row | None = None,
    adapter: str = "",
) -> str:
    """Changing asset metadata revokes all outstanding approvals for its previous revision."""
    if a.contact and a.visibility in ("public", "character"):
        raise Problem("个人素材不能改为角色共享或公开。", 403)
    if a.visibility == "contact" and not a.contact:
        raise Problem("请选择可见对象。")
    if a.contact:
        ctx = access(c, w, a.contact, now)
        ctx.require("record")
        ctx.require("reference")
    if a.event:
        event = need(c, "SELECT * FROM life_event WHERE world_id=? AND id=?", (w, a.event))
        if (a.visibility == "public" and event["visibility"] != "public") or (
            a.visibility in ("contact", "character") and event["visibility"] == "private"
        ):
            raise Problem("可见范围超过来源活动。")
    if a.visibility == "public":
        allowed(c, w, "publish", adapter=adapter)
        if SENSITIVE.search(a.title + a.description):
            raise Problem("公开素材不能包含敏感资料。")
    if a.reference:
        allowed(c, w, "reference", adapter=adapter, cfg=ctx.config if a.contact else None)
    meta = {"description": a.description, "reference": a.reference, "favorite": a.favorite}
    if a.id:
        old = asset(c, w, a.id, now)
        if old["revision"] != a.revision:
            raise Conflict()
        if old["contact_id"] and old["contact_id"] != a.contact:
            raise Problem("不可转移个人素材。", 403)
        if old["event_id"] and old["event_id"] != a.event:
            raise Problem("素材的来源活动不可变更。")
        linked = """world_id=? AND (asset_id=? OR id IN
            (SELECT draft_id FROM draft_image WHERE world_id=? AND asset_id=?))"""
        params = (w, a.id, w, a.id)
        if value(
            c,
            f"SELECT 1 FROM draft WHERE {linked} AND state='publishing'",
            params,
        ):
            raise Conflict("作品正在发布，请等待结果。")
        if a.visibility == "public" and unpack(old["detail"]).get("restricted"):
            raise Problem("参考素材仅限私人使用，不能公开。", 403)
        c.execute(
            f"DELETE FROM approval WHERE world_id=? AND draft_id IN (SELECT id FROM draft WHERE {linked})",
            (w, *params),
        )
        c.execute(
            f"""UPDATE draft SET state='draft',revision=revision+1 WHERE {linked} AND state IN ('scheduled','approved')""",
            params,
        )
        old_meta = unpack(old["detail"])
        changed(
            c.execute(
                """UPDATE asset SET title=?,visibility=?,contact_id=?,event_id=?,detail=?,revision=revision+1
                    WHERE world_id=? AND id=? AND revision=?""",
                (
                    a.title,
                    a.visibility,
                    a.contact or None,
                    a.event or None,
                    pack({**old_meta, **meta}),
                    w,
                    a.id,
                    a.revision,
                ),
            )
        )
        ident = a.id
    else:
        if not file or a.visibility == "removed":
            raise Problem("请先上传素材。")
        ident = uid()
        meta.update(
            {k: file[k] for k in ("width", "height", "size")},
            scene=scene or {},
            restricted=bool((scene or {}).get("restricted")),
        )
        c.execute(
            "INSERT INTO asset VALUES(?,?,?,?,?,?,?,?,?,?,1)",
            (
                w,
                ident,
                a.title,
                a.visibility,
                a.contact or None,
                a.event or None,
                file["hash"],
                now,
                source,
                pack(meta),
            ),
        )
    if a.event and a.visibility in ("public", "contact"):
        proactive = bool(
            scene
            and scene.get("proactive_art")
            and a.visibility == "public"
            and autonomous_art_allowed(
                c,
                w,
                need(c, "SELECT * FROM life_event WHERE world_id=? AND id=?", (w, a.event)),
            )
        )
        c.execute(
            """UPDATE candidate SET asset_id=? WHERE world_id=? AND event_id=? AND asset_id IS NULL
            AND (?='public' OR contact_id=?) AND job_id IN (SELECT id FROM job j
              WHERE j.world_id=? AND j.state IN ('waiting','ready','running')
              AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=j.world_id AND o.job_id=j.id)
              AND (json_extract(candidate.details,'$.needs_image')=1 OR
                   (? AND j.origin='life' AND candidate.kind!='group_reply' AND candidate.commitment_id IS NULL)))""",
            (ident, w, a.event, a.visibility, a.contact, w, proactive),
        )
        if proactive:
            c.execute(
                """INSERT INTO cycle VALUES(?,'initiative',?,0) ON CONFLICT(world_id,kind)
                DO UPDATE SET next_at=min(cycle.next_at,excluded.next_at)""",
                (w, now),
            )
    c.execute(
        """UPDATE job SET state='ready',next_at=min(?,expires_at-1),worker_id=NULL,lease_until=NULL,revision=revision+1
        WHERE world_id=? AND state IN ('waiting','ready','running') AND id IN (SELECT job_id FROM candidate WHERE world_id=? AND asset_id=?)
        AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.world_id=job.world_id AND o.job_id=job.id)""",
        (now, w, w, ident),
    )
    audit(
        c, w, "admin", "asset." + ("remove" if a.visibility == "removed" else "save"), ident
    )
    return ident


def _mentions_role(c: DB, w: str, cfg: WorldConfig, d: Drawing, origin: str) -> bool:
    if d.mode in ("角色肖像", "表情贴纸"):
        return True
    text = normalize(
        " ".join((d.scene, d.framing, d.title if origin == "automatic" else ""))
    )
    if not text:
        return False
    if "当前角色本人出镜" in text:
        return True
    name = value(c, "SELECT persona_name FROM current_binding WHERE world_id=?", (w,))
    names = {
        normalize(x)
        for x in (cfg.label, name or "", *re.split(r"[,，、;；\s]+", cfg.aliases))
        if x.strip() and not x.startswith("_")
    }
    subject = r"在|穿|身穿|站|坐|躺|走|跑|笑|跳|抱|拿|骑|吃|喝|看|做|戴|与|和|旁|一起"
    portrait = r"自拍|肖像|画像|照片|头像|形象|全身照|半身照|证件照|样子|外貌|侧脸|脸|表情|衣着|模样|背影|身影|双手"
    image_of_you = (
        r"(?:画|绘制|描绘|拍)(?:一下|一张|一幅|一个|个|下)?\s*你(?=$|[\s，。！？!?、,]|吧|呀|自己|的(?:"
        + portrait
        + r")|"
        + subject
        + ")"
    )
    if re.search(
        image_of_you
        + r"|(?:把|将)你(?:自己)?(?:画|绘制|描绘)|你的(?:"
        + portrait
        + r")|你(?:自己)?(?:在|穿|身穿|站|坐|躺|走|跑|笑|跳|抱|拿|骑|吃|喝|戴|与|和我)"
        r"|你(?:能|可以|能不能|可不可以)?(?:给我|帮我)?(?:画|绘制|拍|发)(?:一张|张|个)?自拍"
        r"|\b(?:draw|paint|depict)\s+(?:you|yourself)\b|\b(?:portrait|photo|picture)\s+of\s+you\b"
        r"|\byour\s+(?:portrait|selfie|face|appearance|photo|avatar)\b|\byou\s+(?:wearing|standing|sitting|holding)\b",
        text,
    ):
        return True
    if origin != "requested" and re.search(
        r"(?:角色自身|角色本人|角色自己|自画像|(?:自己|本人)(?:的)?(?:" + portrait + r"))"
        r"|\bself[- ]portrait\b",
        text,
    ):
        return True
    if origin == "automatic" and re.search(
        r"我的(?:"
        + portrait
        + r")|我(?:身穿|穿着|戴着)|(?:给自己|为自己)(?:拍|画)|(?:^|[\s，。])自拍"
        r"|\bmy\s+(?:portrait|selfie|face|appearance|photo|avatar)\b",
        text,
    ):
        return True
    for name in names - {"我", "你", "自己", "本人", "me", "you", "myself"}:
        # A leading call to the bot is not itself a subject of the picture.
        subject_text = (
            re.sub(
                r"^"
                + re.escape(name)
                + r"(?:[，,：:]\s*|\s*(?=请|帮我|给我|能不能|能帮|可以|麻烦|please|can you|could you))",
                "",
                text,
            )
            if origin == "requested"
            else text
        )
        if origin == "requested":
            subject_text = re.sub(
                r"(?:不要|别|不(?:要)?画|不要(?:画|绘制|描绘)|\b(?:without|no)\s+)\s*"
                + re.escape(name),
                "",
                subject_text,
            )
        if re.fullmatch(r"[a-z0-9][a-z0-9 ._-]*", name):
            if origin == "requested":
                subject_text = re.sub(
                    r"\b(?:a|an|some)\s+" + re.escape(name) + r"\b", "", subject_text
                )
            if re.search(
                r"(?<![a-z0-9_])" + re.escape(name) + r"(?![a-z0-9_])", subject_text
            ):
                return True
        elif len(name) > 1 and name in subject_text:
            return True
        elif len(name) == 1 and re.search(
            r"(?:^|[\s，。！？!?、,]|画|绘制|描绘)"
            + re.escape(name)
            + r"(?=$|[\s，。！？!?、,]|的(?:"
            + portrait
            + r")|"
            + subject
            + r")",
            subject_text,
        ):
            return True
    return False


def scene(
    c: DB,
    w: str,
    d: Drawing,
    now: int,
    *,
    origin: str = "manual",
    timed: bool = False,
    adapter: str = "",
) -> Row:
    """Build a reproducible image brief from explicitly approved sources."""
    from ..adapters.images import config as drawing_config

    if d.contact:
        ctx = access(c, w, d.contact, now)
        for purpose in ("record", "reference"):
            ctx.require(purpose)
        cfg = ctx.config
    else:
        _, cfg = settings(c, w, adapter=adapter)
    if d.mask and not d.references:
        raise Problem("局部改图需要底图。")
    if d.references:
        allowed(c, w, "reference", cfg=cfg)
    event = None
    event_detail = {}
    if d.event:
        event = need(
            c,
            "SELECT * FROM life_event WHERE world_id=? AND id=? AND status!='cancelled'",
            (w, d.event),
        )
        event_detail = unpack(event["detail"])
    public_art = timed or bool(
        origin == "automatic"
        and event
        and event["visibility"] == "public"
        and (
            autonomous_art_allowed(c, w, event)
            or (adapter and space_cover_allowed(c, w, event, cfg=cfg))
        )
    )
    max_refs = 4 if drawing_config(c, w)[1].multi else 1
    if len(d.references) > max_refs:
        raise Problem("请先确认服务支持多张参考图。")
    refs = []
    restricted = bool(d.contact)
    for ident in [*d.references, *([d.mask] if d.mask else [])]:
        a = asset(c, w, ident, now)
        if not unpack(a["detail"]).get("reference") or (
            a["contact_id"] and a["contact_id"] != d.contact
        ):
            raise Problem("请只使用本范围内获准绘图的参考素材。", 403)
        refs.append({"id": a["id"], "revision": a["revision"], "hash": a["hash"]})
    preset = next((p for p in cfg.scene_presets if p.name == d.preset), None)
    if d.preset and not preset:
        raise Problem("场景预设已移除，请重新选择。", 409)
    if not preset and origin in ("requested", "automatic"):
        text = normalize(
            " ".join((d.scene, d.title, str(event_detail.get("location", ""))))
            if origin == "automatic"
            else d.scene
        )
        matches = []
        for p in cfg.scene_presets:
            name = normalize(p.name)
            description = re.sub(
                r"(?:不要|别|不使用|不用|避开|排除|\b(?:without|no)\s+)\s*(?:使用|选择|画|场景预设)?\s*"
                + re.escape(name),
                "",
                text,
            )
            if (
                name == description
                or (len(name) >= 2 and name in description and not name.isascii())
                or (
                    name.isascii()
                    and re.search(
                        r"(?<![a-z0-9_])" + re.escape(name) + r"(?![a-z0-9_])", description
                    )
                )
            ):
                matches.append(p)
        # An ambiguous request can be resolved by selecting the preset explicitly.
        if len(matches) == 1:
            preset = matches[0]
    try:
        allowed(c, w, "reference", cfg=cfg)
        can_reference = True
    except Problem:
        can_reference = False
    if preset and not refs and can_reference:
        for ident in preset.references:
            a = self_reference_asset(c, w, ident)
            if a:
                refs.append({k: a[k] for k in ("id", "revision", "hash")})
        if len(refs) > max_refs:
            raise Problem("场景预设使用多张参考图，请确认绘图服务支持。")
    if not d.scene.strip() and not (preset and (preset.prompt or refs)):
        raise Problem("请填写画面描述或选择有可用内容的场景预设。")
    role_description = d.model_copy(
        update={"framing": d.framing + " " + (preset.prompt if preset else "")}
    )
    role_subject = _mentions_role(c, w, cfg, role_description, origin)
    automatic_ref = None
    if (
        d.use_self_reference
        and not d.references
        and (len(refs) < max_refs or any(r["id"] == cfg.self_reference for r in refs))
        and cfg.self_reference
        and role_subject
        and can_reference
    ):
        a = self_reference_asset(c, w, cfg.self_reference)
        if a:
            automatic_ref = {k: a[k] for k in ("id", "revision", "hash")}
            if automatic_ref not in refs:
                refs.append(automatic_ref)
    fixed = []
    if role_subject or d.mode in ("角色肖像", "第一视角", "表情贴纸"):
        fixed.extend([cfg.appearance, cfg.wardrobe])
    if role_subject or d.mode in ("角色肖像", "表情贴纸"):
        fixed.extend(
            f"{label}：{val}"
            for label, val in (
                ("种族", cfg.species),
                ("性别", cfg.gender),
                ("年龄", cfg.age),
            )
            if val and not SENSITIVE.search(val)
        )
    appearance_prompt = cfg.self_prompt.strip() if role_subject else ""
    if public_art and SENSITIVE.search(appearance_prompt):
        appearance_prompt = ""
    if appearance_prompt:
        fixed.append(appearance_prompt)
    if automatic_ref:
        fixed.append("自我参考图用于保持角色外貌一致，请按本次场景和构图重新创作。")
    if preset and preset.prompt and not (public_art and SENSITIVE.search(preset.prompt)):
        fixed.append(preset.prompt)
    locked = list(dict.fromkeys(x for x in fixed if x))
    if event:
        if event["visibility"] != "public":
            restricted = True
        fixed.extend([event["milestone"], event_detail.get("outfit", "")])
        if location := event_detail.get("location", ""):
            if not SENSITIVE.search(location):
                fixed.append(location)
        if event["status"] == "finished":
            fixed.append(event["facts"])
    if public_art and SENSITIVE.search(
        " ".join((d.scene, d.framing, d.exclusions, *fixed))
    ):
        restricted = True
    return {
        "fixed": list(dict.fromkeys(x for x in fixed if x)),
        "scene": d.scene,
        "framing": d.mode + " " + d.framing,
        "exclusions": [d.exclusions] if d.exclusions else [],
        "references": refs,
        "self_reference": automatic_ref,
        "locked": locked,
        "preset": preset.name if preset else "",
        "restricted": restricted,
    }


def public_source(
    c: DB,
    w: str,
    event: str,
    media: str,
    now: int,
    *,
    extra_assets: Sequence[str] = (),
    qzone: bool = False,
    adapter: str = "",
) -> Row:
    """Validate all public sources in one snapshot without joining personal data.

    Args:
        c: Current database transaction.
        w: Role owning the draft and works.
        event: Optional source event.
        media: Optional original cover.
        now: Current Unix time.
        extra_assets: Ordered works following the cover.
        qzone: Enforce the combined normalized PNG budget for SnowLuma.
        adapter: Verified platform of the publication, if applicable.

    Returns:
        Public model fields, source revisions and internal file references.
        Only the fields mapping is intended for language models.
    """
    cfg = allowed(c, w, "publish", adapter=adapter)
    voice = persona_context(
        cfg, limit=320, public=True, include={"voice", "personality", "social_style"}
    )
    data = {"public_voice": public_voice("", voice), "public_fact": "", "public_asset": ""}
    fact = None
    if event:
        row = need(
            c,
            "SELECT milestone,facts,revision FROM life_event WHERE world_id=? AND id=? AND status='finished' AND visibility='public'",
            (w, event),
        )
        data["public_fact"] = row["milestone"] + " " + row["facts"]
        fact = row["revision"]

    files = []
    if extra_assets and (not media or len(extra_assets) > 8):
        raise Problem("请保留一张封面，配图总数不能超过 9 张。")
    if media:
        ids = [media, *extra_assets]
        marks = ",".join("?" for _ in ids)
        works = rows(
            c,
            f"""SELECT a.id,a.title,a.hash,a.revision,
                json_extract(a.detail,'$.description') AS caption,
                json_extract(a.detail,'$.size') AS size
                FROM asset a WHERE a.world_id=? AND a.id IN ({marks})
                AND a.visibility='public' AND a.contact_id IS NULL
                AND NOT coalesce(json_extract(a.detail,'$.restricted'),0)
                AND (a.event_id IS NULL OR EXISTS(
                    SELECT 1 FROM life_event e WHERE e.world_id=a.world_id
                    AND e.id=a.event_id AND e.status='finished' AND e.visibility='public'))""",
            (w, *ids),
        )
        if len(works) != len(ids):
            raise Problem("配图重复或已不允许公开使用，请重新选择。", 403)
        if qzone and sum(int(row["size"] or 0) for row in works) > QZONE_LIMIT:
            raise Problem("QQ 空间配图合计最多 12 MiB，请减少配图或缩小尺寸。")
        lookup = {row["id"]: row for row in works}
        for ident in ids:
            row = lookup[ident]
            caption = row["title"] + " " + (row["caption"] or "")
            if SENSITIVE.search(caption):
                raise Problem("配图说明包含敏感信息，请更换素材或修改说明。")
            if ident == media:
                data["public_asset"] = caption
            files.append({k: row[k] for k in ("id", "hash", "revision")})
    if SENSITIVE.search(" ".join(data.values())):
        raise Problem("公开资料包含敏感信息，请更换素材或修改说明。")
    return {
        "fields": data,
        "event": fact,
        "asset": files[0]["revision"] if files else None,
        "files": files,
    }


def publication_routes(c: DB, w: str, epoch: int | None) -> list[Row]:
    """Collect recent real sessions for each posting account in a binding epoch.

    Args:
        c: Current database snapshot.
        w: Role owning the draft.
        epoch: Binding revision to verify, or None to use the current revision.

    Returns:
        Internal login coordinates and up to eight recent origins per account.
    """
    epoch = binding(c, w, epoch)["epoch"]
    return rows(
        c,
        """WITH choices AS (
        SELECT b.*,r.umo,coalesce(a.group_id,'') AS group_id,
               row_number() OVER(PARTITION BY b.platform,b.adapter,b.bot_account
               ORDER BY r.seen_at DESC,r.umo) AS priority
        FROM enabled_audience b JOIN route r USING(world_id,epoch,audience_id)
        JOIN audience_endpoint e USING(world_id,audience_id)
        JOIN audience a ON a.world_id=b.world_id AND a.id=b.audience_id
        WHERE b.world_id=? AND b.epoch=? AND b.state='active'
          AND b.platform='aiocqhttp' AND r.umo=e.umo
          AND (b.group_key='' OR b.group_key=a.group_id))
        SELECT * FROM choices WHERE priority<=8 ORDER BY adapter,bot_account,priority""",
        (w, epoch),
    )


def moment_assets(c: DB, w: str, row: Row) -> list[str]:
    """Read attached works in their reviewed order, including the original cover.

    Args:
        c: Current database snapshot.
        w: Role that owns the draft.
        row: Draft with id and asset_id.

    Returns:
        Ordered work identifiers, or an empty list for a text-only draft.
    """
    extra = [
        a[0]
        for a in c.execute(
            "SELECT asset_id FROM draft_image WHERE world_id=? AND draft_id=? ORDER BY position",
            (w, row["id"]),
        )
    ]
    if extra and not row["asset_id"]:
        raise Conflict("首张配图不可用，请重新编辑动态。")
    return ([row["asset_id"]] if row["asset_id"] else []) + extra


def attach_moment_images(c: DB, w: str, items: list[Row]) -> None:
    """Attach one page of artwork captions and thumbnail revisions in one query.

    Args:
        c: Current database snapshot.
        w: Owning role.
        items: Dashboard draft summaries to enrich in place.
    """
    if not items:
        return
    lookup = {item["id"]: item for item in items}
    for item in items:
        item.update(extra_assets=[], image_items=[], asset_revision=None)
    marks = ",".join("?" for _ in items)
    for image in rows(
        c,
        f"""WITH selected AS (
        SELECT world_id,id,asset_id FROM draft WHERE world_id=? AND id IN ({marks})),
        pictures AS (
        SELECT world_id,id,1 AS position,asset_id FROM selected WHERE asset_id IS NOT NULL
        UNION ALL
        SELECT s.world_id,s.id,i.position,i.asset_id FROM selected s
        JOIN draft_image i ON s.world_id=i.world_id AND s.id=i.draft_id)
        SELECT p.id AS draft_id,p.position,p.asset_id AS id,a.title,a.revision,
               a.visibility,json_extract(a.detail,'$.size') AS size
        FROM pictures p LEFT JOIN asset a ON a.world_id=p.world_id AND a.id=p.asset_id
        AND a.visibility!='removed' AND a.contact_id IS NULL ORDER BY p.id,p.position""",
        (w, *lookup),
    ):
        item = lookup[image.pop("draft_id")]
        if image.pop("position") > 1:
            item["extra_assets"].append(image["id"])
        else:
            item["asset_revision"] = image["revision"]
        item["image_items"].append(image)


def check_public_body(body: str) -> None:
    """Use the same public text checks during generation, drafting and publication.

    Args:
        body: A proposed wall or space post, without target metadata.

    Raises:
        Problem: The text contains personal details, a mention or a command.
    """
    if re.search(r"@|\[CQ:|<at|同意跟进 ", body) or SENSITIVE.search(body):
        raise Problem("外发或可分享的动态不能包含点名、确认语或隐私信息。", 422)


def publication_material(
    c: DB, w: str, row: Row, now: int, *, approve: bool = False
) -> Row:
    """Check the cover, attached works and event together at every external boundary.

    Args:
        c: Current database transaction.
        w: Role owning all sources.
        row: Stored draft with an immutable target for this revision.
        now: Current Unix time.
        approve: Record the current revisions on explicit review.

    Returns:
        Revisions and content hashes for exactly the reviewed image sequence.
    """
    target = row["target"]
    if (
        row["visibility"] not in VISIBILITY.get(target, ())
        or (target != "wall" and not row["publisher_key"])
        or not row["body"].strip()
    ):
        raise Problem("请检查动态正文、发布账号和可见范围。")
    check_public_body(row["body"])
    extras = rows(
        c,
        "SELECT * FROM draft_image WHERE world_id=? AND draft_id=? ORDER BY position",
        (w, row["id"]),
    )
    if extras and (target != "qzone" or not row["asset_id"]):
        raise Conflict("配图与发布目标不匹配，请重新编辑。")
    source = public_source(
        c,
        w,
        row["event_id"],
        row["asset_id"],
        now,
        extra_assets=[image["asset_id"] for image in extras],
        qzone=target == "qzone",
        adapter=space_settings(c, w, row["publisher_key"])[0]["adapter"]
        if target == "qzone"
        else "",
    )
    for index, image in enumerate(extras, 2):
        if image["position"] != index:
            raise Conflict("配图顺序已变化，请重新编辑。")
        version = source["files"][index - 1]["revision"]
        if approve:
            c.execute(
                """UPDATE draft_image SET asset_version=? WHERE world_id=? AND draft_id=? AND position=?""",
                (version, w, row["id"], index),
            )
        elif version != image["asset_version"]:
            raise Conflict("配图已更改，请重新审核。")
    return {**source, "hashes": [a["hash"] for a in source["files"]]}


def draft(c: DB, w: str, m: Moment, now: int) -> str:
    """Create or revise a wall draft, invalidating the approval even for a timing change."""
    if m.visibility not in VISIBILITY[m.target]:
        raise Problem("所选平台不支持这个可见范围。")
    publisher_key = ""
    adapter = ""
    if m.target != "wall":
        publisher_key = m.publisher_key
        adapter = space_settings(c, w, publisher_key)[0]["adapter"]
    if m.extra_assets and (
        m.target != "qzone"
        or not m.asset
        or len(set([m.asset, *m.extra_assets])) != len(m.extra_assets) + 1
    ):
        raise Problem("请选择 QQ 空间的首张配图，并移除重复项。")
    extras = []
    if m.target != "wall" or m.visibility != "private":
        check_public_body(m.body)
        source = public_source(
            c,
            w,
            m.event,
            m.asset,
            now,
            extra_assets=m.extra_assets,
            qzone=m.target == "qzone",
            adapter=adapter,
        )
        extras = [(img["id"], img["revision"]) for img in source["files"][1:]]
    else:
        if m.asset and asset(c, w, m.asset, now)["contact_id"]:
            raise Problem("个人素材不能放入角色动态墙。", 403)
        if m.event:
            need(c, "SELECT 1 FROM life_event WHERE world_id=? AND id=?", (w, m.event))
    ident = m.id or uid()
    data = (
        m.event or None,
        m.asset or None,
        m.body,
        m.visibility,
        m.target,
        m.schedule_at,
        publisher_key,
    )
    if m.id:
        changed(
            c.execute(
                """UPDATE draft SET event_id=?,asset_id=?,body=?,visibility=?,target=?,schedule_at=?,publisher_key=?,receipt=NULL,state='draft',
             revision=revision+1 WHERE world_id=? AND id=? AND revision=? AND state IN ('draft','approved','scheduled','local','revoked','failed')""",
                (*data, w, ident, m.revision),
            )
        )
        c.execute("DELETE FROM approval WHERE world_id=? AND draft_id=?", (w, ident))
        c.execute("DELETE FROM draft_image WHERE world_id=? AND draft_id=?", (w, ident))
        c.execute("DELETE FROM creative_post WHERE world_id=? AND draft_id=?", (w, ident))
    else:
        c.execute(
            """INSERT INTO draft(world_id,id,event_id,asset_id,body,visibility,target,schedule_at,publisher_key,state,created_at)
                     VALUES(?,?,?,?,?,?,?,?,?,'draft',?)""",
            (w, ident, *data, now),
        )
    c.executemany(
        "INSERT INTO draft_image(world_id,draft_id,position,asset_id,asset_version) VALUES(?,?,?,?,?)",
        [
            (w, ident, pos, image, revision)
            for pos, (image, revision) in enumerate(extras, 2)
        ],
    )
    audit(c, w, "admin", "moment.draft", ident)
    return ident


def remove_moment(c: DB, w: str, ident: str, revision: int, now: int) -> None:
    """Remove local drafts and retain hidden external publication receipts."""
    row = need(
        c,
        "SELECT state FROM draft WHERE world_id=? AND id=? AND removed_at IS NULL",
        (w, ident),
    )
    if row["state"] == "publishing":
        raise Conflict("动态正在发布，请等待结果。")
    if row["state"] in ("published", "unknown"):
        changed(
            c.execute(
                """UPDATE draft SET removed_at=?,revision=revision+1
                WHERE world_id=? AND id=? AND revision=? AND removed_at IS NULL""",
                (now, w, ident, revision),
            )
        )
        c.execute("DELETE FROM approval WHERE world_id=? AND draft_id=?", (w, ident))
    else:
        changed(
            c.execute(
                "DELETE FROM draft WHERE world_id=? AND id=? AND revision=?",
                (w, ident, revision),
            )
        )
    audit(c, w, "admin", "moment.remove", ident)


def change_moment(
    c: DB,
    w: str,
    epoch: int,
    ident: str,
    revision: int,
    action: str,
    now: int,
    *,
    enabled: bool = False,
) -> None:
    """Separate approval, external scheduling and local archiving."""
    binding(c, w, epoch)
    row = need(
        c,
        "SELECT * FROM draft WHERE world_id=? AND id=? AND revision=? AND removed_at IS NULL",
        (w, ident, revision),
    )
    state = row["state"]
    external = row["target"] != "wall"
    if action == "favorite":
        changed(
            c.execute(
                "UPDATE draft SET favorite=1-favorite WHERE world_id=? AND id=? AND revision=?",
                (w, ident, revision),
            )
        )
        return
    if state in ("publishing", "published", "unknown"):
        raise Conflict("已提交平台或结果未知，不能在本地撤回或再次发送。")
    if action == "revoke":
        new = "revoked"
        c.execute("DELETE FROM approval WHERE world_id=? AND draft_id=?", (w, ident))
    elif action == "approve" and state == "draft":
        versions = (
            publication_material(c, w, row, now, approve=True)
            if external or row["visibility"] != "private"
            else {"asset": None, "event": None}
        )
        c.execute(
            "INSERT OR REPLACE INTO approval VALUES(?,?,?,?,?,?,?)",
            (w, ident, revision + 1, versions["asset"], versions["event"], epoch, now),
        )
        new = "approved"
    elif action == "schedule" and state == "approved":
        if external and not enabled:
            raise Problem("发布账号不可用，或动态发布尚未开启。")
        approved = need(
            c,
            "SELECT * FROM approval WHERE world_id=? AND draft_id=? AND version=? AND epoch=?",
            (w, ident, revision, epoch),
        )
        if external:
            from .creative import permitted_space

            permitted_space(c, w, row, now)
            source = publication_material(c, w, row, now)
            if (approved["asset_version"], approved["event_version"]) != (
                source["asset"],
                source["event"],
            ):
                raise Conflict("引用内容已更新，请重新审核。")
        c.execute(
            "UPDATE approval SET version=version+1 WHERE world_id=? AND draft_id=?",
            (w, ident),
        )
        new = "scheduled"
        c.execute(
            "UPDATE draft SET schedule_at=max(coalesce(schedule_at,?),?) WHERE world_id=? AND id=?",
            (now, now, w, ident),
        )
    else:
        raise Conflict("审批状态已更改，请刷新后重试。")
    changed(
        c.execute(
            "UPDATE draft SET state=?,revision=revision+1 WHERE world_id=? AND id=? AND revision=?",
            (new, w, ident, revision),
        )
    )
    audit(c, w, "admin", "moment." + action, ident)
