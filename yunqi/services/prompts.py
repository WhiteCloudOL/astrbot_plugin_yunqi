"""Deterministic prompt compilation and scoped overrides."""

from __future__ import annotations

import json
import re
from collections import OrderedDict
from dataclasses import dataclass

from .. import RESOURCES
from ..domain import evidence
from ..domain.core import IDENTITY_GUIDANCE, Conflict, Problem, Row, pack
from ..domain.group_turns import reply_choices
from ..domain.outputs import SCHEMAS, parse
from ..domain.scopes import contact_keys
from ..storage.database import DB, audit, rows, value


def _keys(c: DB, w: str, scope: str | list[str]) -> list[str]:
    if isinstance(scope, list):
        return scope
    return contact_keys(c, w, scope) if scope else ["global"]


GROUPS = ("relationship", "dialogue", "life_stage", "proactive_purpose", "address")
_IDENTITY_TASKS = {"air", "group_line", "outreach", "timing"}
_LEARNING_TASKS = {"expression", "jargon", "contact_profile", "learning_review"}
_LEARNING_EVIDENCE = (
    "先核对证据再归纳。区分本人陈述、引述、设定与玩笑，后文纠正优先。"
    "重复、跟风和同一段转述不能当作多个独立依据。"
    "不揣测亲疏或动机，不把贬损、冒犯解释为熟人打趣，不复述隐私。"
)
OUTPUT_CORRECTIONS = {
    "json": "只输出一个完整的 JSON 对象。字段和字符串用英文双引号，正文中的双引号和换行要转义。",
    "duplicate": "每个字段只能出现一次，不要拼接多个结果。",
    "structure": "最外层必须是一个对象，各数组和子对象按 Schema 嵌套。不要输出多份答案。",
    "size": "缩短描述，保留必要字段并完整结束 JSON。",
    "missing": "检查 required 中的所有必填项。即使没有内容，也要使用本任务指定的空值。",
    "extra": "删除 Schema 未声明的字段与解释，只保留本任务的结果。",
    "number": "数字必须有限，范围符合 Schema，不要附带百分号、单位或引号。",
    "enum": "只从对应字段的 enum 列表中选择原值，不翻译也不解释。",
    "action": "action 只选 reply、wait、skip、exit。拿不准时选 skip，reason 用 uncertain，ref 填 null。",
    "target": "若要回复，ref 只能复制 rules.reply_refs 中的一个编号，不能写消息或账号。目标不明确请用 skip，reason 用 uncertain，ref 填 null。",
    "reference": "请逐一核对来源。只复制相应记录的 ref，不附带正文，不按顺序编造。没有证据时用本任务允许的空结果。",
    "interval": "slot 必须逐字复制 future_slots 中的完整时段。没有合适时段请返回空的 changes 数组。",
    "project": "普通活动 project 填 null，已有项目用 projects 中的 ref，只有提供 seed 时才能引用 new。",
    "image_order": "按 media_refs 原顺序逐一填写 images，不能增减、重排或改写编号。",
    "style": "style 必须原样复制 allowed_styles 中的一个值，不含其他描述。",
    "content": "检查正文是否符合本任务的内容限制。不要添加角色标签、后台状态、嵌套的输出对象、工具标记或地址。",
    "tool": "本次只生成 JSON 数据，不调用工具。",
    "blank": "请直接返回完整的 JSON 对象。没有可用内容时也要按本任务的空结果格式回答，不要留白。",
    "empty": "请在 text 中写一条简短、可公开的动态，正文不能为空。",
    "plan_coverage": "核对每个空档的可用时长和最低活动数，重新计算已覆盖分钟数，达到最低覆盖率并避开固定安排。",
    "plan_window": "每项起止必须在同一个 free 空档内，开始早于结束。按时间排序，活动之间不得重叠，地点变化请预留路程。",
    "schema": "逐项核对字段的类型、范围与必填项，严格按 Schema 返回一个对象。",
}
MESSAGE_ENVELOPE = '固定返回 JSON 对象 {"text":"聊天正文"}，不要直接输出裸句。人设、语气和可选的 text_guidance 只影响 text 的值。换行请转义，不写 @、账号或控制指令。放弃发言返回 {"text":""}。'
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
    "group_open": "群聊主动消息",
    "omit": "不称呼",
    "preferred": "首选称呼",
    "ambiguous": "需要消歧",
}


