<script setup lang="ts">
import DialogRow from "../components/DialogRow.vue";
import SearchSelect from "../components/SearchSelect.vue";
import HelpTip from "../components/HelpTip.vue";
import OutputLinks from "../components/OutputLinks.vue";
import TimeWindowEditor from "../components/TimeWindowEditor.vue";
import {
  defineAsyncComponent,
  watch,
  ref,
  computed,
  onBeforeUnmount,
  nextTick,
} from "vue";
import {
  Check,
  Sparkles,
  Clock,
  PenLine,
  ChevronRight,
  ChevronLeft,
  Settings2,
  Image as ImageIcon,
  Plus,
  ArrowRight,
  SkipForward,
  ThumbsUp,
  ThumbsDown,
} from "@lucide/vue";
import {
  state,
  current,
  go,
  api,
  action,
  useList,
  useLoad,
  when,
  day,
  time,
  zoneName,
  type Row,
} from "../state";
import {
  kinds,
  origins,
  shortReason,
  reason,
  tint,
  reasons,
  good,
  status,
} from "../labels";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import More from "../components/More.vue";
import Filter from "../components/Filter.vue";
import Avatar from "../components/Avatar.vue";
import AudienceLabel from "../components/AudienceLabel.vue";
import { useDirectory } from "../directory";
import DecisionTrace from "../components/DecisionTrace.vue";
import Picker from "../components/Picker.vue";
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
const Policy = defineAsyncComponent(() => import("../components/Policy.vue"));
const selected = ref<string>(state.args.id || "");
const selectedContact = ref<string>(state.args.contact || "");
const kind = ref(""),
  logKind = ref<string>(state.args.kind || "");
const history = state.page === "decisions",
  policy = state.page === "policy";
const list = useList(
  history ? "decisions" : "outreach_sessions",
  () => ({
    kind: history ? logKind.value : kind.value,
    limit: history ? 24 : 60,
  }),
  120,
  () => !policy,
);
const pendingList = useList(
  "jobs",
  () => ({
    contact: selectedContact.value,
    q: list.search.trim(),
    kind: kind.value,
    limit: 60,
  }),
  120,
  () => !policy && !history && !!selectedContact.value,
);
const historyList = useList(
  "jobs",
  () => ({
    contact: selectedContact.value,
    q: list.search.trim(),
    kind: kind.value,
    status: "history",
    limit: 30,
  }),
  120,
  () => !policy && !history && !!selectedContact.value,
);
const contact = computed(() =>
  list.rows.find((r: Row) => r.id === selectedContact.value),
);
const { data: contactDetail } = useLoad(
  () =>
    selectedContact.value && !history && !policy
      ? api("person", { id: selectedContact.value }, true)
      : Promise.resolve({}),
  () => selectedContact.value,
);
const { info: contactInfo } = useDirectory(
  () =>
    contactDetail.value?.id === selectedContact.value
      ? contactDetail.value
      : contact.value,
  { detail: true },
);
const contactName = computed(() =>
  selectedContact.value ? contactInfo.value.title : "当前会话",
);
const contactGroup = computed(
  () => contact.value?.group ?? contactDetail.value?.kind === "group",
);
function selectContact(id: string) {
  savedScroll.value = window.scrollY;
  selected.value = "";
  selectedContact.value = id;
  if (state.narrow) nextTick(() => window.scrollTo({ top: 0 }));
}
function newForContact() {
  state.planSeed = {
    id: selectedContact.value,
    label: contactName.value,
    kind: contactGroup.value ? "group" : "private",
  };
  state.newPlan = true;
}
watch(
  () => [pendingList.end, pendingList.loading, pendingList.error],
  () => {
    if (!pendingList.loading && !pendingList.error && pendingList.end)
      pendingList.load(true, true);
  },
);
async function feedback(item: Row, choice: string) {
  await action(async () => {
    const response = await api("observation_feedback", {
      id: item.id,
      previous: item.feedback,
      feedback: item.feedback === choice ? null : choice,
    });
    item.feedback = response.feedback;
  }, "已更新本群的接话反馈");
}
const edit = ref(""),
  start = ref(0),
  end = ref(0),
  asset = ref("");
