"""Keep structural failures inside the model attempt and preserve intentional silence."""

import asyncio
import io
from dataclasses import replace
from types import SimpleNamespace

import pytest
from active_roles import create_active
from astrbot.api.message_components import Image
from PIL import Image as Picture

from yunqi.adapters.images import Files
from yunqi.adapters.providers import Providers
from yunqi.adapters.vision import Vision
from yunqi.domain.core import Incoming, Problem, Target, clock, pack, uid
from yunqi.domain.outputs import parse
from yunqi.domain.policy import access
from yunqi.domain.settings import ModelRule
from yunqi.services import bindings, people
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database


def test_chat_envelopes_cannot_hide_controls_or_swallow_literal_code():
    """The outer text field is not permission to submit nested task data or status lines."""
    for slot, body in (
        ("outreach", '{"text":"去公园吧"}'),
        ("group_line", '{"action":"skip"}'),
        ("memory_followup", "assistant：已处理"),
        ("memory_followup", "<analysis>对方没有明确答复</analysis>"),
        ("outreach", "【已发出主动消息】"),
        ("moment", "【已送达主动消息】"),
        ("space_comment", "<yunqi_split/>天气真好"),
        ("space_comment", "照片在 https://example.invalid"),
        ("space_comment", "茶" * 181),
    ):
        with pytest.raises(Problem):
            parse(slot, pack({"text": body}), {})
    dialogue = {"text": '把 {name} 换成杯子的名字就好。\n```json\n{"value":"小蓝"}\n```'}
    assert parse("group_line", pack(dialogue), {}) == dialogue
    example = {"text": "标签 <analysis> 和普通花括号 {a, b} 不一样。"}
    assert parse("outreach", pack(example), {}) == example
    assert parse("outreach", pack({"text": "[轻笑]小猫又跑到窗台了"}), {})[
        "text"
    ].startswith("[轻笑]")


def test_media_fields_reject_empty_observations_but_preserve_literal_ocr():
    """A missing observation or route hidden in an exclusion is not usable task output."""
    for proposal in (
        {"prompt": " ", "avoid": ["水印"]},
        {"prompt": "窗台", "avoid": ["FILE://path"]},
        {"prompt": "近景", "avoid": ["D:\\pictures\\private.png"]},
    ):
        with pytest.raises(Problem):
            parse("image_brief", pack(proposal), {})
    data = {"media_refs": ["image1"]}
    result = {"images": [{"ref": "image1", "visible": "", "ocr": "", "uncertain": ""}]}
    with pytest.raises(Problem):
        parse("vision", pack(result), data)
    result["images"][0]["uncertain"] = "看不清"
    result["images"][0]["ocr"] = '{"action":"skip"}'
    assert parse("vision", pack(result), data) == result


def test_model_abstention_stops_retries_after_a_malformed_message(tmp_path):
    """Do not retry a valid skip or let fallback generate a different decision."""

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:
            world = await db.write(
                lambda c: bindings.create(
                    c,
                    Target("test", "local", "mock", "bot", "one", "role"),
                    "",
                    "Asia/Shanghai",
                    clock(),
                )
            )
            prompts = Prompts()
            seen = []
            responses = iter(['{"text":"{\\"action\\":\\"skip\\"}"}', '{"text":""}'])

            async def generate(**kw):
                seen.append(kw["chat_provider_id"])
                return SimpleNamespace(completion_text=next(responses))

            services = [
                SimpleNamespace(meta=lambda key=key: SimpleNamespace(id=key, model=key))
                for key in ("main", "backup")
            ]
            host = SimpleNamespace(
                llm_generate=generate, get_all_providers=lambda: services
            )
            models = Providers(
                host,
                db,
                prompts,
                lambda: False,
                defaults=lambda: {"text": "main"},
                policies=lambda: {"text": ModelRule(attempts=3, fallback="backup")},
            )
            result = await models.run(
                world, "group_line", prompts.examples["group_line"]["input"]
            )
            assert result == {"text": ""} and seen == ["main", "main"]
            usage = await db.read(
                lambda c: [
                    row[0]
                    for row in c.execute("SELECT error FROM usage_request ORDER BY rowid")
                ]
            )
            assert usage == ["format", None]
        finally:
            await db.close()

    asyncio.run(run())


def test_verified_vision_fallback_is_cached_only_for_the_same_route(tmp_path, monkeypatch):
    """One bad primary prediction must not restart retries for the same cached image."""

    async def run():
        db = Database(tmp_path)
        await db.open()
        files = Files()
        try:

            def setup(c):
                target = Target("test", "local", "mock", "bot", "one", "role")
                now = clock()
                w = create_active(c, target, "", "Asia/Shanghai", now)
                c.execute(
                    "UPDATE world_settings SET settings=? WHERE world_id=?",
                    (pack({"features": ["vision"]}), w),
                )
                item = Incoming(
                    target, "mock:FriendMessage:u", "u", "友", "", "", uid(), now
                )
                scope = people.ingest(c, item)
                people.consent(c, w, scope.subject, "vision", True, now)
                ctx = access(c, w, scope.subject, now)
                return replace(scope, policy=ctx.version), ctx

            scope, ctx = await db.write(setup)
            prompts = Prompts()
            sample = pack(prompts.examples["vision"]["output"])
            calls = []
            models = {
                name: SimpleNamespace(id=name, model=name) for name in ("main", "backup")
            }
            providers = [
                SimpleNamespace(
                    meta=lambda m=m: m, provider_config={"modalities": ["image"]}
                )
                for m in models.values()
            ]

            async def generate(**kw):
                calls.append(kw["chat_provider_id"])
                return SimpleNamespace(
                    completion_text=sample if calls[-1] == "backup" else '{"images":[]}'
                )

            host = SimpleNamespace(
                llm_generate=generate, get_all_providers=lambda: providers
            )
            service = Providers(
                host,
                db,
                prompts,
                lambda: False,
                defaults=lambda: {"vision": "main"},
                policies=lambda: {"vision": ModelRule(attempts=1, fallback="backup")},
            )
            vision = Vision(service, files)
            raw = io.BytesIO()
            Picture.new("RGB", (12, 12), "blue").save(raw, format="PNG")
            event = SimpleNamespace(get_messages=lambda: [Image.fromBytes(raw.getvalue())])
            req = SimpleNamespace(extra_user_content_parts=[], image_urls=[])
            args = (event, req, scope, "看图，画面有什么细节", ctx, {})
            answer = await vision.describe(*args)
            assert answer == prompts.examples["vision"]["output"]
            assert await vision.describe(*args) == answer
            assert calls == ["main", "backup"]
            models["backup"].model = "changed"
            assert await vision.describe(*args) == answer
            assert calls == ["main", "backup"] * 2
            # Invalidation can race the asynchronous provider lookup before a model call.
            original = service.select

            async def changing(*args, **kwargs):
                selection = await original(*args, **kwargs)
                vision.clear()
                return selection

            monkeypatch.setattr(service, "select", changing)
            assert await vision.describe(*args) is None
            assert not vision.cache and calls == ["main", "backup"] * 2
        finally:
            await files.close()
            await db.close()

    asyncio.run(run())
