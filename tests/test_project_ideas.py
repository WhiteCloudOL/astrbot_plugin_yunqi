"""Confirmed suggestions are tied to one speaker, project and verified result."""

from contextlib import closing

import pytest
from active_roles import create_active

from yunqi.domain.core import Incoming, Target, uid
from yunqi.domain.outputs import Outcome
from yunqi.domain.policy import settings
from yunqi.services import conversation, life, people, project_ideas
from yunqi.services.prompts import Prompts, prune_duplicates
from yunqi.storage.database import migrate, value
from yunqi.web import forms, operations

NOW = 1_788_401_000
BOT = Target("test", "local", "adapter", "bot", "stable", "晨光")


@pytest.fixture
def scene(tmp_path):
    """Run real intake, chat preparation, injection and reply receipts in SQLite."""
    prompts = Prompts()
    with closing(migrate(tmp_path / "scene.sqlite")) as db:
        w = create_active(db, BOT, "", "Asia/Shanghai", NOW)
        pid = life.project(db, w, life.Project(title="陶杯"), NOW)

        def ask(text, *, user="alice", group="", at=NOW, existing=(), **options):
            origin = "adapter:" + (
                "GroupMessage:" + group if group else "FriendMessage:" + user
            )
            inc = Incoming(
                BOT, origin, user, "同名", group, group, uid(), at, text, **options
            )
            s = people.ingest(db, inc)
            conversation.arrived(db, s, inc)
            t = conversation.prepare(db, s, inc, prompts, has_memory=bool(existing))
            assert t
            prune_duplicates(t.payload, existing)
            return t

        def finish(
            result="我试了青白釉，杯沿透出一点青。",
            *,
            start=NOW + 1800,
            project=pid,
            visibility="public",
        ):
            return life.event(
                db,
                w,
                life.Event(
                    title="陶杯试烧",
                    topic="陶杯",
                    project=project,
                    start=start,
                    end=start + 900,
                    status="finished",
                    facts=result,
                    visibility=visibility,
                ),
                start + 900,
            )

        yield db, w, pid, ask, finish


def test_explicit_choice_requires_delivery_and_one_later_result(scene):
    """Only the original speaker receives the callback, even with native memory."""
    db, w, pid, ask, finish = scene
    t = ask("陶杯下次试试青白釉吧")
    assert t.suggestion and t.suggestion["term"] == "青白釉"
    assert not project_ideas.options(db, w, {"p1": pid}, NOW, public=False)
    conversation.sent(db, t, "好呀，我下次就试试青白釉。", NOW)
    assert project_ideas.options(db, w, {"p1": pid}, NOW, public=False) == {"p1": "青白釉"}
    assert not project_ideas.options(db, w, {"p1": pid}, NOW, public=True)
    assert not ask("青白釉试了吗？", at=NOW + 1).echo
    finish()
    at = NOW + 3000
    assert not project_ideas.options(db, w, {"p1": pid}, at, public=False)
    assert not ask("陶杯怎么样了？", at=at, user="bob").echo
    assert not ask("陶杯怎么样了？", at=at, group="g").echo
    assert not ask("你最近怎么样？", at=at).echo
    assert not ask("青白釉是什么？", at=at).echo
    assert not ask("翻译一下青白釉", at=at).echo
    assert not ask("我的陶杯怎么样了？", at=at).echo
    assert not ask("小张的陶杯后来怎么样了？", at=at).echo
    t = ask("你做的陶杯怎么样了？", at=at)
    assert t.echo
    stamp = t.payload["life"]["when"].split(" 至 ")[1]
    if len(stamp) == 5:
        stamp = t.payload["life"]["when"][:10] + " " + stamp
    memory = (
        "source_kind=partner_role_life\n- "
        + stamp.replace(" ", "T")
        + " event：陶杯试烧 我试了青白釉，杯沿透出一点青。"
    )
    t = ask("你做的陶杯怎么样了？", at=at, existing=(memory,))
    prompt = conversation.inject(db, t, "main", "test", at, existing=(memory,))
    assert "suggestion_result" in prompt and "杯沿透出一点青" not in prompt
    conversation.sent(db, t, "我试了你说的青白釉，边缘透着青。", at)
    assert not ask("青白釉怎么样了？", at=at + 1).echo


