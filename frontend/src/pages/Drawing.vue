<script setup lang="ts">
import { creativeTargets } from "../creativeTargets";
import CreativeSearch from "../components/CreativeSearch.vue";
import CreativeSettings from "../components/CreativeSettings.vue";
import DrawingLimits from "../components/DrawingLimits.vue";
import HelpTip from "../components/HelpTip.vue";
import InheritedField from "../components/InheritedField.vue";
import ResetButton from "../components/ResetButton.vue";
import SearchSelect from "../components/SearchSelect.vue";
import Toggle from "../components/Toggle.vue";
import { computed, ref, watch } from "vue";
import {
  Save,
  Brush,
  Check,
  ShieldCheck,
  ServerCog,
  Images,
  Gauge,
  Palette,
  ChevronDown,
  Image as Picture,
  Trash2,
  Undo2,
  SlidersHorizontal,
} from "@lucide/vue";
import {
  api,
  action,
  focus,
  state,
  useLoad,
  useDraft,
  go,
  type Row,
} from "../state";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import DraftReview from "../components/DraftReview.vue";
import SaveDock from "../components/SaveDock.vue";
const { data, error, loading, reload } = useLoad(() =>
  api("drawing", {}, true),
);
type SaveSection = {
  review: Row;
  dirty: boolean;
  invalid: boolean;
  resettable: boolean;
  reset: () => void;
  revert: () => void;
  save: () => Promise<boolean>;
};
const creative = ref<
  SaveSection & {
    jump: (id: string) => void;
    styleDirty: boolean;
    quotaDirty: boolean;
    quotaInvalid: boolean;
  }
>();
const limits = ref<SaveSection>();
const d = useDraft(),
  settings = computed<Row>(() => d.form.settings);
const key = ref(""),
  keyBase = ref(""),
  clear = ref(false),
  confirm = ref(false),
  advanced = ref<Row>(),
  result = ref("");
const changed = computed(() => d.dirty || key.value !== "" || clear.value);
const defaults = computed<Row>(() => data.value?.defaults || {});
const isDefault = (fields: Row) =>
  Object.keys(fields).every((k) => fields[k] === defaults.value[k]);
