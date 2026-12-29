<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import SearchSelect from "../components/SearchSelect.vue";
import {
  computed,
  ref,
  watch,
  defineAsyncComponent,
  onBeforeUnmount,
} from "vue";
import {
  ChevronLeft,
  ChevronRight,
  Plus,
  Sparkles,
  RotateCcw,
  CalendarDays,
  Settings2,
  History,
  BookOpen,
  Package,
  Heart,
  Repeat,
  Lightbulb,
  CakeSlice,
  Shirt,
  Smile,
  MessageCircle,
  Leaf,
  NotebookPen,
  CalendarCheck2,
  SlidersHorizontal,
  Clock3,
  ArrowRight,
  ListChecks,
} from "@lucide/vue";
import {
  state,
  go,
  day,
  shift,
  stamp,
  time,
  when,
  zoneName,
  useList,
  useLoad,
  action,
  api,
  notice,
  type Row,
} from "../state";
import ActivityTimeline from "../components/ActivityTimeline.vue";
import { status, tint, noteKinds } from "../labels";
import Feedback from "../components/Feedback.vue";
import Filter from "../components/Filter.vue";
import More from "../components/More.vue";
import BatchRemove from "../components/BatchRemove.vue";
import { useBatchRemove } from "../batchRemove";
const LifeEditor = defineAsyncComponent(
  () => import("../components/LifeEditor.vue"),
);
const WorkQueue = defineAsyncComponent(
  () => import("../components/WorkQueue.vue"),
);
const journal = state.page === "journal";
const date = ref<string>(state.args.date || day());
const tasks = ref<Row>(),
  editor = ref<Row>();
const kind = ref(""),
  drag = ref<Row>(),
  drop = ref("");
const list = useList(journal ? "notes" : "projects", () => ({
  status: kind.value,
  limit: journal ? 18 : 12,
}));
const batch = useBatchRemove(
  list,
  () => "notes",
  () => [kind.value, list.search],
);
const days = computed(() => {
  const weekday = new Date(date.value + "T12:00:00Z").getUTCDay();
  const monday = shift(date.value, -((weekday + 6) % 7));
  return Array.from({ length: 7 }, (_, i) => shift(monday, i));
});
const label = (d: string) =>
  ["日", "一", "二", "三", "四", "五", "六"][
    new Date(d + "T12:00:00Z").getUTCDay()
  ];
const extras = ref<Row[]>([]),
  cursor = ref("");
