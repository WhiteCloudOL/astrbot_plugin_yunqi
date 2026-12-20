<script setup lang="ts">
import { ref, watch } from "vue";
import { local, stamp, zone } from "../state";
const props = defineProps<{
  tz?: string;
  dateOnly?: boolean;
  label?: string;
}>();
const value = defineModel<number | null>();
const input = ref(""),
  error = ref("");
watch(
  () => [value.value, props.tz, zone.value],
  () => {
    input.value = value.value
      ? local(value.value, props.tz || zone.value).slice(
          0,
          props.dateOnly ? 10 : 16,
        )
      : "";
  },
  { immediate: true },
);
function update() {
  try {
    value.value = stamp(input.value, props.tz || zone.value) || null;
    error.value = "";
  } catch {
    error.value = "请检查本地时间";
  }
}
</script>
<template>
  <input
    :aria-label="label"
    v-model="input"
    :type="dateOnly ? 'date' : 'datetime-local'"
    @change="update"
  /><span class="danger-text" v-if="error">{{ error }}</span>
</template>
