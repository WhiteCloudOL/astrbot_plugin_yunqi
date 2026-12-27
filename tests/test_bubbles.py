"""Small regressions for message integrity, pacing boundaries and speech eligibility."""

from astrbot.api.message_components import Plain

from yunqi.domain.bubbles import speech_safe, split_text
from yunqi.domain.delivery import Output
from yunqi.domain.segments import compose


def test_only_intended_boundaries_consume_whitespace():
    """Protect adjacent dialogue, control cues and the long tail beyond a plan's cap."""
    lead = "早啊"
    middle = "[语气:开心]\n\n我刚睡醒，感觉脑袋还没开机。"
    tail = "早饭正在炉子上。\n\n要不要也来一份？"
    text = "\n\n".join((lead, middle, tail))
    assert split_text(text, limit=3, omit_period=False) == [lead, middle, tail]
    assert split_text("啊？真的假的，我刚才完全没注意到") == [
        "啊？真的假的，我刚才完全没注意到"
    ]
    assert split_text(text, literals=("正在炉子上",)) == [text]
    assert split_text("我先去吃早饭了。\n\n明天也一起吧！") == [
        "我先去吃早饭了",
        "明天也一起吧！",
    ]


def test_single_line_breaks_respect_complete_bubbles_and_quoted_content():
    """Explicit single newlines are boundaries outside protected structures."""
    first = "刚把今天的事情整理好了"
    second = "接下来可以陪你聊会儿"
    for separator in ("\n", "\r\n"):
        text = first + separator + second
        assert split_text(text, mode="smart") == [first, second]
        assert split_text(text, mode="off") == [text]
    quote = "她说：“里面有两行。\n别把这一段话拆开。”"
    assert split_text(quote + "\n" + second, mode="smart") == [quote, second]
    quote = '她写道："Don’t worry (yet.\nWe can wait."'
    assert split_text(quote + "\n" + second, mode="smart") == [quote, second]
    code = "```py\nprint('hello')\nprint('world')\n```"
    assert split_text(code, mode="smart") == [code]
    assert split_text("嗯\n" + second, mode="smart") == ["嗯\n" + second]


def test_over_limit_messages_merge_neighboring_lines_evenly():
    """The cap distributes complete adjacent messages without a disproportionate tail."""
    lines = [f"第{i}项完整说明需要保留这一行的信息。" for i in range(9)]
    text = "\n".join(lines)
    parts = split_text(text, mode="smart", maximum=400, limit=3, omit_period=False)
    assert len(parts) == 3
    assert "\n".join(parts) == text
    assert [len(part.splitlines()) for part in parts] == [3, 3, 3]


def test_bounded_fallback_never_rewrites_content():
    """An oversized paragraph may split at sentence boundaries but never by slicing words."""
    sentence = "我今天终于把那只带星星的杯子拿回来了。"
    reply = sentence * 6
    assert split_text(reply, maximum=30) == [reply]
    parts = split_text(reply, maximum=30, long_text="sentences", limit=3, omit_period=False)
    assert 1 < len(parts) <= 3 and "".join(parts) == reply
    assert all(part.endswith("。") for part in parts)
    assert split_text(reply, mode="smart") == [reply]
    assert split_text("今天终于出门了。", mode="host") == ["今天终于出门了。"]
    assert split_text("今天终于出门了。", mode="off") == ["今天终于出门了。"]


def test_detailed_prose_keeps_paragraphs_and_the_complete_tail():
    """A long explanation may use several bubbles without losing protected content."""
    paragraph = "这个机制需要先理解资源生成、世界区域和活动范围之间的关系。" * 4
    reply = "\n\n".join(paragraph + f"第{i}段。" for i in range(1, 6))
    options = Output(limit=4)
    for scene in ("private", "serious", "long"):
        parts = compose([Plain(reply)], options, scene=scene)
        assert len(parts) == 4
        assert "\n\n".join(part.spoken.visible for part in parts) == reply
    kept = compose([Plain(reply)], Output(long_text="keep"), scene="long")
    assert [part.spoken.visible for part in kept] == [reply]
    code = reply + "\n\n```py\nprint('complete')\n```"
    assert [
        part.spoken.visible for part in compose([Plain(code)], options, scene="serious")
    ] == [code]
    short = "怎么可能忘嘛？你当然还是我的主人"
    assert [part.spoken.visible for part in compose([Plain(short)], options)] == [short]


def test_protected_blocks_and_identifiers_stay_out_of_speech():
    """Links, technical blocks, quotations and punctuation survive local processing."""
    link = "https://example.com/a.b?v=1.2.3&flag=1"
    reply = f"我觉得你可以试试这个\n\n{link}\n\n里面第二个方法应该就能解决。"
    assert split_text(reply)[1] == link
    quote = "他说：“原来是这样！\n\n那我明天也去看看。”"
    assert split_text(quote + "\n\n后来我们一起去了。")[0] == quote
    for block in (
        "```py\nprint('ok')\n\nprint('!')\n```",
        "$$\na^2+b^2\n\n=c^2\n$$",
        "1. 第一个操作\n\n2. 第二个操作",
        "邮箱是 a.b@example.com。",
        "文件在 C:\\资料\\手账.txt。",
        "服务地址为 10.0.0.1。",
        "[语气:温柔]只是试一下。",
        "验证码为 123456。",
        link,
    ):
        assert split_text(block, mode="rules", minimum=1) == [block]
        assert not speech_safe(block)
    assert speech_safe("我今天终于把杯子做好啦！")


def test_common_message_rules_ignore_legacy_scene_overrides(tmp_path):
    """Scene overrides cannot change segmentation, but may still change speech."""
    from contextlib import closing

    from yunqi.domain.core import pack
    from yunqi.services.output_settings import resolve
    from yunqi.storage.database import migrate

    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        c.execute(
            "INSERT INTO delivery_settings VALUES('global','all',NULL,NULL,1,?)",
            (pack({"limit": 7, "omit_period": True, "chance": 20}),),
        )
        c.execute(
            "INSERT INTO delivery_settings VALUES('global','air',NULL,NULL,1,?)",
            (
                pack(
                    {
                        "limit": 2,
                        "omit_period": False,
                        "chance": 8,
                        "prompts": {"air": "old"},
                    }
                ),
            ),
        )
        common = resolve(c, "all", level="global").options
        air = resolve(c, "air", level="global").options
        assert common.limit == air.limit == 7
        assert common.omit_period and air.omit_period
        assert common.chance == 20 and air.chance == 8


def test_message_preview_uses_deterministic_timing_and_preserves_code():
    """Slider changes use delivery rules without scheduling a real message."""
    import asyncio

    from yunqi.web import control, forms

    def preview(text, **policy):
        request = forms.Envelope(
            params={
                "sample": text,
                "policy": {"low": 0.5, "high": 1.5, "omit_period": False, **policy},
                "energy": 50,
            }
        )
        return asyncio.run(control.call(None, "output_preview", request))["parts"]

    intro = "小杯子画好了。"
    follow = "窗外的光落在杯沿，看起来有一点像雨后的天空。"
    sample = intro + "\n\n" + follow
    parts = preview(sample, limit=2, cps=10)
    assert [p["text"] for p in parts] == [intro, follow]
    assert [p["delay"] for p in parts] == [0, 1 + (len(follow) - 12) / 10]
    assert preview(sample, limit=2, cps=50)[1]["delay"] < parts[1]["delay"]
    assert len(preview(sample, limit=1)) == 1
    code = "```py\nprint(1)\n\nprint(2)\n```"
    assert [p["text"] for p in preview(code)] == [code]
