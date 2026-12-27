<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import Sheet from "../components/Sheet.vue";
import SettingsHeading from "../components/SettingsHeading.vue";
import Filter from "../components/Filter.vue";
import SearchSelect from "../components/SearchSelect.vue";
import SettingScope from "../components/SettingScope.vue";
import { useModelScope } from "../modelScope";
import { ref, computed, watch, nextTick, defineAsyncComponent } from "vue";
import {
  Undo2,
  Play,
  ChevronRight,
  RotateCcw,
  Library,
  NotebookPen,
  Braces,
  ChevronsUpDown,
} from "@lucide/vue";
import DraftActions from "../components/DraftActions.vue";
import {
  state,
  ready,
  api,
  action,
  useDraft,
  useLoad,
  clearDrafts,
  go,
  type Row,
} from "../state";
import { kinds } from "../labels";
import Feedback from "../components/Feedback.vue";

const Trial = defineAsyncComponent(() => import("../components/Trial.vue"));
const {
  level,
  levels,
  endpoint,
  contact,
  selected,
  params,
  scopeId: scope,
  prompt,
  scopeName,
} = useModelScope();
const inherited = computed(() => level.value !== "global");
const slot = ref<string>(state.args.slot || "outreach"),
  confirming = ref(false),
  test = ref(false);
const list = useLoad(() => api("prompts", {}, true));
const { data, error, loading, reload } = useLoad(
  async () =>
    selected.value
      ? api("prompt", { ...params.value, slot: slot.value }, true)
      : { select: true },
  () => [slot.value, scope.value],
);
const d = useDraft();
const current = computed(() =>
  list.data.value?.slots.find((x: Row) => x.id === slot.value),
);
const names: Record<string, string> = {
  ...kinds,
  new: "初识",
  familiar: "熟悉",
  friend: "朋友",
  close: "亲近",
  opening: "开场",
  follow: "追问",
  repair: "修复",
  support: "支持",
  task: "任务",
  closing: "收尾",
  group: "群聊",
  return: "重逢",
  planned: "计划",
  ongoing: "进行",
  blocked: "受阻",
  finished: "完成",
  cancelled: "取消",
  omit: "不称呼",
  preferred: "首选",
  ambiguous: "重名",
};
const title = (r: Row) =>
  r.name.replace(/ · (.+)$/, (_: string, k: string) => " · " + (names[k] || k));
