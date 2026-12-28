"""Exercise provider response contracts with isolated storage and offline providers."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from active_roles import create_active
from astrbot.core.provider.entities import RerankResult

from yunqi.adapters.providers import Providers
from yunqi.domain.core import Incoming, Target, clock, uid
from yunqi.domain.policy import access
from yunqi.domain.settings import ModelRule
from yunqi.services import people
from yunqi.services.clean_output import ModelFailure
from yunqi.storage.database import Database, value
from yunqi.web import control, forms


@asynccontextmanager
async def _runtime(path, embed, rank, attempts):
    def seed(c):
        target = Target("host", "test", "one", "bot", "role", "云")
        now = clock()
        world = create_active(c, target, "", "Asia/Shanghai", now)
        msg = Incoming(target, "one:FriendMessage:u", "u", "", "", "", uid(), now)
        contact = people.ingest(c, msg).contact
        row = access(c, world, contact, now).contact
        c.execute(
            "INSERT INTO policy VALUES(?,?,?,?,'semantic','allow',NULL,1)",
            (world, uid(), row["audience_id"], row["person_id"]),
        )
        return access(c, world, contact, now)

    models = {
        "embed": SimpleNamespace(
            meta=lambda: SimpleNamespace(id="embed", model="text"), get_embeddings=embed
        ),
        "rank": SimpleNamespace(
            meta=lambda: SimpleNamespace(id="rank", model="sort"), rerank=rank
        ),
    }
    context = SimpleNamespace(
        get_provider_by_id=models.get,
        get_all_embedding_providers=lambda: [models["embed"]],
        get_all_rerank_providers=lambda: [models["rank"]],
    )
    db = Database(path)
    await db.open()
    try:
        providers = Providers(
            context,
            db,
            None,
            lambda: False,
            defaults=lambda: {"embedding": "embed", "rerank": "rank"},
            policies=lambda: {"default": ModelRule(attempts=attempts)},
        )
        runtime = SimpleNamespace(
            providers=providers,
            context=context,
            db=db,
            activation="test",
            preferences=SimpleNamespace(revision=1),
        )
        yield runtime, await db.write(seed)
    finally:
        await db.close()


def test_trial_rejects_malformed_vectors_and_ranking_instead_of_reporting_success(tmp_path):
    """The dashboard must only accept outputs that can be consumed by semantic search."""

    async def verify():
        async def embed(_):
            return next(responses)

        async def rank(*_, **__):
            return next(responses)

        async with _runtime(tmp_path, embed, rank, 1) as (rt, ctx):
            for slot, bad, good in (
                (
                    "embedding",
                    [[[False]], [[0]], [[float("nan")]], [[1], [1]], [["1"]]],
                    [[1]],
                ),
                (
                    "rerank",
                    [[RerankResult(2, 0.5)], [RerankResult(0, float("inf"))], [{}]],
                    [RerankResult(1, 0.9)],
                ),
            ):
                form = forms.Trial(slot=slot, endpoint="one")
                preview = await control._trial(rt, ctx.world, 1, form)
                form.confirm, form.stamp = True, preview["stamp"]
                responses = iter([*bad, good])
                for _ in bad:
                    with pytest.raises(ModelFailure) as exc:
                        await control._trial(rt, ctx.world, 1, form)
                    assert exc.value.reason == "format"
                result = await control._trial(rt, ctx.world, 1, form)
                assert result["attempts"] == 1

    asyncio.run(verify())


def test_dimension_drift_recovers_within_budget_and_bad_ranking_has_no_duplicate_hits(
    tmp_path,
):
    """A hot-swapped deployment may keep its provider and model IDs but change dimensions."""

    async def verify():
        sizes = []
        ranks = []
        docs = [
            {"id": key, "title": key, "body": "春天", "revision": 1} for key in ("a", "b")
        ]

        async def embed(payload):
            sizes.append(len(payload))
            return [[1.0 if width == 2 else 1.5e308] * width for _ in payload]

        async def rank(query, selected, top_n):
            ranks.append(query)
            return [RerankResult(i, 1.0) for i in ((0, 0) if query == "重复" else (0, 1))]

        async with _runtime(tmp_path, embed, rank, 3) as (rt, ctx):

            async def recall(query):
                return await rt.providers.semantic(
                    ctx.world, ctx.config, query, docs, ctx.contact["id"], 1, ctx.version
                )

            width = 2
            assert set(await recall("春")) == {"a", "b"}
            width = 3
            assert set(await recall("夏")) == {"a", "b"}
            assert set(await recall("秋")) == {"a", "b"}
            assert sizes == [3, 1, 3, 1]
            with pytest.raises(ModelFailure) as exc:
                await recall("重复")
            assert exc.value.reason == "format" and ranks.count("重复") == 2
            assert (
                await rt.db.read(
                    lambda c: value(
                        c, "SELECT count(*) FROM usage_request WHERE error='format'"
                    )
                )
                == 3
            )

    asyncio.run(verify())


def test_malformed_batches_do_not_pollute_cache_or_exceed_single_attempt_limit(tmp_path):
    """A failed validation must not consume the next call's only allowed attempt."""

    async def verify():
        calls = []
        rows = iter(([[1], [1, 1]], [[1], [1]], [[1, 0]], [[1, 0], [1, 0]]))

        async def embed(payload):
            calls.append(len(payload))
            return next(rows)

        async def rank(*_, **__):
            return [RerankResult(0, 1)]

        async with _runtime(tmp_path, embed, rank, 1) as (rt, ctx):

            async def recall():
                return await rt.providers.semantic(
                    ctx.world,
                    ctx.config,
                    "春",
                    [{"id": "a", "title": "春", "body": "花开了", "revision": 1}],
                    ctx.contact["id"],
                    1,
                    ctx.version,
                )

            for _ in range(2):
                with pytest.raises(ModelFailure) as exc:
                    await recall()
                assert exc.value.reason == "format"
                assert await recall() == ["a"]
            assert calls == [2, 2, 1, 2]

    asyncio.run(verify())
