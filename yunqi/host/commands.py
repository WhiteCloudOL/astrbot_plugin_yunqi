"""Self service commands use the live event, never an administrator-supplied user id."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from typing import Any

from ..domain.core import Incoming, Problem, Scope, clock, day_bounds, normalize, zone
from ..domain.decisions import REASONS
from ..domain.policy import access, address
from ..domain.settings import Address, Permission, Rules
from ..services import bindings, mapping, outreach, people, relay
from ..storage.database import DB, audit, rows

HELP = """云栖 · 在当前会话管理自己的资料
/云栖 我的资料　/云栖 称呼 名字
/云栖 不称呼　/云栖 别叫 名字　/云栖 别名 名字
/云栖 允许 日常　/云栖 拒绝 点名　/云栖 暂停今天
/云栖 允许 语音　/云栖 拒绝 语音
/云栖 转述 小满 明天带书　/云栖 转述 群:"读书 小组" 明天见
/云栖 确认转述 确认码　/云栖 取消转述
/云栖 允许 接收转述　/云栖 拒绝 接收转述　/云栖 拒绝 转述
/云栖 允许 转述　仅撤销本人的拒绝，发起权限由管理员设置
/云栖 约定 年-月-日 时:分 事项　/云栖 我的约定
/云栖 确认 编号　/云栖 取消 编号
/云栖 定期 每周 年-月-日 时:分 事项
/云栖 查找 关键词　/云栖 待办 [关键词]
/云栖 跟进 年-月-日 时:分 关键词　/云栖 取消跟进 编号
/云栖 绘图 画面描述　/云栖 发空间 动态正文
/云栖 停止　/云栖 恢复 确认　/云栖 删除资料
正常聊天自动识别人设。外发默认关闭，您可以分别选择主动和兴趣等权限。"""
ACTIONS = {
    "主动": "private",
    "约定": "promise",
    "关心": "care",
    "日常": "daily",
    "兴趣": "interest",
    "仪式": "ritual",
    "重拾": "reconnect",
    "点名": "mention",
    "记忆": "memory",
    "学习": "learn",
    "黑话": "jargon",
    "模仿": "imitate",
    "记录": "record",
    "引用": "reference",
    "图片": "vision",
    "公开": "publish",
    "关系": "relation",
    "分析": "analysis",
    "语音": "voice",
    "转述": "relay_send",
    "接收转述": "relay_receive",
    "观察": "observe",
    "群话题复核": "air_model",
    "语义": "semantic",
    "连发合并": "merge",
    "缓存诊断": "fingerprints",
}
AIR = {"关闭": "off", "观察": "watch", "克制": "quiet", "自然": "natural", "活跃": "active"}
REPEAT = {"每天": "daily", "工作日": "workday", "每周": "weekly", "每年": "yearly"}
NATURAL = {
    "别再发语音了": "拒绝 语音",
    "不要再给我发语音": "拒绝 语音",
    "以后别发语音了": "拒绝 语音",
    "以后只发文字": "拒绝 语音",
    "不要再主动找我": "拒绝 主动",
    "不要再发日常了": "拒绝 日常",
    "不想再收到日常分享": "拒绝 日常",
    "以后别主动给我发消息了": "拒绝 主动",
    "以后别再主动找我了": "拒绝 主动",
    "别再给我发消息了": "拒绝 主动",
    "不要再分享兴趣了": "拒绝 兴趣",
    "别再主动联系我了": "拒绝 主动",
    "别再提醒我了": "拒绝 约定",
    "别再主动给我发消息": "拒绝 主动",
    "不要主动联系我": "拒绝 主动",
    "今天别打扰我": "暂停今天",
    "不要再学我说话": "拒绝 学习",
    "别学我说话": "拒绝 学习",
    "不要再记我的资料": "停止",
    "群里不要@我": "拒绝 点名",
    "别再@我": "拒绝 点名",
    "不要@我": "拒绝 点名",
    "别再叫我的名字": "不称呼",
}


def natural(text: str) -> str:
    """Recognize explicit denials or a request for an unconfirmed draft."""
    return relay.natural(text) or NATURAL.get(
        normalize(text).replace(" ", "").rstrip("。!！"), ""
    )


def _time(line: str, tz: str, now: int) -> tuple[int, str]:
    try:
        d, hm, text = line.split(maxsplit=2)
        local = datetime.strptime(d + " " + hm, "%Y-%m-%d %H:%M").replace(tzinfo=zone(tz))
        at = int(local.timestamp())
        if (
            not now <= at <= now + 365 * 86400
            or datetime.fromtimestamp(at, local.tzinfo) != local
            or not text.strip()
        ):
            raise ValueError
        return at, text.strip()
    except (ValueError, OverflowError):
        raise Problem(
            f"请使用 {tz} 未来一年内的有效时间和主题，格式为 年-月-日 时:分 事项。"
        ) from None


def _open(
    c: DB, inc: Incoming, op: str, arg: str, admin: bool, group_admin: bool, tz: str
) -> Scope | str:
    if op == "确认映射":
        return mapping.confirm(c, inc, arg, group_admin)
    b = bindings.discover(c, replace(inc, wake=True), tz)
    if op == "绑定":
        name = inc.target.persona_name if b and b["state"] == "active" else "暂时隔离"
        return f"当前会话 · {name}。正常聊天会自动识别，无需绑定。" + (
            "迁移或群独立设置请前往角色 → 平台与人设 → 高级管理。" if admin else ""
        )
    if not b:
        raise Problem("身份变化待核实，请联系管理员在角色 → 平台与人设中检查。")
    if b and b["state"] != "active" and op != "登记":
        raise Problem("角色已暂停，请先确认人设和平台。迁移时可在此发送 /云栖 登记。")
    explicit = op == "恢复" and arg == "确认"
    s = people.ingest(
        c,
        replace(inc, text="", command=True, wake=True),
        register=op == "登记",
        restore=explicit,
    )
    if not s:
        raise Problem(
            "会话已停止记录、重复提交或身份不可用。若要恢复使用，请本人发送 /云栖 恢复 确认。"
        )
    if op == "登记":
        return "已识别当前会话。此操作不会开启主动消息。"
    return s


def _handle(
    c: DB, s: Scope, op: str, arg: str, inc: Incoming, group_admin: bool
) -> tuple[str, str]:
    w, contact, now = s.world, s.subject, inc.at
    bindings.binding(c, w, s.epoch)
    ctx = access(c, w, contact, now)
    t = ctx.contact
    if not ctx.allows("record") and op not in (
        "停止",
        "删除资料",
        "恢复",
        "拒绝",
        "我的资料",
        "取消",
    ):
        raise Problem("此会话已停止采集。如需恢复基本处理，请本人发送 /云栖 恢复 确认。")
    if op == "停止":
        people.consent(c, w, contact, "all", False, now)
        return "已停止本会话中的云栖个人处理和主动安排。云笺的记忆由云笺独立管理。", ""
    if op == "恢复":
        if arg != "确认":
            raise Problem(
                "恢复将重新允许本会话基本资料处理，不会重启旧约定。请发送 /云栖 恢复 确认。"
            )
        people.consent(c, w, contact, "all", True, now)
        people.consent(c, w, contact, "record", True, now)
        c.execute("UPDATE contact SET mute_until=0 WHERE world_id=? AND id=?", (w, contact))
        return (
            "已恢复本会话基本处理。其他单项拒绝仍有效，旧约定不会重新发送。停止前的主动分享等许可需重新授予。",
            "",
        )
    if op == "删除资料":
        if arg != "确认":
            raise Problem(
                "将清除本会话的云栖个人资料、学习依赖与约定内容，保留防重和用量记录。云笺不受影响。请发送 /云栖 删除资料 确认。"
            )
        people.erase(c, w, contact, t["revision"], now)
        return "本会话的云栖个人资料已清除并停止采集。", ""
    if op in ("允许", "拒绝"):
        if arg not in ACTIONS:
            raise Problem("请指定一种用途，例如 " + "、".join(ACTIONS) + "。")
        if s.group and ACTIONS[arg] in (
            "private",
            "promise",
            "care",
            "daily",
            "ritual",
            "interest",
            "reconnect",
        ):
            raise Problem("请在自己的私聊中管理该用途。")
        key = ACTIONS[arg]
        if key == "relay_send" and op == "允许":
            if not c.execute(
                """DELETE FROM consent WHERE world_id=? AND contact_id=? AND source='self'
                   AND purpose='relay_send' AND effect='deny'""",
                (w, contact),
            ).rowcount:
                raise Problem("发起转述的权限由管理员设置。", 403)
            people.invalidate(c, w, contact, now)
            audit(c, w, "self", "consent.relay_send.reset", contact)
            enabled = access(c, w, contact, now).allows("relay_send")
            return (
                "已撤销本人的拒绝。"
                + ("现在可以发起转述。" if enabled else "仍需管理员授权。"),
                "",
            )
        if key == "relay_receive" and s.group:
            if not group_admin:
                raise Problem("请由本群管理员在当前群内设置接收转述。", 403)
            contact = s.contact
            people.consent(c, w, contact, key, op == "允许", now, group_admin=True)
        else:
            people.consent(c, w, contact, key, op == "允许", now)
        effective = access(c, w, contact, now).effects[key]
        return (
            f"已记录{op}「{arg}」。当前{'允许' if effective['allowed'] else '不允许'}，依据为{effective['source']}。",
            "",
        )
    if op in ("暂停今天", "忙", "结束忙碌", "恢复联系"):
        until = 0
        if op == "暂停今天":
            until = day_bounds(now, ctx.tz)[1]
        if op == "忙":
            if arg and (not re.fullmatch(r"\d{1,4}", arg) or not 1 <= int(arg) <= 1440):
                raise Problem("请填 1 到 1440 分钟。")
            until = now + int(arg or 60) * 60
        attr = "busy_until" if op in ("忙", "结束忙碌") else "mute_until"
        c.execute(
            f"UPDATE contact SET {attr}=? WHERE world_id=? AND id=?", (until, w, contact)
        )
        people.invalidate(c, w, contact, now)
        return ("已暂缓联系。" if until else "已解除本次暂停，其他限制仍有效。"), ""
    if op == "我的资料":
        if not ctx.allows("record"):
            return (
                "本会话的云栖采集已停止。可发送 /云栖 删除资料 或 /云栖 恢复 确认。云笺资料单独管理。",
                "",
            )
        pref = address(c, ctx)
        denied = [
            k for k, v in ACTIONS.items() if ctx.grants.get(v, {}).get("effect") == "deny"
        ]
        refusal = "已拒绝" + "、".join(denied) if denied else "尚未拒绝单项用途"
        return (
            f"仅限{'本群' if s.group else '本次私聊'}\n当前称呼为{pref['name'] or '不称呼'}\n{refusal}。云笺资料单独管理。",
            "",
        )
    if op in ("称呼", "不称呼", "别名", "别叫", "重置称呼"):
        ctx.require("record")
        pref = people.detail(c, w, contact, now)["address"]
        if op in ("称呼", "别名", "别叫") and (
            not arg or len(arg) > 40 or re.search(r"@|\[CQ:|[\r\n<>]", arg)
        ):
            raise Problem("请提供 1 到 40 个字的普通称呼。")
        if op == "称呼":
            pref.update(mode="custom", preferred=arg)
        elif op == "别名":
            pref["aliases"].append(arg)
        elif op == "别叫":
            pref["forbidden"].append(arg)
            if normalize(pref["preferred"]) == normalize(arg):
                pref.update(mode="omit", preferred="")
        else:
            pref.update(mode="omit" if op == "不称呼" else "inherit", preferred="")
        people._address(c, t, Address.model_validate(pref), "self")
        people.invalidate(c, w, contact, now)
        return "已更新本会话的称呼偏好。别名只用于搜索，平台点名另行授权。", ""
    if op in ("读空气", "群主动", "群接话"):
        if not s.group or not group_admin:
            raise Problem("请由本群管理员在当前群内设置。", 403)
        group = ctx.audience
        if op == "读空气":
            if arg not in AIR:
                raise Problem("可选模式为关闭、观察、克制、自然、活跃。")
            data = people.detail(c, w, group["id"], now)["rules"]
            data["air"] = AIR[arg]
            permits = {}
            if arg != "关闭":
                permits["observe"] = Permission(effect="allow")
            if arg in ("克制", "自然", "活跃"):
                permits["air_model"] = Permission(effect="allow")
            edit = people.Edit(
                contact=s.contact,
                revision=group["revision"],
                permissions=permits,
                rules=Rules.model_validate(data),
            )
        else:
            if arg not in ("开启", "关闭"):
                raise Problem("请指定开启或关闭。")
            edit = people.Edit(
                contact=s.contact,
                revision=group["revision"],
                permissions={
                    "group_reply" if op == "群接话" else "group_open": Permission(
                        effect="allow" if arg == "开启" else "deny"
                    )
                },
            )
        people.edit(c, w, edit, now, actor="group_admin")
        return "已记录本群规则。上层限制、本人拒绝与外发开关仍有效。", ""
    if s.group:
        raise Problem("请在本人私聊中管理约定和跟进。")
    if op in ("我的约定", "约定列表"):
        jobs = rows(
            c,
            """SELECT j.id,j.origin,j.expires_at,k.topic,k.starts_at,k.reason,k.details,m.details AS terms
            FROM candidate k JOIN job j ON j.id=k.job_id AND j.world_id=k.world_id
            LEFT JOIN commitment m ON k.world_id=m.world_id AND k.commitment_id=m.id
            WHERE k.world_id=? AND k.contact_id=? AND j.state IN ('waiting','ready','running') AND j.expires_at>?
            ORDER BY k.starts_at LIMIT 12""",
            (w, contact, now),
        )
        from ..domain.core import unpack

        lines = []
        for r in jobs:
            topic = "云笺单次跟进" if r["origin"] == "yunjian" else r["topic"]
            repeat = unpack(r["terms"]).get("plan", {}).get("repeat", "once")
            timing = datetime.fromtimestamp(r["starts_at"], zone(ctx.tz)).strftime(
                "%m-%d %H:%M"
            )
            end = datetime.fromtimestamp(r["expires_at"], zone(ctx.tz)).strftime(
                "%m-%d %H:%M"
            )
            recur = next((k for k, v in REPEAT.items() if v == repeat), "单次")
            lines.append(
                f"{r['id'][:8]} {topic} · {recur} {timing} 至 {end} · {REASONS.get(r['reason'], '待处理')}"
            )
            if r["reason"] == "awaiting_consent":
                detail = unpack(r["details"])
                if detail.get("approved_text"):
                    lines.append("拟发送的文字　" + detail["approved_text"])
                if detail.get("shared") and ctx.allows("reference"):
                    lines.append("要用到的共同经历　" + detail["shared"])
                if detail.get("needs_image"):
                    lines.append("会附上图片")
        return "\n".join(lines) or "目前没有待处理的安排。", ""
    if op in ("约定", "定期", "关心"):
        kind = {"约定": "promise", "定期": "ritual", "关心": "care"}[op]
        ctx.require("record")
        ctx.require("private")
        ctx.require(kind)
        repeat = "once"
        if op == "定期":
            mode, _, arg = arg.partition(" ")
            if mode not in REPEAT:
                raise Problem("请指定每天、工作日、每周或每年，再填写首次时间和主题。")
            repeat = REPEAT[mode]
        when, topic = _time(arg, ctx.tz, now)
        photo = topic.startswith("[图]")
        plan = outreach.Plan(
            contact=contact,
            topic=topic.removeprefix("[图]"),
            kind=kind,
            start=when,
            end=when + 7200,
            repeat=repeat,
            needs_image=photo,
        )
        job = outreach.arrange(c, w, plan, now, source="self", message_id=inc.fingerprint)
        return (
            f"已登记安排 {job[:8]}，可用 /云栖 我的约定 查看。联系时段为两小时。",
            "",
        )
    if op == "确认":
        ctx.require("private")
        outreach.confirm(c, w, contact, arg, now, inc.fingerprint)
        return "已确认这项安排。您可以随时在本会话取消。", ""
    if op in ("取消", "取消跟进", "跳过", "改期"):
        ident, _, extra = arg.partition(" ")
        pending = rows(
            c,
            """SELECT j.* FROM job j JOIN candidate k ON j.id=k.job_id AND j.world_id=k.world_id
             WHERE j.world_id=? AND k.contact_id=? AND substr(j.id,1,8)=? AND j.state IN ('ready','waiting','running')""",
            (w, contact, ident),
        )
        if len(pending) != 1 or (op == "取消跟进" and pending[0]["origin"] != "yunjian"):
            raise Problem("请输入当前约定的八位编号。")
        job = pending[0]
        start = _time(extra + " 事项", ctx.tz, now)[0] if op == "改期" else 0
        outreach.change(
            c,
            w,
            job["id"],
            job["revision"],
            {"改期": "reschedule", "跳过": "skip"}.get(op, "cancel"),
            now,
            start=start,
            end=start + 7200,
            actor="self",
            owner=contact,
        )
        return "已更新本次安排。", job["id"] if job["origin"] == "yunjian" else ""
    return HELP, ""


async def execute(runtime: Any, event: Any, line: str, *, follow: bool = False) -> str:
    """Handle a verified event synchronously for identity-dependent third-party confirmation."""
    op, _, arg = line.strip().partition(" ")
    arg = arg.strip()
    a = runtime.identity.capture(
        event, runtime.context.get_config(event.unified_msg_origin), text_allowed=False
    )
    if not a or a.bot:
        raise Problem("无法确认当前会话身份。")
    inc = await runtime.identity.resolve(a)
    if not follow and op in ("", "帮助", "help"):
        return HELP
    if not inc:
        raise Problem("请先在 AstrBot 中为此会话选择人设。")
    await runtime.refresh_routes()
    if not runtime.identity.current(inc.target):
        raise Problem("会话身份正在变化，请稍后重试。")
    admin = event.is_admin()

    def local(c: DB):
        opened = _open(c, inc, op, arg, admin, a.group_admin, runtime.timezone)
        if (
            isinstance(opened, str)
            or follow
            or op in ("查找", "待办", "跟进", "指定跟进")
            or op in relay.COMMANDS
            or op in ("绘图", "发空间")
        ):
            return opened
        return opened, _handle(c, opened, op, arg, inc, a.group_admin)

    opened = await runtime.db.write(local)
    await runtime.refresh_routes()
    if isinstance(opened, str):
        return opened
    s = opened[0] if isinstance(opened, tuple) else opened
    if follow:
        return await runtime.memory.confirm(event, s)
    if op in relay.COMMANDS:
        return await runtime.relay.execute(event, inc, s, op, arg)
    if op in ("绘图", "发空间"):
        from ..services import creative

        return await creative.request(runtime, s, op, arg)
    if op in ("查找", "待办", "跟进", "指定跟进"):
        if op in ("查找", "待办"):
            return await runtime.memory.lookup(event, s, arg, pending=op == "待办")
        tz = await runtime.db.read(lambda c: access(c, s.world, s.subject, clock()).tz)
        start, query = _time(arg, tz, clock())
        return await runtime.memory.lookup(
            event,
            s,
            query,
            purpose="followup",
            start=start,
            end=start + 7200,
            specified=op == "指定跟进",
        )
    msg, job = opened[1]
    if job:
        await runtime.memory.cancel(job)
    if op in ("停止", "拒绝", "删除资料", "暂停今天"):
        await runtime.memory.revoke(s.world, s.subject)
    if op not in ("我的资料", "我的约定", "约定列表"):
        await runtime.invalidate(s.world)
    if op == "删除资料":
        await runtime.files.retire(runtime.db)
    return msg
