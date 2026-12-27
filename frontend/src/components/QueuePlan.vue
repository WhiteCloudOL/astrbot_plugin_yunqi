<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from "vue";
import {
  ArrowRight,
  Check,
  CalendarHeart,
  CalendarDays,
  AlarmClock,
  FileHeart,
  ShieldCheck,
  Clock,
  ChevronRight,
  Image as ImageIcon,
  ListChecks,
  Plus,
  Send,
  Settings2,
  SkipForward,
  Sparkles,
  Trash2,
  Undo2,
} from "@lucide/vue";
import {
  state,
  current,
  FOREVER,
  go as navigate,
  api,
  action,
  useLoad,
  when,
  day,
  time,
  zoneName,
  type Row,
} from "../state";
import { kinds, origins, reason, tint, reasons, good, status } from "../labels";
import { useDirectory } from "../directory";
import Avatar from "./Avatar.vue";
import DecisionTrace from "./DecisionTrace.vue";
import DialogRow from "./DialogRow.vue";
import Feedback from "./Feedback.vue";
import HelpTip from "./HelpTip.vue";
import OutputLinks from "./OutputLinks.vue";
import Picker from "./Picker.vue";
import PlanContact from "./PlanContact.vue";
import SearchSelect from "./SearchSelect.vue";
import Sheet from "./Sheet.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
const props = defineProps<{
  id: string;
  contact?: string;
  drawer?: boolean;
  drafts?: Map<string, Row>;
}>();
const emit = defineEmits<{
  close: [];
  updated: [action: string];
  loaded: [job: Row];
}>();
function go(page: string, args: Row = {}) {
  if (props.drawer) emit("close");
  navigate(page, args);
}
const contactTab = ref<"" | "policy" | "access">("");
function newPlan() {
  if (!j.value || props.drawer) return;
  state.planSeed = {
    id: j.value.contact_id,
    label: info.value.title,
    kind: j.value.group ? "group" : "private",
  };
  state.newPlan = true;
}
const cadence: Record<string, string> = {
  once: "仅一次",
  daily: "每天",
  workday: "工作日",
  weekly: "每周",
  yearly: "每年",
};
const deliveryKinds: Record<string, string> = {
  text: "文字",
  voice: "语音",
  image: "图片",
  file: "文件",
  face: "表情",
  native: "组合消息",
};
const deliveryStates: Record<string, string> = {
  chosen: "待生成",
  ready: "等待发送",
  pending: "等待发送",
  preparing: "合成中",
  sending: "发送中",
  submitting: "提交中",
  submitted: "已提交",
  cancelled: "已取消",
  partial: "部分提交",
  failed: "提交失败",
  unknown: "结果未知",
};

