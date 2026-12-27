<script setup lang="ts">
import RolePresets from "../components/RolePresets.vue";
import StudioQuiet from "../components/StudioQuiet.vue";
import { useInteractionDraft } from "../components/useInteractionDraft";
import SettingScope from "../components/SettingScope.vue";
import { computed, ref, watch } from "vue";
import {
  Check,
  RotateCcw,
  Undo2,
  ChevronRight,
  Activity,
  Clock,
  AudioWaveform,
  CircleCheck,
} from "@lucide/vue";
import {
  type Row,
  Passed,
  message,
  api,
  action,
  clone,
  go,
  state,
  ready,
  sync,
  useDraft,
  useLoad,
  focus,
} from "../state";
import {
  effectiveOutput,
  messageIssue,
  outputScope,
  provideOutput,
  voiceFields,
  voiceIssue,
} from "../output";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import MessageSettings from "../components/MessageSettings.vue";
import VoiceSettings from "../components/VoiceSettings.vue";
import HelpTip from "../components/HelpTip.vue";
import DraftReview from "../components/DraftReview.vue";
import SaveDock from "../components/SaveDock.vue";
const props = defineProps<{
  person?: string;
  section?: "messages" | "speech";
  embedded?: boolean;
  initialScene?: string;
}>();
const page = props.section || state.page;
const speech = page === "speech";
const studio = page === "settings";
const level = ref<string>(
  props.person ||
    (ready.value && (state.args.contact || state.args.level === "contact"))
    ? "contact"
    : state.args.level === "adapter" ||
        (!state.args.level && state.args.endpoint)
      ? "adapter"
      : "global",
);
const channel = ref<string>(
  speech
    ? props.embedded
      ? props.initialScene || "all"
      : state.args.channel || "all"
    : "all",
);
const contact = ref<string>(props.person || state.args.contact || "");
const endpoint = ref<string>(state.args.endpoint || "");
const chosen = computed(() =>
  level.value === "adapter"
    ? !!endpoint.value
    : level.value === "contact"
      ? !!contact.value
      : true,
);
const selection = computed(() =>
  outputScope(level.value, endpoint.value, contact.value),
);
const scope = computed(() => ({ ...selection.value, channel: channel.value }));
watch([level, endpoint, contact], () => {
  channel.value = "all";
});
const policy = studio ? useInteractionDraft(scope) : null;
const draft = useDraft();
const currentOverrides = computed(() =>
  Object.keys(draft.form.values || {}).filter(
    (k) => voiceFields.has(k) === speech,
  ),
);
function restoreGroup() {
  for (const key of currentOverrides.value) delete draft.form.values[key];
}
const activeKey = computed(
  () => (speech ? "speech" : "messages") + "|" + JSON.stringify(scope.value),
);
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
    if (!chosen.value) return { select: true };
    return api("output", scope.value, true);
  },
  () => scope.value,
);
const edits = ref(false),
  saving = ref(false);
