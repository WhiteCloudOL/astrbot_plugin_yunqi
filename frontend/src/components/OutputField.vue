<script setup lang="ts">
import { computed, provide, ref, shallowRef } from "vue";
import RangeField from "../ui/RangeField.vue";
import SourcePill from "../ui/SourcePill.vue";
import ResetButton from "./ResetButton.vue";
import { ChevronRight } from "@lucide/vue";
import { effectiveOutput, outputKey, useOutput } from "../output";
import { clone, type Row } from "../state";
import HelpTip from "./HelpTip.vue";
import SearchSelect from "./SearchSelect.vue";
import Sheet from "./Sheet.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{
  name: string;
  title: string;
  options?: Record<string, string>;
  help?: string;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  summary?: string;
  validate?: (values: Row) => string;
}>();
const editor = useOutput();
const steps: Record<string, number[]> = {
  limit: [1, 2, 3, 5],
  cps: [8, 16, 24, 36],
  gap: [0.5, 1, 2],
  max_delay: [1, 3, 5],
  max_voices: [1, 2, 3, 4],
  voice_min: [1, 5, 10, 20],
  voice_max: [60, 120, 160, 240],
  cooldown: [0, 60, 300, 600],
  daily: [0, 3, 8, 15],
  seconds: [15, 30, 45, 60],
};
const model = computed({
  get: () => editor.value[props.name],
  set: (v) => editor.set(props.name, v),
});
// An explicit override stays local even when a parent later adopts the same value.
const own = computed(() => props.name in editor.draft);
const source = computed(() =>
  [
    props.help,
    own.value
      ? "已在当前范围单独设置。"
      : "继承自" + (editor.settings.parents[props.name] || "默认设置") + "。",
  ]
    .filter(Boolean)
    .join(" "),
);

// A dialog edits its own copy of the page draft. Escape and backdrop dismissal
// leave earlier edits intact and never trigger a settings request.
const changes = ref<Row>();
const original = shallowRef<Row>();
const form = ref<HTMLFormElement>();
const values = computed(() => effectiveOutput(editor.settings, changes.value));
const sheet: ReturnType<typeof useOutput> = {
  get settings() {
    return editor.settings;
  },
  get value() {
    return values.value;
  },
  get draft() {
    return changes.value || {};
  },
  get payload() {
    return { ...editor.payload, overrides: changes.value };
  },
  get page() {
    return editor.page;
  },
  get channel() {
    return editor.channel;
  },
  set(key, value) {
    if (!changes.value) return;
    if (
      JSON.stringify(value) === JSON.stringify(editor.settings.inherited?.[key])
    )
      delete changes.value[key];
    else changes.value[key] = value;
  },
  reset(key) {
    if (changes.value) delete changes.value[key];
  },
};
if (props.summary !== undefined) provide(outputKey, sheet);
const issue = computed(() => changes.value && props.validate?.(sheet.value));
function open() {
  original.value = editor.draft;
  changes.value = clone(editor.draft);
}
function close() {
  changes.value = undefined;
  original.value = undefined;
}
function apply() {
  if (!changes.value || issue.value || !form.value?.reportValidity()) return;
  if (editor.draft !== original.value) return close();
  for (const [key, value] of Object.entries(changes.value)) {
    if (JSON.stringify(editor.draft[key]) !== JSON.stringify(value))
      editor.set(key, value);
  }
  for (const key of Object.keys(editor.draft)) {
    if (!Object.hasOwn(changes.value, key)) editor.reset(key);
  }
  close();
}
</script>
<template>
  <template v-if="summary !== undefined">
    <UiButton
      type="button"
      :id="name"
      class="option-link"
      aria-haspopup="dialog"
      :aria-expanded="!!changes"
      @click="open"
    >
      <span class="option-icon"><slot name="icon" /></span>
      <span class="caption">{{ title }}</span>
      <small class="summary" :title="summary">{{ summary }}</small>
      <ChevronRight aria-hidden="true" />
    </UiButton>
    <Sheet v-if="changes" center :title="title" @close="close">
      <form ref="form" class="stack" @submit.prevent="apply">
        <slot :sheet="sheet" :model="model" />
        <p v-if="issue" role="alert" class="danger-text">{{ issue }}</p>
      </form>
      <template #footer>
        <UiButton type="button" class="secondary" @click="close">取消</UiButton>
        <UiButton
          type="button"
          class="primary"
          :disabled="!!issue"
          @click="apply"
        >
          应用到草稿
        </UiButton>
      </template>
    </Sheet>
  </template>
  <div
    v-else
    :id="name"
    tabindex="-1"
    class="output-field"
    :class="{ line: !$slots.default && !options && min === undefined }"
  >
    <div class="field-title">
      <span class="field-label">
        <slot name="icon" />
        <span>{{ title }}</span>
        <HelpTip v-if="help" :label="title + '帮助与来源'" :text="source" />
      </span>
      <span class="field-status">
        <SourcePill :own="own" :parent="editor.settings.parents[name]" />
        <ResetButton
          v-if="own"
          :label="title"
          :title="
            title + ' · 恢复' + (editor.settings.parents[name] || '默认值')
          "
          @reset="editor.reset(name)"
        />
      </span>
    </div>
    <div class="value-reset">
      <div class="field-control">
        <slot :model="model" :sheet="editor">
          <SearchSelect
            v-if="options"
            v-model="model"
            :label="title"
            :options="options"
          />
          <RangeField
            v-else-if="min !== undefined && max !== undefined"
            :label="title"
            :min="min"
            :max="max"
            :step="step"
            :unit="unit"
            required
            v-model="model"
            :steps="steps[name]"
          />
          <div v-else-if="min !== undefined" class="quantity">
            <UiInput
              type="number"
              required
              :min="min"
              :max="max"
              :step="step || 1"
              v-model.number="model"
              :aria-label="title"
            />
            <span v-if="unit">{{ unit }}</span>
          </div>
          <Toggle v-else v-model="model" :label="title" />
        </slot>
      </div>
    </div>
  </div>
