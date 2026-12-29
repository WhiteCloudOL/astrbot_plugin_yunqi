"""Drawing presets preserve role identity without leaking scoped work references."""

import asyncio
import io
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active
from PIL import Image

from yunqi.adapters.images import Files, Images, ImageSettings
from yunqi.domain import layers
from yunqi.domain.core import (
    Conflict,
    Incoming,
    Problem,
    Target,
    clock,
    pack,
    uid,
    unpack,
    zone,
)
from yunqi.domain.decisions import assess, job_row
from yunqi.domain.policy import access, settings
from yunqi.domain.scopes import row_keys
from yunqi.domain.settings import CreativePolicy, Profile, ScenePreset, WorldConfig
from yunqi.jobs import background, leases
from yunqi.services import creative, initiative, life, media, people
from yunqi.services.prompts import Prompts
from yunqi.storage import portable
from yunqi.storage.database import Database, migrate, need
from yunqi.web import forms, operations


def world(c, now, suffix="one"):
    return create_active(
        c, Target("test", "local", "bot", suffix, suffix, "Cloud"), "", "Asia/Shanghai", now
    )


def save_config(c, w, cfg, now):
    operations.configure(
        c, w, forms.Config(revision=settings(c, w)[0]["revision"], config=cfg), now
    )


def work(c, w, now, key, visibility="private"):
    return media.save_asset(
        c,
        w,
        media.Asset(title=key, visibility=visibility, reference=True),
        now,
        file={"hash": key * 64, "width": 32, "height": 32, "size": 100},
    )


def test_requested_subject_and_scope(tmp_path):
    now = clock()
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        w = world(c, now)
        other = world(c, now, "two")
        own = work(c, w, now, "a")
        explicit = work(c, w, now, "b")
        foreign = work(c, other, now, "c")
        cfg = WorldConfig(
            label="小云",
            aliases="云酱、Cloudy",
            appearance="绿色眼睛",
            self_prompt="银色长发",
            self_reference=own,
            denied=["draw"],
        )
        save_config(c, w, cfg, now)
        with pytest.raises(Problem):
            save_config(c, w, cfg.model_copy(update={"self_reference": foreign}), now)

        def brief(text, **overrides):
            drawing = media.Drawing(title="绘图", scene=text, revision=0, **overrides)
            return media.scene(c, w, drawing, now, origin="requested")

        for text in (
            "画你在海边",
            "一张云酱的头像",
            "a portrait of Cloudy",
            "你画张自拍给我瞅瞅",
            "当前角色本人出镜，暖色灯光",
        ):
            scene = brief(text)
            assert [r["id"] for r in scene["references"]] == [own]
            assert not scene["restricted"] and "绿色眼睛" in scene["fixed"]
            assert "银色长发" in scene["fixed"]
        for text in (
            "你能帮我画我的头像吗",
            "小云，帮我画一只猫",
            "draw a portrait of me",
            "云酱帮我画一只猫",
            "你自己画我的头像",
            "画你的房间",
            "a cloud floating",
            "不要画云酱，画一张风景",
        ):
            scene = brief(text)
            assert not scene["references"] and "银色长发" not in scene["fixed"]
        scene = brief("画你", references=[explicit])
        assert [r["id"] for r in scene["references"]] == [explicit]
        assert "银色长发" in scene["fixed"]
        assert not brief("画你", use_self_reference=False)["references"]
        media.save_asset(
            c, w, media.Asset(id=own, revision=1, title="a", reference=False), now
        )
        assert not brief("画你")["references"]
        assert "银色长发" in brief("画你")["fixed"]


