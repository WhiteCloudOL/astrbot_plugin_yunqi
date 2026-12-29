<script setup lang="ts">
import SearchSelect from "../components/SearchSelect.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import { ref, computed, watch } from "vue";
import {
  BookOpenText,
  BookmarkCheck,
  BookKey,
  ChevronDown,
  Plus,
  FileUp,
  Download,
  ChevronRight,
  Settings2,
  ArrowDown,
  Trash2,
  Save,
  Sparkles,
  ListChecks,
} from "@lucide/vue";
import {
  state,
  current,
  api,
  focus,
  worldTitle,
  action,
  when,
  useDraft,
  useList,
  pick,
  type Row,
} from "../state";
import { status } from "../labels";
import { useWorld } from "../world";
import Sheet from "../components/Sheet.vue";
import HelpTip from "../components/HelpTip.vue";

import TimeWindowEditor from "../components/TimeWindowEditor.vue";
import DateField from "../components/DateField.vue";
import Toggle from "../components/Toggle.vue";
import More from "../components/More.vue";
import Filter from "../components/Filter.vue";
import Tags from "../components/Tags.vue";
import FeatureSettings from "../components/FeatureSettings.vue";
import DraftReview from "../components/DraftReview.vue";
import PersonaImport from "../components/PersonaImport.vue";
import BookOptions from "../components/BookOptions.vue";
import BatchRemove from "../components/BatchRemove.vue";
import { useBatchRemove } from "../batchRemove";
const generating = ref(false);
const group = ref(""),
  mode = ref("");
const list = useList("books", () => ({ group: group.value }));
// On narrow screens the list finishes above the profile and changes its position.
const waitingForEntries = ref(state.args.focus === "book-preference");
if (waitingForEntries.value) {
  watch(
    () => list.loading,
    () => {
      waitingForEntries.value = false;
      if (state.args.focus === "book-preference") focus("book-preference");
    },
    { once: true },
  );
}
const batch = useBatchRemove(
  list,
  () => "books",
  () => [group.value, list.search],
);
const {
  data,
  draft: world,
  config,
  reset,
  save: saveWorld,
  error,
  reload,
} = useWorld();
const d = useDraft();
const form = computed<Row>(() => d.form);
const defaults = {
  title: "",
  body: "",
  audience: "",
  keywords: [],
  exclude: [],
  always: false,
  match_all: false,
  semantic: false,
  domain: "any",
  location: "",
  life_stage: "",
  relation: "",
  group: "",
  priority: 50,
  enabled: true,
  start: null,
  expires: null,
  from_time: "00:00",
  to_time: "00:00",
};
const domains: Record<string, string> = {
  any: "所有会话",
  private: "私聊",
  group: "群聊",
};
const titles: Record<string, string> = {
  import: "导入世界书",
  remove: "确认删除",
};
const title = computed(
  () => titles[mode.value] || (form.value.id ? "编辑" : "新建") + "世界书条目",
);
const file = ref<Row>(),
  raw = ref<string>("");
