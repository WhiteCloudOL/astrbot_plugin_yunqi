<script setup lang="ts">
import { computed } from "vue";
import { RotateCcw } from "@lucide/vue";
const props = defineProps<{
  label: string;
  disabled?: boolean;
  title?: string;
  group?: boolean;
}>();
const emit = defineEmits<{ reset: [] }>();
const caption = computed(
  () =>
    props.title ||
    (props.group ? props.label : "恢复" + props.label + "的默认值"),
);
</script>
<template>
  <UiButton
    :class="['restore-value', { group }]"
    type="button"
    :disabled="disabled"
    :aria-label="caption"
    :title="caption"
    @click.stop.prevent="emit('reset')"
  >
    <RotateCcw aria-hidden="true" /><span v-if="group">{{ label }}</span>
  </UiButton>
</template>
<style scoped>
.restore-value {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  padding: 0;
  width: 30px;
  height: 32px;
  color: var(--muted);
  border-radius: 9px;
  gap: 6px;
  vertical-align: middle;
}
.restore-value .lucide {
  width: 16px;
  height: 16px;
  stroke-width: 1.9;
}
.restore-value.group {
  font-size: 0.86rem;
  white-space: nowrap;
  width: auto;
  padding: 0 8px;
}
.restore-value:disabled {
  visibility: hidden;
  cursor: default;
}
.restore-value:not(:disabled):hover,
.restore-value:focus-visible {
  color: var(--accent);
  background: var(--soft);
}
@media (pointer: coarse) {
  .restore-value {
    width: 34px;
    height: 38px;
  }
}
</style>
