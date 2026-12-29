<script setup lang="ts">
import { computed, ref, shallowRef, watch, onBeforeUnmount } from "vue";
import {
  Clock3,
  Languages,
  MessageCircle,
  PencilLine,
  Plus,
  Quote,
  ListRestart,
  ShieldCheck,
} from "@lucide/vue";
import {
  action,
  api,
  go,
  pick,
  state,
  useList,
  when,
  type Row,
} from "../state";
import { status } from "../labels";
import ReviewButtons from "../components/ReviewButtons.vue";
import LearningPreferences from "../components/LearningPreferences.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import Filter from "../components/Filter.vue";
import HelpTip from "../components/HelpTip.vue";
import More from "../components/More.vue";
import SearchSelect from "../components/SearchSelect.vue";
import PhraseEditor from "../components/PhraseEditor.vue";

const categories = { "": "全部", expression: "表达", jargon: "黑话" };
const labels: Record<string, string> = {
  "": "全部状态",
  pending: "待审核",
  active: "已通过",
  use: status.use,
  understand: status.understand,
  disabled: "已禁用",
  expired: "已过期",
  frozen: "已冻结",
};
const kind = ref<string>(
  Object.hasOwn(categories, state.args.kind) ? state.args.kind : "",
);
const filter = ref<string>(
  Object.hasOwn(labels, state.args.status) ? state.args.status : "",
);
if ((kind.value || filter.value) && !state.args.focus && !state.args.id)
  state.args.focus = "learning-list";
const audience = ref("");
const scope = ref<Row>({});
const list = useList("phrases", () => ({
  kind: kind.value,
  status: filter.value,
  group: audience.value,
}));
const summary = computed(() =>
  list.summary.expression == null ? undefined : list.summary,
);
const options = computed(() =>
  Object.entries(labels).map(([value, title]) => ({
    value,
    title:
      summary.value?.[value] == null
        ? title
        : title + " · " + summary.value[value],
  })),
);
const colors: Record<string, string> = {
  pending: "warm",
  use: "good",
  understand: "brand",
};
const expired = (item: Row) => !!item.expires && item.expires <= state.clock;
const pending = (item: Row) => item.state === "pending" && !expired(item);
const available = computed(() => list.rows.filter(pending));
const selection = ref(new Set<string>());
const selected = computed(() =>
  available.value.filter((r: Row) => selection.value.has(r.id)),
);
const all = computed(
  () =>
    !!available.value.length &&
    selected.value.length === available.value.length,
);
const jargonOnly = computed(
  () =>
    selected.value.length > 0 &&
    selected.value.every((r: Row) => r.kind === "jargon"),
);
const limited = computed(
  () => !!(kind.value || filter.value || audience.value || list.search),
);
const editor = shallowRef<Row>();
let target = String(state.args.id || "");
function edit(item?: Row) {
  target = "";
  editor.value = {
    item,
    seed: {
      kind: kind.value || "expression",
      audience: audience.value,
      scope_name: scope.value.label,
      scope_contact: scope.value.id,
    },
  };
}
function reset() {
  scope.value = {};
  audience.value = kind.value = filter.value = list.search = "";
}
function refresh() {
  editor.value = undefined;
  selection.value.clear();
  list.load();
}
watch([kind, audience, filter, () => list.search, () => state.version], () => {
  target = "";
  selection.value.clear();
});
function selectAll() {
  selection.value = new Set(
    all.value ? [] : available.value.map((r: Row) => r.id),
  );
}
type Review = "accept" | "reject" | "understand";
async function review(rows: Row[], decision: Review) {
  if (!rows.length || rows.some((r) => !pending(r)) || state.busy) return;
  const items = rows.map((r) => pick(r, ["id", "revision"]));
  const message = {
    accept: "已接受",
    reject: "已拒绝并禁用",
    understand: "已设为仅理解",
  };
  await action(
    async () => {
      let completed = 0;
      try {
        while (completed < items.length) {
          const batch = items.slice(completed, completed + 100);
          await api("phrase_review", { items: batch, action: decision });
          completed += batch.length;
        }
      } catch (error) {
        if (!completed) throw error;
        throw new Error("已处理 " + completed + " 条，其余词条请刷新后重试。");
      } finally {
        refresh();
      }
    },
    message[decision] + " · " + items.length + " 条",
  );
}
function showPermissions() {
  go("people", {
    id: scope.value.id,
    tab: "access",
    focus: "permission-learn",
  });
}
onBeforeUnmount(() => {
  target = "";
});
watch(
  () => list.loading,
  async (loading) => {
    if (loading || !target || list.error) return;
    const id = target;
    const row = list.rows.find((item: Row) => item.id === id);
    if (row) {
      edit(row);
      return;
    }
    await action(async () => {
      const { items } = await api("phrases", { id, limit: 1 }, true);
      if (target !== id || editor.value) return;
      target = "";
      if (!items.length) throw new Error("这条记录已删除，或当前会话不可用。");
      edit(items[0]);
    });
  },
);
</script>

