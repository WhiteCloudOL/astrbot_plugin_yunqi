<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import SearchSelect from "../components/SearchSelect.vue";
import { computed, ref, watch, defineAsyncComponent } from "vue";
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
  Pin,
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
const { data, loading, error, reload } = useLoad(
  async () => (journal ? {} : api("calendar", range(), true)),
  () => date.value,
);
const items = computed<Row[]>(() => [
  ...(data.value?.items || []),
  ...extras.value,
]);
const pending = ref<string>(state.args.id || "");
function edit(type: string, item?: Row, project?: string, moved?: number) {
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
  cursor.value = x?.next || "";
  if (x && pending.value && !journal) {
    const item = items.value.find((r) => r.id === pending.value);
    if (item) edit("event", item);
    pending.value = "";
  }
});
watch(
  () => list.rows,
  (r) => {
    if (!journal && state.args.project && r.length) {
      const x = r.find((v) => v.id === state.args.project);
      if (x) {
        edit("project", x);
        delete state.args.project;
      }
    }
    if (journal && pending.value && r.length) {
      const x = r.find((v) => v.id === pending.value);
      if (x) edit("note", x);
      pending.value = "";
    }
  },
);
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
  <section v-if="journal" class="card limited stack">
    <div class="toolbar">
      <h2>日记与物品</h2>
      <div class="row wrap">
        <button class="link" @click="queue({})"><History />任务</button>
        <button
          class="secondary"
          @click="queue({ kind: 'diary', week: false })"
        >
          <Sparkles />生成日记
        </button>
        <button
          class="secondary"
          :aria-pressed="batch.selecting"
          @click="batch.startOrStop"
        >
          <ListChecks />{{ batch.selecting ? "退出批量" : "批量管理" }}
        </button>
        <button class="primary" @click="edit('note')"><Plus />新建记录</button>
      </div>
    </div>
    <div class="row between">
      <Filter placeholder="搜索标题" v-model="list.search" /><label
        class="select-quiet"
        ><SearchSelect
          v-model="kind"
          label="记录类型"
          :options="{ '': '所有类型', ...noteKinds }"
      /></label>
    </div>
    <BatchRemove :batch="batch" noun="生活记录" />
    <ul class="collection">
      <li v-for="n in list.rows" :key="n.id" class="note-entry">
        <input
          v-if="batch.selecting"
          type="checkbox"
          :checked="batch.checked(n)"
          :aria-label="'选择 ' + n.title"
          :disabled="batch.disabled(n)"
          @change="batch.toggle(n)"
        />
        <button
          class="row grow note"
          :disabled="batch.selecting && batch.disabled(n)"
          :aria-pressed="batch.selecting ? batch.checked(n) : undefined"
          @click="batch.selecting ? batch.toggle(n) : edit('note', n)"
        >
          <span class="mini-icon brand"
            ><BookOpen v-if="n.kind === 'diary'" /><Pin v-else
          /></span>
          <span class="grow"
            ><strong>{{ n.title }}</strong>
            <p class="clamp">{{ n.body }}</p>
            <small
              >{{ when(n.at) }} · {{ noteKinds[n.kind] }}
              {{
                n.expires && n.expires < state.clock ? " · 已过期" : ""
              }}</small
            ></span
          ><ChevronRight />
        </button>
      </li>
    </ul>
    <More
      :list="list"
      empty="暂无生活记录"
      description="可以记录日记、物品、纪念日或习惯。"
    />
  </section>
  <div v-else class="duo">
    <section class="card stack">
      <div class="toolbar">
        <h2>日程</h2>
        <div class="row wrap">
          <button class="link" @click="queue({})"><History />任务</button>
          <button class="primary" @click="edit('event')">
            <Plus />新建日程
          </button>
        </div>
      </div>
      <div class="toolbar">
        <div class="row">
          <button
            class="icon"
            @click="date = shift(date, -7)"
            aria-label="上一周"
          >
            <ChevronLeft />
          </button>
          <input
            class="datepick"
            type="date"
            :value="date"
            aria-label="选择日期"
            @change="date = ($event.target as HTMLInputElement).value || day()"
          />
          <button
            class="icon"
            @click="date = shift(date, 7)"
            aria-label="下一周"
          >
            <ChevronRight />
          </button>
        </div>
        <button class="link" @click="date = day()">今天</button>
      </div>
      <div class="week">
        <button
          v-for="d in days"
          :key="d"
          :class="{ active: d === date, today: d === day(), drop: drop === d }"
          :aria-pressed="d === date"
          :aria-current="d === day() ? 'date' : undefined"
          :aria-label="d + ' 周' + label(d)"
          @click="date = d"
          @dragover.prevent="drop = d"
          @dragleave="drop = ''"
          @drop.prevent="move(d)"
        >
          <span>周{{ label(d) }}</span
          ><b>{{ Number(d.slice(8)) }}</b>
        </button>
      </div>
      <div class="row between wrap">
        <small>
          {{ zoneName()
          }}<HelpTip
            label="调整日程"
            text="选择活动可修改时间。使用鼠标时，也可以将活动拖到上方日期改期。"
          />
        </small>
        <div class="row wrap plan-actions">
          <button
            class="secondary"
            @click="queue({ kind: 'plan', date: stamp(date) })"
            :disabled="date < day()"
          >
            <Sparkles />生成日程
          </button>
          <button
            class="secondary"
            @click="
              queue({ kind: 'plan', date: stamp(date), regenerate: true })
            "
            :disabled="date < day()"
          >
            <RotateCcw />重新生成
          </button>
          <HelpTip
            label="日程生成规则"
            text="每天零点按角色作息和生成倾向安排全天日程，错过零点时覆盖当天剩余的清醒时段。重新生成会更新尚未开始、没有手动编辑或锁定的自动日程。"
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
      <button class="soft" v-if="cursor" @click="more" :disabled="!!state.busy">
        更多日程
      </button>
      <footer class="row between wrap">
        <div class="row wrap">
          <button
            class="link"
            @click="go('persona', { focus: 'plan-settings' })"
          >
            <Settings2 />生成设置
          </button>
          <button class="link" @click="go('persona', { focus: 'anchors' })">
            <CalendarDays />固定事项
          </button>
        </div>
        <button class="link" @click="go('journal')">
          日记与物品<ChevronRight />
        </button>
      </footer>
    </section>
    <aside class="card stack">
      <div class="row between">
        <h2>兴趣项目</h2>
        <button class="link" @click="edit('project')"><Plus />新项目</button>
      </div>
      <Filter placeholder="查找项目" v-model="list.search" />
      <ul class="collection">
        <li v-for="r in list.rows" :key="r.id">
          <button class="stack tight full project" @click="edit('project', r)">
            <div class="row between full">
              <h3>{{ r.title }}</h3>
              <span :class="['badge', tint(r.state)]">{{
                status[r.state]
              }}</span>
            </div>
            <p class="clamp">{{ r.goal }}</p>
            <div class="row full">
              <progress class="grow" :value="r.progress" max="100" /><small
                >{{ r.progress }}%</small
              >
            </div>
            <p v-if="r.next" class="clamp">下一步 · {{ r.next }}</p>
          </button>
        </li>
      </ul>
      <More
        :list="list"
        empty="还没有兴趣项目"
        description="可记录目标、进度和下一步安排。"
      />
    </aside>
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
.week {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
}
.week button {
  flex-direction: column;
  padding: 10px 0;
  border-radius: 13px;
  gap: 8px;
  font-size: 12px;
  color: var(--muted);
  outline-offset: 0;
}
.week b {
  font-size: 16px;
}
.week .today:not(.active) {
  background: var(--soft);
}
.week .today b {
  color: var(--accent);
}
.week .active,
.week .active b {
  background: var(--solid);
  color: var(--on-solid);
}
.week button.drop,
.week button:hover {
  outline: 2px solid var(--focus);
}
.plan-actions {
  gap: 8px;
}
.plan-actions button.secondary {
  min-height: 36px;
  padding: 7px 12px;
  white-space: nowrap;
}
.note,
.project {
  text-align: left;
  justify-content: flex-start;
}
.note-entry {
  display: flex;
  align-items: center;
  gap: 10px;
}
.note-entry .note {
  min-width: 0;
}
.note > svg {
  color: var(--muted);
  width: 15px;
}
input.datepick {
  padding: 5px;
  width: 145px;
  min-height: 34px;
}
.project {
  align-items: flex-start;
}
.project:hover h3,
.note:hover strong {
  color: var(--accent);
}
.project progress {
  accent-color: var(--solid);
  height: 7px;
}
@media (max-width: 460px) {
  .week {
    gap: 2px;
  }
}
</style>
