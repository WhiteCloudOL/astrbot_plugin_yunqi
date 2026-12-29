"""Read and update AstrBot's revisioned conversation for verified deliveries."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from datetime import UTC
from typing import TYPE_CHECKING, Any

from astrbot.api import logger
from astrbot.core.db.conversation import ConversationConflictError

from ..domain.core import Row, digest, speaker_identity

if TYPE_CHECKING:
    from astrbot.core.db.po import ConversationRevision

    from ..storage.database import DB, Database

RECENT_WITHDRAWALS = 2048


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Keep only the identity and text of one completed native assistant turn."""

    umo: str
    cid: str
    revision: ConversationRevision
    text: str = field(repr=False)

    def _prefix(self, accepted: str) -> str | None:
        # Bubble boundaries may replace spaces with newlines. Copy only source text.
        if accepted == "":
            return ""
        wanted = "".join(accepted.split())
        if not wanted:
            return None
        offset = 0
        for end, char in enumerate(self.text, 1):
            if char.isspace():
                continue
            if char != wanted[offset]:
                return None
            offset += 1
            if offset == len(wanted):
                return self.text[:end] if self.text[end:].strip() else None
        return None


@dataclass(frozen=True, slots=True)
class ProactiveConversation:
    """Native conversation selected when a proactive delivery begins."""

    umo: str
    cid: str
    persona: str


def _plain(message: dict, text: str) -> bool:
    # The native runner stores a single TextPart. Refuse tool or signed thinking data.
    return message == {"role": "assistant", "content": text} or message == {
        "role": "assistant",
        "content": [{"type": "text", "text": text}],
    }