<template>
  <div class="stack learn">
    <LearningPreferences :pending="summary?.pending" @saved="refresh" />
    <header id="learning-list" tabindex="-1" class="journal-head">
      <div v-rail class="segmented kinds" role="group" aria-label="词条分类">
        <UiButton
          type="button"
          v-for="(title, k) in categories"
          :key="k"
          :class="{ active: kind === k }"
          :aria-pressed="kind === k"
          @click="kind = k"
        >
          {{ title
          }}<small v-if="summary">{{
            k ? summary[k] : summary.expression + summary.jargon
          }}</small>
        </UiButton>
      </div>
      <div class="row actions">
        <UiButton type="button" class="secondary" @click="showPermissions">
          <ShieldCheck />会话权限
        </UiButton>
        <UiButton
          type="button"
          class="primary"
          :disabled="!!state.busy"
          @click="edit()"
        >
          <Plus />新增词条
        </UiButton>
      </div>
    </header>
    <section class="card journal">
      <div class="queries">
        <Filter v-model="list.search" placeholder="搜索词条、释义或例句" />
        <AudiencePicker
          v-model="audience"
          nullable
          kind="target"
          field="audience"
          placeholder="所有会话"
          @change="scope = $event"
        />
        <SearchSelect v-model="filter" label="审核状态" :options="options" />
        <UiButton
          v-if="limited"
          type="button"
          class="link clear"
          title="清除筛选"
          aria-label="清除筛选"
          @click="reset"
        >
          <ListRestart aria-hidden="true" /><span>清除筛选</span>
        </UiButton>
      </div>
    </section>
    <div class="review-bar" :class="{ selected: selected.length }">
      <div class="facts" v-if="summary && !selected.length">
        <UiButton
          type="button"
          :aria-pressed="filter === 'pending'"
          @click="filter = filter === 'pending' ? '' : 'pending'"
        >
          <Clock3 />待审核 <b>{{ summary.pending }}</b>
        </UiButton>
        <span v-if="summary.last_seen"
          >最近学习 {{ when(summary.last_seen) }}</span
        >
        <span
          >累计参考 {{ summary.hits }} 次<HelpTip
            label="参考次数"
            text="按词条被选入对话参考的次数累计。实际回复是否采用，取决于当轮语境。"
        /></span>
      </div>
      <div v-if="available.length" class="row choose">
        <label class="check">
          <UiInput
            type="checkbox"
            :checked="all"
            :indeterminate="!!selected.length && !all"
            :disabled="!!state.busy"
            @change="selectAll"
          />
          {{
            selected.length ? "已选 " + selected.length + " 条" : "全选待审核项"
          }} </label
        ><HelpTip
          v-if="!selected.length"
          label="审核操作"
          text="接受后允许在原会话中使用，置信度至少为 80%。拒绝会禁用词条。模型参考和实际使用仍需会话授权。"
        />
      </div>
      <div v-if="selected.length" class="row wrap">
        <small v-if="selected.length > 100">每批 100 条，分批处理</small>
        <ReviewButtons
          :jargon="jargonOnly"
          :disabled="!!state.busy"
          @review="review(selected, $event)"
        />
      </div>
    </div>
    <ul class="entries" v-if="list.rows.length">
      <li
        v-for="r in list.rows"
        :key="r.id"
        class="card term-card"
        :class="{ marked: selection.has(r.id) }"
      >
        <header>
          <span :class="['glyph', r.kind]">
            <Languages v-if="r.kind === 'jargon'" /><Quote v-else />
            {{ r.kind === "jargon" ? "黑话" : "表达" }}
          </span>
          <span
            :class="[
              'badge',
              expired(r) ? 'quiet' : colors[r.state] || 'quiet',
            ]"
            >{{ expired(r) ? "已过期" : labels[r.state] }}</span
          >
          <span class="audience truncate" :title="r.scope_name"
            ><MessageCircle />{{ r.scope_name }}</span
          >
          <UiInput
            v-if="pending(r)"
            type="checkbox"
            v-model="selection"
            :value="r.id"
            :aria-label="'选择' + r.term"
            :disabled="!!state.busy"
          />
        </header>
        <UiButton
          type="button"
          class="entry"
          :disabled="!!state.busy"
          @click="edit(r)"
          :title="'编辑' + r.term"
        >
          <strong>{{ r.term }}</strong>
          <span class="gloss">{{ r.meaning }}</span>
          <span v-if="r.example" class="example"
            ><Quote aria-hidden="true" />{{ r.example }}</span
          >
          <span v-if="r.triggers?.length" class="contexts">
            <span v-for="word in r.triggers.slice(0, 4)" :key="word">{{
              word
            }}</span>
            <small v-if="r.triggers.length > 4"
              >+{{ r.triggers.length - 4 }}</small
            >
          </span>
        </UiButton>
        <div class="meta">
          <span v-if="r.review === 'model'">模型审核</span>
          <span v-else-if="r.review === 'human'">人工审核</span>
          <span>{{
            r.sources
              ? r.sources + " 条证据"
              : r.review === "manual"
                ? "手动添加"
                : "暂无证据"
          }}</span>
          <span v-if="r.speakers">{{ r.speakers }} 人</span>
          <span>参考 {{ r.hits }} 次</span>
          <span v-if="r.expires && !expired(r)"
            >{{ when(r.expires) }} 到期</span
          >
        </div>
        <footer>
          <div class="confidence">
            <span
              >置信度 <b>{{ Math.round(r.confidence * 100) }}%</b></span
            >
            <span class="confidence-track" aria-hidden="true"
              ><span :style="{ width: r.confidence * 100 + '%' }"
            /></span>
          </div>
          <div class="row-buttons">
            <UiButton
              type="button"
              class="edit"
              :title="'编辑' + r.term"
              :aria-label="'编辑' + r.term"
              @click="edit(r)"
              :disabled="!!state.busy"
            >
              <PencilLine /><span v-if="!pending(r)">编辑</span>
            </UiButton>
            <ReviewButtons
              v-if="pending(r)"
              :jargon="r.kind === 'jargon'"
              :disabled="!!state.busy"
              @review="review([r], $event)"
            />
          </div>
        </footer>
      </li>
    </ul>
    <More
      :list="list"
      :empty="limited ? '没有符合筛选条件的词条' : '暂无学习记录'"
    >
      <UiButton v-if="limited" class="secondary" @click="reset">
        显示全部词条
      </UiButton>
      <UiButton
        v-else-if="summary && !summary.enabled"
        class="secondary"
        @click="showPermissions"
      >
        <ShieldCheck />会话权限
      </UiButton>
    </More>
    <PhraseEditor
      v-if="editor"
      :key="
        editor.item
          ? 'edit/' + editor.item.id
          : 'new/' + (editor.seed.source || '')
      "
      :item="editor.item"
      :seed="editor.seed"
      @close="editor = undefined"
      @saved="refresh"
      @sense="editor = { seed: $event }"
    />
  </div>