def test_scene_presets_and_public_artwork(tmp_path):
    now = clock()
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        w = world(c, now)
        own = work(c, w, now, "a")
        venue = work(c, w, now, "b")
        cfg = WorldConfig(
            label="小云",
            self_reference=own,
            self_prompt="白色发夹",
            features=["public_wall"],
            creative=CreativePolicy(
                auto_draw=True, auto_space=True, space_account="a" * 64
            ),
            scene_presets=[
                ScenePreset(name="咖啡馆", prompt="蓝色吧台", references=[venue]),
                ScenePreset(name="雨夜", prompt="油画质感"),
            ],
        )
        save_config(c, w, cfg, now)
        c.execute(
            "INSERT INTO service_setting VALUES(?,'images',?,1)",
            (w, pack(ImageSettings(multi=True).model_dump())),
        )
        drawing = media.Drawing(
            title="创作", scene="小云在咖啡馆", preset="咖啡馆", revision=1
        )
        scene = media.scene(c, w, drawing, now)
        assert [r["id"] for r in scene["references"]] == [venue, own]
        assert not scene["restricted"] and "蓝色吧台" in scene["fixed"]
        text_only = media.scene(
            c, w, drawing.model_copy(update={"scene": "", "preset": "雨夜"}), now
        )
        assert not text_only["references"] and "油画质感" in text_only["fixed"]
        excluded = media.scene(
            c,
            w,
            drawing.model_copy(update={"scene": "森林，不要咖啡馆", "preset": ""}),
            now,
            origin="requested",
        )
        assert not excluded["references"] and not excluded["preset"]

        event = life.event(
            c,
            w,
            life.Event(
                title="小云在咖啡馆",
                location="咖啡馆",
                visibility="public",
                start=now - 600,
                end=now,
                status="finished",
                facts="小云在咖啡馆坐着",
            ),
            now,
        )
        scene = media.scene(
            c,
            w,
            drawing.model_copy(update={"event": event, "preset": ""}),
            now,
            origin="automatic",
        )
        assert [r["id"] for r in scene["references"]] == [venue, own]
        assert scene["self_reference"]["id"] == own
        assert media.asset(c, w, own, now)["visibility"] == "private"
        assert not scene["restricted"] and "白色发夹" in scene["fixed"]
        assert scene["preset"] == "咖啡馆"


@pytest.mark.parametrize("configured", [True, False])
def test_space_cover_is_independent_and_falls_back_to_text(tmp_path, configured):
    """A completed public activity can create a cover or publish text without standalone drawing."""
    now = clock()
    with closing(migrate(tmp_path / "space.sqlite")) as c:
        target = Target("test", "aiocqhttp", "bot", "123456", "one", "Cloud")
        w = create_active(c, target, "", "Asia/Shanghai", now)
        assert people.ingest(
            c,
            Incoming(
                target, "bot:FriendMessage:42", "42", "Visitor", "", "", uid(), now, "Hello"
            ),
        )
        cfg = WorldConfig(
            features=["public_wall"],
            creative=CreativePolicy(
                auto_draw=False, auto_space=True, space_image=True, space_account=target.key
            ),
        )
        save_config(c, w, cfg, now)
        if configured:
            c.execute(
                "INSERT INTO service_setting VALUES(?,'images',?,1)",
                (
                    w,
                    pack(
                        ImageSettings(
                            base="https://images.example.test/v1", model="test"
                        ).model_dump()
                    ),
                ),
            )
        event = life.event(
            c,
            w,
            life.Event(
                title="完成一幅风景画",
                start=now - 300,
                end=now + 60,
                status="ongoing",
                visibility="public",
                image=True,
                importance=75,
            ),
            now,
        )
        background.tick(c, now + 60)
        kinds = {
            row[0]
            for row in c.execute("SELECT kind FROM background_task WHERE world_id=?", (w,))
        }
        assert ("images" in kinds) is configured
        assert ("moment" in kinds) is not configured
        if configured:
            # A failed or unavailable cover must not suppress the publication.
            background.offer_space(c, w, 1, event, now + 90)
            background.offer_space(c, w, 1, event, now + 91)
            assert (
                c.execute(
                    "SELECT count(*) FROM background_task WHERE world_id=? AND kind='moment'",
                    (w,),
                ).fetchone()[0]
                == 1
            )


