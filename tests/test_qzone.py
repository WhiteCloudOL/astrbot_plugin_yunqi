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
from yunqi.domain.core import Incoming, Problem, Target, clock, pack, uid, unpack, zone
from yunqi.domain.scopes import platform_key
from yunqi.jobs import background, space_comments
from yunqi.services import bindings, creative, life, media, people, space
from yunqi.services.clean_output import ModelFailure
from yunqi.storage.database import Database, migrate, one, value
from yunqi.web import control, forms


class Peer:
    """Provide only the three documented actions, without a socket or host."""

    def __init__(self, target):
        self.target = target
        self.account = target.bot_account
        self.posts = []
        self.timeout = False
        self.disconnected = False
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
        if self.disconnected:
            raise asyncio.CancelledError
        if self.timeout:
            raise TimeoutError
        return {"tid": "0123456789abcdef01234567", "time": clock()}


@pytest.mark.asyncio
async def test_space_request_accepts_the_actual_member_route_only(tmp_path):
    """An isolated group does not share the first speaker's host route."""
    peer = SpacePeer()
    db = Database(tmp_path)
    await db.open()
    try:

        def setup(c):
            world = peer.setup(c)
            c.execute(
                """UPDATE world_settings SET settings=json_set(settings,
                    '$.creative.requested_space',json('true')) WHERE world_id=?""",
                (world,),
            )
            for user in ("a", "b"):
                scope = people.ingest(
                    c,
                    Incoming(
                        peer.target,
                        f"instance:GroupMessage:{user}_g",
                        user,
                        "访客",
                        "g",
                        "手作社",
                        uid(),
                        peer.at,
                        "请发一条动态",
                    ),
                )
            people.consent(c, world, scope.subject, "publish", True, peer.at)
            return scope

        scope = await db.write(setup)
        rt = peer.runtime(db)
        with pytest.raises(Problem, match="OneBot"):
            await creative.request(
                rt, replace(scope, umo="instance:GroupMessage:other"), "空间", "杯子画好了"
            )
        result = await creative.request(rt, scope, "空间", "杯子画好了")
        assert "已加入空间发布队列" in result
        assert (
            await db.read(lambda c: value(c, "SELECT contact_id FROM creative_post"))
            == scope.subject
        )
        assert peer.posts == []
    finally:
        await db.close()


@pytest.mark.parametrize("disconnected", [False, True])
def test_publication_requires_reviewed_sources_and_an_exact_login(tmp_path, disconnected):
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
            peer.disconnected = disconnected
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
        self.reactions = []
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
        if action in ("like_qzone", "unlike_qzone"):
            self.reactions.append((action, params))
            return None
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


