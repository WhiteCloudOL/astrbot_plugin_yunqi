<script setup lang="ts">
import { computed } from "vue";
import { local, stamp, zone } from "../state";
const props = defineProps<{
  tz?: string;
  dateOnly?: boolean;
  label?: string;
}>();
const value = defineModel<number | null>();
const timezone = computed(() => props.tz || zone.value);
const now = () => local(Math.floor(Date.now() / 1000), timezone.value);
const display = computed(() => {
  try {
    // Verify the zone even when the field has no value yet.
    now();
    return value.value
      ? local(value.value, timezone.value).slice(0, props.dateOnly ? 10 : 16)
      : "";
  } catch {
    return null;
  }
});
function check(text: string) {
  try {
    stamp(text, timezone.value);
    return "";
  } catch {
    return "当前时区不存在这个时间";
  }
}
</script>
<template>
  <UiDate
    :key="timezone"
    :aria-label="label"
    :disabled="display === null"
    :model-value="display"
    :now="now"
    :type="dateOnly ? 'date' : 'datetime-local'"
    :check="check"
    @update:model-value="value = stamp($event, timezone) || null"
  />
  <small
    v-if="display === null"
    data-invalid-zone
    tabindex="-1"
    class="danger-text"
    role="status"
    >请检查时区与时间，原值未修改</small
  >
</template>
