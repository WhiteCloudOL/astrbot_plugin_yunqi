"""Guard voice-only controls, clean fallback and choice of the spoken bubble."""

from astrbot.api.message_components import Plain

from yunqi.domain.delivery import Output
from yunqi.domain.expression import Spoken, parse_speech, score_speech, tone_guidance
from yunqi.domain.segments import compose


def test_local_and_overall_tones_never_overlap():
    caps = {"dynamic_tone": True, "mode": "free", "tags": ["[轻笑]", "(laughs)"]}
    text = "[语气:开心](laughs)做好啦！[语气:轻声][轻笑]耳朵有点歪……"
    assert parse_speech(text, caps) == Spoken("做好啦！耳朵有点歪……", text)
    assert parse_speech(
        "[语气:慢][语气:轻声]你来啦[语气:轻声]早呀[语气:快]", caps
    ) == Spoken("你来啦早呀", "你来啦早呀", "轻声")
    assert parse_speech(text) == Spoken("做好啦！耳朵有点歪……", "做好啦！耳朵有点歪……")
    assert not parse_speech("[轻笑][语气:温柔]", caps).speech


def test_fixed_voice_and_literal_markup():
    caps = {
        "dynamic_tone": True,
        "mode": "fixed",
        "styles": ["calm"],
        "tags": ["[停顿]"],
        "prompt_tags": ["[耳语]", "[停顿]"],
    }
    text = "[语气:开心]（开心地）[耳语]早呀！[语气:calm][停顿]慢慢来。"
    assert parse_speech(text, caps) == Spoken(
        "早呀！慢慢来。", "早呀！[语气:calm][停顿]慢慢来。"
    )
    rule = tone_guidance(caps)
    assert "[语气:calm]" in rule and "[停顿]" in rule and "[耳语]" not in rule
    caps["dynamic_tone"] = False
    assert tone_guidance(caps) == ""
    assert parse_speech(text, caps) == Spoken("早呀！慢慢来。", "早呀！慢慢来。")
    example = "（第二版）`[停顿]` [轻笑](https://example.test)\n```\n[语气:慢]\n```"
    assert (
        parse_speech("（轻声）[语气:温柔]（笑）语音来了。语音已发送\n" + example).visible
        == "语音来了。\n" + example
    )
    assert score_speech(parse_speech(example)) <= 0


def test_bubble_choice_favors_the_story():
    for bubbles in (
        ["我给你说个事", "今天那个杯子终于做好了！", "但是左耳好像有点歪……"],
        ["早啊", "我刚睡醒，感觉脑袋还没开机"],
    ):
        scores = [score_speech(parse_speech(bubble)) for bubble in bubbles]
        assert scores[1] > max(0, *scores[:1], *scores[2:])
    assert score_speech(parse_speech("今天的验证码是 123456")) <= 0


def test_delivery_echoes_are_not_history_or_speech_and_examples_remain_literal():
    """Discard echoed instructions before line splitting, without interpreting examples."""
    options = Output(mode="smart")
    prompt = options.prompt("private", selected=True)
    body = "刚把我的新杯子拿回来了"
    echo = prompt + "\n" + body
    assert parse_speech(echo) == Spoken(body, body)
    assert not parse_speech("<yunqi_message_format>\n这段提示没有闭合").visible
    assert parse_speech("只举例 <yunqi_message_format> 这个标签").visible.endswith(
        "这个标签"
    )
    assert [p.visible for p in compose([Plain(echo)], options)] == [body]
    assert not compose([Plain(prompt)], options)
    examples = (
        "`<yunqi_split/>` [分段](https://example.test) \\[分段] “【分段】”\n"
        "    <yunqi_bubble/>\n```xml\n" + prompt + "\n<yunqi_break/>\n```"
    )
    assert parse_speech(examples).visible == examples
    assert [p.visible for p in compose([Plain(examples)], options)] == [examples]


def test_explicit_markers_obey_regular_paragraph_and_message_limits():
    """Old control markers should not glue sentences together or override the user's cap."""
    first = "刚把我的新杯子拿回来了"
    second = "花纹比我预想的浅一点"
    for marker in ("<yunqi_split/>", "[分段]", "【气泡分隔】", "<yunqi_break/>"):
        line = Plain(first + marker + second)
        assert [p.visible for p in compose([line], Output(mode="smart"))] == [first, second]
        for options in (Output(mode="off"), Output(limit=1), Output(minimum=25)):
            assert [p.visible for p in compose([line], options)] == [
                first + "\n\n" + second
            ]