const savedScroll = ref(0);
function select(id: string) {
  selected.value = id;
}
watch(
  () => [list.search, kind.value],
  () => {
    selected.value = "";
    selectedContact.value = "";
  },
);
watch(
  () => list.rows,
  (rows) => {
    if (
      !state.narrow &&
      !selectedContact.value &&
      !selected.value &&
      !history &&
      !policy &&
      rows[0]
    )
      selectedContact.value = rows[0].id;
  },
);
watch(
  () => state.narrow,
  (n) => {
    if (
      !n &&
      !selectedContact.value &&
      !selected.value &&
      !history &&
      list.rows.length
    )
      selectedContact.value = list.rows[0].id;
  },
);
const {
  data: detail,
  loading,
  error,
  reload,
} = useLoad(
  async () =>
    selected.value && !history && !policy
      ? api("job", { id: selected.value }, true)
      : {},
  () => selected.value,
);
const j = computed(() =>
  selected.value && detail.value?.id === selected.value ? detail.value : null,
);
const showOverview = computed(
  () =>
    !history &&
    !policy &&
    !selectedContact.value &&
    !selected.value &&
    !list.error &&
    !list.rows.length &&
    !list.search &&
    !kind.value &&
    !state.args.contact,
);
const {
  data: overview,
  loading: overviewLoading,
  error: overviewError,
  reload: reloadOverview,
} = useLoad(
  () =>
    showOverview.value
      ? api("initiative_status", {}, true)
      : Promise.resolve({}),
  () => showOverview.value,
);
const overviewStatus = computed(() => {
  const r = overview.value;
  if (!r) return "";
  if (r.status === "delivery_off") return r.status;
  if (r.guard) return "guarded";
  if (r.model_guard) return "model_guarded";
  return r.status;
});
const overviewLabels: Record<string, string> = {
  delivery_off: "主动消息已关闭",
  guarded: "全局暂停发送",
  model_guarded: "后台模型已暂停",
  paused: "联系已暂停",
  no_audience: "等待联系对象",
  consider: "有内容待评估",
  unscheduled: "等待自动调度",
  no_candidate: "等待合适时机",
};
const overviewDetail = computed(() => {
  const r = overview.value;
  if (!r) return "";
  return (
    (
      {
        delivery_off:
          "开启当前角色的主动消息后，系统会根据生活进展和联系权限进行评估。",
        guarded: "全局外发已暂停，恢复后才可发送主动消息。",
        model_guarded: "后台模型调用已暂停，恢复后才能继续自动评估。",
        paused: `联系暂停至 ${when(r.pause, r.timezone)}。`,
        no_audience: "当前没有用途和权限均满足主动联系条件的已接入私聊或群聊。",
        consider: `目前有 ${r.pending} 项分享意向等待评估。`,
        unscheduled: "主动消息已开启，自动评估正在等待调度。",
        no_candidate: "已有可评估的联系对象，暂时没有形成待处理的分享安排。",
      } as Record<string, string>
    )[overviewStatus.value] || ""
  );
});
const overviewNext = computed(() => {
  const r = overview.value;
  if (!r) return "";
  if (
    ["delivery_off", "guarded", "model_guarded", "paused"].includes(
      overviewStatus.value,
    )
  )
    return "已暂停";
  return r.next_at == null
    ? "等待调度"
    : r.next_at <= state.clock
      ? "即将评估"
      : when(r.next_at, r.timezone);
});
const intentResults: Record<string, string> = {
  offer: "形成安排",
  wait: "稍后考虑",
  next_chat: "留到聊天",
  drop: "暂不分享",
};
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
const guarded = computed(() => !!(state.host.guard || j.value?.guard));
const pausedUntil = computed(() =>
  Math.max(current.value?.pause_until || 0, state.host.global_pause || 0),
);
const availability = computed(() => {
  if (!enabled.value) return "主动消息已关闭";
  if (guarded.value) return "全局暂停发送";
  if (pausedUntil.value > state.clock)
    return "暂停至 " + when(pausedUntil.value);
  return "主动消息已开启";
});
function openPolicy() {
  if (guarded.value) go("runtime", { focus: "runtime-outbound_guard" });
  else go("policy", { focus: "delivery" });
}
function nextTime(r: Row) {
  if (r.state === "prepared") return "发送中";
  if (r.state === "running") return "正在准备";
  if (r.reason === "next_chat" || r.decision?.code === "next_chat")
    return "下次聊天";
  if (r.approval === "proposed" || r.reason === "awaiting_consent")
    return "待处理";
  if (r.reason === "manual_review") return "等待处理";
  if (!enabled.value || guarded.value) return "已暂停";
  const at = Math.max(
    r.starts_at,
    r.next_at,
    r.pause || 0,
    pausedUntil.value,
    r.decision?.allowed ? 0 : r.decision?.next_at || 0,
  );
  if (at >= r.expires_at || at === r.expires_at - 1) return "等待条件变化";
  return at <= state.clock ? "即将处理" : when(at, r.timezone);
}
const dates = (r: Row) =>
  when(r.starts_at, r.timezone) +
  " – " +
  (day(r.starts_at, r.timezone) === day(r.expires_at, r.timezone)
    ? time(r.expires_at, r.timezone)
    : when(r.expires_at, r.timezone));
