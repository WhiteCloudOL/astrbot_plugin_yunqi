<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Layers3 } from "@lucide/vue";
import { api, current, message, ready, state, type Row } from "../state";
import SearchSelect from "./SearchSelect.vue";
import AudiencePicker from "./AudiencePicker.vue";

const props = withDefaults(
  defineProps<{
    levels?: string[];
    disabled?: boolean;
    guard?: () => boolean | Promise<boolean>;
    kind?: string;
    caption?: string;
  }>(),
  { levels: () => ["global", "adapter", "contact"], kind: "target" },
);
const level = defineModel<string>("level", { default: "global" });
const endpoint = defineModel<string>("endpoint", { default: "" });
const contact = defineModel<string>("contact", { default: "" });
const emit = defineEmits<{
  change: [contact: Row];
  loading: [value: boolean];
}>();
const labels: Record<string, string> = {
  global: "全局",
  adapter: "平台",
  contact: "会话",
};
const platforms = ref<Row[]>([]);
const loading = ref(false);
watch(loading, (value) => emit("loading", value), { flush: "sync" });
const failure = ref("");
const retry = ref(0);
const choices = computed(() =>
  platforms.value.map((item) => ({
    value: String(item.id),
    title: [item.id, item.account, item.configured === false ? "已移除" : ""]
      .filter(Boolean)
      .join(" · "),
    keywords: String(item.platform || ""),
  })),
);
watch(
  [level, () => state.active, retry],
  async ([scope], _, onCleanup) => {
    if (scope !== "adapter") {
      loading.value = false;
      return;
    }
    let live = true;
    onCleanup(() => {
      live = false;
    });
    failure.value = "";
    loading.value = true;
    try {
      const result = await api("platforms", {}, true);
      if (!live) return;
      const enabled: string[] =
        result.roles?.find((r: Row) => r.world === state.active)?.enabled ??
        current.value?.enabled_platforms ??
        [];
      platforms.value = result.platforms || [];
      if (!choices.value.some((item) => item.value === endpoint.value))
        endpoint.value =
          choices.value.find((item) => enabled.includes(item.value))?.value ||
          "";
    } catch (error) {
      if (live) failure.value = message(error) || "平台列表加载失败";
    } finally {
      if (live) loading.value = false;
    }
  },
  { immediate: true },
);
async function select(
  model: "level" | "endpoint" | "contact",
  next: string,
  row?: Row,
) {
  const value = { level, endpoint, contact }[model];
  if (props.disabled || value.value === next) return;
  if (props.guard && !(await props.guard())) return;
  value.value = next;
  if (row) emit("change", row);
}
</script>
<template>
  <div class="setting-scope">
    <strong><Layers3 />设置范围</strong>
    <div role="group" aria-label="设置范围" class="segmented" v-rail>
      <UiButton
        v-for="key in levels.filter((k) => k !== 'contact' || ready)"
        :key="key"
        type="button"
        :class="{ active: level === key }"
        :aria-pressed="level === key"
        :disabled="disabled"
        @click="select('level', key)"
        >{{ labels[key] }}</UiButton
      >
    </div>
    <div v-if="level === 'adapter'" class="target">
      <UiButton v-if="failure" type="button" @click="retry++" :title="failure"
        >平台加载失败，重试</UiButton
      >
      <small v-else-if="!loading && !choices.length" class="muted"
        >请先在 AstrBot 添加平台实例</small
      >
      <SearchSelect
        v-else
        label="选择平台"
        :model-value="endpoint"
        :options="choices"
        :placeholder="loading ? '正在读取平台…' : '选择平台实例'"
        :disabled="disabled || loading"
        @update:model-value="select('endpoint', $event)"
      />
    </div>
    <div v-else-if="level === 'contact'" class="target">
      <AudiencePicker
        :model-value="contact"
        :kind="kind"
        :caption="caption"
        :disabled="disabled"
        @change="select('contact', $event.id || '', $event)"
      />
    </div>
    <slot />
  </div>
</template>
<style scoped>
.setting-scope,
.setting-scope > strong {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.setting-scope {
  flex-wrap: wrap;
  flex: 1 1 auto;
}
.setting-scope > strong {
  white-space: nowrap;
  gap: 7px;
}
.setting-scope .segmented {
  flex: 0 0 auto;
  max-width: 100%;
}
.setting-scope .segmented button {
  min-width: clamp(55px, 5vw, 84px);
  font-weight: 630;
}
.target {
  flex: 1 1 190px;
  min-width: 0;
  max-width: 360px;
}
@media (max-width: 600px) {
  .setting-scope .segmented {
    flex: 1 0 min(100%, max(160px, 100% - 110px));
  }
  .setting-scope .segmented button {
    min-width: 0;
    padding-inline: 7px;
    flex: 1;
    white-space: nowrap;
  }
  .target {
    flex-basis: 100%;
    max-width: none;
  }
}
</style>