const { data, loading, error, reload } = useLoad(
  async () => {
    const job = await api("job", { id: props.id }, true);
    if (props.contact && job.contact_id !== props.contact)
      throw new Error("这条安排不属于当前会话。");
    if (!job.timezone) job.timezone = undefined;
    return job;
  },
  () => [props.id, props.contact],
);
const j = computed(() => (data.value?.id === props.id ? data.value : null));
const { info } = useDirectory(
  () =>
    j.value
      ? {
          id: j.value.contact_id,
          kind: j.value.group ? "group" : "private",
          label: j.value.label,
          platform: j.value.platform,
          adapter: j.value.adapter,
          remark: j.value.remark,
        }
      : null,
  { detail: true },
);
const options = Object.fromEntries(
  Object.entries(kinds).filter(([k]) => !k.startsWith("group")),
);
const edit = ref("");
const asset = ref("");
const draft = ref<Row>({});
const pristine = ref<Row>({});
const stale = computed(() => j.value?.revision !== draft.value.revision);
const dirty = computed(() =>
  Object.keys(pristine.value).some((k) => pristine.value[k] !== draft.value[k]),
);
function restore() {
  if (!j.value) return;
  const x = j.value;
  pristine.value = {
    revision: x.revision,
    kind: x.kind,
    topic: x.topic,
    approved_text: x.approved_text || "",
    start: x.starts_at,
    end: x.expires_at,
  };
  draft.value = { ...pristine.value };
  props.drafts?.delete(props.id);
}
watch(j, (x) => {
  if (!x) return;
  emit("loaded", x);
  if (!x.editable || !dirty.value) {
    const saved = props.drafts?.get(props.id);
    restore();
    if (x.editable && saved && saved.revision === x.revision)
      draft.value = { ...saved };
  }
});
onBeforeUnmount(() => {
  // A quick second selection may unmount this preview before its saved draft is restored.
  if (!j.value) return;
  if (dirty.value && j.value.editable && !stale.value)
    props.drafts?.set(props.id, { ...draft.value });
  else props.drafts?.delete(props.id);
});
const invalid = computed(() => {
  const x = draft.value;
  if (stale.value) return "安排已更新，请还原后按最新内容修改。";
  if (!x.topic?.trim()) return "请填写主题。";
  if (!x.start || !x.end || x.end <= Math.max(state.clock, x.start))
    return "最晚联系时间应晚于开始时间和当前时间。";
  if (x.start !== pristine.value.start && x.start < state.clock - 60)
    return "请将开始时间调整到当前时间之后。";
  if (
    j.value?.repeat !== "once" &&
    (x.start !== pristine.value.start || x.end !== pristine.value.end) &&
    x.end - x.start > 86400
  )
    return "重复安排的联系时段不能超过一天。";
  return "";
});
const active = computed(
  () =>
    j.value &&
    ["ready", "waiting", "running"].includes(j.value.state) &&
    !j.value.phase,
);
const material = computed(() =>
  j.value?.checks?.find((i: Row) => i.to === "works" && !i.ok),
);
const enabled = computed(
  () => !!(j.value?.delivery ?? current.value?.delivery),
);
const guarded = computed(
  () => !!(state.host.guard || j.value?.guard || !state.host.enabled),
);
const pausedUntil = computed(() =>
  Math.max(
    j.value?.pause ?? current.value?.pause_until ?? 0,
    state.host.global_pause || 0,
  ),
);
const availability = computed(() => {
  if (j.value?.platform_enabled === false) return "此会话尚未接入";
  if (!enabled.value) return "主动消息已关闭";
  if (guarded.value) return "全局暂停发送";
  if (pausedUntil.value >= FOREVER) return "已暂停，需手动恢复";
  if (pausedUntil.value > state.clock)
    return "暂停至 " + when(pausedUntil.value, j.value?.timezone);
  return "主动消息已开启";
});

function nextTime(r: Row) {
  if (r.state === "prepared") return "发送中";
  if (r.state === "running") return "正在准备";
  if (
    !enabled.value ||
    guarded.value ||
    r.platform_enabled === false ||
    pausedUntil.value >= FOREVER
  )
    return "已暂停";
  if (r.approval === "proposed" || r.reason === "awaiting_consent")
    return "待处理";
  if (r.reason === "manual_review") return "等待处理";
  if (!r.expires_at && !r.next_at && !r.starts_at) return "等待安排";
  const at = Math.max(
    r.starts_at || 0,
    r.next_at || 0,
    r.pause || 0,
    pausedUntil.value,
    r.decision?.allowed ? 0 : r.decision?.next_at || 0,
  );
  if (at >= r.expires_at || at === r.expires_at - 1) return "等待条件变化";
  return at <= state.clock ? "即将处理" : when(at, r.timezone);
}
function dates(r: Row) {
  if (!r.starts_at && !r.expires_at) return "时段未设置";
  if (!r.starts_at) return "截至 " + when(r.expires_at, r.timezone);
  const start = when(r.starts_at, r.timezone);
  if (!r.expires_at) return start + " 起";
  const sameDay =
    day(r.starts_at, r.timezone) === day(r.expires_at, r.timezone);
  return (
    start +
    " – " +
    (sameDay ? time(r.expires_at, r.timezone) : when(r.expires_at, r.timezone))
  );
}
const tag = computed(() => {
  const r = j.value;
  if (!r) return "";
  if (!active.value) return r.reason === "delivery_off" ? r.reason : reason(r);
  if (r.platform_enabled === false) return "platform_off";
  if (!enabled.value) return "delivery_off";
  if (guarded.value) return "paused";
  return !r.decision?.allowed && r.decision?.code ? r.decision.code : reason(r);
});

