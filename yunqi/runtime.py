"""Own the bounded intake, runtime leases, cache invalidation and worker lifetimes."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import Any

from astrbot.api import logger

from . import VERSION
from .adapters.directory import Directory
from .adapters.images import Files, Images
from .adapters.providers import Providers
from .adapters.publishing import Publisher
from .adapters.vision import Vision
from .adapters.yunjian import CONFIRM, Yunjian
from .diagnostics import aggregate
from .domain.core import Incoming, Problem, Scope, Target, clock, digest, uid
from .domain.policy import access
from .domain.regions import cities
from .host.commands import natural
from .host.identity import HostIdentity, admitted, directed
from .jobs import background, leases
from .jobs.dispatch import Dispatch
from .services import (
    bindings,
    book,
    conversation,
    people,
    preferences,
    primary,
    profile_learning,
    receipts,
)
from .services.air import SENSITIVE, Air
from .services.delivery import Delivery
from .services.learning import Learning
from .services.local_context import Weather
from .services.prompts import Prompts
from .services.relay import Relay
from .services.turns import Turns
from .storage.database import DB, Database, one, rows, value

INTAKE = "yunqi.arrival.v1"
SHORTCUT = "yunqi.command.v1"
TURN = "yunqi.turn.v1"
ADMISSION = "yunqi.admission.v1"


class Runtime:
    """Per-activation resources. Long-lived objects never retain a host message event."""

    def __init__(self, owner: Any, root: Path, legacy_path: Path | None = None):
        self.activation = uid()
        self.owner = owner
        self.context = owner.context
        self.root = root
        self.identity = HostIdentity(self.context)
        self.directory = Directory(self)
        self.relay = Relay(self)
        self.weather = Weather()
        self.stats = {"observed": 0, "joined": 0, "rejected": 0, "last_seen": 0}
        self.discovery: dict[str, str] = {}
        self.db = Database(root)
        self.preferences = preferences.Store(self.db, legacy_path)
        self.files = Files()
        self.memory = Yunjian(
            owner,
            self.db,
            lambda: self.preferences.current.yunjian_enabled,
            lambda: self.preferences.current.memory_scope,
        )
        self.running = False
        self.wake = asyncio.Event()
        self._publish = asyncio.Event()
        self._intake: asyncio.Queue = asyncio.Queue(256)
        self._effects: asyncio.Queue = asyncio.Queue(64)
        self._air_effects: asyncio.Queue = asyncio.Queue(16)
        self._workers: list[asyncio.Task] = []
        self._watch: set[tuple[str, str]] = set()
        self._ticks: OrderedDict[tuple[str, str], int] = OrderedDict()
        self.recalled: OrderedDict[str, None] = OrderedDict()
        self._pending_recalls: set[str] = set()
        self._counter = 0
        self.turns = Turns()
        self.profile_samples = profile_learning.ProfileSamples()
        self._similar: OrderedDict[str, tuple[int, list[str]]] = OrderedDict()
        self._refresh_lock = asyncio.Lock()
        self._sync_lock = asyncio.Lock()
        self._admin_lock = asyncio.Lock()
        self._admin_at: dict[str, int] = {}
        self._synced_at = 0
        self.errors = 0
        self.dropped = 0

    @property
    def timezone(self) -> str:
        """Apply the installation time zone to newly discovered worlds only."""
        return self.preferences.current.timezone

    @property
    def enabled(self) -> bool:
        """Suspend runtime work independently of the authenticated maintenance page."""
        return self.running and self.preferences.current.enabled

    def guard(self) -> bool:
        """Suspend all active transports, without disabling local browsing."""
        return not self.enabled or self.preferences.current.outbound_guard

    def model_guard(self) -> bool:
        """Block cloud and local inference requests originating from this plugin."""
        return not self.enabled or self.preferences.current.background_guard

    async def start(self) -> None:
        """Load validated resources before accepting incoming messages."""
        await self.files.run(cities)
        self.prompts = await self.files.run(Prompts)
        self.providers = Providers(
            self.context,
            self.db,
            self.prompts,
            self.model_guard,
            defaults=lambda: self.preferences.current.models,
            policies=lambda: self.preferences.current.model_policy,
        )
        self.images = Images(self.db, self.files, self.providers)
        self.vision = Vision(self.providers, self.files)
        self.publisher = Publisher(self.db, self.identity, self.guard)
        self.learning = Learning(self.db, self.providers)
        self.delivery = Delivery(self)
        self.air = Air(
            self.db,
            self.providers,
            self.delivery.history,
            group_owner=self.directory.group_owner,
            generation=self.generation,
        )
        self.dispatch = Dispatch(
            self.db,
            self.identity,
            self.providers,
            self.memory,
            self.air,
            self.guard,
            self.generation,
            self.delivery,
            catalog=self.learning.catalog,
        )
        self.work = background.Work(self)
        await self.db.open()
        if await self.preferences.open():
            logger.info("Yunqi imported native settings with mapping version 1")
        await self.db.write(
            lambda c: (leases.recover(c, clock()), receipts.recover(c, clock()))
        )
        await self.delivery.audio.open()
        await self.identity.refresh(True)
        await self.refresh_routes()
        await self.refresh_admins(force=True)
        # Reconsider existing schedules on startup; nomination is idempotent and
        # dispatch still observes the conversation's configured delivery windows.
        await self.db.write(
            lambda c: c.execute(
                "UPDATE cycle SET next_at=min(next_at,?) WHERE kind='initiative'",
                (clock(),),
            )
        )
        self.running = True
        schema, roles, endpoints = await self.db.read(
            lambda c: (
                value(c, "SELECT max(version) FROM schema_migration"),
                value(c, "SELECT count(*) FROM live_target WHERE state='active'"),
                value(c, "SELECT count(*) FROM routed_audience WHERE state='active'"),
            )
        )
        logger.info(
            "Yunqi ready version=%s schema=%s enabled=%s personas=%s roles=%s logins=%d endpoints=%s outbound_paused=%s models_paused=%s",
            VERSION,
            schema,
            self.enabled,
            len(
                [
                    p
                    for p in self.identity.personas.values()
                    if not p.key.startswith("reserved:")
                ]
            ),
            roles,
            len(self.identity.accounts),
            endpoints,
            self.guard(),
            self.model_guard(),
        )
        if not self.identity.inventoried:
            logger.warning(
                "Yunqi persona inventory pending. Check the host persona service and database availability."
            )
        operations = [
            self._listen,
            self._schedule,
            self._maintenance,
            self._publish_due,
            self._space_scan,
            self.dispatch.worker,
            self.dispatch.worker,
            self._optional,
            self._optional,
        ]
        self._workers = [
            asyncio.create_task(f(), name="yunqi:" + f.__name__) for f in operations
        ]
        self._workers.extend(
            asyncio.create_task(self._optional(air_only=True), name="yunqi:air")
            for _ in range(2)
        )
        self._workers.extend(
            asyncio.create_task(self.work.worker(flag), name="yunqi:" + label)
            for flag, label in ((False, "planner"), (True, "images"))
        )
        self._workers.append(
            asyncio.create_task(self.weather.run(self.db), name="yunqi:weather")
        )
        self._workers.append(
            asyncio.create_task(self.sync_sessions(), name="yunqi:sessions")
        )
        self.work.wake()
        self.wake.set()

    async def stop(self) -> None:
        """Cancel workers, end transient grants and close every owned resource in reverse order."""
        self.running = False
        self.turns.clear()
        self.relay.invalidate()
        if hasattr(self, "dispatch"):
            self.dispatch.running = False
            self.delivery.invalidate()
        for task in self._workers:
            task.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        while not self._intake.empty():
            _, future, _ = self._intake.get_nowait()
            if future and not future.done():
                future.set_result(None)
            self._intake.task_done()
        for queue in (self._effects, self._air_effects):
            while not queue.empty():
                queue.get_nowait()
                queue.task_done()
        try:
            async with asyncio.timeout(5):
                await self.memory.revoke()
        except Exception:
            logger.warning("Yunqi transient grants have expired locally")
        await self.directory.close()
        # Startup may have failed between any two component constructors.
        # Do not mask that error or skip closing earlier resources.
        if hasattr(self, "images"):
            await self.images.close()
        if hasattr(self, "providers"):
            self.providers.clear()
        if hasattr(self, "air"):
            self.air.clear()
        if hasattr(self, "learning"):
            self.learning.clear()
        self.profile_samples.clear()
        if hasattr(self, "vision"):
            self.vision.clear()
        if hasattr(self, "delivery"):
            await self.delivery.close()
        await self.db.close()
        await self.files.close()

    async def session(self, w: str, epoch: int, contact: str = "") -> str:
        """Resolve an active session for inheritance. Never substitute an unrelated world."""

        def current(c: DB):
            bindings.binding(c, w, epoch)
            args = [w, epoch]
            condition = ""
            if contact:
                ctx = access(c, w, contact, clock())
                ctx.require("reference")
                condition = " AND r.audience_id=?"
                args.append(ctx.contact["audience_id"])
            return rows(
                c,
                """SELECT d.*, r.umo,a.group_id FROM route r
                JOIN routed_audience d USING(world_id,audience_id,epoch)
                JOIN audience a ON a.world_id=r.world_id AND a.id=r.audience_id
                WHERE r.world_id=? AND r.epoch=? AND d.state='active' AND d.platform!='webchat'"""
                + condition
                + " ORDER BY r.seen_at DESC LIMIT 2",
                args,
            )

        options = await self.db.read(current)
        if len(options) != 1:
            return ""
        item = options[0]
        target = Target.from_row(item)
        try:
            async with asyncio.timeout(3):
                if (
                    await self.identity.selected(
                        target.adapter,
                        target.bot_account,
                        item["umo"],
                        item["group_id"] or "",
                    )
                    == target
                ):
                    return item["umo"]
        except Exception:
            pass
        return ""

    async def model_context(self, w: str, epoch: int) -> dict:
        """Expose only the resolved text provider, never routing keys or private session data."""
        try:
            umo = await self.session(w, epoch)
            if umo:
                async with asyncio.timeout(2):
                    ident = await self.context.get_current_chat_provider_id(umo)
                return next(
                    (
                        p
                        for p in self.providers.catalog()
                        if p["id"] == ident and p["kind"] == "text"
                    ),
                    {},
                )
        except Exception:
            pass
        return {}

    async def refresh_admins(self, w: str = "", *, force: bool = False) -> None:
        """Resolve administrator membership through each verified host configuration.

        Args:
            w: Restrict the scan to a single role when viewing or confirming it.
            force: Refresh before a permission-sensitive cross-session action.
        """
        async with self._admin_lock:
            now = clock()
            if (
                not force
                and now - max(self._admin_at.get(w, 0), self._admin_at.get("", 0)) < 10
            ):
                return
            source = await self.db.read(lambda c: primary.origins(c, w))
            grants = []
            for i, r in enumerate(source):
                if i and i % 64 == 0:
                    await asyncio.sleep(0)
                if not self.identity.current(Target.from_row(r)):
                    continue
                try:
                    cfg = self.context.get_config(r["umo"])
                    ids = cfg.get("admins_id", [])
                    if isinstance(ids, list) and admitted(
                        cfg, r["umo"], r["platform"], r["group_id"], host_admin=True
                    ):
                        grants.extend(
                            (r["world_id"], r["epoch"], r["umo"], ident)
                            for ident in set(x for x in ids if isinstance(x, str) and x)
                        )
                except Exception as exc:
                    self._warn(exc, "administrator_profile")
            await self.db.write(lambda c: primary.sync(c, w, grants, now))
            if not w or len(self._admin_at) >= 128:
                self._admin_at.clear()
            self._admin_at[w] = now

    async def sync_sessions(self) -> int:
        """Refresh bounded host session metadata without reading any message history.

        Returns:
            Number of newly attached users and groups. Existing contacts keep
            their consent, timestamps, nicknames, and last message generation.
        """
        if (
            not self.enabled
            or not self.identity.inventoried
            or self._sync_lock.locked()
            or clock() - self._synced_at < 12
        ):
            return 0
        async with self._sync_lock:
            self._synced_at = clock()
            try:
                async with asyncio.timeout(5):
                    recent = await self.identity.recent()
                if not recent or not self.enabled:
                    return 0
                added = await self.db.write(
                    lambda c: people.attach(c, recent, self.timezone)
                )
                if added:
                    await self.refresh_admins(force=True)
                    await self.refresh_routes()
                logger.info(
                    "Yunqi refreshed current host sessions verified=%d added=%d",
                    len(recent),
                    added,
                )
                return added
            except (AttributeError, NotImplementedError):
                logger.debug("Yunqi recent session metadata not supported by this host")
            except Exception as exc:
                self._warn(exc, "sync_sessions")
        return 0

    async def refresh_routes(self, *, force: bool = False) -> None:
        """Share one persona snapshot and subscribe to effectively permitted passive groups."""
        async with self._refresh_lock:
            if force:
                await self.identity.refresh(True)
            if self.identity.changed and self.identity.inventoried:
                self.identity.changed = False
                try:
                    changed, created = await self.db.write(
                        lambda c: (
                            bindings.reconcile(c, self.identity, clock()),
                            bindings.provision(c, self.identity, self.timezone, clock()),
                        )
                    )
                except BaseException:
                    self.identity.changed = True
                    raise
                if created or changed:
                    logger.info(
                        "Yunqi synchronized host personas added=%d changed=%d",
                        created,
                        len(changed),
                    )
                if changed:
                    self.turns.clear()
                for w in changed:
                    self.relay.invalidate(w)
                    self.directory.invalidate(w)
                    self.delivery.invalidate(w)
                    self.air.clear(w)
                    self.learning.clear(w)
                    self.profile_samples.clear(w)
                    self.vision.clear()
                    await self.memory.revoke(w)
            active = await self.db.read(lambda c: people.watched_groups(c, clock()))
            self._watch = {(x["adapter"], x["group_id"]) for x in active}
            self.turns.active = bool(
                await self.db.read(
                    lambda c: value(
                        c,
                        """SELECT 1 FROM world_settings s
                JOIN binding_head b USING(world_id),json_each(s.settings,'$.features') flag
                WHERE b.state='active' AND flag.value='merge' LIMIT 1""",
                    )
                )
            )

    async def invalidate(self, w: str = "") -> None:
        """Invalidate derivative caches before acknowledging a policy or configuration write."""
        self.relay.invalidate(w)
        self.delivery.invalidate(w)
        self.directory.invalidate(w)
        self.weather.wake()
        self.air.clear(w)
        self.learning.clear(w)
        self.profile_samples.clear(w)
        self.vision.clear()
        self.providers.clear()
        self._similar.clear()
        self.turns.clear()
        await self.refresh_routes()
        self.wake.set()
        self.work.wake()

    def generation(self, umo: str, group: str) -> int:
        """Read a local arrival sequence immediately, including during database backpressure."""
        return self._ticks.get((umo.split(":", 1)[0], group or umo), 0)

    def route(self, event: Any, cfg: Any) -> bool:
        """Delay direct intake until host checks complete. Never wake a passive group."""
        if not self.enabled or event.get_extra("action_type") == "live":
            return False
        raw = getattr(event.message_obj, "raw_message", None)
        if (
            isinstance(raw, dict)
            and raw.get("notice_type") in ("friend_recall", "group_recall")
            and raw.get("post_type") == "notice"
        ):
            return self.observe(event, cfg)
        if directed(event, cfg):
            event.set_extra(ADMISSION, self.activation)
            return True
        if event.get_group_id():
            self.observe(event, cfg)
        else:
            self.delivery.observe(event)
        return False

    def ensure_conversation(self, event: Any) -> None:
        """Admit direct host chat when a higher-priority handler consumed the earlier stage.

        Args:
            event: A host event already accepted for an LLM request.
        """
        if (
            not self.enabled
            or event.get_extra(INTAKE) is not None
            or event.get_extra(TURN)
            or event.get_extra(SHORTCUT)
            or getattr(event.get_extra("provider_request"), "_plugin_id", None)
            or event.is_stopped()
            or event.get_extra("action_type") == "live"
            or event.get_extra("agent_stop_requested")
        ):
            return
        cfg = self.context.get_config(event.unified_msg_origin)
        if not directed(event, cfg) or event.message_str.lstrip().startswith(
            ("/", "!", "！", "#")
        ):
            return
        # A handler may store parsed parameters for an ordinary conversation. The
        # host's normal request stage is authoritative for this accepted chat.
        self.observe(event, cfg, chat=True)

    def observe(self, event: Any, cfg: Any, *, chat: bool = False) -> bool:
        """Capture authorized direct chat or explicitly enabled ambient group input."""
        if not self.enabled:
            return False
        event.set_extra(ADMISSION, None)
        self.delivery.observe(event)
        group = str(event.get_group_id() or "")
        key = (str(event.get_platform_id() or ""), group or str(event.unified_msg_origin))
        wake = directed(event, cfg)
        raw = getattr(event.message_obj, "raw_message", None)
        withdrawal = (
            isinstance(raw, dict)
            and raw.get("post_type") == "notice"
            and raw.get("notice_type") == ("group_recall" if group else "friend_recall")
            and event.get_platform_name() == "aiocqhttp"
            and str(raw.get("group_id") or "") == group
            and str(raw.get("self_id")) == str(event.get_self_id())
        )
        if key in self._ticks or wake or not group or key in self._watch or withdrawal:
            self._counter += 1
            self._ticks[key] = self._counter
            self._ticks.move_to_end(key)
            if len(self._ticks) > 8192:
                self._ticks.popitem(last=False)
        # Even a group with passive replies off can supply host history on @.
        if withdrawal:
            sender = str(raw.get("user_id") or "")
            message_id = str(raw.get("message_id") or "")
            if group:
                self.air.retract(
                    key[0],
                    str(event.get_self_id()),
                    group,
                    sender,
                    message_id,
                    self._ticks[key],
                )
            if sender and message_id:
                source = digest(
                    key[0],
                    str(event.get_self_id()),
                    str(event.unified_msg_origin),
                    sender,
                    message_id,
                )
                self.recalled[source] = None
                if len(self.recalled) > 256:
                    self.recalled.popitem(last=False)
                # Coalesce notices even when normal intake is saturated.
                if len(self._pending_recalls) < 256:
                    self._pending_recalls.add(source)
                if self._intake.empty():
                    self._intake.put_nowait((None, None, self._ticks[key]))
            return False
        if not wake and (not group or key not in self._watch):
            return False
        text = event.message_str.strip()
        if CONFIRM.fullmatch(text.lstrip("/")):
            event.should_call_llm(True)
            if self.memory.accepts(event):
                event.set_extra(SHORTCUT, "follow")
                return True
            return False
        if wake and (line := natural(text)):
            event.set_extra(SHORTCUT, line)
            return True
        if event.get_extra(INTAKE) is not None or text.split(" ", 1)[0].lower().lstrip(
            "/"
        ) in ("云栖", "yunqi", "云笺", "yj", "yunjian"):
            return False
        if self._intake.full():
            self.dropped += 1
            self._miss(key[0], "overload")
            return False
        self.stats["observed"] += 1
        a = self.identity.capture(event, cfg)
        if a is None or a.bot:
            if a is None and wake and key[0] and len(self.discovery) < 128:
                self._miss(key[0], "identity")
            return False
        if a.platform == "aiocqhttp" and a.group:
            self.directory.observe_group_owner(event)
        # A consumed slash may have been only the host's conversation prefix.
        if (
            wake
            and a.command
            and event.get_extra("_consumed_wake_prefix")
            and not text.startswith(("/", "!", "！", "#"))
            and not event.get_extra("handlers_parsed_params")
            and not event.get_extra("parsed_params")
            and event.get_extra("activated_handlers") is not None
        ):
            a = replace(a, command=False)
        if (
            chat
            and a.command
            and not text.startswith(("/", "!", "！", "#", "云栖 ", "云笺 "))
        ):
            a = replace(a, command=False)
        if a.command:
            # A real command registers through its command handler only. It should
            # never consume a conversation fingerprint before an admitted chat.
            return False
        future = (
            asyncio.get_running_loop().create_future() if a.wake and not a.command else None
        )
        if future is not None:
            event.set_extra(INTAKE, future)
        self._intake.put_nowait((a, future, self._ticks[key]))
        return False

    def _record(self, c: DB, i: Incoming):
        active = bool(i.group and (i.target.adapter, i.group) in self._watch)
        if i.group and not i.wake:
            if not active:
                return None
            b = bindings.locate(c, i)
            if not b or b["state"] != "active":
                return None
            aid = value(
                c,
                """SELECT a.id FROM audience a JOIN audience_endpoint d ON a.world_id=d.world_id AND a.id=d.audience_id
                   WHERE a.world_id=? AND a.group_id=? AND d.platform=? AND d.adapter=? AND d.bot_account=? LIMIT 1""",
                (
                    b["world_id"],
                    i.group,
                    i.target.platform,
                    i.target.adapter,
                    i.target.bot_account,
                ),
            )
            if not aid:
                return None
            ctx = access(c, b["world_id"], aid, i.at)
            if (
                not ctx.allows("observe")
                or not ctx.allows("record")
                or (ctx.rules.air == "off" and not ctx.allows("group_reply"))
            ):
                return None
            existing = one(
                c,
                """SELECT t.id,t.hidden FROM contact t JOIN person_source p ON p.world_id=t.world_id AND p.id=t.person_id
                WHERE t.world_id=? AND t.audience_id=? AND p.account_id=?""",
                (b["world_id"], aid, i.user),
            )
            if existing and (
                existing["hidden"]
                or not access(c, b["world_id"], existing["id"], i.at).allows("observe")
            ):
                return None
        if i.wake and not i.command and not bindings.discover(c, i, self.timezone):
            return None
        s = people.ingest(c, i, observing=active)
        if not s:
            return None
        ctx = access(c, s.world, s.subject, i.at)
        if not ctx.allows("record"):
            return None
        conversation.arrived(c, s, i)
        delay = 0
        if active and ctx.allows("observe"):
            shift = (
                value(
                    c,
                    """SELECT sum(CASE feedback WHEN 'skip' THEN 1 WHEN 'reply' THEN -1 ELSE 0 END)
                   FROM (SELECT feedback FROM observation WHERE world_id=? AND contact_id=?
                   AND feedback IS NOT NULL AND at>=? ORDER BY at DESC LIMIT 5)""",
                    (s.world, s.contact, i.at - 7 * 86400),
                )
                or 0
            )
            delay = max(3, min(8, ctx.rules.air_delay + max(-2, min(2, shift))))
        return s, ctx, delay

    def effect(self, *task) -> None:
        """Drop optional, short-lived work first if the queue is saturated."""
        queue = self._air_effects if task[0] == "air" else self._effects
        if queue.full():
            self.dropped += 1
            if queue is self._effects:
                return
            _, _, dropped = queue.get_nowait()
            self.air.release(dropped)
            queue.task_done()
        queue.put_nowait(task)

    async def _listen(self) -> None:
        while self.running:
            a, future, tick = await self._intake.get()
            result = None
            try:
                if self._pending_recalls:
                    batch = tuple(self._pending_recalls)
                    await self.db.write(
                        lambda c, keys=batch: (
                            c.execute(
                                f"""DELETE FROM proposal WHERE kind='relation'
                            AND json_extract(body,'$.project_idea.source') IN ({",".join("?" for _ in keys)})""",
                                keys,
                            ).rowcount
                        )
                    )
                    self._pending_recalls.difference_update(batch)
                if a is None:
                    continue
                inc = await self.identity.resolve(a)
                if not self.enabled or not inc:
                    if a.wake and not a.command and self.enabled:
                        self._miss(a.adapter, "persona")
                    continue
                if inc.group and tick <= self.air.last_recall(inc.target, inc.group)[1]:
                    continue
                if self.identity.changed:
                    await self.refresh_routes()
                if not self.identity.current(inc.target):
                    continue
                record = await self.db.write(lambda c, inc=inc: self._record(c, inc))
                if not record:
                    if inc.wake and not inc.command:
                        self._miss(a.adapter, "policy")
                    continue
                if inc.wake and not inc.command:
                    self.discovery.pop(a.adapter, None)
                s, ctx, delay = record
                if inc.group and tick <= self.air.last_recall(inc.target, inc.group)[1]:
                    continue
                result = s, inc, ctx
                self.directory.observe(s, inc, ctx)
                if (
                    inc.group
                    and inc.wake
                    and not delay
                    and (inc.target.adapter, inc.group) not in self._watch
                    and ctx.allows("observe")
                    and (ctx.rules.air != "off" or ctx.allows("group_reply"))
                ):
                    await self.refresh_routes()
                if inc.wake and not inc.command:
                    self.stats["joined"] += 1
                    self.stats["last_seen"] = inc.at
                    kind = "group" if inc.group else "private"
                    if count := aggregate("intake.ok." + kind, 30):
                        logger.info(
                            "Yunqi conversation attached channel=%s accepted=%d total=%d",
                            kind,
                            count,
                            self.stats["joined"],
                        )
                if delay:
                    self.air.feed(
                        s, inc, delay, remember=ctx.allows("reference"), tick=tick
                    )
                    self.wake.set()
                elif inc.group and ctx.allows("observe") and ctx.allows("reference"):
                    self.air.remember(s, inc)
                if (
                    not self.model_guard()
                    and not inc.command
                    and all(
                        ctx.allows(x) for x in ("learn", "record", "reference", "relation")
                    )
                    and (
                        inc.wake
                        or (inc.group and ctx.allows("observe") and ctx.allows("air_model"))
                    )
                ):
                    for group in (False, True) if inc.group else (False,):
                        samples = self.profile_samples.collect(s, inc, group=group)
                        if samples:
                            self.effect(
                                "contact_profile", s, {"samples": samples, "group": group}
                            )
                if (
                    "learning" in ctx.config.features
                    and (ctx.config.study.expression or ctx.config.study.jargon)
                    and ctx.allows("learn")
                    and ctx.allows("record")
                    and ctx.allows("reference")
                    and not self.model_guard()
                ):
                    if samples := self.learning.collect(s, inc, ctx.config.study):
                        self.effect("learn", s, samples)
                if (
                    "semantic" in ctx.config.features
                    and ctx.allows("semantic")
                    and ctx.allows("reference")
                    and not self.model_guard()
                    and inc.wake
                    and not inc.command
                    and not SENSITIVE.search(inc.text)
                    and conversation.stage_for(inc.text) in ("opening", "follow")
                ):
                    self.effect("semantic", s, (inc.text, ctx))
            except Exception as exc:
                self._warn(exc, "intake")
            finally:
                if future and not future.done():
                    future.set_result(result)
                self._intake.task_done()

    def similar(self, s: Scope, text: str) -> list[str]:
        """Read precomputed hits without waiting for a network call on the main path."""
        key = digest(s.world, s.subject, s.epoch, s.policy, s.umo)
        entry = self._similar.get(digest(key, text))
        if (
            (not entry or entry[0] <= clock())
            and not s.group
            and conversation.stage_for(text) == "follow"
        ):
            entry = self._similar.get(digest(key, s.generation - 1))
        return entry[1] if entry and entry[0] > clock() else []

    async def _optional(self, *, air_only: bool = False) -> None:
        queue = self._air_effects if air_only else self._effects
        while self.running:
            kind, s, payload = await queue.get()
            try:
                if not self.enabled or clock() - s.at > 180:
                    continue
                route = await self.db.read(
                    lambda c, s=s: one(
                        c,
                        "SELECT * FROM routed_audience WHERE world_id=? AND state='active' AND epoch=? AND audience_id=?",
                        (s.world, s.epoch, s.audience),
                    )
                )
                if not route:
                    continue
                target = Target.from_row(route)
                async with asyncio.timeout(4):
                    if (
                        await self.identity.selected(
                            target.adapter, target.bot_account, s.umo, s.group
                        )
                        != target
                    ):
                        continue
                if kind == "air":
                    await self.air.evaluate(
                        payload,
                        allow_model=not (self.guard() or self.model_guard()),
                        persona=self.identity.persona(target),
                    )
                    self.wake.set()
                    if (
                        not self.model_guard()
                        and payload.tick == self.generation(s.umo, s.group)
                        and len(set(payload.members)) > 1
                        and len(payload.parts) >= 3
                    ):
                        self.effect(
                            "contact_profile",
                            s,
                            {
                                "samples": [
                                    (member, item.text[:240])
                                    for member, item in zip(
                                        payload.members, payload.parts, strict=True
                                    )
                                ],
                                "group": True,
                            },
                        )
                elif kind == "contact_profile":
                    if self.model_guard():
                        continue
                    work = await self.db.write(
                        lambda c, s=s, payload=payload: profile_learning.prepare(
                            c, s, payload["samples"], payload["group"], clock()
                        )
                    )
                    if not work:
                        continue

                    def check_profile(c, s=s, work=work):
                        ctx = profile_learning.permitted(
                            c, s, work["id"], work["members"], clock()
                        )
                        if not ctx or ctx.contact["revision"] != work["revision"]:
                            raise Problem("资料或权限已发生变化。", 409)

                    result = await self.providers.run(
                        s.world,
                        "contact_profile",
                        work["data"],
                        contact=work["id"],
                        umo=s.umo,
                        epoch=s.epoch,
                        policy=s.policy,
                        check=check_profile,
                        deadline=30,
                    )
                    updated = await self.db.write(
                        lambda c, s=s, work=work, result=result: profile_learning.apply(
                            c, s, work, result, clock()
                        )
                    )
                    if updated:
                        logger.info(
                            "Yunqi profile learned scope=%s fields=%d",
                            "group"
                            if work["group"]
                            else "member"
                            if s.group
                            else "private",
                            updated,
                        )
                elif kind == "learn":
                    await self.learning.learn(s, payload)
                elif kind == "semantic":
                    text, ctx = payload
                    docs = await self.db.read(
                        lambda c, ctx=ctx, text=text: book.choose(
                            c,
                            ctx,
                            text,
                            clock(),
                            relation=people.relation(c, ctx.contact)["template"]
                            if ctx.allows("relation")
                            else "",
                        )["semantic"]
                    )
                    if docs:
                        matches = await self.providers.semantic(
                            s.world, ctx.config, text, docs, s.subject, s.epoch, s.policy
                        )
                        key = digest(s.world, s.subject, s.epoch, s.policy, s.umo)
                        self._similar[digest(key, text)] = (clock() + 900, matches)
                        if matches and not s.group:
                            self._similar[digest(key, s.generation)] = (
                                clock() + 120,
                                matches,
                            )
                        while len(self._similar) > 512:
                            self._similar.popitem(last=False)
                elif kind in ("progress", "relation", "commitment"):
                    jid = payload.pop("job", "")
                    r = await self.providers.run(
                        s.world,
                        kind,
                        payload,
                        umo=s.umo,
                        epoch=s.epoch,
                        policy=s.policy,
                        contact=s.subject,
                    )
                    await self.db.write(
                        lambda c, s=s, kind=kind, r=r, jid=jid: conversation.review(
                            c, s, kind, r, jid, clock()
                        )
                    )
            except Exception as exc:
                self._warn(exc, "context")
            finally:
                if kind == "air":
                    self.air.release(payload)
                    self.wake.set()
                queue.task_done()

    def _warn(self, exc: Exception, stage: str = "worker") -> None:
        self.errors += 1
        reason = (
            f"status_{exc.code}" if isinstance(exc, Problem) else type(exc).__name__[:60]
        )
        if count := aggregate(f"warning.{stage}.{reason}"):
            logger.warning(
                "Yunqi operation skipped stage=%s reason=%s count=%d", stage, reason, count
            )

    def _miss(self, adapter: str, code: str) -> None:
        self.stats["rejected"] += 1
        if len(self.discovery) < 128 or adapter in self.discovery:
            self.discovery[adapter] = code
        if count := aggregate("intake." + code, 30):
            logger.info(
                "Yunqi conversation skipped reason=%s count=%d. See session status under Roles.",
                code,
                count,
            )

    async def _schedule(self) -> None:
        while self.running:
            self.wake.clear()
            delay = 30
            try:
                if self.enabled:
                    now = clock()
                    for window in self.air.take(now):
                        self.effect("air", window.scope, window)
                    models = not self.model_guard()
                    summary = await self.db.write(
                        lambda c, now=now, models=models: background.tick(
                            c, now, models=models
                        )
                    )
                    background.report(summary)
                    await self.dispatch.schedule()
                    self.work.wake()
                    self._publish.set()
                    deadline = await self.db.read(
                        lambda c, now=now, models=models: background.next_wake(
                            c, now, models
                        )
                    )
                    delay = max(1, min(deadline, self.air.deadline(now + 60)) - clock())
            except Exception as exc:
                self._warn(exc, "schedule")
                delay = 10
            try:
                await asyncio.wait_for(self.wake.wait(), delay)
            except TimeoutError:
                pass

    async def _space_scan(self) -> None:
        from .jobs.space_comments import poll

        while self.running:
            await asyncio.sleep(30)
            if self.enabled:
                try:
                    await poll(self)
                except Exception as exc:
                    self._warn(exc, "space_scan")

    async def _publish_due(self) -> None:
        while self.running:
            await self._publish.wait()
            self._publish.clear()
            try:
                if self.enabled:
                    await self.publisher.due()
            except Exception as exc:
                self._warn(exc, "publish")

    async def _maintenance(self) -> None:
        last = 0
        while self.running:
            await asyncio.sleep(45)
            self.learning.expire(clock())
            if not self.enabled:
                continue
            if self.preferences.current.yunjian_enabled:
                try:
                    await self.memory.maintain()
                    if self.preferences.current.role_life_memory:
                        await self.memory.sync_role_life(self.identity)
                except Exception as exc:
                    self._warn(exc, "memory_maintenance")
            try:
                await self.files.retire(self.db)
                if await self.identity.refresh():
                    if self.identity.changed:
                        for umo, (target, g) in list(self.identity.selections.items())[
                            -16:
                        ]:
                            await self.identity.selected(
                                target.adapter, target.bot_account, umo, g
                            )
                    await self.refresh_routes()
                    if clock() - self._synced_at >= 300:
                        await self.sync_sessions()
                    await self.refresh_admins()
                now = clock()
                if now - last >= 3600:

                    def clean(c: DB, now=now):
                        c.execute(
                            """DELETE FROM delivery_plan WHERE updated_at<? AND
                           (job_id IS NULL OR state!='chosen' OR NOT EXISTS (SELECT 1 FROM job
                            WHERE job.world_id=delivery_plan.world_id AND job.id=delivery_plan.job_id
                            AND job.state IN ('waiting','ready','running','prepared')))""",
                            (now - 30 * 86400,),
                        )
                        c.execute("DELETE FROM inbox_seen WHERE at<?", (now - 7 * 86400,))
                        c.execute(
                            "DELETE FROM proposal WHERE created_at<?", (now - 30 * 86400,)
                        )
                        c.execute(
                            "DELETE FROM background_task WHERE updated_at<? AND state IN ('done','cancelled','failed')",
                            (now - 90 * 86400,),
                        )

                    await self.db.write(clean)
                    last = now
            except Exception as exc:
                self._warn(exc, "maintenance")
