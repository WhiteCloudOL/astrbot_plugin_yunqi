"""SnowLuma's documented OneBot extension for a single image-and-text post."""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from typing import Any

from ..domain.core import Problem, Row
from ..services.media import QZONE_LIMIT, image_path
from .directory import profile_name

RIGHTS = {"public": 1, "friends": 4, "private": 64}
_VERSION = re.compile(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:-node)?")


async def identify(client: Any, account: str) -> tuple[str, str] | None:
    """Check public implementation metadata and the explicitly routed login.

    Args:
        client: The verified AstrBot aiocqhttp client.
        account: Bot account observed on this role's actual route.

    Returns:
        The supported SnowLuma version and verified nickname, or None.
    """
    if not account.isascii() or not account.isdigit() or not int(account):
        return None
    # CQHttp resolves arbitrary action attributes, so hasattr is not capability evidence.
    info = await client.call_action("get_version_info", self_id=account)
    if (
        not isinstance(info, dict)
        or info.get("app_name") != "SnowLuma"
        or info.get("protocol_version") != "v11"
    ):
        return None
    match = _VERSION.fullmatch(str(info.get("app_version", "")))
    if not match or match[1] != "2" or tuple(map(int, match.groups())) < (2, 4, 2):
        return None
    current = await client.call_action("get_login_info", self_id=account)
    if not isinstance(current, dict) or str(current.get("user_id", "")) != account:
        return None
    return match[0], profile_name(current.get("nickname"), account)


def encode_images(root: Path, hashes: list[str]) -> list[str]:
    """Read normalized works off-loop and validate their reviewed content addresses.

    Args:
        root: Plugin data root.
        hashes: The approved, ordered content addresses.

    Returns:
        A bounded list of OneBot image sources. No host paths leave the plugin.

    Raises:
        Problem: A work is missing, too large, or no longer matches its content address.
    """
    if len(hashes) > 9:
        raise Problem("每篇 QQ 空间动态最多选择 9 张配图。")
    directory = root.resolve() / "assets"
    remaining = QZONE_LIMIT
    encoded = []
    for key in hashes:
        path = image_path(root, key)
        if (
            path.is_symlink()
            or path.resolve().parent != directory
            or not path.is_file()
            or path.stat().st_size > remaining
        ):
            raise Problem("配图不可用或总大小超过 12 MiB。")
        with path.open("rb") as stream:
            raw = stream.read(remaining + 1)
        if (
            len(raw) > remaining
            or not raw.startswith(b"\x89PNG\r\n\x1a\n")
            or hashlib.sha256(raw).hexdigest() != key
        ):
            raise Problem("配图内容已变化，请重新选择。")
        remaining -= len(raw)
        encoded.append("base64://" + base64.b64encode(raw).decode("ascii"))
    return encoded


async def publish(client: Any, account: str, draft: Row, images: list[str]) -> str:
    """Make one submission; never retry without pictures after a partial upload.

    Args:
        client: The same implementation and login verified immediately before submission.
        account: Explicit reverse-WebSocket route, never inferred from event context.
        draft: A sealed and revalidated post.
        images: All approved works encoded by the bounded image reader.

    Returns:
        A safe post identifier. An empty string means the outcome is uncertain.
    """
    params = {
        "self_id": account,
        "content": draft["body"],
        "ugc_right": RIGHTS[draft["visibility"]],
    }
    if images:
        params["images"] = images
    result = await client.call_action("send_qzone_msg", **params)
    # aiocqhttp unwraps OneBot's data field and raises on failed responses.
    if not isinstance(result, dict) or type(result.get("time")) is not int:
        return ""
    tid = result.get("tid")
    return (
        tid if isinstance(tid, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", tid) else ""
    )