def public_voice(name: str, persona: str, *, brief: bool = False, limit: int = 1800) -> str:
    """Select stable character cues for a public conversation.

    Args:
        name: Resolved host role.
        persona: Current character description and voice notes.
        brief: Limit floor decisions to a few identifying character cues.
        limit: Character budget for non-brief public generation.

    Returns:
        Role material without personal address sections or contact identifiers.
    """
    private = re.compile(
        r"主人(?!公|翁)|亲密关系|用户关系|人物关系|特殊称呼|专属称呼|私聊|联系人|真实姓名|群号|账号|密码|密钥|"
        r"家庭住址|常住地|手机号|用户ID|表达示例|对话示例|owner|private|home address",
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
    for raw in persona[: max(5200, limit)].splitlines():
        line = raw.strip()
        if not line:
            continue
        sensitive = private.search(line)
        trait = traits.search(line)
        heading = sensitive or re.search(r"关系|示例|样例|对话记录|输出格式|举例", line)
        # Numbered examples and delivery annotations inside a private section
        # are still private. Resume only at an actual section or trait label.
        label = re.fullmatch(r"[^:：]{1,36}[:：]", line)
        prefix = re.match(r"([^:：]{1,36})[:：]", line)
        if heading and (
            sections.match(line) or label or (prefix and private.search(prefix[1]))
        ):
            hidden = True
        elif (
            (label and trait)
            or (traits.match(line) and re.match(r"^[^:：]{1,12}[:：]", line))
            or re.match(r"^(?:#{1,6}\s+|【[^】]+】$|\[[^\]]+\]$)", line)
        ):
            hidden = False
        if (
            hidden
            or sensitive
            or line.endswith((":", "："))
            or re.search(r"\d{5,}|@|https?://|<[^>]+>|(?:sk|key)-\w+", line, re.I)
        ):
            continue
        if not any(ch.isalpha() for ch in line) or re.match(
            r"^(?:用户|助手|user|assistant)\s*[:：]", line, re.I
        ):
            continue
        lines.append(line)
        if trait:
            preferred.append(line)
    stable = (preferred or lines) if brief else lines
    return "\n".join(dict.fromkeys((name, *stable))).strip()[: (760 if brief else limit)]


def estimate(text: str) -> int:
    """Approximate input size for local budgeting, never actual provider usage."""
    if not text:
        return 0
    wide = sum(ord(ch) > 127 for ch in text)
    return wide + (len(text) - wide + 3) // 4


def _strip_titles(node: object) -> None:
    """Remove generated display labels while retaining fields named title."""
    if isinstance(node, dict):
        if isinstance(node.get("title"), str):
            node.pop("title")
        for value in node.values():
            _strip_titles(value)
    elif isinstance(node, list):
        for value in node:
            _strip_titles(value)


def _learning_schema(schema: Row) -> Row:
    """Inline local references in the small, acyclic learning output contracts."""
    definitions = schema.pop("$defs", {})

    def expand(node):
        if isinstance(node, list):
            return [expand(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            name = node["$ref"].removeprefix("#/$defs/")
            node = {**definitions[name], **node}
        return {key: expand(value) for key, value in node.items() if key != "$ref"}

    return expand(schema)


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

    # Keep the local time span and any outfit or progress details. Suppress
    # only a completed event already supplied by the role's own timeline.
    life = payload.get("life")
    if isinstance(life, dict) and life.get("stage") == "finished" and life.get("activity"):
        title = life["activity"]
        fact = life.get("fact") or f"我完成了活动「{title}」。"
        start, _, end = life.get("when", "").partition(" 至 ")
        if len(end) == 5:
            end = start[:10] + " " + end
        stamp = end.replace(" ", "T")
        if stamp and any(
            line.startswith(f"- {stamp}") and f" event：{title} {fact}" in line
            for block in existing
            if "source_kind=partner_role_life" in block
            for line in block.splitlines()
        ):
            life.pop("activity")
            life.pop("fact", None)
            life["progress"] = "对应角色生活事实中该时段结束的活动"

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
    """Compile templates against whitelisted variable sets and typed output contracts."""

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
            tuple[str, ...], tuple[int, dict[str, tuple[str, int]]]
        ] = OrderedDict()
        for slot, t in self.templates.items():
            self.default[slot] = t["instruction"]
            self.titles[slot] = t["title"]
            sample = self.examples[slot]
            if set(t["fields"]) != set(sample["input"]):
                raise Problem("模板输入与字段声明不匹配。")
            parse(slot, pack(sample["output"]), sample["input"])
            schema = SCHEMAS[slot].model_json_schema()
            _strip_titles(schema)
            self.grammar[slot] = pack(
                _learning_schema(schema) if slot in _LEARNING_TASKS else schema
            )
            self.field_order[slot] = tuple(
                dict.fromkeys((*_LEADING_FIELDS, *t["fields"], "text_guidance"))
            )
            self._fixed[slot] = "\n\n".join(
                (
                    self.default["background.fixed_instruction"],
                    *([_LEARNING_EVIDENCE] if slot in _LEARNING_TASKS else []),
                    t["instruction"],
                    *([IDENTITY_GUIDANCE] if slot in _IDENTITY_TASKS else []),
                    "输出 JSON Schema\n" + self.grammar[slot],
                    *([MESSAGE_ENVELOPE] if slot in ("group_line", "outreach") else []),
                )
            )
        if not all(isinstance(v, str) and v.strip() for v in self.default.values()):
            raise Problem("提示词缺少有效说明。")

    def uses_default(self, request: Request) -> bool:
        """Require both the built-in task and the unmodified common instructions."""
        return request.fixed == self._fixed[request.slot]

    def active(
        self, c: DB, w: str, scope: str | list[str] = ""
    ) -> dict[str, tuple[str, int]]:
        """Apply each scope in order, including the group before a member override."""
        keys = _keys(c, w, scope)
        version = (
            value(c, "SELECT revision FROM control WHERE id=1")
            if value(c, "PRAGMA query_only")
            else None
        )
        key = tuple(keys)
        if version is not None:
            cached = self._active.get(key)
            if cached and cached[0] == version:
                self._active.move_to_end(key)
                return cached[1].copy()
        result = {k: (v, 0) for k, v in self.default.items()}
        clauses = ",".join("?" for _ in keys)
        records = rows(
            c,
            f"SELECT scope,slot,instruction,revision FROM template_revision WHERE scope IN ({clauses}) AND instruction!=''",
            keys,
        )
        for r in sorted(records, key=lambda row: keys.index(row["scope"])):
            if r["slot"] in result:
                result[r["slot"]] = (r["instruction"], r["revision"])
        # Writers can preview uncommitted changes. Cache committed reader snapshots only.
        if version is not None:
            self._active[key] = (version, result.copy())
            self._active.move_to_end(key)
            if len(self._active) > 128:
                self._active.popitem(last=False)
        return result

    def compile(
        self,
        slot: str,
        data: Row,
        active: dict[str, tuple[str, int]],
        *,
        persona: str = "",
        output_hint: str = "",
    ) -> Request:
        """Separate stable instructions from serialized single-use facts without string evaluation."""
        if slot not in self.templates or set(data) != set(self.templates[slot]["fields"]):
            raise Problem("模板变量不完整或包含未声明字段。")
        try:
            body = evidence.named_inputs(slot, data)
            if slot == "air":
                body["thread"], choices = reply_choices(data)
                body["rules"] = {**data["rules"], "reply_refs": choices}
            elif slot == "plan":
                projects = data["projects"]
                evidence.references(projects)
                keys = ("ref", "title", "goal", "next", "resources")
                body["projects"] = [
                    project
                    if isinstance(project, dict)
                    else dict(zip(keys, project, strict=False))
                    for project in projects
                ]
            elif slot in ("feeling", "reschedule"):
                event = data["event"]
                evidence.references([event])
                if not isinstance(event, dict):
                    fields = (
                        ("ref", "milestone", "facts")
                        if slot == "feeling"
                        else ("ref", "title")
                    )
                    body["event"] = dict(zip(fields, event, strict=False))
        except (TypeError, ValueError, KeyError, IndexError):
            raise Problem("本次任务的输入缺少必要字段或包含重复编号。") from None
        # Keep character data outside the shared task prefix, including when
        # deciding whether this character has anything useful to add.
        if "persona" in body:
            persona = body["persona"]
        elif slot not in (
            "plan",
            "reschedule",
            "project",
            "feeling",
            "diary",
            "air",
            "memory_followup",
        ):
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
            if slot == "diary":
                viewpoint = body["viewpoint"]
                if any(
                    f"\n{label}{viewpoint}\n" in f"\n{persona}\n"
                    for label in ("", "表达风格：", "角色经历：")
                ):
                    body.pop("viewpoint")
        instruction, version = active[slot]
        common = active["background.fixed_instruction"][0]
        if slot in ("outreach", "group_line"):
            if output_hint:
                body["text_guidance"] = output_hint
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
                    *([_LEARNING_EVIDENCE] if slot in _LEARNING_TASKS else []),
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

    def preview(self, c: DB, w: str, slot: str, scope: str | list[str] = "") -> Row:
        """Read editing and inherited instructions without claiming ownership of either."""
        if slot not in self.default:
            raise Problem("未知提示词。")
        keys = _keys(c, w, scope)
        terms = ",".join("?" for _ in keys)
        choices = {
            row["scope"]: row
            for row in rows(
                c,
                f"SELECT scope,revision,instruction FROM template_revision WHERE scope IN ({terms}) AND slot=?",
                (*keys, slot),
            )
        }
        own = choices.get(keys[-1], {})
        inherited, origin = self.default[slot], "内置"
        for index, key in enumerate(keys[:-1]):
            if text := choices.get(key, {}).get("instruction"):
                inherited, origin = text, ("全局", "平台", "本群")[index]
        local = own.get("instruction", "")
        return {
            "slot": slot,
            "instructions": local or inherited,
            "inherited": inherited,
            "origin": origin,
            "revision": own.get("revision", 0),
            "custom": bool(local),
            "guard": value(c, "SELECT revision FROM control WHERE id=1"),
            "fields": self.templates.get(slot, {}).get("fields", []),
            "validation": self.templates.get(slot, {}).get("validation", ""),
        }

    def reset(self, c: DB, w: str, scope: str | list[str], guard: int, now: int) -> None:
        """Reset only the selected level, preserving independent child overrides."""
        keys = _keys(c, w, scope)
        if guard != value(c, "SELECT revision FROM control WHERE id=1"):
            raise Conflict()
        c.execute(
            """UPDATE template_revision SET instruction='',revision=revision+1,at=?
               WHERE scope=? AND instruction!=''""",
            (now, keys[-1]),
        )
        c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
        audit(c, w or None, "admin", "template.reset")

    def validate(self, slot: str, instruction: str) -> None:
        """Validate dashboard or imported instructions before they reach any scope."""
        if (
            not isinstance(slot, str)
            or not isinstance(instruction, str)
            or slot not in self.default
            or len(instruction) > 4000
            or re.search(r"\{\{|\$\{|\{[\w.]+\}|<script|\x00", instruction, re.I)
        ):
            raise Problem("仅支持纯文本说明，变量由系统按任务注入。")

    def save(
        self,
        c: DB,
        w: str,
        scope: str | list[str],
        slot: str,
        revision: int,
        instruction: str,
        now: int,
    ) -> Row:
        """Replace the scope's instruction, with an empty string meaning inherit."""
        self.validate(slot, instruction)
        keys = _keys(c, w, scope)
        old = value(
            c,
            "SELECT revision FROM template_revision WHERE scope=? AND slot=?",
            (keys[-1], slot),
            0,
        )
        if revision != old:
            raise Conflict()
        c.execute(
            """INSERT INTO template_revision VALUES(?,?,?,?,?,1)
               ON CONFLICT(scope,slot) DO UPDATE SET
               revision=excluded.revision,instruction=excluded.instruction,at=excluded.at""",
            (keys[-1], slot, revision + 1, instruction.strip(), now),
        )
        c.execute("UPDATE control SET revision=revision+1 WHERE id=1")
        audit(c, w or None, "admin", "template.save", slot)
        return self.preview(c, w, slot, keys)
