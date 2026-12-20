"""Authenticated preview and confirmation of one local relationship import."""

from __future__ import annotations

import asyncio
from typing import Any

from ..domain.core import Conflict, Problem, Row
from ..services import profile_import as profiles


async def call(rt: Any, w: str, epoch: int, p: profiles.Request) -> Row:
    """Resolve the exact active private endpoint before consulting the source.

    Args:
        rt: Current plugin runtime behind the authenticated dashboard.
        w: Selected local role.
        epoch: Active binding version from the caller.
        p: Scoped contact or a confirmed field selection.

    Returns:
        Field descriptions for a preview, or a count of successfully copied fields.

    Raises:
        Conflict: The host, local endpoint, permission or source changed.
    """

    async def inspect() -> profiles.Offer:
        owner = await rt.db.read(lambda c: profiles.recipient(c, w, epoch, p.contact))
        target = owner.target
        try:
            async with asyncio.timeout(5):
                selected = await rt.identity.selected(
                    target.adapter, target.bot_account, owner.umo, ""
                )
        except TimeoutError:
            selected = None
        if not rt.running or selected != target or not rt.identity.current(target):
            raise Conflict("当前私聊的登录账号或人设已变化，请刷新后再试。")
        return await rt.files.run(
            profiles.read, rt.root.parent / profiles.SOURCE, owner, rt.activation
        )

    if not isinstance(p, profiles.Selection):
        try:
            return (await inspect()).view()
        except Problem as exc:
            return {
                "matched": False,
                "reason": exc.message,
                "manual": False,
                "fields": [],
                "stamp": "",
                "revision": 0,
            }
    async with rt.files.assets:
        (await inspect()).verify(p)
        await rt.db.backup()
        offer = await inspect()
        if not rt.running or not rt.identity.current(offer.owner.target):
            raise Conflict("当前账号已断开，请重新查看。")
        result = await rt.db.write(lambda c: profiles.apply(c, offer, p))
    await rt.invalidate(w)
    return result
