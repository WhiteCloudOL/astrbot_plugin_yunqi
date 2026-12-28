"""Cross-layer checks for consent, review races and cached language selection."""

import asyncio
from contextlib import closing
from dataclasses import replace
from shutil import copyfile

import pytest
from active_roles import create_active

from yunqi.domain.core import Conflict, Incoming, Problem, Target, clock, pack, uid
from yunqi.domain.outputs import parse
from yunqi.domain.policy import access
from yunqi.services import conversation, learning, lexicon, people
from yunqi.services.prompts import Prompts
from yunqi.storage.database import MIGRATIONS, Database, migrate, value
from yunqi.web import views

TARGET = Target("local", "demo", "channel", "bot", "stable", "云")


def test_group_jargon_needs_distinct_authors_before_ranking():
    """One member cannot qualify a term, or crowd out another supported term."""
    entries = [
        learning.Sample("a", "1", 100, "明天「开窑」"),
        learning.Sample("a", "2", 180, "刚刚开窑"),
        learning.Sample("b", "3", 200, "青团到了"),
    ]
    assert learning._term(entries, group=True) == ""
    assert learning._term(entries, group=False) == "开窑"
    entries.append(learning.Sample("a", "4", 270, "送给青团"))
    assert learning._term(entries, group=True) == "青团"


def _ingest(c, text, at, user="a"):
    incoming = Incoming(
        TARGET, "channel:FriendMessage:" + user, user, "访客", "", "", uid(), at, text
    )
    scope = people.ingest(c, incoming)
    assert scope
    conversation.arrived(c, scope, incoming)
    return scope, incoming


def test_upgrade_keeps_rejected_senses_blocked(tmp_path):
    """Deduplicate older rejections even if spacing and punctuation have changed."""
    now = clock()
    old = tmp_path / "legacy"
    old.mkdir()
    for sql in MIGRATIONS.glob("*.sql"):
        if int(sql.name[:3]) < 19:
            copyfile(sql, old / sql.name)
    path = tmp_path / "yunqi.sqlite"
    with closing(migrate(path, old)) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", now - 120)
        # Seed only the old identity rows. The current conversation hook needs
        # the primary-user view added after this fixture's schema version.
        s = people.ingest(
            c,
            Incoming(
                TARGET,
                "channel:FriendMessage:a",
                "a",
                "访客",
                "",
                "",
                uid(),
                now,
                "今天开窑",
            ),
        )
        assert s
        c.execute(
            """INSERT INTO phrase VALUES(?,?,?,'jargon','开窑','发布 新画。','','','disabled',0.8,NULL,?,1)""",
            (w, uid(), s.audience, now),
        )
    with closing(migrate(path)) as c:
        same = learning.Phrase(
            audience=s.audience, kind="jargon", term="开窑", meaning="发布新画"
        )
        with pytest.raises(Problem, match="已有相同条目"):
            learning.save(c, w, same, now, automatic=True)
        assert value(c, "SELECT state FROM phrase") == "disabled"


def test_group_switches_and_withdrawal_keep_manual_entries(tmp_path):
    """Filter learned senses before disambiguation and retain authored group rules."""
    now = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", now - 120)
        s = people.ingest(
            c,
            Incoming(
                TARGET,
                "channel:GroupMessage:g",
                "a",
                "访客",
                "g",
                "画室",
                uid(),
                now,
                "谢谢，画稿开窑了",
            ),
        )
        assert s and s.member
        ids = []
        for kind, term, meaning, trigger in (
            ("jargon", "开窑", "发布新画", "画稿"),
            ("expression", "道谢", "用叠词道谢", "谢谢"),
            ("jargon", "开窑", "查看游戏抽取结果", "游戏"),
        ):
            item = learning.Phrase(
                audience=s.audience,
                kind=kind,
                term=term,
                meaning=meaning,
                triggers=[trigger],
                state="use",
                confidence=0.9,
            )
            ids.append(learning.save(c, w, item, now))
        c.executemany(
            "INSERT INTO evidence_link VALUES(?,?,?,?,?)",
            [(w, ident, s.subject, uid(), now) for ident in ids[:2]],
        )
        cache = lexicon.Catalog()

        def match():
            ctx = access(c, w, s.subject, now)
            return {
                r[0]
                for r in lexicon.select(
                    c, ctx, "谢谢，画稿开窑了", now, s.generation, cache
                )
            }

        assert match() == set(ids[:2])
        c.execute(
            "UPDATE world_settings SET settings=json_set(settings,'$.study.jargon',json('false'))"
        )
        assert match() == set(ids[1:])
        c.execute(
            "UPDATE world_settings SET settings=json_set(settings,'$.study.expression',json('false'))"
        )
        assert match() == {ids[2]}
        people.edit(
            c,
            w,
            people.Edit(
                contact=s.contact,
                revision=access(c, w, s.contact, now).contact["revision"],
                permissions={"learn": {"effect": "deny"}},
            ),
            now,
        )
        assert [r[0] for r in c.execute("SELECT id FROM phrase")] == [ids[2]]


