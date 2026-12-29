<script setup lang="ts">
import {
  defineAsyncComponent,
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  watch,
} from "vue";
import {
  ArrowUp,
  CheckCircle2,
  ChevronRight,
  Clock,
  ListChecks,
  Pause,
  Plus,
  ListFilter,
  X,
} from "@lucide/vue";
import {
  state,
  current,
  deliveryScope,
  deliveryStatus,
  FOREVER,
  go,
  api,
  action,
  useList,
  useLoad,
  when,
  type Row,
} from "../state";
import { kinds, shortReason, reason, tint } from "../labels";
import AudienceLabel from "../components/AudienceLabel.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import Feedback from "../components/Feedback.vue";
import Filter from "../components/Filter.vue";
import More from "../components/More.vue";
import PlanContact from "../components/PlanContact.vue";
import SearchSelect from "../components/SearchSelect.vue";
import QueuePlan from "../components/QueuePlan.vue";
const DecisionHistory = defineAsyncComponent(
  () => import("../components/DecisionHistory.vue"),
);
const Policy = defineAsyncComponent(() => import("../components/Policy.vue"));
const history = state.page === "decisions",
  policy = state.page === "policy";
const selected = ref<string>(state.args.id || "");
const pinned = ref(!!selected.value);
const selectedContact = ref<string>(state.args.contact || "");
const picked = ref<Row>({});
const showSettings = ref(false);
const kind = ref("");
const showFilters = ref(!!selectedContact.value);
const status = ref("");
const states: Record<string, string> = {
  "": "待发送",
  sent: "已发送",
  stopped: "已结束",
};
const queue = ref<HTMLElement>();
const detail = ref<HTMLElement>();
const planView = ref<InstanceType<typeof QueuePlan>>();
const list = useList(
  "jobs",
  () => ({
    kind: kind.value,
    contact: selectedContact.value,
    status: status.value,
    limit: 30,
  }),
  120,
  () => !policy && !history,
);
const filtered = computed(
  () => !!(list.search || selectedContact.value || kind.value),
);
watch(
  () => list.summary,
  (summary) => {
    if (!filtered.value && typeof summary.pending === "number")
      state.pending = summary.pending;
  },
);
function clearFilters() {
  releasePin();
  list.search = "";
  selectedContact.value = "";
  kind.value = "";
  picked.value = {};
}

