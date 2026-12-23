<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import Sheet from "../components/Sheet.vue";
import SearchSelect from "../components/SearchSelect.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import { ref, computed, watch, defineAsyncComponent } from "vue";
import { Undo2, Play, ChevronRight, RotateCcw } from "@lucide/vue";
import DraftActions from "../components/DraftActions.vue";
import {
  state,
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
const scope = ref(""),
  slot = ref<string>(state.args.slot || "outreach"),
  confirming = ref(false),
  test = ref(false);
const list = useLoad(() => api("prompts", {}, true));
const { data, error, loading, reload } = useLoad(
  () => api("prompt", { scope: scope.value, slot: slot.value }, true),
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
  if (x) reset(false);
});
function save() {
  action(
    async () => {
      const saved = await api("prompt_save", d.form);
      if (slot.value === saved.slot && scope.value === saved.scope) {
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
      await api("prompt_reset", { scope: scope.value, guard, confirm: true });
      confirming.value = false;
      d.discard();
      clearDrafts(scope.value ? "prompt/" + scope.value + "/" : "prompt/");
      reload(false);
      state.version++;
    },
    scope.value ? "本群提示词已全部恢复继承" : "当前角色的提示词已全部恢复默认",
  );
}
</script>
<template>
  <div class="policy-layout">
    <section class="card stack">
      <h2>提示词模板</h2>
      <Feedback
        v-if="!list.data.value"
        :loading="list.loading.value"
        :error="list.error.value"
        @retry="list.reload()"
      />
      <template v-else>
        <label class="field"
          >任务类型<SearchSelect
            v-model="slot"
            label="任务类型"
            :options="
              [true, false].flatMap((background) =>
                list.data
                  .value!.slots.filter((r: Row) => r.background === background)
                  .map((r: Row) => ({
                    value: r.id,
                    title: title(r),
                    group: background ? '独立任务' : '常规指令与对话',
                  })),
              )
            "
        /></label>
        <div class="field">
          <span
            >生效范围<HelpTip
              label="任务说明优先级"
              text="群聊优先使用本群设置，未单独设置时沿用角色设置。角色默认使用内置提示词。"
          /></span>
          <AudiencePicker
            kind="group"
            v-model="scope"
            field="audience"
            nullable
            placeholder="当前角色的全部会话"
          />
        </div>
        <div v-if="data?.fields.length">
          <h3>
            可用资料<HelpTip
              label="资料来源"
              text="云栖按授权自动填入资料。任务说明使用普通文字即可。"
            />
          </h3>
          <div class="fact wrap" v-for="k in data.fields" :key="k">
            <code>{{ k }}</code><small>{{ fields[k] }}</small>
          </div>
        </div>
        <button
          v-if="current?.background"
          class="link"
          @click="go('usage', { module: slot })"
        >
          查看实际用量<ChevronRight />
        </button>
      </template>
    </section>
    <section class="card stack">
      <Feedback
        v-if="!data || d.form.slot !== slot || d.form.scope !== scope"
        :error="error"
        :loading="loading"
        @retry="reload"
      />
      <template v-else>
        <div class="row between wrap">
          <h2>{{ current ? title(current) : slot }}</h2>
          <button
            class="secondary"
            type="button"
            :disabled="!!state.busy"
            @click="confirming = true"
          >
            <RotateCcw />{{ scope ? "本群全部恢复继承" : "全部恢复默认" }}
          </button>
        </div>
        <label class="field"
          ><span
            >任务说明
            <small>{{
              data.custom
                ? "已自定义"
                : scope
                  ? "继承角色设置"
                  : "使用内置提示词"
            }}</small></span
          ><textarea
            rows="12"
            v-model="d.form.draft"
            maxlength="4000"
            :placeholder="scope ? '保存后沿用角色设置' : '保存后使用内置提示词'"
          />
        </label>
        <p v-if="data.validation" class="fine">{{ data.validation }}</p>
        <div class="row wrap">
          <button v-if="data.custom" class="link" @click="d.form.draft = ''">
            <Undo2 />{{ scope ? "恢复继承" : "恢复默认" }}
          </button>
          <span class="grow" />
          <button
            class="secondary"
            v-if="current?.background && slot !== 'memory_followup'"
            @click="test = true"
            :disabled="!d.form.draft"
          >
            <Play />测试模型
          </button>
        </div>
        <DraftActions
          :draft="d"
          :revision="data.revision"
          label="保存提示词"
          @save="save"
          @reset="reset()"
        />
      </template>
    </section>
  </div>
  <Sheet
    v-if="confirming"
    :title="scope ? '本群全部恢复继承？' : '全部恢复默认？'"
    center
    @close="confirming = false"
  >
    <p>
      {{
        scope
          ? "本群所有任务将沿用角色提示词。"
          : "当前角色及其所有群聊的全部任务将使用内置提示词。"
      }}该范围内已保存的自定义提示词和未保存的草稿都会清除。
    </p>
    <template #footer>
      <button class="secondary" data-focus @click="confirming = false">
        取消
      </button>
      <button class="primary" :disabled="!!state.busy" @click="resetAll">
        {{ scope ? "确认恢复继承" : "确认恢复默认" }}
      </button>
    </template>
  </Sheet>
  <Trial
    v-if="test"
    :slot="slot"
    :group="scope"
    :instruction="d.form.draft"
    @close="test = false"
  />
</template>
<style scoped>
.field small {
  margin-left: 8px;
  font-weight: 400;
}
textarea {
  line-height: 1.7;
}
</style>