const approvalText: Record<string, string> = {
  active: "约定已确认",
  proposed: "等待处理",
  cancelled: "约定已取消",
  done: "已兑现约定",
  submitted: "已提交给 AstrBot",
  expired: "约定已过期",
  skipped: "已跳过这一次",
  unknown: "投递结果未知",
  failed: "未成功提交",
  paused: "约定已暂停",
};
// The job API returns localized evidence. Keep new or customized wording intact.
const factors = new Map([
  ["有可核实的共同经历", "共同经历"],
  ["主要用户的互动偏好提高了这次分享的优先级", "主要用户偏好"],
  ["本会话的熟悉程度提高了这次分享的优先级", "会话熟悉度"],
  ["符合对方明确的兴趣或话题范围", "符合兴趣"],
  ["近期收到过明确回应", "近期有回应"],
  ["对方参与或主动问过这个项目", "参与或问过项目"],
  ["曾在当前会话提及这一项目，这次有新的进展", "项目有新进展"],
  ["日常分享已启用，且这次进展值得讲述", "日常分享"],
  ["联系设置允许分享这次进展", "已允许分享"],
  ["距离上次聊天已有一段时间，适合开启新的日常话题", "久未联系"],
]);
const evidence = computed(() => {
  const raw = j.value?.intent?.evidence;
  if (!Array.isArray(raw)) return [];
  const rows = new Set(
    raw.map((line) => String(line ?? "").trim()).filter(Boolean),
  );
  return Array.from(rows, (source) => ({
    source,
    label: factors.get(source) || source,
    compact: factors.has(source),
  }));
});
const trigger = computed(() => {
  const r = j.value;
  if (!r) return "";
  const note = r.intent?.message?.trim();
  if (note && note !== r.decision?.message && note !== r.message) return note;
  return (
    [origins[r.origin], kinds[r.kind]].filter(Boolean).join(" · ") ||
    "已记录联系安排"
  );
});
const why = computed(() => {
  const r = j.value;
  if (!r) return "";
  if (!active.value) return r.message || reasons[tag.value];
  if (!enabled.value || guarded.value || r.platform_enabled === false)
    return availability.value;
  if (tag.value === "next_chat") return "等对方开口时再提，不单独发消息。";
  if (!r.decision?.allowed)
    return r.decision?.message || r.message || "等待检查联系条件";
  return r.next_at > state.clock && r.message ? r.message : "联系条件已满足";
});
const nextSettings = computed(() => {
  if (tag.value === "model_paused" || guarded.value) return "运行设置";
  if (tag.value === "platform_off") return "平台设置";
  if (tag.value === "permission") return "查看许可";
  if (tag.value === "progress" && j.value?.event_id) return "查看日程";
  if (tag.value === "asset" || material.value) return "创作空间";
  if (["stopped", "revoked", "awaiting_consent"].includes(tag.value))
    return "查看许可";
  if (["quiet", "busy", "window", "calendar", "rest"].includes(tag.value))
    return "调整时段";
  if (
    [
      "recent",
      "interval",
      "daily_cap",
      "account_cap",
      "cooldown",
      "topic_gap",
    ].includes(tag.value)
  )
    return "调整频率";
  if (tag.value === "topic") return "话题限制";
  if (["login", "unsupported", "binding_changed"].includes(tag.value))
    return "平台与人设";
  if (["model", "quota", "template"].includes(tag.value)) return "模型与用量";
  return "联系策略";
});
function resolve() {
  const name = nextSettings.value;
  if (name === "运行设置")
    go("runtime", {
      focus: guarded.value
        ? "runtime-outbound_guard"
        : "runtime-background_guard",
    });
  else if (name === "查看日程")
    go("calendar", {
      id: j.value?.event_id,
      date: day(j.value?.event?.starts_at || state.clock),
    });
  else if (name === "查看许可") contactTab.value = "access";
  else if (name === "创作空间") go("works");
  else if (name === "平台与人设") go("binding");
  else if (name === "模型与用量")
    go(tag.value === "quota" ? "limits" : "models");
  else if (tag.value === "platform_off") go("platforms");
  else if (tag.value === "delivery_off")
    go("policy", { contact: j.value?.contact_id, focus: "delivery" });
  else if (tag.value === "account_cap")
    go("policy", { endpoint: j.value?.adapter, focus: "frequency" });
  else contactTab.value = "policy";
}

