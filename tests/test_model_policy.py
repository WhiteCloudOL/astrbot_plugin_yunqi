"""Regressions for model selection, single-attempt accounting and local cancellation."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from yunqi.adapters.images import ImageSettings
from yunqi.adapters.providers import Providers, _background_client
from yunqi.domain.core import Problem, Target, clock
from yunqi.domain.settings import ModelRule, WorldConfig
from yunqi.services import bindings, retries, usage
from yunqi.services.clean_output import ModelFailure
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database


def test_light_extraction_keeps_explicit_settings_and_chat_intact():
    raw = {"type": "openai_chat_completion", "custom_extra_body": {"temperature": 0.3}}
    provider = SimpleNamespace(
        provider_config=raw, get_model=lambda: "deepseek-v4.1-flash-eco"
    )
    light = _background_client(provider, "expression")
    assert light.provider_config["custom_extra_body"] == {
        "temperature": 0.3,
        "thinking": {"type": "disabled"},
    }
    assert provider.provider_config["custom_extra_body"] == {"temperature": 0.3}
    for slot in (
        "group_line",
        "air",
        "outreach",
        "contact_profile",
        "jargon",
        "learning_review",
    ):
        assert _background_client(provider, slot) is None
    for override in (
        {"thinking": {"type": "enabled"}},
        {"reasoning_effort": "high"},
        {"extra_body": {"thinking": {"type": "enabled"}}},
        {"model": "another-model"},
    ):
        raw["custom_extra_body"] = override
        assert _background_client(provider, "expression") is None


def test_gateway_rejection_restores_native_options_within_budget(tmp_path):
    """A gateway declining the flag must not repeatedly consume a paid attempt."""

    async def verify():
        db = Database(tmp_path)
        await db.open()
        try:
            world = await db.write(
                lambda c: bindings.create(
                    c,
                    Target("test", "local", "id", "bot", "one", "role"),
                    "",
                    "Asia/Shanghai",
                    clock(),
                )
            )
            seen = []

            class Model:
                provider_config = {"type": "openai_chat_completion"}

                def get_model(self):
                    return "deepseek-v4.1-flash"

                def meta(self):
                    return SimpleNamespace(id="main", model=self.get_model())

                async def text_chat(self, **kwargs):
                    seen.append("custom_extra_body" in self.provider_config)
                    if seen[-1]:
                        raise ValueError("HTTP 400 unsupported parameter")
                    return SimpleNamespace(completion_text='{"items":[]}')

            model = Model()
            prompts = Prompts()
            service = Providers(
                SimpleNamespace(
                    llm_generate=model.text_chat,
                    get_provider_by_id=lambda _: model,
                    get_all_providers=lambda: [model],
                ),
                db,
                prompts,
                lambda: False,
                defaults=lambda: {"text": "main"},
                policies=lambda: {"text": ModelRule(attempts=2)},
            )
            for _ in range(2):
                result = await service.run(
                    world, "expression", prompts.examples["expression"]["input"]
                )
                assert result == {"items": []}
            assert seen == [True, False, False]
            assert await db.read(
                lambda c: [
                    r[0]
                    for r in c.execute("SELECT error FROM usage_request ORDER BY rowid")
                ]
            ) == ["http_400", None, None]
        finally:
            await db.close()

    asyncio.run(verify())


def test_cancelling_before_provider_starts_releases_pending_quota(tmp_path):
    """Cancellation while SQLite commits a reservation must not consume a day's allowance."""

    async def verify():
        db = Database(tmp_path)
        await db.open()
        try:
            world = await db.write(
                lambda c: bindings.create(
                    c,
                    Target("test", "local", "id", "bot", "one", "role"),
                    "",
                    "Asia/Shanghai",
                    clock(),
                )
            )
            await db.write(
                lambda c: usage.save_quota(
                    c, world, usage.Quota(dimension="global", cap=30), clock()
                )
            )
            providers = Providers(SimpleNamespace(), db, Prompts(), lambda: False)
            call = usage.Call(
                world, "persona_profile", "provider", "model", clock(), 20, 10
            )
            loop = asyncio.get_running_loop()

            def cancel_during_reservation(_connection):
                loop.call_soon_threadsafe(pending.cancel)

            async def submit():
                return {"usage": {"input_tokens": 15, "output_tokens": 5}}

            pending = asyncio.create_task(
                providers.metered(
                    call, submit, usage.normalize_usage, before=cancel_during_reservation
                )
            )
            with pytest.raises(asyncio.CancelledError):
                await pending
            quota = (await db.read(lambda c: usage.quotas(c, world, clock())))[0]
            assert quota["used"] == quota["reserved"] == 0
            await providers.metered(call, submit, usage.normalize_usage)
            quota = (await db.read(lambda c: usage.quotas(c, world, clock())))[0]
            assert quota["used"] == 20 and quota["reserved"] == 0
        finally:
            await db.close()

    asyncio.run(verify())


