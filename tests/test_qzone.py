"""Exercise SnowLuma delivery through an in-memory OneBot peer and a temporary role."""

import asyncio
import base64
import io
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

import pytest
from active_roles import create_active, enable
from aiocqhttp.exceptions import ActionFailed
from PIL import Image

from yunqi.adapters.images import Files, Images, ImageSettings
from yunqi.adapters.publishing import Publisher
from yunqi.domain import layers
from yunqi.domain.core import Incoming, Target, clock, pack, uid, unpack, zone
from yunqi.domain.scopes import platform_key
from yunqi.jobs import background, space_comments
from yunqi.services import bindings, media, people, space
from yunqi.services.clean_output import ModelFailure
from yunqi.storage.database import Database, migrate, one, value


class Peer:
    """Provide only the three documented actions, without a socket or host."""

    def __init__(self, target):
        self.target = target
        self.account = target.bot_account
        self.posts = []
        self.timeout = False
        self.selections = {}
        self.login_checks = 0
        self.accounts = {target.adapter: (self, target.bot_account)}
        self.context = SimpleNamespace(get_platform_inst=lambda _: self)

    def current(self, target):
        return target == self.target

    def get_client(self):
        return self

    async def selected(self, adapter, account, umo, group):
        self.selections[umo] = (self.target, group)
        return self.target

    async def call_action(self, action, **params):
        assert params["self_id"] == self.target.bot_account
        if action == "get_version_info":
            return {
                "app_name": "SnowLuma",
                "app_version": "2.4.2-node",
                "protocol_version": "v11",
            }
        if action == "get_login_info":
            self.login_checks += 1
            return {"user_id": int(self.account), "nickname": "Cloud"}
        assert action == "send_qzone_msg"
        self.posts.append(params)
        if self.timeout:
            raise TimeoutError
        return {"tid": "0123456789abcdef01234567", "time": clock()}


