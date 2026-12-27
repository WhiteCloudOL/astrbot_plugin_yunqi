"""Regression coverage for per-call speech authorization and delivery accounting."""

import asyncio
from contextlib import closing
from types import SimpleNamespace

import pytest
from active_roles import create_active

from yunqi.adapters.providers import BREEZE_MODEL, Providers
from yunqi.adapters.speech import Speech
from yunqi.domain.core import Conflict, Incoming, Problem, Target, clock, uid
from yunqi.domain.delivery import Output
from yunqi.domain.expression import Spoken
from yunqi.domain.policy import access
from yunqi.domain.segments import Segment
from yunqi.domain.settings import WorldConfig
from yunqi.services import people, receipts
from yunqi.storage.database import migrate, value


def test_speech_retries_do_not_reopen_transport(tmp_path):
    """All models are metered, while only one submission is possible per segment."""
    target = Target("test", "test", "mock", "app", "persona", "云")
    now = clock()
    with closing(migrate(tmp_path / "speech.sqlite")) as c:
        world = create_active(c, target, "", "Asia/Shanghai", now)
        item = Incoming(target, "mock:FriendMessage:user", "user", "", "", "", uid(), now)
        contact = people.ingest(c, item).contact
        ctx = access(c, world, contact, now)
        receipts.decide(c, "turn", ctx, "private", "", 1, "one", now, 100, "")
        receipts.begin(c, "turn", [Segment("voice", [])], "main", now, "hit")
        for i, name in enumerate(("main", "main", "backup")):
            receipts.synthesizing(c, "turn", 0, 8, name, retry=i > 0)
        receipts.synthesized(c, "turn", 0, 180, 500)
        receipts.transition(c, "turn", 0, "submitting", now)
        with pytest.raises(Conflict):
            receipts.synthesizing(c, "turn", 0, 8, "backup", retry=True)
        receipts.transition(c, "turn", 0, "submitted", now)
        receipts.finish(c, "turn", "submitted", now)
        stats = receipts.statistics(c, world, contact, "private", now)
        assert (stats["attempts"], stats["failed"], stats["chars"], stats["sent"]) == (
            3,
            2,
            24,
            1,
        )
        assert stats["sources"] == [
            {"name": "main", "calls": 2},
            {"name": "backup", "calls": 1},
        ]
        c.execute("DELETE FROM delivery_plan WHERE id='turn'")
        assert value(c, "SELECT count(*) FROM delivery_synthesis") == 0


def test_breeze_scope_is_not_a_remote_failure():
    """An ordinary remote rejection can switch services. A local refusal cannot."""

    class Denied(Exception):
        code = "scope"

    async def scenario():
        calls = []
        failure = Denied()

        async def breeze(**kwargs):
            calls.append(kwargs["text"])
            raise failure

        async def native(text):
            calls.append(text)
            return b"audio"

        async def permit(voice):
            calls.append(voice.key)

        async def prepare(data, **_):
            return data

        api = SimpleNamespace(
            version=1,
            claim_turn=bool,
            turn_status=dict,
            synthesize_for_delivery=breeze,
            capabilities=lambda **_: dict(
                ready=True, version=1, format="wav", revision="r"
            ),
        )
        entry = SimpleNamespace(activated=True, star_cls=SimpleNamespace(delivery_api=api))
        provider = SimpleNamespace(
            meta=lambda: SimpleNamespace(id="native"), get_audio=native
        )
        host = SimpleNamespace(
            get_config=lambda _: {},
            get_registered_star=lambda _: entry,
            get_provider_by_id=lambda _: provider,
            get_all_tts_providers=lambda: [provider],
        )
        service = Speech(
            SimpleNamespace(context=host),
            Providers(host, None, None, lambda: False),
            SimpleNamespace(prepare=prepare),
        )
        cfg = WorldConfig(model_policy={"tts": {"fallback": "native"}})
        options = Output(source="breeze")
        session = "test:FriendMessage:user"
        route = await service.lookup(options, session, "", cfg)
        args = (route, options, Spoken("你好", "[轻笑]你好"), session, "", permit)
        with pytest.raises(Problem):
            await service.render(*args, cfg=cfg)
        assert calls == [BREEZE_MODEL, "[轻笑]你好"]
        calls.clear()
        failure = RuntimeError("HTTP 404 Not Found")
        clip, used = await service.render(*args, cfg=cfg)
        assert clip == b"audio" and used.name == "native"
        assert calls == [BREEZE_MODEL, "[轻笑]你好", "native", "你好"]

    asyncio.run(scenario())
