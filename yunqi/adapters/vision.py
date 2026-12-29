"""Short-lived, purpose-specific image enhancement. Never persist incoming image bytes."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import re
from collections import OrderedDict
from pathlib import Path
from typing import Any
from urllib.request import url2pathname

import aiohttp
from astrbot.api.message_components import Image, Reply
from astrbot.core.utils.astrbot_path import get_astrbot_temp_path
from yarl import URL

from ..domain.core import Problem, Row, Scope, clock, digest
from ..services.media import LIMIT, verify
from .images import Files, _public_socket, bounded

ASK = re.compile(
    r"识别|看图|图[中里上]|这张|图片|表情包|字迹|小字|写的什么|对比|细节|看清|ocr|认得出",
    re.I,
)
DETAIL = re.compile(r"表情包|字迹|小字|写的什么|对比|细节|看清|ocr|逐字", re.I)


def _normalize(src: bytes | str) -> tuple[str, str]:
    if isinstance(src, str):
        if src.startswith(("base64://", "data:image/")):
            if len(src) > LIMIT * 1.5:
                raise Problem("图像超过大小限制。")
            raw = base64.b64decode(
                src[9:] if src.startswith("base64://") else src.partition(",")[2],
                validate=True,
            )
        else:
            p = Path(url2pathname(src[7:]) if src.startswith("file://") else src).resolve()
            if not p.is_relative_to(Path(get_astrbot_temp_path()).resolve()):
                raise Problem("只接受当前消息提供的图片。")
            with p.open("rb") as f:
                raw = f.read(LIMIT + 1)
    else:
        raw = src
    im = verify(raw)
    im.thumbnail((2048, 2048))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return hashlib.sha256(
        buf.getbuffer()
    ).hexdigest(), "data:image/png;base64," + base64.b64encode(buf.getbuffer()).decode()


class Vision:
    """Use a separate host VLM only for explicit detail requests or a text-only main model."""

    def __init__(self, providers: Any, files: Files):
        self.providers = providers
        self.files = files
        self.cache: OrderedDict[str, tuple[int, Row, str]] = OrderedDict()
        self._gate = asyncio.Semaphore(2)
        self._pending: dict[str, asyncio.Future[Row | None]] = {}
        self._revision = 0

    def clear(self) -> None:
        """Exclude all in-flight descriptions from the new policy generation."""
        self._revision += 1
        self.cache.clear()

    async def describe(
        self, event: Any, req: Any, s: Scope, text: str, ctx: Any, main: Row
    ) -> Row | None:
        """Limit image ownership to the current sender and an explicitly referenced bot image."""
        if (
            not ASK.search(text)
            or not ctx.allows("vision")
            or "vision" not in ctx.config.features
        ):
            return None
        if any(
            "<image_caption>" in str(getattr(p, "text", ""))
            for p in (req.extra_user_content_parts or [])
        ):
            return None
        if not DETAIL.search(text) and main.get("vision") and req.image_urls:
            return None
        parts = event.get_messages()
        images = [p for p in parts if isinstance(p, Image)]
        if re.search("引用|那张|上面|对比|回复", text) or not images:
            for p in parts:
                if isinstance(p, Reply) and str(p.sender_id) in (
                    str(event.get_sender_id()),
                    str(event.get_self_id()),
                ):
                    images.extend(r for r in (p.chain or []) if isinstance(r, Image))
        if not images:
            return None
        stamp = self._revision
        spec = await self.providers.select(ctx.config, "vision", s.umo)
        if stamp != self._revision:
            return None
        async with asyncio.timeout(18), self._gate:
            refs = {}
            for img in images[:3]:
                if stamp != self._revision:
                    return None
                src = img.url or img.file or img.path
                if not src:
                    continue
                if src.startswith("https://"):
                    link = URL(src)
                    if link.user is not None or not link.host:
                        continue
                    async with (
                        aiohttp.ClientSession(
                            connector=aiohttp.TCPConnector(socket_factory=_public_socket),
                            timeout=aiohttp.ClientTimeout(total=5),
                        ) as client,
                        client.get(link, allow_redirects=False) as resp,
                    ):
                        src = await bounded(resp, LIMIT)
                sha, data = await self.files.run(_normalize, src)
                refs[sha] = data
            if not refs:
                return None
            purpose = (
                "仅识别可见文字与版面，模糊处保留不确定"
                if re.search("ocr|字|识别", text, re.I)
                else "仅描述表情与可能语境，不推断身份"
                if "表情" in text
                else "描述和比较画面细节，指出不确定性"
            )

            def cache_key(model: Row) -> str:
                return digest(
                    s.world,
                    s.epoch,
                    s.policy,
                    s.audience,
                    s.subject,
                    list(refs),
                    model["id"],
                    model.get("model"),
                    purpose,
                    stamp,
                )

            key = cache_key(spec)
            if stamp != self._revision:
                return None
            old = self.cache.get(key)
            if old and old[0] > clock():
                # A successful alternative belongs to this request route. It
                # stays reusable only while the same alternative is still live.
                _, cached, used = old
                valid = used == key
                if not valid:
                    fallback = self.providers.policy(ctx.config, "vision").fallback
                    valid = any(
                        item["id"] == fallback
                        and item["vision"]
                        and cache_key(item) == used
                        for item in self.providers.catalog()
                    )
                if valid:
                    self.cache.move_to_end(key)
                    return cached
            if active := self._pending.get(key):
                result = await asyncio.shield(active)
                return result if stamp == self._revision else None
            shared = asyncio.get_running_loop().create_future()
            self._pending[key] = shared
            report = {}
            try:
                result = await self.providers.run(
                    s.world,
                    "vision",
                    {
                        "task": purpose,
                        "media_refs": [f"image{i + 1}" for i in range(len(refs))],
                    },
                    images=list(refs.values()),
                    contact=s.subject,
                    umo=s.umo,
                    epoch=s.epoch,
                    policy=s.policy,
                    deadline=14,
                    report=report,
                )
                if stamp != self._revision:
                    return None
                used = cache_key(report.get("selection", spec))
                self.cache[key] = (clock() + 300, result, used)
                self.cache.move_to_end(key)
                while len(self.cache) > 64:
                    self.cache.popitem(last=False)
                shared.set_result(result)
                return result
            finally:
                self._pending.pop(key, None)
                if not shared.done():
                    shared.set_result(None)