const item = ref<Row>();
function edit(r?: Row, fresh = false) {
  mode.value = "edit";
  item.value = r;
  const values = {
    ...defaults,
    audience: group.value,
    ...(r ? pick(r, ["id", "revision", ...Object.keys(defaults)]) : {}),
  };
  d.open("books/" + (r?.id || "new/" + group.value), values, fresh);
  const v = form.value;
  advanced.value = !!(
    v.start ||
    v.expires ||
    v.group ||
    v.location ||
    v.relation ||
    v.life_stage ||
    v.from_time !== v.to_time
  );
}
function save() {
  const remove = mode.value === "remove";
  if (!remove && issue.value) {
    state.alert = issue.value;
    if (
      form.value.start &&
      form.value.expires &&
      form.value.start >= form.value.expires
    )
      advanced.value = true;
    return;
  }
  action(
    async () => {
      if (remove)
        await api("remove", {
          collection: "books",
          ...pick(form.value, ["id", "revision"]),
          confirm: true,
        });
      else await api("book_save", form.value);
      d.discard();
      mode.value = "";
      list.load();
    },
    remove ? "已删除条目" : "已保存条目",
  );
}
async function setEnabled(r: Row, enabled: boolean) {
  const saved = await action(
    async () => {
      const result = await api("book_enable", {
        id: r.id,
        revision: r.revision,
        enabled,
      });
      list.rows = list.rows.map((row: Row) =>
        row.id === result.id
          ? { ...row, enabled: result.enabled, revision: result.revision }
          : row,
      );
    },
    enabled ? "已启用条目" : "已停用条目",
  );
  if (!saved) list.load(false, true);
}
function loadFile(e: Event) {
  const input = e.target as HTMLInputElement;
  const selected = input.files?.[0];
  input.value = "";
  if (!selected) return;
  raw.value = "";
  file.value = undefined;
  action(async () => {
    if (selected.size > 950000)
      throw new Error("请分批导入，每份 JSON 小于 950 KB。");
    raw.value = await selected.text();
  });
}
function openImport() {
  file.value = undefined;
  raw.value = "";
  mode.value = "import";
}
function submit() {
  const stamp = file.value?.stamp || "";
  action(
    async () => {
      let content;
      try {
        content = JSON.parse(raw.value);
      } catch {
        throw new Error("JSON 格式有误，请检查引号、逗号和括号。");
      }
      const result = await api("book_import", { data: content, stamp });
      if (!stamp) file.value = result;
      else {
        file.value = undefined;
        raw.value = "";
        mode.value = "";
        list.load();
      }
    },
    stamp ? "已导入世界书条目" : "",
  );
}
function exportBooks() {
  action(async () => {
    const result = await api("book_export", {
      q: list.search,
      group: group.value,
      ids: batch.selecting ? batch.items.map((row) => row.id) : [],
    });
    const type = "application/json;charset=utf-8";
    let blob = new Blob([JSON.stringify(result, null, 2)], { type });
    if (blob.size > 950000) blob = new Blob([JSON.stringify(result)], { type });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "yunqi-world-book.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, "已导出世界书");
}
const options = ref<{ issue?: string }>();
const advanced = ref(false);
const issue = computed(() => {
  if (mode.value !== "edit") return "";
  const item = form.value;
  if (
    !Number.isInteger(item.priority) ||
    item.priority < -1000 ||
    item.priority > 1000
  )
    return "优先级应为 -1000 到 1000 之间的整数。";
  if (item.start && item.expires && item.start >= item.expires)
    return "有效期结束时间必须晚于生效时间。";
  if (
    !item.always &&
    !item.keywords?.length &&
    !item.semantic &&
    !item.location &&
    !item.life_stage &&
    !item.relation
  )
    return "输入触发词，或选择无需关键词、语义检索、地点、关系或生活阶段。";
  return "";
});
function triggers(r: Row) {
  const keywords = r.keywords || [];
  const out: string[] = [];
  if (r.always) out.push("无需关键词");
  else {
    if (keywords.length)
      out.push(
        (r.match_all && keywords.length > 1 ? "同时匹配 · " : "") +
          keywords.slice(0, 2).join("、") +
          (keywords.length > 2 ? " 等 " + keywords.length + " 词" : ""),
      );
    if (r.semantic) out.push("语义检索");
  }
  if (r.location || r.relation || r.life_stage)
    out.push(
      [r.location, r.relation, status[r.life_stage]]
        .filter(Boolean)
        .join(" · "),
    );
  return out;
}
</script>
<template>
  <div class="books-page">
    <FeatureSettings
      id="book-options"
      title="世界书触发"
      feature="semantic"
      :fields="['book_tokens', 'one_hop']"
      :validate="() => options?.issue || ''"
    >
      <template #link>
        <UiButton class="link" @click="focus('book-list')"
          >管理条目<ArrowDown
        /></UiButton>
      </template>
      <template #default="{ form: policy, base, parent, own, restore }">
        <BookOptions
          ref="options"
          :config="policy"
          :base="base"
          :parent="parent"
          :own="own"
          @restore="restore"
          policy-only
        />
      </template>
    </FeatureSettings>
    <div id="book-list" tabindex="-1" class="card stack book-tools">
      <div class="book-head">
        <h2 class="row">
          <span class="mini-icon"><BookOpenText /></span>世界书
        </h2>
        <UiButton
          class="link to-settings"
          :disabled="waitingForEntries || !config"
          @click="focus('book-preference')"
          ><Settings2 />生成偏好</UiButton
        >
        <div class="book-actions">
          <UiButton
            class="secondary"
            :disabled="current?.state !== 'active' || !!state.busy"
            @click="generating = true"
          >
            <Sparkles />从人设生成
          </UiButton>
          <UiButton class="secondary" @click="openImport">
            <FileUp />导入 JSON
          </UiButton>
          <UiButton
            class="secondary"
            :disabled="
              !!state.busy || list.loading || (batch.selecting && !batch.count)
            "
            @click="exportBooks"
          >
            <Download />{{ batch.selecting ? "导出所选" : "导出 JSON" }}
          </UiButton>
          <UiButton
            class="secondary"
            :aria-pressed="batch.selecting"
            @click="batch.startOrStop"
          >
            <ListChecks />{{ batch.selecting ? "退出批量" : "批量管理" }}
          </UiButton>
          <UiButton class="primary" @click="edit()"><Plus />新建条目</UiButton>
        </div>
      </div>
      <div class="book-query">
        <Filter v-model="list.search" placeholder="搜索条目标题" />
        <AudiencePicker
          v-model="group"
          nullable
          kind="target"
          field="audience"
          placeholder="筛选指定会话的条目"
        />
      </div>
    </div>
    <div class="book-layout">
      <section aria-label="世界书条目" class="entries">
        <BatchRemove :batch="batch" noun="世界书条目" />
        <ul class="books-list" v-if="list.rows.length">
          <li
            v-for="r in list.rows"
            :key="r.id"
            class="book-entry card"
            :class="{
              checked: batch.selecting && batch.checked(r),
              quiet: !r.enabled,
            }"
          >
            <UiInput
              v-if="batch.selecting"
              type="checkbox"
              :checked="batch.checked(r)"
              :aria-label="'选择 ' + r.title"
              :disabled="batch.disabled(r)"
              @change="batch.toggle(r)"
            />
            <UiButton
              class="book-detail"
              :disabled="batch.selecting && batch.disabled(r)"
              :aria-pressed="batch.selecting ? batch.checked(r) : undefined"
              @click="batch.selecting ? batch.toggle(r) : edit(r)"
            >
              <span class="book-title">
                <span
                  class="book-icon"
                  :class="{ pin: r.always, sparkle: r.semantic && !r.always }"
                >
                  <BookmarkCheck v-if="r.always" /><Sparkles
                    v-else-if="r.semantic"
                  /><BookKey v-else />
                </span>
                <strong>{{ r.title }}</strong><ChevronRight />
              </span>
              <span class="clamp">{{ r.body }}</span>
              <span class="book-meta">
                <span class="badge">{{
                  r.scope_name || domains[r.domain]
                }}</span>
                <span
                  v-for="(token, i) of triggers(r)"
                  :key="i"
                  class="badge brand"
                  >{{ token }}</span
                >
                <span>优先级 {{ r.priority }}</span>
                <span
                  v-if="r.expires && r.expires <= state.clock"
                  class="badge warn"
                  >已过期</span
                >
                <span v-else-if="r.expires">{{ when(r.expires) }} 到期</span>
              </span>
            </UiButton>
            <div class="book-toggle">
              <Toggle
                :model-value="r.enabled"
                :label="'启用世界书条目 ' + r.title"
                :disabled="!!state.busy || list.loading || batch.selecting"
                @update:model-value="setEnabled(r, $event)"
              />
              <small>{{ r.enabled ? "已启用" : "已停用" }}</small>
            </div>
          </li>
        </ul>
        <div class="card book-empty" v-if="!list.rows.length">
          <div v-if="!list.error && !list.loading" class="mini-icon">
            <BookOpenText />
          </div>
          <More
            :list="list"
            :empty="
              group || list.search ? '没有符合条件的条目' : '还没有世界书条目'
            "
          />
          <template v-if="!list.error && !list.loading">
            <UiButton
              v-if="group || list.search"
              class="link"
              @click="group = list.search = ''"
              >清空筛选</UiButton
            >
            <p v-else>
              从人设生成地点、人物和故事背景，或新建条目，为对话补充设定。
            </p>
          </template>
        </div>
        <More v-else :list="list" empty="没有符合条件的条目" />
      </section>
      <aside class="card stack book-settings">
        <h2 class="row">
          <span class="mini-icon"><Sparkles /></span>生成偏好
        </h2>
        <p v-if="current" class="book-note">
          保存到{{
            worldTitle(current)
          }}的档案，供「从人设生成」使用。已有条目保持不变。
        </p>
        <div v-if="error" class="callout bad">
          {{ error }}<UiButton class="link" @click="reload()">重试</UiButton>
        </div>
        <template v-if="config && data && !waitingForEntries">
          <BookOptions
            :config="config"
            :base="data.persona_defaults"
            profile-only
          />
          <p v-if="world.form.revision !== data.revision" class="callout warn">
            角色档案已更新。<UiButton class="link" @click="reset()"
              >载入最新档案</UiButton
            >
          </p>
          <p v-else-if="world.restored" class="muted">
            已恢复上次未保存的偏好。
          </p>
          <div class="row wrap profile-actions" v-if="world.dirty">
            <DraftReview
              :draft="world"
              :invalid="!!state.busy || world.form.revision !== data.revision"
              @save="saveWorld"
            />
            <UiButton
              class="secondary"
              :disabled="!!state.busy"
              @click="reset()"
              >撤销</UiButton
            >
            <UiButton
              class="primary"
              :disabled="!!state.busy || world.form.revision !== data.revision"
              @click="saveWorld"
              ><Save />保存偏好</UiButton
            >
          </div>
        </template>
      </aside>
    </div>
  </div>
  <PersonaImport
    v-if="generating"
    kind="books"
    :preference="config?.book_preference"
    @close="generating = false"
    @imported="
      group = '';
      list.search = '';
      list.load();
    "
  />
  <Sheet v-if="mode" :title="title" @close="mode = ''">
    <template v-if="mode === 'import'">
      <template v-if="!file">
        <div class="row">
          <strong>选择 JSON 文件</strong>
          <HelpTip
            text="支持条目数组或 entries 字段，以及云栖导出的完整 JSON。每批最多 150 条，文件上限 950 KB。云栖格式保留条目开关和触发条件。"
          />
        </div>
        <UiFile
          type="file"
          accept=".json,application/json"
          aria-label="世界书文件"
          :disabled="!!state.busy"
          @change="loadFile"
        />
        <label class="field"
          >或粘贴 JSON<UiTextarea
            v-model="raw"
            rows="9"
            maxlength="950000"
            :disabled="!!state.busy"
          />
        </label>
      </template>
      <template v-else>
        <p class="callout">
          可新增 {{ file.items.length }} 条，其中
          {{ file.items.filter((r: Row) => r.enabled).length }} 条启用。{{
            file.unsupported.length
              ? "忽略字段 " + file.unsupported.join("、")
              : ""
          }}
        </p>
        <div v-for="(r, i) in file.items" :key="i">
          <h3>{{ r.title }}</h3>
          <p class="clamp">{{ r.body }}</p>
        </div>
      </template>
    </template>
    <p class="callout warn" v-else-if="mode === 'remove'">
      确定删除世界书条目「{{ form.title }}」吗？
    </p>
    <template v-else>
      <div v-if="d.restored" class="callout">
        已恢复草稿。<UiButton class="link" @click="edit(item, true)">
          重新载入
        </UiButton>
      </div>
      <label class="field"
        >标题<UiInput data-focus v-model.trim="form.title" maxlength="120"
      /></label>
      <label class="field"
        >正文<UiTextarea rows="6" v-model="form.body" maxlength="5000" />
      </label>
      <div class="fields">
        <label class="field"
          >会话类型<SearchSelect
            v-model="form.domain"
            @change="form.audience = ''"
            label="会话类型"
            :options="domains"
        /></label>
        <label class="field"
          >优先级<UiInput
            v-model.number="form.priority"
            type="number"
            min="-1000"
            max="1000"
        /></label>
      </div>
      <div class="field">
        仅用于<AudiencePicker
          v-model="form.audience"
          :kind="form.domain === 'any' ? 'target' : form.domain"
          field="audience"
          nullable
          :caption="item?.scope_name"
          placeholder="不进一步限定"
        />
      </div>
      <div class="row between">
        启用此条目<Toggle label="启用此条目" v-model="form.enabled" />
      </div>
      <div class="field">
        触发词<Tags label="触发词" v-model="form.keywords" />
      </div>
      <div class="row wrap">
        <label class="check"
          ><UiInput type="checkbox" v-model="form.always" />无需关键词</label
        ><label class="check"
          ><UiInput type="checkbox" v-model="form.match_all" />命中全部词</label
        ><label class="check"
          ><UiInput
            type="checkbox"
            v-model="form.semantic"
          />允许语义检索</label
        >
      </div>
      <div class="field">
        排除词<Tags label="排除词" v-model="form.exclude" />
      </div>
      <p v-if="issue" class="book-issue">{{ issue }}</p>
      <p v-if="form.semantic" class="callout">
        仅在开启语义检索并配置向量模型的会话中生效，可在「世界书触发」按范围调整。
      </p>
      <details
        class="book-extra"
        :open="advanced"
        @toggle="advanced = ($event.target as HTMLDetailsElement).open"
      >
        <summary>排斥组、条件和时段<ChevronDown /></summary>
        <div class="stack">
          <label class="field"
            >排斥组<UiInput
              v-model="form.group"
              maxlength="120"
              placeholder="同组仅选最高优先级"
          /></label>
          <div class="fields">
            <label class="field"
              >角色地点<UiInput
                v-model="form.location"
                maxlength="120" /></label
            ><label class="field"
              >关系名称<UiInput v-model="form.relation" maxlength="120"
            /></label>
          </div>
          <label class="field"
            >生活阶段<SearchSelect
              v-model="form.life_stage"
              label="生活阶段"
              :options="{
                '': '不限',
                planned: status.planned,
                ongoing: status.ongoing,
                finished: status.finished,
                blocked: status.blocked,
              }"
          /></label>
          <TimeWindowEditor
            mode="hours"
            v-model:start="form.from_time"
            v-model:end="form.to_time"
            :labels="['每日从', '到']"
          />
          <label class="field"
            >生效时间<DateField v-model="form.start"
          /></label>
          <label class="field"
            >有效至<DateField v-model="form.expires"
          /></label>
        </div>
      </details>
    </template>
    <template #footer>
      <UiButton
        class="link danger-text"
        v-if="mode === 'edit' && form.id"
        @click="mode = 'remove'"
      >
        <Trash2 />删除</UiButton
      ><span class="grow" />
      <UiButton
        class="secondary"
        :disabled="!!state.busy"
        @click="
          mode === 'remove'
            ? (mode = 'edit')
            : mode === 'import' && file
              ? (file = undefined)
              : (mode = '')
        "
      >
        返回
      </UiButton>
      <UiButton
        v-if="mode === 'import'"
        class="primary"
        @click="submit"
        :disabled="!raw || !!state.busy"
      >
        {{ file ? "确认导入" : "检查文件" }}
      </UiButton>
      <UiButton
        v-else
        :class="mode === 'remove' ? 'destructive' : 'primary'"
        :disabled="
          !!state.busy ||
          (mode === 'edit' && (!form.title || !form.body.trim()))
        "
        v-check-dates
        @click="save"
      >
        <Save v-if="mode !== 'remove'" />{{
          mode === "remove" ? "确认删除" : "保存条目"
        }}
      </UiButton>
    </template>
  </Sheet>
