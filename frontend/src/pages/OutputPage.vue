<script setup lang="ts">
import ResetButton from "../components/ResetButton.vue";
import SearchSelect from "../components/SearchSelect.vue";
import { computed, provide, ref, watch } from "vue";
import {
  Check,
  AudioLines,
  MessagesSquare,
  Undo2,
  ChevronRight,
  Layers3,
  Activity,
  Clock,
  AudioWaveform,
  CircleCheck,
} from "@lucide/vue";
import {
  type Row,
  api,
  action,
  clone,
  go,
  state,
  ready,
  current,
  useDraft,
  useLoad,
  worldTitle,
  focus,
} from "../state";
import { scopeNames, outputKey } from "../output";
import AudiencePicker from "../components/AudiencePicker.vue";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import MessageSettings from "../components/MessageSettings.vue";
import VoiceSettings from "../components/VoiceSettings.vue";
import HelpTip from "../components/HelpTip.vue";
import SaveDock from "../components/SaveDock.vue";
const props = defineProps<{
  person?: string;
  section?: "messages" | "speech";
  embedded?: boolean;
  initialScene?: string;
}>();
const page = props.section || state.page;
const speech = page === "speech";
const level = ref<string>(
  props.person || state.args.contact ? "contact" : state.args.level || "global",
);
const channel = ref<string>(
  speech
    ? props.embedded
      ? props.initialScene || "all"
      : state.args.channel || "all"
    : "all",
);
const contact = ref<string>(props.person || state.args.contact || "");
const platforms = computed(() =>
  (current.value?.channels || []).filter((x: Row) => x.online),
);
const endpoint = ref<string>(platforms.value[0]?.endpoint || "");
const platform = computed(() =>
  platforms.value.find((p: Row) => p.endpoint === endpoint.value),
);
const scope = computed(() => ({
  endpoint: level.value === "adapter" ? endpoint.value : "",
  level: level.value,
  channel: channel.value,
  contact: level.value === "contact" ? contact.value : "",
}));
const draft = useDraft();
const voiceFields = new Set([
  "voice",
  "source",
  "provider",
  "chance",
  "by_stage",
  "by_kind",
  "narration",
  "transcript",
  "max_voices",
  "voice_min",
  "voice_max",
  "seconds",
  "cooldown",
  "daily",
  "quiet",
  "quiet_start",
  "quiet_end",
  "dynamic",
  "native_style",
  "voice_guidance",
  "voice_rule",
  "timeout",
  "fallback",
]);
const currentOverrides = computed(() =>
  Object.keys(draft.form.values || {}).filter(
    (k) => voiceFields.has(k) === speech,
  ),
);
function restoreGroup() {
  for (const key of currentOverrides.value) delete draft.form.values[key];
}
const activeKey = computed(() => page + "|" + JSON.stringify(scope.value));
const sceneLabels = {
  all: "通用",
  private: "普通私聊",
  group: "普通群聊",
  direct: "主动私聊",
  broadcast: "主动群聊",
  air: "读空气接话",
} as Record<string, string>;
const sceneName = computed(() => sceneLabels[channel.value] || "通用");
const { data, error, loading, reload } = useLoad(
  async () => {
    if (level.value === "contact" && !contact.value) return { select: true };
    return api("output", scope.value, true);
  },
  () => scope.value,
);
const edits = ref(false),
  saving = ref(false);