@pytest.mark.parametrize("session_only", [False, True])
def test_autonomous_art_waits_and_attaches_to_one_permitted_candidate(
    tmp_path, session_only
):
    now = int(datetime(2026, 12, 18, 12, tzinfo=zone("Asia/Shanghai")).timestamp())
    with closing(migrate(tmp_path / "test.sqlite")) as c:
        w = world(c, now)
        target = Target("test", "local", "bot", "one", "one", "Cloud")
        cfg = WorldConfig(creative=CreativePolicy(auto_draw=True), denied=["draw"])
        save_config(c, w, cfg, now)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (w,))
        for group in ("one", "two"):
            contact = people.ingest(
                c,
                Incoming(
                    target,
                    "bot:GroupMessage:" + group,
                    "user" + group,
                    "",
                    group,
                    group,
                    uid(),
                    now - 3600,
                ),
            )
            assert contact
            people.edit(
                c,
                w,
                people.Edit(
                    contact=contact.contact,
                    revision=people.detail(c, w, contact.contact, now)["revision"],
                    profile=Profile(interest=["陶艺"]),
                    permissions={"group_open": {"effect": "allow"}},
                ),
                now,
            )
        event = life.event(
            c,
            w,
            life.Event(
                title="陶艺新杯出窑",
                visibility="public",
                share=True,
                importance=85,
                start=now - 1200,
                end=now - 600,
                status="finished",
                facts="杯面有漂亮的青釉",
            ),
            now,
        )
        draw = media.Drawing(
            title="陶艺新杯出窑", scene="新杯出窑", event=event, revision=0
        )
        background.enqueue(
            c, w, 1, background.Task(kind="images", draw=draw), now, auto=True
        )
        if session_only:
            # A queued artwork is still relevant when delivery is narrowed to one chat.
            c.execute("UPDATE world_settings SET delivery=0 WHERE world_id=?", (w,))
            info = access(c, w, contact.contact, now).contact
            scope = row_keys(info)[-1]
            original = layers.lookup(c, [scope])[scope]["patch"]
            layers.store(c, scope, {**original, "proactive_delivery": True}, "bot", info)
        assert initiative.consider(c, now)[0][:2] == ("wait", "asset")
        candidate = need(
            c,
            "SELECT job_id,asset_id FROM candidate WHERE world_id=? AND event_id=?",
            (w, event),
        )
        assert not candidate["asset_id"]
        assert assess(c, job_row(c, w, candidate["job_id"]), now).code == "asset"
        picture = media.save_asset(
            c,
            w,
            media.Asset(title="陶艺杯", visibility="public", event=event),
            now,
            file={"hash": "b" * 64, "width": 32, "height": 32, "size": 100},
            source="generate",
            scene={
                "proactive_art": True,
                "restricted": False,
                "scene": "青釉杯",
                "fixed": [],
            },
        )
        leased = leases.claim(c, w, candidate["job_id"], now)
        assert leased and leased["asset"]["id"] == picture
        if session_only:
            assert leased["contact_id"] == contact.contact
            layers.store(c, scope, original, "bot", info)
        assert initiative.consider(c, now) == []
        assert (
            c.execute(
                "SELECT count(*) FROM candidate WHERE world_id=? AND event_id=?", (w, event)
            ).fetchone()[0]
            == 1
        )
        c.execute("UPDATE world_settings SET delivery=0 WHERE world_id=?", (w,))
        assert leases.recheck(c, leased, now).code == "delivery_off"


@pytest.mark.asyncio
async def test_retirement_rechecks_lost_last_reference_during_file_scan(
    tmp_path, monkeypatch
):
    """Deleting a second copy during a sweep must not lose its pending cleanup."""
    db = Database(tmp_path)
    await db.open()
    files = Files()
    try:
        now = clock()
        buf = io.BytesIO()
        Image.new("RGB", (16, 12), "white").save(buf, format="PNG")
        file = media.store_image(tmp_path, buf.getvalue())
        w = await db.write(lambda c: world(c, now))
        ids = await db.write(
            lambda c: [
                media.save_asset(c, w, media.Asset(title=name), now, file=file)
                for name in ("one", "two")
            ]
        )

        async def remove(ident):
            await db.write(
                lambda c: c.execute(
                    "UPDATE asset SET visibility='removed' WHERE world_id=? AND id=?",
                    (w, ident),
                )
            )

        await remove(ids[0])
        worker = files.run

        async def concurrently(scan):
            await remove(ids[1])
            return await worker(scan)

        with monkeypatch.context() as patch:
            patch.setattr(files, "run", concurrently)
            await files.retire(db)
        await files.retire(db)
        for small in (False, True):
            assert not media.image_path(tmp_path, file["hash"], small).exists()
    finally:
        await files.close()
        await db.close()


