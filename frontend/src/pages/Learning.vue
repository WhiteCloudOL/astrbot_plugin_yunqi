<script setup lang="ts">
import { computed, ref, shallowRef, watch, onBeforeUnmount } from "vue";
import {
  Check,
  Clock3,
  Eye,
  Languages,
  MessageCircle,
  PencilLine,
  Plus,
  Quote,
  ListRestart,
  ShieldCheck,
  X,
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
function edit(item?: Row) {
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
let target = String(state.args.id || "");
let mounted = true;
onBeforeUnmount(() => {
  mounted = false;
});
watch(
  () => list.loading,
  async (loading) => {
    if (loading || !target || list.error) return;
    const id = target;
    target = "";
    const row = list.rows.find((item: Row) => item.id === id);
    if (row) {
      edit(row);
      return;
    }
    await action(async () => {
      const { items } = await api("phrases", { id, limit: 1 }, true);
      if (!mounted || editor.value) return;
      if (!items.length) throw new Error("这条记录已删除，或当前会话不可用。");
      edit(items[0]);
    });
  },
);
</script>
<template>
  <div class="stack learn">
    <LearningPreferences @saved="refresh" />
    <section class="card journal">
      <header class="journal-head">
        <div class="segmented kinds" role="group" aria-label="词条分类">
          <button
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
          </button>
        </div>
        <div class="row actions">
          <button type="button" class="secondary" @click="showPermissions">
            <ShieldCheck />会话权限
          </button>
          <button
            type="button"
            class="primary"
            :disabled="!!state.busy"
            @click="edit()"
          >
            <Plus />新增词条
          </button>
        </div>
      </header>
      <div v-if="summary" class="facts">
        <button
          type="button"
          :aria-pressed="filter === 'pending'"
          @click="filter = filter === 'pending' ? '' : 'pending'"
        >
          <Clock3 />待审核 <b>{{ summary.pending }}</b>
        </button>
        <span v-if="summary.last_seen"
          >最近学习 {{ when(summary.last_seen) }}</span
        >
        <span
          >累计参考 {{ summary.hits }} 次<HelpTip
            label="参考次数"
            text="按词条被选入对话参考的次数累计。实际回复是否采用，取决于当轮语境。"
        /></span>
      </div>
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
        <button
          v-if="limited"
          type="button"
          class="link clear"
          title="清除筛选"
          aria-label="清除筛选"
          @click="reset"
        >
          <ListRestart aria-hidden="true" /><span>清除筛选</span>
        </button>
      </div>
      <div
        v-if="available.length"
        class="review-bar"
        :class="{ selected: selected.length }"
      >
        <label class="check">
          <input
            type="checkbox"
            :checked="all"
            :indeterminate="!!selected.length && !all"
            :disabled="!!state.busy"
            @change="selectAll"
          />
          {{
            selected.length ? "已选 " + selected.length + " 条" : "全选待审核项"
          }}
        </label>
        <div class="row wrap" v-if="selected.length">
          <button
            type="button"
            class="reject"
            :disabled="!!state.busy"
            @click="review(selected, 'reject')"
          >
            <X />拒绝
          </button>
          <button
            type="button"
            class="read"
            v-if="jargonOnly"
            :disabled="!!state.busy"
            @click="review(selected, 'understand')"
          >
            <Eye />仅理解
          </button>
          <button
            type="button"
            class="accept"
            :disabled="!!state.busy"
            @click="review(selected, 'accept')"
          >
            <Check />接受
          </button>
        </div>
        <small v-if="selected.length > 100">每批 100 条，分批处理</small>
        <HelpTip
          v-if="!selected.length"
          label="审核操作"
          text="接受后允许在原会话中使用，置信度至少为 80%。拒绝会禁用词条。模型参考和实际使用仍需会话授权。"
        />
      </div>
      <ul class="entries">
        <li
          v-for="r in list.rows"
          :key="r.id"
          :class="{ marked: selection.has(r.id) }"
        >
          <div class="select-slot" v-if="available.length">
            <input
              v-if="pending(r)"
              type="checkbox"
              v-model="selection"
              :value="r.id"
              :aria-label="'选择' + r.term"
              :disabled="!!state.busy"
            />
          </div>
          <button
            type="button"
            class="entry"
            :disabled="!!state.busy"
            @click="edit(r)"
            :aria-label="'编辑' + r.term"
          >
            <span
              :class="['glyph', r.kind]"
              :aria-label="r.kind === 'jargon' ? '黑话' : '表达'"
              ><Languages v-if="r.kind === 'jargon'" /><Quote v-else
            /></span>
            <span class="content">
              <span class="term">
                <b>{{ r.term }}</b>
                <span
                  :class="[
                    'badge',
                    expired(r) ? 'quiet' : colors[r.state] || 'quiet',
                  ]"
                  >{{ expired(r) ? "已过期" : labels[r.state] }}</span
                >
                <small v-if="r.review === 'model'">模型审核</small>
                <small v-else-if="r.review === 'human'">人工审核</small>
              </span>
              <span class="clamp gloss">{{ r.meaning }}</span>
              <span v-if="r.triggers?.length" class="contexts">
                <span v-for="word in r.triggers.slice(0, 4)" :key="word">{{
                  word
                }}</span>
                <small v-if="r.triggers.length > 4"
                  >+{{ r.triggers.length - 4 }}</small
                >
              </span>
              <span class="meta">
                <span><MessageCircle />{{ r.scope_name }}</span>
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
              </span>
            </span>
            <span class="confidence">
              <small>置信度</small><b>{{ Math.round(r.confidence * 100) }}%</b>
              <span class="confidence-track" aria-hidden="true"
                ><span :style="{ width: r.confidence * 100 + '%' }"
              /></span>
            </span>
          </button>
          <div class="row-buttons">
            <template v-if="pending(r)">
              <button
                type="button"
                class="accept"
                :disabled="!!state.busy"
                @click="review([r], 'accept')"
              >
                <Check />接受
              </button>
              <button
                v-if="r.kind === 'jargon'"
                type="button"
                class="read"
                :disabled="!!state.busy"
                @click="review([r], 'understand')"
              >
                <Eye />仅理解
              </button>
              <button
                type="button"
                class="reject"
                :disabled="!!state.busy"
                @click="review([r], 'reject')"
              >
                <X />拒绝
              </button>
            </template>
            <button
              type="button"
              :class="pending(r) ? 'icon' : 'edit'"
              :disabled="!!state.busy"
              :title="'编辑' + r.term"
              :aria-label="'修改' + r.term"
              @click="edit(r)"
            >
              <PencilLine /><template v-if="!pending(r)">编辑</template>
            </button>
          </div>
        </li>
      </ul>
      <More
        :list="list"
        :empty="limited ? '没有符合筛选条件的词条' : '暂无学习记录'"
      >
        <button v-if="limited" class="secondary" @click="reset">
          显示全部词条
        </button>
        <button
          v-else-if="summary && !summary.enabled"
          class="secondary"
          @click="showPermissions"
        >
          <ShieldCheck />会话权限
        </button>
      </More>
    </section>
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
.learn {
  container: learn / inline-size;
}
.journal {
  min-width: 0;
}
.journal-head,
.facts,
.actions,
.meta,
.meta > span,
.term,
.contexts,
.review-bar,
.row-buttons,
.row-buttons button,
.review-bar button,
.facts button {
  display: flex;
  align-items: center;
  gap: 8px;
}
.journal-head,
.review-bar {
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.kinds button {
  display: flex;
  align-items: center;
  gap: 8px;
}
.kinds small {
  font-variant-numeric: tabular-nums;
  color: inherit;
  font-weight: 500;
  opacity: 0.86;
}
.facts {
  color: var(--muted);
  margin: 10px 0 14px;
  font-size: 13px;
  gap: 6px 18px;
  flex-wrap: wrap;
}
.facts button {
  padding: 3px 8px;
  min-height: 30px;
  background: var(--peach);
  color: var(--orange);
  border-radius: 8px;
}
.facts button[aria-pressed="true"] {
  box-shadow: inset 0 0 0 1px var(--orange);
}
.facts button svg {
  width: 15px;
  height: 15px;
}
.queries {
  display: grid;
  grid-template-columns:
    minmax(0, 1.7fr) minmax(0, 1fr) minmax(156px, 1fr)
    auto;
  gap: 10px;
  align-items: center;
}
.queries > * {
  min-width: 0;
}
.clear {
  font-size: 13px;
  justify-content: center;
}
.review-bar {
  margin: 14px 0 4px;
  border-radius: 12px;
  padding: 6px 10px;
  background: var(--subtle);
  font-size: 13px;
  justify-content: flex-start;
  gap: 6px;
}
.review-bar.selected {
  position: sticky;
  top: 10px;
  z-index: 2;
  box-shadow: 0 2px 8px color-mix(in srgb, var(--shade) 26%, transparent);
  background: var(--soft);
  justify-content: space-between;
}
.review-bar label {
  font-size: 13px;
  min-height: 30px;
}
.entries {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
}
.entries > li {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 17px 8px;
  border-bottom: 1px solid var(--line);
  transition: background 0.16s ease;
  min-width: 0;
}
.entries > li:last-child {
  border-bottom: none;
}
.entries > li.marked {
  background: var(--selected);
}
.entries > li:focus-within {
  background: var(--hover);
}
.select-slot {
  display: flex;
  justify-content: center;
  flex: 0 0 20px;
}
.entry {
  flex: 1;
  min-width: 0;
  display: grid;
  align-items: start;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 13px;
  text-align: left;
  padding: 0;
}
.glyph {
  background: var(--soft);
  color: var(--accent);
  border-radius: 13px;
  width: 41px;
  height: 41px;
  display: grid;
  place-items: center;
}
.glyph.jargon {
  color: var(--ok);
  background: var(--mint);
}
.glyph svg {
  height: 20px;
  width: 20px;
}
.content {
  min-width: 0;
  display: grid;
  gap: 6px;
  overflow-wrap: anywhere;
}
.term,
.contexts,
.meta {
  flex-wrap: wrap;
}
.term b {
  font-size: 16px;
  font-weight: 650;
  line-height: 1.55;
}
.term .badge {
  font-size: 12px;
  min-height: 23px;
  padding: 2px 8px;
}
.gloss {
  color: var(--ink);
  line-height: 1.6;
  font-size: 14px;
}
.meta,
.contexts,
.term small,
.confidence small {
  color: var(--muted);
  font-size: 12px;
}
.meta {
  gap: 4px 13px;
}
.meta > span {
  gap: 4px;
  max-width: 100%;
}
.meta svg {
  height: 13px;
  width: 13px;
  flex: none;
}
.contexts {
  gap: 5px;
}
.contexts > span {
  background: var(--subtle);
  border-radius: 6px;
  padding: 3px 7px;
}
.confidence {
  align-self: center;
  display: grid;
  min-width: 67px;
  margin-inline: 6px;
  gap: 4px;
  font-variant-numeric: tabular-nums;
}
.confidence b {
  font-size: 15px;
  font-weight: 600;
}
.confidence-track,
.confidence-track > span {
  display: block;
  height: 4px;
  background: var(--line);
  border-radius: 5px;
}
.confidence-track > span {
  background: var(--accent);
}
.row-buttons {
  gap: 6px;
  justify-content: flex-end;
}
.row-buttons button,
.review-bar button {
  padding: 7px 10px;
  font-size: 13px;
  border-radius: 9px;
  min-height: 36px;
  gap: 4px;
  white-space: nowrap;
}
.row-buttons button svg,
.review-bar button svg {
  height: 15px;
  width: 15px;
}
.accept {
  color: var(--ok);
  background: var(--mint);
}
.reject {
  color: var(--red);
  background: var(--pink);
}
.read {
  color: var(--accent);
  background: var(--soft);
}
.review-bar .read {
  background: var(--surface);
}
.edit {
  background: var(--subtle);
  color: var(--muted);
}
@media (hover: hover) {
  .entry:hover b {
    color: var(--accent);
  }
  .row-buttons button:hover,
  .review-bar button:hover {
    box-shadow: inset 0 0 0 1px currentColor;
  }
}
@container learn (min-width:861px) {
  .entries:has(.accept) .row-buttons {
    flex-basis: 191px;
  }
  .entries:has(.read) .row-buttons {
    flex-basis: 274px;
  }
}
@container learn (max-width:860px) {
  .entries > li {
    flex-wrap: wrap;
    gap: 10px;
  }
  .row-buttons {
    flex-basis: 100%;
    margin-left: auto;
  }
  .queries {
    grid-template-columns: 1fr 1fr;
  }
  .queries :deep(.filter) {
    grid-column: 1/-1;
  }
  .queries {
    position: relative;
  }
  .queries:has(> .clear) :deep(.filter) {
    margin-right: 43px;
  }
  .queries > .clear {
    position: absolute;
    right: 0;
    top: 1px;
    width: 37px;
    height: 38px;
    color: var(--muted);
    background: var(--subtle);
    border-radius: 10px;
  }
  .queries > .clear > span {
    display: none;
  }
  .queries > .clear > svg {
    width: 18px;
    height: 18px;
  }
}
@container learn (max-width:535px) {
  .journal-head,
  .actions,
  .kinds {
    width: 100%;
  }
  .kinds {
    display: flex;
  }
  .kinds button,
  .actions button {
    flex: 1;
    justify-content: center;
    gap: 4px;
    padding-inline: 6px;
    font-size: 13px;
  }
  .queries {
    gap: 8px;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
  .facts {
    justify-content: space-between;
    gap: 6px 8px;
    margin: 8px 0;
  }
  .facts > span:first-of-type:not(:last-child) {
    display: none;
  }
  .journal-head {
    gap: 8px;
  }
  .actions button {
    min-height: 36px;
  }
  .review-bar {
    margin: 8px 0 0;
    padding-block: 4px;
  }
  .entries > li {
    padding: 16px 0;
    gap: 9px;
  }
  .select-slot {
    align-self: flex-start;
    margin-top: 4px;
  }
  .glyph {
    width: 26px;
    height: 26px;
    border-radius: 8px;
  }
  .glyph svg {
    width: 15px;
    height: 15px;
  }
  .entry {
    grid-template-columns: auto minmax(0, 1fr);
    gap: 7px;
  }
  .confidence {
    grid-column: 2;
    display: flex;
    align-items: center;
    margin: 0;
    gap: 7px;
  }
  .confidence b {
    font-size: 12px;
  }
  .confidence-track {
    width: 52px;
  }
  .row-buttons {
    gap: 4px;
  }
  .row-buttons button,
  .review-bar button {
    font-size: 13px;
    padding: 7px;
    gap: 3px;
    min-height: 40px;
  }
  .row-buttons button.icon {
    padding: 4px;
    width: 32px;
  }
}
@container learn (max-width:345px) {
  .row-buttons {
    flex-wrap: wrap;
    justify-content: space-between;
  }
  .row-buttons button {
    padding: 7px 5px;
  }
  .row-buttons button:not(.icon) svg {
    display: none;
  }
}
</style>