const canChange = computed(
  () => j.value?.editable && active.value && j.value.expires_at > state.clock,
);
const canAdvance = computed(
  () =>
    canChange.value &&
    j.value?.advance?.allowed &&
    !guarded.value &&
    !j.value.model_guard &&
    j.value.starts_at > state.clock &&
    pausedUntil.value <= state.clock,
);
function begin(mode: string) {
  asset.value = j.value?.asset_id || "";
  edit.value = mode;
}
async function change(op: string) {
  const x = j.value;
  if (!x || state.busy) return;
  const update: Row = { id: x.id, revision: x.revision, action: op };
  if (op === "edit" || op === "reschedule") {
    if (!dirty.value || invalid.value || !canChange.value) return;
    update.start = draft.value.start;
    update.end = draft.value.end;
    if (op === "edit") {
      update.kind = draft.value.kind;
      update.topic = draft.value.topic.trim();
      update.approved_text = draft.value.approved_text;
    }
  } else if (op === "advance") {
    if (!canAdvance.value || dirty.value) return;
    update.confirm = true;
  } else if (op === "asset") update.asset = asset.value;
  const done = await action(
    async () => {
      await api("job_change", update);
      pristine.value = { ...draft.value };
      props.drafts?.delete(props.id);
      edit.value = "";
      state.version++;
      emit("updated", op);
      if (props.drawer) emit("close");
    },
    op === "advance" ? "已提前排入队列，发送前会再次检查" : "已更新安排",
  );
  if (!done) reload(true);
}
defineExpose({
  refresh() {
    if (!dirty.value && !edit.value) reload(true);
  },
});
</script>
<template>
  <div
    class="plan-preview"
    :class="{ inside: drawer }"
    :aria-busy="loading && !j"
  >
    <Feedback v-if="!j" :loading="loading" :error="error" @retry="reload()" />
    <template v-else>
      <section class="plan-content" :class="{ card: !drawer }">
        <header class="identity">
          <Avatar :label="info.title" :group="j.group" :image="info.avatar" />
          <div class="grow">
            <h2>{{ info.title }}</h2>
            <small
              >{{ j.adapter || j.platform || current?.adapter }} ·
              {{ j.group ? "群聊" : "私聊" }} ·
              <span>{{ origins[j.origin] }}</span>
              <HelpTip
                v-if="j.origin === 'yunjian'"
                label="云笺单次跟进"
                text="每次授权只发送一条文字消息。"
              />
            </small>
          </div>
          <UiButton
            v-if="!drawer"
            class="icon"
            aria-label="给此会话新建安排"
            title="给此会话新建安排"
            @click="newPlan"
            ><Plus
          /></UiButton>
          <UiButton
            class="icon"
            aria-label="会话设置"
            title="会话设置"
            @click="contactTab = 'policy'"
            ><Settings2
          /></UiButton>
          <span :class="['badge', tint(tag)]">{{
            active ? "待发送" : reasons[tag] || status[j.state] || "已结束"
          }}</span>
        </header>
        <template v-if="canChange && draft.revision">
          <div v-if="j.edit_content" class="plan-fields">
            <div class="field">
              联系类型
              <SearchSelect
                v-if="!j.group && j.repeat === 'once'"
                v-model="draft.kind"
                label="联系类型"
                :options="options"
              />
              <span v-else class="locked">{{ kinds[j.kind] }}</span>
            </div>
            <label class="field"
              >主题
              <UiInput
                v-model="draft.topic"
                maxlength="120"
                placeholder="主题或约定事项"
              />
            </label>
          </div>
          <div class="read-topic" v-else>
            <span class="badge brand">{{ kinds[j.kind] }}</span>
            <strong>{{ j.topic }}</strong>
            <p class="fine">可调整联系时段，保留原有主题和约定。</p>
          </div>
          <TimeWindowEditor
            mode="range"
            v-model:start="draft.start"
            v-model:end="draft.end"
            :tz="j.timezone"
            :labels="['开始', '最晚联系']"
            title="预计联系时段"
            :suggest="7200"
          />
          <label v-if="j.edit_content" class="field">
            <span class="row between"
              >固定文案
              <small
                >{{ dirty ? "草稿 · " : "" }}{{ draft.approved_text.length }} /
                600</small
              ></span
            >
            <UiTextarea
              v-model="draft.approved_text"
              rows="3"
              maxlength="600"
              placeholder="留空时由角色按主题和当下情境撰写"
            />
          </label>
          <p v-else-if="j.approved_text" class="quote">{{ j.approved_text }}</p>
          <p v-if="j.repeat !== 'once'" class="fine">
            {{ cadence[j.repeat] }}重复，保存修改会同步更新后续安排。
          </p>
          <p v-if="invalid" class="callout warn" role="status">{{ invalid }}</p>
          <p
            v-else-if="
              j.advance && !canAdvance && !dirty && j.starts_at > state.clock
            "
            class="callout warn"
          >
            暂时不能提前排入队列 ·
            {{
              guarded
                ? availability
                : j.model_guard
                  ? "后台模型已暂停"
                  : j.advance.message
            }}
          </p>
        </template>
        <div v-else class="archived">
          <div class="row wrap">
            <span class="badge brand">{{ kinds[j.kind] }}</span><Clock />{{
              dates(j)
            }}
          </div>
          <h3>{{ j.topic }}</h3>
          <small
            >{{ zoneName(j.timezone) }} ·
            {{ cadence[j.repeat] || "仅一次" }}</small
          >
          <p v-if="j.sent_text || j.approved_text" class="quote">
            {{ j.sent_text || j.approved_text }}
          </p>
          <p v-else-if="j.origin === 'yunjian'" class="fine">
            只按原私聊中确认的事项跟进一次。
          </p>
        </div>
        <footer v-if="active" class="commands">
          <UiButton
            class="link danger-text"
            aria-label="取消这条安排"
            @click="begin('cancel')"
            ><Trash2 />取消这条安排</UiButton
          >
          <UiButton
            v-if="j.repeat !== 'once'"
            class="link"
            @click="begin('skip')"
            ><SkipForward />跳过一次</UiButton
          >
          <template v-if="canChange && dirty">
            <UiButton class="secondary" @click="restore"
              ><Undo2 />还原</UiButton
            >
            <UiButton
              class="primary"
              :disabled="!!invalid || !!state.busy"
              v-check-dates
              @click="change(j.edit_content ? 'edit' : 'reschedule')"
              ><Check />保存修改</UiButton
            >
          </template>
          <UiButton
            v-else-if="canChange && j.advance && j.starts_at > state.clock"
            class="primary"
            :disabled="!canAdvance || !!state.busy"
            @click="begin('advance')"
            ><Send />提前排入队列</UiButton
          >
        </footer>
      </section>
      <section class="plan-progress" :class="{ card: !drawer }">
        <header class="row between wrap">
          <h3 class="row"><ListChecks />处理轨迹</h3>
          <span :class="['badge', tint(tag)]">{{
            reasons[tag] || "待检查"
          }}</span>
        </header>
        <ol class="plan-trail">
          <li>
            <span class="mini-icon brand" aria-hidden="true"
              ><Sparkles v-if="j.intent" /><CalendarHeart v-else
            /></span>
            <div class="trail-step">
              <div class="trail-head">
                <strong>{{
                  j.approval
                    ? approvalText[j.approval] || "约定已记录"
                    : "触发缘由"
                }}</strong>
                <time v-if="j.created_at">{{
                  when(j.created_at, j.timezone)
                }}</time>
              </div>
              <div v-if="evidence.length" class="evidence">
                <span
                  v-for="entry in evidence"
                  :key="entry.source"
                  :title="entry.source"
                  :class="{ factor: entry.compact }"
                  >{{ entry.label }}</span
                >
              </div>
              <p v-else>{{ trigger }}</p>
            </div>
          </li>
          <li v-if="j.event || j.shared || j.origin === 'yunjian'">
            <span class="mini-icon event" aria-hidden="true"
              ><CalendarDays v-if="j.event" /><FileHeart v-else
            /></span>
            <div class="trail-step">
              <div class="trail-head">
                <strong>{{
                  j.origin === "yunjian"
                    ? "云笺记忆跟进"
                    : j.event
                      ? "关联日程"
                      : "共同经历"
                }}</strong>
                <time v-if="j.event?.starts_at">{{
                  when(j.event.starts_at, j.timezone)
                }}</time>
              </div>
              <p v-if="j.origin === 'yunjian'">仅跟进原私聊中已确认的事项。</p>
              <UiButton
                v-if="j.event"
                type="button"
                class="event-link"
                :disabled="!j.event_id"
                @click="
                  go('calendar', {
                    id: j.event_id,
                    date: day(j.event.starts_at || state.clock),
                  })
                "
              >
                <span class="event-name">{{
                  j.event.title?.trim() || "未命名日程"
                }}</span>
                <span
                  v-if="status[j.event.status]"
                  :class="['badge', tint(j.event.status)]"
                  >{{ status[j.event.status] }}</span
                >
                <ChevronRight v-if="j.event_id" aria-hidden="true" />
              </UiButton>
              <DialogRow v-if="j.shared" title="私聊共同经历" compact
                ><p>{{ j.shared }}</p></DialogRow
              >
            </div>
          </li>
          <li v-for="item in j.checks" :key="item.to">
            <span
              :class="['mini-icon', item.ok ? 'good' : 'warm']"
              aria-hidden="true"
              ><ImageIcon
            /></span>
            <div class="trail-step">
              <div class="trail-head">
                <strong>{{ item.title }}</strong>
                <UiButton
                  v-if="canChange && !dirty"
                  class="link"
                  @click="begin('asset')"
                  >{{ j.asset_id ? "更换素材" : "选择素材" }}<ChevronRight
                /></UiButton>
              </div>
              <p v-if="item.detail">{{ item.detail }}</p>
            </div>
          </li>
          <li v-if="!j.submission">
            <span :class="['mini-icon', tint(tag)]" aria-hidden="true">
              <ShieldCheck v-if="good.has(tag)" /><Clock v-else />
            </span>
            <div class="trail-step">
              <div class="trail-head">
                <strong>{{ active ? "发送前检查" : "联系结果" }}</strong>
                <UiButton
                  v-if="active && !material"
                  class="link"
                  @click="resolve"
                  >{{ nextSettings }}<ChevronRight
                /></UiButton>
                <time v-else-if="j.trace?.[0]?.at">{{
                  when(j.trace[0].at, j.timezone)
                }}</time>
              </div>
              <p v-if="why">{{ why }}</p>
            </div>
          </li>
          <li v-if="active">
            <span class="mini-icon schedule" aria-hidden="true"
              ><AlarmClock
            /></span>
            <div class="trail-step">
              <div class="trail-head">
                <strong
                  >{{ tag === "next_chat" ? "联系时段" : "下次处理"
                  }}<HelpTip
                    label="下次处理时间"
                    :text="
                      tag === 'next_chat'
                        ? '在这个时段内有自然对话时，角色会结合当时的上下文决定是否提起。'
                        : '到时会根据对方的许可、勿扰时段和最近互动决定是否发送。'
                    "
                /></strong>
                <time v-if="tag !== 'next_chat'">{{ nextTime(j) }}</time>
              </div>
              <div class="window-summary">
                <span v-if="canChange || tag === 'next_chat'">{{
                  dates(j)
                }}</span>
                <span>{{ zoneName(j.timezone) }}</span>
                <span>{{ cadence[j.repeat] || "仅一次" }}</span>
              </div>
            </div>
          </li>
          <li v-if="j.submission">
            <span class="mini-icon good" aria-hidden="true"><Check /></span>
            <div class="trail-step">
              <div class="trail-head">
                <strong>{{
                  j.submission.receipt_at
                    ? "平台已确认送达"
                    : "已提交给 AstrBot"
                }}</strong>
                <time v-if="j.submission.receipt_at || j.submission.at">{{
                  when(j.submission.receipt_at || j.submission.at, j.timezone)
                }}</time>
              </div>
              <p v-if="j.submission.receipt_at && j.submission.at">
                提交于 {{ when(j.submission.at, j.timezone) }}
              </p>
              <p v-else-if="!j.submission.receipt_at">平台尚未确认送达</p>
              <p v-if="j.submission.responded_at">
                收到回应 · {{ when(j.submission.responded_at, j.timezone) }}
              </p>
            </div>
          </li>
        </ol>
        <DialogRow
          v-if="j.output_plan"
          title="发送明细"
          :summary="deliveryStates[j.output_plan.state] || '处理中'"
        >
          <div class="stack tight">
            <p v-if="j.output_plan.message" class="fine">
              {{ j.output_plan.message }}
            </p>
            <div
              class="row between wrap"
              v-for="part in j.output_plan.parts"
              :key="part.idx"
            >
              <span
                >{{ part.idx + 1 }} ·
                {{ deliveryKinds[part.kind] || "消息" }}</span
              >
              <small v-if="part.fallback">已回退文字</small>
              <small v-else-if="part.narration === 'failed'">合成未成功</small>
              <time v-if="part.submitted_at">{{
                when(part.submitted_at, j.timezone)
              }}</time>
              <span
                :class="['badge', part.state === 'submitted' ? 'good' : 'warm']"
                >{{ deliveryStates[part.state] || "处理中" }}</span
              >
            </div>
            <p
              v-if="['partial', 'unknown'].includes(j.output_plan.state)"
              class="fine"
            >
              为避免重复打扰，本次不再重发。
            </p>
          </div>
        </DialogRow>
        <div class="outreach-actions" v-if="j.origin !== 'yunjian'">
          <OutputLinks
            :key="j.id"
            :contact="j.contact_id"
            embedded
            :caption="j.label"
            :channel="
              j.kind === 'group_reply'
                ? 'air'
                : j.kind === 'group_open'
                  ? 'broadcast'
                  : 'direct'
            "
          />
        </div>
        <DialogRow
          v-if="j.trace?.length"
          title="最近决定"
          :summary="j.trace.length + ' 条'"
        >
          <DecisionTrace :items="j.trace" embedded />
        </DialogRow>
      </section>
    </template>
    <PlanContact
      v-if="contactTab && j"
      :contact="j.contact_id"
      :label="info.title"
      :tab="contactTab"
      @close="contactTab = ''"
    />
    <Sheet
      v-if="edit && j"
      center
      :title="
        edit === 'asset'
          ? '选择图片素材'
          : edit === 'advance'
            ? '提前排入队列？'
            : edit === 'skip'
              ? '跳过本期？'
              : '取消这条安排？'
      "
      :sub="info.title + ' · ' + j.topic"
      @close="edit = ''"
    >
      <template v-if="edit === 'asset'">
        <Picker
          v-model="asset"
          op="works"
          :filter="
            (r) =>
              (r.visibility === 'public' ||
                (r.visibility === 'contact' && r.contact === j?.contact_id)) &&
              (!r.event || !j?.event_id || r.event === j?.event_id)
          "
          placeholder="选择适合当前范围的作品"
        />
        <UiButton class="link" @click="go('works')">
          去作品库上传<ArrowRight />
        </UiButton>
      </template>
      <p v-else-if="edit === 'advance'">
        本次安排会提前到现在排队，原截止时间不变。仍需通过权限、勿扰时段、联系频率和平台状态等检查才会发送。
      </p>
      <p v-else>
        {{
          edit === "skip"
            ? "只跳过本期，后续安排仍按原计划执行。"
            : "取消后此安排和后续重复计划都会停止，历史记录保留。"
        }}{{ dirty ? "未保存的修改也会放弃。" : "" }}
      </p>
      <p v-if="j.approved_text && edit !== 'asset'" class="quote">
        {{ j.approved_text }}
      </p>
      <template #footer>
        <UiButton class="secondary" @click="edit = ''">返回</UiButton>
        <UiButton
          :class="edit === 'cancel' ? 'destructive' : 'primary'"
          :disabled="
            !!state.busy ||
            (edit === 'asset' && !asset) ||
            (edit === 'advance' && !canAdvance)
          "
          @click="change(edit)"
        >
          {{
            edit === "advance"
              ? "确认提前排队"
              : edit === "cancel"
                ? "确认取消"
                : edit === "skip"
                  ? "确认跳过"
                  : "确认修改"
          }}
        </UiButton>
      </template>
    </Sheet>
  </div>
