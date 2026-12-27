<script setup lang="ts">
import { computed } from "vue";
import { Cpu, RefreshCw } from "@lucide/vue";
import { api, state, useLoad, type Row } from "../state";
import SearchSelect from "./SearchSelect.vue";
import HelpTip from "./HelpTip.vue";

const props = defineProps<{
  kind: "profile" | "books";
  catalog?: Row;
}>();
const provider = defineModel<string>({ required: true });
let refreshed = false;
// The setup catalog has the same provider capabilities without probing external
// publishing and drawing services each time a generation dialog opens.
const { data, loading, error, reload } = useLoad(
  () =>
    !refreshed && props.catalog
      ? Promise.resolve(props.catalog)
      : api("setup", {}, true),
  () => state.active,
);
function refresh() {
  refreshed = true;
  reload(true);
}
const choices = computed(() => {
  const slot = props.kind === "profile" ? "persona_profile" : "persona_books";
  const allowed = new Set<string>(data.value?.rules?.[slot]?.ids ?? []);
  return ((data.value?.items || []) as Row[])
    .filter(
      (m) => m.kind === "text" && m.id && !m.disabled && allowed.has(m.id),
    )
    .map((m) => ({
      value: String(m.id),
      title: String(m.title || m.id),
      description:
        [
          m.title && m.title !== m.id ? m.id : "",
          m.model !== m.id && m.model !== m.title ? m.model : "",
        ]
          .filter(Boolean)
          .join(" · ") || "仅用于本次生成",
      keywords: m.id,
    }));
});
const options = computed(() => [
  {
    value: "",
    title: "自动选择",
    description: "单平台时沿用该平台，再按全局模型与可用会话匹配",
  },
  ...choices.value,
]);
const problem = computed(() => {
  if (loading.value || !data.value) return "";
  if (provider.value && !choices.value.some((m) => m.value === provider.value))
    return "模型已不可用，请重新选择";
  if (!choices.value.length) return "请在 AstrBot 启用文字模型后刷新";
  return "";
});
const ready = computed(
  () => !loading.value && !problem.value && (!provider.value || !!data.value),
);
defineExpose({ ready });
</script>

<template>
  <section class="generation-model" :aria-busy="loading">
    <div class="row between">
      <h3 class="row tight">
        本次生成模型
        <HelpTip
          label="本次生成模型说明"
          text="自动选择会沿用当前用途的模型和备选策略。手动选择只用于本次生成和重试，已保存的模型设置保持不变。"
        />
      </h3>
      <UiButton
        type="button"
        class="link"
        :disabled="loading || !!state.busy"
        @click="refresh"
        aria-label="刷新可用文字模型"
      >
        <RefreshCw :class="{ spin: loading }" />刷新
      </UiButton>
    </div>
    <SearchSelect
      label="本次生成模型"
      v-model="provider"
      :options="options"
      :error="problem"
      :placeholder="provider || '自动选择'"
      :disabled="!!state.busy || loading"
      search="搜索服务商或模型"
    >
      <template #icon
        ><span class="model-icon"><Cpu /></span
      ></template>
    </SearchSelect>
    <small v-if="error" class="warm-text" role="alert"
      >模型清单读取失败，请刷新。{{ error }}</small
    >
    <small v-if="provider && !problem">仅本次使用，失败时不会切换模型。</small>
  </section>
</template>

<style scoped>
.generation-model {
  min-width: 0;
  display: grid;
  gap: 7px;
}
.generation-model .link {
  gap: 5px;
  min-height: 32px;
  font-size: 13px;
}
.generation-model .link svg {
  width: 15px;
  height: 15px;
}
.generation-model :deep(.selectlike) {
  padding: 10px 12px;
}
.model-icon {
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  flex: none;
  border-radius: 11px;
  background: var(--soft);
  color: var(--accent);
}
.model-icon svg {
  width: 19px;
  height: 19px;
}
</style>