def test_refinement_preserves_appearance_and_text_only_transport(tmp_path, monkeypatch):
    async def run():
        db = Database(tmp_path)
        await db.open()
        files = Files()

        class Provider:
            def policy(self, *_):
                return SimpleNamespace(attempts=1)

            async def run(self, _world, slot, fields, **_kwargs):
                assert slot == "image_brief"
                assert fields["fixed"].count("银色长发") == 1
                assert "暖色灯光" in fields["fixed"]
                return {"prompt": "角色在室内", "avoid": []}

            async def metered(self, _call, submit, _measure, *, before, **_kwargs):
                await db.write(before)
                return await submit()

        images = Images(db, files, Provider())
        now = clock()
        try:
            w = await db.write(lambda c: world(c, now))
            cfg = WorldConfig(
                self_prompt="银色长发",
                scene_presets=[ScenePreset(name="室内", prompt="暖色灯光")],
            )
            await db.write(lambda c: save_config(c, w, cfg, now))
            await images.save(
                w,
                1,
                0,
                ImageSettings(base="http://localhost:8888", model="image-test"),
                "test-key",
            )
            draw = media.Drawing(
                title="自拍",
                scene="角色",
                exclusions="签名水印",
                mode="角色肖像",
                preset="室内",
                brief=True,
                revision=1,
            )

            def enqueue(c):
                ident = background.enqueue(
                    c, w, 1, background.Task(kind="images", draw=draw), now
                )
                c.execute("UPDATE background_task SET state='running' WHERE id=?", (ident,))
                return need(c, "SELECT * FROM background_task WHERE id=?", (ident,))

            job = await db.write(enqueue)

            async def send(_cfg, _secret, prompt, refs, mask):
                assert not refs and not mask
                assert prompt.count("银色长发") == 1
                assert prompt.count("暖色灯光") == 1
                assert prompt.count("签名水印") == 1
                output = io.BytesIO()
                Image.new("RGB", (12, 12), "white").save(output, format="PNG")
                return {"count": 1}, [output.getvalue()]

            images._request = send
            result = await images.draw(job, draw, "")
            item = await db.read(lambda c: media.asset(c, w, result["ids"][0], now))
            assert item["source"] == "generate"
            original = media.store_image
            partial = []

            def interrupt(root, raw, **kwargs):
                buf = io.BytesIO()
                Image.new("RGB", (13, 12), "pink").save(buf, format="PNG")
                partial.append(original(root, buf.getvalue(), **kwargs)["hash"])
                raise OSError("Thumbnail write failed")

            with monkeypatch.context() as patch:
                patch.setattr(media, "store_image", interrupt)
                with pytest.raises(OSError):
                    await images.draw(job, draw, "")
            await files.retire(db)
            assert media.image_path(tmp_path, item["hash"]).exists()
            for small in (False, True):
                assert not media.image_path(tmp_path, partial[0], small).exists()
            await db.write(
                lambda c: save_config(
                    c, w, cfg.model_copy(update={"self_prompt": "不同设定"}), now
                )
            )
            with pytest.raises(Conflict):
                await images.draw(job, draw, "")
        finally:
            await images.close()
            await files.close()
            await db.close()

    asyncio.run(run())


