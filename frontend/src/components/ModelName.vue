<script setup lang="ts">
import { computed } from "vue";
import type { Row } from "../state";
import SearchSelect from "./SearchSelect.vue";

const props = defineProps<{ label: string; catalog?: Row }>();
const model = defineModel<string>({ required: true });
const choices = computed(() => {
  const names = new Set<string>();
  for (const item of props.catalog?.items || [])
    if (item.model) names.add(item.model);
  const drawing = props.catalog?.drawing?.settings?.model;
  if (drawing) names.add(drawing);
  return Array.from(names, (value) => ({ value, title: value }));
});
</script>
<template>
  <div class="model-name">
    <UiInput
      v-model.trim="model"
      placeholder="模型名称"
      :aria-label="label"
      maxlength="120"
      autocomplete="off"
    />
    <SearchSelect
      v-if="choices.length"
      v-model="model"
      :label="'选择' + label"
      :options="choices"
      search="搜索可用模型"
    />
  </div>
</template>
<style scoped>
.model-name {
  position: relative;
  min-width: 0;
}
.model-name input:not([type]) {
  padding-right: 46px;
}
.search-select {
  position: absolute;
  inset: 0 3px 0 auto;
  display: flex;
  align-items: center;
}
.search-select :deep(button.selectlike) {
  min-height: 35px;
  padding: 7px 9px;
  border: none;
}
.search-select :deep(.value) {
  display: none;
}
</style>