</template>
<style scoped>
.plan-preview,
.plan-content,
.plan-progress {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: 16px;
  align-content: start;
}
.plan-preview {
  container-type: inline-size;
  overflow-wrap: anywhere;
}
/* Keep the queue at its current scroll position until the next detail is ready. */
.plan-preview[aria-busy="true"]:not(.inside) {
  min-height: calc(100dvh - var(--mast-height));
}
.plan-preview section.card {
  padding: 21px 23px;
}
.plan-content header,
.commands {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.identity .grow {
  min-width: 85px;
}
.identity small span {
  white-space: nowrap;
}
.identity h2,
.plan-preview h3,
.plan-preview p {
  margin: 0;
}
.identity small,
.plan-preview .fine {
  font-size: 13px;
  color: var(--muted);
}
.plan-fields {
  display: grid;
  grid-template-columns: minmax(0, 0.75fr) minmax(0, 1.45fr);
  gap: 12px;
}
.plan-fields .field,
.plan-content .field,
.plan-content .time-editor {
  min-width: 0;
  margin: 0;
}
.plan-content :deep(textarea) {
  min-height: 90px;
  line-height: 1.65;
  resize: vertical;
}
.plan-content :deep(input),
.plan-content :deep(textarea),
.plan-content :deep(.selectlike),
.locked {
  width: 100%;
  min-width: 0;
  background: var(--subtle);
  font-size: 14px;
}
.locked {
  display: flex;
  align-items: center;
  min-height: 42px;
  padding: 10px 12px;
  border-radius: 13px;
}
.commands {
  justify-content: flex-end;
  gap: 7px;
}
.commands .danger-text {
  margin-right: auto;
  color: var(--red);
  padding-inline: 0;
}
.archived {
  display: grid;
  gap: 12px;
}
.archived .row {
  color: var(--muted);
  font-size: 13px;
}
.archived svg {
  width: 16px;
}
.quote {
  white-space: pre-wrap;
  padding: 12px 16px;
  border-radius: 14px;
  background: var(--subtle);
}
.plan-progress header h3 svg {
  color: var(--accent);
  width: 19px;
}
.plan-content .identity :deep(.avatar) {
  width: 46px;
  height: 46px;
  border-radius: 50%;
}
.plan-content .identity h2 {
  font-size: 17px;
}
.plan-content .identity .icon {
  color: var(--muted);
  background: var(--subtle);
}
.plan-content .identity .icon:hover {
  color: var(--brand);
  background: var(--tint);
}
.plan-content .read-topic {
  background: var(--subtle);
  border-radius: 16px;
  padding: 13px 15px;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 6px 10px;
  align-items: center;
}
.read-topic p {
  grid-column: 1/-1;
}
.read-topic strong {
  font-size: 15px;
  line-height: 1.5;
}
.plan-trail {
  --step: 34px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.plan-trail > li {
  display: grid;
  grid-template-columns: var(--step) minmax(0, 1fr);
  position: relative;
  gap: 13px;
}
.plan-trail > li:not(:last-child) {
  padding-bottom: 16px;
}
.plan-trail > li:not(:last-child)::before {
  content: "";
  position: absolute;
  left: calc(var(--step) / 2 - 1px);
  width: 2px;
  top: var(--step);
  bottom: 0;
  background: var(--line);
}
.plan-trail .mini-icon {
  width: var(--step);
  height: var(--step);
  border-radius: 12px;
}
.plan-trail .event {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.plan-trail .schedule {
  color: var(--sky);
  background: var(--sky-bg);
}
.plan-trail .mini-icon svg {
  width: 17px;
  height: 17px;
}
.trail-step {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 3px;
  min-width: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.trail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 2px 10px;
  min-height: 30px;
  flex-wrap: wrap;
}
.trail-head strong {
  color: var(--ink);
  font-size: 14px;
  font-weight: 640;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.trail-head time {
  font-variant-numeric: tabular-nums;
}
.trail-head .link {
  font-size: inherit;
  min-height: 30px;
  padding: 2px 0 2px 5px;
  gap: 2px;
}
.trail-head .link svg,
.event-link > svg {
  width: 15px;
  height: 15px;
  flex: none;
}
.event-link {
  display: flex;
  width: 100%;
  gap: 8px;
  align-items: center;
  min-height: 40px;
  padding: 8px 10px 8px 13px;
  background: color-mix(in srgb, var(--lilac-bg) 54%, var(--surface));
  color: var(--ink);
  border-radius: 12px;
  text-align: left;
  font-size: 14px;
  line-height: 1.5;
}
.event-name {
  min-width: 0;
  flex: 1;
  white-space: normal;
  text-wrap: balance;
  overflow-wrap: anywhere;
}
.event-link > svg {
  color: var(--lilac);
}
.event-link .badge {
  white-space: nowrap;
  color: var(--lilac);
  background: var(--surface);
  min-height: 23px;
  padding: 2px 8px;
  font-size: 12px;
}
.event-link:not(:disabled):hover {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.evidence,
.window-summary {
  display: flex;
  gap: 5px 7px;
  align-items: center;
  flex-wrap: wrap;
  font-variant-numeric: tabular-nums;
}
.evidence > span:not(.factor) {
  flex-basis: 100%;
}
.evidence .factor {
  background: var(--subtle);
  color: var(--muted);
  border-radius: 999px;
  font-size: 12px;
  padding: 3px 10px;
}
.window-summary span + span::before {
  content: "·";
  margin-right: 7px;
}
.outreach-actions {
  min-width: 0;
}
.inside .plan-progress {
  border-top: 1px solid var(--line);
  padding-top: 20px;
}
@container (max-width:520px) {
  .plan-preview section.card {
    padding: 16px;
  }
  .plan-trail {
    --step: 31px;
  }
  .plan-trail > li {
    gap: 10px;
  }
  .plan-trail > li:not(:last-child) {
    padding-bottom: 14px;
  }
  .trail-head time {
    font-size: 12px;
  }
  .event-link {
    gap: 5px;
    padding-inline: 10px 7px;
    font-size: 13px;
  }
  .window-summary > span:first-child:nth-last-child(3) {
    flex-basis: 100%;
  }
  .window-summary span:nth-child(2):not(:last-child)::before {
    display: none;
  }
  .commands {
    gap: 6px;
  }
  .commands .primary,
  .commands .secondary {
    padding-inline: 11px;
  }
}
@container (max-width:390px) {
  .plan-fields,
  .plan-content .read-topic {
    grid-template-columns: minmax(0, 1fr);
  }
  .read-topic .badge {
    justify-self: start;
  }
  .identity .badge {
    font-size: 12px;
  }
  .identity .icon {
    height: 32px;
    width: 32px;
  }
  .plan-content :deep(.fields) {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
