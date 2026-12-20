"""Exercise SnowLuma delivery through an in-memory OneBot peer and a temporary role."""

import asyncio
import base64
import io
from types import SimpleNamespace

from PIL import Image

from yunqi.adapters.publishing import Publisher
from yunqi.domain.core import Incoming, Target, clock, pack, uid
from yunqi.services import bindings, media, people
from yunqi.storage.database import Database, one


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
        w = bindings.create(c, target, "", "Asia/Shanghai", now)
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