def test_qq_group_wake_collects_only_clean_self_mentions_and_expires_idle_text(tmp_path):
    """Accept a group addressed to the bot without retaining other users' mentions."""
    now = clock()
    target = replace(TARGET, platform="aiocqhttp", bot_account="987654")
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, target, "", "Asia/Shanghai", now - 120)
        learner = learning.Learning(None, None)
        inc = Incoming(
            target,
            "channel:GroupMessage:g",
            "a",
            "访客",
            "g",
            "画室",
            uid(),
            now,
            "画稿开窑了",
            mentions=(target.bot_account,),
        )
        s = people.ingest(c, inc)
        options = access(c, w, s.subject, now).config.study
        for unsafe in (
            replace(inc, mentions=(target.bot_account, "123456")),
            replace(inc, text="@群友 画稿开窑了"),
            replace(inc, quoted=True),
        ):
            learner.collect(s, unsafe, options)
        assert not learner.samples
        learner.collect(s, inc, options)
        assert len(learner.samples) == 1
        learner.expire(now + 86400)
        assert not learner.samples


def test_uncertain_jargon_stays_visible_without_model_review(tmp_path):
    """A model cannot approve uncertain senses, which still need human review."""

    async def scenario():
        db = Database(tmp_path)
        await db.open()
        now = clock()
        try:
            world = await db.write(
                lambda c: create_active(c, TARGET, "", "Asia/Shanghai", now - 200)
            )
            await db.write(
                lambda c: (
                    c.execute(
                        """UPDATE world_settings SET settings=json_set(settings,
                    '$.study.review','model','$.study.expression',json('false'))"""
                    ).rowcount
                )
            )
            calls = []

            class Local:
                async def run(self, world, slot, data, **kw):
                    await db.read(kw["check"])
                    calls.append(slot)
                    return {
                        "senses": [
                            {
                                "meaning": "发布新图",
                                "refs": ["m0", "m1"],
                                "status": "uncertain",
                            }
                        ]
                    }

            scope, _ = await db.write(lambda c: _ingest(c, "今晚开窑", now))
            await learning.Learning(db, Local()).learn(
                scope,
                [
                    learning.Sample(scope.subject, "1", now - 120, "明天「开窑」"),
                    learning.Sample(scope.subject, "2", now, "刚刚开窑"),
                ],
            )
            assert calls == ["jargon"]
            result = await db.read(
                lambda c: views.library(c, world, "phrases", views.ListQuery())
            )
            assert result["summary"]["pending_jargon"] == 1
        finally:
            await db.close()

    asyncio.run(scenario())


def test_review_is_atomic_and_changes_immediately_affect_recall(tmp_path):
    """Reject stale bulk edits and remove corrected or expired words from a hot cache."""
    now = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", now - 120)
        s, inc = _ingest(c, "今晚画稿能开窑吗", now)

        def phrase(meaning, cue):
            return learning.Phrase(
                audience=s.audience,
                kind="jargon",
                term="开窑",
                meaning=meaning,
                triggers=[cue],
                expires=now + 60,
            )

        ids = [
            learning.save(c, w, phrase("发布新画", "画稿"), now),
            learning.save(c, w, phrase("查看游戏抽取结果", "游戏"), now),
        ]
        cache = lexicon.Catalog()

        def select(t, at=now):
            return [
                entry[2]["meaning"]
                for entry in lexicon.select(
                    c, access(c, w, s.subject, at), t, at, s.generation, cache
                )
            ]

        assert not select(inc.text)
        stale = learning.ReviewBatch(
            items=[{"id": ids[0], "revision": 1}, {"id": ids[1], "revision": 2}],
            action="accept",
        )
        with pytest.raises(Conflict):
            learning.review(c, w, stale, now)
        assert value(c, "SELECT count(*) FROM phrase WHERE state='pending'") == 2
        stale.items[1].revision = 1
        learning.review(c, w, stale, now)
        assert not select("开窑")
        assert select(inc.text) == ["发布新画"]
        t = conversation.prepare(c, s, inc, Prompts(), now=now)
        assert t and "发布新画" in conversation.inject(
            c, t, "demo", "local", now, catalog=cache
        )
        page = views.library(c, w, "phrases", views.ListQuery(q="发布新画"))
        assert page["summary"]["hits"] == 1 and page["items"][0]["review"] == "human"
        edit = phrase("公开新作品", "画稿")
        edit.id, edit.revision, edit.state, edit.confidence = ids[0], 2, "use", 0.95
        learning.save(c, w, edit, now)
        assert select(inc.text) == ["公开新作品"] and not select(inc.text, now + 61)
        other, _ = _ingest(c, inc.text, now + 2, "b")
        assert not lexicon.select(
            c, access(c, w, other.subject, now), inc.text, now, other.generation, cache
        )