// A partially loaded queue cannot prove that the selected plan disappeared.
// Wait for the end of the list or a refresh of the plan itself.
const chosenId = computed(() => selected.value || list.rows[0]?.id || "");
watch(
  () => list.rows,
  (rows) => {
    if (history || pinned.value) return;
    if (
      !selected.value ||
      (!list.end && !rows.some((item) => item.id === selected.value))
    )
      selected.value = rows[0]?.id || "";
  },
);
watch(
  () => [list.search, kind.value, selectedContact.value, status.value],
  () => {
    if (!pinned.value) selected.value = "";
  },
);
let scrollAfterLoad = pinned.value;
async function openItem(r: Row) {
  if (r.id !== chosenId.value) return;
  const view = ["ready", "waiting", "running", "prepared"].includes(r.state)
    ? ""
    : r.submission
      ? "sent"
      : "stopped";
  if (status.value !== view) {
    if (pinned.value) status.value = view;
    else {
      selected.value = "";
      scrollAfterLoad = false;
      if (!list.loading) list.load(false, true);
      return;
    }
  }
  if (scrollAfterLoad && chosenId.value === r.id) {
    scrollAfterLoad = false;
    await nextTick();
    scrollToPane(detail.value);
  }
}
function scrollToPane(pane?: HTMLElement) {
  if (!pane || !queue.value || !detail.value) return;
  if (
    queue.value.getBoundingClientRect().bottom <=
    detail.value.getBoundingClientRect().top + 2
  ) {
    pane.scrollIntoView({
      block: "start",
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
    pane.focus({ preventScroll: true });
  }
}
function select(id: string) {
  scrollAfterLoad = chosenId.value !== id;
  pinned.value = false;
  selected.value = id;
  if (!scrollAfterLoad) scrollToPane(detail.value);
}
function releasePin() {
  pinned.value = false;
  scrollAfterLoad = false;
}
function filterContact(r: Row) {
  releasePin();
  picked.value = r;
}
async function newFilteredPlan() {
  const id = selectedContact.value;
  if (id) {
    if (picked.value.id !== id) {
      const visit = state.visit;
      const loaded = await action(async () => {
        const r = await api("person", { id }, true);
        if (visit !== state.visit || selectedContact.value !== id) return;
        picked.value = { id, label: r.name, kind: r.kind };
      });
      if (!loaded || visit !== state.visit || selectedContact.value !== id)
        return;
    }
    state.planSeed = { id, label: picked.value.label, kind: picked.value.kind };
  }
  state.newPlan = true;
}
function updated(op: string) {
  if (op === "skip" || op === "cancel") {
    selected.value = "";
    pinned.value = false;
    scrollToPane(queue.value);
  }
}
const showOverview = computed(
  () =>
    !history &&
    !policy &&
    !chosenId.value &&
    !list.loading &&
    !list.error &&
    !list.search &&
    !kind.value &&
    !status.value &&
    !selectedContact.value,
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
          "在主动互动设置中开启主动消息，选择全局、平台或具体会话即可。",
        guarded: "全局外发已暂停，恢复后才可发送主动消息。",
        model_guarded: "后台模型调用已暂停，恢复后才能继续自动评估。",
        paused:
          r.pause >= FOREVER
            ? "联系已暂停，需手动恢复。"
            : `联系暂停至 ${when(r.pause, r.timezone)}。`,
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

const scoped = computed(() =>
  selectedContact.value && list.summary.contact === selectedContact.value
    ? list.summary
    : undefined,
);
const disconnected = computed(
  () =>
    scoped.value?.platform_enabled === false ||
    current.value?.enabled_platforms?.length === 0,
);
const enabled = computed(
  () =>
    !disconnected.value &&
    !!(scoped.value?.delivery ?? current.value?.delivery),
);
const guarded = computed(() => !!state.host.guard || !state.host.enabled);
const pausedUntil = computed(() =>
  Math.max(
    scoped.value?.pause ?? current.value?.pause_until ?? 0,
    state.host.global_pause || 0,
  ),
);
const availability = computed(() => {
  if (selectedContact.value && !scoped.value)
    return list.loading ? "正在读取会话" : "查看会话设置";
  if (disconnected.value)
    return selectedContact.value ? "会话尚未接入" : "选择平台";
  if (!enabled.value) return "主动消息已关闭";
  if (guarded.value) return "全局暂停发送";
  if (pausedUntil.value >= FOREVER) return "已暂停，需手动恢复";
  if (pausedUntil.value > state.clock)
    return "暂停至 " + when(pausedUntil.value);
  if (!selectedContact.value && deliveryStatus.value === "部分暂停")
    return "部分会话已暂停";
  if (!selectedContact.value && deliveryStatus.value === "部分开启")
    return "主动消息部分开启";
  return "主动消息已开启";
});
function openPolicy() {
  if (guarded.value) go("runtime", { focus: "runtime-outbound_guard" });
  else if (disconnected.value) go("platforms");
  else if (selectedContact.value)
    go("policy", { contact: selectedContact.value, focus: "delivery" });
  else if (
    pausedUntil.value > state.clock ||
    deliveryStatus.value === "部分暂停"
  )
    state.pause = true;
  else go("policy", deliveryScope.value);
}

function nextTime(r: Row) {
  if (status.value) return when(r.sent_at || r.changed_at || r.created_at);
  if (r.state === "prepared") return "发送中";
  if (r.state === "running") return "正在准备";
  if (r.reason === "next_chat") return "下次聊天";
  if (["manual_review", "awaiting_consent"].includes(r.reason)) return "待处理";
  if (r.delivery === 0) return "已关闭";
  if (guarded.value || r.pause >= FOREVER || pausedUntil.value >= FOREVER)
    return "已暂停";
  const at = Math.max(r.starts_at, r.next_at, r.pause || 0, pausedUntil.value);
  if (at >= r.expires_at - 1) return "等待条件变化";
  return at <= state.clock ? "即将处理" : when(at);
}
function person(r: Row) {
  return {
    id: r.contact_id,
    kind: r.group ? "group" : "private",
    label: r.label,
    remark: r.remark,
    platform: r.platform,
    adapter: r.adapter,
  };
}
function refresh() {
  if (document.hidden || state.busy || state.newPlan || history || policy)
    return;
  // Avoid polling more than one server page. A manual refresh or save still
  // revalidates the entire loaded queue.
  if (!list.loading && list.rows.length <= 60) list.load(false, true);
  planView.value?.refresh();
  if (showOverview.value) reloadOverview(true);
}
const timer = window.setInterval(refresh, 45000);
onBeforeUnmount(() => clearInterval(timer));
</script>
<template>
  <Policy v-if="policy" />
  <DecisionHistory v-else-if="history" />

  <section v-else class="scheduler">
    <div
      class="summary"
      :class="{ paused: !enabled || guarded || pausedUntil > state.clock }"
    >
      <UiButton class="summary-link" @click="openPolicy">
        <CheckCircle2
          v-if="enabled && !guarded && pausedUntil <= state.clock"
        /><Pause v-else /> <strong>{{ availability }}</strong><ChevronRight />
      </UiButton>
      <span v-if="!list.loading || list.rows.length || chosenId"
        ><span v-if="filtered">当前筛选</span>待发送
        {{ list.summary.pending || 0 }} 条 <i /> 今日已发送
        {{ list.summary.sent_today || 0 }} 条</span
      >
    </div>
    <div class="queue-columns">
      <section
        ref="queue"
        class="queue card"
        tabindex="-1"
        aria-label="调度队列"
      >
        <header class="row between">
          <h2 class="row"><ListChecks />调度队列</h2>
          <div class="row tight filters-head">
            <small v-if="!list.loading || list.rows.length"
              >{{ list.summary.total || 0 }} 条</small
            >
            <UiButton
              type="button"
              class="queue-toggle"
              :aria-expanded="showFilters"
              :class="{ active: showFilters || filtered }"
              aria-controls="queue-filters"
              aria-label="搜索与筛选安排"
              @click="showFilters = !showFilters"
            >
              <ListFilter />筛选
            </UiButton>
          </div>
        </header>
        <div v-rail class="segmented" role="group" aria-label="发送状态">
          <UiButton
            v-for="(label, id) in states"
            :key="id"
            :aria-pressed="id === status"
            :class="{ active: id === status }"
            @click="
              releasePin();
              status = id;
            "
            >{{ label }}</UiButton
          >
        </div>
        <div class="filters-panel" id="queue-filters" v-if="showFilters">
          <Filter
            v-model="list.search"
            placeholder="搜索用户、群聊或主题"
            @update:model-value="releasePin"
          />
          <div class="queue-filter">
            <AudiencePicker
              v-model="selectedContact"
              kind="target"
              placeholder="全部会话"
              nullable
              @change="filterContact"
            />
            <SearchSelect
              v-model="kind"
              label="联系类型"
              :options="{ '': '全部类型', ...kinds }"
              @update:model-value="releasePin"
            />
          </div>
        </div>
        <div class="filter-badges" v-if="filtered">
          <span class="truncate">{{
            [
              list.search,
              picked.label || (selectedContact ? "指定会话" : ""),
              kinds[kind],
            ]
              .filter(Boolean)
              .join(" · ")
          }}</span>
          <UiButton type="button" @click="clearFilters" class="link"
            ><X />清空筛选</UiButton
          >
        </div>
        <div class="plans">
          <UiButton
            v-for="r in list.rows"
            :key="r.id"
            class="queue-row"
            :class="{ selected: r.id === chosenId }"
            :aria-pressed="r.id === chosenId"
            aria-controls="queue-detail"
            @click="select(r.id)"
          >
            <span class="plan-head">
              <AudienceLabel :person="person(r)" v-slot="{ info }">
                <b class="truncate">{{ info.title }}</b>
                <small class="kind" :class="r.kind">{{ kinds[r.kind] }}</small>
              </AudienceLabel>
              <time><Clock />{{ nextTime(r) }}</time>
            </span>
            <span class="excerpt"
              ><span class="clamp">{{ r.sent_text || r.topic }}</span
              ><ChevronRight
            /></span>
            <span
              v-if="
                status ||
                ![
                  'created',
                  'early',
                  'promised',
                  'eligible',
                  'new_progress',
                  'idle_contact',
                ].includes(r.reason)
              "
              :class="['badge', tint(reason(r))]"
              >{{ shortReason(r) }}</span
            >
          </UiButton>
          <More
            :list="list"
            :empty="
              list.search || kind || selectedContact
                ? '没有匹配的安排'
                : status
                  ? '这里还没有记录'
                  : '目前没有待发送的安排'
            "
          >
            <UiButton v-if="!status" class="soft" @click="newFilteredPlan"
              ><Plus />新建安排</UiButton
            >
            <UiButton
              v-else
              class="soft"
              @click="
                releasePin();
                status = '';
              "
              >查看待发送</UiButton
            >
            <UiButton
              v-if="selectedContact"
              class="link"
              @click="showSettings = true"
              >会话设置</UiButton
            >
          </More>
        </div>
        <PlanContact
          v-if="showSettings && selectedContact"
          :contact="selectedContact"
          :label="picked.label || ''"
          @close="showSettings = false"
        />
      </section>
      <div ref="detail" class="queue-detail" id="queue-detail" tabindex="-1">
        <UiButton
          v-if="chosenId"
          class="link back-to-queue"
          @click="scrollToPane(queue)"
          ><ArrowUp />返回调度队列</UiButton
        >
        <QueuePlan
          v-if="chosenId"
          :key="chosenId"
          ref="planView"
          :id="chosenId"
          @loaded="openItem"
          @updated="updated"
        />
        <section v-else-if="showOverview" class="card overview">
          <Feedback
            v-if="!overview?.status || overviewError"
            :loading="overviewLoading || !overview?.status"
            :error="overviewError"
            @retry="reloadOverview()"
          />
          <div v-else class="initiative-overview stack">
            <div class="section-head row between wrap">
              <h2>自主联系概况</h2>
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
                  {
                    quiet: "克制",
                    natural: "自然",
                    active: "活跃",
                    mixed: "按会话设置",
                  }[
                    overview.initiative_level as
                      "quiet" | "natural" | "active" | "mixed"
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
              <UiButton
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
                    : openPolicy()
                "
              >
                {{
                  overviewStatus === "guarded" ||
                  overviewStatus === "model_guarded"
                    ? "运行设置"
                    : overviewStatus === "paused"
                      ? "管理暂停"
                      : disconnected
                        ? "查看平台"
                        : "主动互动设置"
                }}<ChevronRight />
              </UiButton>
              <UiButton class="secondary" @click="go('primary')">
                主要用户设置<ChevronRight />
              </UiButton>
            </div>
            <div class="row between wrap initiative-heading">
              <h3>近期分享决定</h3>
              <UiButton
                class="link"
                @click="go('decisions', { kind: 'intent' })"
              >
                查看记录<ChevronRight />
              </UiButton>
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
        </section>
        <section
          v-else-if="!list.loading && !list.error"
          class="card empty-detail"
        >
          <ListChecks />
          <h3>{{ status ? "暂无相关记录" : "暂时没有匹配的安排" }}</h3>
          <p class="fine">换个筛选条件再看看。</p>
        </section>
      </div>
    </div>
  </section>
</template>
<style scoped>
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

.scheduler {
  display: grid;
  gap: 16px;
  min-width: 0;
  container-type: inline-size;
}
.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 13px;
  padding: 11px 17px;
  border-radius: 17px;
  background: var(--mint);
  color: var(--ok);
  font-size: 13px;
}
.summary.paused {
  background: var(--peach);
  color: var(--orange);
}
.summary-link,
.summary > span {
  display: flex;
  align-items: center;
  gap: 8px;
  color: inherit;
}
.summary-link {
  padding: 0;
  font-size: 14px;
  white-space: normal;
  text-align: left;
}
.summary-link svg {
  width: 17px;
  height: 17px;
  flex: none;
}
.summary-link svg:last-child {
  width: 14px;
}
.summary i {
  display: inline-block;
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: currentColor;
}
.queue-columns {
  display: grid;
  grid-template-columns: clamp(296px, 30.5%, 360px) minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}
.queue,
.queue-detail {
  min-width: 0;
  scroll-margin-top: calc(var(--mast-height, 74px) + 14px);
}
.queue {
  display: flex;
  position: sticky;
  top: calc(var(--mast-height, 74px) + 14px);
  max-height: max(440px, calc(100dvh - var(--mast-height, 74px) - 30px));
  flex-direction: column;
  gap: 12px;
  padding: 18px;
}
.queue header h2,
.queue small,
.queue-row time {
  margin: 0;
}
.queue header h2 svg,
.excerpt svg {
  color: var(--accent);
  width: 19px;
  height: 19px;
  flex: none;
}
.queue small,
.queue-row time {
  color: var(--muted);
  font-size: 12px;
}
.queue .segmented {
  width: 100%;
  border-radius: 999px;
}
.queue .segmented button {
  padding-inline: 6px;
  font-size: 13px;
}
.queue-toggle,
.filter-badges {
  display: flex;
  align-items: center;
  gap: 5px;
  justify-content: space-between;
}
.queue-toggle {
  min-height: 32px;
  padding: 6px 10px;
  border-radius: 999px;
  font-size: 13px;
  color: var(--muted);
}
.queue-toggle:hover,
.queue-toggle.active {
  color: var(--brand);
  background: var(--tint);
}
.queue-toggle svg,
.filter-badges svg {
  width: 15px;
  height: 15px;
}
.filters-panel {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 9px;
}
.filters-panel :deep(.filter) {
  border: 1px solid var(--line);
  border-radius: 13px;
  background: var(--surface);
  min-width: 0;
}
.filters-panel :deep(input[type="search"]) {
  background: transparent;
}
.filters-panel :deep(.filter:focus-within) {
  border-color: var(--berry);
}
.filter-badges {
  font-size: 13px;
  padding: 0 4px;
  color: var(--brand);
}
.filter-badges button {
  flex: none;
  font-size: 13px;
}
.queue-filter {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  min-width: 0;
}
.queue-filter > * {
  min-width: 0;
}
.queue-filter :deep(.selectlike) {
  min-width: 0;
  width: 100%;
  font-size: 13px;
  padding: 7px 10px;
}
.plans {
  display: grid;
  align-content: start;
  gap: 10px;
  min-height: 80px;
  max-height: max(330px, calc(100dvh - 310px));
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  padding: 4px;
  margin-inline: -4px;
}
.queue-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  width: 100%;
  min-width: 0;
  gap: 8px;
  justify-items: stretch;
  text-align: left;
  padding: 15px 13px;
  border: 1px solid var(--line);
  border-radius: 18px;
  white-space: normal;
  background: var(--surface);
  transition:
    background var(--motion),
    border-color var(--motion);
}
.queue-row:hover {
  background: var(--subtle);
  border-color: var(--border);
}
.queue-row.selected {
  background: var(--selected);
  border-color: var(--berry);
}
.plan-head,
.queue-row time,
.excerpt {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 8px;
}
.plan-head :deep(.grow) {
  display: grid;
  min-width: 0;
  gap: 4px;
}
.plan-head :deep(.avatar) {
  height: 39px;
  width: 39px;
  flex: none;
  border-radius: 50%;
}
.plan-head b {
  font-size: 14px;
}
.plan-head .kind {
  font-size: 11px;
  color: var(--lilac);
  background: var(--lilac-bg);
  border-radius: 999px;
  justify-self: start;
  padding: 1px 7px;
  font-weight: 550;
}
.plan-head .kind.interest,
.plan-head .kind.ritual {
  color: var(--orange);
  background: var(--peach);
}
.plan-head .kind.daily,
.plan-head .kind.group_open {
  color: var(--ok);
  background: var(--mint);
}
.plan-head .kind.care,
.plan-head .kind.reconnect {
  color: var(--sky);
  background: var(--sky-bg);
}
.queue-row.selected time,
.queue-row.selected b {
  color: var(--brand);
}

.queue-row time {
  font-weight: 400;
  gap: 4px;
  flex: none;
}
.queue-row time svg {
  width: 13px;
  height: 13px;
}
.excerpt {
  justify-content: space-between;
  font-size: 14px;
  line-height: 1.62;
  font-weight: 400;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.excerpt svg {
  flex: none;
  color: var(--muted);
  width: 15px;
  height: 15px;
}
.queue-row .badge {
  justify-self: start;
  font-size: 12px;
  white-space: normal;
}
.back-to-queue {
  display: none;
}
.empty-detail {
  display: grid;
  justify-items: center;
  align-content: center;
  text-align: center;
  gap: 8px;
  min-height: 250px;
  color: var(--muted);
}
.empty-detail svg {
  width: 32px;
  height: 32px;
  color: var(--accent);
}
.empty-detail p,
.empty-detail h3 {
  margin: 0;
}
.overview {
  padding: var(--pad);
}
@container (max-width:760px) {
  .queue-columns {
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
  }
  .queue {
    position: static;
    max-height: none;
    padding: 15px;
  }
  .back-to-queue {
    display: inline-flex;
    margin-bottom: 9px;
  }
  .plans {
    max-height: max(360px, 55dvh);
  }
  .empty-detail {
    display: none;
  }
  .summary {
    padding: 10px 14px;
    font-size: 12px;
    gap: 5px 9px;
  }
  .initiative-metrics {
    grid-template-columns: 1fr 1fr;
  }
  .initiative-metrics > div:last-child {
    grid-column: 1/-1;
  }
}
@container (max-width:460px) {
  .summary .summary-link {
    font-size: 13px;
    gap: 6px;
  }
  .summary .summary-link svg:last-child {
    display: none;
  }
  .summary > span {
    gap: 6px;
  }
  .queue-row {
    padding: 14px 12px;
  }
}
@container (max-width:350px) {
  .queue {
    padding: 12px;
  }
  .queue-row {
    padding: 12px;
  }
  .plan-head {
    flex-wrap: wrap;
  }
  .plan-head .grow {
    min-width: 62px;
  }
}
@container (max-width:315px) {
  .queue-filter {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
