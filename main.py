"""AstrBot entry point for Yunqi. Registration and lifecycle only."""

import asyncio
import re
from pathlib import Path
from typing import Any, ClassVar

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse, ProviderRequest
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.star.filter.command import GreedyStr
from astrbot.core.utils.astrbot_path import get_astrbot_config_path
from pydantic import ValidationError

from .yunqi import PLUGIN
from .yunqi.domain.core import Problem
from .yunqi.host import chat, commands, presentation, supported_event
from .yunqi.runtime import ADMISSION, SHORTCUT, TURN, Runtime
from .yunqi.services import creative
from .yunqi.services.clean_output import clean_response, clean_result
from .yunqi.services.conversation import Turn
from .yunqi.storage.database import restore_file
from .yunqi.web.dashboard import Dashboard


class SupportedPlatform(filter.CustomFilter):
    """Skip unsupported platforms before the command parser can claim a message."""

    def filter(self, event: AstrMessageEvent, cfg: AstrBotConfig) -> bool:
        """Apply the platform check before parsing command arguments."""
        return supported_event(event)


class Observe(filter.CustomFilter):
    """Observe permitted events without waking the host for ordinary messages."""

    active: ClassVar[Runtime | None] = None

    def filter(self, event: AstrMessageEvent, cfg: AstrBotConfig) -> bool:
        """Use the post-admission listener only when the host has a direct message."""
        rt = self.active
        if rt and supported_event(event):
            try:
                return rt.route(event, cfg)
            except Exception as exc:
                rt._warn(exc, "routing")
        return False