def test_air_deadline_is_recorded_as_timeout(tmp_path):
    """Expiry of the complete review budget is a timeout, not a voluntary cancellation."""

    async def verify():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(
                lambda c: bindings.create(
                    c,
                    Target("test", "local", "id", "bot", "one", "role"),
                    "",
                    "Asia/Shanghai",
                    clock(),
                )
            )
            providers = Providers(SimpleNamespace(), db, Prompts(), lambda: False)
            started = asyncio.Event()

            async def wait():
                started.set()
                await asyncio.Event().wait()

            call = usage.Call(w, "air", "provider", "model", clock(), 20, 10)
            budget_until = asyncio.get_running_loop().time() + 0.2
            with pytest.raises((TimeoutError, ModelFailure)):
                async with asyncio.timeout_at(budget_until):
                    await providers.metered(
                        call,
                        wait,
                        usage.normalize_usage,
                        deadline=10,
                        budget_until=budget_until,
                    )
            assert started.is_set()
            rows = await db.read(
                lambda c: [
                    tuple(r) for r in c.execute("SELECT state,error FROM usage_request")
                ]
            )
            assert rows == [("unknown", "timeout")]
        finally:
            await db.close()

    asyncio.run(verify())


def test_image_size_accepts_display_multiplication_sign():
    """A copied resolution must normalize to the exact spelling sent to image providers."""
    assert ImageSettings(size="1024×1024").size == "1024x1024"
    assert ImageSettings(size="1536 X 1024").size == "1536x1024"
    settings = ImageSettings(size="2048x1536", quality="standard")
    assert settings.size == "2048x1536"
    assert settings.quality == "standard"
    with pytest.raises(ValidationError):
        ImageSettings(size="1024×unknown")


def test_air_and_group_line_inherit_text_without_using_vision():
    """Text-only group decisions and replies resolve independently of image understanding."""
    defaults = {"vision": "image-model", "text": "chat-model"}
    service = Providers(None, None, None, lambda: False, defaults=lambda: defaults)
    cfg = WorldConfig()
    assert service.configured(cfg, "air")[0] == "chat-model"
    assert service.configured(cfg, "group_line")[0] == "chat-model"
    assert service.configured(cfg, "vision")[0] == "image-model"
    role = cfg.model_copy(update={"models": {"air": "decision-model"}})
    assert service.configured(role, "air")[0] == "decision-model"
    defaults.pop("text")
    assert service.configured(cfg, "air")[0] == ""


def test_autonomous_drawing_default_preserves_explicit_role_limits():
    """Older world snapshots without a cap inherit the new value."""
    assert WorldConfig().creative.draw_daily == 3
    assert (
        WorldConfig.model_validate({"creative": {"auto_draw": True}}).creative.draw_daily
        == 3
    )
    assert (
        WorldConfig.model_validate({"creative": {"draw_daily": 1}}).creative.draw_daily == 1
    )


def test_limit_and_provider_are_inherited_separately():
    """An explicit empty alternative must disable an inherited model for just one task."""
    service = Providers(
        None,
        None,
        None,
        lambda: False,
        policies=lambda: {
            "default": ModelRule(attempts=5),
            "text": ModelRule(fallback="default-chat"),
            "plan": ModelRule(fallback="special"),
        },
    )
    role = WorldConfig(
        model_policy={"background": ModelRule(attempts=2), "vision": ModelRule(fallback="")}
    )
    assert service.policy(role, "plan") == retries.ResolvedPolicy(2, "special")
    assert service.policy(role, "timing") == retries.ResolvedPolicy(5, "default-chat")
    assert service.policy(role, "vision") == retries.ResolvedPolicy(5, "")
    assert service.policy(role, "images") == retries.ResolvedPolicy(5, "")


def test_physical_attempts_switch_once_and_remain_metered(tmp_path):
    """A non-retryable response skips a provider. Local revocation stops the entire chain."""

    async def verify():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(
                lambda c: bindings.create(
                    c,
                    Target("test", "local", "id", "bot", "one", "role"),
                    "",
                    "Asia/Shanghai",
                    clock(),
                )
            )
            prompts = Prompts()
            seen = []
            responses = iter([RuntimeError("Error code: 404"), TimeoutError(), None])

            async def generate(**kw):
                seen.append(kw["chat_provider_id"])
                if error := next(responses):
                    raise error
                return SimpleNamespace(
                    completion_text=json.dumps(prompts.examples["timing"]["output"])
                )

            services = [
                SimpleNamespace(meta=lambda k=k: SimpleNamespace(id=k, model=k))
                for k in ["main", "backup"]
            ]
            context = SimpleNamespace(
                llm_generate=generate, get_all_providers=lambda: services
            )
            service = Providers(
                context,
                db,
                prompts,
                lambda: False,
                defaults=lambda: {"text": "main"},
                policies=lambda: {"text": ModelRule(fallback="backup")},
            )
            report = {}
            result = await service.run(
                w, "timing", prompts.examples["timing"]["input"], report=report
            )
            assert result["action"] == "wait" and seen == ["main", "backup", "backup"]
            assert (
                report["fallback"]
                and report["attempts"] == 3
                and report["provider"] == "backup"
            )
            usage = await db.read(
                lambda c: [
                    tuple(x)
                    for x in c.execute(
                        "SELECT provider_id,error FROM usage_request ORDER BY rowid"
                    )
                ]
            )
            assert usage == [("main", "http_404"), ("backup", "timeout"), ("backup", None)]

            def revoked(_):
                raise Problem("revoked", 403)

            with pytest.raises(Problem, match="revoked"):
                await service.run(
                    w, "timing", prompts.examples["timing"]["input"], check=revoked
                )
            assert len(seen) == 3
        finally:
            await db.close()

    asyncio.run(verify())