@pytest.mark.asyncio
async def test_feed_interaction_routes_and_preserves_thread(tmp_path):
    """Switch sources without moving likes or replies to a different login or post."""
    db = Database(tmp_path)
    await db.open()
    try:
        peer = SpacePeer()
        rt = peer.runtime(db)
        w = await db.write(peer.setup)
        epoch = await db.read(lambda c: bindings.binding(c, w)["epoch"])

        async def call(op="space_interact", **params):
            return await control.call(
                rt,
                op,
                forms.Envelope(
                    world=w, epoch=epoch, params={"account": peer.target.key, **params}
                ),
            )

        post = (await call("space_read", scope="friends"))["items"][0]
        target = dict(qq=post["owner"], tid=post["tid"], at=post["time"])
        assert not post["liked"]
        await call(action="like", **target)
        await call(action="like", **target)
        assert (await call("space_read", scope="qq", qq="10002"))["items"][0]["liked"]
        await call(action="unlike", **target)
        assert [x[0] for x in peer.reactions] == ["like_qzone", "unlike_qzone"]
        assert peer.reactions[0][1] == {
            "self_id": "10001",
            "target_uin": 10002,
            "tid": "other",
            "abstime": peer.at,
        }
        await call(action="comment", text="真好看", **target)
        with pytest.raises(Problem, match="刚刚"):
            await call(action="comment", text="真好看", **target)
        thread = dict(
            action="reply",
            qq="10001",
            tid="own",
            text="早呀",
            parent_id="0",
            parent_author="10001",
        )
        with pytest.raises(Problem, match="评论已变化"):
            await call(**thread, reply_id="1", reply_author="10004")
        await call(**thread, reply_id="1", reply_author="10003")
        assert peer.comments == [
            {"self_id": "10001", "target_uin": 10002, "tid": "other", "content": "真好看"},
            {
                "self_id": "10001",
                "target_uin": 10001,
                "tid": "own",
                "content": "早呀",
                "comment_id": "0",
                "comment_uin": 10001,
                "reply_uin": 10003,
                "reply_name": "小满",
            },
        ]
        rt.guard = lambda: True
        with pytest.raises(Problem, match="暂停"):
            await call(action="like", **target)
        assert len(peer.reactions) == 2 and not peer.generated
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_manual_uncertain_comment_blocks_duplicate_and_background_reply(tmp_path):
    """An unconfirmed manual action cannot be repeated by either writer."""
    db = Database(tmp_path)
    await db.open()
    try:
        peer = SpacePeer()
        rt = peer.runtime(db)
        w = await db.write(peer.setup)
        epoch = await db.read(lambda c: bindings.binding(c, w)["epoch"])
        await space_comments.poll(rt)
        send = peer.call_action

        async def missing_ack(name, **params):
            result = await send(name, **params)
            if name == "comment_qzone" and params["tid"] == "other":
                raise TimeoutError
            return result

        peer.call_action = missing_ack
        selection = forms.Envelope(
            world=w,
            epoch=epoch,
            params=dict(
                action="comment",
                account=peer.target.key,
                qq="10002",
                tid="other",
                text="好天气！",
            ),
        )
        for message in ("未收到空间确认", "刚刚已提交"):
            with pytest.raises(Problem, match=message):
                await control.call(rt, "space_interact", selection)
        await db.write(
            lambda c: (
                c.execute(
                    "UPDATE space_scan SET next_at=0,since=?", (peer.at - 10,)
                ).rowcount
            )
        )
        await space_comments.poll(rt)
        assert [x["tid"] for x in peer.comments] == ["other", "own"]
        assert len(peer.generated) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_friend_cursor_never_restarts_on_page_two():
    """Use the opaque continuation even if no supported posts survived page one."""
    from yunqi.adapters import qzone

    async def feeds(action, **params):
        assert action == "get_qzone_feeds" and params["self_id"] == "10001"
        if "cursor" not in params:
            assert params["page_num"] == 1
            return {"feeds": [], "has_more": True, "next_cursor": "after/+==&"}
        assert "page_num" not in params and params["cursor"] == "after/+==&"
        item = {
            "uin": 10003,
            "tid": "a1",
            "appid": 311,
            "like_count": 6,
            "content_complete": False,
        }
        return {"feeds": [item, item], "has_more": True, "next_cursor": "after/+==&"}

    client = SimpleNamespace(call_action=feeds)
    first = await qzone.timeline(client, "10001", "friends")
    assert first["more"]
    second = await qzone.timeline(
        client, "10001", "friends", page=2, cursor=first["cursor"]
    )
    assert not second["more"] and len(second["items"]) == 1
    assert second["items"][0]["likes"] == 6 and not second["items"][0]["complete"]


