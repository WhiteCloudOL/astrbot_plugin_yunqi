"""Deterministic prompt compilation and versioned administration."""

from __future__ import annotations

import json
import re
from collections import OrderedDict
from dataclasses import dataclass
from itertools import zip_longest

from .. import RESOURCES
from ..domain.core import IDENTITY_GUIDANCE, Conflict, Problem, Row, pack
from ..domain.outputs import SCHEMAS, parse
from ..storage.database import DB, audit, need, rows, value

GROUPS = ("relationship", "dialogue", "life_stage", "proactive_purpose", "address")
_IDENTITY_TASKS = {"air", "group_line", "outreach", "timing", "contact_profile"}
MESSAGE_ENVELOPE = '只返回一个 JSON 对象 {"text":"聊天正文"}。段落换行用 JSON 转义，放弃发言时返回 {"text":""}。'
TITLES = {
    "relationship": "关系",
    "dialogue": "对话",
    "life_stage": "生活",
    "proactive_purpose": "主动目的",
    "address": "称呼",
}

# Within one user payload, keep role and task constraints ahead of per-call facts.
_LEADING_FIELDS = (
    "persona",
    "public_voice",
    "fixed",
    "mode",
    "rules",
    "zone",
    "constraints",
    "exclusions",
    "allowed_styles",
    "baseline",
    "viewpoint",
    "kind",
    "purpose",
    "style",
    "tone",
)


SITUATIONS = {
    "new": "初识",
    "familiar": "熟悉",
    "friend": "朋友",
    "close": "亲近",
    "opening": "开场",
    "follow": "承接追问",
    "repair": "纠正误解",
    "support": "倾听安慰",
    "task": "处理正事",
    "closing": "收尾",
    "group": "群聊",
    "return": "重逢",
    "planned": "尚未开始",
    "ongoing": "正在进行",
    "blocked": "遇到变化",
    "finished": "已经完成",
    "cancelled": "已经取消",
    "promise": "兑现约定",
    "care": "后续关心",
    "interest": "兴趣分享",
    "daily": "自发日常",
    "ritual": "定期仪式",
    "reconnect": "重拾话题",
    "group_reply": "群内接话",
    "group_open": "群里开话题",
    "omit": "不称呼",
    "preferred": "首选称呼",
    "ambiguous": "需要消歧",
}


def public_voice(name: str, persona: str, *, brief: bool = False) -> str:
    """Select stable character cues for a public conversation.

    Args:
        name: Resolved host role.
        persona: Current character description and voice notes.
        brief: Limit floor decisions to a few identifying character cues.

    Returns:
        Role material without personal address sections or contact identifiers.
    """
    private = re.compile(
        r"主人|亲密关系|用户关系|人物关系|特殊称呼|专属称呼|私聊|联系人|真实姓名|群号|账号|密码|密钥|家庭住址|手机号|用户ID|owner|private",
        re.I,
    )
    sections = re.compile(r"^\s*(?:#{1,6}\s+|【|\[|[一二三四五六七八九十\d]+[.、．])")
    traits = re.compile(
        r"性格|兴趣|爱好|角色|喜好|喜欢|擅长|性情|风格|语气|口吻|身份|习惯|偏好|traits|hobbies|interests|style",
        re.I,
    )
    lines = []
    preferred = []
    hidden = False
    for raw in persona[:5200].splitlines():
        line = raw.strip()
        if not line:
            continue
        if sections.match(line):
            hidden = bool(
                private.search(line)
                or re.search(r"关系|示例|样例|对话记录|输出格式|举例", line)
            )
        if (
            hidden
            or private.search(line)
            or re.search(r"\d{5,}|@|https?://|<[^>]+>|(?:sk|key)-\w+", line, re.I)
        ):
            continue
        if len(line) < 5 or any(
            line.startswith(p) for p in ("用户：", "用户:", "user:", "assistant:")
        ):
            continue
        lines.append(line)
        if traits.search(line):
            preferred.append(line)
    stable = (preferred or lines) if brief else lines
    return "\n".join((name, *dict.fromkeys(stable))).strip()[: (760 if brief else 1800)]


def estimate(text: str) -> int:
    """Approximate input size for local budgeting, never actual provider usage."""
    if not text:
        return 0
    wide = sum(ord(ch) > 127 for ch in text)
    return wide + (len(text) - wide + 3) // 4