def test_repeated_rejection_gets_one_private_correction_then_fallback(tmp_path, caplog):
    """Bound a deterministic failure without leaking output or rerolling a valid skip."""

    async def verify():
        db = Database(tmp_path)
        await db.open()
        try:
            world = await db.write(
                lambda c: bindings.create(
                    c,
                    Target("test", "local", "id", "bot", "one", "role"),
                    "",
                    "Asia/Shanghai",
                    clock(),
                )
            )
            prompts = Prompts()
            seen = []
            raw = '{"action":"reply","ref":"private-invalid-output","reason":"follow_up","tone":"light"}'

            async def generate(**kw):
                seen.append(kw)
                return SimpleNamespace(
                    completion_text=raw
                    if len(seen) < 3
                    else '{"action":"skip","reason":"uncertain"}'
                )

            services = [
                SimpleNamespace(meta=lambda k=k: SimpleNamespace(id=k, model=k))
                for k in ["main", "backup"]
            ]
            service = Providers(
                SimpleNamespace(llm_generate=generate, get_all_providers=lambda: services),
                db,
                prompts,
                lambda: False,
                defaults=lambda: {"text": "main"},
                policies=lambda: {"text": ModelRule(attempts=5, fallback="backup")},
            )
            data = prompts.examples["air"]["input"]
            report = {}
            result = await service.run(world, "air", data, report=report)
            assert result["action"] == "skip" and report["attempts"] == 3
            assert [v["chat_provider_id"] for v in seen] == ["main", "main", "backup"]
            assert len({v["prompt"] for v in seen}) == 1
            first, corrected, backup = [v["system_prompt"] for v in seen]
            assert first == backup and corrected.startswith(first)
            assert "reply_refs" in corrected[len(first) :]
            assert "private-invalid-output" not in corrected + caplog.text
            assert await db.read(
                lambda c: [
                    row[0]
                    for row in c.execute("SELECT error FROM usage_request ORDER BY rowid")
                ]
            ) == ["format", "format", None]
            await service.run(world, "air", data)
            assert len(seen) == 4 and seen[-1]["system_prompt"] == first
        finally:
            await db.close()

    asyncio.run(verify())


def test_full_day_plan_uses_and_reserves_extended_output_budget(tmp_path):
    """The provider reserves the full response and retries a sparse plan within policy."""

    async def verify():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(
                lambda c: bindings.create(
                    c,
                    Target("test", "local", "id", "bot", "one", "role"),
                    "",
                    "Asia/Shanghai",
                    clock(),
                )
            )
            prompts = Prompts()
            attempts = []

            async def generate(**kw):
                assert kw["max_tokens"] == 8192
                attempts.append(kw["max_tokens"])
                return SimpleNamespace(
                    completion_text=json.dumps(
                        {"items": []}
                        if len(attempts) == 1
                        else prompts.examples["plan"]["output"]
                    )
                )

            service = Providers(
                SimpleNamespace(
                    llm_generate=generate,
                    get_all_providers=lambda: [
                        SimpleNamespace(
                            meta=lambda: SimpleNamespace(id="main", model="main")
                        )
                    ],
                ),
                db,
                prompts,
                lambda: False,
                defaults=lambda: {"text": "main"},
            )

            def coverage(result):
                if len(result["items"]) < 7:
                    raise ModelFailure("plan_coverage")

            result = await service.run(
                w, "plan", prompts.examples["plan"]["input"], validate_output=coverage
            )
            assert len(result["items"]) >= 10
            assert attempts == [8192, 8192]
            assert await db.read(
                lambda c: [
                    tuple(row)
                    for row in c.execute(
                        "SELECT output_bound,error FROM usage_request WHERE module='plan' ORDER BY rowid"
                    )
                ]
            ) == [(8192, "plan_coverage"), (8192, None)]
        finally:
            await db.close()

    asyncio.run(verify())