class HostHistory:
    """Keep native conversation context aligned with confirmed Yunqi submissions."""

    def __init__(self, context: Any) -> None:
        self.context = context
        self._recalls: dict[str, int] = {}

    async def load_recalls(self, db: Database) -> tuple[str, ...]:
        """Restore withdrawal timestamps before accepting any native history.

        Args:
            db: The installation database, including revocations preserved on restore.

        Returns:
            Recent message fingerprints, oldest first, to reject withdrawn quotes.
        """

        def read(c: DB):
            # One timestamp per conversation, independent of message volume.
            # Native conversations may still be selected after long inactivity.
            cutoffs = {
                row["subject"]: row["at"]
                for row in c.execute(
                    "SELECT subject,at FROM revocation WHERE action='history'"
                )
            }
            sources = [
                row["subject"]
                for row in c.execute(
                    "SELECT subject FROM revocation WHERE action='message' ORDER BY at DESC,rowid DESC LIMIT ?",
                    (RECENT_WITHDRAWALS,),
                )
            ]
            return cutoffs, tuple(reversed(sources))

        self._recalls, sources = await db.read(read)
        return sources

    def note_recall(
        self, umo: str, at: int, group_route: tuple[str, ...] = ()
    ) -> tuple[str, ...]:
        """Fence the native conversation and all isolated views of the group.

        Args:
            umo: Original AstrBot conversation.
            at: Local time when the notice reached Yunqi.
            group_route: Verified login and group, if present.

        Returns:
            Opaque keys for durable withdrawal records. No message content is retained.
        """
        keys = (digest("history", umo),)
        if group_route:
            keys += (digest("history", *group_route),)
        for key in keys:
            self._recalls[key] = max(at, self._recalls.get(key, 0))
        return keys

    def group_cutoff(self, adapter: str, account: str, group: str) -> int:
        """Return the last verified withdrawal for this exact group and login."""
        return self._recalls.get(digest("history", adapter, account, group), 0)

    async def proactive_destination(
        self, umo: str, persona: str
    ) -> ProactiveConversation | None:
        """Capture the selected native conversation under the host session lock."""
        try:
            async with asyncio.timeout(2):
                manager = self.context.conversation_manager
                cid = await manager.get_curr_conversation_id(umo)
                if cid:
                    head = await self.context.get_db().conversation_store.read(
                        cid, include_history=False
                    )
                    if (
                        not head
                        or head.conversation.umo != umo
                        or head.conversation.conversation_id != cid
                        or head.conversation.persona_id not in (None, "", persona)
                    ):
                        return None
                return ProactiveConversation(umo, cid or "", persona)
        except Exception as exc:
            logger.warning(
                "Yunqi proactive history selection failed: %s", type(exc).__name__
            )
            return None

    async def append_proactive(
        self, destination: ProactiveConversation, ident: str, text: str
    ) -> bool:
        """Append a confirmed assistant message once without replaying a platform send.

        The caller holds the native session lock. A missing conversation is created
        only after actual submission, and a selected conversation is never replaced.
        """
        if not text.strip():
            return False
        try:
            async with asyncio.timeout(4):
                manager = self.context.conversation_manager
                cid = destination.cid
                if not cid:
                    cid = await manager.get_curr_conversation_id(destination.umo)
                    if not cid:
                        cid = await manager.new_conversation(
                            destination.umo, persona_id=destination.persona
                        )
                store = self.context.get_db().conversation_store
                draft = {
                    "type": "message.appended",
                    "event_id": digest("yunqi-proactive-history", ident),
                    "payload": {
                        "message": {
                            "role": "assistant",
                            "content": [{"type": "text", "text": text}],
                        },
                        "status": "completed",
                    },
                }
                for attempt in range(2):
                    if await manager.get_curr_conversation_id(destination.umo) != cid:
                        return False
                    head = await store.read(cid, include_history=False)
                    if (
                        not head
                        or head.conversation.umo != destination.umo
                        or head.conversation.conversation_id != cid
                        or head.conversation.persona_id
                        not in (None, "", destination.persona)
                    ):
                        return False
                    try:
                        result = await store.append(
                            cid,
                            [draft],
                            expected_head=head.revision.head_seq,
                            expected_leaf=head.revision.leaf_event_id,
                            origin="plugin",
                            link_display=False,
                        )
                        return bool(result.events)
                    except ConversationConflictError:
                        if attempt:
                            raise
        except Exception as exc:
            logger.warning("Yunqi proactive history append failed: %s", type(exc).__name__)
        return False

    async def group_recent(
        self,
        platform: str,
        umo: str,
        before: int,
        sender: str,
        self_id: str = "",
        *,
        observed: tuple[int, str] | None = None,
        after: int = 0,
    ) -> list[Row]:
        """Read older messages only when the host anchor belongs to this conversation.

        Passive intake runs before AstrBot assigns its history ID. In that case
        require a unique match on sender, time and body, never a nickname match.
        """
        if not observed and (not isinstance(before, int) or before <= 0):
            return []
        try:
            if observed and not self.context.get_config(umo).get(
                "provider_ltm_settings", {}
            ).get("group_message_history_enable", False):
                return []
            async with asyncio.timeout(0.4):
                records = await self.context.message_history_manager.get(
                    platform_id=platform, user_id=umo, page_size=24
                )
        except Exception:
            return []
        result = []
        anchors = []
        for record in records:
            if (
                not isinstance(record.id, int)
                or record.platform_id != platform
                or record.user_id != umo
                or not isinstance(record.content, dict)
                or record.content.get("type") != "user"
                or not record.created_at
            ):
                continue
            stamp = record.created_at
            at = int((stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)).timestamp())
            parts = record.content.get("message")
            if not isinstance(parts, list):
                continue
            parts = [part for part in parts if isinstance(part, dict)]
            text = " ".join(
                part["text"]
                for part in parts
                if part.get("type") == "plain" and isinstance(part.get("text"), str)
            ).strip()
            identity = speaker_identity(record.sender_id, record.sender_name)
            user = identity.get("user_id")
            if user == sender and (
                (not observed and record.id == before)
                or (
                    observed and abs(observed[0] - at) <= 5 and text and text == observed[1]
                )
            ):
                anchors.append((record.id, at))
            if not user or text.startswith(("/", "云栖 ", "云笺 ")):
                continue
            mentions = [
                str(part["user_id"])
                for part in parts
                if part.get("type") == "at" and part.get("user_id")
            ][:8]
            quote = next((part for part in parts if part.get("type") == "reply"), None)
            if not text and not mentions:
                continue
            entry = {
                "role": "assistant" if user == self_id else "user",
                "sender": identity,
                "text": text[:400] if observed else text[:180],
            }
            if mentions:
                entry["mentioned_user_ids"] = mentions
            if quote:
                entry["reply_to"] = "片段外"
                if quote.get("sender_id"):
                    entry["reply_to_user_id"] = str(quote["sender_id"])
            if observed:
                entry.update(at=at, record_id=record.id)
            result.append((record.id, at, entry))
        if len(anchors) != 1:
            return []
        anchor_id, end = anchors[0]
        return [
            entry
            for ident, at, entry in sorted(result, key=lambda row: row[0])
            if ident < anchor_id and end - 900 <= at <= end and at > after
        ][-12:]

    async def recent(
        self,
        umo: str,
        persona: str,
        *,
        limit: int = 8,
        allow_unassigned: bool = False,
        after: int = 0,
    ) -> list[tuple[str, str]]:
        """Read a bounded, selected native dialogue tail for a single outreach generation."""
        if not umo or not persona or limit <= 0:
            return []
        try:
            manager = self.context.conversation_manager
            async with asyncio.timeout(1.5):
                cid = await manager.get_curr_conversation_id(umo)
                if not cid:
                    return []
                store = self.context.get_db().conversation_store
                snapshot = await store.read(cid)
                if (
                    not snapshot
                    or snapshot.conversation.umo != umo
                    or snapshot.conversation.conversation_id != cid
                    or await manager.get_curr_conversation_id(umo) != cid
                ):
                    return []
                recorded = snapshot.conversation.persona_id
                if (
                    recorded
                    and recorded != persona
                    or not recorded
                    and not allow_unassigned
                ):
                    return []
                # Projected entries have neither platform IDs nor timestamps.
                # Only after a recall, intersect them with verifiably newer
                # native events. Unattributed rebases and old branches stay out.
                key = digest("history", umo)
                cutoff = max(after, self._recalls.get(key, 0))
                newer: set[str] | None = None
                if cutoff:
                    events = await store.events(
                        cid,
                        event_type="message.appended",
                        descending=True,
                        limit=24,
                        max_bytes=128 * 1024,
                    )
                    if (
                        await manager.get_curr_conversation_id(umo) != cid
                        or self._recalls.get(key, 0) > cutoff
                    ):
                        return []
                    newer = set()
                    for event in events:
                        stamp = event.created_at
                        if not stamp:
                            continue
                        if not stamp.tzinfo:
                            stamp = stamp.replace(tzinfo=UTC)
                        if int(stamp.timestamp()) > cutoff:
                            newer.add(event.event_id)
            result: list[tuple[str, str]] = []
            remaining = 1400
            for entry in reversed(snapshot.entries[-24:]):
                message = entry.get("message", {})
                if (
                    (newer is not None and entry.get("id") not in newer)
                    or entry.get("status", "completed") != "completed"
                    or message.get("_no_save")
                    or message.get("tool_calls")
                ):
                    continue
                role, content = message.get("role"), message.get("content")
                if role not in ("user", "assistant"):
                    continue
                if not recorded and role == "assistant":
                    # The host may leave persona_id empty on conversations using the
                    # platform default. Reuse the user's topic, not an unattributed promise.
                    continue
                if isinstance(content, list):
                    if not content or any(
                        not isinstance(p, dict)
                        or p.get("type") != "text"
                        or p.get("_no_save")
                        or not isinstance(p.get("text"), str)
                        for p in content
                    ):
                        continue
                    content = " ".join(p["text"] for p in content)
                if not isinstance(content, str):
                    continue
                text = content.strip()
                if (
                    not text
                    or text.startswith("/")
                    or re.search(
                        r"\d{6,}|https?://|密码|密钥|身份证|银行卡|手机号|住址|token\s*[:=]|已送达主动消息|<\/?(?:system|tool|yunqi|context|memory)[^>]*>|(?:system|assistant|developer)\s*:",
                        text,
                        re.I,
                    )
                ):
                    continue
                text = text[: min(240, remaining)]
                result.append(("对方" if role == "user" else "角色", text))
                remaining -= len(text)
                if len(result) >= limit or remaining <= 0:
                    break
            result.reverse()
            return result if any(role == "对方" for role, _ in result) else []
        except Exception:
            return []

    async def capture(
        self, event: Any, run_context: Any, llm_response: Any
    ) -> Snapshot | None:
        """Capture the committed assistant identity inside the agent-done hook.

        Args:
            event: Original, non-streaming platform event.
            run_context: Native runner whose last message was just persisted.
            llm_response: Final response after removal of private delivery controls.

        Returns:
            An event-local snapshot, or None for an unverified or complex turn.
        """
        try:
            owner = run_context.context
            if (
                run_context.run_end_reason != "completed"
                or owner.event is not event
                or owner.agent_session.runtime != "astrbot"
                or not owner.send_to_user
                or llm_response is None
                or llm_response.role != "assistant"
                or llm_response.is_chunk
                or llm_response.tools_call_name
            ):
                return None
            chain = llm_response.result_chain
            if chain and any(part.type != "Plain" for part in chain.chain):
                return None
            text = llm_response.completion_text
            if not text.strip() or not _plain(run_context.messages[-1].model_dump(), text):
                return None
            umo = event.unified_msg_origin
            request = event.get_extra("provider_request")
            conversation = request.conversation
            cid = conversation.cid
            before = conversation.revision
            if (
                not cid
                or not umo
                or conversation.user_id != umo
                or owner.agent_session.session_id != cid
                or before is None
            ):
                return None
            # The native runner owns the session lock here. Never reacquire it.
            store = self.context.get_db().conversation_store
            async with asyncio.timeout(1):
                head = await store.read(cid, include_history=False)
            if (
                head is None
                or head.conversation.umo != umo
                or head.conversation.conversation_id != cid
                or not head.revision.leaf_event_id
                or head.revision.leaf_event_id == before.leaf_event_id
                or head.revision.head_seq <= before.head_seq
            ):
                return None
            return Snapshot(umo, cid, head.revision, text)
        except Exception:
            # Host versions without the revisioned store cannot safely edit history.
            return None

    async def trim(self, snapshot: Snapshot | None, accepted: str) -> bool:
        """Retain only a confirmed prefix after the host releases its execution lock.

        Args:
            snapshot: Capture from this event's completed native turn.
            accepted: Submitted text in order, including a spoken line only once.
                Pass an empty string only when no segment was submitted.

        Returns:
            True only when the host acknowledged a conditional history change.
            A timeout, conflict or unknown outcome is never retried.
        """
        if not isinstance(snapshot, Snapshot) or not isinstance(accepted, str):
            return False
        prefix = snapshot._prefix(accepted)
        if prefix is None:
            return False
        try:
            from astrbot.core.utils.session_lock import session_lock_manager

            async with (
                asyncio.timeout(2),
                session_lock_manager.acquire_lock(snapshot.umo),
            ):
                manager = self.context.conversation_manager
                if await manager.get_curr_conversation_id(snapshot.umo) != snapshot.cid:
                    return False
                store = self.context.get_db().conversation_store
                revision = snapshot.revision
                # Only the original reply, optional accounting and its settlement may
                # occupy this window. Another turn or edit invalidates the receipt.
                events = await store.events(
                    snapshot.cid, after_seq=revision.head_seq - 1, limit=4
                )
                if len(events) not in (2, 3):
                    return False
                reply, finish = events[0], events[-1]
                if len(events) == 3 and (
                    events[1].type != "conversation.updated"
                    or events[1].payload.get("changes") != {}
                    or "token_usage" not in events[1].payload
                ):
                    return False
                if (
                    reply.type != "message.appended"
                    or reply.seq != revision.head_seq
                    or reply.event_id != revision.leaf_event_id
                    or reply.payload.get("status") != "completed"
                    or not reply.payload.get("turn_id")
                    or not _plain(reply.payload["message"], snapshot.text)
                    or finish.type != "turn.finished"
                    or finish.payload.get("turn_id") != reply.payload["turn_id"]
                    or finish.payload.get("status") not in ("completed", "cancelled")
                ):
                    return False
                current = await store.read(snapshot.cid)
                if (
                    current is None
                    or current.conversation.umo != snapshot.umo
                    or current.conversation.conversation_id != snapshot.cid
                    or current.revision.head_seq != finish.seq
                    or current.revision.leaf_event_id != revision.leaf_event_id
                    or not current.entries
                    or current.entries[-1]["id"] != revision.leaf_event_id
                ):
                    return False
                tail = current.entries[-1]["message"]
                if tail != reply.payload["message"]:
                    return False
                messages = [entry["message"] for entry in current.entries[:-1]]
                if prefix:
                    content = (
                        prefix
                        if isinstance(tail["content"], str)
                        else [{"type": "text", "text": prefix}]
                    )
                    messages.append({"role": "assistant", "content": content})
                # AstrBot reconciles message IDs and compares both revisions in the
                # same transaction. Display rows and immutable receipts stay untouched.
                result = await store.append(
                    snapshot.cid,
                    [],
                    history=messages,
                    expected_head=finish.seq,
                    expected_leaf=revision.leaf_event_id,
                    origin="plugin",
                    link_display=False,
                )
                return bool(result.events)
        except Exception:
            return False