const range = () => ({
  start: stamp(date.value),
  end: stamp(shift(date.value, 1)),
});
const noteArt: Record<string, typeof BookOpen> = {
  diary: BookOpen,
  item: Package,
  habit: Repeat,
  anniversary: CakeSlice,
  outfit: Shirt,
  mood: Smile,
  topic: MessageCircle,
  ritual: Heart,
  idea: Lightbulb,
};
const noteOptions = { "": "全部", ...noteKinds };
const weekKey = computed(() => days.value[0]);
const singleDay = ref("");
const targetEvent = !journal && state.args.id;
let pending = String(state.args.id || state.args.project || "");
watch([date, kind, tasks, () => list.search, () => batch.selecting], () => {
  pending = "";
});
onBeforeUnmount(() => {
  pending = "";
});
// Fetch one week once. If the server paginates or limits recurring anchors,
// use dated pages and never mark unobserved days as empty.
const { data, loading, error, reload } = useLoad(
  async () => {
    if (journal) return {};
    const key = weekKey.value;
    if (singleDay.value === key) {
      const bounds = range();
      const page = await api("calendar", bounds, true);
      if (!pending || !targetEvent) return page;
      // A decision or queued message may link past the first 60 entries on
      // a busy day. Stop as soon as the selection changes.
      const items = [...page.items];
      let next = page.next;
      const cursors = new Set<string>();
      while (
        pending &&
        next &&
        !cursors.has(next) &&
        !items.some((r) => r.id === pending)
      ) {
        cursors.add(next);
        const extra = await api("calendar", { ...bounds, after: next }, true);
        items.push(...extra.items);
        next = extra.next;
      }
      return { ...page, items, next };
    }
    const result = await api(
      "calendar",
      { start: stamp(key), end: stamp(shift(key, 7)) },
      true,
    );
    return { ...result, week: key };
  },
  () => [weekKey.value, singleDay.value === weekKey.value ? date.value : ""],
);
const entries = computed(() => {
  const byDay = new Map<string, Row[]>();
  if (!data.value || journal) return byDay;
  const all: Row[] = [...data.value.items, ...extras.value];
  if (extras.value.length) all.sort((a, b) => a.start - b.start);
  const first = weekKey.value;
  const last = days.value[6];
  for (const r of all) {
    const start = day(r.start),
      end = day(r.end - 1);
    for (
      let d = start < first ? first : start;
      d <= end && d <= last;
      d = shift(d, 1)
    ) {
      if (!byDay.has(d)) byDay.set(d, []);
      byDay.get(d)!.push(r);
    }
  }
  return byDay;
});
const items = computed(() => entries.value.get(date.value) || []);
const completed = computed(
  () =>
    items.value.filter(
      (r) => r.status === "finished" || (r.fixed && r.end <= state.clock),
    ).length,
);
const scheduled = computed(
  () =>
    items.value.filter((r) => !["cancelled", "blocked"].includes(r.status))
      .length,
);
function countFor(d: string) {
  if (!data.value || (!data.value.week && d !== date.value)) return undefined;
  return (
    entries.value
      .get(d)
      ?.filter((r) => !["cancelled", "blocked"].includes(r.status)).length || 0
  );
}
function edit(type: string, item?: Row, project?: string, moved?: number) {
  pending = "";
  if (item?.fixed) {
    go("persona", { focus: "anchors" });
    return;
  }
  editor.value = {
    type,
    item,
    project,
    moved,
    date: date.value,
    kind: journal ? kind.value : "",
  };
}
if (state.args.new) edit(journal ? "note" : "event");
watch(data, (x) => {
  extras.value = [];
  if (x?.week && (x.next || x.items.filter((r: Row) => r.fixed).length >= 90)) {
    singleDay.value = x.week;
    return;
  }
  cursor.value = x?.next || "";
  if (x && pending && targetEvent) {
    const item = items.value.find((r) => r.id === pending);
    pending = "";
    if (item) edit("event", item);
    else notice("这条日程已变更或不在所选日期。");
  }
});
const requested = journal ? pending : state.args.project;
if (requested) {
  const launch = state.visit;
  const unwatch = watch(
    () => list.loading,
    async (busy) => {
      if (busy || list.error || state.visit !== launch) return;
      unwatch();
      if (!pending) return;
      const open = (record: Row) => edit(journal ? "note" : "project", record);
      const entry = list.rows.find((r) => r.id === requested);
      if (entry) open(entry);
      else
        await action(async () => {
          const page = await api(
            journal ? "notes" : "projects",
            { id: requested, limit: 1 },
            true,
          );
          if (state.visit !== launch || !pending) return;
          pending = "";
          if (page.items.length) open(page.items[0]);
          else notice("这条记录已不存在");
        });
    },
  );
}
async function more() {
  const dateKey = date.value;
  await action(async () => {
    const result = await api(
      "calendar",
      { ...range(), after: cursor.value },
      true,
    );
    if (dateKey !== date.value) return;
    extras.value.push(...result.items);
    cursor.value = result.next;
  });
}
function saved(d: string) {
  editor.value = undefined;
  date.value = d;
  state.version++;
}
function queue(t: Row) {
  editor.value = undefined;
  tasks.value = t;
}
function movable(r: Row) {
  return (
    !r.locked &&
    !r.fixed &&
    r.start > state.clock &&
    ["planned", "blocked"].includes(r.status)
  );
}
function moving(e: DragEvent, r: Row) {
  if (!movable(r)) {
    e.preventDefault();
    return;
  }
  drag.value = r;
  e.dataTransfer?.setData("text/plain", r.id);
}
function move(d: string) {
  const r = drag.value;
  drop.value = "";
  drag.value = undefined;
  if (!r || !movable(r)) return;
  action(async () => {
    const moved = stamp(d + "T" + time(r.start));
    if (moved <= state.clock) throw new Error("请选择未来的日期和时间。");
    edit("event", r, "", moved);
  });
}
</script>
<template>
  <div v-if="journal" class="stack life-page journal">
    <section class="card journal-nav">
      <div class="toolbar">
        <h2 class="row">
          <span class="mini-icon brand"><NotebookPen /></span>日记与物品
        </h2>
        <div class="row wrap">
          <UiButton class="link" @click="queue({})"><History />任务</UiButton>
          <UiButton
            class="secondary"
            @click="queue({ kind: 'diary', week: false })"
          >
            <Sparkles />生成日记
          </UiButton>
          <UiButton
            class="secondary"
            :aria-pressed="batch.selecting"
            @click="batch.startOrStop"
          >
            <ListChecks />{{ batch.selecting ? "退出批量" : "批量管理" }}
          </UiButton>
          <UiButton class="primary" @click="edit('note')"
            ><Plus />新建记录</UiButton
          >
        </div>
      </div>
      <div class="browse-notes">
        <Filter placeholder="搜索标题" v-model="list.search" />
        <div
          v-if="!state.narrow"
          v-rail
          class="segmented notebook-tabs"
          role="group"
          aria-label="记录类型"
        >
          <UiButton
            v-for="(label, id) in noteOptions"
            :key="id"
            :class="{ active: kind === id }"
            :aria-pressed="kind === id"
            @click="kind = String(id)"
            >{{ label }}</UiButton
          >
        </div>
        <SearchSelect
          v-else
          v-model="kind"
          label="记录类型"
          :options="{ '': '所有类型', ...noteKinds }"
        />
      </div>
    </section>
    <BatchRemove :batch="batch" noun="生活记录" />
    <ul v-if="list.rows.length" class="note-grid">
      <li
        v-for="n in list.rows"
        :key="n.id"
        :class="[
          'card',
          'note-entry',
          n.kind,
          { picked: batch.selecting && batch.checked(n) },
        ]"
      >
        <UiInput
          v-if="batch.selecting"
          type="checkbox"
          :checked="batch.checked(n)"
          :aria-label="'选择 ' + n.title"
          :disabled="batch.disabled(n)"
          @change="batch.toggle(n)"
        />
        <UiButton
          class="grow note"
          :disabled="batch.selecting && batch.disabled(n)"
          :aria-pressed="batch.selecting ? batch.checked(n) : undefined"
          @click="batch.selecting ? batch.toggle(n) : edit('note', n)"
        >
          <span class="row between note-head">
            <span class="badge"
              ><component :is="noteArt[n.kind] || BookOpen" />{{
                noteKinds[n.kind] || n.kind
              }}</span
            >
            <span class="row compact">
              <small
                v-if="n.expires && n.expires < state.clock"
                class="warm-text"
                >已过期</small
              >
              <time>{{ when(n.at) }}</time>
              <ChevronRight />
            </span>
          </span>
          <strong>{{ n.title }}</strong>
          <span class="clamp body-copy">{{ n.body }}</span>
        </UiButton>
      </li>
    </ul>
    <More
      :list="list"
      empty="暂无生活记录"
      description="可以记录日记、物品、纪念日或习惯。"
    />
  </div>
  <div v-else class="stack life-page">
    <section class="card week-card">
      <div class="toolbar date-bar">
        <div class="row date-step">
          <div class="row">
            <UiButton
              class="icon"
              @click="date = shift(date, -7)"
              aria-label="上一周"
            >
              <ChevronLeft />
            </UiButton>
            <UiDate
              class="datepick"
              type="date"
              :value="date"
              aria-label="选择日期"
              @change="
                date = ($event.target as HTMLInputElement).value || day()
              "
            />
            <UiButton
              class="icon"
              @click="date = shift(date, 7)"
              aria-label="下一周"
            >
              <ChevronRight />
            </UiButton>
          </div>
          <UiButton class="soft back-now" @click="date = day()">今天</UiButton>
        </div>
        <div class="row calendar-actions">
          <UiButton class="link" @click="queue({})"><History />任务</UiButton>
          <UiButton class="primary" @click="edit('event')"
            ><Plus />新建日程</UiButton
          >
        </div>
      </div>
      <div v-rail class="week" role="group" aria-label="本周日期">
        <UiButton
          v-for="d in days"
          :key="d"
          :class="{ active: d === date, today: d === day(), drop: drop === d }"
          :aria-pressed="d === date"
          :aria-current="d === day() ? 'date' : undefined"
          :aria-label="'周' + label(d) + ' ' + Number(d.slice(8)) + ' 日'"
          :title="
            countFor(d) === undefined ? d : d + ' · ' + countFor(d) + ' 项日程'
          "
          :aria-description="
            d +
            (countFor(d) === undefined ? '' : ' · ' + countFor(d) + ' 项日程')
          "
          @click="date = d"
          @dragover.prevent="drop = d"
          @dragleave="drop = ''"
          @drop.prevent="move(d)"
        >
          <span>周{{ label(d) }}</span
          ><b>{{ Number(d.slice(8)) }}</b
          ><span class="events" aria-hidden="true"
            ><i v-for="i of Math.min(3, countFor(d) || 0)" :key="i"
          /></span>
        </UiButton>
      </div>
    </section>
    <div class="duo day-view">
      <section class="card day-planner stack">
        <div class="planner-title">
          <span class="mini-icon brand"><CalendarCheck2 /></span>
          <div class="grow">
            <h2>
              {{
                date === day()
                  ? "今日日程"
                  : Number(date.slice(5, 7)) +
                    " 月 " +
                    Number(date.slice(8)) +
                    " 日"
              }}
            </h2>
            <small v-if="scheduled">{{
              cursor
                ? "已加载 " + items.length + " 项"
                : "已完成 " + completed + " / " + scheduled + " 项"
            }}</small>
          </div>
          <small class="row compact time-zone"
            ><Clock3 />{{ zoneName()
            }}<HelpTip
              label="调整日程"
              text="选择活动可修改时间，也可以把未锁定的未来活动拖到上方日期改期。"
          /></small>
        </div>
        <div class="row between wrap plan-options">
          <UiButton
            class="link"
            @click="go('persona', { focus: 'plan-settings' })"
            ><Settings2 />生成设置</UiButton
          >
          <div class="row wrap plan-actions">
            <UiButton
              class="secondary"
              @click="queue({ kind: 'plan', date: stamp(date) })"
              :disabled="date < day()"
            >
              <Sparkles />生成日程
            </UiButton>
            <UiButton
              class="secondary"
              @click="
                queue({ kind: 'plan', date: stamp(date), regenerate: true })
              "
              :disabled="date < day()"
            >
              <RotateCcw />重新生成
            </UiButton>
            <HelpTip
              label="日程生成规则"
              text="每天零点按角色作息和生成倾向规划，错过时只补当天剩余的清醒时段。重新生成只替换未开始、未经手动编辑且未锁定的自动活动。保留有效待发安排关联的活动及其前置步骤，也保留已批准或定时发布的动态草稿所引用的活动。"
            />
          </div>
        </div>
        <Feedback
          v-if="!items.length"
          :loading="loading"
          :error="error"
          empty="当天暂无日程"
          @retry="reload"
        />
        <ActivityTimeline
          v-else
          :items="items"
          :movable="movable"
          @select="edit('event', $event)"
          @drag="moving"
          @end="
            drag = undefined;
            drop = '';
          "
        />
        <UiButton
          class="soft"
          v-if="cursor"
          @click="more"
          :disabled="!!state.busy"
        >
          更多日程
        </UiButton>
        <footer class="row between wrap">
          <UiButton class="link" @click="go('persona', { focus: 'anchors' })"
            ><CalendarDays />固定事项</UiButton
          >
          <UiButton class="link" @click="go('journal')"
            >日记与物品<ChevronRight
          /></UiButton>
        </footer>
      </section>
      <aside class="stack projects" aria-label="兴趣项目">
        <section class="card stack">
          <div class="row between">
            <h2 class="row">
              <span class="mini-icon good"><Leaf /></span>兴趣项目
            </h2>
            <UiButton class="link" @click="edit('project')"
              ><Plus />新项目</UiButton
            >
          </div>
          <Filter placeholder="查找项目" v-model="list.search" />
          <ul class="project-grid" v-if="list.rows.length">
            <li v-for="r in list.rows" :key="r.id">
              <UiButton
                class="stack tight full project"
                @click="edit('project', r)"
              >
                <span class="row between full">
                  <strong>{{ r.title }}</strong>
                  <span :class="['badge', tint(r.state)]">{{
                    status[r.state]
                  }}</span>
                </span>
                <span class="clamp goal">{{ r.goal }}</span>
                <span class="row full">
                  <span class="progress-line grow"
                    ><span :style="{ width: r.progress + '%' }"
                  /></span>
                  <small>{{ r.progress }}%</small>
                </span>
                <span v-if="r.next" class="project-next"
                  ><ArrowRight /><span class="clamp"
                    >下一步 · {{ r.next }}</span
                  ></span
                >
              </UiButton>
            </li>
          </ul>
          <More
            :list="list"
            empty="还没有兴趣项目"
            description="可记录目标、进度和下一步安排。"
          />
        </section>
        <UiButton
          class="card row plan-rules"
          @click="go('persona', { focus: 'hours' })"
        >
          <span class="mini-icon"><SlidersHorizontal /></span>
          <span class="grow"
            ><strong>作息与自动规划</strong
            ><small>调整角色作息和每天的安排方式</small></span
          >
          <ChevronRight />
        </UiButton>
      </aside>
    </div>
  </div>
  <LifeEditor
    v-if="editor"
    :key="editor.type"
    :entry="editor"
    @close="editor = undefined"
    @saved="saved"
    @next="(p) => edit('event', undefined, p)"
    @task="queue"
  />
  <WorkQueue v-if="tasks" :task="tasks" @close="tasks = undefined" />