def test_publication_requires_reviewed_sources_and_an_exact_login(tmp_path):
    """Two image sources travel in one post, independently of proactive chat. A changed work or login cancels delivery."""
    target = Target("source", "aiocqhttp", "instance", "10001", "stable", "云")
    peer = Peer(target)
    now = clock()
    files = []
    for color in ("red", "blue"):
        buf = io.BytesIO()
        Image.new("RGB", (9, 9), color).save(buf, format="PNG")
        files.append(media.store_image(tmp_path, buf.getvalue()))

    def prepare(c):
        w = create_active(c, target, "", "Asia/Shanghai", now)
        c.execute(
            "UPDATE world_settings SET delivery=0,settings=? WHERE world_id=?",
            (pack({"features": ["public_wall"]}), w),
        )
        people.ingest(
            c,
            Incoming(
                target,
                "instance:FriendMessage:one",
                "one",
                "访客",
                "",
                "",
                uid(),
                now,
                "你好",
            ),
        )
        pictures = [
            media.save_asset(
                c,
                w,
                media.Asset(title=f"作品{i}", visibility="public"),
                now,
                file=file,
                source="upload" if i == 0 else "generated",
            )
            for i, file in enumerate(files)
        ]
        return w, pictures

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            w, pictures = await db.write(prepare)
            publisher = Publisher(db, peer, lambda: False)
            support = await publisher.capabilities(w, 1, lambda adapter, login: "portrait")
            assert support["enabled"] and support["permitted"]
            assert [a["key"] for a in support["accounts"]] == [target.key]
            assert support["accounts"][0]["avatar_key"] == "portrait"
            assert support["accounts"][0]["title"] == "instance · 10001"
            assert support["accounts"][0]["nickname"] == "Cloud"
            assert (
                await publisher.capabilities(w, 1, lambda adapter, login: "portrait")
                == support
            )
            assert peer.login_checks == 1

            async def schedule(scope):
                m = media.Moment(
                    body="一起看云。",
                    asset=pictures[0],
                    extra_assets=pictures[1:],
                    visibility=scope,
                    target="qzone",
                    publisher_key=target.key,
                )
                jid = await db.write(lambda c: media.draft(c, w, m, now))
                await db.write(
                    lambda c: media.change_moment(c, w, 1, jid, 1, "approve", now)
                )
                assert await publisher.can_schedule(w, 1, jid, 2)
                await db.write(
                    lambda c: media.change_moment(
                        c, w, 1, jid, 2, "schedule", now, enabled=True
                    )
                )
                return jid

            async def status(jid):
                return await db.read(
                    lambda c: one(c, "SELECT state,receipt FROM draft WHERE id=?", (jid,))
                )

            for scope, right in (("public", 1), ("friends", 4), ("private", 64)):
                jid = await schedule(scope)
                summary = {"id": jid}
                await db.read(
                    lambda c, page=summary: media.attach_moment_images(c, w, [page])
                )
                assert summary["asset_revision"] == 1
                assert summary["extra_assets"] == pictures[1:]
                assert [p["id"] for p in summary["image_items"]] == pictures
                assert [p["size"] for p in summary["image_items"]] == [
                    p["size"] for p in files
                ]
                await asyncio.gather(publisher.publish(w, jid), publisher.publish(w, jid))
                assert await status(jid) == {
                    "state": "published",
                    "receipt": "0123456789abcdef01234567",
                }
                sent = peer.posts[-1]
                assert sent["content"] == "一起看云。" and sent["ugc_right"] == right
                assert sent["images"] == [
                    "base64://"
                    + base64.b64encode(
                        media.image_path(tmp_path, f["hash"]).read_bytes()
                    ).decode()
                    for f in files
                ]
            assert len(peer.posts) == 3
            jid = await schedule("private")
            peer.timeout = True
            await publisher.due()
            await publisher.due()
            assert len(peer.posts) == 4 and (await status(jid))["state"] == "unknown"
            jid = await schedule("friends")
            peer.account = "20002"
            await publisher.due()
            assert len(peer.posts) == 4 and (await status(jid))["state"] == "failed"
            peer.account = target.bot_account
            jid = await schedule("friends")
            await db.write(
                lambda c: media.save_asset(
                    c, w, media.Asset(id=pictures[1], revision=1, title="更新后的作品"), now
                )
            )
            await publisher.due()
            assert len(peer.posts) == 4 and (await status(jid))["state"] == "draft"
        finally:
            await db.close()

    asyncio.run(run())


class SpacePeer(Peer):
    """A single logged-in OneBot route with a nested reply and a rejected first post."""

    inventoried = True
    source = "source"
    personas = {"云": SimpleNamespace(key="stable")}

    def __init__(self):
        super().__init__(Target("source", "aiocqhttp", "instance", "10001", "stable", "云"))
        self.comments = []
        self.batch = ""
        self.at = clock()
        self.generated = []

    def policy(self, *args):
        return SimpleNamespace(attempts=1)

    def persona(self, target):
        return "喜欢在窗台晒太阳的陶艺师"

    async def session(self, w, epoch):
        return "instance:FriendMessage:one"

    async def run(self, w, kind, fields, **kwargs):
        self.generated.append((kind, fields))
        if kind == "image_brief":
            return {"prompt": "在窗边捧着手作茶杯的自拍", "avoid": []}
        return {"text": "刚捏了一只不太圆的小杯子"}

    async def call_action(self, action, **params):
        assert params["self_id"] == self.account
        if action == "send_qzone_msg" and not self.posts:
            self.posts.append(params)
            raise ActionFailed({"retcode": 1400})
        if action == "get_qzone_msg_list":
            return {
                "total": 1,
                "msglist": [
                    {
                        "tid": ("own" if "target_uin" not in params else "other")
                        + self.batch,
                        "time": self.at,
                        "content": "杯子出窑了",
                        "comment_num": 1,
                    }
                ],
            }
        if action == "get_qzone_feeds":
            return {
                "feeds": [
                    {
                        "uin": 10002,
                        "appid": 311,
                        "tid": "other" + self.batch,
                        "time": self.at,
                        "content": "好天气",
                        "html": "ignore",
                    }
                ]
            }
        if action == "get_qzone_msg_detail":
            tid = params["tid"]
            root = {
                "uin": 10001,
                "name": "自己",
                "time": self.at - 60,
                "content": "早安",
                "comment_id": "0",
                "replies": [
                    {
                        "uin": 10003,
                        "name": "小满",
                        "time": self.at,
                        "content": "早呀",
                        "comment_id": "1",
                        "parent_comment_id": "0",
                        "parent_comment_uin": 10001,
                    }
                ],
            }
            return {"tid": tid, "comments": [root] if tid.startswith("own") else []}
        if action == "comment_qzone":
            self.comments.append(params)
            return {"comment_id": "0"}
        return await super().call_action(action, **params)

    def setup(self, c):
        w = create_active(c, self.target, "", "Asia/Shanghai", self.at)
        people.ingest(
            c,
            Incoming(
                self.target,
                "instance:FriendMessage:one",
                "one",
                "访客",
                "",
                "",
                uid(),
                self.at,
                "你好",
            ),
        )
        config = {
            "features": ["public_wall"],
            "self_prompt": "茶褐色短发",
            "creative": {
                "space_account": self.target.key,
                "space_timed": True,
                "space_start": "00:00",
                "space_end": "23:59",
                "space_read_own": True,
                "space_read_friends": True,
                "space_watch": ["10002"],
                "space_reply_mode": "probability",
                "space_reply_probability": 100,
                "space_reply_daily": 2,
            },
        }
        c.execute(
            "UPDATE world_settings SET settings=? WHERE world_id=?", (pack(config), w)
        )
        return w

    def runtime(self, db):
        return SimpleNamespace(
            db=db,
            identity=self,
            providers=self,
            publisher=Publisher(db, self, lambda: False),
            model_guard=lambda: False,
            guard=lambda: False,
            session=self.session,
            wake=asyncio.Event(),
        )


