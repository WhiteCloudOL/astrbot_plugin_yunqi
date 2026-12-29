"""Exercise worker handoffs with real queue rows and local-only transport peers."""

import asyncio
from contextlib import closing
from dataclasses import replace
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.domain.core import Incoming, Target, clock, pack, uid
from yunqi.jobs import background, leases
from yunqi.services import bindings, drawing_quota, media, people, platforms
from yunqi.storage.database import Database, migrate, one, value


@pytest.mark.parametrize("cause", ["disable", "suspend", "rename", "reload"])
def test_retiring_a_drawing_refunds_only_unstarted_work(tmp_path, cause):
    """Policy cancellation must not consume today's quota or refund in-flight drawings."""
    target = Target("source", "local", "instance", "bot", "stable", "云")
    now = clock()
    with closing(migrate(tmp_path / "queue.sqlite")) as c:
        w = create_active(c, target, "", "Asia/Shanghai", now)
        c.execute(
            "UPDATE world_settings SET settings=?",
            (pack({"creative": {"requested_draw": True}}),),
        )
        umo = "instance:FriendMessage:one"
        s = people.ingest(c, Incoming(target, umo, "one", "好友", "", "", uid(), now))
        jobs = [
            background.enqueue(
                c,
                w,
                1,
                background.Task(
                    kind="images",
                    draw=media.Drawing(
                        title=title, scene="书桌上的" + title, contact=s.contact, revision=1
                    ),
                ),
                now,
                request={"umo": umo, "audience": s.audience, "group": ""},
            )
            for title in ("茶杯", "画笔")
        ]
        c.execute("UPDATE background_task SET state='running' WHERE id=?", (jobs[0],))
        assert drawing_quota.snapshot(c, now)["used"]["requested"] == 2
        if cause == "disable":
            c.execute("DELETE FROM platform_enabled WHERE world_id=?", (w,))
            platforms.retire(c, w, now)
        elif cause == "suspend":
            bindings.suspend(c, w, now)
        elif cause == "rename":
            bindings.rename(
                c, bindings.binding(c, w), replace(target, persona_name="云朵"), now
            )
        else:
            c.execute("UPDATE background_task SET epoch=0")
            leases.recover(c, now)
        assert (
            value(c, "SELECT state FROM background_task WHERE id=?", (jobs[1],))
            == "cancelled"
        )
        assert drawing_quota.snapshot(c, now)["used"]["requested"] == 1
        assert value(c, "SELECT task_id FROM drawing_charge") == jobs[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("during_request", [False, True])
async def test_reload_releases_only_unstarted_claims(tmp_path, monkeypatch, during_request):
    """Stopping after the claim commit must not lose work or replay in-flight calls."""
    db = Database(tmp_path)
    await db.open()
    target = Target("source", "local", "instance", "bot", "stable", "云")
    held = asyncio.Event()
    write = db.write

    def seed(c):
        w = create_active(c, target, "", "Asia/Shanghai", clock())
        return background.enqueue(c, w, 1, background.Task(kind="diary"), clock())

    async def before_return(fn):
        result = await write(fn)
        if not during_request and isinstance(result, dict) and result.get("id") == ident:
            held.set()
            await asyncio.Future()
        return result

    async def session(*args):
        return ""

    async def request(*args, **kwargs):
        held.set()
        await asyncio.Future()

    try:
        ident = await db.write(seed)
        monkeypatch.setattr(db, "write", before_return)
        rt = SimpleNamespace(
            db=db,
            running=True,
            providers=None,
            identity=None,
            session=session,
            wake=asyncio.Event(),
            model_guard=lambda: False,
        )
        work = background.Work(rt)
        monkeypatch.setattr(work.planner, "run", request)
        work.wake()
        worker = asyncio.create_task(work.worker(False))
        try:
            await asyncio.wait_for(held.wait(), 2)
        finally:
            rt.running = False
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
        assert not work.active
        state = await db.read(
            lambda c: value(c, "SELECT state FROM background_task WHERE id=?", (ident,))
        )
        assert state == ("unknown" if during_request else "ready")
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["submitted", "timeout", "withdrawn"])
async def test_requested_image_delivery_does_not_block_the_next_task(
    tmp_path, monkeypatch, outcome
):
    """A lost transport response must never retry the image or block the sole worker."""
    db = Database(tmp_path)
    await db.open()
    target = Target("source", "local", "instance", "bot", "stable", "云")
    now = clock()
    umo = "instance:FriendMessage:one"
    draws = []
    sent = []

    def seed(c):
        w = create_active(c, target, "", "Asia/Shanghai", now)
        c.execute(
            "UPDATE world_settings SET settings=?",
            (pack({"creative": {"requested_draw": True}}),),
        )
        s = people.ingest(c, Incoming(target, umo, "one", "好友", "", "", uid(), now))
        image = media.Asset(title="茶杯", visibility="contact", contact=s.contact)
        key = media.save_asset(
            c,
            w,
            image,
            now,
            file={"hash": "a" * 64, "width": 32, "height": 32, "size": 120},
        )
        first = background.enqueue(
            c,
            w,
            1,
            background.Task(
                kind="images",
                draw=media.Drawing(
                    title="茶杯", scene="蓝色的茶杯", contact=s.contact, revision=1
                ),
            ),
            now,
            request={"umo": umo, "audience": s.audience, "group": ""},
        )
        background.enqueue(
            c,
            w,
            1,
            background.Task(
                kind="images",
                draw=media.Drawing(title="画笔", scene="窗台上的画笔", revision=1),
            ),
            now + 1,
        )
        return w, first, image, key

    async def can_send(*args, **kwargs):
        if outcome == "withdrawn":
            revised = image.model_copy(
                update={"id": key, "revision": 1, "visibility": "private"}
            )
            await db.write(lambda c: media.save_asset(c, w, revised, now))
        return True

    async def send(route, chain):
        sent.append(route)
        if outcome == "timeout":
            await asyncio.Future()
        return True

    async def draw(job, drawing, session, **kwargs):
        draws.append(drawing.title)
        if len(draws) == 2:
            rt.running = False
        return {"ids": [key]}

    async def session(*args):
        return umo

    try:
        w, first, image, key = await db.write(seed)
        rt = SimpleNamespace(
            db=db,
            running=True,
            providers=None,
            session=session,
            wake=asyncio.Event(),
            guard=lambda: False,
            model_guard=lambda: False,
            identity=SimpleNamespace(can_send=can_send),
            images=SimpleNamespace(draw=draw),
            context=SimpleNamespace(send_message=send),
        )
        monkeypatch.setattr(background, "_IMAGE_RETURN_TIMEOUT", 0.4)
        work = background.Work(rt)
        work.wake()
        await asyncio.wait_for(work.worker(True), timeout=2)
        assert not work.active
        assert draws == ["茶杯", "画笔"]
        assert sent == ([] if outcome == "withdrawn" else [umo])
        row = await db.read(
            lambda c: one(
                c, "SELECT state,reason FROM background_task WHERE id=?", (first,)
            )
        )
        assert row["state"] == "done"
        if outcome == "submitted":
            assert not row["reason"]
        else:
            assert "作品已保存" in row["reason"]
        assert (
            await db.read(
                lambda c: value(
                    c, "SELECT count(*) FROM background_task WHERE state='done'"
                )
            )
            == 2
        )
    finally:
        await db.close()
