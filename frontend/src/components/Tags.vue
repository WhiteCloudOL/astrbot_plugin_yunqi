<script setup lang="ts">
import { ref, watch } from "vue";
const value = defineModel<string[]>({ default: () => [] });
defineProps<{ placeholder?: string; label?: string }>();
const text = ref("");
watch(value, (v) => (text.value = (v || []).join("、")), { immediate: true });
function commit() {
  value.value = [
    ...new Set(
      text.value
        .split(/[，,、\n]/)
        .map((k) => k.trim())
        .filter(Boolean),
    ),
  ];
}
</script>
<template>
  <input
    v-model="text"
    :aria-label="label"
    :placeholder="placeholder || '多个内容用顿号分开'"
    @change="commit"
    @keydown.enter="
      if (!$event.isComposing) {
        $event.preventDefault();
        commit();
      }
    "
  />
</template>
