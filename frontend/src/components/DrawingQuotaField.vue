<script setup lang="ts">
import { computed } from "vue";
import CreativeLabel from "./CreativeLabel.vue";
import ResetButton from "./ResetButton.vue";
import HelpTip from "./HelpTip.vue";
const props = defineProps<{
  label: string;
  help: string;
  scope: string;
  base: number;
  parent?: string;
  inherited?: number;
}>();
const value = defineModel<number | "" | null>({ required: true });
const input = computed({
  get: () => value.value ?? "",
  set: (raw: number | "") => {
    value.value = raw === "" && props.parent ? null : raw;
  },
});
const parentValue = computed(() =>
  props.inherited === -1
    ? "不限"
    : props.inherited === 0
      ? "禁用"
      : props.inherited + " 次/日",
);
</script>
<template>
  <div class="quota-field field">
    <CreativeLabel
      v-if="parent"
      :title="label"
      :own="value != null"
      :parent="parent"
      :help="help"
      @reset="value = null"
    />
    <div v-else class="row between field-label">
      <span>{{ label }} <HelpTip :label="label + '帮助'" :text="help" /></span>
      <ResetButton v-if="value !== base" :label="label" @reset="value = base" />
    </div>
    <div class="row">
      <UiInput
        type="number"
        min="-1"
        max="10000"
        step="1"
        :aria-label="scope + ' · ' + label"
        :placeholder="parent ? '沿用 · ' + parentValue : undefined"
        v-model.number="input"
      />
      <small class="quota-unit">次/日</small>
    </div>
    <div class="levels" role="group" :aria-label="scope + label + '快捷额度'">
      <UiButton
        v-for="n in [0, base, -1]"
        :key="n"
        :aria-pressed="value === n"
        @click="value = n"
        >{{ n === -1 ? "不限" : n === 0 ? "禁用" : n + " 次" }}</UiButton
      >
    </div>
    <small v-if="parent" class="muted"
      >{{ parent }}默认 · {{ parentValue }}</small
    >
  </div>
</template>
<style scoped>
.quota-field {
  min-width: 0;
  display: grid;
  grid-template-rows: auto auto auto;
  align-content: start;
  gap: 8px;
}
@supports (grid-template-rows: subgrid) {
  .quota-field {
    grid-row: span 3;
    grid-template-rows: subgrid;
  }
  .quota-field:has(> small) {
    grid-row: span 4;
  }
}
.field-label {
  min-height: 32px;
}
.quota-field .row :deep(input) {
  width: 0;
  min-width: 0;
  flex: 1 1 0;
}
.quota-unit {
  flex: none;
  white-space: nowrap;
}
.levels {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.levels button {
  border-radius: 999px;
  background: var(--subtle);
  padding: 5px 9px;
  font-size: 12px;
  color: var(--muted);
}
.levels button[aria-pressed="true"] {
  color: var(--brand);
  background: var(--soft);
  font-weight: 600;
}
@container draw (max-width:465px) {
  .quota-field:not(:has(> small)) {
    grid-template-columns: 1fr 124px;
    grid-row: span 2;
    align-items: center;
  }
  .levels {
    grid-column: 1/-1;
  }
}
</style>