const tag = computed(() => {
  const r = j.value;
  if (!r) return "";
  if (!active.value) return r.reason === "delivery_off" ? r.reason : reason(r);
  if (!enabled.value) return "delivery_off";
  if (guarded.value) return "paused";
  return r.decision.allowed ? reason(r) : r.decision.code;
});
watch(j, (r) => {
  if (r && !selectedContact.value) selectedContact.value = r.contact_id;
});
function begin(mode: string) {
  const x = j.value!;
  edit.value = mode;
  asset.value = x.asset_id || "";
  start.value = Math.max(x.starts_at, Math.ceil((state.clock + 60) / 60) * 60);
  end.value = Math.max(x.expires_at, start.value + 3600);
}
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
const why = computed(() => {
  const r = j.value;
  if (!r) return "";
  if (!active.value) return r.message || reasons[tag.value];
  if (!enabled.value || guarded.value) return availability.value;
  if (!r.decision.allowed) return r.decision.message;
  return r.next_at > state.clock && r.message ? r.message : "联系条件已满足";
});
const nextSettings = computed(() => {
  if (tag.value === "model_paused" || guarded.value) return "运行设置";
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
  else if (name === "查看许可")
    go("people", { id: j.value?.contact_id, tab: "access" });
  else if (name === "创作空间") go("works");
  else if (name === "平台与人设") go("binding");
  else if (name === "模型与用量")
    go(tag.value === "quota" ? "limits" : "models");
  else
    go(tag.value === "account_cap" ? "policy" : "people", {
      id: tag.value === "account_cap" ? "" : j.value?.contact_id,
      tab: "policy",
      focus:
        name === "调整时段"
          ? "quiet"
          : name === "调整频率"
            ? "frequency"
            : name === "话题限制"
              ? "topics"
              : tag.value === "permission"
                ? "permission-" + j.value?.kind
                : !j.value?.delivery
                  ? "delivery"
                  : "",
    });
}
function back() {
  selectedContact.value = "";
  selected.value = "";
  nextTick(() => window.scrollTo({ top: savedScroll.value }));
}
async function change() {
  const x = j.value!,
    op = edit.value;
  await action(async () => {
    const data: Row = { id: x.id, revision: x.revision, action: op };
    if (op === "reschedule") {
      data.start = start.value;
      data.end = end.value;
    }
    if (op === "asset") data.asset = asset.value;
    await api("job_change", data);
    edit.value = "";
    state.version++;
    if (op === "skip" || op === "cancel") {
      selected.value = "";
    }
  }, "已更新安排");
}
function refresh() {
  if (document.hidden || state.busy || edit.value || history || policy) return;
  list.load(false, true);
  if (selectedContact.value) {
    pendingList.load(false, true);
    historyList.load(false, true);
  }
  if (selected.value) reload(true);
  if (showOverview.value) reloadOverview(true);
}
const timer = window.setInterval(refresh, 45000);
onBeforeUnmount(() => clearInterval(timer));
</script>
<template>
  <Policy v-if="policy" />
  <section v-else-if="history" class="card limited stack decision-history">
    <div class="row wrap between decisions-toolbar">
      <div class="segmented">
        <button
          v-for="(label, id) in {
            '': '主动决定',
            intent: '生活分享',
            air: '群内观察',
          }"
          :key="id"
          :class="{ active: logKind === id }"
          @click="logKind = id"
        >
          {{ label }}
        </button>
      </div>
      <Filter v-model="list.search" placeholder="搜索用户或群聊" />
    </div>
    <div
      v-if="logKind === 'air' && list.rows.length"
      class="observation-header"
    >
      <span>群聊与判断</span>
      <span>
        接话反馈<HelpTip
          label="接话反馈如何生效"
          text="可标记近七天的判断，再点一次撤销。最近五次反馈会把本群等待时间调快或调慢，最多两秒。"
        />
      </span>
    </div>
    <DecisionTrace :items="list.rows" :observation="logKind === 'air'">
      <template v-if="logKind === 'air'" #actions="{ item }">
        <div
          v-if="
            item.feedback !== undefined && item.at >= Date.now() / 1000 - 604800
          "
          class="feedback-actions"
          role="group"
          aria-label="接话反馈"
        >
          <button
            v-for="(label, choice) in {
              reply: '可以接话',
              skip: '不该插话',
            }"
            :key="choice"
            type="button"
            class="feedback-option"
            :class="[choice, { active: item.feedback === choice }]"
            :aria-pressed="item.feedback === choice"
            :title="item.feedback === choice ? '点击撤销反馈' : label"
            :disabled="!!state.busy"
            @click="feedback(item, choice)"
          >
            <ThumbsUp v-if="choice === 'reply'" aria-hidden="true" />
            <ThumbsDown v-else aria-hidden="true" />
            {{ label }}
          </button>
        </div>
      </template>
    </DecisionTrace>
    <More
      :list="list"
      :empty="
        logKind === 'intent'
          ? '暂时没有分享决定'
          : logKind === 'air'
            ? '暂无群内观察记录'
            : '暂无联系记录'
      "
      :description="
        logKind === 'air' ? '在群聊的联系策略中设置群聊参与方式。' : ''
      "
    />
  </section>
  <div
    v-else
    class="split outreach"
    :class="{ drilled: !!selectedContact, 'with-overview': showOverview }"
  >
    <section class="card list-pane">
      <button
        type="button"
        class="delivery-status"
        @click="openPolicy"
        :class="{ enabled: enabled && !guarded && pausedUntil <= state.clock }"
      >
        <i aria-hidden="true" />
        <span class="grow truncate">{{ availability }}</span>
        <ChevronRight />
      </button>
      <Filter v-model="list.search" placeholder="搜索用户、群聊或主题" />
      <div class="row between list-caption">
        <b>会话 · {{ list.summary.sessions || 0 }}</b>
        <label class="select-quiet"
          ><SearchSelect
            v-model="kind"
            label="联系类型"
            :options="{ '': '全部类型', ...kinds }"
        /></label>
      </div>
      <div class="queue-summary" v-if="list.summary.pending">
        {{ list.summary.pending }} 条待发送安排
      </div>
      <div class="list-rows conversation-list">
        <button
          v-for="r in list.rows"
          :key="r.id"
          class="list-row conversation-row"
          :class="{ selected: selectedContact === r.id }"
          :aria-current="selectedContact === r.id ? 'true' : undefined"
          @click="selectContact(r.id)"
        >
          <AudienceLabel :person="r" v-slot="{ info }">
            <span class="row between"
              ><strong class="truncate">{{ info.title }}</strong
              ><time>{{ when(r.pending ? r.next_at : r.last_at) }}</time></span
            >
            <span class="clamp">{{ r.topic }}</span>
            <small class="row between"
              ><span
                >{{ r.group ? "群聊" : "私聊" }} · {{ r.history }} 条历史</span
              ><span v-if="r.pending" class="badge brand"
                >{{ r.pending }} 待发送</span
              ></small
            >
          </AudienceLabel>
        </button>
        <More
          :list="list"
          :empty="list.search ? '没有匹配的会话' : '暂无主动消息会话'"
        >
          <button
            v-if="enabled && !list.search"
            class="soft"
            @click="state.newPlan = true"
          >
            <Plus />新建安排
          </button>
        </More>
      </div>
    </section>
    <section class="card detail-pane">
      <button v-if="selectedContact" class="link mobile back" @click="back">
        <ChevronLeft />返回列表
      </button>
      <template v-if="showOverview">
        <Feedback
          v-if="!overview?.status || overviewError"
          :loading="overviewLoading || !overview?.status"
          :error="overviewError"
          @retry="reloadOverview()"
        />
        <div v-else class="initiative-overview stack">
          <div class="section-head row between wrap">
            <h2>自动主动联系</h2>
            <span
              :class="[
                'badge',
                ['consider', 'no_candidate'].includes(overviewStatus)
                  ? 'good'
                  : 'quiet',
              ]"
              >{{ overviewLabels[overviewStatus] }}</span
            >
          </div>
          <p class="fine">{{ overviewDetail }}</p>
          <div class="row wrap">
            <span class="badge brand"
              >自主联系 ·
              {{
                { quiet: "克制", natural: "自然", active: "活跃" }[
                  overview.initiative_level as "quiet" | "natural" | "active"
                ]
              }}</span
            >
            <span v-if="overview.cooling" class="badge warm"
              >{{ overview.cooling }} 个会话因缺少回应而降频</span
            >
          </div>
          <div class="initiative-metrics">
            <div>
              <small>可评估私聊</small>
              <strong>{{ overview.private }}</strong>
              <small>其中主要用户 {{ overview.primary }}</small>
            </div>
            <div>
              <small>可主动分享群聊</small>
              <strong>{{ overview.groups }}</strong>
            </div>
            <div>
              <small>下次自动评估</small>
              <strong class="initiative-time">{{ overviewNext }}</strong>
              <small
                v-if="overview.next_at != null && overviewNext === '已暂停'"
                >原计划 {{ when(overview.next_at, overview.timezone) }}</small
              >
            </div>
          </div>
          <div class="row wrap initiative-links">
            <button
              class="secondary"
              @click="
                overviewStatus === 'guarded' ||
                overviewStatus === 'model_guarded'
                  ? go('runtime', {
                      focus:
                        overviewStatus === 'guarded'
                          ? 'runtime-outbound_guard'
                          : 'runtime-background_guard',
                    })
                  : go('policy', { focus: 'delivery' })
              "
            >
              {{
                overviewStatus === "guarded" ||
                overviewStatus === "model_guarded"
                  ? "运行设置"
                  : "主动互动设置"
              }}<ChevronRight />
            </button>
            <button class="secondary" @click="go('primary')">
              主要用户设置<ChevronRight />
            </button>
          </div>
          <div class="row between wrap initiative-heading">
            <h3>近期分享决定</h3>
            <button class="link" @click="go('decisions', { kind: 'intent' })">
              查看记录<ChevronRight />
            </button>
          </div>
          <ul v-if="overview.recent.length" class="initiative-decisions">
            <li v-for="(entry, index) in overview.recent" :key="index">
              <span class="badge quiet">{{
                intentResults[entry.decision] || "已评估"
              }}</span>
              <div class="grow">
                <p>{{ entry.message }}</p>
                <small>{{ when(entry.at, overview.timezone) }}</small>
              </div>
            </li>
          </ul>
          <p v-else class="fine">近七天暂未产生分享决定。</p>
        </div>
      </template>
      <template v-else-if="selectedContact">
        <header class="conversation-header row between wrap">
          <div class="row grow">
            <Avatar
              :label="contactName"
              :group="contactGroup"
              :image="contactInfo.avatar"
            />
            <div class="grow">
              <h2>{{ contactName }}</h2>
              <small>{{ contactGroup ? "群聊" : "私聊" }} · 主动消息</small>
            </div>
          </div>
          <div class="row wrap">
            <button
              class="secondary"
              @click="go('people', { id: selectedContact, tab: 'policy' })"
            >
              <Settings2 />会话设置
            </button>
            <button class="primary" :disabled="!enabled" @click="newForContact">
              <Plus />新建安排
            </button>
          </div>
        </header>
        <section class="session-timeline pending-timeline">
          <div class="row between">
            <h3>待发送</h3>
            <small>{{ pendingList.rows.length }} 条</small>
          </div>
          <button
            v-for="r in pendingList.rows"
            :key="r.id"
            class="timeline-item pending-item"
            @click="select(r.id)"
          >
            <div class="row between wrap pending-meta">
              <span class="badge brand"><Clock />{{ nextTime(r) }}</span>
              <small>{{ kinds[r.kind] }}</small>
            </div>
            <div class="row between pending-title"><strong>{{ r.topic }}</strong><ChevronRight /></div>
            <span class="pending-state" :class="['badge', tint(reason(r))]">{{ shortReason(r) }}</span>
          </button>
          <More :list="pendingList" empty="暂无待发送安排" />
        </section>
        <section class="session-timeline sent-timeline">
          <h3>主动历史</h3>
          <button
            v-for="r in historyList.rows"
            :key="r.id"
            class="timeline-item history-item"
            @click="select(r.id)"
          >
            <time>{{ when(r.sent_at || r.changed_at || r.created_at) }}</time>
            <div class="history-bubble">
              <p v-if="r.sent_text">{{ r.sent_text }}</p>
              <p v-else>{{ r.topic }}</p>
              <div class="history-meta">
                <span :class="['badge', tint(reason(r))]">{{ shortReason(r) }}</span>
                <span v-if="!r.sent_text">话题记录</span>
                <span>{{ kinds[r.kind] }}</span>
              </div>
            </div>
          </button>
          <More :list="historyList" empty="暂无主动历史" />
        </section>
      </template>
      <Feedback
        v-else
        :empty="list.rows.length ? '选择一个会话' : '暂无安排'"
      />
    </section>
  </div>
  <Sheet
    v-if="selected && !edit"
    wide
    title="主动消息详情"
    :sub="j?.label"
    @close="selected = ''"
  >
    <Feedback v-if="!j" :loading="loading" :error="error" @retry="reload()" />
    <template v-else>
      <div class="row between align-start">
        <h2>{{ j.topic }}</h2>
        <span :class="['badge', tint(tag)]">{{
          reasons[tag] || "待检查"
        }}</span>
      </div>
      <p class="byline">
        <button
          class="link"
          @click="go('people', { id: j.contact_id, tab: 'policy' })"
        >
          {{ j.label }}
        </button>
        · {{ kinds[j.kind] }} ·
        {{ origins[j.origin] }}
        <HelpTip
          v-if="j.origin === 'yunjian'"
          label="云笺单次跟进"
          text="每次授权只发送一条文字消息。"
        />
      </p>
      <div class="stats-strip">
        <div>
          <small>联系时段 · {{ zoneName(j.timezone) }}</small
          ><strong>{{ dates(j) }}</strong>
        </div>
        <div>
          <small
            >{{ active ? "下次处理" : "最后更新"
            }}<HelpTip
              v-if="active"
              label="下次处理时间"
              text="到时会根据对方的许可、勿扰时段和最近互动决定是否发送。"
          /></small>
          <strong>{{
            active
              ? nextTime(j)
              : when(j.trace[0]?.at || j.created_at, j.timezone)
          }}</strong>
        </div>
        <div>
          <small>重复</small>
          <strong>{{ cadence[j.repeat] || "仅一次" }}</strong>
        </div>
      </div>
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
            <time v-if="part.submitted_at">{{ when(part.submitted_at) }}</time>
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
      <h3 class="story-title">
        {{ active ? "当前决定" : "联系结果" }}
      </h3>
      <ol class="story">
        <li v-if="j.intent">
          <span class="mini-icon brand"><Sparkles /></span>
          <div class="grow">
            <strong>分享缘由</strong>
            <p>
              {{
                j.intent.evidence.join("，") || "这次生活有了值得分享的变化。"
              }}
            </p>
            <button
              v-if="j.event"
              class="link"
              @click="
                go('calendar', {
                  id: j.event_id,
                  date: day(j.event.starts_at),
                })
              "
            >
              {{ j.event.title }}<ChevronRight />
            </button>
          </div>
          <time>{{ when(j.created_at) }}</time>
        </li>
        <li v-if="j.approval">
          <span
            :class="[
              'mini-icon',
              ['active', 'done', 'submitted'].includes(j.approval)
                ? 'good'
                : 'warm',
            ]"
            ><Clock
              v-if="
                !['active', 'done', 'submitted'].includes(j.approval)
              " /><Check v-else
          /></span>
          <div class="grow">
            <strong>{{ approvalText[j.approval] || "约定已记录" }}</strong>
            <p>
              {{ kinds[j.kind] }} · {{ when(j.starts_at, j.timezone) }} 开始
            </p>
          </div>
          <time>{{ when(j.created_at) }}</time>
        </li>
        <li>
          <span :class="['mini-icon', tint(tag)]"
            ><Check v-if="good.has(tag)" /><Clock v-else
          /></span>
          <div class="grow">
            <strong>{{ why }}</strong>
            <p v-if="active && material && tag !== 'asset'">
              还缺少可用的图片素材。
            </p>
            <p v-if="j.event">
              {{ j.event.title }} · {{ status[j.event.status] }}
            </p>
            <p class="quote" v-if="j.sent_text || j.approved_text">
              {{ j.sent_text || j.approved_text }}
            </p>
            <DialogRow v-if="j.shared" title="私聊共同经历" compact>
              <p>{{ j.shared }}</p>
            </DialogRow>
            <button
              v-if="active && material"
              class="link"
              @click="begin('asset')"
            >
              <ImageIcon />选择素材
            </button>
          </div>
          <button v-if="active && !material" class="link" @click="resolve">
            {{ nextSettings }}
          </button>
          <time v-else-if="j.trace[0]">{{ when(j.trace[0].at) }}</time>
        </li>
        <li v-if="j.submission">
          <span class="mini-icon good"><Check /></span>
          <div class="grow">
            <strong>{{
              j.submission.receipt_at
                ? "平台已确认送达"
                : "已提交给 AstrBot，送达待确认"
            }}</strong>
            <p v-if="j.submission.responded_at">
              已收到回应 · {{ when(j.submission.responded_at) }}
            </p>
          </div>
          <time>{{ when(j.submission.at) }}</time>
        </li>
      </ol>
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
        v-if="j.trace.length"
        title="最近决定"
        :summary="j.trace.length + ' 条'"
      >
        <DecisionTrace :items="j.trace" embedded />
      </DialogRow>
      <footer
        class="detail-footer row wrap"
        v-if="active"
        :class="{ 'has-repeat': j.repeat !== 'once' }"
      >
        <button
          class="link danger-text"
          @click="begin('cancel')"
          aria-label="取消这条安排"
        >
          <span class="long-word">取消这条安排</span
          ><span class="mobile-word">取消</span>
        </button>
        <span class="grow" />
        <button v-if="j.repeat !== 'once'" class="link" @click="begin('skip')">
          <SkipForward />跳过一次
        </button>
        <button
          v-if="j.origin !== 'yunjian' && j.kind !== 'group_reply'"
          class="primary"
          @click="begin('reschedule')"
        >
          <PenLine />改时间
        </button>
      </footer>
    </template>
  </Sheet>
  <Sheet
    v-if="edit && j"
    center
    :title="
      edit === 'reschedule'
        ? '更改联系时间'
        : edit === 'asset'
          ? '选择图片素材'
          : edit === 'skip'
            ? '跳过本期'
            : '取消这条安排'
    "
    :sub="j.label + ' · ' + j.topic"
    @close="edit = ''"
  >
    <template v-if="edit === 'reschedule'">
      <TimeWindowEditor
        mode="range"
        v-model:start="start"
        v-model:end="end"
        :tz="j.timezone"
        :labels="['开始', '最晚联系']"
      />
    </template>
    <template v-else-if="edit === 'asset'">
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
      <button class="link" @click="go('works')">
        去作品库上传<ArrowRight />
      </button>
    </template>
    <p v-else>
      {{
        edit === "skip"
          ? "只跳过本期，后续安排仍按原计划执行。"
          : "取消后此安排和它后续的重复计划都会停止，历史记录保留。"
      }}
    </p>
    <template #footer
      ><button class="secondary" @click="edit = ''">返回</button
      ><button
        :class="edit === 'cancel' ? 'destructive' : 'primary'"
        :disabled="!!state.busy || (edit === 'asset' && !asset)"
        @click="change"
      >
        {{ edit === "cancel" ? "确认取消" : "确认修改" }}
      </button></template
    >
  </Sheet>