</template>
<style scoped>
.output-field {
  display: grid;
  min-width: 0;
  gap: 6px;
}
.output-field.line {
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  min-height: 38px;
}
.field-title {
  min-height: 32px;
  flex-wrap: wrap;
}
.field-title,
.option-link {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 3px;
  font-size: 14px;
  font-weight: 550;
  text-align: left;
}
/* A long label, help tip or touch-sized reset must not move only one input. */
.field-label,
.field-status {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  gap: 3px;
}
.field-label > span {
  min-width: 0;
  overflow-wrap: anywhere;
}
.fields > .output-field:not(.line) {
  grid-template-columns: minmax(0, 1fr);
  align-self: stretch;
  align-items: start;
}
@supports (grid-template-rows: subgrid) {
  .fields > .output-field:not(.line) {
    grid-row: span 2;
    grid-template-rows: subgrid;
  }
}
.fields > .output-field .field-title {
  container: paired-field / inline-size;
  align-items: flex-start;
  align-content: flex-start;
  row-gap: 2px;
  --label-height: 32px;
}
.fields > .output-field .field-label {
  align-items: flex-start;
  line-height: 22px;
  padding-block: calc((var(--label-height) - 22px) / 2);
}
.fields > .output-field .field-status {
  min-height: var(--label-height);
}
@media (pointer: coarse) {
  .fields > .output-field .field-title {
    --label-height: 38px;
  }
}
@container paired-field (max-width:265px) {
  .fields > .output-field .field-label {
    flex-basis: 100%;
    padding-block: 0;
  }
}
.field-title :slotted(svg),
.option-link :slotted(svg) {
  color: var(--accent);
  margin-right: 7px;
  width: 18px;
}
.value-reset {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 5px;
}
.field-control {
  display: grid;
  min-width: 0;
  flex: 1;
  gap: 8px;
  grid-template-columns: minmax(0, 1fr);
}
.line .field-control {
  flex: none;
  display: flex;
}
.option-link > .lucide:last-child {
  width: 16px;
}
.quantity {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 9px;
}
.quantity input {
  width: 100%;
  flex: 1;
}
.quantity span {
  font-size: 13px;
  white-space: nowrap;
  color: var(--muted);
}
.option-link {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 4px 10px;
  align-items: center;
  min-width: 0;
  border-radius: 16px;
  border: 1px solid var(--line);
  padding: 14px;
  min-height: 79px;
  text-align: left;
}
.option-link:hover,
.option-link:focus-visible {
  background: var(--subtle);
  border-color: var(--border);
  color: var(--brand);
}
.option-link .option-icon {
  display: grid;
  grid-row: 1/3;
  place-items: center;
  background: var(--tint);
  color: var(--brand);
  width: 35px;
  height: 35px;
  border-radius: 12px;
}
.option-link .option-icon :slotted(svg) {
  color: inherit;
  width: 18px;
  height: 18px;
  margin: 0;
}
#voice-rates .option-icon {
  background: var(--mint);
  color: var(--ok);
}
#voice-rest .option-icon {
  background: var(--lilac-bg);
  color: var(--lilac);
}
#tone .option-icon {
  background: var(--sky-bg);
  color: var(--sky);
}
#voice-failure .option-icon {
  background: var(--peach);
  color: var(--orange);
}
.option-link .caption {
  grid-column: 2;
  align-self: end;
  font-weight: 620;
}
.option-link .summary {
  grid-column: 2;
  align-self: start;
  white-space: normal;
  font-size: 12px;
  line-height: 1.5;
  font-weight: 400;
  text-wrap: pretty;
  overflow-wrap: anywhere;
  text-align: left;
}
.option-link > .lucide:last-child {
  grid-column: 3;
  grid-row: 1/3;
  color: var(--muted);
  width: 16px;
}
@media (max-width: 440px) {
  .option-link {
    padding: 10px;
    min-height: 68px;
    gap: 3px 8px;
  }
  .option-link .option-icon {
    height: 32px;
    width: 32px;
  }
}
</style>
