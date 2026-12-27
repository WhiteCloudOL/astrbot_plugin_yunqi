<script setup lang="ts">
import { computed, ref } from "vue";
import { ChevronRight, GitBranch, RotateCw, TriangleAlert } from "@lucide/vue";
import { modules } from "../labels";
import { modelPolicy, type ModelPolicy, type RetryRule } from "../modelPolicy";
import type { Row } from "../state";
import InheritedField from "./InheritedField.vue";
import ResetButton from "./ResetButton.vue";
import SearchSelect from "./SearchSelect.vue";
import Sheet from "./Sheet.vue";

const props = defineProps<{
  catalog: Row;
  picks: Row;
  purpose: string;
  global?: boolean;
}>();
const policy = defineModel<ModelPolicy>({ default: () => ({}) });
const open = ref(false);
const attempts = ref<number | "">("");
const fallback = ref<string | null>(null);
const defaults = computed(() => props.purpose === "default");
const scope = computed(() =>
  props.global ? "全局" : props.catalog.scopeName || "本范围",
);
const title = computed(() =>
  defaults.value
    ? scope.value + "默认尝试次数"
    : (modules[props.purpose] || props.purpose) + " · 重试与备选",
);
const inherited = computed(() =>
  modelPolicy(
    props.catalog,
    props.picks,
    policy.value,
    props.purpose,
    props.global,
  ),
);
const saved = computed<RetryRule>(() => policy.value[props.purpose] || {});
const custom = computed(
  () => saved.value.attempts != null || saved.value.fallback != null,
);
const count = computed(() => saved.value.attempts ?? inherited.value.attempts);
const budget = computed(() =>
  attempts.value === "" ? inherited.value.attempts : attempts.value,
);
const invalid = computed(
  () =>
    !Number.isInteger(budget.value) || budget.value < 1 || budget.value > 10,
);
const backup = computed(
  () =>
    (open.value ? fallback.value : saved.value.fallback) ??
    inherited.value.fallback,
);
const selected = computed(() =>
  inherited.value.choices.find((m) => m.id === backup.value),
);
const problem = computed(() => {
  if (!backup.value) return "";
  if (backup.value === inherited.value.primary)
    return "与主模型相同，自动跳过备选。";
  if (!selected.value || selected.value.disabled)
    return "此备选模型已停用或不支持当前用途。";
  return "";
});
const summary = computed(() => {
  const source =
    saved.value.attempts == null ? inherited.value.attemptSource : "单独设置";
  const text = "每个模型最多尝试 " + count.value + " 次 · " + source;
  if (defaults.value) return text;
  return (
    text +
    " · " +
    (problem.value ||
      (backup.value
        ? "备选 " + (selected.value?.title || backup.value)
        : "不使用备选"))
  );
});
const options = computed(() => [
  {
    value: null,
    title: "继承上级",
    description:
      inherited.value.fallbackSource + " · " + inherited.value.fallbackName,
  },
  { value: "", title: "不使用备选" },
  ...inherited.value.choices.map((m) => ({
    value: m.id as string,
    title: m.title || m.id,
    description:
      m.id === inherited.value.primary
        ? "当前主模型"
        : m.description || m.model,
    disabled: !!m.disabled || m.id === inherited.value.primary,
    keywords: m.id + " " + m.model,
  })),
]);

function edit() {
  attempts.value = saved.value.attempts ?? "";
  fallback.value = saved.value.fallback ?? null;
  open.value = true;
}
function reset() {
  const next = { ...policy.value };
  delete next[props.purpose];
  policy.value = next;
}
function apply() {
  if (invalid.value || (fallback.value && problem.value)) return;
  const rule: RetryRule = {};
  if (attempts.value !== "") rule.attempts = attempts.value;
  if (!defaults.value && fallback.value != null) rule.fallback = fallback.value;
  if (
    rule.attempts !== (saved.value.attempts ?? undefined) ||
    rule.fallback !== (saved.value.fallback ?? undefined)
  ) {
    const next = { ...policy.value };
    if (Object.keys(rule).length) next[props.purpose] = rule;
    else delete next[props.purpose];
    policy.value = next;
  }
  open.value = false;
}
</script>