def prune_duplicates(payload: Row, existing: tuple[str, ...]) -> None:
    """Drop repeated optional material without editing the host's own content.

    Args:
        payload: Authorized Yunqi data for this turn, before budgeting.
        existing: Current system instructions and already attached temporary texts.
    """
    if not existing or not payload:
        return

    def present(text: str) -> bool:
        # Avoid treating a short name within an unrelated paragraph as a match.
        return bool(text) and any(
            text == block or (len(text) >= 8 and text in block) for block in existing
        )

    for key in ("style", "tone", "book", "expression", "shared_topics", "memory"):
        items = payload.get(key)
        if not isinstance(items, list):
            continue
        seen: set[str] = set()
        kept = []
        for item in items:
            text = item if isinstance(item, str) else pack(item)
            if text in seen or present(text):
                continue
            if (
                key == "shared_topics"
                and isinstance(item, dict)
                and present(item.get("body", ""))
            ):
                continue
            if key == "memory" and isinstance(item, dict) and present(item.get("text", "")):
                continue
            seen.add(text)
            kept.append(item)
        if kept:
            payload[key] = kept
        else:
            payload.pop(key)
    for key in ("shared", "style_example"):
        text = payload.get(key)
        if isinstance(text, str) and present(text):
            payload.pop(key)
    for key in ("extension", "role_preferences", "role_facts"):
        if isinstance(extension := payload.get(key), dict):
            unique = {
                k: v
                for k, v in extension.items()
                if not isinstance(v, str) or not present(v)
            }
            if unique:
                payload[key] = unique
            else:
                payload.pop(key)


@dataclass(frozen=True, slots=True)
class Request:
    fixed: str
    dynamic: str
    version: int
    slot: str

    @property
    def estimate(self) -> int:
        """Estimate only the two blocks controlled by this plugin."""
        return estimate(self.fixed) + estimate(self.dynamic)


