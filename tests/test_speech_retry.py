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
from yunqi.services.clean_output import ModelFailure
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


def test_native_style_output_never_restarts_inference_or_bypasses_a_refusal():
    """Exhausted optional style selection can use the original speech, never a denied call."""

    async def run():
        calls = []
        mode = "format"

        async def choose(_world, slot, fields, **_):
            assert slot == "voice" and fields["allowed_styles"] == ["平静", "轻快"]
            calls.append("style")
            if mode == "denied":
                raise Problem("denied", 403)
            raise ModelFailure("format")

        async def native(text):
            calls.append(text)
            if mode == "format" and calls.count(text) == 1:
                raise TimeoutError
            return b"audio"

        async def check(voice):
            calls.append("check")

        async def prepare(data, **_):
            return data

        provider = SimpleNamespace(
            supported_styles=["平静", "", None, {"id": "s"}, "平静", "轻快"],
            meta=lambda: SimpleNamespace(id="native"),
            get_audio=native,
            get_audio_with_style=lambda *_: pytest.fail(
                "Unverified style reached synthesis"
            ),
        )
        host = SimpleNamespace(
            get_provider_by_id=lambda _: provider, get_all_tts_providers=lambda: [provider]
        )
        models = Providers(host, None, None, lambda: False)
        models.run = choose
        service = Speech(
            SimpleNamespace(context=host), models, SimpleNamespace(prepare=prepare)
        )
        cfg = WorldConfig()
        ctx = SimpleNamespace(config=cfg, world="w", contact={"id": "chat"}, version=1)
        options = Output(source="provider", provider="native", native_style=True)
        session = "test:FriendMessage:user"
        route = await service.lookup(options, session, "", cfg)
        args = (route, options, Spoken("今天真暖和", "今天真暖和"), session, "", check)
        clip, _ = await service.render(*args, ctx=ctx)
        assert clip == b"audio" and calls == [
            "style",
            "check",
            "今天真暖和",
            "check",
            "今天真暖和",
        ]
        calls.clear()
        mode = "denied"
        with pytest.raises(Problem, match="denied"):
            await service.render(*args, ctx=ctx)
        assert calls == ["style"]
        calls.clear()
        provider.supported_styles = "平静"
        await service.render(*args, ctx=ctx)
        assert calls == ["check", "今天真暖和"]

    asyncio.run(run())


@pytest.mark.asyncio
@pytest.mark.parametrize("wrapped", [False, True])
async def test_cancelled_synthesis_cannot_return_audio_or_repeat_billing(wrapped):
    """A native TTS SDK may swallow cancellation or translate it to a network error."""
    entered = asyncio.Event()
    attempts = []

    async def native(text):
        attempts.append(text)
        if len(attempts) == 1:
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                if wrapped:
                    raise RuntimeError("HTTP 503") from None
        return b"late"

    async def permit(voice):
        return None

    async def prepare(data, **_):
        return data

    provider = SimpleNamespace(meta=lambda: SimpleNamespace(id="tts"), get_audio=native)
    host = SimpleNamespace(
        get_provider_by_id=lambda _: provider, get_all_tts_providers=lambda: [provider]
    )
    speech = Speech(
        SimpleNamespace(context=host),
        Providers(host, None, None, lambda: False),
        SimpleNamespace(prepare=prepare),
    )
    options = Output(source="provider", provider="tts")
    session = "test:FriendMessage:user"
    route = await speech.lookup(options, session, "", WorldConfig())
    task = asyncio.create_task(
        speech.render(route, options, Spoken("你好", "你好"), session, "", permit)
    )
    await asyncio.wait_for(entered.wait(), 3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert attempts == ["你好"]


def test_breeze_scope_is_not_a_remote_failure():
    """An ordinary remote rejection can switch services. A local refusal cannot."""

    class Denied(Exception):
        code = "scope"

    async def scenario():
        calls = []
        failure = Denied()

        async def breeze(**kwargs):
            calls.append(kwargs["text"])
            if failure is None:
                return {"duration_ms": 300}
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

        calls.clear()
        failure = None
        api.capabilities = lambda **_: dict(
            ready=True,
            version=1,
            format="wav",
            revision="r",
            dynamic_tone=True,
            mode="fixed",
            styles="轻快",
            tags=[{}],
        )
        route = await service.lookup(options, session, "", cfg)
        assert route.primary.caps["styles"] == [] and not route.primary.caps["dynamic_tone"]
        clip, used = await service.render(route, *args[1:], cfg=cfg)
        assert used.name == "native" and calls == [
            BREEZE_MODEL,
            "[轻笑]你好",
            "native",
            "你好",
        ]

    asyncio.run(scenario())