<template>
  <div class="retry-action">
    <UiButton
      type="button"
      :class="['retry', { defaults, custom, issue: problem }]"
      :aria-label="
        defaults ? title + ' ' + count + ' 次' : title + '，' + summary
      "
      :aria-description="defaults ? summary : undefined"
      :title="title + ' · ' + summary"
      aria-haspopup="dialog"
      @click="edit"
    >
      <RotateCw />
      <strong v-if="defaults" class="grow">默认尝试次数</strong>
      <span>{{ count }} 次</span>
      <ChevronRight v-if="defaults" />
      <TriangleAlert v-else-if="problem" />
      <GitBranch v-else-if="backup" />
    </UiButton>
    <ResetButton :label="title" :disabled="!custom" @reset="reset" />
  </div>
  <Sheet
    v-if="open"
    center
    :title="title"
    :sub="
      defaults ? '点各任务右侧的次数，可单独设置重试与备选模型' : scope + '设置'
    "
    @close="open = false"
  >
    <InheritedField
      class="retry-field"
      title="每个模型最多尝试"
      help="次数包含首次请求。遇到 404 等无法重试的错误时，会直接切换到可用的备选模型。"
      :custom="attempts !== ''"
      :source="
        invalid
          ? '请输入 1 到 10 之间的整数'
          : attempts === ''
            ? '继承自' + inherited.attemptSource
            : '单独设置'
      "
      @reset="attempts = ''"
    >
      <div class="row">
        <UiInput
          type="number"
          aria-label="最多尝试次数"
          :aria-invalid="invalid"
          min="1"
          max="10"
          step="1"
          inputmode="numeric"
          :placeholder="String(inherited.attempts)"
          v-model.number="attempts"
        />
        <span>次</span>
      </div>
    </InheritedField>
    <div v-if="!defaults" class="field retry-field">
      <div class="row between wrap">
        <b>备选模型</b>
        <small class="primary-model truncate" :title="inherited.primaryName"
          >主模型 · {{ inherited.primaryName }}</small
        >
      </div>
      <div class="row">
        <SearchSelect
          class="grow"
          v-model="fallback"
          label="备选模型"
          :options="options"
          search="搜索服务商或模型"
          placeholder="已失效"
        />
        <ResetButton
          label="备选模型"
          :disabled="fallback == null"
          @reset="fallback = null"
        />
      </div>
      <small v-if="problem" class="warm-text">{{ problem }}</small>
    </div>
    <p class="fine" v-if="!invalid">
      <template v-if="defaults">主模型和备选模型分别计算次数。</template>
      <template v-else
        >一次任务最多请求
        {{ backup && !problem ? budget * 2 : budget }} 次。</template
      >
      服务商可能按实际请求次数计费。
    </p>
    <template #footer>
      <UiButton type="button" class="secondary" @click="open = false">
        取消
      </UiButton>
      <UiButton
        type="button"
        class="primary"
        :disabled="invalid || !!(fallback && problem)"
        @click="apply"
      >
        应用到草稿
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.retry-action {
  display: flex;
  gap: 4px;
  align-items: center;
  min-width: 0;
}
.retry {
  padding: 5px 9px;
  gap: 5px;
  font-size: 0.88rem;
  min-height: 34px;
  border-radius: 10px;
  white-space: nowrap;
  color: var(--muted);
  background: var(--subtle);
}
.retry.custom,
.retry:hover {
  background: var(--soft);
  color: var(--accent);
}
.retry.issue {
  color: var(--orange);
  background: var(--peach);
}
.retry svg {
  width: 16px;
  height: 16px;
}
.defaults {
  min-height: 45px;
  padding-inline: 14px;
  font-size: 0.95rem;
  gap: 9px;
  width: 100%;
}
.defaults strong {
  text-align: left;
  color: var(--ink);
}
.retry-field {
  flex: 0 0 auto;
  align-content: start;
}
.primary-model {
  min-width: 0;
  max-width: 100%;
}
.field b {
  flex-shrink: 0;
}
input[aria-invalid="true"] {
  border-color: var(--red);
}
</style>