const endpoint = computed(
  () => settings.value?.base?.replace(/\/+$/, "") || "",
);
const endpointChanged = computed(
  () => data.value?.settings.base !== endpoint.value,
);
const staleKey = computed(
  () => !!key.value && keyBase.value !== endpoint.value,
);
watch(
  key,
  (value) => {
    keyBase.value = value ? endpoint.value : "";
    if (value) clear.value = false;
  },
  { flush: "sync" },
);
const presets: {
  key: "size" | "quality";
  title: string;
  max: number;
  placeholder: string;
  choices: Record<string, string>;
}[] = [
  {
    key: "size",
    title: "尺寸",
    max: 12,
    placeholder: "如 1024×1024",
    choices: {
      "": "服务默认",
      auto: "自动（auto）",
      "1024x1024": "1024 × 1024",
      "1536x1024": "1536 × 1024",
      "1024x1536": "1024 × 1536",
      "512x512": "512 × 512",
      "256x256": "256 × 256",
      "1792x1024": "1792 × 1024",
      "1024x1792": "1024 × 1792",
      __custom__: "自定义",
    },
  },
  {
    key: "quality",
    title: "质量",
    max: 120,
    placeholder: "输入服务支持的质量参数",
    choices: {
      "": "服务默认",
      auto: "自动（auto）",
      high: "高（high）",
      medium: "中（medium）",
      low: "低（low）",
      standard: "标准（standard）",
      hd: "高清（hd）",
      __custom__: "自定义",
    },
  },
];
const customFields = ref<Record<string, boolean>>({});
const selections = computed(() =>
  Object.fromEntries(
    presets.map((item) => [
      item.key,
      customFields.value[item.key] ||
      !Object.hasOwn(item.choices, settings.value?.[item.key])
        ? "__custom__"
        : settings.value[item.key],
    ]),
  ),
);
const formats = [
  {
    key: "format",
    title: "输出格式",
    choices: { "": "服务默认", png: "PNG", webp: "WebP", jpeg: "JPEG" },
  },
  {
    key: "response",
    title: "返回方式",
    choices: { "": "服务默认", b64_json: "Base64 JSON", url: "HTTPS 图片地址" },
  },
  {
    key: "background",
    title: "背景",
    choices: {
      "": "服务默认",
      auto: "自动",
      opaque: "不透明",
      transparent: "透明",
    },
  },
] as const;
const advancedFields = [
  { key: "generation_path", title: "生成路径" },
  { key: "edit_path", title: "编辑路径" },
];
const duplicate = computed(
  () =>
    !!settings.value?.fallback &&
    settings.value.model === settings.value.fallback,
);
const attempts = computed<number | "">({
  get: () => settings.value?.attempts ?? "",
  set: (n) => (settings.value.attempts = n === "" ? null : n),
});
const invalidAttempts = computed(
  () =>
    attempts.value !== "" &&
    (!Number.isInteger(attempts.value) ||
      attempts.value < 1 ||
      attempts.value > 10),
);
const normalizedSize = computed(
  () => settings.value?.size?.trim().replace(/\s*[×Xx]\s*/g, "x") || "",
);
const invalidSize = computed(
  () => !/^(?:auto|\d{2,4}x\d{2,4})?$/.test(normalizedSize.value),
);
const invalid = computed(
  () =>
    duplicate.value ||
    invalidAttempts.value ||
    invalidSize.value ||
    staleKey.value ||
    !Number.isInteger(settings.value?.count) ||
    settings.value.count < 1 ||
    settings.value.count > 4,
);
function reset(fresh = true) {
  if (!data.value) return;
  key.value = "";
  advanced.value = undefined;
  result.value = "";
  clear.value = false;
  confirm.value = false;
  customFields.value = {};
  d.open(
    "image-settings",
    { revision: data.value.revision, settings: data.value.settings },
    fresh,
  );
}
watch(data, (x, previous) => {
  if (x && x.revision !== previous?.revision) reset(false);
});
function saveService() {
  return action(async () => {
    settings.value.size = normalizedSize.value;
    const updated = await api("drawing_save", {
      ...d.form,
      ...(clear.value || key.value
        ? { secret: clear.value ? "" : key.value }
        : {}),
    });
    key.value = "";
    clear.value = false;
    d.discard();
    confirm.value = false;
    data.value = updated;
    state.version++;
  }, "已保存绘图服务");
}
const pendingChanges = computed(
  () => !!(changed.value || creative.value?.dirty || limits.value?.dirty),
);
const invalidChanges = computed(
  () =>
    (changed.value && invalid.value) ||
    (creative.value?.dirty && creative.value.invalid) ||
    (limits.value?.dirty && limits.value.invalid),
);
const review = computed(() => {
  const tags: Record<string, string> = {
    base: "基础地址",
    model: "主模型",
    fallback: "备选模型",
    attempts: "最多尝试次数",
    size: "尺寸",
    quality: "质量",
    format: "输出格式",
    response: "返回方式",
    timeout: "超时时间",
    background: "背景",
    count: "每次张数",
    multi: "多张参考图",
    generation_path: "生成路径",
    edit_path: "编辑路径",
  };
  function fields(side: "original" | "form") {
    const result: Row = {
      ...creative.value?.review?.[side],
      ...(limits.value?.dirty ? limits.value.review[side] : {}),
    };
    if (changed.value) {
      const settings = d[side].settings;
      const service: Row = Object.fromEntries(
        Object.entries(tags).map(([key, title]) => [title, settings?.[key]]),
      );
      if (
        key.value ||
        clear.value ||
        (data.value?.key_set && endpointChanged.value)
      ) {
        service["服务端密钥"] =
          side === "original"
            ? data.value?.key_set
              ? "已配置"
              : "未配置"
            : key.value
              ? "替换为新密钥"
              : "清除密钥";
      }
      result["全局绘图服务"] = service;
    }
    return result;
  }
  return { original: fields("original"), form: fields("form") };
});
const canReset = computed(
  () =>
    !!(
      (settings.value && !isDefault(settings.value)) ||
      creative.value?.resettable ||
      limits.value?.resettable
    ),
);
function defaultsAll() {
  if (settings.value) {
    Object.assign(settings.value, defaults.value);
    customFields.value = {};
  }
  if (creative.value?.resettable) creative.value.reset();
  if (limits.value?.resettable) limits.value.reset();
}
function revertAll() {
  if (changed.value) reset();
  if (creative.value?.dirty) creative.value.revert();
  if (limits.value?.dirty) limits.value.revert();
}
async function saveAll() {
  if (state.busy || invalidChanges.value || !pendingChanges.value) return;
  if (
    changed.value &&
    data.value?.key_set &&
    !confirm.value &&
    (key.value || clear.value || endpointChanged.value)
  ) {
    confirm.value = true;
    return;
  }
  // Different services own separate revisions. Commit each modified section
  // once; a failed section keeps its own draft for the next attempt.
  if (creative.value?.dirty && !(await creative.value.save())) return;
  if (changed.value && !(await saveService())) return;
  if (limits.value?.dirty) await limits.value.save();
}
function check() {
  action(async () => {
    result.value = (await api("drawing_check")).message;
  });
}
function areaFor(id: string) {
  const section = creativeTargets.drawing.find(
    (item) => item.value === id,
  )?.group;
  return section === "绘图与形象"
    ? "style"
    : section === "额度与用量"
      ? "limits"
      : "connection";
}
const group = ref(areaFor(state.args.focus));
function jump(id: string) {
  group.value = areaFor(id);
  if (group.value !== "connection" && creative.value) creative.value.jump(id);
  else focus(id);
}
const areas = computed(() => [
  {
    id: "connection",
    label: "服务与出图",
    icon: ServerCog,
    dirty: changed.value,
    error: changed.value && invalid.value,
  },
  {
    id: "style",
    label: "绘图与形象",
    icon: Palette,
    dirty: creative.value?.styleDirty,
    error:
      creative.value?.styleDirty &&
      creative.value.invalid &&
      !creative.value.quotaInvalid,
  },
  {
    id: "limits",
    label: "额度与用量",
    icon: Gauge,
    dirty: limits.value?.dirty || creative.value?.quotaDirty,
    error:
      (limits.value?.dirty && limits.value.invalid) ||
      creative.value?.quotaInvalid,
  },
]);
const sizes = [
  { label: "方形", value: "1024x1024", ratio: 1 },
  { label: "横图", value: "1536x1024", ratio: 1.5 },
  { label: "竖图", value: "1024x1536", ratio: 2 / 3 },
];
const aspect = computed(() => {
  const [w, h] = normalizedSize.value.split("x").map(Number);
  return w && h && !invalidSize.value ? Math.min(3, Math.max(0.35, w / h)) : 1;
});
</script>
<template>
  <div class="draw-tools">
    <div
      class="segmented draw-nav"
      role="group"
      aria-label="绘图设置分组"
      v-rail
    >
      <UiButton
        type="button"
        v-for="area in areas"
        :key="area.id"
        :class="{ active: group === area.id }"
        :aria-pressed="group === area.id"
        @click="group = area.id"
      >
        <component :is="area.icon" />{{ area.label }}
        <span
          v-if="area.dirty"
          class="changed-dot"
          :class="{ error: area.error }"
          role="img"
          :aria-label="area.error ? '有待修正的设置' : '有修改'"
        />
      </UiButton>
    </div>
    <CreativeSearch page="drawing" @jump="jump" />
  </div>
  <div class="drawing-layout">
    <div class="setting-groups">
      <div v-show="group !== 'connection'" class="draw-panel">
        <CreativeSettings
          ref="creative"
          mode="draw"
          :quota-view="group === 'limits'"
          :global-quota-dirty="limits?.dirty"
        >
          <template
            #limits="{ level, contact, values, parent, invalid: localInvalid }"
          >
            <DrawingLimits
              ref="limits"
              :meter="data?.quota_usage"
              :level="level"
              :contact="contact"
              :local="values"
              :local-invalid="localInvalid"
              :parent="parent"
            />
          </template>
        </CreativeSettings>
      </div>
      <div v-show="group === 'connection'" class="draw-panel stack">
        <Feedback
          v-if="!data || !settings"
          :loading="loading"
          :error="error"
          @retry="reload"
        />
        <template v-else
          ><section class="card stack connection">
            <div class="row between wrap">
              <h2 class="row">
                <ServerCog /> 绘图服务配置
                <span class="badge global-badge">全局共用</span
                ><HelpTip
                  label="绘图接口"
                  text="所有平台和会话共用此服务、密钥和出图规格。使用兼容 OpenAI Images 的接口，留空的可选参数由服务商决定。"
                />
              </h2>
              <div class="row">
                <ResetButton
                  group
                  label="恢复默认"
                  title="恢复默认绘图服务设置"
                  v-if="!isDefault(settings)"
                  @reset="
                    Object.assign(settings, defaults);
                    customFields = {};
                  "
                />
                <span :class="['badge', data.complete ? 'good' : 'warm']">{{
                  data.complete ? "已配置" : "待配置"
                }}</span>
              </div>
            </div>
            <p v-if="d.restored" class="callout">
              已恢复输入。密钥需要重新填写。<UiButton
                class="link"
                @click="reset()"
              >
                放弃草稿
              </UiButton>
            </p>
            <div class="field">
              <div class="row between">
                <span
                  ><label for="image-base">基础地址</label
                  ><HelpTip
                    label="基础地址格式"
                    text="填写可信服务的 Base URL。密钥和操作路径分别填写。" /></span
                ><ResetButton
                  label="基础地址"
                  :disabled="settings.base === defaults.base"
                  @reset="settings.base = defaults.base"
                />
              </div>
              <UiInput
                id="image-base"
                type="url"
                v-model.trim="settings.base"
                maxlength="350"
                placeholder="https://api.openai.com/v1"
                autocomplete="off"
                spellcheck="false"
              />
            </div>
            <div class="field" id="image-secret" tabindex="-1">
              <label for="image-secret-input">服务端密钥</label>
              <div class="row">
                <UiInput
                  id="image-secret-input"
                  class="grow"
                  type="password"
                  autocomplete="new-password"
                  v-model="key"
                  :disabled="!settings.base && !key"
                  :aria-invalid="staleKey"
                  maxlength="2048"
                  :placeholder="
                    clear
                      ? '已清空，保存后生效'
                      : !settings.base
                        ? '先填写基础地址'
                        : data.key_set && !endpointChanged
                          ? '已保存，留空保留原密钥'
                          : '填写当前地址的密钥'
                  "
                />
                <UiButton
                  v-if="data.key_set || key || clear"
                  class="secondary"
                  :title="clear ? '撤销清空密钥' : '清空密钥'"
                  :disabled="!!state.busy"
                  @click="
                    clear
                      ? (clear = false)
                      : ((key = ''), (clear = !!data.key_set))
                  "
                >
                  <Undo2 v-if="clear" /><Trash2 v-else />{{
                    clear ? "撤销" : "清空"
                  }}
                </UiButton>
              </div>
            </div>
            <div v-if="staleKey" class="row between wrap" role="alert">
              <small class="danger-text"
                >地址已变更，请重新填写对应密钥。</small
              >
              <UiButton class="link" @click="key = ''">清空输入</UiButton>
            </div>
            <div class="fields">
              <div class="field">
                <div class="row between">
                  <label for="drawing-main">主模型</label>
                  <ResetButton
                    label="绘图主模型"
                    :disabled="settings.model === defaults.model"
                    @reset="settings.model = defaults.model"
                  />
                </div>
                <UiInput
                  id="drawing-main"
                  v-model.trim="settings.model"
                  maxlength="120"
                  autocomplete="off"
                  spellcheck="false"
                  placeholder="绘图模型名称"
                />
              </div>
              <div class="field">
                <div class="row between">
                  <span>
                    <label for="drawing-fallback">备选模型</label>
                    <HelpTip
                      label="备选绘图模型"
                      text="使用同一服务地址和密钥。主模型不可用或尝试次数用完时切换，留空则停用备选。"
                    /> </span
                  ><ResetButton
                    label="备选绘图模型"
                    :disabled="settings.fallback === defaults.fallback"
                    @reset="settings.fallback = defaults.fallback"
                  />
                </div>
                <UiInput
                  id="drawing-fallback"
                  v-model.trim="settings.fallback"
                  maxlength="120"
                  autocomplete="off"
                  spellcheck="false"
                  :aria-invalid="duplicate"
                  placeholder="可选，填写同一服务的模型名称"
                />
                <small v-if="duplicate" role="alert" class="danger-text"
                  >备选模型与主模型重复</small
                >
              </div>
            </div>
            <details
              class="attempts"
              id="drawing-attempts"
              tabindex="-1"
              :open="invalidAttempts"
            >
              <summary>
                失败重试
                <small
                  >每个模型最多
                  {{ attempts || data.inherited_attempts }} 次</small
                ><ChevronDown />
              </summary>
              <InheritedField
                title="每个模型最多尝试"
                help="包含首次请求。遇到 404 等错误直接切换备选。提交后结果未确认或图片下载失败时，停止重试以免重复计费。"
                :custom="attempts !== ''"
                :source="
                  attempts === ''
                    ? '继承模型设置 · ' + data.inherited_attempts + ' 次'
                    : '单独设置'
                "
                @reset="attempts = ''"
              >
                <div class="row">
                  <UiInput
                    v-model.number="attempts"
                    aria-label="绘图模型最多尝试次数"
                    type="number"
                    inputmode="numeric"
                    min="1"
                    max="10"
                    step="1"
                    :placeholder="String(data.inherited_attempts)"
                    :aria-invalid="invalidAttempts"
                  />
                  <span>次</span>
                </div>
                <small v-if="invalidAttempts" role="alert" class="danger-text"
                  >请输入 1 到 10 之间的整数</small
                >
              </InheritedField>
            </details>
          </section>
          <section class="card stack output-parameters">
            <h2 class="row"><Picture />出图规格</h2>
            <div class="shape-options" role="group" aria-label="快捷画幅">
              <UiButton
                v-for="size in sizes"
                :key="size.value"
                type="button"
                :aria-pressed="normalizedSize === size.value"
                @click="
                  settings.size = size.value;
                  customFields.size = false;
                "
              >
                <span
                  :style="{
                    aspectRatio: size.ratio,
                    height: size.ratio > 1 ? '17px' : '23px',
                  }"
                ></span>
                {{ size.label }}
              </UiButton>
            </div>
            <div class="fields">
              <div
                class="field"
                tabindex="-1"
                :id="'image-' + item.key"
                v-for="item in presets"
                :key="item.key"
              >
                <div class="row between">
                  <span>{{ item.title }}</span>
                  <ResetButton
                    :label="item.title"
                    :disabled="settings[item.key] === defaults[item.key]"
                    @reset="
                      settings[item.key] = defaults[item.key];
                      customFields[item.key] = false;
                    "
                  />
                </div>
                <SearchSelect
                  :model-value="selections[item.key]"
                  :label="item.title"
                  :options="item.choices"
                  @update:model-value="
                    (value) => {
                      customFields[item.key] = value === '__custom__';
                      if (value !== '__custom__') settings[item.key] = value;
                    }
                  "
                />
                <UiInput
                  v-if="selections[item.key] === '__custom__'"
                  v-model.trim="settings[item.key]"
                  :aria-label="'自定义' + item.title"
                  :aria-invalid="item.key === 'size' && invalidSize"
                  :maxlength="item.max"
                  :placeholder="item.placeholder"
                />
                <small
                  v-if="item.key === 'size' && invalidSize"
                  role="alert"
                  class="danger-text"
                  >请输入有效尺寸，例如 1024×1024 或 auto</small
                >
              </div>
              <div
                class="field"
                tabindex="-1"
                :id="'image-' + item.key"
                v-for="item in formats"
                :key="item.key"
              >
                <div class="row between">
                  <span>{{ item.title }}</span>
                  <ResetButton
                    :label="item.title"
                    :disabled="settings[item.key] === defaults[item.key]"
                    @reset="settings[item.key] = defaults[item.key]"
                  />
                </div>
                <SearchSelect
                  v-model="settings[item.key]"
                  :label="item.title"
                  :options="item.choices"
                />
              </div>
              <div class="field">
                <div class="row between">
                  <label for="image-count">每次张数</label>
                  <ResetButton
                    label="每次张数"
                    :disabled="settings.count === defaults.count"
                    @reset="settings.count = defaults.count"
                  />
                </div>
                <UiInput
                  id="image-count"
                  v-model.number="settings.count"
                  min="1"
                  max="4"
                  type="number"
                />
              </div>
            </div>
            <div class="row wrap between">
              <UiButton
                class="secondary"
                id="drawing-advanced"
                @click="
                  advanced = {
                    generation_path: settings.generation_path,
                    edit_path: settings.edit_path,
                    timeout: settings.timeout,
                    multi: settings.multi,
                  }
                "
              >
                <SlidersHorizontal />高级设置
              </UiButton>
              <small
                >{{ settings.timeout }} 秒超时 ·
                {{ settings.multi ? "支持多张参考图" : "单张参考图" }}</small
              >
            </div>
            <Sheet
              v-if="advanced"
              title="绘图高级设置"
              center
              @close="advanced = undefined"
            >
              <div class="stack">
                <div
                  class="field"
                  v-for="item in advancedFields"
                  :key="item.key"
                >
                  <div class="row between">
                    <label :for="'image-' + item.key">{{ item.title }}</label>
                    <ResetButton
                      :label="item.title"
                      :disabled="advanced[item.key] === defaults[item.key]"
                      @reset="advanced[item.key] = defaults[item.key]"
                    />
                  </div>
                  <UiInput
                    :id="'image-' + item.key"
                    v-model.trim="advanced[item.key]"
                    maxlength="100"
                  />
                </div>
                <div class="field">
                  <div class="row between">
                    <label for="image-timeout">超时（15 至 420 秒）</label>
                    <ResetButton
                      label="绘图超时"
                      :disabled="advanced.timeout === defaults.timeout"
                      @reset="advanced.timeout = defaults.timeout"
                    />
                  </div>
                  <UiInput
                    id="image-timeout"
                    type="number"
                    min="15"
                    max="420"
                    v-model.number="advanced.timeout"
                  />
                </div>
                <div class="row between">
                  <span>多张参考图</span>
                  <div class="row">
                    <Toggle v-model="advanced.multi" label="多张参考图" />
                    <ResetButton
                      label="多张参考图"
                      :disabled="advanced.multi === defaults.multi"
                      @reset="advanced.multi = defaults.multi"
                    />
                  </div>
                </div>
              </div>
              <template #footer>
                <UiButton class="secondary" @click="advanced = undefined">
                  取消
                </UiButton>
                <UiButton
                  class="primary"
                  :disabled="
                    !Number.isInteger(advanced.timeout) ||
                    advanced.timeout < 15 ||
                    advanced.timeout > 420
                  "
                  @click="
                    Object.assign(settings, advanced);
                    advanced = undefined;
                  "
                >
                  应用到草稿
                </UiButton>
              </template>
            </Sheet>
          </section>
        </template>
      </div>
    </div>
    <aside
      v-if="data && settings"
      class="card draw-aside stack"
      aria-label="绘图检查范围"
    >
      <div class="image-preview">
        <div
          class="paper-stack"
          :class="{ transparent: settings.background === 'transparent' }"
          :style="{
            aspectRatio: aspect,
            width: Math.min(1, aspect) * 116 + 'px',
          }"
        >
          <span class="landscape" aria-hidden="true"><i></i><b></b></span>
        </div>
        <strong>{{
          normalizedSize && normalizedSize !== "auto" && !invalidSize
            ? normalizedSize.replace("x", " × ")
            : "服务默认尺寸"
        }}</strong>
        <small
          >{{
            settings.format ? settings.format.toUpperCase() : "服务默认格式"
          }}
          · {{ settings.count || "—" }} 张</small
        >
      </div>
      <h2 class="row">
        <ShieldCheck />检查服务<HelpTip
          label="检查范围"
          text="本地检查地址、模型和密钥状态。实际绘图时才会连接服务商。"
        />
      </h2>
      <div class="readiness">
        <div
          v-for="item in [
            {
              name: '服务地址',
              value: data.settings?.base ? '已填写' : '未填写',
              done: !!data.settings?.base,
            },
            {
              name: '密钥',
              value: data.key_set ? '已保存' : '未填写',
              done: !!data.key_set,
            },
            {
              name: '主模型',
              value: data.settings?.model || '未填写',
              done: !!data.settings?.model,
            },
          ]"
          :key="item.name"
        >
          <span>{{ item.name }}</span><strong
            class="truncate"
            :class="{ ok: item.done }"
            :title="item.value"
            >{{ item.value }}</strong
          >
        </div>
      </div>
      <UiButton
        class="secondary"
        id="drawing-check"
        @click="check"
        :disabled="changed || !!state.busy"
      >
        <Check />检查配置
      </UiButton>
      <div v-if="result && !changed" class="callout ok">{{ result }}</div>
      <UiButton
        class="primary"
        @click="go('works', { draw: true })"
        :disabled="changed || !data.complete || !!state.busy"
      >
        <Brush />前往绘图
      </UiButton>
      <UiButton class="secondary" @click="go('works', { tab: 'works' })">
        <Images />查看作品库
      </UiButton>
      <small v-if="pendingChanges" class="warm-text"
        >有未保存的更改，检查结果以已保存的配置为准。</small
      >
      <small v-else>绘图按服务商标准计费。</small>
    </aside>
  </div>
  <SaveDock :dirty="!!pendingChanges">
    <DraftReview
      v-if="pendingChanges"
      :draft="review"
      :invalid="!!invalidChanges || !!state.busy"
      @save="saveAll"
    />
    <ResetButton
      v-if="canReset && !pendingChanges"
      label="绘图服务、额度和当前范围的绘图规则"
      @reset="defaultsAll"
    />
    <UiButton
      v-if="pendingChanges"
      class="secondary"
      :disabled="!!state.busy"
      @click="revertAll"
    >
      还原
    </UiButton>
    <UiButton
      class="primary"
      :disabled="!pendingChanges || !!state.busy || invalidChanges"
      @click="saveAll"
    >
      <Save />保存设置
    </UiButton>
  </SaveDock>
  <Sheet v-if="confirm" center title="更新服务凭据" @close="confirm = false">
    <p class="callout warn">
      {{
        clear || !key
          ? "原密钥将被清除，需重新配置后才能绘图。"
          : "将用新密钥替换原有密钥，仅供当前绘图地址使用。"
      }}
    </p>
    <template #footer
      ><UiButton class="secondary" @click="confirm = false">返回</UiButton
      ><UiButton class="primary" :disabled="!!state.busy" @click="saveAll">
        确认更新
      </UiButton></template
    >
  </Sheet>