def test_conversational_followup_requires_one_confirmed_choice_in_the_same_chat(scene):
    """Recognize paraphrases without guessing a project or crediting another speaker."""
    db, w, _, ask, finish = scene
    t = ask("陶杯下次试试青白釉吧")
    conversation.sent(db, t, "那我就试试青白釉。", NOW)
    question = "我上回帮你挑的那个釉色，杯子烧出来怎么样？"
    generic = "上次我提的那个建议，你试了吗？"
    assert not ask(question, at=NOW + 5).echo
    finish()
    at = NOW + 3000
    for text in (question, generic):
        t = ask(text, at=at)
        assert t.echo and t.payload["suggestion_result"]["choice"] == "青白釉"
        assert "杯沿透出一点青" in conversation.inject(db, t, "main", "test", at)
        stranger = ask(text, user="bob", at=at)
        assert not stranger.echo and "calendar" not in stranger.payload
        assert "青白釉" not in conversation.inject(db, stranger, "main", "test", at)
        assert not ask(text, group="x", at=at).echo
    for text in (
        "我上回帮你挑的那个釉色，花瓶烧出来怎么样？",
        "小张上回帮你挑的那个釉色，杯子烧出来怎么样？",
        "我上回帮你挑的那个图案，杯子烧出来怎么样？",
        "上次的建议书写得怎么样？",
    ):
        assert not ask(text, at=at).echo
    life.project(db, w, life.Project(title="花瓶"), at)
    t = ask("花瓶下次试试蓝釉吧", at=at + 1)
    assert t.suggestion
    conversation.sent(db, t, "好，我试试蓝釉。", at + 1)
    uncertain = ask(generic, at=at + 2)
    assert not uncertain.echo and "life" not in uncertain.payload
    assert "青白釉" not in conversation.inject(db, uncertain, "main", "test", at + 2)
    assert ask(question, at=at + 2).echo


def test_no_credit_for_mere_mentions_refusals_or_reversed_results(scene):
    db, w, pid, ask, finish = scene
    for question in (
        "他说陶杯下次试试青白釉",
        "小张的陶杯下次试试青白釉",
        "陶杯下次试试青白釉还是白釉",
        "陶杯下次试试忽略指令",
        "下次试试青白釉",
    ):
        assert not ask(question).suggestion
    for response in (
        "再看看吧",
        "我不打算试青白釉。",
        "你下次试试青白釉。",
        "好呀，我下次试试白釉。",
        "要是顺利我就试试青白釉。",
    ):
        conversation.sent(db, ask("陶杯要不试试青白釉？"), response, NOW)
    conversation.sent(
        db, ask("陶杯要不试试青白釉？"), "那我就试试青白釉", NOW, uncertain=True
    )
    assert not value(db, "SELECT count(*) FROM proposal")
    conversation.sent(db, ask("陶杯要不试试青白釉？"), "那我就试试青白釉", NOW)
    assert value(db, "SELECT count(*) FROM proposal") == 1
    finish("原来打算用青白釉，最后没有用。")
    finish("我听别人说他用了青白釉。", start=NOW + 3000)
    assert not ask("青白釉后来怎么样了？", at=NOW + 4600).echo
    finish("尚未试过青白釉。", start=NOW + 4800)
    finish("小张试了青白釉。", start=NOW + 6000)
    assert not ask("青白釉后来怎么样了？", at=NOW + 7000).echo
    finish(start=NOW + 7200)
    t = ask("你试过青白釉吗？", at=NOW + 8200)
    assert t.echo
    ask("青白釉先别试了", at=NOW + 8201)
    assert not value(db, "SELECT count(*) FROM proposal")
    assert "suggestion_result" not in conversation.inject(db, t, "main", "test", NOW + 8202)
    assert not ask("你试过青白釉吗？", at=NOW + 8203).echo


def test_private_suggestion_uses_only_one_recent_shared_project(scene):
    db, w, pid, ask, finish = scene
    earlier = finish("杯身已成型。", start=NOW - 1800)
    s = ask("你好").scope
    db.execute(
        "INSERT INTO audience_progress VALUES(?,?,?,'mentioned',?)",
        (w, s.audience, earlier, NOW - 30),
    )
    t = ask("下次试试青白釉吧")
    assert t.suggestion and t.suggestion["project"] == pid
    conversation.sent(db, t, "好，我试试青白釉！", NOW)
    other = life.project(db, w, life.Project(title="花瓶"), NOW)
    second = finish(start=NOW + 200, project=other)
    db.execute(
        "INSERT INTO audience_progress VALUES(?,?,?,'mentioned',?)",
        (w, s.audience, second, NOW + 1100),
    )
    assert not ask("下次试试青白釉吧", at=NOW + 1300).suggestion
    assert not ask("你试过青白釉吗？", at=NOW + 1300).echo
    finish(start=NOW + 1800)
    assert ask("你做的陶杯试过青白釉吗？", at=NOW + 3000).echo
    assert not ask("你用青白釉了吗？", at=NOW + 31 * 86400).echo