def test_portable_presets_retain_only_exported_reference_ids(tmp_path):
    now = clock()
    with closing(migrate(tmp_path / "source.sqlite")) as c:
        w = world(c, now)
        raw = io.BytesIO()
        Image.new("RGB", (16, 16), "white").save(raw, format="PNG")
        file = media.store_image(tmp_path, raw.getvalue())
        public = media.save_asset(
            c,
            w,
            media.Asset(title="public", reference=True, visibility="public"),
            now,
            file=file,
        )
        private = work(c, w, now, "c")
        cfg = WorldConfig(
            self_reference=public,
            self_prompt="银发",
            scene_presets=[
                ScenePreset(name="可用", prompt="暖光", references=[private, public]),
                ScenePreset(name="私有", prompt="晚霞", references=[private]),
                ScenePreset(name="不再可用", references=[private]),
            ],
        )
        save_config(c, w, cfg, now)
        snapshot = portable.snapshot(c, w, 1, settings(c, w)[0]["revision"])
        token = uid()
        (portable.files(tmp_path) / f"{token}.zip").write_bytes(
            portable.build(tmp_path, snapshot)
        )
        content = portable.read(tmp_path, token, retain_images=True)
        assert content["cfg"].self_reference == public
        assert [(p.name, p.references) for p in content["cfg"].scene_presets] == [
            ("可用", [public]),
            ("私有", []),
        ]

    with closing(migrate(tmp_path / "destination.sqlite")) as c:
        for key, raw in content["images"].items():
            content["files"][key] = media.store_image(tmp_path, raw, archived_png=True)
        target = Target("other", "local", "bot", "two", "stable", "Cloud")
        check = portable.check_target(c, content, target, "", "")
        imported = portable.apply(c, content, target, "", check["stamp"], Prompts(), now)[
            "id"
        ]
        cfg = settings(c, imported)[1]
        assert cfg.self_reference == public and cfg.self_prompt == "银发"
        assert cfg.scene_presets[1].prompt == "晚霞"
        assert media.self_reference_asset(c, imported, public)["public_reference"] == 0


def test_model_selected_drawing_uses_verified_event_and_reserves_quota(tmp_path):
    """Short chat requests, including after intake, can queue a real drawing job."""
    now = clock()
    db = Database(tmp_path)
    target = Target("test", "local", "bot", "one", "one", "Cloud")
    inc = Incoming(
        target,
        "local:FriendMessage:owner",
        "owner",
        "Owner",
        "",
        "",
        uid(),
        now,
        "好呀，给我看看",
    )

    async def refresh():
        pass

    async def resolve(_arrival):
        return inc

    async def exercise():
        await db.open()
        try:

            def seed(c):
                w = create_active(c, target, "", "Asia/Shanghai", now - 3600)
                scope = people.ingest(c, inc)
                own = work(c, w, now, "a")
                save_config(
                    c,
                    w,
                    WorldConfig(
                        label="Cloud",
                        self_prompt="银色长发",
                        self_reference=own,
                        creative=CreativePolicy(requested_draw=True),
                    ),
                    now,
                )
                c.execute(
                    "INSERT INTO service_setting VALUES(?,'images',?,1)",
                    (
                        w,
                        pack(
                            ImageSettings(
                                base="http://localhost:8888", model="image-test"
                            ).model_dump()
                        ),
                    ),
                )
                return w, scope, own

            w, original, own = await db.write(seed)
            rt = SimpleNamespace(
                db=db,
                timezone="Asia/Shanghai",
                wake=asyncio.Event(),
                refresh_routes=refresh,
                context=SimpleNamespace(get_config=lambda _: {}),
                identity=SimpleNamespace(
                    capture=lambda *a, **k: SimpleNamespace(bot=False),
                    resolve=resolve,
                    current=lambda _: True,
                ),
            )
            event = SimpleNamespace(
                unified_msg_origin=inc.umo, message_str=inc.text, get_extra=lambda _: None
            )
            scope = await creative.event_scope(rt, event)
            assert (
                scope.subject == original.subject
                and scope.generation == original.generation
            )
            result = await creative.request(
                rt, scope, "绘图", "暖光下的自拍", self_portrait=True
            )
            assert result.startswith("已加入绘图队列")
            task = await db.read(
                lambda c: need(
                    c,
                    "SELECT id,payload FROM background_task WHERE world_id=? AND kind='images'",
                    (w,),
                )
            )
            drawing = media.Drawing.model_validate(unpack(task["payload"])["draw"])
            assert drawing.mode == "角色肖像" and drawing.contact == scope.subject
            info = await db.read(
                lambda c: media.scene(c, w, drawing, now, origin="requested")
            )
            assert [item["id"] for item in info["references"]] == [own]
            assert "银色长发" in info["fixed"]
            assert (
                await db.read(
                    lambda c: c.execute(
                        "SELECT count(*) FROM drawing_charge WHERE world_id=?", (w,)
                    ).fetchone()[0]
                )
                == 1
            )
        finally:
            await db.close()

    asyncio.run(exercise())