const fields: Record<string, string> = {
  mode: "参与模式",
  thread: "当前话题与发言",
  rules: "当前群的接话规则",
  contribution: "可补充的信息",
  kind: "联系类型",
  progress: "已知进展",
  last_turn: "最近互动",
  persona: "本会话角色口吻",
  purpose: "联系目的",
  style: "表达约束",
  fact: "可分享事实",
  shared: "相同受众的共同经历",
  media: "可用素材",
  public_thread: "当前群公开话题",
  tone: "允许语气",
  anchors: "固定事项",
  free: "可用时段",
  projects: "项目及编号",
  constraints: "约束与日期",
  event: "受影响的活动",
  future_slots: "可用的未来空档",
  locked: "锁定安排",
  baseline: "心情基线",
  project: "兴趣项目",
  facts: "确定的事实",
  resources: "可用资源",
  turns: "本轮获准内容",
  zone: "本地时区",
  known: "已知偏好与边界",
  milestones: "项目节点",
  evidence: "交流证据",
  samples: "获准样本",
  exclusions: "排除项",
  term: "待解释词",
  contexts: "本群上下文",
  task: "识别目的",
  media_refs: "已授权图片索引",
  fixed: "已确认形象",
  scene: "画面描述",
  framing: "构图与用途",
  public_voice: "公开口吻",
  public_fact: "可公开事实",
  public_asset: "可公开作品",
  context: "角色状态、日程与公开记忆",
  events: "允许回顾的活动",
  viewpoint: "日记视角",
  spoken_text: "已审核的文字",
  allowed_styles: "AstrBot 语音风格",
  text: "已获授权的单条摘要",
  plan_status: "跟进状态",
  event_at: "事件时间",
};
const query = ref("");
const tasks = ref<HTMLElement>();
const comparing = ref<"" | "instructions" | "inherited">("");
const marked = ref(new Set<string>());
const options = computed(() =>
  [true, false].flatMap((background) =>
    (list.data.value?.slots || [])
      .filter((r: Row) => r.background === background)
      .map((r: Row) => ({
        value: r.id,
        title: title(r),
        group: background ? "独立任务" : "常规指令与对话",
      })),
  ),
);
const matches = computed(() => {
  const word = query.value.trim().toLowerCase();
  return options.value.filter((item) =>
    (item.title + " " + item.value + " " + item.group)
      .toLowerCase()
      .includes(word),
  );
});
watch([slot, scope, list.data], () => {
  comparing.value = "";
  nextTick(() => {
    const panel = tasks.value;
    const active = panel?.querySelector<HTMLElement>("[aria-pressed=true]");
    if (!panel || !active) return;
    const top = active.offsetTop;
    if (
      top < panel.scrollTop ||
      top + active.offsetHeight > panel.scrollTop + panel.clientHeight
    )
      panel.scrollTop = Math.max(0, top - panel.clientHeight / 3);
  });
});
watch(
  () => [d.form.scope, d.form.slot, d.dirty],
  () => {
    if (!d.form.slot) return;
    const id = d.form.scope + "/" + d.form.slot;
    if (d.dirty) marked.value.add(id);
    else marked.value.delete(id);
  },
);
function reset(fresh = true) {
  const x = data.value!;
  d.open(
    "prompt/" + scope.value + "/" + slot.value,
    {
      slot: slot.value,
      scope: scope.value,
      draft: x.instructions,
      revision: x.revision,
    },
    fresh,
  );
}
watch(data, (x) => {
  if (x?.slot) reset(false);
});
function save() {
  action(
    async () => {
      const { scope: editing, ...values } = d.form;
      const saved = await api("prompt_save", { ...params.value, ...values });
      if (slot.value === saved.slot && scope.value === editing) {
        d.discard();
        data.value = saved;
      }
      state.version++;
    },
    d.form.draft ? "提示词已保存" : "已恢复上级提示词",
  );
}
async function resetAll() {
  if (!data.value) return;
  const guard = data.value.guard;
  await action(
    async () => {
      await api("prompt_reset", { ...params.value, guard, confirm: true });
      confirming.value = false;
      d.discard();
      clearDrafts("prompt/" + scope.value + "/");
      for (const k of marked.value)
        if (k.startsWith(scope.value + "/")) marked.value.delete(k);
      reload(false);
      state.version++;
    },
    inherited.value
      ? "当前" + scopeName.value + "提示词已恢复继承"
      : "全局提示词已恢复默认",
  );
}
</script>
<template>
  <div class="library">
    <section class="card scope-heading stack tight">
      <SettingScope
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        kind=""
        :levels="levels"
        :disabled="!!state.busy"
      >
        <HelpTip
          label="提示词优先级"
          text="会话未单独调整时使用平台设置，平台未调整时沿用全局。具体群成员还可沿用所在群聊的提示词。"
        />
      </SettingScope>
      <small>切换任务或设置范围时会保留未保存的草稿。</small>
    </section>
    <section class="card stack panel">
      <SettingsHeading :icon="Library" title="提示词模板" tone="lilac">
        <small v-if="options.length">{{ matches.length }} 项</small>
      </SettingsHeading>
      <Feedback
        v-if="!list.data.value"
        :loading="list.loading.value"
        :error="list.error.value"
        @retry="list.reload()"
      />
      <template v-else>
        <div class="desktop stack tight">
          <Filter v-model="query" placeholder="搜索提示词、任务…" />
          <div class="tasks" role="group" aria-label="任务类型" ref="tasks">
            <template v-for="(item, i) in matches" :key="item.value">
              <h3 v-if="!i || matches[i - 1]?.group !== item.group">
                {{ item.group }}
              </h3>
              <UiButton
                :aria-pressed="slot === item.value"
                @click="slot = item.value"
              >
                <span>{{ item.title }}</span>
                <i
                  v-if="marked.has(scope + '/' + item.value)"
                  title="未保存"
                  aria-label="未保存"
                />
                <ChevronRight v-if="slot === item.value" />
              </UiButton>
            </template>
            <p v-if="!matches.length" class="fine">没有找到匹配的任务</p>
          </div>
        </div>
        <div class="mobile field">
          <span>任务类型</span>
          <SearchSelect v-model="slot" label="任务类型" :options="options" />
        </div>
      </template>
    </section>
    <section class="card stack editor" id="prompt-editor" tabindex="-1">
      <Feedback
        v-if="!selected"
        :empty="prompt"
        description="选好范围后即可查看当前生效的提示词。"
      />
      <Feedback
        v-else-if="
          !data?.slot || d.form.slot !== slot || d.form.scope !== scope
        "
        :error="error"
        :loading="loading"
        @retry="reload()"
      />
      <template v-else>
        <SettingsHeading
          :icon="NotebookPen"
          :title="current ? title(current) : slot"
        >
          <span class="badge" :class="{ good: !d.dirty, warm: d.dirty }">
            {{
              d.dirty
                ? d.form.draft
                  ? "有未保存的改动"
                  : inherited
                    ? "将沿用" + data.origin + "版本"
                    : "将恢复内置模板"
                : data.custom
                  ? "已自定义"
                  : inherited
                    ? "沿用" + data.origin + "版本"
                    : "使用内置提示词"
            }}
          </span>
        </SettingsHeading>
        <div class="editor-body">
          <div class="row between wrap">
            <div
              class="segmented"
              role="group"
              aria-label="查看任务说明"
              v-rail
            >
              <UiButton
                :class="{ active: !comparing }"
                :aria-pressed="!comparing"
                @click="comparing = ''"
                >任务说明</UiButton
              >
              <UiButton
                :class="{ active: comparing === 'instructions' }"
                :aria-pressed="comparing === 'instructions'"
                @click="comparing = 'instructions'"
                >保存版本</UiButton
              >
              <UiButton
                :class="{ active: comparing === 'inherited' }"
                :aria-pressed="comparing === 'inherited'"
                @click="comparing = 'inherited'"
                >{{ data.origin }}版本</UiButton
              >
            </div>
            <small
              >{{ (comparing ? data[comparing] : d.form.draft)?.length || 0 }} /
              4000</small
            >
          </div>
          <UiTextarea
            v-if="!comparing"
            aria-label="任务说明"
            rows="11"
            maxlength="4000"
            v-model="d.form.draft"
            :placeholder="
              inherited ? '保存后沿用上级设置' : '保存后使用内置提示词'
            "
          />
          <UiTextarea
            v-else
            readonly
            rows="11"
            :aria-label="
              comparing === 'inherited'
                ? data.origin + '任务说明'
                : '已保存的任务说明'
            "
            :value="data[comparing]"
          />
          <p v-if="data.validation" class="fine">{{ data.validation }}</p>
        </div>
        <details class="variables" v-if="data.fields.length">
          <summary>
            <Braces />可用资料 · {{ data.fields.length }} 项
            <small>由云栖自动填入</small><ChevronsUpDown />
          </summary>
          <p class="fine">任务说明中写清要求即可，不需要手动填入这些资料。</p>
          <div class="references">
            <span v-for="k in data.fields" :key="k"
              ><code>{{ k }}</code
              ><small>{{ fields[k] || "任务资料" }}</small></span
            >
          </div>
        </details>
        <div class="row wrap actions">
          <UiButton
            v-if="data.custom"
            class="link"
            @click="
              d.form.draft = '';
              comparing = '';
            "
            ><Undo2 />{{ inherited ? "恢复继承" : "恢复默认" }}</UiButton
          >
          <UiButton
            v-if="ready && current?.background"
            class="link"
            @click="go('usage', { module: slot })"
            >查看实际用量<ChevronRight
          /></UiButton>
          <UiButton
            class="secondary test"
            v-if="ready && current?.background && slot !== 'memory_followup'"
            @click="test = true"
            :disabled="!d.form.draft"
            ><Play />测试模型</UiButton
          >
        </div>
        <div class="reset">
          <UiButton
            class="link"
            type="button"
            :disabled="!!state.busy"
            @click="confirming = true"
            ><RotateCcw />{{
              inherited
                ? "当前" + scopeName + "全部恢复继承"
                : "全局全部恢复默认"
            }}</UiButton
          >
          <DraftActions
            :draft="d"
            :revision="data.revision"
            label="保存提示词"
            @save="save"
            @reset="reset()"
          />
        </div>
      </template>
    </section>
  </div>
  <Sheet
    v-if="confirming"
    :title="
      inherited ? '当前' + scopeName + '全部恢复继承？' : '全局全部恢复默认？'
    "
    center
    @close="confirming = false"
  >
    <p>
      {{
        inherited
          ? "仅将所选" + scopeName + "的任务恢复为上级提示词。"
          : "将全局提示词恢复为内置模板。"
      }}
      当前范围的自定义说明和未保存草稿都会清除，其他范围单独保存的提示词会保留。
    </p>
    <template #footer>
      <UiButton class="secondary" data-focus @click="confirming = false">
        取消
      </UiButton>
      <UiButton class="primary" :disabled="!!state.busy" @click="resetAll">
        {{ inherited ? "确认恢复继承" : "确认恢复默认" }}
      </UiButton>
    </template>
  </Sheet>
  <Trial
    v-if="test"
    :slot="slot"
    :group="params.contact"
    :endpoint="params.endpoint"
    :instruction="d.form.draft"
    @close="test = false"
  />
