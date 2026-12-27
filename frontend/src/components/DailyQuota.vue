<script setup lang="ts">
import { computed, ref } from "vue";
import type { Row } from "../state";
import Toggle from "./Toggle.vue";
import SearchSelect from "./SearchSelect.vue";
import RangeField from "../ui/RangeField.vue";

const props = defineProps<{ modelValue: Row; scope: string }>();
const emit = defineEmits<{ "update:modelValue": [Row] }>();
const last = ref(50000);
const cap = computed({
  get: () => props.modelValue.cap,
  set: (value) =>
    emit("update:modelValue", { ...props.modelValue, cap: value }),
});
function toggle(on: boolean) {
  if (!on && Number.isInteger(cap.value)) last.value = cap.value;
  cap.value = on ? last.value : null;
}
</script>
<template>
  <div class="stack daily">
    <div class="row between">
      <div class="grow stack tight">
        <strong>{{ scope }}每日总额</strong>
        <small
          >按
          {{ modelValue.timezone }}
          统计输入和输出。调整上限会保留已用额度。</small
        >
      </div>
      <Toggle
        label="限制每日 Token 用量"
        :model-value="cap !== null"
        @update:model-value="toggle"
      />
    </div>
    <div v-if="cap !== null" class="daily-grid">
      <div class="field">
        <strong>每日 Token 上限</strong>
        <RangeField
          label="每日 Token 上限"
          v-model="cap"
          :min="0"
          :max="1e13"
          :steps="[10000, 50000, 100000, 500000]"
          required
        />
      </div>
      <div class="field">
        <strong>超额处理</strong>
        <SearchSelect
          :model-value="modelValue.mode"
          label="超额处理"
          @update:model-value="
            emit('update:modelValue', { ...modelValue, mode: $event })
          "
          :options="[
            {
              value: 'estimate',
              title: '预估拦截',
              description: '按预计消耗预留额度',
            },
            {
              value: 'strict',
              title: '硬上限',
              description: '无法确认最大开销时也拦截',
            },
            { value: 'notify', title: '仅提示', description: '超出后仍可调用' },
          ]"
        />
      </div>
    </div>
    <small v-if="cap === 0 && modelValue.mode !== 'notify'" class="warm-text"
      >上限为零，受限任务将暂停。</small
    >
    <small
      v-else-if="cap !== null && modelValue.mode === 'strict'"
      class="warm-text"
      >服务商无法确认最大开销时，请求也会被拦截。</small
    >
    <slot />
  </div>
</template>
<style scoped>
.daily {
  container: daily / inline-size;
  min-width: 0;
}
.daily small {
  color: var(--muted);
  line-height: 1.6;
}
.daily-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}
@container daily (max-width: 550px) {
  .daily-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
}
</style>
