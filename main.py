"""AstrBot entry point for Yunqi. Registration and lifecycle only."""

import asyncio
from copy import copy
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
from .yunqi.domain.core import Problem, digest
from .yunqi.host import chat, commands, presentation, supported_event
from .yunqi.runtime import ADMISSION, SHORTCUT, TURN, Runtime
from .yunqi.services import creative
from .yunqi.services.clean_output import clean_response, clean_result
from .yunqi.storage.database import restore_file
from .yunqi.web.dashboard import Dashboard


class SupportedPlatform(filter.CustomFilter):
    """Skip unsupported platforms before the command parser can claim a message."""

    def filter(self, event: AstrMessageEvent, cfg: AstrBotConfig) -> bool:
        """Apply the platform check before parsing command arguments."""
        return bool(
            Observe.active
            and supported_event(event)
            and Observe.active.adapter_enabled(event, commands=True)
        )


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
        self.runtime.turns.interrupt(str(event.unified_msg_origin))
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
            or not await self.runtime.accepts(event)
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
        if supported_event(event) and await self.runtime.accepts(event, command=str(line)):
            yield event.plain_result(await self._answer(event, str(line)))

    async def _creative_request(
        self,
        event: AstrMessageEvent,
        op: str,
        description: str,
        asset: str = "",
        self_portrait: bool = False,
    ) -> str:
        """Submit a model-selected creation using the authenticated conversation."""
        if not supported_event(event) or not await self.runtime.accepts(event):
            return "当前角色未在此平台启用创作工具。"
        if not self.runtime.enabled:
            return "云栖已停用。"
        # Coalesce identical tool retries while allowing different requests in
        # the same turn. Actual limits are reserved transactionally by the queue.
        lock = event.get_extra("yunqi.creative.lock")
        if lock is None:
            lock = asyncio.Lock()
            event.set_extra("yunqi.creative.lock", lock)
        key = digest(op, description.strip(), asset, self_portrait)
        async with lock:
            results = event.get_extra("yunqi.creative.results") or {}
            if key in results:
                return results[key]
            try:
                scope = await creative.event_scope(self.runtime, event)
                result = await creative.request(
                    self.runtime,
                    scope,
                    op,
                    description,
                    asset=asset,
                    self_portrait=self_portrait,
                )
                results[key] = result
                event.set_extra("yunqi.creative.results", results)
                return result
            except Problem as exc:
                return exc.message
            except ValidationError:
                return "请调整创作内容。"
            except Exception as exc:
                self.runtime._warn(exc, "creative")
                return "暂时无法提交创作任务。"

    @filter.llm_tool(name="yunqi_draw")
    async def yunqi_draw(
        self, event: AstrMessageEvent, scene: str, self_portrait: bool = False
    ):
        """使用云栖绘图能力生成插画、自拍、示意图或其他画面。结合当前对话理解创作需求后调用。
        任务受绘图能力与额度控制。成功入队后会将图片发送到当前会话。

        Args:
            scene(string): 描述希望生成的画面，保留对话中的主题、场景、风格和具体要求。可写明场景预设名称。
            self_portrait(boolean): 当前角色本人出镜时设为 true，使用已设置的角色形象和可用自我参考图。
        """
        return await self._creative_request(
            event, "绘图", scene, self_portrait=self_portrait
        )

    @filter.llm_tool(name="yunqi_publish_space")
    async def yunqi_publish_space(
        self, event: AstrMessageEvent, body: str, asset: str = ""
    ):
        """根据当前对话和角色意愿发表 QQ 空间图文动态，使用已配置账号、可见范围和发布权限。

        Args:
            body(string): 准备发表的空间动态正文。
            asset(string): 可选的本角色可发布作品编号，留空时发表文字动态。
        """
        return await self._creative_request(event, "发空间", body, asset)

    @filter.on_waiting_llm_request(priority=-80)
    async def short_messages(self, event: AstrMessageEvent) -> None:
        """Coalesce opted-in private fragments before the host acquires its conversation lock."""
        if not supported_event(event) or not await self.runtime.accepts(event):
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
        if not supported_event(event) or not await self.runtime.accepts(event):
            tools = getattr(req, "func_tool", None)
            if tools and any(
                getattr(tool, "name", "") in ("yunqi_draw", "yunqi_publish_space")
                for tool in getattr(tools, "tools", ())
            ):
                req.func_tool = copy(tools)
                req.func_tool.remove_tool("yunqi_draw")
                req.func_tool.remove_tool("yunqi_publish_space")
            return
        if getattr(req, "_plugin_id", None):
            return
        try:
            self.runtime.ensure_conversation(event)
            await chat.request(self.runtime, event, req)
        except Exception as exc:
            self.runtime._warn(exc, "request")
            if event.get_platform_name() != "aiocqhttp":
                return
        try:
            await chat.attach_group_identity(self.runtime, event, req)
        except Exception as exc:
            self.runtime._warn(exc, "group_identity")

    @filter.on_llm_response(priority=1200000)
    async def filter_model_output(self, event: AstrMessageEvent, resp: LLMResponse) -> None:
        """Remove artifacts before history, speech, and message segmentation.

        Args:
            event: Current authorized AstrBot turn.
            resp: Model-owned response being prepared by AstrBot.
        """
        if not supported_event(event) or not await self.runtime.accepts(event):
            return
        try:
            if clean_response(
                resp, context_stamp=getattr(event.get_extra(TURN), "context_stamp", None)
            ):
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
        if not supported_event(event) or not await self.runtime.accepts(event):
            return
        try:
            if clean_result(
                event.get_result(),
                context_stamp=getattr(event.get_extra(TURN), "context_stamp", None),
            ):
                await presentation.discard(self.runtime, event)
            else:
                await presentation.enforce_address(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "result_filter")

    @filter.on_llm_response(priority=-10)
    async def record_usage(self, event: AstrMessageEvent, resp: LLMResponse) -> None:
        """Strip transient delivery instructions before history and observe provider usage."""
        if not supported_event(event) or not await self.runtime.accepts(event):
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
        if not supported_event(event) or not await self.runtime.accepts(event):
            return
        try:
            await presentation.done(self.runtime, event, run_context, response)
        except Exception as exc:
            self.runtime._warn(exc, "done")

    @filter.on_decorating_result(priority=-90)
    async def attach_work(self, event: AstrMessageEvent) -> None:
        """Allow a requested work to travel with an appropriate host answer."""
        if not supported_event(event) or not await self.runtime.accepts(event):
            return
        try:
            if presentation.pending(event):
                return
            await chat.decorate(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "attach_work")
        try:
            await presentation.decorate(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "decorate")

    @filter.after_message_sent(priority=20)
    async def after_sent(self, event: AstrMessageEvent) -> None:
        """Retire a proactive candidate only on verified delivery evidence."""
        if not supported_event(event) or not await self.runtime.accepts(event):
            return
        try:
            if presentation.pending(event):
                return
            await chat.after_sent(self.runtime, event)
        except Exception as exc:
            self.runtime._warn(exc, "after_sent")
