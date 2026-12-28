"""Resolve the audience of a group turn independently of the last person to speak."""

from __future__ import annotations

import re

from .core import Row
from .evidence import references

PUBLIC = re.compile(
    r"(?:^|[，,。;；!！?？\s])"
    r"(?:(?:今[天晚早]|明[天晚早]|后天|[这本下]?周[一二三四五六日天末]|现在|等会儿?|待会儿?)"
    r"(?:上午|中午|下午|晚上)?\s*)?(?:还|那)?"
    r"(?P<call>大家|大伙|各位|群友|群里有|你们(?:有|觉得|看|都|呢|想|谁|还[有想要])|请问下?群|有没有人|"
    r"有人(?!说[你过了]|问你|告诉你).{0,20}(?:吗|嘛|没|[?？])|谁(?:有|会|知道|能|想|去|来))"
)
REPORTED = re.compile(
    r"(?:大家|大伙儿?|各位|群友)(?:刚才|之前|上次|昨天|刚刚|都|也){0,2}"
    r"(?:说|聊|提|发|推荐|讨论|讲)(?:[过了的起完][^。;；!！?？\n]{0,28})?\s*你(?!们)"
    r"|群里有(?:没有)?你(?!们)"
)
REACTION = re.compile(
    r"(?:[哈嘿嘻哦噢嗯哇]+|笑死(?:我了|了)?|蹲(?:一个)?|围观|路过|[+＋]1|6{2,}|"
    r"\[(?:笑哭|捂脸|吃瓜)\]|[😂🤣😅🤭👀]{1,3})[～~！!。.，…]*"
)
RESET = re.compile(r"换个话题|说点别的|另外问|话说回来|对了[，, ]|另一个问题")
CONTINUATION = re.compile(
    r"你(?!们)|等我|刚才|刚刚说|到时候|回头|发给|不是说|^(?:那|还|只|等|没|就|才|再|但|我这|因为|所以)|^\d{1,4}[吗嘛么呢?？]?$"
)
PEER = {"peer", "peer_followup", "peer_answer"}
REVIEW_HORIZON = 40


def thread_message(row: list | Row) -> Row:
    """Decode a transient turn identically for the judge and the reply writer."""
    if isinstance(row, dict):
        return row.copy()
    item = dict(
        zip(
            ("ref", "sender", "text", "reply_to", "seconds_from_window", "role", "window"),
            row[:7],
            strict=True,
        )
    )
    for field, data in zip(
        ("mentioned_user_ids", "reply_to_user_id", "address"), row[7:], strict=False
    ):
        if data:
            item[field] = data
    return item


def reply_choices(data: Row) -> tuple[list[Row], list[str]]:
    """Return the visible thread and its eligible IDs in chronological order.

    The bounded context may omit intermediate IDs. A history item, another
    person's conversation or an expired question remains context only.
    """
    turns = [thread_message(row) for row in data["thread"]]
    references(turns)
    rules = data.get("rules", {})
    now = rules.get("跨度秒", 0) + rules.get("距末条秒", 0)
    choices = [
        turn["ref"]
        for turn in turns
        if turn["role"] == "user"
        and turn["window"] == "current"
        and re.fullmatch(r"m[0-9]+", turn["ref"])
        and turn.get("address") not in PEER
        and now - turn["seconds_from_window"] < REVIEW_HORIZON
    ]
    return turns, choices


def mark_audience(turns: list[Row], self_id: str) -> None:
    """Annotate a chronological window in place, without inferring IDs from nicknames.

    A direct exchange survives short interjections. A new public invitation or
    a change of subject ends it. Inferred turns never renew the original timer.
    """
    by_ref = {t["ref"]: t["sender"].get("user_id") for t in turns if t.get("ref")}
    pairs: dict[str, tuple[int, str]] = {}
    previous = ""
    for item in turns:
        if item["role"] == "assistant":
            continue
        user = item.get("sender", {}).get("user_id")
        if not user:
            continue
        text = item["text"].strip()
        at = item["seconds_from_window"]
        mentioned = set(item.get("mentioned_user_ids", ()))
        quote = item.get("reply_to_user_id") or by_ref.get(item.get("reply_to"))
        recipients = (mentioned | {quote}) - {None, "", user, "all", "0"}
        # A reported remark may be followed by a separate open invitation.
        open_floor = "all" in mentioned or any(
            not REPORTED.match(text, call.start("call")) for call in PUBLIC.finditer(text)
        )
        if self_id in recipients:
            pairs.pop(user, None)
            item["address"] = "self"
        elif (
            recipients
            or (item.get("reply_to") == "片段外" and not quote)
            or ("all" not in mentioned and re.match(r"^[@＠]\S+", text))
        ):
            # Structured recipients outrank words like "大家" in a question
            # about the group. A later unaddressed invitation can reopen it.
            peer = next(iter(recipients)) if len(recipients) == 1 else ""
            pairs[user] = (at, peer)
            item["address"] = "peer"
        elif open_floor:
            pairs.pop(user, None)
            item["address"] = "public"
        elif RESET.search(text) and not re.search(r"你(?!们)", text):
            pairs.pop(user, None)
        else:
            anchor = pairs.get(user)
            reverse = pairs.get(previous)
            if (
                anchor
                and 0 <= at - anchor[0] <= 90
                and (
                    (previous == user and at - anchor[0] <= 35 and len(text) <= 36)
                    or CONTINUATION.search(text)
                )
            ):
                item["address"] = "peer_followup"
            elif reverse and reverse[1] == user and 0 <= at - reverse[0] <= 45:
                item["address"] = "peer_answer"
                pairs[user] = (reverse[0], previous)
            else:
                pairs.pop(user, None)
                # A bystander's laugh neither takes over the exchange nor
                # restarts the original recipient's answer window.
                if reverse and previous != user and REACTION.fullmatch(text):
                    continue
        previous = user
