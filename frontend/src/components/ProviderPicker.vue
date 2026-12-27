<script setup lang="ts">
import { computed } from "vue";
import { Sparkles } from "@lucide/vue";
import type { Row } from "../state";
import { modules } from "../labels";
import SearchSelect from "./SearchSelect.vue";
const props = defineProps<{
  catalog: Row;
  picks: Row;
  purpose: string;
  global?: boolean;
  audition?: boolean;
  featured?: boolean;
}>();
const emit = defineEmits<{ choose: [value: string] }>();
const rule = computed(() => props.catalog.rules[props.purpose]);
const list = computed(() =>
  props.catalog.items.filter(
    (m: Row) => m.kind === rule.value.kind && rule.value.ids.includes(m.id),
  ),
);
const value = computed(() => props.picks[props.purpose] || "");
const inherited = computed(() => {
  const scope = props.global ? "全局" : props.catalog.scopeName || "本范围";
  const chain = rule.value.order as string[];
  const tables: [[string, Row, string[]], ...[string, Row, string[]][]] = [
    [scope, props.picks, chain.slice(1)],
  ];
  if (!props.global && !props.audition) {
    for (const parent of props.catalog.parents || []) {
      if (parent.source !== "全局")
        tables.push([parent.source, parent.models || {}, chain]);
    }
    tables.push(["全局", props.catalog.defaults || {}, chain]);
  }
  for (const [name, table, keys] of tables) {
    const k = keys.find((k) => table[k]);
    if (k) return { title: "继承" + name + modules[k], id: table[k] };
  }
  if (!rule.value.session)
    return { title: "未选择", description: "按需指定对应能力的服务商" };
  const current = props.catalog.resolved;
  const id = rule.value.kind === "text" ? current?.id : "";
  return {
    title: "跟随 AstrBot 当前会话",
    id,
    description: id ? "" : "按实际会话匹配",
  };
});
const problem = computed(() => {
  const id = value.value || inherited.value.id;
  const active = list.value.find((m: Row) => m.id === id);
  if (active?.disabled) return active.description;
  return id && !active ? "已停用或能力不匹配 · " + id : "";
});
const options = computed(() => {
  const x = inherited.value;
  const item = list.value.find((p: Row) => p.id === x.id);
  const options = list.value.map((p: Row) => ({
    value: p.id,
    title: p.title || p.id,
    disabled: p.disabled,
    description:
      p.description ||
      (props.audition
        ? "本次试听"
        : props.global
          ? "全局指定"
          : (props.catalog.scopeName || "本范围") + "指定") +
        " · " +
        p.model,
  }));
  return [
    {
      value: "",
      title: x.title,
      description:
        x.description ||
        (item
          ? item.title ||
            item.id + (item.id === item.model ? "" : " · " + item.model)
          : x.id),
    },
    ...options,
  ];
});
</script>
<template>
  <SearchSelect
    :class="{ featured }"
    :label="modules[purpose]"
    :model-value="value"
    :options="options"
    :error="problem"
    placeholder="已失效"
    search="搜索服务商或模型"
    @update:model-value="emit('choose', $event)"
  >
    <template v-if="featured" #icon
      ><span class="spark"><Sparkles /></span
    ></template>
  </SearchSelect>
</template>
<style scoped>
.featured :deep(.selectlike) {
  background: var(--selected);
  border-color: var(--accent);
  box-shadow: 0 0 0 0.3px var(--accent);
  min-height: 80px;
  padding: 13px 16px;
  border-radius: 15px;
}
.featured :deep(.value) {
  text-align: left;
}
.featured :deep(.value strong) {
  font-size: 1.04rem;
}
.featured :deep(.value small) {
  font-size: 0.9rem;
}
.spark {
  color: var(--accent);
  display: grid;
  place-items: center;
  background: var(--soft);
  border-radius: 11px;
  min-width: 42px;
  height: 42px;
}
.spark svg {
  width: 23px;
  height: 23px;
}
@media (max-width: 420px) {
  .featured :deep(.selectlike) {
    padding: 10px;
    gap: 8px;
  }
  .spark {
    min-width: 32px;
    height: 34px;
  }
}
</style>