</template>

<style scoped>
.draw-tools {
  margin-bottom: 17px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(269px, 31%);
  gap: var(--gap);
  align-items: center;
}
.global-badge {
  color: var(--lilac);
  background: var(--lilac-bg);
  font-size: 12px;
}
.draw-tools .creative-search :deep(button.selectlike) {
  min-height: 46px;
}
.drawing-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(269px, 31%);
  gap: var(--gap);
  align-items: start;
}
.setting-groups {
  min-width: 0;
  display: grid;
  gap: 18px;
  container: draw / inline-size;
}
.draw-nav {
  width: 100%;
  display: flex;
  flex-wrap: nowrap;
  overflow-x: auto;
  outline: 1px solid var(--line);
  outline-offset: -1px;
  background: var(--surface);
  border-radius: 999px;
}
.draw-nav button {
  flex: 1 0 auto;
  white-space: nowrap;
  gap: 7px;
  min-height: 38px;
  font-size: 14px;
  font-weight: 550;
  padding-inline: 12px;
  min-width: 0;
}
.draw-nav svg,
.attempts svg {
  width: 17px;
  height: 17px;
}
.changed-dot {
  width: 7px;
  height: 7px;
  display: inline-block;
  background: var(--berry);
  border-radius: 50%;
}
.changed-dot.error {
  background: var(--red);
}
.draw-panel {
  min-width: 0;
}
.draw-panel:not([style*="display: none"]) {
  animation: draw-appear 0.22s var(--ease-smooth);
}
@keyframes draw-appear {
  from {
    opacity: 0.5;
    transform: translateY(5px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
.connection,
.output-parameters {
  gap: 14px;
}
.draw-panel h2 svg,
.draw-aside h2 svg {
  width: 21px;
  height: 21px;
  color: var(--brand);
}
.connection .fields,
.output-parameters .fields {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 17px;
}
.attempts {
  padding: 11px 15px;
  background: var(--subtle);
  border-radius: 16px;
}
.attempts summary {
  min-height: 31px;
  display: flex;
  align-items: center;
  gap: 10px;
  list-style: none;
  cursor: pointer;
  font-weight: 550;
}
.attempts summary::-webkit-details-marker {
  display: none;
}
.attempts summary:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: 4px;
}
.attempts summary small {
  font-size: 13px;
  margin-left: auto;
  font-weight: 450;
}
.attempts[open] summary {
  margin-bottom: 10px;
}
.attempts[open] summary svg {
  transform: rotate(180deg);
}
.shape-options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 9px;
}
.shape-options button {
  gap: 10px;
  background: var(--surface);
  border-radius: 14px;
  border: 1px solid var(--line);
  min-height: 52px;
  color: var(--muted);
  font-size: 14px;
  font-weight: 550;
}
.shape-options button:hover,
.shape-options button[aria-pressed="true"] {
  color: var(--brand);
  background: var(--soft);
  border-color: var(--berry);
}
.shape-options span {
  display: block;
  border: 1.7px solid currentColor;
  border-radius: 4px;
}
.draw-aside {
  gap: 15px;
  padding: 20px;
}
.image-preview {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 20px 13px 13px;
  border-radius: 16px;
  background: linear-gradient(135deg, var(--soft), var(--lilac-bg));
  text-align: center;
}
.paper-stack {
  display: grid;
  place-items: center;
  max-width: 100%;
  max-height: 124px;
  transition:
    width 0.25s var(--ease-smooth),
    aspect-ratio 0.25s var(--ease-smooth);
  background: var(--surface);
  color: var(--brand);
  border-radius: 9px;
  box-shadow:
    4px 4px 0 color-mix(in srgb, var(--surface) 50%, transparent),
    0 6px 16px #6c103611;
  margin-bottom: 8px;
}
.paper-stack.transparent .landscape {
  background: none;
}
.paper-stack.transparent {
  background: repeating-conic-gradient(
      var(--surface) 0% 25%,
      var(--line) 0% 50%
    )
    50%/20px 20px;
}
.landscape {
  display: block;
  position: relative;
  overflow: hidden;
  inset: 0;
  height: 89%;
  width: 89%;
  border-radius: 6px;
  background: linear-gradient(var(--sky-bg), var(--peach));
}
.landscape::before {
  content: "";
  position: absolute;
  right: 18%;
  top: 16%;
  width: 22%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: var(--berry);
}
.landscape i,
.landscape b {
  position: absolute;
  display: block;
  bottom: -28%;
  width: 110%;
  height: 78%;
  border-radius: 50%;
  background: var(--lilac-bg);
}
.landscape i {
  right: 24%;
  bottom: -21%;
  background: color-mix(in srgb, var(--lilac) 36%, var(--lilac-bg));
}
.landscape b {
  left: 22%;
  background: color-mix(in srgb, var(--berry) 58%, var(--tint));
}
.image-preview strong {
  font-size: 15px;
  font-weight: 650;
}
.image-preview small {
  font-size: 13px;
  color: var(--ink);
}
.readiness {
  display: grid;
  gap: 10px;
}
.readiness > div {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  min-width: 0;
}
.readiness span {
  font-size: 14px;
  flex: none;
}
.readiness strong {
  font-weight: 550;
  font-size: 13px;
  color: var(--orange);
}
.readiness .ok {
  color: var(--ok);
}
@media (min-width: 970px) and (min-height: 780px) {
  .draw-aside {
    top: calc(var(--mast-height, 74px) + 17px);
    position: sticky;
  }
}
@media (max-width: 969px) {
  .draw-tools {
    grid-template-columns: minmax(0, 1fr) minmax(188px, 30%);
    gap: 12px;
  }
  .drawing-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 690px) {
  .draw-tools {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
}
@media (max-width: 550px) {
  .draw-nav button {
    padding-inline: 5px;
    font-size: 13px;
    gap: 4px;
    flex: 1 1 auto;
  }
  .draw-nav button svg {
    display: none;
  }
}
@container draw (max-width:520px) {
  .connection .fields,
  .output-parameters .fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .shape-options button {
    font-size: 13px;
    gap: 6px;
    padding: 5px;
  }
  .attempts summary {
    flex-wrap: wrap;
  }
}
</style>
