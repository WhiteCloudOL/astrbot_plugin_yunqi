"""Resolve the audience of a group turn independently of the last person to speak."""

from __future__ import annotations

import re

from .core import Row

PUBLIC = re.compile(
    r"(?:^|[，,。!！?？\s])(?:大家|大伙|各位|群友|群里有|你们(?:有|觉得|看|都|呢)|请问下?群|有没有人|"
    r"有人.{0,20}(?:吗|嘛|没|[?？])|谁(?:有|会|知道|能))"
)
REPORTED = re.compile(
    r"(?:大家|大伙|各位|群友)(?:刚才|之前|上次|昨天|刚刚|都)?"
    r"(?:说|聊|提|发|推荐|讨论|讲)(?:过)?的.{0,28}你(?!们)"
)
RESET = re.compile(r"换个话题|说点别的|另外问|话说回来|对了[，, ]|另一个问题")
CONTINUATION = re.compile(
    r"你(?!们)|等我|刚才|刚刚说|到时候|回头|发给|不是说|^(?:那|还|只|等|没|就|才|再|但|我这|因为|所以)|^\d{1,4}[吗嘛么呢?？]?$"
)
PEER = {"peer", "peer_followup", "peer_answer"}


def thread_message(row: list) -> Row:
    """Decode a transient turn identically for the judge and the reply writer."""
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
        open_floor = "all" in mentioned or (
            PUBLIC.search(text) and not REPORTED.search(text)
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
        elif RESET.search(text):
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
        previous = user
