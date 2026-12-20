<script setup lang="ts">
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
  Trash2,
  Undo2,
  SlidersHorizontal,
} from "@lucide/vue";
import { api, action, state, useLoad, useDraft, go, type Row } from "../state";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import SaveDock from "../components/SaveDock.vue";
const { data, error, loading, reload } = useLoad(() =>
  api("drawing", {}, true),
);
type SaveSection = {
  dirty: boolean;
  invalid: boolean;
  resettable: boolean;
  reset: () => void;
  revert: () => void;
  save: () => Promise<boolean>;
};
const creative = ref<SaveSection>();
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
</script>
<template>
  <div class="duo">
    <div class="stack">
      <CreativeSettings ref="creative" mode="draw" />
      <Feedback
        v-if="!data || !settings"
        :loading="loading"
        :error="error"
        @retry="reload"
      />
      <section v-else class="card stack">
        <div class="row between wrap">
          <h2>
            绘图服务配置<HelpTip
              label="绘图接口"
              text="使用兼容 OpenAI Images 的接口。留空的可选参数由服务商决定。"
            />
          </h2>
          <div class="row">
            <ResetButton
              group
              label="恢复默认"
              title="恢复绘图服务默认设置"
              :disabled="isDefault(settings)"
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
          已恢复输入。密钥需要重新填写。<button class="link" @click="reset()">
            放弃草稿
          </button>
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
          <input
            id="image-base"
            type="url"
            v-model.trim="settings.base"
            maxlength="350"
            placeholder="https://api.openai.com/v1"
            autocomplete="off"
            spellcheck="false"
          />
        </div>
        <div class="field">
          <label for="image-secret">服务端密钥</label>
          <div class="row">
            <input
              id="image-secret"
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
            <button
              v-if="data.key_set || key || clear"
              class="secondary"
              :title="clear ? '撤销清空密钥' : '清空密钥'"
              :disabled="!!state.busy"
              @click="
                clear ? (clear = false) : ((key = ''), (clear = !!data.key_set))
              "
            >
              <Undo2 v-if="clear" /><Trash2 v-else />{{
                clear ? "撤销" : "清空"
              }}
            </button>
          </div>
        </div>
        <div v-if="staleKey" class="row between wrap" role="alert">
          <small class="danger-text">地址已变更，请重新填写对应密钥。</small>
          <button class="link" @click="key = ''">清空输入</button>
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
            <input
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
            <input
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
            <input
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
        <div class="fields">
          <div class="field" v-for="item in presets" :key="item.key">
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
            <input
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
          <div class="field" v-for="item in formats" :key="item.key">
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
            <input
              id="image-count"
              v-model.number="settings.count"
              min="1"
              max="4"
              type="number"
            />
          </div>
        </div>
        <div class="row wrap between">
          <button
            class="secondary"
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
          </button>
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
            <div class="field" v-for="item in advancedFields" :key="item.key">
              <div class="row between">
                <label :for="'image-' + item.key">{{ item.title }}</label>
                <ResetButton
                  :label="item.title"
                  :disabled="advanced[item.key] === defaults[item.key]"
                  @reset="advanced[item.key] = defaults[item.key]"
                />
              </div>
              <input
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
              <input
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
            <button class="secondary" @click="advanced = undefined">
              取消
            </button>
            <button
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
            </button>
          </template>
        </Sheet>
      </section>
    </div>
    <div class="stack">
      <DrawingLimits ref="limits" />
      <aside v-if="data && settings" class="card stack">
        <h2 class="row">
          <ShieldCheck />检查服务<HelpTip
            label="检查范围"
            text="本地检查地址、模型和密钥状态。实际绘图时才会连接服务商。"
          />
        </h2>
        <button
          class="secondary"
          @click="check"
          :disabled="changed || !!state.busy"
        >
          <Check />检查配置
        </button>
        <div v-if="result && !changed" class="callout ok">{{ result }}</div>
        <button
          class="primary"
          @click="go('works', { draw: true })"
          :disabled="changed || !data.complete || !!state.busy"
        >
          <Brush />前往绘图
        </button>
        <button class="secondary" @click="go('works', { tab: 'works' })">
          查看作品库
        </button>
        <small v-if="pendingChanges" class="warm-text">有未保存的更改</small>
        <small v-else>绘图按服务商标准计费。</small>
      </aside>
    </div>
  </div>
  <SaveDock>
    <ResetButton v-if="canReset" label="全部绘图设置" @reset="defaultsAll" />
    <button
      v-if="pendingChanges"
      class="secondary"
      :disabled="!!state.busy"
      @click="revertAll"
    >
      还原
    </button>
    <button
      class="primary"
      :disabled="!pendingChanges || !!state.busy || invalidChanges"
      @click="saveAll"
    >
      <Save />保存设置
    </button>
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
      ><button class="secondary" @click="confirm = false">返回</button
      ><button class="primary" :disabled="!!state.busy" @click="saveAll">
        确认更新
      </button></template
    >
  </Sheet>
</template>
