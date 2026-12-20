"""Validate immediate activation and reviewed import without rewriting existing entries."""

from contextlib import closing
from dataclasses import replace

import pytest

from yunqi.domain.core import Conflict, Problem, Target, clock
from yunqi.domain.policy import settings
from yunqi.services import bindings, book
from yunqi.storage.database import migrate, need, value
from yunqi.web import forms, operations, views


def test_book_enable_is_revision_checked_and_updates_only_target(tmp_path):
    """A stale switch cannot overwrite a full edit or toggle another entry."""
    now = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = bindings.create(
            c,
            Target("test", "local", "bot", "login", "stable", "Cloud"),
            "",
            "Asia/Shanghai",
            now,
        )
        ident = book.save(
            c,
            world,
            book.Book(
                title="Blue Bay", body="Old harbor", keywords=["harbor"], enabled=False
            ),
        )
        other = book.save(
            c,
            world,
            book.Book(title="Mountain", body="A snowy peak", always=True, enabled=False),
        )

        def entry(key):
            return need(c, "SELECT * FROM book WHERE world_id=? AND id=?", (world, key))

        def toggle(revision, enabled):
            data = forms.SCHEMAS["book_enable"].model_validate(
                {"id": ident, "revision": revision, "enabled": enabled}
            )
            return operations.execute(c, "book_enable", world, 1, data, now, prompts=None)

        before, sibling = entry(ident), entry(other)
        version = value(
            c, "SELECT security_version FROM world_settings WHERE world_id=?", (world,)
        )
        assert toggle(1, True) == {"id": ident, "enabled": True, "revision": 2}
        assert entry(ident) == {**before, "enabled": 1, "revision": 2}
        assert entry(other) == sibling
        assert (
            value(
                c, "SELECT security_version FROM world_settings WHERE world_id=?", (world,)
            )
            == version + 1
        )
        with pytest.raises(Conflict):
            toggle(1, False)
        assert entry(ident) == {**before, "enabled": 1, "revision": 2}
        assert entry(other) == sibling


def test_reviewed_json_import_enables_new_entries(tmp_path):
    """Preview has no side effect and confirming imports an enabled entry."""
    now = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = bindings.create(
            c,
            Target("test", "local", "bot", "login", "stable", "Cloud"),
            "",
            "Asia/Shanghai",
            now,
        )
        source = {"entries": [{"title": "Port", "content": "A port town", "key": ["port"]}]}
        preview = operations.execute(
            c, "book_import", world, 1, forms.BookImport(data=source), now, prompts=None
        )
        assert preview["items"][0]["enabled"] is True
        assert not value(c, "SELECT count(*) FROM book WHERE world_id=?", (world,))
        operations.execute(
            c,
            "book_import",
            world,
            1,
            forms.BookImport(data=source, stamp=preview["stamp"]),
            now,
            prompts=None,
        )
        assert value(c, "SELECT enabled FROM book WHERE world_id=?", (world,)) == 1


def test_native_book_export_preserves_trigger_and_enabled_state(tmp_path):
    """Native JSON preserves advanced fields and refuses an unknown scoped audience."""
    now = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = bindings.create(
            c,
            Target("test", "local", "bot", "login", "stable", "Cloud"),
            "",
            "Asia/Shanghai",
            now,
        )
        item = book.Book(
            title="港口",
            body="港口的故事",
            keywords=["港口", "船"],
            exclude=["假期"],
            match_all=True,
            domain="group",
            priority=90,
            enabled=False,
            from_time="09:00",
            to_time="18:00",
        )
        ident = book.save(c, world, item)
        export = operations.execute(
            c, "book_export", world, 1, forms.BookExport(ids=[ident]), now, prompts=None
        )
        assert export["entries"] == [item.model_dump(exclude={"id", "revision"})]
        selected = forms.BookImport(data=export)
        preview = operations.execute(
            c, "book_import", world, 1, selected, now, prompts=None
        )
        operations.execute(
            c,
            "book_import",
            world,
            1,
            forms.BookImport(data=export, stamp=preview["stamp"]),
            now,
            prompts=None,
        )
        assert (
            value(c, "SELECT count(*) FROM book WHERE world_id=? AND enabled=0", (world,))
            == 2
        )
        export["entries"][0]["audience"] = "missing"
        with pytest.raises(Problem):
            operations.execute(
                c, "book_import", world, 1, forms.BookImport(data=export), now, prompts=None
            )


def test_book_preference_is_saved_and_transferred_with_book_selection(tmp_path):
    """World-book settings expose a restore value and follow a selected book transfer."""
    now = clock()
    target = Target("test", "local", "bot", "login", "stable", "Cloud")
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = bindings.create(c, target, "", "Asia/Shanghai", now)
        snapshot = views.world(c, world)
        default = snapshot["persona_defaults"]["book_preference"]
        assert default and snapshot["config"]["book_preference"] == default
        custom = "优先整理海边城市的地理背景"
        revision, config = settings(c, world)
        config.book_preference = custom
        operations.configure(
            c, world, forms.Config(revision=revision["revision"], config=config), now
        )
        assert views.world(c, world)["config"]["book_preference"] == custom
        destination = replace(target, persona_key="other", persona_name="Other")
        preview = bindings.preview(c, world, destination, 1, "")
        moved = bindings.stage(
            c, world, destination, 1, "", ["book"], preview["stamp"], now
        )
        assert settings(c, moved)[1].book_preference == custom
