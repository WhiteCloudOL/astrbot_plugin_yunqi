<script setup lang="ts">
import SearchSelect from "../components/SearchSelect.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import { ref, computed } from "vue";
import {
  Plus,
  FileUp,
  Download,
  ChevronRight,
  Settings2,
  Trash2,
  Save,
  Sparkles,
  ListChecks,
} from "@lucide/vue";
import {
  state,
  current,
  api,
  go,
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
import DraftActions from "../components/DraftActions.vue";
import PersonaImport from "../components/PersonaImport.vue";
import PersonaField from "../components/PersonaField.vue";
import BatchRemove from "../components/BatchRemove.vue";
import { useBatchRemove } from "../batchRemove";
const generating = ref(false);
const group = ref(""),
  mode = ref("");
const list = useList("books", () => ({ group: group.value }));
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
  d.open("books/" + (r?.id || "new"), values, fresh);
}
function save() {
  const remove = mode.value === "remove";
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
  action(async () => {
    if (selected.size > 950000)
      throw new Error("请分批导入，每份 JSON 小于 950 KB。");
    raw.value = await selected.text();
    file.value = undefined;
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
    if (blob.size > 950000)
      blob = new Blob([JSON.stringify(result)], { type });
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
function updateBudget(e: Event) {
  const s = (e.target as HTMLInputElement).value;
  config.value.book_tokens = s === "" ? null : Number(s);
}
</script>
<template>
  <div class="duo">
    <section class="card stack">
      <div class="toolbar">
        <h2>世界书</h2>
        <div class="row wrap">
          <button
            class="secondary"
            :disabled="current?.state !== 'active' || !!state.busy"
            @click="generating = true"
          >
            <Sparkles />从人设生成
          </button>
          <button class="secondary" @click="openImport">
            <FileUp />导入 JSON
          </button>
          <button
            class="secondary"
            :disabled="!!state.busy || (batch.selecting && !batch.count)"
            @click="exportBooks"
          >
            <Download />{{ batch.selecting ? "导出所选" : "导出 JSON" }}
          </button>
          <button
            class="secondary"
            :aria-pressed="batch.selecting"
            @click="batch.startOrStop"
          >
            <ListChecks />{{ batch.selecting ? "退出批量" : "批量管理" }}
          </button>
          <button class="primary" @click="edit()"><Plus />新建条目</button>
        </div>
      </div>
      <Filter v-model="list.search" placeholder="搜索条目标题" />
      <AudiencePicker
        v-model="group"
        nullable
        kind="target"
        field="audience"
        placeholder="筛选指定会话的条目"
      />
      <BatchRemove :batch="batch" noun="世界书条目" />
      <ul class="collection">
        <li v-for="r in list.rows" :key="r.id" class="book-entry">
          <input
            v-if="batch.selecting"
            type="checkbox"
            :checked="batch.checked(r)"
            :aria-label="'选择 ' + r.title"
            :disabled="batch.disabled(r)"
            @change="batch.toggle(r)"
          />
          <button
            class="book-detail row grow"
            :disabled="batch.selecting && batch.disabled(r)"
            :aria-pressed="batch.selecting ? batch.checked(r) : undefined"
            @click="batch.selecting ? batch.toggle(r) : edit(r)"
          >
            <div class="grow book-copy">
              <div class="row wrap">
                <h3>{{ r.title }}</h3>
                <span
                  v-if="r.expires && r.expires <= state.clock"
                  class="badge quiet"
                  >已过期</span
                >
              </div>
              <p class="clamp">{{ r.body }}</p>
              <small
                >{{ r.scope_name || domains[r.domain] }} · 优先级
                {{ r.priority }}
                {{ r.expires ? " · " + when(r.expires) + " 到期" : "" }}</small
              >
            </div>
            <ChevronRight class="muted" />
          </button>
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
      <More :list="list" empty="没有符合条件的条目" />
    </section>
    <aside class="card stack">
      <h2 class="row">
        生成与触发
        <HelpTip
          text="按会话、时间和排除词筛选，再按优先级选取。同一排斥组只保留一条。"
        />
      </h2>
      <div v-if="error" class="callout bad">
        {{ error }}<button class="link" @click="reload()">重试</button>
      </div>
      <template v-if="config && data">
        <PersonaField
          :target="config"
          :base="data.persona_defaults"
          name="book_preference"
          title="世界书生成偏好"
          kind="long"
          restore="恢复默认世界书生成偏好"
          help="从人设生成时使用。用于选择与对话有关的世界观、场所、人物与关系、组织、名词或规则。角色自身外貌、喜好、性格与语气应留在档案。"
        />
        <label class="field"
          ><span
            >每轮 Token 上限<HelpTip
              text="留空表示不单独限制，填 0 可停用世界书。实际用量还受总额度限制。" /></span
          ><input
            type="number"
            :value="config.book_tokens"
            @input="updateBudget"
            min="0"
            max="200000"
            placeholder="不限"
        /></label>
        <div class="row between">
          <span
            >允许关联触发一次<HelpTip
              text="已选条目的正文还可以触发其他相关条目，最多再匹配一轮。" /></span
          ><Toggle v-model="config.one_hop" label="允许关联触发一次" />
        </div>
        <DraftActions
          :draft="world"
          :revision="data.revision"
          @save="saveWorld"
          @reset="reset()"
        />
        <button
          class="secondary"
          @click="
            go('privacy', {
              focus: 'feature-semantic',
            })
          "
        >
          <Settings2 />语义检索 ·
          {{ config.features.includes("semantic") ? "已启用" : "未启用" }}
        </button>
      </template>
    </aside>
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
        <input
          type="file"
          accept=".json,application/json"
          aria-label="世界书文件"
          @change="loadFile"
        />
        <label class="field"
          >或粘贴 JSON<textarea v-model="raw" rows="9" maxlength="950000" />
        </label>
      </template>
      <template v-else>
        <p class="callout">
          可新增 {{ file.items.length }} 条，其中 {{ file.items.filter((r: Row) => r.enabled).length }} 条启用。{{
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
        已恢复草稿。<button class="link" @click="edit(item, true)">
          重新载入
        </button>
      </div>
      <label class="field"
        >标题<input data-focus v-model.trim="form.title" maxlength="120"
      /></label>
      <label class="field"
        >正文<textarea rows="6" v-model="form.body" maxlength="5000" />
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
          >优先级<input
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
      <label class="field">触发词<Tags v-model="form.keywords" /></label>
      <div class="row wrap">
        <label class="check"
          ><input type="checkbox" v-model="form.always" />无需关键词</label
        ><label class="check"
          ><input type="checkbox" v-model="form.match_all" />命中全部词</label
        ><label class="check"
          ><input type="checkbox" v-model="form.semantic" />允许语义检索</label
        >
      </div>
      <label class="field">排除词<Tags v-model="form.exclude" /></label>
      <section class="stack tight">
        <h3>排斥组、条件和时段</h3>
        <div class="stack">
          <label class="field"
            >排斥组<input
              v-model="form.group"
              maxlength="120"
              placeholder="同组仅选最高优先级"
          /></label>
          <div class="fields">
            <label class="field"
              >角色地点<input v-model="form.location" maxlength="120" /></label
            ><label class="field"
              >关系名称<input v-model="form.relation" maxlength="120"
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
        </div>
      </section>
      <label class="field">有效至<DateField v-model="form.expires" /></label>
    </template>
    <template #footer>
      <button
        class="link danger-text"
        v-if="mode === 'edit' && form.id"
        @click="mode = 'remove'"
      >
        <Trash2 />删除</button
      ><span class="grow" />
      <button
        class="secondary"
        @click="
          mode === 'remove'
            ? (mode = 'edit')
            : mode === 'import' && file
              ? (file = undefined)
              : (mode = '')
        "
      >
        返回
      </button>
      <button
        v-if="mode === 'import'"
        class="primary"
        @click="submit"
        :disabled="!raw || !!state.busy"
      >
        {{ file ? "确认导入" : "检查文件" }}
      </button>
      <button
        v-else
        :class="mode === 'remove' ? 'destructive' : 'primary'"
        :disabled="
          !!state.busy ||
          (mode === 'edit' && (!form.title || !form.body.trim()))
        "
        @click="save"
      >
        <Save v-if="mode !== 'remove'" />{{
          mode === "remove" ? "确认删除" : "保存条目"
        }}
      </button>
    </template>
  </Sheet>
</template>
<style scoped>
.book-entry {
  display: flex;
  align-items: center;
  gap: 10px;
}
.book-detail,
.book-copy {
  min-width: 0;
}
.book-detail {
  text-align: left;
}
.book-toggle {
  display: grid;
  flex: none;
  justify-items: center;
  gap: 4px;
}
.book-toggle small {
  font-size: 0.75rem;
  white-space: nowrap;
}
</style>
