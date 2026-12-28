"""Group reply selection must respect the people actually speaking to each other."""

from yunqi.domain.group_turns import mark_audience, reply_choices


def _turn(index: int, author: str, text: str, **metadata) -> dict:
    return {
        "ref": f"m{index}",
        "sender": {"user_id": author, "nickname": "同名"},
        "text": text,
        "role": "user",
        "window": "current",
        "seconds_from_window": index * 4,
        **metadata,
    }


def test_a_side_reaction_does_not_retarget_a_peers_answer_or_extend_its_lifetime():
    first = _turn(0, "A", "你多大来着？", mentioned_user_ids=["B"])
    for line in ("哈哈", "😂", "[吃瓜]"):
        answer = _turn(2, "B", "18呀，你呢？")
        turns = [first, _turn(1, "C", line), answer]
        mark_audience(turns, "bot")
        assert answer.get("address") == "peer_answer", line
        assert "m2" not in reply_choices({"thread": turns})[1]

    # A reaction cannot restart the timer or carry a pair across a real topic change.
    for interruption, at in (("哈哈", 46), ("大家周末都去哪玩？", 8)):
        latest = _turn(2, "B", "我准备去公园", seconds_from_window=at)
        mark_audience([first, _turn(1, "C", interruption), latest], "bot")
        assert not latest.get("address")


def test_reporting_a_group_conversation_does_not_reopen_a_direct_exchange():
    for line in (
        "大家都说你十八了",
        "大家刚才说的那件事你知道吗？",
        "群里有你发的照片吗？",
        "对了，你之前说的那本书呢？",
    ):
        followup = _turn(1, "A", line)
        mark_audience([_turn(0, "A", "在吗", reply_to_user_id="B"), followup], "bot")
        assert followup.get("address") == "peer_followup", line


def test_an_invitation_or_a_question_for_the_role_takes_precedence_over_an_old_pair():
    anchor = _turn(0, "A", "你今天画画吗", mentioned_user_ids=["B"])
    for text in (
        "今晚有人一起画速写吗？",
        "这周末大家有空吗",
        "你们还想继续吗？",
        "有人说一下这道题怎么做吗？",
        "大家说说你最喜欢的颜色吧",
        "各位推荐一下你常用的笔吧",
        "群里有没有人会修相机？",
        "你们有推荐的备用机吗？",
        "大家都说你画得好。今晚有人想一起练习吗？",
    ):
        invite = _turn(1, "A", text)
        mark_audience([anchor, invite], "bot")
        assert invite.get("address") == "public", text
    for metadata in ({"mentioned_user_ids": ["bot"]}, {"reply_to": "h0"}):
        bot = _turn(1, "bot", "还在画画吗？", role="assistant", ref="h0")
        question = _turn(2, "B", "小栖，你觉得呢？", **metadata)
        turns = [anchor, bot, question]
        mark_audience(turns, "bot")
        assert question["address"] == "self"
        assert reply_choices({"thread": turns})[1] == ["m2"]