def test_space_schedule_and_scan_follow_selected_platform(tmp_path):
    """A migrated role stores the login, while its publishing preferences live on an adapter."""
    now = int(datetime(2026, 12, 21, 8, tzinfo=zone("Asia/Shanghai")).timestamp())
    first = SpacePeer().target
    second = replace(first, adapter="second", bot_account="10002")
    with closing(migrate(tmp_path / "routes.sqlite")) as c:
        profile = bindings.profile_target(
            first.host_key, first.persona_key, first.persona_name
        )
        w = bindings.create(c, profile, "", "Asia/Shanghai", now)
        enable(c, w, first.adapter, second.adapter)
        for target in (first, second):
            people.ingest(
                c,
                Incoming(
                    target,
                    f"{target.adapter}:FriendMessage:one",
                    "one",
                    "访客",
                    "",
                    "",
                    uid(),
                    now,
                    "你好",
                ),
            )
        change_account = "UPDATE world_settings SET settings=? WHERE world_id=?"
        c.execute(change_account, (pack({"creative": {"space_account": second.key}}), w))
        layers.store(
            c,
            platform_key(second.adapter),
            {
                "features": {"public_wall": True},
                "creative": {
                    "space_timed": True,
                    "space_read_own": True,
                    "space_image": False,
                    "space_interval": 41,
                },
            },
            second.adapter,
        )
        space.tick(c, now)
        scans = space_comments._claim(c, now)
        assert len(scans) == 1 and scans[0][2].space_account == second.key
        assert value(c, "SELECT next_at FROM space_scan") == now + 41 * 60
        due = value(c, "SELECT due FROM space_slot")
        space.tick(c, due)
        job = value(c, "SELECT payload FROM background_task WHERE kind='moment'")
        assert unpack(job)["publisher_key"] == second.key
        c.execute(change_account, (pack({"creative": {"space_account": first.key}}), w))
        space.tick(c, due)
        assert value(c, "SELECT state FROM space_slot") == "cancelled"
        assert not space_comments._claim(c, due)
        assert not value(c, "SELECT 1 FROM space_scan")


