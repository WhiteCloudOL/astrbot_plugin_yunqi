"""A platform conflict must not leave the other steps of setup half applied."""

import pytest

from yunqi.domain.core import Conflict, Target, clock
from yunqi.domain.policy import settings
from yunqi.services import bindings, platforms, preferences
from yunqi.storage.database import Database, value
from yunqi.web import forms, operations


@pytest.mark.asyncio
async def test_setup_rolls_back_profile_and_preserves_unspecified_fields_on_retry(tmp_path):
    """Commit an approved profile patch only with a valid, current platform selection."""
    db = Database(tmp_path)
    store = preferences.Store(db, None)
    await db.open()
    try:
        await store.open()
        target = Target("source", "demo", "bot", "account", "stable", "栀")
        world = await db.write(
            lambda c: bindings.create(c, target, "", "Asia/Shanghai", clock())
        )
        version, saved = await db.read(lambda c: settings(c, world))
        inventory = [{"id": "bot", "configured": True}]
        scope = (await db.read(lambda c: platforms.snapshot(c, inventory)))["roles"][0]
        params = {
            "revision": store.revision,
            "global_revision": await db.read(
                lambda c: value(c, "SELECT revision FROM control")
            ),
            "auto_plan": False,
            "yunjian_enabled": True,
            "models": {},
            "model_policy": {},
            "profiles": [
                {
                    "world": world,
                    "epoch": scope["epoch"],
                    "revision": version["revision"],
                    "fields": {"interests": "陶艺"},
                }
            ],
            "platforms": [{**scope, "enabled": ["disconnected"]}],
        }

        async def commit():
            patch = forms.FinishSetup.model_validate(params)

            def apply(c, now):
                operations.finish_setup(c, patch, inventory, now)

            return await store.save(
                preferences.Change(revision=patch.revision, auto_plan=patch.auto_plan),
                finish_setup=apply,
            )

        with pytest.raises(Conflict):
            await commit()
        assert store.current.guide == "new"
        assert await db.read(lambda c: settings(c, world)) == (version, saved)
        assert not await db.read(lambda c: platforms.enabled(c, world))

        params["platforms"][0]["enabled"] = ["bot"]
        result = await commit()
        assert result["guide"] == "saved" and not result["auto_plan"]
        assert await db.read(lambda c: platforms.enabled(c, world, "bot"))
        _, updated = await db.read(lambda c: settings(c, world))
        assert updated.model_dump() == saved.model_dump() | {"interests": "陶艺"}
    finally:
        await db.close()
