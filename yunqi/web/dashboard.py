"""AstrBot bridge transport. Verify host identity on every read, write and byte stream."""

from __future__ import annotations

import asyncio
import hmac
import re
import sqlite3
import zipfile
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial, wraps
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.web import error_response, file_response, json_response, request
from pydantic import ValidationError

from .. import PLUGIN
from ..domain.core import Conflict, Problem, Row, clock, uid
from ..domain.policy import settings
from ..services import bindings, media, usage
from ..storage import portable
from ..storage.database import DB, audit, need
from . import control
from . import forms as f

HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
JSON_LIMIT = 1024 * 1024


def authenticated(handler):
    """Guard the full transport, including download and upload handlers."""

    @wraps(handler)
    async def run(self, *args, **kwargs):
        try:
            expected = self.owner.context.get_config().get("dashboard", {}).get("username")
            user = request.username
            if (
                request.plugin_name != PLUGIN
                or not isinstance(user, str)
                or not user
                or not isinstance(expected, str)
                or not expected
                or not hmac.compare_digest(expected.encode(), user.encode())
            ):
                raise Problem("请使用 AstrBot 管理员账号重新登录。", 403)
            if not self.owner.runtime.running:
                raise Problem("正在维护数据，请稍后刷新。", 503)
            async with self._gate:
                return await handler(self, *args, **kwargs)
        except Problem as exc:
            return error_response(exc.message, status_code=exc.code, headers=HEADERS)
        except ValidationError as exc:
            error = exc.errors(include_input=False, include_context=False)[0]
            fields = ".".join(
                str(k)
                for k in error.get("loc", ())
                if isinstance(k, int) or re.fullmatch("[a-z_]+", str(k))
            )
            return error_response(
                "请补全必填项并检查输入格式" + (f"（{fields[:64]}）" if fields else "。"),
                status_code=422,
                headers=HEADERS,
            )
        except sqlite3.IntegrityError:
            return error_response(
                "记录重复或所属角色已变更，请刷新后重试。",
                status_code=409,
                headers=HEADERS,
            )
        except FileNotFoundError:
            return error_response(
                "文件已过期或缺失，请重新选择。", status_code=404, headers=HEADERS
            )
        except (ValueError, KeyError, TypeError, OverflowError, zipfile.BadZipFile):
            return error_response(
                "数据格式不正确，请检查所选文件或输入内容。",
                status_code=400,
                headers=HEADERS,
            )
        except Exception as exc:
            logger.warning("Yunqi bridge operation failed (%s)", type(exc).__name__)
            return error_response(
                "暂时无法完成操作，请刷新页面。", status_code=500, headers=HEADERS
            )

    return run