def test_timed_space_reserves_once_and_retries_the_same_draft(tmp_path, monkeypatch):
    """Catch rerolls after restart, missed text fallback and repeated generation on retry."""

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            peer = SpacePeer()
            rt = peer.runtime(db)
            w = await db.write(peer.setup)
            start = int(
                datetime.fromtimestamp(peer.at, zone("Asia/Shanghai"))
                .replace(hour=0, minute=0, second=0)
                .timestamp()
            )

            def tick(c, now):
                space.tick(c, now)
                return one(c, "SELECT * FROM space_slot")

            monkeypatch.setattr(space, "randbelow", lambda limit: limit // 2)
            entry = await db.write(lambda c: tick(c, start))
            assert start <= entry["due"] < start + 86340
            assert (await db.write(lambda c: tick(c, start)))["due"] == entry["due"]
            peer.at = entry["due"]
            for module in (
                "yunqi.adapters.publishing",
                "yunqi.services.creative",
                "yunqi.jobs.background",
            ):
                monkeypatch.setattr(module + ".clock", lambda: peer.at)
            assert not await db.read(
                lambda c: background.creative_room(
                    c, w, "moment", start, 1, "Asia/Shanghai"
                )
            )

            def claim(c):
                tick(c, entry["due"])
                c.execute("UPDATE background_task SET state='running' WHERE state='ready'")
                return one(c, "SELECT * FROM background_task")

            j = await db.write(claim)
            assert j["kind"] == "moment"
            await background.Work(rt)._perform(j)
            assert peer.generated[0][1]["context"]["visual"] == "茶褐色短发"
            draft = await db.read(lambda c: one(c, "SELECT * FROM draft"))
            assert draft and draft["state"] == "scheduled"
            await rt.publisher.publish(w, draft["id"])
            delayed = await db.write(lambda c: tick(c, peer.at))
            assert delayed["next_at"] == peer.at + 300
            peer.at = delayed["next_at"]
            await db.write(lambda c: tick(c, peer.at))
            await rt.publisher.publish(w, draft["id"])
            assert len(peer.posts) == 2 and peer.posts[0] == peer.posts[1]
            assert len(peer.generated) == 1
        finally:
            await db.close()

    asyncio.run(run())


@pytest.mark.parametrize("failure", ["format", "empty", "unpublishable", "timeout"])
def test_timed_draft_does_not_restart_exhausted_format_attempts(
    tmp_path, monkeypatch, failure
):
    """A permanent output failure consumes this slot, a temporary outage only delays it."""

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            peer = SpacePeer()
            rt = peer.runtime(db)
            await db.write(peer.setup)
            start = int(
                datetime.fromtimestamp(peer.at, zone("Asia/Shanghai"))
                .replace(hour=0, minute=0, second=0)
                .timestamp()
            )
            monkeypatch.setattr(space, "randbelow", lambda limit: 0)
            monkeypatch.setattr(background, "clock", lambda: start)

            def claim(c):
                space.tick(c, start)
                c.execute("UPDATE background_task SET state='running' WHERE state='ready'")
                return one(c, "SELECT * FROM background_task")

            async def failed(*args, **kwargs):
                if failure == "unpublishable":
                    return {"text": "账号 12345678"}
                raise ModelFailure(failure)

            monkeypatch.setattr(peer, "run", failed)
            task = await db.write(claim)
            assert task["kind"] == "moment"
            await background.Work(rt)._perform(task)

            def inspect(c):
                result = unpack(
                    value(c, "SELECT result FROM background_task WHERE id=?", (task["id"],))
                )
                space.tick(c, start + 1)
                space.tick(c, start + 301)
                return (
                    result,
                    one(c, "SELECT * FROM space_slot"),
                    value(c, "SELECT count(*) FROM background_task"),
                )

            result, entry, count = await db.write(inspect)
            if failure == "timeout":
                assert not result and entry["state"] == "running" and count == 2
            else:
                assert result.get("issue") == "invalid_output"
                assert (
                    entry["state"] == "cancelled"
                    and entry["task"] == task["id"]
                    and count == 1
                )
            assert not peer.posts
        finally:
            await db.close()

    asyncio.run(run())


def test_space_poll_routes_nested_replies_and_deduplicates_sources(tmp_path):
    """An existing thread is not contacted at startup or twice across overlapping timelines."""

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            peer = SpacePeer()
            rt = peer.runtime(db)
            await db.write(peer.setup)
            await space_comments.poll(rt)
            assert not peer.comments and not peer.generated

            def due(c):
                c.execute("UPDATE space_scan SET next_at=0,since=?", (peer.at - 10,))

            def probability(c, percent):
                c.execute(
                    "UPDATE world_settings SET settings=json_set(settings,'$.creative.space_reply_probability',?)",
                    (percent,),
                )
                due(c)

            await db.write(lambda c: probability(c, 0))
            await space_comments.poll(rt)
            assert not peer.generated and not peer.comments
            peer.batch = "new"
            await db.write(lambda c: probability(c, 100))
            await space_comments.poll(rt)
            assert len(peer.comments) == 2
            reply = next(x for x in peer.comments if x["tid"] == "ownnew")
            assert (
                reply["comment_id"],
                reply["comment_uin"],
                reply["reply_uin"],
                reply["reply_name"],
            ) == ("0", 10001, 10003, "小满")
            assert (
                next(x for x in peer.comments if x["tid"] == "othernew")["target_uin"]
                == 10002
            )
            await db.write(due)
            await space_comments.poll(rt)
            assert len(peer.generated) == len(peer.comments) == 2
        finally:
            await db.close()

    asyncio.run(run())


def test_timed_cover_uses_role_visual_and_one_charge_across_midnight(tmp_path, monkeypatch):
    """An overnight Monday slot keeps its day, cover and image budget on Tuesday."""

    async def run():
        db = Database(tmp_path)
        await db.open()
        peer = SpacePeer()
        rt = peer.runtime(db)
        files = Files()
        rt.images = Images(db, files, peer)
        try:
            w = await db.write(peer.setup)
            monday = int(
                datetime(2026, 12, 21, 22, tzinfo=zone("Asia/Shanghai")).timestamp()
            )
            peer.at = monday
            monkeypatch.setattr(space, "randbelow", lambda n: n * 3 // 4)
            for module in (
                "yunqi.adapters.images",
                "yunqi.jobs.background",
                "yunqi.services.creative",
            ):
                monkeypatch.setattr(module + ".clock", lambda: peer.at)

            def configure(c):
                c.execute("""UPDATE world_settings SET settings=json_set(settings,'$.creative.space_days',json('[1]'),
                    '$.creative.space_start','23:00','$.creative.space_end','01:00')""")
                space.tick(c, monday)
                return one(c, "SELECT * FROM space_slot")

            slot = await db.write(configure)
            assert slot["day"] == "2026-12-21" and slot["due"] == monday + 9000
            peer.at = slot["due"]
            await rt.images.save(
                w,
                1,
                0,
                ImageSettings(base="http://localhost:8888", model="test", attempts=1),
                "test-key",
            )

            async def metered(call, submit, measure, *, before, **kwargs):
                await db.write(before)
                return await submit()

            async def draw(cfg, key, prompt, refs, mask):
                assert "茶褐色短发" in prompt
                buf = io.BytesIO()
                Image.new("RGB", (12, 12), "white").save(buf, format="PNG")
                return {"count": 1}, [buf.getvalue()]

            peer.metered = metered
            rt.images._request = draw

            def advance(c):
                space.tick(c, peer.at)
                job = one(c, "SELECT * FROM background_task WHERE state='ready'")
                if job:
                    c.execute(
                        "UPDATE background_task SET state='running' WHERE id=?",
                        (job["id"],),
                    )
                return job

            work = background.Work(rt)
            for kind in ("images", "moment"):
                job = await db.write(advance)
                assert job["kind"] == kind
                await work._perform(job)
            assert peer.generated[-1][1]["public_asset"].endswith(
                "在窗边捧着手作茶杯的自拍"
            )
            assert await db.write(advance) is None
            assert (
                await db.read(
                    lambda c: c.execute("SELECT count(*) FROM drawing_charge").fetchone()[0]
                )
                == 1
            )
            draft = await db.read(lambda c: one(c, "SELECT * FROM draft"))
            assert draft["asset_id"] and draft["state"] == "scheduled"
        finally:
            await rt.images.close()
            await files.close()
            await db.close()

    asyncio.run(run())
