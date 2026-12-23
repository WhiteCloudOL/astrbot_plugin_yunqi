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


def _text(v: Any, n: int = 2000) -> str:
    return v.strip()[:n] if isinstance(v, str) else ""


def _number(v: Any) -> int:
    return v if type(v) is int and 0 <= v < 10**13 else 0


def _items(v: Any, limit: int) -> list[Row]:
    return [a for a in v[:limit] if isinstance(a, dict)] if isinstance(v, list) else []


async def timeline(
    client: Any, account: str, scope: str, qq: str = "", page: int = 1
) -> Row:
    """Read one bounded page, discarding feed HTML and unsupported applications."""
    friends = scope == "friends"
    owner = qq if scope == "qq" else account
    if not re.fullmatch(r"[1-9][0-9]{4,11}", owner):
        raise Problem("请输入有效的 QQ 号。")
    if friends:
        raw = await client.call_action(
            "get_qzone_feeds", self_id=account, page_num=page, count=10
        )
    else:
        raw = await client.call_action(
            "get_qzone_msg_list",
            self_id=account,
            pos=(page - 1) * 10,
            num=10,
            **({"target_uin": int(owner)} if scope == "qq" else {}),
        )
    key = "feeds" if friends else "msglist"
    if not isinstance(raw, dict) or not isinstance(raw.get(key), list):
        raise Problem("未能读取动态，请检查 SnowLuma 接口及访问权限。")
    posts = []
    for r in _items(raw[key], 10):
        tid = _text(r.get("tid"))
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", tid):
            continue
        if friends:
            owner = str(_number(r.get("uin")))
            if r.get("appid") != 311 or owner in ("0", account):
                continue
        images = (
            [
                u
                for u in (r.get("images") or [])[:9]
                if isinstance(u, str)
                and len(u) < 2048
                and re.fullmatch(
                    r"https://[a-zA-Z0-9.-]+\.(?:qpic\.cn|qlogo\.cn|qq\.com|gtimg\.cn)/[^\s]+",
                    u,
                )
            ]
            if isinstance(r.get("images"), list)
            else []
        )
        count = r.get("comment_count" if friends else "comment_num")
        posts.append(
            {
                "owner": owner,
                "tid": tid,
                "name": _text(r.get("nickname"), 80)
                or ("我" if owner == account else owner),
                "time": _number(r.get("time")),
                "text": _text(r.get("content")),
                "comments": _number(count) if type(count) is int else None,
                "private": bool(r.get("is_private")),
                "images": images,
            }
        )
    return {
        "items": posts,
        "more": bool(raw.get("has_more"))
        if friends
        else _number(raw.get("total")) > page * 10,
    }


def _comment(row: Row) -> Row:
    return {
        "id": _text(row.get("comment_id"), 128),
        "author": str(_number(row.get("uin"))),
        "name": _text(row.get("name"), 80),
        "time": _number(row.get("time")),
        "text": _text(row.get("content"), 800),
    }


async def detail(client: Any, account: str, owner: str, tid: str, page: int = 1) -> Row:
    """Preserve parent identifiers for replies, including the valid identifier '0'."""
    raw = await client.call_action(
        "get_qzone_msg_detail",
        self_id=account,
        target_uin=int(owner),
        tid=tid,
        pos=(page - 1) * 20,
        num=20,
    )
    if (
        not isinstance(raw, dict)
        or raw.get("tid") != tid
        or not isinstance(raw.get("comments"), list)
    ):
        raise Problem("未能读取这条动态的评论。")
    comments = []
    for row in _items(raw["comments"], 20):
        parent = _comment(row)
        parent["replies"] = [
            _comment(r)
            for r in _items(row.get("replies"), 20)
            if r.get("parent_comment_id") == parent["id"]
            and str(r.get("parent_comment_uin")) == parent["author"]
        ]
        comments.append(parent)
    return {
        "text": _text(raw.get("content")),
        "items": comments,
        "more": len(comments) == 20 and _number(raw.get("comment_num")) > page * 20,
    }


async def comment(
    client: Any,
    account: str,
    post: Row,
    text: str,
    parent: Row | None = None,
    reply: Row | None = None,
) -> bool:
    """Submit plain text once to the exact thread selected by the reader."""
    params = {
        "self_id": account,
        "tid": post["tid"],
        "target_uin": int(post["owner"]),
        "content": text,
    }
    if parent:
        params.update(comment_id=parent["id"], comment_uin=int(parent["author"]))
        if reply:
            params.update(reply_uin=int(reply["author"]), reply_name=reply["name"])
    res = await client.call_action("comment_qzone", **params)
    return isinstance(res, dict) and bool(_text(res.get("comment_id")))