const lastSceneData = ref<Row>();
const currentConfig = computed(
  () => data.value && !data.value.select && draft.form.values,
);
const fieldNames = computed(() =>
  Object.keys({ ...draft.form.values, ...data.value?.overrides }).filter(
    (k) =>
      JSON.stringify(data.value?.overrides[k]) !==
      JSON.stringify(draft.form.values?.[k]),
  ),
);
const stale = computed(
  () => currentConfig.value && draft.form.revision !== data.value?.revision,
);
const effective = computed<Row>(() => ({
  ...data.value?.inherited,
  ...draft.form.values,
}));
const invalidMessage = computed(
  () =>
    !speech &&
    (effective.value.low > effective.value.high ||
      (effective.value.literals?.length || 0) > 48 ||
      !String(effective.value.format_rule || "").trim()),
);
const payload = computed(() => ({
  ...scope.value,
  overrides: draft.form.values || {},
  revision: draft.form.revision,
}));
watch(data, (value) => {
  edits.value = false;
  if (!value || value.select) return;
  lastSceneData.value = value;
  draft.open(activeKey.value, {
    revision: value.revision,
    base: value.overrides,
    values: value.overrides,
  });
  if (!props.embedded && state.args.focus) focus(state.args.focus);
});
function reset() {
  if (!data.value) return;
  draft.open(
    activeKey.value,
    {
      revision: data.value.revision,
      base: data.value.overrides,
      values: data.value.overrides,
    },
    true,
  );
}
function rebase() {
  const { base, values } = draft.form;
  reset();
  for (const key of Object.keys({ ...base, ...values })) {
    if (JSON.stringify(base[key]) === JSON.stringify(values[key])) continue;
    if (Object.hasOwn(values, key)) draft.form.values[key] = clone(values[key]);
    else delete draft.form.values[key];
  }
}
const editor = {
  get settings() {
    return data.value || {};
  },
  get value() {
    return effective.value;
  },
  get draft() {
    return draft.form.values || {};
  },
  get payload() {
    return payload.value;
  },
  page,
  get channel() {
    return channel.value;
  },
  set(name: string, value: unknown) {
    if (JSON.stringify(value) === JSON.stringify(data.value?.inherited?.[name]))
      delete draft.form.values[name];
    else draft.form.values[name] = value;
  },
  reset(name: string) {
    delete draft.form.values[name];
  },
};
provide(outputKey, editor);
const target = computed(() =>
  level.value === "world"
    ? worldTitle(current.value)
    : level.value === "adapter"
      ? platform.value?.adapter
      : level.value === "contact"
        ? data.value?.label || "此对象"
        : "所有角色",
);
const channels = computed(() =>
  Object.entries(sceneLabels).filter(
    ([key]) =>
      key === "all" ||
      level.value !== "contact" ||
      lastSceneData.value?.group == null ||
      (lastSceneData.value.group
        ? ["group", "broadcast", "air"].includes(key)
        : ["private", "direct"].includes(key)),
  ),
);
async function save(confirmed = false) {
  if (stale.value || !draft.dirty || invalidMessage.value) return;
  if (
    !confirmed &&
    effective.value.voice &&
    !(data.value?.overrides.voice ?? data.value?.inherited.voice)
  ) {
    edits.value = true;
    return;
  }
  const key = activeKey.value;
  const body = clone(payload.value);
  saving.value = true;
  try {
    const ok = await action(
      () => api("output_save", { ...body, confirm: confirmed }),
      "已保存，后续回复按新设置处理",
    );
    if (ok && key === activeKey.value) {
      edits.value = false;
      draft.discard();
      reload();
    }
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <div class="stack output-page" :class="{ embedded }">
    <section v-if="!embedded || speech" class="card stack scope-card">
      <div v-if="!embedded" class="row wrap between">
        <div class="row">
          <span class="mini-icon brand"
            ><AudioLines v-if="speech" /><MessagesSquare v-else
          /></span>
          <div>
            <h2 id="output-controls" tabindex="-1">
              {{ speech ? "语音" : "消息" }}
            </h2>
            <p class="fine">{{ target }}</p>
          </div>
        </div>
        <div class="row wrap scope-controls">
          <SearchSelect
            v-model="level"
            :disabled="saving"
            @change="channel = 'all'"
            label="设置范围"
            :options="
              Object.entries(scopeNames).map(([value, title]) => ({
                value,
                title,
                disabled:
                  value !== 'global' &&
                  (!ready || (value === 'adapter' && !platforms.length)),
              }))
            "
          />
          <SearchSelect
            v-if="level === 'adapter'"
            v-model="endpoint"
            label="平台"
            :options="
              platforms.map((p: Row) => ({
                value: p.endpoint,
                title: p.adapter,
                description: p.platform + ' ' + p.account,
              }))
            "
          />
          <AudiencePicker
            v-if="level === 'contact'"
            v-model="contact"
            :caption="data?.label"
            @change="channel = 'all'"
          />
        </div>
      </div>
      <div
        v-if="speech && (level !== 'contact' || contact)"
        class="route-switch"
        role="group"
        aria-label="消息场景"
      >
        <button
          type="button"
          v-for="[key, label] in channels"
          :key="key"
          :aria-pressed="channel === key"
          :disabled="saving"
          @click="channel = key"
        >
          <Layers3 v-if="key === 'all'" />{{ label }}
          <small v-if="lastSceneData?.rates?.[key]">{{
            speech
              ? lastSceneData.rates[key].chance + "%"
              : lastSceneData.rates[key].limit + " 条"
          }}</small>
          <span
            v-if="lastSceneData?.rates?.[key]?.custom"
            aria-label="有覆盖项"
            class="dot"
          ></span>
        </button>
      </div>
    </section>
    <Feedback
      v-if="!currentConfig"
      :loading="loading"
      :error="error"
      empty="选择一个私聊、群聊或成员"
      description="从上方选择对象后，可查看并单独调整它的设置。"
      @retry="reload()"
    />
    <template v-else-if="data">
      <div v-if="stale || draft.restored" class="callout row between wrap">
        <span>{{
          stale
            ? "设置已更新，当前草稿尚未保存。"
            : "已恢复此范围未保存的草稿。"
        }}</span>
        <button class="link" v-if="stale" @click="rebase">
          在新版上继续编辑
        </button>
        <button class="link" @click="reset">放弃草稿</button>
      </div>
      <div class="output-layout">
        <div class="stack form-column">
          <section class="card stack" :key="activeKey">
            <div class="row between wrap">
              <h3>{{ speech ? sceneName + " · 语音设置" : "通用消息设置" }}</h3>
              <span class="row fine muted">
                {{
                  channel === "all"
                    ? "通用规则"
                    : currentOverrides.length
                      ? "已单独设置 " + currentOverrides.length + " 项"
                      : "继承通用设置"
                }}
                <HelpTip
                  :text="
                    speech
                      ? '每个场景可独立设置语音。'
                      : '当前范围统一使用此消息规则，适用于私聊、群聊、主动消息和接话。'
                  "
                />
              </span>
            </div>
            <VoiceSettings v-if="speech" :key="'voice-' + activeKey" />
            <MessageSettings v-else :key="'message-' + activeKey" />
          </section>
          <SaveDock :inline="embedded">
            <ResetButton
              :label="
                level === 'global' && channel === 'all'
                  ? '恢复默认设置'
                  : '恢复继承'
              "
              :title="
                speech
                  ? '恢复当前场景的全部语音设置'
                  : '恢复当前范围的全部消息设置'
              "
              :disabled="!currentOverrides.length || saving"
              @reset="restoreGroup"
            />
            <small v-if="draft.dirty">{{
              "已改 " + fieldNames.length + " 项"
            }}</small>
            <div class="row">
              <button
                v-if="draft.dirty"
                class="link"
                :disabled="!!state.busy"
                @click="reset"
              >
                <Undo2 />撤销
              </button>
              <button
                class="primary"
                :disabled="
                  !draft.dirty ||
                  !!state.busy ||
                  stale ||
                  saving ||
                  invalidMessage
                "
                @click="save()"
              >
                <Check />保存{{ speech ? "语音" : "消息" }}设置
              </button>
            </div>
          </SaveDock>
        </div>
        <div v-if="!embedded" class="stack output-overview">
          <section class="card stack">
            <header class="row between">
              <h3 class="row"><Activity />近七天</h3>
              <HelpTip
                :text="
                  speech
                    ? '统计云栖在所选场景中处理的语音。'
                    : '统计当前范围内全部消息的实际处理与平台提交结果。'
                "
              />
            </header>
            <div class="metric-pair">
              <span
                ><small>{{ speech ? "语音合成" : "处理对话" }}</small
                ><b>{{
                  speech ? data.stats.attempts : data.stats.turns
                }}</b></span
              >
              <span
                ><small>{{ speech ? "提交语音" : "提交消息" }}</small
                ><b>{{ speech ? data.stats.voiced : data.stats.sent }}</b></span
              >
            </div>
            <template v-if="speech">
              <div class="row between">
                <span class="row"><AudioWaveform />语音时长</span
                ><strong
                  >{{ (data.stats.audio_ms / 1000).toFixed(1) }} 秒</strong
                >
              </div>
              <div class="row between">
                <span class="row"><Clock />平均合成耗时</span
                ><strong>{{
                  data.stats.attempts
                    ? (
                        data.stats.synth_ms /
                        data.stats.attempts /
                        1000
                      ).toFixed(2) + " 秒"
                    : "—"
                }}</strong>
              </div>
              <div class="row between" v-if="data.stats.failed">
                <span>合成失败</span><strong>{{ data.stats.failed }}</strong>
              </div>
            </template>
            <template v-else>
              <div class="row between">
                <span>已中断</span><b>{{ data.stats.interrupted }}</b>
              </div>
              <div class="row between">
                <span>结果未知</span><b>{{ data.stats.uncertain }}</b>
              </div>
            </template>
          </section>
          <section
            class="card stack"
            v-if="speech && (data.provider || data.problem)"
          >
            <h3 class="row"><CircleCheck />当前语音服务</h3>
            <strong v-if="data.provider">{{ data.provider }}</strong>
            <p v-else>{{ data.unique ? data.problem : "按会话选择服务" }}</p>
            <small v-if="data.caps?.backend">{{ data.caps.backend }}</small>
          </section>
          <button
            type="button"
            class="link switch-page"
            @click="
              go(speech ? 'messages' : 'speech', {
                contact: scope.contact,
                channel,
                level,
              })
            "
          >
            {{ speech ? "调整分段与发送节奏" : "设置语音服务与概率"
            }}<ChevronRight />
          </button>
        </div>
      </div>
    </template>
  </div>
  <Sheet v-if="edits" title="启用自动语音" center @close="edits = false">
    <p>
      将为「{{ target }}」的「{{
        data?.channels[channel]
      }}」启用此规则。符合条件的文字会发送到已选语音服务，可能产生费用。主动联系与对象语音许可仍需单独开启。
    </p>
    <template #footer
      ><button class="secondary" @click="edits = false">返回</button
      ><button class="primary" :disabled="!!state.busy" @click="save(true)">
        确认启用
      </button></template
    >
  </Sheet>
</template>
<style scoped>
.output-page.embedded .output-layout {
  display: block;
}
.embedded .scope-card,
.embedded .form-column > .card {
  box-shadow: none;
  padding: 0;
  border: none;
}
.embedded .save-line {
  position: sticky;
  bottom: 0;
  margin-bottom: 0;
}
.embedded .route-switch {
  margin-top: 0;
}

.output-page {
  container-type: inline-size;
  container-name: output;
}
.output-layout {
  display: grid;
  align-items: start;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1fr) minmax(260px, 31%);
}
.scope-card {
  gap: 16px;
}
.scope-controls .search-select {
  width: auto;
  min-width: 130px;
}
.scope-controls :deep(.picker) {
  min-width: 175px;
  max-width: 285px;
}
.route-switch {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}
.route-switch button {
  display: inline-flex;
  gap: 7px;
  align-items: center;
  background: var(--subtle);
  min-height: 42px;
  border-radius: 12px;
  padding: 7px 13px;
  font-size: 0.91rem;
  color: var(--muted);
  font-weight: 550;
}
.route-switch button:hover {
  background: var(--hover);
  color: var(--accent);
}
.route-switch button[aria-pressed="true"] {
  background: var(--solid);
  color: var(--on-solid);
}
.route-switch button[aria-pressed="true"] small {
  color: inherit;
}
.route-switch small {
  font-size: 0.8rem;
  font-weight: 500;
}
.route-switch .dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}
.save-line {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 12px 16px;
}
.output-overview {
  min-width: 0;
}
.metric-pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.metric-pair span {
  display: flex;
  flex-direction: column;
  gap: 4px;
  background: var(--subtle);
  padding: 14px 16px;
  border-radius: 14px;
}
.metric-pair b {
  font-size: 1.65rem;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}
.save-line.dirty {
  position: sticky;
  bottom: 14px;
  z-index: 4;
  box-shadow: 0 6px 24px rgb(21 43 111 / 6%);
}
.form-column {
  gap: 12px;
}
.switch-page {
  align-self: center;
}
@container output (max-width:830px) {
  .output-layout {
    grid-template-columns: 1fr;
  }
  .scope-controls {
    width: 100%;
  }
  .scope-controls .search-select,
  .scope-controls :deep(.picker) {
    flex: 1;
  }
  .save-line.dirty {
    bottom: 8px;
    padding: 8px 12px;
  }
}
@container output (max-width:540px) {
  .route-switch {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .route-switch button {
    padding: 7px 9px;
    justify-content: center;
    min-height: 44px;
  }
  .scope-controls :deep(.picker) {
    max-width: none;
    width: 100%;
    min-width: min(100%, 180px);
  }
  .save-line > div {
    margin-left: auto;
  }
}
</style>
