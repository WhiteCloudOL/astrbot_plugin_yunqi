<script setup lang="ts">
import { Search } from "@lucide/vue";
import { computed } from "vue";
import { creativeTargets } from "../creativeTargets";
import SearchSelect from "./SearchSelect.vue";
const props = defineProps<{ page: "drawing" | "space" }>();
defineEmits<{ jump: [id: string] }>();
const title = computed(() =>
  props.page === "drawing" ? "查找绘图设置" : "查找空间设置",
);
</script>
<template>
  <SearchSelect
    class="creative-search"
    model-value=""
    :label="title"
    :placeholder="title"
    :search="
      page === 'drawing' ? '搜索画幅、参考图、次数…' : '搜索配图、定时、评论…'
    "
    :options="creativeTargets[page]"
    @update:model-value="$emit('jump', $event)"
  >
    <template #icon><Search aria-hidden="true" /></template>
  </SearchSelect>
</template>
<style scoped>
.creative-search {
  min-width: 0;
}
.creative-search :deep(button.selectlike) {
  font-size: 14px;
  font-weight: 500;
  gap: 9px;
  color: var(--muted);
  border-radius: 999px;
  background: var(--surface);
  min-height: 42px;
}
.creative-search :deep(button.selectlike .lucide-search) {
  width: 16px;
  height: 16px;
  color: var(--brand);
}
</style>
