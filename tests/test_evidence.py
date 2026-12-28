"""Regression coverage for model evidence and conversation-local authorship."""

from contextlib import closing

import pytest
from active_roles import create_active

from yunqi.domain import evidence
from yunqi.domain.core import Incoming, Problem, Target, pack, uid
from yunqi.domain.outputs import parse
from yunqi.services import people, profile_learning
from yunqi.storage.database import migrate


def test_pairing_retains_real_ids_instead_of_using_row_positions():
    """The model must cite a real milestone and a separate piece of evidence."""
    source = {
        "milestones": [["p8", "画完杯子"], ["p2", "取回手账"]],
        "evidence": [["m3", "已发送的回答", "杯子画好了"], ["m8", "对方回复", "好看"]],
    }
    named = evidence.named_inputs("progress", source)
    assert named["milestones"][0] == {"ref": "p8", "topic": "画完杯子"}
    item = {"milestone": {"ref": "p8"}, "ref": "m3：杯子画好了", "state": "mentioned"}
    for data in (source, named):
        assert parse("progress", pack({"items": [item]}), data) == {
            "items": [{"milestone": "p8", "ref": "m3", "state": "mentioned"}]
        }
        for bad in ("m1", "m8：杯子画好了", "m3 / m8", "p8", None):
            with pytest.raises(Problem):
                parse("progress", pack({"items": [{**item, "ref": bad}]}), data)
    with pytest.raises(ValueError):
        evidence.references([["m3", "第一人"], {"ref": "m3", "text": "其他人"}])
    with pytest.raises(ValueError):
        evidence.references([{"ref": "m3 m8", "text": "两条混在一起"}])


def test_references_are_never_completed_or_silently_shortened():
    """Formatting can vary, but a missing or unverified source cannot support an action."""
    events = {"events": [["e0", "试了新釉"], ["e2", "陶杯出窑"]]}
    assert parse("diary", pack({"text": "陶杯出窑了", "refs": "【e2】"}), events)[
        "refs"
    ] == ["e2"]
    for refs in ([], "", ["e2", "e1"], [{"ref": "e0", "text": "陶杯出窑"}]):
        with pytest.raises(Problem):
            parse("diary", pack({"text": "陶杯出窑了", "refs": refs}), events)
    request = {"action": "propose", "condition": "明天", "topic": "看成品", "ref": None}
    turns = {"turns": [["m1", "本人", "明天给我看看成品"]]}
    with pytest.raises(Problem):
        parse("commitment", pack(request), turns)


def test_review_does_not_promote_candidates_with_missing_sources():
    """Candidate IDs and message IDs cannot stand in for one another."""
    data = {
        "candidates": [
            ["p0", {"kind": "jargon", "refs": ["m0", "m1"]}],
            ["p2", {"kind": "jargon", "refs": ["m0", "m2"]}],
        ],
        "evidence": [["m0", "今晚开窑了"], ["m2", "开窑发新图"]],
    }
    decision = {"decision": "understand", "confidence": 0.95, "reason": "同一语境"}
    answer = {
        "items": [{**decision, "ref": ref} for ref in ("p0", "p1", "m2", {"ref": "p2"})]
    }
    for payload in (data, evidence.named_inputs("learning_review", data)):
        assert parse("learning_review", pack(answer), payload) == {
            "items": [{**decision, "ref": "p2"}]
        }


def test_profile_writes_check_the_account_behind_each_citation(tmp_path):
    """A repeated nickname and a model's copied label cannot reassign a self-report."""
    target = Target("test", "aiocqhttp", "one", "7", "stable", "小栖")
    now = 1797576000
    with closing(migrate(tmp_path / "profile.sqlite")) as db:
        world = create_active(db, target, "", "Asia/Shanghai", now)
        scopes = [
            people.ingest(
                db,
                Incoming(
                    target, "one:FriendMessage:" + user, user, "同名", "", "", uid(), now
                ),
            )
            for user in ("101", "102")
        ]
        own, other = scopes
        text = "我以前喜欢咖啡。" + "我的日常。" * 50 + "现在改喝乌龙茶了。"
        task = profile_learning.prepare(
            db, own, [(other.subject, "我喜欢咖啡"), (own.subject, text)], False, now
        )
        assert task
        task["data"] = evidence.named_inputs("contact_profile", task["data"])
        turns = task["data"]["turns"]
        assert len(turns) == 1 and turns[0]["text"] == text
        result = {
            "changes": [
                {
                    "field": "interest",
                    "value": ["乌龙茶"],
                    "refs": ["m1"],
                    "confidence": 0.96,
                    "operation": "merge",
                }
            ]
        }
        assert profile_learning.apply(db, other, task, result, now) == 0
        sender = turns[0]["sender"]
        sender["user_id"] = "102"
        assert profile_learning.apply(db, own, task, result, now) == 0
        sender["user_id"] = "101"
        sender["platform_instance"] = "two"
        assert profile_learning.apply(db, own, task, result, now) == 0
        sender["platform_instance"] = "one"
        assert profile_learning.apply(db, own, task, result, now) == 1
        assert people.detail(db, world, own.subject, now)["profile"]["interest"] == [
            "乌龙茶"
        ]
        assert not people.detail(db, world, other.subject, now)["profile"]["interest"]