@pytest.mark.asyncio
async def test_space_like_opt_in_is_exclusive_and_budgeted(tmp_path):
    """Only a permitted post can use a silent reaction, once across all sources."""
    from yunqi.domain.outputs import parse

    async def choose(*args, **kwargs):
        if peer.batch == "silent":
            return {"text": "This reply must not be sent."}
        return parse("space_comment", '{"text":"","like":true}', {})

    db = Database(tmp_path)
    await db.open()
    try:
        peer = SpacePeer()
        rt = peer.runtime(db)
        rt.providers = SimpleNamespace(run=choose)
        await db.write(peer.setup)
        await space_comments.poll(rt)
        with pytest.raises(Problem):
            parse("space_comment", '{"text":"ambiguous","like":true}', {})
        for batch in ("off", "silent", "on", "again"):
            peer.batch = batch

            def ready(c, batch=batch):
                c.execute("UPDATE space_scan SET next_at=0,since=?", (peer.at - 10,))
                c.execute(
                    """UPDATE world_settings SET settings=json_set(settings,
                  '$.creative.space_reply_daily',1,'$.creative.space_actions',?)""",
                    ({"off": "comment", "silent": "like"}.get(batch, "either"),),
                )

            await db.write(ready)
            await space_comments.poll(rt)
        assert not peer.comments
        assert [(op, params["tid"]) for op, params in peer.reactions] == [
            ("like_qzone", "otheron")
        ]
    finally:
        await db.close()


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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "interruption", ["scan", "cancel_timed", "cancel_event", "offline_event"]
)
async def test_post_handoff_observes_cancellation_and_survives_an_intervening_scan(
    tmp_path, monkeypatch, interruption
):
    """Rescans and task cancellations may race either side of draft approval."""
    db = Database(tmp_path)
    await db.open()
    try:
        peer = SpacePeer()
        rt = peer.runtime(db)
        now = peer.at = int(
            datetime(2026, 12, 21, 12, tzinfo=zone("Asia/Shanghai")).timestamp()
        )
        for module in (background, creative):
            monkeypatch.setattr(module, "clock", lambda: now)
        monkeypatch.setattr(space, "randbelow", lambda _: 0)

        def claim(c):
            w = peer.setup(c)
            if interruption in ("cancel_event", "offline_event"):
                c.execute("""UPDATE world_settings SET settings=json_set(settings,'$.creative.auto_space',json('true'),
                    '$.creative.space_timed',json('false'))""")
                event = life.event(
                    c,
                    w,
                    life.Event(
                        title="绘画",
                        visibility="public",
                        status="finished",
                        start=now - 900,
                        end=now,
                    ),
                    now,
                )
                background.offer_space(c, w, 1, event, now)
            else:
                space.tick(c, now)
            c.execute("UPDATE background_task SET state='running',revision=revision+1")
            return one(c, "SELECT * FROM background_task")

        task = await db.write(claim)
        assert task and task["kind"] == "moment"
        schedule = creative.schedule

        async def interleave(*args, **kwargs):
            if interruption == "scan":
                await db.write(lambda c: space.tick(c, now))
            return await schedule(*args, **kwargs)

        async def verify(*args):
            if interruption == "offline_event":
                return False
            if interruption != "scan":
                await db.write(
                    lambda c: background.cancel(
                        c, task["world_id"], task["id"], task["revision"], now
                    )
                )
            return True

        monkeypatch.setattr(creative, "schedule", interleave)
        monkeypatch.setattr(rt.publisher, "can_schedule", verify)
        await background.Work(rt)._perform(task)
        await db.write(lambda c: space.tick(c, now + 1))
        await db.write(lambda c: space.tick(c, now + 301))
        draft = await db.read(lambda c: one(c, "SELECT * FROM draft"))
        assert len(peer.generated) == 1
        if interruption == "scan":
            assert draft["state"] == "scheduled"
        elif interruption == "offline_event":
            assert draft["state"] == "approved"
            assert "未排期" in await db.read(
                lambda c: value(c, "SELECT reason FROM background_task")
            )
        else:
            assert draft["state"] not in ("scheduled", "publishing", "published")
            assert not await db.read(
                lambda c: value(c, "SELECT 1 FROM space_slot WHERE state='running'")
            )
    finally:
        await db.close()


def test_timed_post_cannot_duplicate_a_late_event_cover(tmp_path, monkeypatch):
    """An event image may finish after a timed publication has selected its fact."""
    with closing(migrate(tmp_path / "queue.sqlite")) as c:
        peer = SpacePeer()
        now = peer.at = int(
            datetime(2026, 12, 21, 12, tzinfo=zone("Asia/Shanghai")).timestamp()
        )
        w = peer.setup(c)
        c.execute("""UPDATE world_settings SET settings=json_set(settings,
            '$.creative.auto_space',json('true'),'$.creative.space_daily',3)""")
        event = life.event(
            c,
            w,
            life.Event(
                title="绘画",
                visibility="public",
                status="finished",
                start=now - 900,
                end=now,
            ),
            now,
        )
        monkeypatch.setattr(space, "randbelow", lambda _: 0)
        space.tick(c, now)
        assert value(c, "SELECT event_id FROM space_slot") == event
        background.offer_space(c, w, 1, event, now)
        assert value(c, "SELECT count(*) FROM background_task WHERE kind='moment'") == 1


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


