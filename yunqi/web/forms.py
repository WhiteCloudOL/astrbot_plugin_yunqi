"""Versioned JSON and file-bound command contracts for the native host bridge."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from ..adapters.images import ImageSettings
from ..domain.core import Problem
from ..domain.delivery import Output
from ..domain.settings import (
    Action,
    Anchor,
    Form,
    Hour,
    Kind,
    Line,
    ModelRule,
    Permission,
    PersonaData,
    RoleDefaults,
    Rules,
    Short,
    Stamp,
    Title,
    WorldConfig,
)
from ..jobs.background import Task
from ..services import (
    book,
    learning,
    life,
    media,
    output_settings,
    outreach,
    people,
    preferences,
    primary,
    usage,
)
from ..services.model_scope import Change as ModelChange
from ..services.model_scope import Scope as ModelScope
from ..services.platforms import PlatformSave, RoleSelection
from . import persona_import, policy_editor
from .views import COLLECTIONS, ListQuery


class Envelope(Form):
    world: Short = ""
    epoch: int = Field(0, ge=0, le=2**31)
    params: dict[str, Any] = {}


class Id(Form):
    id: Title


class ObservationFeedback(Id):
    previous: Literal["reply", "skip"] | None
    feedback: Literal["reply", "skip"] | None


class RowEdit(Id):
    revision: int = Field(ge=1, le=2**39)


class BookEnable(RowEdit):
    enabled: bool


class BookRemove(Form):
    items: list[RowEdit] = Field(min_length=1, max_length=100)
    confirm: Literal[True]


class BatchRemove(BookRemove):
    collection: Literal["notes", "books", "works", "moments"]


class Bootstrap(Form):
    refresh: bool = False


class MessagePreview(Form):
    """Preview the supplied text locally without consulting or changing a live target."""

    policy: Output
    sample: str = Field(min_length=1, max_length=1200)
    energy: int = Field(default=65, ge=0, le=100)


class SetupFields(PersonaData):
    """Only profile fields exposed in the setup editor may be merged."""

    profile_preference: Line = ""
    sleep: Hour = "23:00"
    wake: Hour = "07:30"
    anchors: list[Anchor] = Field(default=[], max_length=36)
    timezone: Title = "Asia/Shanghai"
    calendar_mode: Literal["cn", "festivals", "off"] = "cn"
    weather_city: Short = ""
    plan_visibility: Literal["character", "public"] = "character"
    plan_density: Literal["relaxed", "balanced", "full"] = "balanced"
    plan_preference: Line = ""
    book_preference: Line = ""


class GuideInteractions(Form):
    """Installation defaults shared across profiles in the guide."""

    chat_life_context: bool = True
    chat_preference_context: bool = True
    persona_hint: bool = False
    book_tokens: int | None = Field(default=None, ge=0, le=200000)
    one_hop: bool = False


class SetupProfile(Form):
    """A sparse set of approved fields from one version of a character."""

    world: Title
    epoch: int = Field(ge=1)
    revision: int = Field(ge=1)
    fields: SetupFields
    books: persona_import.ImportBooks | None = None


class GuideQuota(usage.Quota):
    """Include routing metadata only when editing an existing conversation."""

    world: Short = ""
    epoch: int = Field(0, ge=0)


class FinishSetup(Form):
    """Review and apply all steps as one optimistic write."""

    revision: int = Field(ge=1)
    global_revision: int = Field(ge=0)
    models: dict[Title, Title] = Field(max_length=40)
    model_policy: dict[Title, ModelRule] = Field(max_length=41)
    auto_plan: bool
    yunjian_enabled: bool
    memory_scope: Literal["conversation", "persona"] | None = None
    role_life_memory: bool | None = None
    output: output_settings.Change | None = None
    role_defaults: RoleDefaults | None = None
    primary_settings: primary.Options | None = None
    interactions: GuideInteractions | None = None
    profiles: list[SetupProfile] = Field(default=[], max_length=2048)
    budgets: list[GuideQuota] = Field(default=[], max_length=2048)
    platforms: list[RoleSelection] = Field(default=[], max_length=2048)


class Availability(Form):
    rules: list[Rules] = Field(default=[], max_length=3)


class Binding(Form):
    target: Title
    group: Short = ""
    selection: list[Short] = Field(default=[], max_length=15)
    stamp: Short = ""


class Pair(Form):
    source: Title
    target: Title


class Config(Form):
    revision: int
    profile_only: bool = False
    config: WorldConfig | None = None
    delivery: bool | None = None
    delivery_inherit: bool = False
    follow: bool | None = None
    pause: Stamp | None = None
    confirm: bool = False


class Global(Form):
    revision: int
    role_defaults: RoleDefaults | None = None
    pause: Stamp | None = None
    denied: list[Action] | None = None
    auto_plan: bool | None = None


def revokes_followups(update: Config | Global, now: int) -> bool:
    """Distinguish an explicit withdrawal from an unrelated policy edit."""
    if (update.pause or 0) > now:
        return True
    if isinstance(update, Config):
        if update.delivery is False:
            return True
        if update.config is None:
            return False
        if "memory" not in update.config.features:
            return True
        denied = update.config.denied
    else:
        denied = update.denied or []
    return not {"private", "care", "memory", "reference", "record"}.isdisjoint(denied)


class Bulk(Form):
    targets: list[RowEdit] = Field(min_length=1, max_length=50)
    rules: Rules | None = None
    permissions: dict[Action, Permission] = {}
    stamp: Short = ""


class Mutate(RowEdit):
    action: Literal[
        "cancel",
        "skip",
        "reschedule",
        "asset",
        "pause",
        "resume",
        "busy",
        "free",
        "favorite",
        "schedule",
        "approve",
        "revoke",
        "dismiss",
        "apply",
    ]
    start: Stamp = 0
    end: Stamp = 0
    asset: Short = ""
    confirm: bool = False


class JobChange(RowEdit):
    action: Literal["cancel", "skip", "reschedule", "asset", "edit", "advance"]
    start: Stamp = 0
    end: Stamp = 0
    asset: Short = ""
    kind: Kind | None = None
    topic: Short = ""
    approved_text: Line = ""
    confirm: bool = False


class Calendar(Form):
    start: Stamp
    end: Stamp
    after: Short = ""

    @model_validator(mode="after")
    def _valid(self):
        if self.end <= self.start or self.end - self.start > 32 * 86400:
            raise Problem("请选择至多 31 天的有效时段。")
        return self


class BookImport(Form):
    data: dict | list
    stamp: Short = ""


class BookExport(Form):
    q: Short = ""
    group: Short = ""
    ids: list[Short] = Field(default=[], max_length=150)


class Prompt(ModelScope):
    slot: Title
    draft: str | None = Field(None, max_length=4000)
    revision: int = Field(0, ge=0)


class PromptReset(ModelScope):
    guard: int = Field(ge=0)
    confirm: Literal[True]


class UsageFilter(Form):
    module: Short = ""
    model: Short = ""
    category: Short = ""
    contact_id: Short = ""
    audience_id: Short = ""
    person_id: Short = ""
    state: Short = ""
    failure: bool = False


class Report(Form):
    start: Stamp
    end: Stamp
    filters: UsageFilter = UsageFilter()
    after: Short = ""
    limit: int = Field(24, ge=1, le=60)

    @model_validator(mode="after")
    def _span(self):
        if self.end <= self.start or self.end - self.start > 366 * 86400:
            raise Problem("统计范围请控制在一年以内。")
        return self


class Reconcile(Id):
    input: int = Field(0, ge=0, le=usage.MAX)
    output: int = Field(0, ge=0, le=usage.MAX)
    cached: int | None = Field(None, ge=0, le=usage.MAX)
    release: bool = False


class Trial(Form):
    endpoint: str = Field(default="", max_length=256)
    slot: Title
    stamp: Short = ""
    provider: Short = ""
    instruction: str | None = Field(None, max_length=4000)
    confirm: bool = False
    asset: Short = ""
    contact: Short = ""


class ImageSave(Form):
    revision: int
    settings: ImageSettings
    secret: str | None = Field(None, max_length=2048, repr=False)


class Export(Form):
    revision: int
    kind: Literal["portable", "moment", "usage", "diagnostics"]
    id: Short = ""
    item_revision: int = 0
    report: Report | None = None
    confirm: bool


class Import(Form):
    token: Title
    target: Title
    group: Short = ""
    stamp: Short = ""


class Restore(Form):
    name: Title
    confirm: bool


class Forget(RowEdit):
    confirm: Literal[True]


class Delete(RowEdit):
    collection: Literal["notes", "books", "phrases", "suggestions"]
    confirm: bool


class SpaceRead(Form):
    account: str = Field(pattern=r"^[0-9a-f]{64}$")
    scope: Literal["own", "friends", "qq"]
    qq: str = Field("", pattern=r"^(?:[1-9][0-9]{4,11})?$")
    tid: str = Field("", pattern=r"^[a-zA-Z0-9_-]{0,128}$")
    page: int = Field(1, ge=1, le=50)
    cursor: str = Field("", max_length=8192)


class SpaceInteract(Form):
    account: str = Field(pattern=r"^[0-9a-f]{64}$")
    qq: str = Field(pattern=r"^[1-9][0-9]{4,11}$")
    tid: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")
    action: Literal["like", "unlike", "comment", "reply"]
    at: int = Field(0, ge=0, lt=10**13)
    text: str = Field("", max_length=500)
    page: int = Field(1, ge=1, le=50)
    parent_id: str = Field("", max_length=128)
    parent_author: str = Field("", pattern=r"^(?:[1-9][0-9]{4,11})?$")
    reply_id: str = Field("", max_length=128)
    reply_author: str = Field("", pattern=r"^(?:[1-9][0-9]{4,11})?$")

    @model_validator(mode="after")
    def target(self):
        """Require complete reply identifiers and disallow implicit fallbacks."""
        if bool(self.text) != (self.action in ("comment", "reply")):
            raise ValueError("请检查评论内容。")
        if (
            bool(self.parent_id) != bool(self.parent_author)
            or bool(self.reply_id) != bool(self.reply_author)
            or bool(self.parent_id) != (self.action == "reply")
            or (self.reply_id and not self.parent_id)
        ):
            raise ValueError("请重新选择要回复的评论。")
        return self


SCHEMAS: dict[str, type[Form]] = {
    "platforms": Form,
    "platforms_save": PlatformSave,
    "space_read": SpaceRead,
    "space_interact": SpaceInteract,
    "output": output_settings.Selection,
    "output_save": output_settings.Change,
    "output_audition": output_settings.Audition,
    "bootstrap": Bootstrap,
    "check_sessions": Form,
    "setup": Form,
    "availability": Availability,
    "output_preview": MessagePreview,
    "regions": Form,
    "preferences_save": preferences.Change,
    "setup_finish": FinishSetup,
    "today": Form,
    "jobs": ListQuery,
    "outreach_sessions": ListQuery,
    "initiative_status": Form,
    "decisions": ListQuery,
    "observation_feedback": ObservationFeedback,
    "windows": Id,
    "job": Id,
    "arrange": outreach.Plan,
    "job_change": JobChange,
    "people": ListQuery,
    "primary": primary.Query,
    "primary_save": primary.Change,
    "persona_generate": persona_import.Generate,
    "persona_cancel": Id,
    "persona_book_import": persona_import.ImportBooks,
    "directory": Id,
    "own_avatar": Id,
    "person": Id,
    "person_save": people.Edit,
    "person_change": Mutate,
    "bulk": Bulk,
    "person_undo": RowEdit,
    "forget": Forget,
    "platform_policy": policy_editor.Scope,
    "platform_policy_save": policy_editor.Change,
    "world": Form,
    "world_save": Config,
    "global_save": Global,
    "binding": Form,
    "bind": Binding,
    "impact": Binding,
    "transfer": Binding,
    "follow_rename": Binding,
    "activate": Binding,
    "rollback": Form,
    "mapping": Pair,
    "mapping_remove": RowEdit,
    "mapping_people": ListQuery,
    "calendar": Calendar,
    "event_save": life.Event,
    "project_save": life.Project,
    "note_save": life.Note,
    "book_save": book.Book,
    "book_enable": BookEnable,
    "book_remove": BookRemove,
    "batch_remove": BatchRemove,
    "book_import": BookImport,
    "book_export": BookExport,
    "phrase_save": learning.Phrase,
    "phrase_review": learning.ReviewBatch,
    "remove": Delete,
    "thumbnail": RowEdit,
    "asset_save": media.Asset,
    "moment_save": media.Moment,
    "moment_change": Mutate,
    "enqueue": Task,
    "task_cancel": RowEdit,
    "drawing": Form,
    "drawing_save": ImageSave,
    "drawing_check": Form,
    "scene": media.Drawing,
    "models": Form,
    "model_scope": ModelScope,
    "model_scope_save": ModelChange,
    "trial": Trial,
    "prompts": Form,
    "prompt": Prompt,
    "prompt_save": Prompt,
    "prompt_reset": PromptReset,
    "quotas": ModelScope,
    "quota_save": usage.Quota,
    "quota_remove": usage.Quota,
    "reconcile": Reconcile,
    "usage": Report,
    "diagnostics": Form,
    "backup": Form,
    "restore": Restore,
    "export": Export,
    "import": Import,
    **{name: ListQuery for name in COLLECTIONS},
}
READ = {
    "platform_policy",
    "platforms",
    "availability",
    "output_preview",
    "regions",
    "own_avatar",
    "setup",
    "bootstrap",
    "today",
    "jobs",
    "outreach_sessions",
    "initiative_status",
    "job",
    "windows",
    "decisions",
    "people",
    "primary",
    "book_export",
    "person",
    "world",
    "binding",
    "impact",
    "mapping_people",
    "calendar",
    "scene",
    "models",
    "model_scope",
    "space_read",
    "prompts",
    "prompt",
    "quotas",
    "usage",
    *COLLECTIONS,
}
GLOBAL = {
    "platform_policy",
    "platform_policy_save",
    "prompts",
    "prompt",
    "prompt_save",
    "prompt_reset",
    "quota_save",
    "quota_remove",
    "quotas",
    "model_scope",
    "model_scope_save",
    "platforms",
    "platforms_save",
    "check_sessions",
    "availability",
    "output_preview",
    "regions",
    "own_avatar",
    "setup",
    "preferences_save",
    "setup_finish",
    "bootstrap",
    "bind",
    "global_save",
    "diagnostics",
    "backup",
    "restore",
    "import",
}
OFFLINE = {
    "binding",
    "impact",
    "transfer",
    "follow_rename",
    "activate",
    "rollback",
    "mapping",
    "mapping_remove",
    "mapping_people",
    "people",
    "world",
}
