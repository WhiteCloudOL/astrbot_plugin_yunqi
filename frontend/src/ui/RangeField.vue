<script setup lang="ts">
import { computed } from "vue";
const props = defineProps<{
  label: string;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  required?: boolean;
  steps?: number[];
}>();
const value = defineModel<number | string>({ required: true });
const integral = computed(() => Number.isInteger(props.step ?? 1));
const valid = computed(
  () =>
    value.value !== "" &&
    Number.isFinite(Number(value.value)) &&
    (!integral.value || Number.isInteger(Number(value.value))) &&
    Number(value.value) >= props.min &&
    Number(value.value) <= props.max,
);
const stepBy = computed(() => props.step ?? 1);
const long = computed(() => props.max - props.min > 2000 * stepBy.value);
const at = computed({
  get() {
    const n = valid.value ? Number(value.value) : props.min;
    return long.value
      ? Math.round(
          (1000 * Math.log1p(n - props.min)) /
            Math.log1p(props.max - props.min),
        )
      : n;
  },
  set(n: number) {
    if (!long.value) {
      value.value = n;
      return;
    }
    const raw = Math.expm1((n / 1000) * Math.log1p(props.max - props.min));
    value.value = Math.min(
      props.max,
      props.min + Math.round(raw / stepBy.value) * stepBy.value,
    );
  },
});
function adjust(event: KeyboardEvent) {
  if (
    !long.value ||
    !["ArrowDown", "ArrowLeft", "ArrowUp", "ArrowRight"].includes(event.key)
  )
    return;
  event.preventDefault();
  value.value = Math.max(
    props.min,
    Math.min(
      props.max,
      Number(value.value || 0) +
        (["ArrowDown", "ArrowLeft"].includes(event.key) ? -1 : 1) *
          stepBy.value,
    ),
  );
}
</script>
<template>
  <div class="adjuster">
    <div class="adjust-row">
      <UiInput
        type="range"
        :min="long ? 0 : min"
        :max="long ? 1000 : max"
        :step="long ? 1 : stepBy"
        :aria-label="'拖动调节' + label"
        :aria-valuetext="value + (unit || '')"
        v-model.number="at"
        @keydown="adjust"
      />
      <UiInput
        type="number"
        :required="required"
        :min="min"
        :max="max"
        :step="integral ? stepBy : 'any'"
        :aria-label="label"
        :aria-invalid="!valid"
        v-model.number="value"
      />
      <small v-if="unit">{{ unit }}</small>
    </div>
    <div class="levels" v-if="steps?.length">
      <UiButton
        v-for="n in steps"
        :key="n"
        :aria-pressed="n === value"
        :aria-label="label + '设为 ' + n + (unit || '')"
        @click="value = n"
        >{{ n }}{{ unit }}</UiButton
      >
    </div>
    <small v-if="!valid" class="danger-text" role="alert"
      >请输入 {{ min }} 到 {{ max }} 之间的{{
        integral ? "整数" : "数值"
      }}</small
    >
  </div>
</template>
<style scoped>
.adjuster {
  display: grid;
  gap: 6px;
  min-width: 0;
  container: adjust / inline-size;
}
.adjust-row,
.levels {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}
.adjust-row :is(input[type="range"]) {
  min-width: 48px;
  margin-inline: 2px;
  flex: 1;
}
.adjust-row input[type="number"] {
  width: 72px;
  min-height: 36px;
  padding: 6px;
  text-align: center;
  font-weight: 610;
  flex: none;
}
.adjust-row small {
  white-space: nowrap;
}
.levels {
  gap: 5px;
}
.levels button {
  border-radius: 999px;
  font-size: 12px;
  min-height: 27px;
  padding: 3px 9px;
  color: var(--muted);
  background: var(--subtle);
}
.levels button[aria-pressed="true"],
.levels button:hover {
  color: var(--brand);
  background: var(--tint);
}
@container adjust (max-width:202px) {
  .adjust-row input[type="range"] {
    flex-basis: 100%;
  }
  .adjust-row input[type="number"] {
    flex: 1;
  }
}
</style>