@pytest.mark.asyncio
async def test_space_poll_survives_cancelled_ack_without_repeating_reply(
    tmp_path, monkeypatch
):
    """A remote cancellation leaves one uncertain reply and the next scan operational."""
    db = Database(tmp_path)
    await db.open()
    try:
        peer = SpacePeer()
        rt = peer.runtime(db)
        action = peer.call_action

        async def interrupted(name, **params):
            result = await action(name, **params)
            if name == "comment_qzone" and len(peer.comments) == 1:
                raise asyncio.CancelledError
            return result

        monkeypatch.setattr(peer, "call_action", interrupted)
        await db.write(peer.setup)
        await space_comments.poll(rt)
        for _ in range(2):
            await db.write(
                lambda c: (
                    c.execute(
                        "UPDATE space_scan SET next_at=0,since=?", (peer.at - 10,)
                    ).rowcount
                )
            )
            await space_comments.poll(rt)
        assert len(peer.comments) == len({item["tid"] for item in peer.comments}) == 2
        assert (
            await db.read(
                lambda c: value(
                    c, "SELECT count(*) FROM space_interaction WHERE state='unknown'"
                )
            )
            == 1
        )
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["root", "followup", "side", "removed", "friend"])
async def test_space_auto_reply_addresses_the_original_speaker(tmp_path, scenario):
    """Keep reply recipients distinct from the post owner and the root author."""
    from yunqi.adapters import qzone

    peer = SpacePeer()
    peer.at -= 2
    base = peer.call_action
    root = {
        "uin": 10002,
        "name": "团子",
        "comment_id": "0",
        "time": peer.at,
        "content": "成品好漂亮",
        "replies": [],
    }
    if scenario in ("side", "friend"):
        root.update(uin=10001, name="自己", time=peer.at - 70)
    if scenario == "followup":
        root["replies"].append(
            {
                "uin": 10001,
                "name": "自己",
                "comment_id": "1",
                "time": peer.at - 5,
                "content": "@{uin:10002,nick:团子,auto:1} 我用的青白釉",
                "parent_comment_id": "0",
                "parent_comment_uin": 10002,
            }
        )
    if scenario in ("side", "friend", "followup"):
        root["replies"].append(
            {
                "uin": 10003,
                "name": "小满",
                "comment_id": "2",
                "time": peer.at,
                "content": "@{uin:10001,nick:小栀%2C呀,who:1,auto:1}哪里能买到？"
                if scenario != "side"
                else "@{uin:10004,nick:阿澈,who:1,auto:1}下午找你",
                "parent_comment_id": "0",
                "parent_comment_uin": root["uin"],
            }
        )
    if scenario == "followup":
        root["replies"].append(
            {
                "uin": 10004,
                "name": "阿澈",
                "comment_id": "3",
                "time": peer.at + 1,
                "content": "@{uin:10003,nick:小满,auto:1}我刚下单了",
                "parent_comment_id": "0",
                "parent_comment_uin": 10002,
            }
        )
    tid = "other" if scenario == "friend" else "own"

    async def route(action, **params):
        if action == "get_qzone_msg_detail":
            visible = params["tid"] == tid and not (
                scenario == "removed" and peer.generated
            )
            return {"tid": params["tid"], "comments": [root] if visible else []}
        result = await base(action, **params)
        if action in ("get_qzone_msg_list", "get_qzone_feeds"):
            for item in result.get("msglist", result.get("feeds", [])):
                item["time"] = peer.at - 100
        return result

    peer.call_action = route
    db = Database(tmp_path)
    await db.open()
    try:
        rt = peer.runtime(db)
        await db.write(peer.setup)
        await space_comments.poll(rt)
        await db.write(
            lambda c: (
                c.execute(
                    "UPDATE space_scan SET next_at=0,since=?", (peer.at - 10,)
                ).rowcount
            )
        )
        await space_comments.poll(rt)
        if scenario == "side":
            assert not peer.generated and not peer.comments
            return
        assert len(peer.generated) == 1
        thread = peer.generated[0][1]["thread"]
        assert thread["target"] == "回复对方评论" and "@{" not in str(thread)
        if scenario == "removed":
            assert not peer.comments
            return
        assert len(peer.comments) == 1
        sent = peer.comments[0]
        assert sent["target_uin"] == (10002 if scenario == "friend" else 10001)
        assert sent["comment_id"] == "0" and sent["comment_uin"] == root["uin"]
        assert (sent["reply_uin"], sent["reply_name"]) == (
            (10002, "团子") if scenario == "root" else (10003, "小满")
        )
        if scenario == "followup":
            assert (
                thread["my_comment"] == "我用的青白釉"
                and thread["comment"] == "哪里能买到？"
            )
            detail = await qzone.detail(peer, peer.account, peer.account, tid)
            assert detail["items"][0]["replies"][1]["reply_name"] == "小栀,呀"
    finally:
        await db.close()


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