</template>
<style scoped>
.books-page:has(.save-dock.dirty) {
  padding-bottom: 84px;
}
.books-page {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
  container: books / inline-size;
}
.book-tools {
  gap: 16px;
  padding-block: 20px;
}
.book-head,
.book-actions,
.book-title,
.book-meta,
.book-entry {
  display: flex;
  align-items: center;
}
.book-head {
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
}
.book-actions {
  flex-wrap: wrap;
  gap: 9px;
}
.book-actions button {
  min-height: 38px;
  padding: 8px 13px;
  font-size: 14px;
  gap: 6px;
}
.to-settings {
  display: none;
}
.book-settings {
  scroll-margin-top: 95px;
}
.book-query {
  display: grid;
  grid-template-columns: 1.25fr 1fr;
  gap: 14px;
}
.book-query .filter,
.book-query :deep(.selectlike) {
  height: 43px;
}
.book-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.8fr) minmax(318px, 1fr);
  gap: 20px;
  align-items: start;
}
.book-layout > * {
  min-width: 0;
}
.entries,
.books-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 13px;
  margin: 0;
  padding: 0;
}
.book-entry {
  padding: 17px 21px;
  gap: 17px;
  transition:
    border-color 0.22s,
    box-shadow 0.22s;
}
.book-entry:hover,
.book-entry.checked {
  border-color: color-mix(in srgb, var(--berry) 66%, var(--line));
}
.book-entry.checked {
  background: var(--soft);
}
.book-detail {
  display: grid;
  gap: 8px;
  flex: 1;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  text-align: left;
}
.book-detail:hover strong {
  color: var(--accent);
}
.book-title {
  gap: 10px;
  font-size: 16px;
  min-width: 0;
}
.book-title strong {
  overflow-wrap: anywhere;
  transition: color 0.18s;
}
.book-title > svg {
  width: 15px;
  color: var(--muted);
  flex: none;
}
.book-icon {
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
  flex: none;
  color: var(--sky);
  background: var(--sky-bg);
  border-radius: 11px;
}
.book-icon.pin {
  color: var(--orange);
  background: var(--peach);
}
.book-icon.sparkle {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.book-entry.quiet .book-icon {
  background: var(--subtle);
  color: var(--muted);
}
.book-title .book-icon svg {
  width: 16px;
}
.book-detail .clamp {
  font-size: 14px;
  font-weight: 420;
  line-height: 1.68;
  overflow-wrap: anywhere;
  color: var(--muted);
  -webkit-line-clamp: 2;
}
.book-meta {
  flex-wrap: wrap;
  gap: 7px;
  font-size: 12px;
  font-weight: 440;
  color: var(--muted);
}
.book-meta .badge {
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
  font-weight: 510;
}
.book-toggle {
  display: grid;
  gap: 6px;
  justify-items: center;
  align-self: start;
  flex: none;
}
.book-toggle small {
  font-size: 12px;
  color: var(--muted);
}
.book-empty {
  display: grid;
  place-items: center;
  gap: 10px;
  color: var(--muted);
  text-align: center;
  font-size: 14px;
}
.book-settings .mini-icon {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.book-note {
  font-size: 13px;
  line-height: 1.7;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.profile-actions {
  justify-content: flex-end;
  gap: 6px;
}
.profile-actions :deep(button) {
  font-size: 13px;
}
.book-settings {
  gap: 14px;
}
.book-settings :deep(.persona-field textarea) {
  min-height: 132px;
}
.book-extra {
  border-radius: 16px;
  background: var(--subtle);
  font-size: 14px;
}
.book-extra summary {
  cursor: pointer;
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 15px;
  font-weight: 620;
}
.book-extra summary svg {
  transition: transform 0.25s var(--ease-smooth);
}
.book-extra[open] summary svg {
  transform: rotate(180deg);
}
.book-extra .stack {
  padding: 0 15px 16px;
}
.book-extra .time-editor {
  padding: 0;
}
.book-issue {
  line-height: 1.6;
  font-size: 13px;
  color: var(--muted);
  padding: 11px 14px;
  background: var(--subtle);
  border-radius: 14px;
}
@container books (width < 844px) {
  .book-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .to-settings {
    display: inline-flex;
    margin-left: auto;
    font-size: 13px;
  }
  .book-actions {
    width: 100%;
    gap: 8px;
  }
  .book-actions button {
    padding: 7px 10px;
  }
}
@container books (width < 590px) {
  .book-entry {
    padding: 15px;
    gap: 10px;
  }
  .book-query {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
  .book-actions {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .book-actions .primary {
    grid-column: 1/-1;
    grid-row: 1;
  }
  .book-actions button {
    padding: 6px;
    font-size: 13px;
  }
  .book-actions svg {
    width: 16px;
    height: 16px;
  }
  .book-title {
    font-size: 15px;
    gap: 6px;
  }
  .book-meta {
    gap: 5px;
  }

  .book-settings .mini-icon {
    width: 30px;
    height: 30px;
  }
}
</style>