class Yunqi(Star):
    """Independent character life, consent-aware conversations and proactive messaging."""

    def __init__(self, context: Context):
        super().__init__(context)
        self.root = StarTools.get_data_dir(PLUGIN)
        self.legacy_path = Path(get_astrbot_config_path()) / f"{PLUGIN}_config.json"
        self.runtime = Runtime(self, self.root, self.legacy_path)
        self.dashboard = Dashboard(self)
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        """Expose the web API and event hooks only after migrations and recovery."""
        async with self._lock:
            try:
                await self.runtime.start()
                self.dashboard.register()
                Observe.active = self.runtime
                logger.info("Yunqi started")
            except BaseException:
                self.dashboard.unregister()
                await self.runtime.stop()
                raise

    async def restore(self, name: str) -> None:
        """Quiesce the old scheduler before exchanging a verified local snapshot."""
        async with self._lock:
            if Observe.active is not self.runtime:
                raise Problem("当前实例已停止。", 409)
            Observe.active = None
            try:
                await self.runtime.db.backup("restore")
            except BaseException:
                Observe.active = self.runtime
                raise
            await self.runtime.stop()
            try:
                await asyncio.to_thread(restore_file, self.root, name)
            finally:
                self.runtime = Runtime(self, self.root, self.legacy_path)
                try:
                    await self.runtime.start()
                    Observe.active = self.runtime
                except BaseException:
                    await self.runtime.stop()
                    raise

    async def terminate(self) -> None:
        """Detach only this activation and join the workers on reload."""
        async with self._lock:
            if Observe.active is self.runtime:
                Observe.active = None
            self.dashboard.unregister()
            await self.runtime.stop()
            logger.info("Yunqi stopped")

    async def _answer(
        self, event: AstrMessageEvent, line: str, *, follow: bool = False
    ) -> str:
        event.stop_event()
        event.should_call_llm(True)
        if not self.runtime.enabled:
            return "云栖已停用。"
        try:
            return await commands.execute(self.runtime, event, line, follow=follow)
        except Problem as exc:
            return exc.message
        except ValidationError:
            return "输入格式不符合要求，请发送 /云栖 帮助。"
        except Exception as exc:
            self.runtime._warn(exc, "command")
            return "暂时无法获取操作结果，请稍后查看。"

    @filter.custom_filter(Observe, False, priority=-99)
    async def observe_message(self, event: AstrMessageEvent):
        """Observe accepted conversations and handle exact self-service controls."""
        if (
            not supported_event(event)
            or event.get_extra(ADMISSION) != self.runtime.activation
        ):
            return
        try:
            cfg = self.context.get_config(event.unified_msg_origin)
            if not self.runtime.observe(event, cfg):
                return
        except Exception as exc:
            self.runtime._warn(exc, "observe")
            return
        line = event.get_extra(SHORTCUT)
        if line:
            message = await self._answer(
                event, "" if line == "follow" else str(line), follow=line == "follow"
            )
            yield event.plain_result(message)

    @filter.command("云栖", alias={"yunqi"})
    @filter.custom_filter(SupportedPlatform, False)
    async def yunqi(self, event: AstrMessageEvent, line: GreedyStr):
        """使用 /云栖 帮助 查看本会话的称呼、约定、暂停和隐私命令。"""
        if supported_event(event):
            yield event.plain_result(await self._answer(event, str(line)))

    async def _creative_request(
        self, event: AstrMessageEvent, op: str, description: str, asset: str = ""
    ) -> str:
        turn = event.get_extra(TURN)
        text = str(event.message_str)
        pattern = (
            r"画(?:一|个|张|点|出|图|幅|给|下|一下|你|我|自己)|绘制|绘图|生成.{0,12}(?:图|插画|照片)"
            r"|(?:请|帮我|给我|为我|麻烦|能不能|可以|能否|想看你).{0,8}画"
            r"|(?:^|[\s，,。:：])画(?!画|风|家|面|技)(?=\S)"
            if op == "绘图"
            else r"(?:发|发表|发布|分享|写).{0,10}(?:空间|说说|动态)"
        )
        intent = re.search(pattern, text)
        cancellation = re.search(
            r"(?:不要|别|不用|不必|取消|停止)(?:再|给我|帮我|为我|替我)?\s*"
            + (r"(?:画|绘制|绘图|生成)" if op == "绘图" else r"(?:发|发布|发表)"),
            text,
        )
        if (
            not supported_event(event)
            or not self.runtime.enabled
            or not isinstance(turn, Turn)
            or turn.activation != self.runtime.activation
            or not intent
            or cancellation
            and cancellation.start() <= intent.start()
            or re.search(
                r"算了.{0,5}(?:别画|不要画|不用画|别发|不用发)|取消(?:绘图|发布|这次)", text
            )
        ):
            return "请在当前会话明确提出绘图或发布空间的要求。"
        key = "yunqi.creative." + op
        if event.get_extra(key):
            return "这轮已经提交过此项创作。"
        event.set_extra(key, True)
        if (
            op == "绘图"
            and not re.search(
                r"(?:我本人|我自己|我的)(?:的)?(?:自拍|肖像|画像|头像|照片)", text
            )
            and re.search(
                r"你(?:自己)?(?:给我|帮我)?(?:画|拍|发|来).{0,12}自拍"
                r"|你(?:自己)?的(?:自拍|肖像|画像|头像|照片)"
                r"|画(?:一张|张|一下|下|个)?你(?:自己|吧|呀|啊|[，。！？,!?]|$)",
                text,
            )
        ):
            description = ("当前角色本人出镜。\n" + description)[:3000]
        try:
            return await creative.request(
                self.runtime, turn.scope, op, description, asset=asset
            )
        except Problem as exc:
            return exc.message
        except ValidationError:
            return "请调整创作内容。"
        except Exception as exc:
            self.runtime._warn(exc, "creative")
            return "暂时无法提交创作任务。"

    @filter.llm_tool(name="yunqi_draw")
    async def yunqi_draw(self, event: AstrMessageEvent, scene: str):
        """用户明确提出绘图、生成插画或自拍等请求时调用。遵循角色绘图能力与额度。
        成功入队后图片将发到当前会话，勿把入队当作已经完成。

        Args:
            scene(string): 完整画面描述。画当前角色本人时写明角色名称或本人出镜，并保留用户指定的主题、预设名称、风格及要求。
        """
        return await self._creative_request(event, "绘图", scene)

    @filter.llm_tool(name="yunqi_publish_space")
    async def yunqi_publish_space(
        self, event: AstrMessageEvent, body: str, asset: str = ""
    ):
        """仅在用户明确要求发表 QQ 空间动态时调用，选择用户明确提供的公开素材。

        Args:
            body(string): 符合用户明确请求的空间正文。
            asset(string): 用户明确指定的公开作品编号，可留空。
        """
        if asset and asset not in str(event.message_str):
            return "请明确指定要发布的公开作品编号。"
        return await self._creative_request(event, "发空间", body, asset)

    @filter.on_waiting_llm_request(priority=-80)
    async def short_messages(self, event: AstrMessageEvent) -> None:
        """Coalesce opted-in private fragments before the host acquires its conversation lock."""
        if not supported_event(event):
            return
        try:
            self.runtime.ensure_conversation(event)
            if (
                self.context.get_config(event.unified_msg_origin)
                .get("agent", {})
                .get("runtime", "astrbot")
                != "astrbot"
            ):
                return
            await self.runtime.delivery.settle_previous(event.unified_msg_origin)
            await chat.coalesce(self.runtime, event)
            await presentation.before_stream(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "waiting")

    @filter.on_llm_request(priority=20)
    async def before_chat(self, event: AstrMessageEvent, req: ProviderRequest) -> None:
        """Add minimal turn-specific information to the primary request."""
        if not supported_event(event) or getattr(req, "_plugin_id", None):
            return
        try:
            self.runtime.ensure_conversation(event)
            await chat.request(self.runtime, event, req)
        except Exception as exc:
            self.runtime._warn(exc, "request")

    @filter.on_llm_response(priority=1200000)
    async def filter_model_output(self, event: AstrMessageEvent, resp: LLMResponse) -> None:
        """Remove artifacts before history, speech, and message segmentation.

        Args:
            event: Current authorized AstrBot turn.
            resp: Model-owned response being prepared by AstrBot.
        """
        if not supported_event(event) or not self.runtime.enabled:
            return
        try:
            if clean_response(resp):
                await presentation.discard(self.runtime, event)
            else:
                await presentation.enforce_address(self.runtime, event, resp)
        except Exception as exc:
            self.runtime._warn(exc, "response_filter")

    @filter.on_decorating_result(priority=1200000)
    async def filter_result(self, event: AstrMessageEvent) -> None:
        """Clean only model-owned parts before any speech or split delivery.

        Args:
            event: Host event in the delivery preparation stage.
        """
        if not supported_event(event) or not self.runtime.enabled:
            return
        try:
            if clean_result(event.get_result()):
                await presentation.discard(self.runtime, event)
            else:
                await presentation.enforce_address(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "result_filter")

    @filter.on_llm_response(priority=-10)
    async def record_usage(self, event: AstrMessageEvent, resp: LLMResponse) -> None:
        """Strip transient delivery instructions before history and observe provider usage."""
        if not supported_event(event):
            return
        try:
            presentation.clean(self.runtime, event, resp)
            await chat.response(self.runtime, event, resp)
        except Exception as exc:
            self.runtime._warn(exc, "response")

    @filter.on_agent_done(priority=-20)
    async def completed(
        self, event: AstrMessageEvent, run_context: Any, response: LLMResponse | None
    ) -> None:
        """Capture only a verified assistant turn before native delivery."""
        if not supported_event(event):
            return
        try:
            await presentation.done(self.runtime, event, run_context, response)
        except Exception as exc:
            self.runtime._warn(exc, "done")

    @filter.on_decorating_result(priority=-90)
    async def attach_work(self, event: AstrMessageEvent) -> None:
        """Allow a requested work to travel with an appropriate host answer."""
        if not supported_event(event):
            return
        try:
            if presentation.pending(event):
                return
            await chat.decorate(self.runtime, event)
            await presentation.decorate(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "decorate")

    @filter.after_message_sent(priority=20)
    async def after_sent(self, event: AstrMessageEvent) -> None:
        """Retire a proactive candidate only on verified delivery evidence."""
        if not supported_event(event):
            return
        try:
            if presentation.pending(event):
                return
            await chat.after_sent(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "after_sent")