</template>

<style scoped>
.scope-heading {
  grid-column: 1 / -1;
  padding-block: 16px;
}
.scope-heading small {
  color: var(--muted);
}
.editor {
  min-height: 30rem;
}
.library {
  display: grid;
  grid-template-columns: minmax(266px, 29%) minmax(0, 1fr);
  gap: var(--gap);
  align-items: start;
}
.panel {
  position: sticky;
  top: calc(var(--mast-height, 74px) + 16px);
  gap: 16px;
}
.panel .filter {
  width: 100%;
  max-width: 100%;
}
.tasks {
  position: relative;
  overflow-y: auto;
  max-height: clamp(275px, calc(100dvh - 285px), 473px);
  padding: 2px 6px 4px 2px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 3px;
}
.tasks h3 {
  font-size: 12px;
  color: var(--muted);
  font-weight: 550;
  padding: 10px 8px 5px;
}
.tasks button {
  min-height: 38px;
  padding: 6px 12px;
  gap: 7px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-radius: 15px;
  font-size: 14px;
  text-align: left;
  overflow-wrap: anywhere;
}
.tasks i {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--berry);
  margin-left: auto;
}
.tasks button[aria-pressed="true"] {
  font-weight: 650;
  background: var(--tint);
  color: var(--brand);
}
.tasks button:hover {
  background: var(--subtle);
  color: var(--brand);
}
.tasks svg {
  flex: none;
  width: 15px;
}
.editor {
  min-width: 0;
  container: editor/inline-size;
}
.editor-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
}
.editor-body .segmented {
  width: fit-content;
}
.editor-body textarea {
  width: 100%;
  font-size: 15px;
  line-height: 1.9;
  min-height: 260px;
  padding: 15px 17px;
  border-radius: 16px;
  resize: vertical;
  tab-size: 2;
}
.editor-body textarea[readonly] {
  background: var(--subtle);
}
.editor-body small {
  font-variant-numeric: tabular-nums;
}
.variables {
  background: var(--subtle);
  border-radius: 16px;
  padding: 1px 15px;
}
.variables summary {
  cursor: pointer;
  list-style: none;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  min-height: 47px;
}
.variables summary::-webkit-details-marker {
  display: none;
}
.variables summary small {
  font-weight: 450;
}
.variables summary svg {
  width: 17px;
  color: var(--brand);
}
.variables summary svg:last-child {
  margin-left: auto;
  color: var(--muted);
}
.references {
  display: grid;
  gap: 8px;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 163px), 1fr));
  padding: 12px 0 16px;
}
.references span {
  display: grid;
  gap: 4px;
  padding: 10px 13px;
  border-radius: 13px;
  background: var(--surface);
  overflow-wrap: anywhere;
}
.references code {
  color: var(--lilac);
  font-size: 13px;
}
.references small {
  font-size: 13px;
}
.test {
  margin-left: auto;
}
.actions:empty {
  display: none;
}
.reset {
  border-top: 1px solid var(--line);
  padding-top: 14px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  column-gap: 8px;
  row-gap: 9px;
}
.reset > .link {
  color: var(--muted);
  font-size: 13px;
}
.reset .callout {
  width: 100%;
}
.mobile {
  display: none;
}
@media (max-width: 1040px), (max-height: 675px) {
  .library {
    grid-template-columns: minmax(0, 1fr);
  }
  .panel {
    position: static;
    display: grid;
    grid-template-columns: minmax(0, 1fr);
  }
  .panel .setting-title {
    grid-column: 1/-1;
  }
  .desktop {
    display: none;
  }
  .mobile {
    display: grid;
  }
}
@media (max-width: 600px) {
  .panel {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
}
@container editor (max-width:455px) {
  .segmented button {
    padding-inline: 8px;
    font-size: 13px;
  }
  .variables summary small {
    display: none;
  }
  .editor-body textarea {
    font-size: 14px;
    padding: 10px 12px;
  }
}
</style>
