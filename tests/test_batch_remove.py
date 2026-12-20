"""Verify scoped, revision-checked local deletion through dashboard transactions."""

import asyncio

import pytest

from yunqi.domain.core import Conflict, Problem, Target, clock
from yunqi.services import bindings, life, media
from yunqi.storage.database import Database, need, value
from yunqi.web import forms, operations, views


def _world(c, now):
    return bindings.create(
        c,
        Target("test", "local", "bot", "login", "stable", "Cloud"),
        "",
        "Asia/Shanghai",
        now,
    )


async def _remove(db, w, now, collection, items):
    params = forms.BatchRemove(
        collection=collection,
        items=[forms.RowEdit(id=ident, revision=rev) for ident, rev in items],
        confirm=True,
    )
    return await db.write(
        lambda c: operations.execute(c, "batch_remove", w, 1, params, now, prompts=None)
    )


def test_batch_notes_rolls_back_stale_and_duplicate_selection(tmp_path):
    """One stale item must not delete the records that precede it."""
    now = clock()

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(lambda c: _world(c, now))
            ids = await db.write(
                lambda c: [
                    life.note(c, w, life.Note(kind=kind, title=kind, at=now))
                    for kind in ("diary", "item")
                ]
            )
            with pytest.raises(Conflict):
                await _remove(db, w, now, "notes", [(ids[0], 1), (ids[1], 2)])
            with pytest.raises(Problem):
                await _remove(db, w, now, "notes", [(ids[0], 1), (ids[0], 1)])
            assert await db.read(lambda c: value(c, "SELECT count(*) FROM life_note")) == 2
            assert await _remove(db, w, now, "notes", [(ident, 1) for ident in ids]) == {
                "removed": 2
            }
            assert await db.read(lambda c: value(c, "SELECT count(*) FROM life_note")) == 0
        finally:
            await db.close()

    asyncio.run(run())


def test_batch_works_respects_active_publication_and_revokes_approvals(tmp_path):
    """A publishing work blocks the whole transaction; approved schedules reset on removal."""
    now = clock()

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:

            def prepare(c):
                w = _world(c, now)
                assets = [
                    media.save_asset(
                        c,
                        w,
                        media.Asset(title=f"Work {n}"),
                        now,
                        file={"hash": str(n) * 64, "width": 10, "height": 10, "size": 80},
                    )
                    for n in (1, 2)
                ]
                moments = [
                    media.draft(c, w, media.Moment(body="Wall", asset=asset), now)
                    for asset in assets
                ]
                for ident in moments:
                    media.change_moment(c, w, 1, ident, 1, "approve", now)
                    media.change_moment(c, w, 1, ident, 2, "schedule", now)
                c.execute("UPDATE draft SET state='publishing' WHERE id=?", (moments[1],))
                return w, assets, moments

            w, assets, moments = await db.write(prepare)
            selection = [(ident, 1) for ident in assets]
            with pytest.raises(Conflict, match="正在发布"):
                await _remove(db, w, now, "works", selection)
            assert await db.read(lambda c: value(c, "SELECT count(*) FROM approval")) == 2
            assert (
                await db.read(
                    lambda c: value(
                        c, "SELECT count(*) FROM asset WHERE visibility='private'"
                    )
                )
                == 2
            )
            await db.write(
                lambda c: c.execute(
                    "UPDATE draft SET state='published' WHERE id=?", (moments[1],)
                )
            )
            assert await _remove(db, w, now, "works", selection) == {"removed": 2}
            assert await db.read(lambda c: value(c, "SELECT count(*) FROM approval")) == 0
            assert (
                await db.read(
                    lambda c: value(c, "SELECT state FROM draft WHERE id=?", (moments[0],))
                )
                == "draft"
            )
            assert (
                await db.read(
                    lambda c: value(
                        c, "SELECT count(*) FROM asset WHERE visibility='removed'"
                    )
                )
                == 2
            )
        finally:
            await db.close()

    asyncio.run(run())


def test_batch_moments_keeps_external_receipts_and_rejects_in_flight(tmp_path):
    """Deleting local history never changes an external outcome or allows another send."""
    now = clock()

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:

            def prepare(c):
                w = _world(c, now)
                local, published, unknown, publishing = [
                    media.draft(c, w, media.Moment(body=s), now)
                    for s in ("local", "published", "unknown", "publishing")
                ]
                media.change_moment(c, w, 1, local, 1, "approve", now)
                media.change_moment(c, w, 1, local, 2, "schedule", now)
                c.execute(
                    "UPDATE draft SET target='qzone',state='published',receipt='receipt' WHERE id=?",
                    (published,),
                )
                c.execute(
                    "UPDATE draft SET target='qzone',state='unknown' WHERE id=?", (unknown,)
                )
                c.execute(
                    "UPDATE draft SET target='qzone',state='publishing' WHERE id=?",
                    (publishing,),
                )
                return w, local, published, unknown, publishing

            w, local, published, unknown, publishing = await db.write(prepare)
            with pytest.raises(Conflict, match="正在发布"):
                await _remove(db, w, now, "moments", [(local, 3), (publishing, 1)])
            assert await db.read(lambda c: value(c, "SELECT count(*) FROM approval")) == 1
            assert await _remove(
                db, w, now, "moments", [(local, 3), (published, 1), (unknown, 1)]
            ) == {"removed": 3}
            assert await db.read(lambda c: value(c, "SELECT count(*) FROM approval")) == 0
            page = await db.read(
                lambda c: views.library(c, w, "moments", views.ListQuery())
            )
            assert [item["id"] for item in page["items"]] == [publishing]
            for ident, publication, receipt in (
                (published, "published", "receipt"),
                (unknown, "unknown", None),
            ):
                row = await db.read(
                    lambda c, key=ident: need(c, "SELECT * FROM draft WHERE id=?", (key,))
                )
                assert (row["state"], row["receipt"], row["removed_at"]) == (
                    publication,
                    receipt,
                    now,
                )
                with pytest.raises(Problem):
                    await db.write(
                        lambda c, key=ident: media.change_moment(
                            c, w, 1, key, 2, "favorite", now
                        )
                    )
        finally:
            await db.close()

    asyncio.run(run())