class Dashboard:
    """Serve native plugin views exclusively on the host API, with no separate socket."""

    def __init__(self, owner: Any):
        self.owner = owner
        self._gate = asyncio.Semaphore(8)
        self._files = asyncio.Semaphore(2)
        self._pending: OrderedDict[str, tuple[str, str, int, int, str, str]] = OrderedDict()
        self.routes = [
            ("media/<world>/<epoch>", self.upload, "POST"),
            ("package/upload", self.upload_package, "POST"),
            ("file", self.download, "GET"),
            ("<operation>", self.handle, "POST"),
        ]

    def register(self) -> None:
        """Attach exactly one group of routes to this Star instance."""
        for route, handler, method in self.routes:
            self.owner.context.register_web_api(
                f"/{PLUGIN}/{route}", handler, [method], "Manage Yunqi"
            )

    def unregister(self) -> None:
        """Do not delete a replacement instance's routes during overlapping reloads."""
        registered = self.owner.context.registered_web_apis
        ours = {(f"/{PLUGIN}/{route}", handler) for route, handler, _ in self.routes}
        registered[:] = [r for r in registered if (r[0], r[1]) not in ours]
        self._pending.clear()

    @authenticated
    async def handle(self, operation: str) -> Any:
        """Validate a bounded JSON object before service dispatch."""
        if operation not in f.SCHEMAS:
            raise Problem("找不到该功能。", 404)
        if (request.content_type or "").split(";")[0].strip().lower() != "application/json":
            raise Problem("请使用 JSON 请求。", 415)
        if int(request.headers.get("content-length", "0")) > JSON_LIMIT:
            raise Problem("请求超过 1 MB。", 413)
        raw = await request.body()
        if len(raw) > JSON_LIMIT:
            raise Problem("请求超过 1 MB。", 413)
        rt = self.owner.runtime
        env = await rt.files.run(f.Envelope.model_validate_json, raw)
        if operation in ("directory", "own_avatar"):
            item = f.Id.model_validate(env.params)
            try:
                if operation == "own_avatar":
                    result = await rt.directory.own_avatar(item.id)
                else:
                    result = await rt.directory.read(env.world, env.epoch, item.id)
            except (TimeoutError, Problem):
                # Return the existing local label when metadata is unavailable or denied.
                result = {}
        elif operation == "check_sessions":
            from . import discovery

            f.SCHEMAS[operation].model_validate(env.params)
            async with self._files:
                result = await discovery.recheck(rt)
        elif operation == "export":
            async with self._files:
                result = await self._export(env)
        elif operation == "import":
            async with self._files, rt.files.assets:
                result = await self._import(env)
        else:
            result = await control.call(rt, operation, env)
        if self.owner.runtime is not rt and operation != "restore":
            raise Conflict("数据已恢复，请刷新页面。")
        return json_response(result, headers=HEADERS)

    async def _body(self, limit: int) -> bytes:
        if int(request.headers.get("content-length", "0")) > limit + 1024 * 128:
            raise Problem("上传文件过大。", 413)
        files = (await request.files()).getlist("file")
        if len(files) != 1:
            raise Problem("请选择一个文件。")
        raw = await files[0].read(limit + 1)
        if not raw or len(raw) > limit:
            raise Problem("文件无内容或超过大小限制。", 413)
        return raw

    @asynccontextmanager
    async def _staging(self, rt: Any) -> AsyncIterator[set[str]]:
        # Workers add addresses as each file is replaced, even on partial failures.
        staged: set[str] = set()
        try:
            yield staged
        except BaseException:
            if staged:
                # Retirement checks for live references across all worlds first.
                await rt.files.settle(
                    rt.db.write(
                        lambda c: c.executemany(
                            "INSERT OR IGNORE INTO pending_file VALUES(?)",
                            [(key,) for key in staged],
                        )
                    )
                )
            raise

    async def _discard(self, rt: Any, path: Path) -> None:
        try:
            await rt.files.run(lambda: path.unlink(missing_ok=True))
        except OSError:
            # The exchange-directory sweep will retry after the handle expires.
            logger.warning("Yunqi could not remove a temporary transfer archive")

    @authenticated
    async def upload(self, world: str, epoch: str) -> Any:
        """Accept an uploaded image into a private staging asset, never public by default."""
        async with self._files:
            rt = self.owner.runtime
            await rt.db.read(lambda c: bindings.binding(c, world, int(epoch)))
            raw = await self._body(media.LIMIT)
            async with rt.files.assets, self._staging(rt) as staged:
                info = await rt.files.run(
                    lambda: media.store_image(rt.root, raw, staged=staged)
                )

                def write(c: DB):
                    bindings.binding(c, world, int(epoch))
                    return media.save_asset(
                        c, world, media.Asset(title="新作品"), clock(), file=info
                    )

                return json_response({"id": await rt.db.write(write)}, headers=HEADERS)

    def _ticket(
        self, kind: str, world: str, epoch: int, token: str, stamp: str = ""
    ) -> Path | None:
        self._pending[token] = (
            self.owner.runtime.activation,
            world,
            epoch,
            clock() + 900,
            kind,
            stamp,
        )
        if len(self._pending) > 24:
            old, _ = self._pending.popitem(last=False)
            return self.owner.runtime.root / "exchange" / (old + ".zip")
        return None

    @authenticated
    async def upload_package(self) -> Any:
        """Stage an archive without extracting it or writing to the current world."""
        async with self._files:
            rt = self.owner.runtime
            raw = await self._body(portable.MAX_BYTES)
            token = uid()
            path = (await rt.files.run(portable.files, rt.root)) / (token + ".zip")
            try:
                await rt.files.run(path.write_bytes, raw)
                if self.owner.runtime is not rt:
                    raise Conflict("数据已恢复，请刷新页面。")
                evicted = self._ticket("incoming", "", 0, token)
                if evicted is not None:
                    await self._discard(rt, evicted)
            except BaseException:
                self._pending.pop(token, None)
                await self._discard(rt, path)
                raise
            return json_response({"token": token}, headers=HEADERS)

    async def _import(self, env: f.Envelope) -> Row:
        rt = self.owner.runtime
        p = f.Import.model_validate(env.params)

        def require_ticket() -> None:
            ticket = self._pending.get(p.token)
            if (
                not ticket
                or self.owner.runtime is not rt
                or ticket[0] != rt.activation
                or ticket[3] < clock()
                or ticket[4] != "incoming"
            ):
                raise Problem("上传文件已过期，请重新选择。", 404)

        require_ticket()
        await rt.identity.refresh(True)
        t = rt.identity.choice(p.target)
        content = await rt.files.run(
            lambda: portable.read(rt.root, p.token, retain_images=bool(p.stamp))
        )
        await rt.identity.require_selected(t, p.group)
        preview = await rt.db.read(
            lambda c: portable.check_target(c, content, t, p.group, p.stamp)
        )
        if not p.stamp:
            return preview

        def apply(c: DB):
            return portable.apply(c, content, t, p.group, p.stamp, rt.prompts, clock())

        async def commit(staged: set[str]) -> Row:
            result = await rt.db.write(apply)
            staged.clear()
            self._pending.pop(p.token, None)
            await self._discard(rt, rt.root / "exchange" / (p.token + ".zip"))
            await rt.invalidate()
            return result

        require_ticket()
        async with self._staging(rt) as staged:
            images = content.pop("images")
            if images:
                install = partial(
                    media.store_image, rt.root, archived_png=True, staged=staged
                )
                # Yield between decodes so a disconnect stops after the current PNG.
                while images:
                    key, raw = images.popitem()
                    content["files"][key] = await rt.files.run(install, raw)
                await rt.identity.require_selected(t, p.group)
                require_ticket()
            return await rt.files.settle(commit(staged))

    async def _export(self, env: f.Envelope) -> Row:
        rt = self.owner.runtime
        p = f.Export.model_validate(env.params)
        w, epoch = env.world, env.epoch
        if not p.confirm:
            raise Problem("请确认导出的范围。")

        def read(c: DB):
            bindings.binding(c, w, epoch)
            if settings(c, w)[0]["revision"] != p.revision:
                raise Conflict()
            if p.kind == "portable":
                return portable.snapshot(c, w, epoch, p.revision)
            if p.kind == "moment":
                moment = need(
                    c,
                    "SELECT id,body,asset_id,event_id,visibility,target FROM draft WHERE world_id=? AND id=? AND revision=? AND removed_at IS NULL",
                    (w, p.id, p.item_revision),
                )
                if moment["visibility"] == "private":
                    raise Problem("请先选择公开或好友可见范围。")
                ids = media.moment_assets(c, w, moment)
                info = media.public_source(
                    c,
                    w,
                    moment["event_id"],
                    moment["asset_id"],
                    clock(),
                    extra_assets=ids[1:],
                    qzone=moment["target"] == "qzone",
                )
                return {
                    "body": moment["body"],
                    "hashes": [file["hash"] for file in info["files"]],
                }
            if p.kind == "usage" and p.report:
                scope = p.report
                result = usage.report(
                    c, w, scope.start, scope.end, scope.filters.model_dump(), limit=5000
                )
                if result["next"]:
                    raise Problem("本次超过 5000 条，请缩短时间范围后分批导出。")
                for item in result["items"]:
                    item.pop("trace", None)
                return result
            if p.kind == "diagnostics":
                return {}
            raise Problem("需要有效导出范围。")

        info, stamp = await rt.db.read(lambda c: (read(c), portable.version(c, w)))
        if p.kind == "diagnostics":
            info = await control.diagnostics(rt)
            info.pop("backups", None)
        token = uid()
        raw = await rt.files.run(portable.downloads, rt.root, p.kind, info)
        path = (await rt.files.run(portable.files, rt.root)) / (token + ".zip")

        def commit(c: DB):
            bindings.binding(c, w, epoch)
            if p.kind == "portable":
                portable.pause_source(c, w, epoch, stamp)
            elif stamp != portable.version(c, w):
                raise Conflict("资料已更新，请重新导出。")
            audit(c, w, "admin", "export." + p.kind)
            return portable.version(c, w)

        async def finalize() -> None:
            final = await rt.db.write(commit)
            evicted = self._ticket(p.kind, w, epoch, token, final)
            if evicted is not None:
                await self._discard(rt, evicted)
            if p.kind == "portable":
                await rt.memory.revoke(w)
                await rt.invalidate(w)

        try:
            await rt.files.run(path.write_bytes, raw)
            del raw
            if p.kind == "portable":
                await rt.files.run(portable.read, rt.root, token)
            if self.owner.runtime is not rt:
                raise Conflict("数据已恢复，请刷新页面。")
            await rt.files.settle(finalize())
        except BaseException:
            if token not in self._pending:
                await self._discard(rt, path)
            raise
        return {"token": token, "name": "yunqi-" + p.kind + ".zip"}

    @authenticated
    async def download(self) -> Any:
        """Use a fresh scope check for original images and short-lived generated archives."""
        rt = self.owner.runtime
        token = request.query.get("token", "")
        if token:
            ticket = self._pending.get(token)
            if (
                not ticket
                or ticket[0] != rt.activation
                or ticket[3] < clock()
                or ticket[4] == "incoming"
            ):
                raise Problem("导出已过期，请重新生成。", 404)

            def validate(c: DB):
                bindings.binding(c, ticket[1], ticket[2], editable=ticket[4] != "portable")
                if portable.version(c, ticket[1]) != ticket[5]:
                    raise Conflict("资料或授权有更新，请重新导出。")

            path = (await rt.files.run(portable.files, rt.root)) / (token + ".zip")
            await rt.db.read(validate)
            if path.is_symlink() or not path.is_file():
                raise Problem("文件不存在，请重新导出。", 404)
            return file_response(
                path,
                filename="yunqi-" + ticket[4] + ".zip",
                content_type="application/zip",
                headers=HEADERS,
            )
        w = request.query.get("world", "")
        epoch = int(request.query.get("epoch", "0"))
        ident = request.query.get("id", "")
        revision = int(request.query.get("revision", "0"))

        def lookup(c: DB):
            bindings.binding(c, w, epoch)
            r = media.asset(c, w, ident, clock())
            if r["revision"] != revision or r["contact_id"]:
                raise Problem("仅允许导出当前版本且不含个人资料的素材。", 403)
            audit(c, w, "admin", "asset.download", ident)
            return media.image_path(rt.root, r["hash"])

        path = await rt.db.write(lookup)
        return file_response(
            path, filename="yunqi-work.png", content_type="image/png", headers=HEADERS
        )