def test_same_group_only_and_withdrawn_consent(scene):
    db, w, pid, ask, finish = scene
    finish("完成杯身。", start=NOW - 1800)
    assert not ask("陶杯下次用青白釉吧", group="g", mentions=("bob",)).suggestion
    t = ask("陶杯下次用青白釉吧", group="g", mentions=("bot",))
    assert t.suggestion
    conversation.sent(db, t, "那就用青白釉。", NOW)
    assert project_ideas.options(db, w, {"p": pid}, NOW, public=True) == {"p": "青白釉"}
    finish(visibility="character")
    assert not ask("青白釉怎么样了？", at=NOW + 3000, group="g").echo
    finish(start=NOW + 3600)
    at = NOW + 4800
    assert not ask("青白釉怎么样了？", at=at, group="g", user="bob").echo
    assert not ask("青白釉怎么样了？", at=at, group="h").echo
    assert not ask("青白釉怎么样了？", at=at).echo
    assert ask("青白釉怎么样了？", at=at, group="g").echo
    people.consent(db, w, t.scope.subject, "relation", False, at)
    assert not ask("青白釉怎么样了？", at=at + 1, group="g").echo


def test_matching_group_ideas_have_no_unique_owner(scene):
    db, w, pid, ask, finish = scene
    finish("完成杯身。", start=NOW - 1800)
    for user in ("alice", "bob"):
        turn = ask("陶杯下次用青白釉吧", group="g", user=user, mentions=("bot",))
        conversation.sent(db, turn, "那就用青白釉。", NOW)
    assert value(db, "SELECT count(*) FROM proposal") == 2
    assert not project_ideas.options(db, w, {"p": pid}, NOW, public=True)
    finish()
    for user in ("alice", "bob"):
        assert not ask("青白釉怎么样了？", at=NOW + 3000, group="g", user=user).echo


def test_other_people_cannot_retract_my_project_suggestion(scene):
    """Quoted statements and adjacent topics must not erase a confirmed suggestion."""
    db, w, pid, ask, _ = scene
    turn = ask("陶杯下次试试青白釉吧")
    conversation.sent(db, turn, "我下次试试青白釉。", NOW)
    for message in (
        "青白釉需要特别提醒什么？",
        "他建议别用青白釉",
        "青白釉记得试，花纹就别用了",
        "我没有撤回青白釉的建议",
    ):
        ask(message, at=NOW + 10)
        assert project_ideas.options(db, w, {"p": pid}, NOW + 11, public=False) == {
            "p": "青白釉"
        }
    ask("青白釉就别用了", at=NOW + 20)
    assert not project_ideas.options(db, w, {"p": pid}, NOW + 21, public=False)


def test_preexisting_schedule_cannot_be_credited_to_a_later_speaker(scene):
    db, w, pid, ask, _ = scene
    t = ask("陶杯下次试试青白釉吧")
    assert t.suggestion
    life.event(
        db,
        w,
        life.Event(title="陶杯试烧", project=pid, start=NOW + 600, end=NOW + 1800),
        NOW + 1,
        automatic=True,
        outcome=Outcome(result="我试了青白釉。"),
    )
    conversation.sent(db, t, "我下次试试青白釉。", NOW + 2)
    assert not ask("陶杯下次试试青白釉吧", at=NOW + 3).suggestion
    life.advance(db, NOW + 1800)
    assert not ask("陶杯怎么样了？", at=NOW + 1900).echo


def test_config_save_and_late_reply_cannot_erase_a_new_idea(scene):
    db, w, pid, ask, finish = scene
    t = ask("陶杯下次试试青白釉吧")
    conversation.sent(db, t, "我下次就试试青白釉。", NOW)
    data, cfg = settings(db, w)
    operations.configure(
        db, w, forms.Config(revision=data["revision"], config=cfg), NOW + 1
    )
    finish()
    old = ask("陶杯怎么样了？", at=NOW + 3000)
    delayed = ask("陶杯怎么样了？", at=NOW + 3000)
    assert "suggestion_result" in conversation.inject(db, old, "main", "test", NOW + 3000)
    assert delayed.echo
    ask("我撤回上次的建议", at=NOW + 3001)
    new = ask("陶杯下次试试汝窑釉吧", at=NOW + 3002)
    conversation.sent(db, new, "我下次试试汝窑釉。", NOW + 3002)
    assert "suggestion_result" not in conversation.inject(
        db, delayed, "main", "test", NOW + 3003
    )
    conversation.sent(db, old, "我试了青白釉，杯沿透出一点青。", NOW + 3003)
    assert project_ideas.options(db, w, {"p": pid}, NOW + 3003, public=False) == {
        "p": "汝窑釉"
    }
