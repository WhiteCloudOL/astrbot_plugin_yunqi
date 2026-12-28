"""Explicit Images-only client. No chat endpoint, shared provider keys or redirect forwarding."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import ipaddress
import json
import os
import re
import socket
from collections.abc import Awaitable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

import aiohttp
from pydantic import Field, field_validator, model_validator
from yarl import URL

from ..domain.core import (
    Conflict,
    Problem,
    Row,
    clock,
    digest,
    normalize,
    pack,
    uid,
    unpack,
)
from ..domain.decisions import autonomous_art_allowed
from ..domain.policy import access, settings
from ..domain.settings import Form, Short
from ..services import clean_output, media, usage
from ..services.bindings import binding
from ..services.prompts import estimate
from ..services.retries import execute
from ..storage.database import DB, Database, audit, need, one, rows


class Files:
    """Keep large decodes, hashing, archives and secrets out of the event loop."""

    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="yunqi-media")
        self._gate = asyncio.Semaphore(2)
        self.assets = asyncio.Lock()

    async def retire(self, db: Database) -> None:
        """Release private files after commit, retaining bytes still used in another scope."""
        async with self.assets:
            batch = await db.read(
                lambda c: rows(
                    c,
                    """SELECT hash,NOT EXISTS(
                SELECT 1 FROM asset a WHERE a.hash=p.hash AND a.visibility!='removed') AS unused
                FROM pending_file p LIMIT 64""",
                )
            )
            if not batch:
                return

            def remove() -> list[tuple[str]]:
                done = []
                for entry in batch:
                    try:
                        if entry["unused"]:
                            for small in (False, True):
                                media.image_path(db.root, entry["hash"], small).unlink(
                                    missing_ok=True
                                )
                        done.append((entry["hash"],))
                    except OSError:
                        continue
                return done

            done = await self.run(remove)
            await db.write(
                lambda c: c.executemany(
                    "DELETE FROM pending_file WHERE hash=? AND NOT EXISTS(SELECT 1 FROM asset a WHERE a.hash=pending_file.hash AND a.visibility!='removed')",
                    done,
                )
            )
            await db.write(
                lambda c: c.execute(
                    "DELETE FROM pending_file WHERE EXISTS(SELECT 1 FROM asset a WHERE a.hash=pending_file.hash AND a.visibility!='removed')"
                )
            )

    @staticmethod
    async def settle[T](operation: Awaitable[T]) -> T:
        """Keep the caller's locks until a started file operation or commit settles.

        Args:
            operation: Work whose effects must be known before releasing a lock.

        Returns:
            The completed operation's result.

        Raises:
            asyncio.CancelledError: After the underlying work has stopped.
        """
        pending = asyncio.ensure_future(operation)
        try:
            return await asyncio.shield(pending)
        except asyncio.CancelledError:
            # A second cancellation must not detach a still-running executor thread.
            drain = asyncio.gather(pending, return_exceptions=True)
            while not drain.done():
                try:
                    await asyncio.shield(drain)
                except asyncio.CancelledError:
                    continue
            raise

    async def run[T](self, func, *args) -> T:
        """Apply backpressure until the worker has released all file handles."""
        async with self._gate:
            pending = asyncio.get_running_loop().run_in_executor(self._pool, func, *args)
            return await self.settle(pending)

    async def close(self) -> None:
        """Join existing file operations before completing plugin unload."""
        await asyncio.to_thread(self._pool.shutdown, wait=True, cancel_futures=True)


class ImageSettings(Form):
    base: str = Field(default="", max_length=350)
    model: Short = ""
    fallback: Short = ""
    attempts: int | None = Field(None, ge=1, le=10)
    size: str = Field(default="", pattern=r"^(auto|\d{2,4}x\d{2,4})?$")
    quality: Short = ""
    format: Literal["", "png", "jpeg", "webp"] = ""
    response: Literal["", "b64_json", "url"] = ""
    timeout: int = Field(120, ge=15, le=420)
    background: Literal["", "auto", "transparent", "opaque"] = ""
    count: int = Field(1, ge=1, le=4)
    multi: bool = False
    generation_path: str = Field("/images/generations", max_length=100)
    edit_path: str = Field("/images/edits", max_length=100)

    @field_validator("size", mode="before")
    @classmethod
    def _normalize_size(cls, value: Any) -> Any:
        if isinstance(value, str):
            return re.sub(r"\s*[×Xx]\s*", "x", value.strip())
        return value

    @model_validator(mode="after")
    def _verify(self):
        if self.fallback and self.fallback == self.model:
            raise Problem("备选绘图模型与主模型重复。")
        if self.base:
            try:
                base = URL(self.base)
                if (
                    base.scheme not in ("http", "https")
                    or not base.host
                    or base.user is not None
                    or base.query_string
                    or base.fragment
                    or "\\" in self.base
                    or not base.port
                    or base.path.rstrip("/").endswith(
                        ("/images/generations", "/images/edits")
                    )
                ):
                    raise ValueError
                if (
                    base.scheme == "http"
                    and base.host != "localhost"
                    and not ipaddress.ip_address(base.host).is_private
                ):
                    raise ValueError
                self.base = str(base).rstrip("/")
            except (ValueError, TypeError, UnicodeError):
                raise Problem(
                    "请输入不含凭据、查询参数及具体操作路径的 HTTPS 服务地址。本机和内网 IP 可用 HTTP。"
                ) from None
        for path in (self.generation_path, self.edit_path):
            if not re.fullmatch(r"(?:/[\w-]+)+", path):
                raise Problem("图片接口路径必须是相对当前服务的路径。")
        if self.background == "transparent" and self.format == "jpeg":
            raise Problem("透明背景需要 PNG 或 WebP。")
        return self


def config(c: DB, w: str) -> tuple[int, ImageSettings]:
    """Load only a non-secret connection profile."""
    r = one(
        c,
        "SELECT revision,fields FROM service_setting WHERE world_id=? AND kind='images'",
        (w,),
    )
    return (
        (r["revision"], ImageSettings.model_validate(unpack(r["fields"])))
        if r
        else (0, ImageSettings())
    )


def _key(path: Path, base: str, key: str | None = None) -> str:
    if key is not None:
        if not key:
            path.unlink(missing_ok=True)
            return ""
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        temp = path.with_suffix("." + uid())
        try:
            with temp.open("x", encoding="utf8") as file:
                os.chmod(temp, 0o600)
                file.write(pack({"endpoint": digest(base), "key": key}))
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        return key
    if path.is_file():
        obj = unpack(path.read_text(encoding="utf8"))
        if obj.get("endpoint") == digest(base):
            return obj["key"]
    return ""


async def bounded(resp: aiohttp.ClientResponse, maximum: int) -> bytes:
    """Limit uncompressed response bytes and never propagate provider error bodies."""
    if resp.status not in (200, 201):
        if resp.status in (400, 401, 403, 404, 413, 422, 429):
            raise Problem(
                f"绘图请求被拒绝（HTTP {resp.status}），请检查地址、密钥与模型设置。", 422
            )
        raise Problem("服务未确认结果，已停止重试。", 502)
    data = bytearray()
    async for block in resp.content.iter_chunked(64 * 1024):
        if len(data) + len(block) > maximum:
            raise Problem("返回的资料超过允许大小。", 502)
        data.extend(block)
    return bytes(data)


def _public_socket(addr):
    family, typ, proto, _, sockaddr = addr
    if not ipaddress.ip_address(sockaddr[0]).is_global:
        raise OSError("Non-public image destination")
    return socket.socket(family=family, type=typ, proto=proto)


def _decode(raw: bytes, count: int) -> tuple[Row, list[bytes | str]]:
    try:
        obj = json.loads(raw)
        items = obj["data"]
        if not isinstance(items, list) or not items or len(items) > count:
            raise ValueError
        decoded = []
        for item in items:
            if item.get("b64_json"):
                b = base64.b64decode(item["b64_json"], validate=True)
                if len(b) > media.LIMIT:
                    raise ValueError
                decoded.append(b)
            elif isinstance(item.get("url"), str) and len(item["url"]) < 8192:
                decoded.append(item["url"])
            else:
                raise ValueError
        return {"raw_completion": {"usage": obj.get("usage")}, "count": len(items)}, decoded
    except (
        AttributeError,
        ValueError,
        TypeError,
        KeyError,
        binascii.Error,
        RecursionError,
    ):
        raise Problem("返回格式或文件大小不符，请检查绘图服务的输出设置。", 502) from None


class Images:
    """Serve one queued generation at a time, sharing a bounded HTTP pool."""

    def __init__(self, db: Database, files: Files, providers: Any):
        self.db = db
        self.files = files
        self.providers = providers
        self._lock = asyncio.Lock()
        self._settings = asyncio.Lock()
        self._session: aiohttp.ClientSession | None = None

    async def close(self) -> None:
        """Close any previously opened connection pool."""
        if self._session:
            await self._session.close()
            self._session = None

    def _secret(self, w: str) -> Path:
        return self.db.root / "private" / (digest("drawing", w) + ".json")

    async def info(self, w: str) -> Row:
        """Return a credential presence flag, never a key fragment."""
        (revision, cfg), world = await self.db.read(
            lambda c: (config(c, w), settings(c, w)[1])
        )
        filled = bool(await self.files.run(_key, self._secret(w), cfg.base))
        return {
            "revision": revision,
            "settings": cfg.model_dump(),
            "defaults": ImageSettings().model_dump(),
            "self_reference": bool(world.self_reference),
            "scene_presets": [p.name for p in world.scene_presets],
            "inherited_attempts": self.providers.policy(world, "images").attempts,
            "key_set": filled,
            "complete": bool(cfg.base and cfg.model and filled),
        }

    async def save(
        self, w: str, epoch: int, revision: int, cfg: ImageSettings, secret: str | None
    ) -> Row:
        """Bind credentials to the exact endpoint. Preserve a key only when its endpoint is unchanged."""
        if secret and (not cfg.base or not re.fullmatch("[!-~]{1,2048}", secret)):
            raise Problem("请先填写绘图地址并检查密钥格式。")
        async with self._settings:

            def update(c: DB):
                binding(c, w, epoch)
                actual, old = config(c, w)
                if actual != revision:
                    raise Conflict()
                c.execute(
                    "INSERT OR REPLACE INTO service_setting VALUES(?,'images',?,?)",
                    (w, pack(cfg.model_dump()), revision + 1),
                )
                audit(c, w, "admin", "images.settings")
                return old.base

            old = await self.db.write(update)
            if secret is not None or old != cfg.base:
                await self.files.run(_key, self._secret(w), cfg.base, secret or "")
            return await self.info(w)

    async def check(self, w: str) -> Row:
        """Validate locally. No network attempt can incur charges."""
        info = await self.info(w)
        if not info["complete"]:
            raise Problem("基础配置尚不完整，请先保存地址、模型和服务端密钥。")
        return {"message": "绘图服务配置完整，密钥与地址匹配。"}

    async def _request(
        self, cfg: ImageSettings, secret: str, prompt: str, refs: list[bytes], mask: bool
    ) -> tuple[Row, list[bytes | str]]:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(limit=3, ttl_dns_cache=90),
                cookie_jar=aiohttp.DummyCookieJar(),
            )
        fields = {"model": cfg.model, "prompt": prompt, "n": cfg.count}
        for k, v in (
            ("size", cfg.size),
            ("quality", cfg.quality),
            ("response_format", cfg.response),
            ("output_format", cfg.format),
            ("background", cfg.background),
        ):
            if v:
                fields[k] = v
        if refs:
            path = cfg.edit_path
            form = aiohttp.FormData()
            for k, v in fields.items():
                form.add_field(k, str(v))
            multiple = len(refs) - int(mask) > 1
            for i, content in enumerate(refs):
                name = (
                    "mask"
                    if mask and i == len(refs) - 1
                    else "image[]"
                    if multiple
                    else "image"
                )
                form.add_field(
                    name, content, filename=f"ref{i}.png", content_type="image/png"
                )
            args = {"data": form}
        else:
            path = cfg.generation_path
            args = {"json": fields}
        try:
            async with self._session.post(
                cfg.base + path,
                headers={"Authorization": "Bearer " + secret},
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=cfg.timeout),
                **args,
            ) as resp:
                if 300 <= resp.status < 600:
                    # Only pass the status, never the URL, provider text or headers.
                    raise clean_output.ModelFailure(
                        clean_output.diagnose(f"HTTP {resp.status}")
                    )
                raw = await bounded(resp, cfg.count * 17 * 1024 * 1024)
        except (aiohttp.ClientSSLError, aiohttp.InvalidURL):
            raise Problem("绘图服务地址或安全证书无效。", 422) from None
        except aiohttp.ClientConnectorError as exc:
            # No request reached the service, so a retry cannot duplicate an image.
            raise clean_output.ModelFailure(clean_output.diagnose(exc)) from None
        return await self.files.run(_decode, raw, cfg.count)

    async def _download(self, items: list[bytes | str]) -> list[bytes]:
        # Download failures must never cause a new billable generation.
        result = []
        for item in items:
            if isinstance(item, bytes):
                result.append(item)
                continue
            try:
                link = URL(item)
            except (TypeError, ValueError, UnicodeError):
                raise Problem("生成结果中的图片地址无效。", 502) from None
            if (
                link.user is not None
                or link.scheme != "https"
                or not link.host
                or link.fragment
            ):
                raise Problem("返回的链接不符合下载要求，请改用 Base64。", 502)
            try:
                async with (
                    aiohttp.ClientSession(
                        connector=aiohttp.TCPConnector(
                            limit=1, socket_factory=_public_socket
                        ),
                        timeout=aiohttp.ClientTimeout(total=25),
                        cookie_jar=aiohttp.DummyCookieJar(),
                    ) as client,
                    client.get(link, allow_redirects=False) as resp,
                ):
                    result.append(await bounded(resp, media.LIMIT))
            except (Problem, aiohttp.ClientError, OSError, ValueError):
                raise Problem(
                    "服务已返回图片地址，下载失败。请查看服务端记录。", 502
                ) from None
        return result

    async def draw(
        self, job: Row, d: media.Drawing, umo: str, *, endpoint: str = ""
    ) -> Row:
        """Validate source revisions before billing and again before retaining any output."""
        w, epoch, task = job["world_id"], job["epoch"], job["id"]
        request = unpack(job["payload"])
        cover = bool(request.get("slot") or request.get("cover"))
        if cover and not endpoint:
            endpoint = await self.db.read(
                lambda c: media.space_settings(c, w)[0]["adapter"]
            )

        def effective(c: DB):
            if d.contact:
                ctx = access(c, w, d.contact, clock())
                if endpoint and endpoint != ctx.contact["adapter"]:
                    raise Problem("所选会话不属于绘图平台。")
                return ctx.config
            if cover:
                scope, publisher = media.space_settings(c, w)
                if scope["adapter"] != endpoint or (
                    request.get("publisher_key")
                    and request["publisher_key"] != publisher.creative.space_account
                ):
                    raise Conflict("空间配图的发布账号已变更。")
                return publisher
            return settings(c, w, adapter=endpoint)[1]

        async with self._lock:
            async with self._settings:
                (rev, cfg), world = await self.db.read(
                    lambda c: (config(c, w), effective(c))
                )
                key = await self.files.run(_key, self._secret(w), cfg.base)
            if not key or not cfg.base or not cfg.model:
                raise Problem("未配置独立绘图地址、模型或密钥。")
            if rev != d.revision:
                raise Conflict("绘图服务配置已变更。")
            attempts = cfg.attempts or self.providers.policy(world, "images").attempts
            origin = (
                "requested"
                if request.get("request")
                else "automatic"
                if request.get("auto")
                else "manual"
            )
            info = await self.db.read(
                lambda c: media.scene(
                    c,
                    w,
                    d,
                    clock(),
                    origin=origin,
                    timed=bool(request.get("slot")),
                    adapter=endpoint,
                )
            )
            if (
                request.get("drawing_sources")
                and digest(info) != request["drawing_sources"]
            ):
                raise Conflict("绘图来源或授权已经变化，请重新提交。")
            ref_count = len(info["references"]) - int(bool(d.mask))

            def current(c: DB):
                binding(c, w, epoch)
                need(
                    c,
                    "SELECT 1 FROM background_task WHERE world_id=? AND id=? AND epoch=? AND kind='images' AND state='running'",
                    (w, task, epoch),
                )
                current_cfg = effective(c)
                policy = current_cfg.creative
                if request.get("slot"):
                    from ..services.space import require_slot

                    require_slot(c, w, request["slot"], clock())
                    if not policy.space_image or not policy.space_image_probability:
                        raise Conflict("空间配图已关闭。")
                elif cover:
                    event = one(
                        c,
                        "SELECT * FROM life_event WHERE world_id=? AND id=?",
                        (w, d.event),
                    )
                    if not media.space_cover_allowed(c, w, event, cfg=current_cfg):
                        raise Conflict("空间配图已关闭。")
                elif (request.get("auto") and not policy.auto_draw) or (
                    request.get("request") and not policy.requested_draw
                ):
                    raise Conflict("绘图能力已关闭。")
                if config(c, w)[0] != rev or info != media.scene(
                    c,
                    w,
                    d,
                    clock(),
                    origin=origin,
                    timed=bool(request.get("slot")),
                    adapter=endpoint,
                ):
                    raise Conflict("绘图来源或授权已经变化。")

            brief = {k: info[k] for k in ("fixed", "scene", "framing", "exclusions")}
            if d.brief:

                def check_brief(result: Row) -> None:
                    locked = {normalize(item) for item in info["locked"]}
                    if any(normalize(item) in locked for item in result["avoid"]):
                        raise Problem("绘图描述与锁定特征冲突。", 422)

                proposal = await self.providers.run(
                    w,
                    "image_brief",
                    brief,
                    epoch=epoch,
                    umo=umo,
                    trace=task,
                    contact=d.contact,
                    endpoint=endpoint,
                    check=current,
                    validate_output=check_brief,
                )
                prompt = proposal["prompt"]
                for locked in info["locked"]:
                    if locked not in prompt:
                        prompt += "\n" + locked
                exclusions = dict.fromkeys([*info["exclusions"], *proposal["avoid"]])
                if exclusions:
                    prompt += "\n避免 " + "、".join(exclusions)
            else:
                prompt = "\n".join(
                    [
                        *info["fixed"],
                        d.scene,
                        info["framing"],
                        *["避免 " + x for x in info["exclusions"]],
                    ]
                )
            if not prompt.strip():
                raise Problem("没有可用的画面描述。")

            def read_references() -> list[bytes]:
                refs = []
                for ref in info["references"]:
                    path = media.image_path(self.db.root, ref["hash"])
                    try:
                        with path.open("rb") as file:
                            content = file.read(media.PNG_LIMIT + 1)
                    except OSError:
                        raise Problem("参考图文件不可用。", 404) from None
                    if (
                        len(content) > media.PNG_LIMIT
                        or hashlib.sha256(content).hexdigest() != ref["hash"]
                    ):
                        raise Problem("参考图文件已变更，请重新选择。", 409)
                    refs.append(content)
                return refs

            refs = await self.files.run(read_references) if info["references"] else []
            call = usage.Call(
                w,
                "images",
                "images",
                cfg.model,
                clock(),
                estimate(prompt),
                contact=d.contact,
                endpoint=endpoint,
                trace=task,
            )

            def before(c: DB):
                current(c)
                if (
                    cfg.attempts is None
                    and self.providers.policy(effective(c), "images").attempts != attempts
                ):
                    raise Conflict("绘图尝试次数已变更。")
                c.execute(
                    "UPDATE background_task SET reason='requested' WHERE id=?", (task,)
                )

            def measure(result):
                return replace(usage.normalize_usage(result[0]), units=result[0]["count"])

            async def generate(model: str) -> list[bytes | str]:
                selected = cfg.model_copy(update={"model": model})
                uncertain = False

                async def submit():
                    nonlocal uncertain
                    uncertain = True
                    try:
                        return await self._request(
                            selected, key, prompt, refs, bool(d.mask)
                        )
                    except clean_output.ModelFailure:
                        uncertain = False
                        raise

                try:
                    _, items = await self.providers.metered(
                        replace(call, model=model),
                        submit,
                        measure,
                        deadline=cfg.timeout + 40,
                        before=before,
                    )
                except clean_output.ModelFailure:
                    # A timeout or stream loss after POST may hide a completed job.
                    if uncertain:
                        raise Problem("绘图结果未确认，请先查看服务端记录。", 502) from None
                    await self.db.write(
                        lambda c: c.execute(
                            """UPDATE background_task SET reason='' WHERE world_id=? AND id=?
                        AND state='running' AND reason='requested'""",
                            (w, task),
                        )
                    )
                    raise
                return items

            report: Row = {}
            items = await execute(
                "images", attempts, cfg.model, cfg.fallback, generate, report=report
            )
            refs.clear()
            await self.db.read(current)
            raw = await self._download(items)
            async with self.files.assets:
                files = []
                try:
                    for image in raw:
                        files.append(
                            await self.files.run(media.store_image, self.db.root, image)
                        )

                    def archive(c: DB):
                        current(c)
                        automatic = bool(request.get("auto"))
                        event = (
                            one(
                                c,
                                "SELECT * FROM life_event WHERE world_id=? AND id=?",
                                (w, d.event),
                            )
                            if d.event
                            else None
                        )
                        proactive_art = bool(
                            automatic
                            and not d.contact
                            and d.event
                            and not info["restricted"]
                            and autonomous_art_allowed(c, w, event)
                        )
                        publishable = (
                            automatic
                            and not info["restricted"]
                            and (
                                request.get("slot")
                                or (
                                    d.event
                                    and (
                                        proactive_art
                                        or (
                                            cover and media.space_cover_allowed(c, w, event)
                                        )
                                    )
                                )
                            )
                        )
                        if publishable:
                            try:
                                media.allowed(c, w, "publish", adapter=endpoint)
                            except Problem:
                                publishable = False
                        role_work = bool(automatic and d.event and not d.contact)
                        item = media.Asset(
                            title=d.title,
                            description=proposal["prompt"][:500]
                            if d.brief
                            and request.get("cover")
                            and publishable
                            and not media.SENSITIVE.search(proposal["prompt"])
                            else "",
                            event=d.event,
                            contact=d.contact,
                            visibility="public"
                            if publishable
                            else "contact"
                            if d.contact
                            else "character"
                            if role_work
                            else "private",
                        )
                        return {
                            "ids": [
                                media.save_asset(
                                    c,
                                    w,
                                    item,
                                    clock(),
                                    adapter=endpoint,
                                    file=f,
                                    source="edit" if ref_count else "generate",
                                    scene={
                                        **brief,
                                        "restricted": info["restricted"],
                                        "role_work": role_work,
                                        "proactive_art": proactive_art,
                                        "model": report["provider"],
                                        "reference_count": ref_count,
                                    },
                                )
                                for f in files
                            ]
                        }

                    return await self.db.write(archive)
                except BaseException:
                    if files:
                        await self.db.write(
                            lambda c: c.executemany(
                                "INSERT OR IGNORE INTO pending_file VALUES(?)",
                                [(f["hash"],) for f in files],
                            )
                        )
                    raise