</template>
<style scoped>
.life-page {
  container: planner / inline-size;
  gap: var(--gap);
}
.life-page .mini-icon {
  border-radius: 14px;
  width: 39px;
  height: 39px;
}
.life-page .mini-icon .lucide {
  width: 20px;
  height: 20px;
}
.week-card {
  padding: 19px var(--pad) 20px;
  background: linear-gradient(
    115deg,
    var(--surface),
    color-mix(in srgb, var(--tint) 35%, var(--surface)),
    color-mix(in srgb, var(--cream) 30%, var(--surface))
  );
}
.date-step {
  gap: 11px;
}
.date-step .row {
  gap: 6px;
}
.date-step .icon {
  width: 34px;
  height: 34px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 50%;
}
.date-step .icon:hover,
.back-now:hover {
  border-color: var(--berry);
  color: var(--brand);
}
.date-step .ui-date {
  width: 154px;
}
.date-step :deep(.ui-date input) {
  font-weight: 600;
  background: var(--surface);
}
.date-step .back-now {
  flex: none;
  white-space: nowrap;
  border: 1px solid var(--line);
  border-radius: 999px;
  min-height: 34px;
  padding: 5px 13px;
}
.week {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 8px;
  margin-top: 17px;
  --paint: var(--berry);
  --rail-shadow: 0 4px 10px #db477322;
}
.week[data-marked]::before {
  border-radius: 17px;
}
.week button {
  display: flex;
  flex-direction: column;
  gap: 3px;
  align-items: center;
  justify-content: center;
  padding: 10px 0 9px;
  min-height: 77px;
  background: color-mix(in srgb, var(--surface) 69%, transparent);
  box-shadow: inset 0 0 0 1px var(--line);
  border-radius: 17px;
  font-size: 13px;
  color: var(--muted);
  outline-offset: -3px;
}
.week b {
  font-size: 20px;
  line-height: 1.24;
  font-weight: 670;
  color: var(--ink);
}
.week .today:not(.active) {
  background: var(--tint);
}
.week .today b {
  color: var(--brand);
}
.week button.active {
  box-shadow: none;
  background: var(--solid);
}
.week .active,
.week .active b {
  color: var(--on-solid);
}
.week[data-marked] button.active {
  background: transparent;
  color: var(--on-solid);
}
.week button.drop,
.week button:hover {
  box-shadow: inset 0 0 0 1.5px var(--focus);
}
.week .events {
  display: flex;
  gap: 4px;
  height: 5px;
  margin-top: 3px;
}
.events i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--berry);
}
.events i:nth-child(2) {
  background: var(--lilac);
}
.events i:nth-child(3) {
  background: var(--ok);
}
.active .events i {
  background: var(--on-solid);
  opacity: 0.7;
}
.planner-title {
  display: flex;
  align-items: center;
  gap: 11px;
}
.planner-title h2 {
  font-size: 18px;
}
.time-zone {
  font-size: 12px;
}
.time-zone > svg {
  width: 15px;
  height: 15px;
}
.day-planner footer {
  border-top: 1px solid var(--line);
  padding-top: 13px;
}
.plan-options {
  padding: 11px 14px;
  border-radius: 16px;
  background: var(--subtle);
  gap: 6px;
}
.plan-actions {
  gap: 8px;
}
.plan-actions button.secondary {
  min-height: 34px;
  background: var(--surface);
  font-size: 13px;
  padding: 6px 11px;
  white-space: nowrap;
}
.plan-actions button.secondary .lucide {
  width: 16px;
  height: 16px;
}
.plan-actions button.secondary:hover {
  border-color: var(--berry);
}
.day-planner :deep(.timeline.calendar) {
  margin: 0 -10px;
}
.project-grid,
.note-grid {
  display: grid;
  list-style: none;
  margin: 0;
  padding: 0;
  gap: 12px;
}
.project-grid li {
  min-width: 0;
}
.projects .filter {
  width: 100%;
  flex: none;
}
.project {
  align-items: flex-start;
  padding: 16px;
  background: color-mix(in srgb, var(--mint) 55%, var(--surface));
  border-radius: 16px;
  text-align: left;
}
.project-grid li:nth-child(3n + 2) .project {
  background: color-mix(in srgb, var(--lilac-bg) 56%, var(--surface));
}
.project-grid li:nth-child(3n) .project {
  background: color-mix(in srgb, var(--cream) 62%, var(--surface));
}
.project strong,
.plan-rules strong {
  font-size: 15px;
  font-weight: 660;
}
.project .goal,
.project-next {
  font-weight: 460;
  font-size: 13px;
  color: var(--ink);
}
.project:hover,
.plan-rules:hover {
  box-shadow: inset 0 0 0 1px var(--berry);
}
.project .progress-line {
  display: flex;
  height: 7px;
  background: var(--surface);
  border-radius: 99px;
  overflow: hidden;
}
.progress-line span {
  background: var(--ok);
  border-radius: inherit;
  transition: width 0.32s var(--ease-smooth);
}
.project small {
  color: var(--ok);
  font-weight: 640;
}
.project-next {
  display: flex;
  gap: 5px;
  align-items: flex-start;
}
.project-next .lucide {
  width: 14px;
  height: 14px;
  margin-top: 3px;
}
.plan-rules {
  text-align: left;
  padding: 18px var(--pad);
  gap: 13px;
}
.plan-rules .mini-icon {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.plan-rules small {
  display: block;
  margin-top: 3px;
}
.plan-rules > svg {
  color: var(--muted);
}
.journal-nav {
  display: grid;
  gap: 18px;
}
.browse-notes {
  display: flex;
  align-items: center;
  gap: 13px;
  flex-wrap: wrap;
}
.browse-notes .filter {
  min-width: min(180px, 100%);
  flex: 1 1 auto;
}
.notebook-tabs {
  flex-wrap: wrap;
}
.notebook-tabs button {
  min-height: 33px;
  font-size: 13px;
  padding: 6px 13px;
  border-radius: 999px;
}
.note-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.note-entry {
  --paper: var(--tint);
  --pen: var(--brand);
  display: flex;
  align-items: center;
  position: relative;
  padding: 0;
  min-width: 0;
  background: linear-gradient(
    142deg,
    color-mix(in srgb, var(--paper) 43%, var(--surface)),
    var(--surface) 65%
  );
  transition:
    border-color 0.23s,
    box-shadow 0.23s;
}
.note-entry:is(.item, .outfit) {
  --paper: var(--sky-bg);
  --pen: var(--sky);
}
.note-entry:is(.habit, .ritual) {
  --paper: var(--mint);
  --pen: var(--ok);
}
.note-entry:is(.topic, .mood) {
  --paper: var(--lilac-bg);
  --pen: var(--lilac);
}
.note-entry:is(.idea, .anniversary) {
  --paper: var(--cream);
  --pen: var(--orange);
}
.note-entry:is(.picked, :focus-within, :hover) {
  border-color: var(--berry);
  box-shadow: var(--ui-pop);
}
.note-entry.picked {
  background: var(--tint);
}
.note-entry > input {
  margin-left: 17px;
}
.note {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  justify-content: flex-start;
  width: 100%;
  height: 100%;
  gap: 10px;
  border-radius: var(--rad);
  padding: 19px 22px;
  outline-offset: -3px;
}
.note .note-head {
  width: 100%;
  flex-wrap: wrap;
  gap: 5px;
}
.note .badge {
  background: var(--paper);
  color: var(--pen);
  gap: 6px;
  padding: 5px 10px;
}
.note .lucide {
  color: inherit;
  width: 15px;
  height: 15px;
}
.note .compact {
  color: var(--muted);
  font-size: 12px;
  font-weight: 500;
}
.note strong {
  font-size: 16px;
  font-weight: 640;
  line-height: 1.5;
}
.note .body-copy {
  --lines: 2;
  font-size: 14px;
  font-weight: 420;
  color: var(--muted);
  line-height: 1.72;
}
.note:hover strong {
  color: var(--brand);
}
@container planner (width < 850px) {
  .day-view {
    grid-template-columns: minmax(0, 1fr);
  }
  .project-grid {
    grid-template-columns: repeat(auto-fit, minmax(min(275px, 100%), 1fr));
  }
  .notebook-tabs {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    border-radius: 18px;
  }
  .notebook-tabs button {
    padding-inline: 3px;
  }
}
@container planner (width < 640px) {
  .week-card {
    padding: 13px;
  }
  .week {
    gap: 4px;
    margin-top: 11px;
  }
  .week button {
    min-height: 64px;
    gap: 3px;
    padding: 7px 0;
    font-size: 11px;
    border-radius: 13px;
  }
  .week[data-marked]::before {
    border-radius: 13px;
  }
  .week b {
    font-size: 17px;
  }
  .week .events {
    gap: 3px;
    height: 4px;
  }
  .events i {
    width: 4px;
    height: 4px;
  }
  .date-bar {
    gap: 9px;
  }
  .calendar-actions {
    flex: 1;
    justify-content: flex-end;
    min-width: 153px;
  }
  .date-step {
    flex: 1;
    justify-content: space-between;
    min-width: min(100%, 280px);
  }
  .date-step > .row {
    min-width: 0;
  }
  .date-step .ui-date {
    width: 139px;
    flex: 1 1 139px;
  }
  .date-step .icon {
    height: 33px;
    width: 33px;
  }
  .date-step .back-now {
    font-size: 13px;
    padding-inline: 10px;
  }
  .day-planner {
    gap: 14px;
  }
  .day-planner :deep(.timeline.calendar) {
    margin-inline: -8px;
  }
  .plan-options {
    padding: 10px 8px;
    gap: 4px;
  }
  .plan-actions {
    gap: 4px;
    justify-content: flex-end;
    flex-grow: 1;
  }
  .plan-actions button.secondary {
    min-height: 33px;
    font-size: 12px;
    padding-inline: 7px;
    gap: 4px;
  }
  .plan-options .link {
    font-size: 12px;
  }
  .planner-title .mini-icon {
    height: 34px;
    width: 34px;
    border-radius: 12px;
  }
  .planner-title h2 {
    font-size: 16px;
  }
  .note-grid {
    grid-template-columns: 1fr;
    gap: 11px;
  }
  .note {
    padding: 15px 16px;
    gap: 7px;
  }
  .journal-nav {
    gap: 12px;
  }
  .journal-nav .row.wrap {
    gap: 8px;
    justify-content: flex-end;
  }
  .journal-nav .row.wrap button {
    font-size: 13px;
    min-height: 36px;
    padding-inline: 8px;
    gap: 5px;
  }
  .browse-notes .search-select {
    width: 112px;
    flex: none;
  }
  .browse-notes .filter {
    min-width: 120px;
    flex: 1 1 120px;
  }
}
@container planner (width < 405px) {
  .plan-options .lucide {
    display: none;
  }
  .date-step,
  .date-step .row {
    gap: 4px;
  }
  .journal-nav .row.wrap {
    display: grid;
    grid-template-columns: 1fr 1fr;
    width: 100%;
  }
  .journal-nav .row.wrap button {
    width: 100%;
  }
}
@container planner (width < 314px) {
  .date-step .ui-date {
    width: 123px;
  }
  .date-step .icon {
    width: 28px;
    height: 28px;
  }
  .planner-title .time-zone {
    max-width: 44%;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
}
</style>