</template>

<style scoped>
.learn:has(.save-dock.dirty) {
  padding-bottom: 84px;
}
.learn {
  container: learn / inline-size;
  gap: 16px;
  font-variant-numeric: tabular-nums;
}
.journal-head,
.actions,
.facts,
.review-bar,
.row-buttons,
.term-card header,
.term-card footer,
.glyph,
.audience,
.meta,
.contexts,
.confidence > span:first-child {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}
.journal-head,
.review-bar,
.term-card footer,
.confidence > span:first-child {
  justify-content: space-between;
}
.journal-head,
.review-bar,
.facts,
.actions,
.term-card footer,
.contexts,
.meta {
  flex-wrap: wrap;
}
.kinds {
  outline: 1px solid var(--line);
  outline-offset: -1px;
  background: var(--surface);
  border-radius: 999px;
}
.kinds button {
  min-width: 95px;
  min-height: 38px;
  gap: 10px;
  font-size: 14px;
  font-weight: 550;
}
.kinds small {
  font-size: 12px;
  color: inherit;
}
.journal {
  display: grid;
  gap: 14px;
  padding: 18px 23px;
}
.queries {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr) minmax(0, 0.85fr) auto;
  gap: 12px;
  align-items: center;
}
.queries:not(:has(.clear)) {
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr) minmax(0, 0.85fr);
}
.queries .clear {
  font-size: 13px;
}
.queries > * {
  min-width: 0;
}
.queries :deep(.selectlike),
.queries :deep(.filter) {
  background: var(--subtle);
  border: 1px solid var(--line);
  border-radius: 13px;
  min-height: 42px;
}
.queries :deep(.filter:focus-within) {
  border-color: var(--berry);
}
.queries :deep(.filter input:focus) {
  box-shadow: none;
}
.review-bar {
  padding: 0 5px;
  min-height: 35px;
}
.review-bar.selected {
  position: sticky;
  top: calc(var(--mast-height, 74px) + 9px);
  z-index: 8;
  box-shadow: var(--shadow);
  padding: 10px 14px;
  border: 1px solid var(--berry);
  background: var(--surface);
  border-radius: 18px;
}
.facts {
  gap: 5px 16px;
  font-size: 13px;
  color: var(--muted);
}
.facts > span {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}
.facts button {
  min-height: 32px;
  padding: 6px 12px;
  border-radius: 999px;
  background: var(--peach);
  color: var(--orange);
  font-size: 13px;
  gap: 6px;
}
.facts button[aria-pressed="true"] {
  box-shadow: inset 0 0 0 1px currentColor;
}
.facts button svg,
.term-card header svg,
.row-buttons svg {
  width: 16px;
  height: 16px;
}
.choose {
  gap: 5px;
}
.choose label {
  font-size: 13px;
  font-weight: 500;
  color: var(--muted);
}
.entries {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
  padding: 0;
  margin: 0;
  list-style: none;
}
.term-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 20px 22px;
  min-width: 0;
  transition:
    border-color 0.2s,
    box-shadow 0.23s;
  scroll-margin-block: calc(var(--mast-height, 74px) + 95px) 115px;
}
.term-card.marked,
.term-card:focus-within {
  border-color: var(--berry);
}
.term-card.marked {
  box-shadow: inset 0 0 0 2px var(--soft);
}
.term-card header {
  gap: 8px;
}
.glyph,
.term-card .badge {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  gap: 6px;
  padding: 5px 10px;
  min-height: 27px;
  line-height: 1.45;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  flex: none;
}
.glyph.expression {
  background: var(--soft);
  color: var(--brand);
}
.glyph.jargon {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.audience {
  margin-left: auto;
  color: var(--muted);
  gap: 5px;
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.audience svg {
  flex: none;
}
.term-card input {
  margin-left: 3px;
}
.entry {
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: flex-start;
  gap: 7px;
  white-space: normal;
  color: var(--ink);
  text-align: left;
  line-height: 1.6;
  padding: 0;
  border-radius: 12px;
}
.entry strong {
  font-size: 18px;
  line-height: 1.48;
  font-weight: 670;
}
.entry strong,
.gloss,
.example {
  overflow-wrap: anywhere;
  max-width: 100%;
}
.gloss,
.example {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 14px;
  font-weight: 450;
}
.gloss {
  -webkit-line-clamp: 3;
}
.example {
  font-size: 13px;
  padding-left: 10px;
  border-left: 2px solid var(--berry);
  color: var(--muted);
  -webkit-line-clamp: 2;
}
.example svg {
  width: 13px;
  height: 13px;
  margin-right: 6px;
  vertical-align: middle;
}
.contexts {
  gap: 6px;
  margin-top: 3px;
}
.contexts > span {
  font-size: 12px;
  font-weight: 500;
  line-height: 1.45;
  padding: 4px 10px;
  color: var(--lilac);
  background: var(--lilac-bg);
  border-radius: 999px;
  overflow-wrap: anywhere;
}
.contexts small,
.meta {
  color: var(--muted);
  font-size: 12px;
  font-weight: 450;
}
.meta {
  margin-top: auto;
  line-height: 1.5;
  gap: 5px 12px;
}
.term-card footer {
  gap: 12px;
  border-top: 1px solid var(--line);
  padding-top: 13px;
}
.confidence {
  display: grid;
  gap: 6px;
  min-width: 92px;
  color: var(--muted);
  font-size: 12px;
}
.confidence b {
  color: var(--ink);
  font-weight: 650;
}
.confidence-track {
  height: 5px;
  border-radius: 999px;
  background: var(--line);
}
.confidence-track span {
  display: block;
  border-radius: inherit;
  height: 100%;
  background: var(--berry);
}
.row-buttons {
  flex-wrap: wrap;
  gap: 6px;
}
.row-buttons .edit {
  gap: 5px;
  min-height: 34px;
  min-width: 34px;
  padding: 7px 9px;
  border-radius: 12px;
  background: var(--subtle);
  color: var(--muted);
  font-size: 13px;
  font-weight: 550;
}
@media (hover: hover) {
  .term-card:hover {
    border-color: color-mix(in srgb, var(--berry) 60%, var(--line));
  }
  .entry:hover strong,
  .edit:hover {
    color: var(--brand);
  }
}
@container learn (max-width:900px) {
  .entries {
    gap: 14px;
  }
  .term-card {
    padding: 17px;
  }
  .term-card footer {
    align-items: stretch;
  }
  .confidence {
    display: flex;
    gap: 12px;
    align-items: center;
    flex: 1 0 100%;
  }
  .confidence-track {
    flex: 1;
  }
  .row-buttons {
    margin-left: auto;
  }
  .queries .clear span {
    display: none;
  }
}
@container learn (max-width:745px) {
  .entries {
    grid-template-columns: 1fr;
  }
  .journal {
    padding: 16px;
  }
  .term-card {
    gap: 12px;
  }
  .journal-head .kinds button {
    min-width: 80px;
  }
  .queries,
  .queries:not(:has(.clear)) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 9px;
  }
  .queries :deep(.filter) {
    grid-column: 1/-1;
  }
  .queries:has(.clear) {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 33px;
  }
  .queries:has(.clear) :deep(.filter) {
    grid-column: 1/3;
  }
  .queries .clear {
    grid-row: 1;
    grid-column: 3;
    min-height: 36px;
  }
  .queries:has(.clear) :deep(.search-select):last-of-type {
    grid-column: 2/-1;
  }
  .review-bar {
    padding-inline: 1px;
  }
  .facts {
    gap: 5px 11px;
  }
}
@container learn (max-width:540px) {
  .journal-head .kinds,
  .journal-head .actions {
    display: flex;
    width: 100%;
  }
  .journal-head .kinds button,
  .journal-head .actions button {
    flex: 1;
  }
  .journal-head .actions button {
    min-height: 40px;
    font-size: 14px;
  }
  .review-bar.selected {
    padding: 10px;
    gap: 8px;
  }
  .review-bar.selected .row.wrap {
    margin-left: auto;
  }
  .facts > span:nth-child(2) {
    order: 3;
  }
  .facts > span:last-child {
    order: 2;
  }
  .term-card .badge,
  .glyph {
    padding: 5px 8px;
  }
  .term-card header {
    gap: 6px;
  }
  .term-card .audience {
    font-size: 12px;
  }
  .row-buttons {
    width: 100%;
    justify-content: flex-end;
  }
  .row-buttons .edit {
    margin-right: auto;
  }
  .entry strong {
    font-size: 17px;
  }
  .journal {
    gap: 10px;
  }
}
</style>