class Prompts:
    """Version templates against whitelisted variable sets and typed output contracts."""

    def __init__(self):
        base = json.loads((RESOURCES / "prompts.json").read_text("utf8"))
        self.version = base["format"]
        if self.version != "yunqi.prompt-design.v2":
            raise Problem("提示词格式不兼容。")
        self.examples = json.loads((RESOURCES / "examples.json").read_text("utf8"))
        self.host = base["host"]
        self.default = {
            "host.fixed_instruction": self.host["fixed_instruction"],
            "background.fixed_instruction": base["background"]["fixed_instruction"],
        }
        self.titles = {
            "host.fixed_instruction": "主聊固定建议",
            "background.fixed_instruction": "后台固定约束",
        }
        for group in GROUPS:
            for key, instruction in self.host[group].items():
                slot = f"host.{group}.{key}"
                self.default[slot] = instruction
                self.titles[slot] = f"{TITLES[group]} · {SITUATIONS[key]}"
        self.templates = {row["id"]: row for row in base["background"]["templates"]}
        if self.templates.keys() != SCHEMAS.keys() or len(
            base["background"]["templates"]
        ) != len(SCHEMAS):
            raise Problem("独立任务清单不完整。")
        self.grammar = {}
        self.field_order: dict[str, tuple[str, ...]] = {}
        self._fixed: dict[str, str] = {}
        self._active: OrderedDict[
            tuple[str, str], tuple[int, dict[str, tuple[str, int]]]
        ] = OrderedDict()
        for slot, t in self.templates.items():
            self.default[slot] = t["instruction"]
            self.titles[slot] = t["title"]
            sample = self.examples[slot]
            if set(t["fields"]) != set(sample["input"]):
                raise Problem("模板输入与字段声明不匹配。")
            parse(slot, pack(sample["output"]), sample["input"])
            schema = SCHEMAS[slot].model_json_schema()
            self.grammar[slot] = pack(schema)
            self.field_order[slot] = tuple(dict.fromkeys((*_LEADING_FIELDS, *t["fields"])))
            self._fixed[slot] = "\n\n".join(
                (
                    self.default["background.fixed_instruction"],
                    t["instruction"],
                    *([IDENTITY_GUIDANCE] if slot in _IDENTITY_TASKS else []),
                    "输出 JSON Schema\n" + self.grammar[slot],
                    *([MESSAGE_ENVELOPE] if slot in ("group_line", "outreach") else []),
                )
            )
        if not all(isinstance(v, str) and v.strip() for v in self.default.values()):
            raise Problem("提示词缺少有效说明。")

    def versions(self, c: DB, w: str, scope: str = "", slot: str = "") -> list[Row]:
        """Return recent revisions for an exact administrative scope."""
        return rows(
            c,
            """SELECT revision,instruction,at FROM template_revision
            WHERE world_id=? AND scope=? AND slot=? ORDER BY revision DESC LIMIT 12""",
            (w, scope, slot),
        )

    def active(self, c: DB, w: str, scope: str = "") -> dict[str, tuple[str, int]]:
        """Apply the latest override at each scope in a deterministic hierarchy."""
        # Only cache committed read snapshots. Writers may preview an override
        # that later rolls back; a runtime restore creates a new Prompts instance.
        version = (
            value(c, "SELECT security_version FROM world_settings WHERE world_id=?", (w,))
            if value(c, "PRAGMA query_only")
            else None
        )
        key = (w, scope)
        if version is not None:
            cached = self._active.get(key)
            if cached and cached[0] == version:
                self._active.move_to_end(key)
                return cached[1].copy()
        result = {k: (v, 0) for k, v in self.default.items()}
        for r in rows(
            c,
            """SELECT t.slot,t.instruction,t.revision,t.scope FROM template_revision t
            JOIN (SELECT scope,slot,max(revision) AS rev FROM template_revision WHERE world_id=?
            AND scope IN ('',?) GROUP BY scope,slot) r ON r.scope=t.scope AND r.slot=t.slot AND t.revision=r.rev
            WHERE t.world_id=? ORDER BY t.scope,t.slot""",
            (w, scope, w),
        ):
            if r["slot"] in result and r["instruction"]:
                result[r["slot"]] = (r["instruction"], r["revision"])
        if version is not None:
            self._active[key] = (version, result.copy())
            self._active.move_to_end(key)
            if len(self._active) > 128:
                self._active.popitem(last=False)
        return result

    def compile(
        self, slot: str, data: Row, active: dict[str, tuple[str, int]], *, persona: str = ""
    ) -> Request:
        """Separate stable instructions from serialized single-use facts without string evaluation."""
        if slot not in self.templates or set(data) != set(self.templates[slot]["fields"]):
            raise Problem("模板变量不完整或包含未声明字段。")
        body = data.copy()
        # Keep character data outside the shared task prefix, including when
        # deciding whether this character has anything useful to add.
        if "persona" in body:
            persona = body["persona"]
        elif slot not in ("plan", "reschedule", "project", "feeling", "diary", "air"):
            persona = ""
        manual_import = slot in ("persona_profile", "persona_books")
        if not isinstance(persona, str) or len(persona) > (
            24000 if manual_import else 6000
        ):
            raise Problem(
                "AstrBot 人设超过 24000 字符，请精简后重新生成。"
                if manual_import
                else "角色参考资料格式或长度不符合要求。"
            )
        if persona:
            body["persona"] = persona
            if slot == "diary" and body["viewpoint"] in persona.splitlines():
                body.pop("viewpoint")
        instruction, version = active[slot]
        common = active["background.fixed_instruction"][0]
        if slot == "air":
            body["thread"] = [
                dict(
                    zip(
                        (
                            "ref",
                            "sender",
                            "text",
                            "reply_to",
                            "seconds_from_window",
                            "role",
                            "window",
                        ),
                        row[:7],
                        strict=True,
                    )
                )
                for row in body["thread"]
            ]
            for message, row in zip(body["thread"], data["thread"], strict=True):
                if len(row) > 7 and row[7]:
                    message["mentioned_user_ids"] = row[7]
        elif slot == "contact_profile":
            body["turns"] = [
                {"ref": ref, "sender": sender, "text": text}
                for ref, sender, text in body["turns"]
            ]
        elif slot == "learning_review":
            body["candidates"] = [
                {"ref": ref, "candidate": candidate}
                for ref, candidate in body["candidates"]
            ]
        elif slot == "diary":
            body["events"] = [
                {
                    "ref": event[0],
                    "milestone": event[1],
                    "facts": event[2] if len(event) > 2 else "",
                }
                for event in body["events"]
            ]
        if slot in ("outreach", "group_line"):
            # The profile usually already contains several voice and boundary
            # notes. Omit exact repeats while retaining the declared field.
            key = "tone" if slot == "group_line" else "style"
            if isinstance(body.get(key), list):
                hints = {key: body[key]}
                prune_duplicates(hints, (persona, common, instruction))
                body[key] = hints.get(key, [])
        if slot == "group_line" and isinstance(body.get("public_thread"), str):
            # The transient evidence uses JSON lines internally. Send records
            # directly rather than nesting escaped JSON inside a JSON string.
            try:
                messages = [
                    json.loads(line)
                    for line in body["public_thread"].splitlines()
                    if line.strip()
                ]
            except (ValueError, TypeError):
                messages = []
            if messages and all(
                isinstance(item, dict) and {"role", "sender", "text"} <= item.keys()
                for item in messages
            ):
                body["public_thread"] = messages
        fixed = self._fixed[slot]
        if (
            common != self.default["background.fixed_instruction"]
            or instruction != self.default[slot]
        ):
            fixed = "\n\n".join(
                (
                    common,
                    instruction,
                    *([IDENTITY_GUIDANCE] if slot in _IDENTITY_TASKS else []),
                    "输出 JSON Schema\n" + self.grammar[slot],
                    *([MESSAGE_ENVELOPE] if slot in ("group_line", "outreach") else []),
                )
            )
        # pack canonicalizes nested maps while preserving the order of evidence arrays.
        payload = (
            "{"
            + ",".join(
                pack(key) + ":" + pack(body[key])
                for key in self.field_order[slot]
                if key in body
            )
            + "}"
        )
        if len(payload) > 32000:
            raise Problem(
                "AstrBot 人设转换后的输入过长，请精简后重新生成。"
                if manual_import
                else "本次任务的输入超出允许长度。"
            )
        return Request(fixed, payload, version, slot)

    def preview(
        self,
        c: DB,
        w: str,
        slot: str,
        scope: str = "",
        draft: str | None = None,
        compare: int | None = None,
    ) -> Row:
        """Compare two versions on identical synthetic inputs, never a live conversation."""
        if slot not in self.default:
            raise Problem("未知提示词。")
        if scope:
            need(
                c,
                "SELECT 1 FROM audience WHERE world_id=? AND id=? AND kind='group'",
                (w, scope),
            )
        history = self.versions(c, w, scope, slot)
        active = self.active(c, w, scope)
        original = active[slot][0]
        proposal = original if draft is None else draft.strip()
        if not proposal:
            proposal = self.active(c, w)[slot][0] if scope else self.default[slot]
        if compare is not None:
            original = (
                self.default[slot]
                if compare == 0
                else need(
                    c,
                    "SELECT instruction FROM template_revision WHERE world_id=? AND scope=? AND slot=? AND revision=?",
                    (w, scope, slot, compare),
                )["instruction"]
                or self.default[slot]
            )
        example = self.examples.get(slot, {}).get("input", {})

        def render(text: str) -> Request:
            plan = {**active, slot: (text, 0)}
            if slot in self.templates:
                return self.compile(slot, example, plan)
            if slot == "background.fixed_instruction":
                return self.compile("timing", self.examples["timing"]["input"], plan)
            if slot == "host.fixed_instruction":
                return Request(text, "", 0, slot)
            return Request(
                plan["host.fixed_instruction"][0], pack({"style": [text]}), 0, slot
            )

        a, b = render(original), render(proposal)
        diff = next(
            (i for i, (x, y) in enumerate(zip_longest(a.fixed, b.fixed)) if x != y), None
        )
        return {
            "slot": slot,
            "instructions": active[slot][0],
            "default": self.default[slot],
            "revision": history[0]["revision"] if history else 0,
            "versions": history,
            "fields": self.templates.get(slot, {}).get("fields", []),
            "before": {"fixed": a.fixed, "dynamic": a.dynamic, "estimate": a.estimate},
            "after": {"fixed": b.fixed, "dynamic": b.dynamic, "estimate": b.estimate},
            "first_change": diff,
            "schema": self.grammar.get(slot, ""),
            "example": example,
            "validation": self.templates.get(slot, {}).get("validation", ""),
            "version": self.version,
        }

    def save(
        self,
        c: DB,
        w: str,
        scope: str,
        slot: str,
        revision: int,
        instruction: str,
        now: int,
    ) -> Row:
        """Append a revision, or an empty inheritance marker for restore."""
        if (
            slot not in self.default
            or len(instruction) > 4000
            or re.search(r"\{\{|\$\{|\{[\w.]+\}|<script|\x00", instruction, re.I)
        ):
            raise Problem("仅支持纯文本说明，变量由系统按任务注入。")
        if scope:
            need(
                c,
                "SELECT 1 FROM audience WHERE world_id=? AND id=? AND kind='group'",
                (w, scope),
            )
        old = self.versions(c, w, scope, slot)
        if revision != (old[0]["revision"] if old else 0):
            raise Conflict()
        c.execute(
            "INSERT INTO template_revision VALUES(?,?,?,?,?,?,1)",
            (w, scope, slot, revision + 1, instruction.strip(), now),
        )
        c.execute(
            "UPDATE world_settings SET security_version=security_version+1 WHERE world_id=?",
            (w,),
        )
        audit(c, w, "admin", "template.save", slot)
        return self.preview(c, w, slot, scope)