</template>
<style scoped>
.decision-history {
  gap: 12px;
}
.decisions-toolbar {
  gap: 12px;
}
.decisions-toolbar .segmented {
  flex: 0 0 auto;
  max-width: 100%;
}
.decisions-toolbar .filter {
  flex: 1 1 240px;
}
.observation-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 4px 10px;
  margin-bottom: -12px;
  border-bottom: 1px solid var(--line);
  color: var(--muted);
  font-size: 12px;
  font-weight: 550;
}
.observation-header > span:last-child {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.feedback-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.feedback-option {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  gap: 5px;
  min-height: 34px;
  padding: 6px 10px;
  border-radius: 9px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--muted);
  font-size: 12px;
  font-weight: 550;
  white-space: nowrap;
}
.feedback-option svg {
  width: 15px;
  height: 15px;
  flex: none;
}
.feedback-option.reply:hover:not(:disabled),
.feedback-option.reply.active {
  background: var(--mint);
  border-color: color-mix(in srgb, var(--ok) 38%, var(--line));
  color: var(--ok);
}
.feedback-option.skip:hover:not(:disabled),
.feedback-option.skip.active {
  background: var(--peach);
  border-color: color-mix(in srgb, var(--orange) 38%, var(--line));
  color: var(--orange);
}
.feedback-option.active {
  font-weight: 650;
}
.conversation-row {
  min-height: 76px;
  padding: 12px;
  align-items: center;
}
.conversation-row small,
.conversation-row time {
  font-size: 12px;
  color: var(--muted);
}
.queue-summary {
  margin: 0 4px 8px;
  font-size: 13px;
  color: var(--accent);
}
.conversation-header {
  padding-bottom: 16px;
  border-bottom: 1px solid var(--line);
}
.conversation-header h2 {
  margin: 0 0 4px;
}
.conversation-header small {
  color: var(--muted);
}
.session-timeline {
  display: grid;
  gap: 10px;
  min-width: 0;
  padding-top: 18px;
}
.session-timeline h3 {
  margin: 0;
}
.timeline-item {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  justify-content: stretch;
  align-items: start;
  gap: 8px;
  width: 100%;
  text-align: left;
  border-radius: 12px;
  min-width: 0;
  white-space: normal;
  overflow-wrap: anywhere;
}
.pending-item {
  border: 1px solid var(--line);
  padding: 14px 16px;
  background: var(--surface);
  justify-items: stretch;
}
.pending-meta .badge svg { width: 14px; height: 14px; }
.pending-title strong { line-height: 1.5; overflow-wrap: anywhere; }
.pending-title svg { flex: none; color: var(--muted); }
.pending-state { justify-self: start; }
.pending-item:hover,
.history-item:hover .history-bubble {
  border-color: var(--accent);
}
.sent-timeline {
  border-top: 1px solid var(--line);
  margin-top: 18px;
  gap: 16px;
}
.history-item {
  gap: 7px;
  justify-items: end;
  padding: 0;
}
.history-item time {
  font-size: 12px;
  color: var(--muted);
}
.history-bubble {
  width: fit-content;
  max-width: min(90%, 640px);
  justify-self: end;
  border: 1px solid var(--line);
  border-radius: 14px 14px 4px 14px;
  background: var(--subtle);
  padding: 13px 16px;
}
.history-bubble p {
  white-space: pre-wrap;
  line-height: 1.6;
  margin: 0 0 10px;
  color: var(--text);
}
.history-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; color: var(--muted); font-size: 12px; }
.history-meta .badge { flex: 0 0 auto; font-size: 11px; }
@media (max-width: 500px) { .history-bubble { max-width: 100%; padding: 11px 12px; } }
.delivery-status {
  width: 100%;
  flex: none;
  min-height: 38px;
  padding: 6px 9px;
  margin: -4px 0 10px;
  text-align: left;
  font-size: 14px;
  font-weight: 550;
  color: var(--muted);
  border-radius: 10px;
}
.delivery-status:hover {
  background: var(--subtle);
}
.delivery-status i {
  width: 8px;
  height: 8px;
  margin: 0 4px;
  border-radius: 50%;
  background: var(--quiet);
  box-shadow: 0 0 0 4px var(--subtle);
}
.delivery-status.enabled i {
  background: var(--ok);
  box-shadow: 0 0 0 4px var(--mint);
}
.delivery-status .lucide {
  width: 16px;
}
.next-mark {
  color: var(--accent);
  background: var(--surface);
  font-size: 12px;
  border-radius: 6px;
  padding: 1px 6px;
}
.list-row time,
.story time {
  flex: none;
}
.list-row .state-line {
  min-height: 23px;
}
.detail-pane > .row h2,
.detail-pane .story .grow {
  overflow-wrap: anywhere;
  min-width: 0;
}
.stats-strip > div:first-child {
  flex: 1.55;
}
.stats-strip > div:last-child {
  flex: 0.68;
}
.stats-strip small {
  display: flex;
  align-items: center;
}
.stats-strip strong {
  line-height: 1.5;
  text-wrap: balance;
}
.outreach-actions {
  margin-block: 14px 12px;
}
.initiative-overview {
  gap: 17px;
  min-width: 0;
}
.initiative-overview .section-head {
  margin-bottom: 0;
}
.initiative-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr)) minmax(0, 1.35fr);
  gap: 10px;
}
.initiative-metrics > div {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 13px;
  border-radius: 12px;
  background: var(--subtle);
}
.initiative-metrics strong {
  font-size: 23px;
}
.initiative-metrics .initiative-time {
  font-size: 15px;
  overflow-wrap: anywhere;
}
.initiative-heading {
  margin-top: 4px;
}
.initiative-decisions li {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 0;
  border-top: 1px solid var(--line);
}
.initiative-decisions p {
  margin: 0 0 3px;
}
.outreach.with-overview .detail-pane {
  display: flex;
}
@media (max-width: 500px) {
  .initiative-metrics {
    grid-template-columns: 1fr 1fr;
  }
  .initiative-metrics > div:last-child {
    grid-column: 1 / -1;
  }
  .stats-strip {
    display: grid;
    grid-template-columns: 1.4fr 1fr;
    gap: 12px 0;
  }
  .stats-strip > div {
    gap: 4px;
  }
  .stats-strip > div:first-child {
    grid-column: 1 / -1;
  }
  .stats-strip > div:nth-child(2) {
    border-left: 0;
  }
}
</style>
