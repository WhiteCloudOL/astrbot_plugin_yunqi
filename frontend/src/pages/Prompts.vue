<script setup lang="ts">
import DialogRow from "../components/DialogRow.vue";
import HelpTip from "../components/HelpTip.vue";
import Sheet from "../components/Sheet.vue";
import SearchSelect from "../components/SearchSelect.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import { ref, computed, watch, defineAsyncComponent } from "vue";
import { Undo2, Play, ScanSearch, ChevronRight, History } from "@lucide/vue";
import DraftActions from "../components/DraftActions.vue";
import {
  state,
  api,
  action,
  useDraft,
  useLoad,
  when,
  go,
  amount,
  type Row,
} from "../state";
import { kinds } from "../labels";
import Feedback from "../components/Feedback.vue";

const Trial = defineAsyncComponent(() => import("../components/Trial.vue"));
const scope = ref(""),
  slot = ref<string>(state.args.slot || "outreach"),
  compare = ref<number | null>(null),
  test = ref(false),
  panel = ref<"changes" | "history" | "">("");
const list = useLoad(() => api("prompts", {}, true));
const { data, error, loading, reload } = useLoad(
  () => api("prompt", { scope: scope.value, slot: slot.value }, true),
  () => [slot.value, scope.value],
);
const d = useDraft();
const preview = useLoad(
  async () =>
    data.value && d.form.slot === slot.value
      ? api("prompt", { ...d.form, compare: compare.value }, true)
      : {},
  () => [d.form, compare.value, data.value?.revision],
  350,
);
const current = computed(() =>
  list.data.value?.slots.find((x: Row) => x.id === slot.value),
);
const out = computed(() =>
  preview.data.value?.after ? preview.data.value : data.value,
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
  if (x) {
    panel.value = "";
    compare.value = null;
    reset(false);
  }
});
function save() {
  action(
    async () => {
      await api("prompt_save", d.form);
      d.discard();
      state.version++;
    },
    d.form.draft ? "提示词已保存" : "已恢复继承或默认版本",
  );
}
const diff = computed(() => {
  if (!out.value) return;
  const before = out.value.before,
    after = out.value.after;
  const old = [...(before.fixed + "\n" + before.dynamic)],
    now = [...(after.fixed + "\n" + after.dynamic)];
  let i = 0,
    n = 0;
  while (i < old.length && i < now.length && old[i] === now[i]) i++;
  if (i === old.length && i === now.length) return;
  while (
    n < old.length - i &&
    n < now.length - i &&
    old[old.length - n - 1] === now[now.length - n - 1]
  )
    n++;
  return {
    first: i + 1,
    old: old.slice(i, old.length - n).join(""),
    now: now.slice(i, now.length - n).join(""),
  };
});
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
              text="按群聊、角色、内置版本的顺序使用第一项已保存的说明。"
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
        <small>{{ list.data.value.version }}</small>
      </template>
    </section>
    <section class="card stack">
      <Feedback
        v-if="!data || !out || d.form.slot !== slot"
        :error="error"
        :loading="loading"
        @retry="reload"
      />
      <template v-else>
        <div class="row between wrap">
          <h2>{{ current ? title(current) : slot }}</h2>
          <span class="badge brand">{{
            data.revision ? "版本 " + data.revision : "使用上层设置"
          }}</span>
        </div>
        <label class="field"
          >任务说明<textarea
            rows="7"
            v-model="d.form.draft"
            maxlength="4000"
            placeholder="留空并保存即可恢复继承或内置版本"
          />
        </label>
        <p v-if="data.validation" class="fine">{{ data.validation }}</p>
        <div class="row wrap">
          <button class="link" @click="d.form.draft = ''">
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
        <hr />
        <h3 class="row">
          版本对比<HelpTip
            text="用同一份示例资料比较两版提示词。此处仅估算云栖生成的内容，实际用量以服务商统计为准。"
          />
        </h3>
        <label class="field"
          >比较基准<SearchSelect
            v-model="compare"
            label="比较基准"
            :options="[
              { value: null, title: '当前生效版本' },
              { value: 0, title: '内置默认' },
              ...data.versions.map((h: Row) => ({
                value: h.revision,
                title: '版本 ' + h.revision + ' · ' + when(h.at),
              })),
            ]"
        /></label>
        <p v-if="preview.error.value" class="callout bad">
          {{ preview.error.value }}
        </p>
        <div class="softbox stack tight" v-else>
          <strong>{{
            preview.loading.value
              ? "正在更新对比…"
              : out.first_change === null
                ? "固定内容未变化"
                : "固定内容从第 " + (out.first_change + 1) + " 个字符起变化"
          }}</strong>
          <p>
            预计用量 {{ amount(out.before.estimate) }} →
            {{ amount(out.after.estimate) }} Token
          </p>
        </div>
        <div class="row wrap">
          <button
            class="secondary"
            @click="panel = 'changes'"
            :disabled="preview.loading.value || !!preview.error.value"
          >
            <ScanSearch />查看差异与完整内容
          </button>
          <button class="link" @click="panel = 'history'">
            <History />历史版本 · {{ data.versions.length }}
          </button>
        </div>
        <DraftActions
          :draft="d"
          :revision="data.revision"
          label="保存新版本"
          @save="save"
          @reset="reset()"
        />
      </template>
    </section>
  </div>
  <Sheet
    v-if="panel && data && out"
    :title="panel === 'history' ? '历史版本' : '提示词对比'"
    :sub="current ? title(current) : slot"
    wide
    @close="panel = ''"
  >
    <template v-if="panel === 'history'">
      <Feedback v-if="!data.versions.length" empty="尚无历史版本" />
      <article
        class="stack tight softbox"
        v-for="h in data.versions"
        :key="h.revision"
      >
        <div class="row between wrap">
          <b>版本 {{ h.revision }} · {{ when(h.at) }}</b>
          <button
            class="link"
            @click="
              d.form.draft = h.instruction;
              panel = '';
            "
          >
            载入编辑区
          </button>
        </div>
        <pre>{{ h.instruction || "恢复上层设置" }}</pre>
      </article>
    </template>
    <template v-else>
      <div v-if="diff" class="stack tight">
        <h3>从第 {{ diff.first }} 个字符开始变化</h3>
        <pre class="danger-text" v-if="diff.old">− {{ diff.old }}</pre>
        <pre class="good-text" v-if="diff.now">+ {{ diff.now }}</pre>
      </div>
      <p v-else class="callout">当前内容与所选版本一致。</p>
      <h3>固定内容</h3>
      <pre>{{ out.after.fixed }}</pre>
      <h3>动态内容示例</h3>
      <pre>{{ out.after.dynamic || "当前任务没有动态变量" }}</pre>
      <DialogRow v-if="out.schema" title="输出格式" wide>
        <pre>{{ JSON.stringify(JSON.parse(out.schema), null, 2) }}</pre>
      </DialogRow>
    </template>
    <template #footer>
      <button class="secondary" @click="panel = ''">关闭</button>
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
pre {
  max-height: 320px;
  overflow: auto;
}
</style>