const lastSceneData = ref<Row>();
const currentConfig = computed(
  () =>
    data.value &&
    !data.value.select &&
    draft.form.values &&
    (!policy || !!policy.data || !policy.loading),
);
// Keep the previous content height while both panels load a new scope.
// The old inputs are removed immediately to avoid editing the wrong target.
const sheet = ref<HTMLElement>();
const heldHeight = ref(0);
const platformLoading = ref(false);
watch(activeKey, () => {
  if (sheet.value) heldHeight.value = sheet.value.offsetHeight;
});
const replacing = computed(
  () =>
    !currentConfig.value &&
    (platformLoading.value ||
      (chosen.value && (loading.value || !!policy?.loading))),
);
const stale = computed(
  () => currentConfig.value && draft.form.revision !== data.value?.revision,
);
const effective = computed(() =>
  effectiveOutput(data.value, draft.form.values),
);
const invalidOutput = computed(
  () =>
    !!(speech ? voiceIssue(effective.value) : messageIssue(effective.value)),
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
defineExpose({ selection, group: computed(() => !!data.value?.group) });

const displaySettings = computed<Row>(() => {
  const info = data.value;
  if (!info?.parents) return info || {};
  const local =
    level.value === "global"
      ? "全局"
      : level.value === "adapter"
        ? "平台"
        : info.member
          ? "群成员"
          : info.group
            ? "本群"
            : "本次私聊";
  const parent =
    level.value === "adapter"
      ? "全局"
      : level.value === "contact"
        ? info.member
          ? "本群"
          : "平台"
        : "";
  const parents = Object.fromEntries(
    Object.entries(info.parents).map(([key, value]) => {
      if (value === "默认" && parent) return [key, parent + " · 默认值"];
      if (channel.value !== "all" && value === local + " · 通用")
        return [key, "通用 · " + local];
      return [key, value];
    }),
  );
  return { ...info, parents };
});
provideOutput(
  page,
  () => displaySettings.value,
  () => payload.value,
);
const target = computed(() =>
  level.value === "adapter"
    ? endpoint.value
    : level.value === "contact"
      ? data.value?.label || "此会话"
      : "全局",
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
const review = ref<InstanceType<typeof DraftReview>>();
const hasPolicy = computed(() => policy?.active && policy.draft.dirty);
const dirty = computed(() => draft.dirty || !!hasPolicy.value);
const blocked = computed(
  () =>
    !!state.busy ||
    !!policy?.loading ||
    loading.value ||
    !!stale.value ||
    !!policy?.stale ||
    !!(
      policy?.active &&
      (!policy.rules?.quiet_start || !policy.rules?.quiet_end)
    ) ||
    saving.value ||
    invalidOutput.value,
);
function undoAll() {
  if (policy?.active) policy.reset();
  reset();
}
async function save(confirmed = false) {
  if (blocked.value || !dirty.value) return;
  if (!confirmed && policy?.presetChanged) {
    review.value?.open();
    return;
  }
  if (
    !confirmed &&
    speech &&
    effective.value.voice &&
    !(data.value?.overrides.voice ?? data.value?.inherited.voice)
  ) {
    edits.value = true;
    return;
  }
  const key = activeKey.value;
  const body = clone(payload.value);
  const sendPolicy = hasPolicy.value;
  let sentOutput = false;
  saving.value = true;
  try {
    await action(
      async () => {
        if (draft.dirty) {
          await api("output_save", { ...body, confirm: confirmed });
          if (key !== activeKey.value) return;
          sentOutput = true;
          draft.discard();
          edits.value = false;
          reload();
        }
        if (sendPolicy && policy) {
          try {
            await policy.save();
          } catch (ex) {
            if (sentOutput && !(ex instanceof Passed))
              throw new Error(
                "消息节奏已保存。互动和勿扰设置仍在草稿中。" + message(ex),
              );
            throw ex;
          }
          policy.draft.discard();
          state.version++;
          await sync();
        }
      },
      studio ? "已保存当前范围的设置" : "已保存，后续回复按新设置处理",
    );
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <div class="output-page" :class="{ embedded }" :inert="saving && !edits">
    <section v-if="!embedded || speech" class="card scope-card">
      <SettingScope
        v-if="!embedded"
        id="output-controls"
        tabindex="-1"
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        :kind="studio ? 'target' : ''"
        :caption="data?.label"
        @loading="platformLoading = $event"
        :disabled="saving || !!(currentConfig && dirty)"
      >
        <UiButton
          :disabled="!currentConfig || !currentOverrides.length || saving"
          class="secondary restore-section"
          :title="
            speech ? '恢复当前场景的全部语音设置' : '恢复当前范围的全部消息设置'
          "
          @click="restoreGroup"
          ><RotateCcw />{{ speech ? "恢复语音" : "恢复分段"
          }}{{
            level === "global" && channel === "all" ? "默认值" : "继承"
          }}</UiButton
        >
      </SettingScope>
      <div
        v-if="speech && chosen"
        v-rail
        class="route-switch"
        role="group"
        aria-label="消息场景"
      >
        <UiButton
          v-for="[key, label] in channels"
          :key="key"
          :aria-pressed="channel === key"
          :disabled="saving || !!(currentConfig && dirty)"
          @click="channel = key"
        >
          {{ label }}
          <small v-if="lastSceneData?.rates?.[key]"
            >{{
              key === channel && currentConfig
                ? effective.chance
                : lastSceneData.rates[key].chance
            }}%</small
          >
          <span
            v-if="lastSceneData?.rates?.[key]?.custom"
            class="dot"
            aria-label="有覆盖项"
          ></span>
        </UiButton>
      </div>
    </section>
    <div
      v-if="!currentConfig"
      class="waiting"
      :style="
        replacing && heldHeight ? { minHeight: heldHeight + 'px' } : undefined
      "
    >
      <Feedback
        :loading="replacing"
        :error="error"
        :empty="
          level === 'adapter' ? '选择一个平台实例' : '选择一个私聊、群聊或成员'
        "
        :description="
          level === 'adapter'
            ? '平台设置对使用此实例的所有角色生效。'
            : '从上方选择对象后，可查看并单独调整它的设置。'
        "
        @retry="reload()"
      />
    </div>
    <div v-else-if="data" ref="sheet" class="output-snapshot">
      <div
        v-if="
          stale ||
          draft.restored ||
          policy?.stale ||
          (policy?.active && policy.draft.restored)
        "
        class="callout row between wrap"
      >
        <span>{{
          stale || policy?.stale
            ? "设置已更新，当前草稿尚未保存。"
            : "已恢复此范围未保存的草稿。"
        }}</span>
        <UiButton class="link" v-if="stale" @click="rebase"
          >将消息改动合并到新版</UiButton
        >
        <UiButton class="link" v-if="policy?.stale" @click="policy.reset()"
          >使用最新互动策略</UiButton
        >
        <UiButton class="link" @click="undoAll">放弃草稿</UiButton>
      </div>
      <Feedback
        v-if="policy && !policy.active && (policy.error || policy.loading)"
        :loading="policy.loading"
        :error="policy.error"
        @retry="policy.reload()"
      />
      <RolePresets
        v-if="policy?.active && policy.config && policy.data"
        :key="activeKey"
        :config="policy.config"
        :source="policy.source"
        :defaults="policy.parent"
        :pins="policy.pins"
        :form="policy.draft.form"
        :data="policy.data"
        :global="policy.global"
        :session="policy.individual"
        :auto-plan="
          policy.global
            ? policy.draft.form.auto_plan
            : state.host.preferences?.auto_plan
        "
        @apply="policy.setPreset"
      />
      <template v-if="speech">
        <div class="voice-layout">
          <VoiceSettings
            :key="activeKey"
            :embedded="embedded"
            :scene="sceneName"
            :overrides-count="currentOverrides.length"
          />
        </div>
      </template>
      <MessageSettings
        v-else
        :key="activeKey"
        :embedded="embedded"
        :studio="studio"
      >
        <StudioQuiet
          v-if="policy?.active && policy.rules"
          :policy="policy"
          :level="level"
          :contact="contact"
          :endpoint="endpoint"
        />
      </MessageSettings>
      <div
        v-if="!embedded && !studio"
        class="output-overview"
        :class="{ speech }"
      >
        <section class="card weekly">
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
              ><strong>{{ (data.stats.audio_ms / 1000).toFixed(1) }} 秒</strong>
            </div>
            <div class="row between">
              <span class="row"><Clock />平均合成耗时</span
              ><strong>{{
                data.stats.attempts
                  ? (data.stats.synth_ms / data.stats.attempts / 1000).toFixed(
                      2,
                    ) + " 秒"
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
          class="card stack provider-card"
          v-if="speech && (data.provider || data.problem)"
        >
          <h3 class="row"><CircleCheck />已保存的语音服务</h3>
          <strong v-if="data.provider">{{ data.provider }}</strong>
          <p v-else>{{ data.unique ? data.problem : "按会话选择服务" }}</p>
          <small v-if="data.caps?.backend">{{ data.caps.backend }}</small>
        </section>
        <UiButton
          type="button"
          class="link switch-page"
          @click="go(speech ? 'messages' : 'speech', scope)"
        >
          {{ speech ? "调整分段与发送节奏" : "设置语音服务与概率"
          }}<ChevronRight />
        </UiButton>
      </div>
      <SaveDock v-if="dirty || embedded" :inline="embedded" :dirty="!!dirty">
        <small v-if="dirty && (!embedded || speech)" class="dock-tip"
          >保存或撤销后可切换{{
            embedded ? "场景" : speech ? "范围和场景" : "范围"
          }}</small
        >
        <UiButton
          v-if="embedded"
          class="link"
          :disabled="!currentOverrides.length || saving"
          @click="restoreGroup"
          ><RotateCcw />恢复继承</UiButton
        >
        <DraftReview
          v-if="dirty"
          ref="review"
          :draft="draft"
          :inherited="data.inherited"
          :additional="policy?.changes"
          :scope="
            target +
            ' · ' +
            (speech ? sceneName + '语音' : studio ? '常用设置' : '消息分段')
          "
          :invalid="blocked"
          @save="save(!!policy?.presetChanged)"
        >
          <div v-if="policy?.presetChanged" class="callout warn">
            {{ policy.global ? "全局调整将同步到仍在继承的平台与会话。" : "" }}
            {{
              policy.config.proactive_delivery &&
              !policy.source.proactive_delivery
                ? "保存后将开启主动消息。"
                : ""
            }}
            启用模型任务可能产生费用。关闭自动学习或分析后停止新增，已有待审内容会保留。
          </div>
        </DraftReview>
        <div class="row">
          <UiButton
            v-if="dirty"
            class="link"
            :disabled="!!state.busy"
            @click="undoAll"
            ><Undo2 />撤销</UiButton
          >
          <UiButton
            class="primary"
            :disabled="blocked || !dirty"
            v-check-dates
            @click="save()"
          >
            <Check />{{
              studio
                ? policy?.presetChanged
                  ? "检查并保存"
                  : "保存生效"
                : speech
                  ? "保存语音设置"
                  : "保存消息设置"
            }}
          </UiButton>
        </div>
      </SaveDock>
    </div>
  </div>
  <Sheet v-if="edits" title="启用自动语音" center @close="edits = false">
    <p>
      将为「{{ target }}」的「{{
        data?.channels[channel]
      }}」启用此规则。符合条件的文字会发送到已选语音服务，可能产生费用。主动联系与对象语音许可仍需单独开启。
    </p>
    <template #footer
      ><UiButton class="secondary" @click="edits = false">返回</UiButton
      ><UiButton class="primary" :disabled="!!state.busy" @click="save(true)">
        确认启用
      </UiButton></template
    >
  </Sheet>
</template>
<style scoped>
.output-page {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--gap);
  container: output/inline-size;
}
.scope-card {
  display: grid;
  gap: 14px;
  padding-block: 14px;
}
.output-snapshot {
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1fr);
}
.waiting {
  min-width: 0;
}
.dock-tip {
  font-size: 12px;
  color: var(--muted);
  margin-inline: 5px;
}
@media (max-width: 760px) {
  .dock-tip {
    flex-basis: 100%;
    text-align: center;
  }
  .output-snapshot:has(.dock-tip) {
    padding-bottom: 20px;
  }
}
.route-switch {
  display: flex;
  max-width: 100%;
  gap: 2px;
  align-items: center;
  border-radius: 999px;
  background: var(--subtle);
  padding: 4px;
  border: 1px solid var(--line);
  min-width: 0;
}
.route-switch button {
  border-radius: 999px;
  color: var(--muted);
  font-size: 14px;
  padding: 7px clamp(12px, 1.45vw, 21px);
  min-height: 36px;
  font-weight: 580;
  white-space: nowrap;
  position: relative;
}
.route-switch button[aria-pressed="true"],
.route-switch button:hover {
  background: var(--surface);
  color: var(--brand);
  font-weight: 650;
}
.route-switch button:disabled,
.scope-card :deep(.setting-scope .segmented button:disabled),
.scope-card :deep(.setting-scope .selectlike:disabled) {
  opacity: 0.84;
}
.restore-section {
  min-width: calc(7em + 49px);
  margin-left: auto;
  min-height: 36px;
  font-size: 13px;
  padding: 7px 12px;
  border-radius: 12px;
}
.restore-section:disabled {
  opacity: 0.72;
}
.restore-section svg {
  width: 14px;
  height: 14px;
}
.route-switch {
  justify-self: start;
  border-radius: 20px;
  background: none;
  gap: 6px;
  padding: 0;
  border: 0;
  flex-wrap: wrap;
  --paint: var(--tint);
}
.route-switch button {
  font-size: 13px;
  gap: 6px;
  padding-inline: 14px;
  min-height: 38px;
  background: var(--subtle);
}
.route-switch small {
  font-size: 12px;
  color: inherit;
}
.route-switch .dot {
  width: 5px;
  height: 5px;
  background: var(--berry);
  border-radius: 50%;
}
.route-switch button[aria-pressed="true"] {
  background: var(--tint);
}
.embedded .scope-card {
  border: none;
  box-shadow: none;
  padding: 0;
  background: transparent;
}
.output-overview {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr);
  align-items: start;
}
.output-overview.speech:has(.provider-card) {
  grid-template-columns: minmax(0, 2fr) minmax(184px, 1fr);
}
.weekly {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px 26px;
  padding-block: 20px;
}
.weekly header h3 {
  font-size: 15px;
  gap: 6px;
}
.weekly header svg {
  width: 18px;
  height: 18px;
  color: var(--brand);
}
.weekly > div.row,
.metric-pair span {
  display: grid;
  align-items: start;
  justify-items: start;
  gap: 2px;
}
.weekly .row .row,
.weekly small {
  color: var(--muted);
  font-size: 13px;
  gap: 5px;
}
.weekly .row .row svg {
  height: 15px;
  width: 15px;
}
.weekly > div.row {
  flex: auto;
  font-size: 13px;
  color: var(--muted);
}
.weekly b,
.weekly strong {
  font-variant-numeric: tabular-nums;
  color: var(--ink);
  font-size: 18px;
  line-height: 1.4;
}
.metric-pair {
  display: contents;
}
.metric-pair span {
  flex: auto;
}
.switch-page {
  justify-self: center;
  grid-column: 1/-1;
}
.provider-card {
  gap: 5px;
  padding-block: 18px;
}
.provider-card h3 {
  color: var(--muted);
  font-size: 13px;
  gap: 7px;
}
.provider-card svg {
  color: var(--ok);
  width: 17px;
}
.provider-card p {
  margin: 0;
}
@container output (max-width:900px) {
  .route-switch {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    width: 100%;
    border-radius: 18px;
  }
  .output-overview.speech:has(.provider-card) {
    grid-template-columns: minmax(0, 1fr);
  }
}
@container output (max-width:690px) {
  .restore-section {
    order: 1;
    min-height: 33px;
    padding-inline: 10px;
    font-size: 12px;
  }
  .weekly {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 11px;
  }
  .weekly header {
    grid-column: 1/-1;
    justify-content: start;
  }
  .weekly > div.row,
  .metric-pair span {
    background: var(--subtle);
    padding: 10px;
    border-radius: 14px;
  }
}
@container output (max-width:595px) {
  .scope-card :deep(.setting-scope > strong),
  .restore-section {
    order: -1;
  }
  .scope-card :deep(.setting-scope .segmented),
  .scope-card :deep(.setting-scope .target) {
    flex: 1 1 100%;
    max-width: none;
  }
  .scope-card :deep(.setting-scope .segmented button) {
    flex: 1;
  }
}
@container output (max-width:488px) {
  .route-switch {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 5px;
  }
  .route-switch button {
    font-size: 12px;
    min-height: 40px;
    padding-inline: 4px;
    gap: 4px;
  }
  .restore-section {
    padding-inline: 8px;
    gap: 5px;
  }
}
</style>