def test_negative_context_overrides_literal_style_triggers_and_jargon_exclusions(tmp_path):
    """A negated success must not prompt celebration, even with a literal match."""
    now = clock()
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = create_active(c, TARGET, "", "Asia/Shanghai", now)
        s, _ = _ingest(c, "开窑成功了", now)
        ctx = access(c, w, s.subject, now)
        for kind, term, meaning, avoid in (
            ("expression", "成功", "轻快地祝贺", ""),
            ("jargon", "开窑", "发布新画", "泥、陶"),
        ):
            learning.save(
                c,
                w,
                learning.Phrase(
                    audience=s.audience,
                    kind=kind,
                    term=term,
                    meaning=meaning,
                    state="use",
                    confidence=0.9,
                    triggers=[term],
                    avoid=avoid,
                ),
                now,
            )
        assert len(lexicon.select(c, ctx, "开窑成功了", now, s.generation)) == 2
        assert not lexicon.select(c, ctx, "这回陶杯开窑没成功", now, s.generation)


@pytest.mark.parametrize("automatic", [False, True])
def test_learning_is_scoped_and_never_overwrites_a_human_decision(tmp_path, automatic):
    """Queue evidence first, keep uncertain items pending and respect source withdrawal."""

    async def scenario():
        db = Database(tmp_path)
        await db.open()
        now = clock()
        try:
            w = await db.write(
                lambda c: create_active(c, TARGET, "", "Asia/Shanghai", now - 200)
            )
            if automatic:
                await db.write(
                    lambda c: (
                        c.execute(
                            """UPDATE world_settings SET settings=json_set(settings,'$.study.review','model') WHERE world_id=?""",
                            (w,),
                        ).rowcount
                    )
                )

            class Local:
                async def run(self, world, slot, data, **kw):
                    await db.read(kw["check"])
                    if slot == "expression":
                        output = {
                            "items": [
                                {
                                    "refs": ["m0", "m1", "m2"],
                                    "situation": "完成作品",
                                    "style": "用烧陶比喻交稿",
                                    "avoid": "正式场合",
                                    "triggers": ["交稿"],
                                }
                            ]
                        }
                    elif slot == "jargon":
                        assert data["term"] == "开窑"
                        output = {
                            "senses": [
                                {
                                    "meaning": "公开作品",
                                    "refs": ["m0", "m2"],
                                    "status": "tentative",
                                }
                            ]
                        }
                    else:
                        assert slot == "learning_review" and automatic
                        first = await db.read(
                            lambda c: value(
                                c, "SELECT id FROM phrase WHERE kind='expression'"
                            )
                        )
                        await db.write(
                            lambda c: learning.review(
                                c,
                                w,
                                learning.ReviewBatch(
                                    items=[{"id": first, "revision": 1}], action="reject"
                                ),
                                now,
                            )
                        )
                        output = {
                            "items": [
                                {
                                    "ref": key,
                                    "decision": "use",
                                    "reason": "语境一致",
                                    "confidence": 0.91,
                                }
                                for key, _ in data["candidates"]
                            ]
                        }
                    return parse(slot, pack(output), data)

            learner = learning.Learning(db, Local())
            entries = []
            for i, text in enumerate(
                (
                    "宣布今天「开窑」",
                    "交稿完了好轻松",
                    "这套新图也开窑了",
                    "还剩几张稿子",
                    "成品比预期好看",
                    "明天再整理画稿",
                )
            ):
                scope, inc = await db.write(
                    lambda c, x=text, t=now - 170 + i * 33: _ingest(c, x, t)
                )
                opts = await db.read(
                    lambda c, s=scope: access(c, w, s.subject, now).config.study
                )
                entries = learner.collect(scope, inc, opts)
            assert len(entries) == 6
            await learner.learn(scope, entries)
            result = await db.read(
                lambda c: views.library(c, w, "phrases", views.ListQuery())
            )
            assert result["summary"]["pending"] == (0 if automatic else 2)
            assert result["summary"]["pending_expression"] == int(not automatic)
            assert result["summary"]["pending_jargon"] == int(not automatic)
            states = {r["kind"]: r["state"] for r in result["items"]}
            assert states == (
                {"expression": "disabled", "jargon": "use"}
                if automatic
                else {"expression": "pending", "jargon": "pending"}
            )
            assert "宣布今天" not in pack(result)

            # A source withdrawal invalidates auto-derived candidates, preserving human decisions.
            def check_withdrawal(c):
                c.execute("SAVEPOINT check_source")
                if not automatic:
                    c.execute("UPDATE phrase SET expires_at=? WHERE kind='jargon'", (now,))
                    cfg = access(c, w, scope.subject, now).config
                    counts = lexicon.summary(c, w, cfg, now)
                    assert counts["pending_expression"] == counts["pending"] == 1
                    assert counts["pending_jargon"] == 0
                conversation.retract(c, (entries[0].fingerprint,))
                remaining = [
                    tuple(row) for row in c.execute("SELECT kind,state FROM phrase")
                ]
                assert remaining == ([("expression", "disabled")] if automatic else [])
                # Exercise the separate consent revocation against the same original rows.
                c.execute("ROLLBACK TO check_source")
                c.execute("RELEASE check_source")

            await db.write(check_withdrawal)
            await db.write(
                lambda c: people.consent(c, w, scope.subject, "learn", False, now)
            )
            assert await db.read(lambda c: value(c, "SELECT count(*) FROM phrase")) == 0
        finally:
            await db.close()

    asyncio.run(scenario())
