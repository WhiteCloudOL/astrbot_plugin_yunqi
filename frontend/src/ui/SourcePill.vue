<script setup lang="ts">
import { computed } from "vue";
const props = defineProps<{ own: boolean; parent?: string }>();
const label = computed(() => {
  if (props.own) return "已单独修改";
  const parent = props.parent?.split(" · ")[0] || "";
  if (parent.includes("全局")) return "沿用全局";
  if (parent.includes("平台")) return "沿用平台";
  if (parent.includes("通用")) return "沿用通用";
  if (parent.includes("本群")) return "沿用本群";
  if (/默认|初始/.test(parent) || !parent) return "默认值";
  return "沿用上层";
});
</script>
<template>
  <small class="source-pill" :class="{ own }" :title="parent">{{
    label
  }}</small>
</template>
<style scoped>
small.source-pill {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  font-weight: 550;
  line-height: 1.4;
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--mint);
  color: var(--ok);
  white-space: nowrap;
  flex: none;
}
small.source-pill.own {
  background: var(--tint);
  color: var(--brand);
}
</style>
