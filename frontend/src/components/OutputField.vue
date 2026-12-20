<script setup lang="ts">
import { computed, provide, ref, shallowRef } from "vue";
import ResetButton from "./ResetButton.vue";
import { ChevronRight } from "@lucide/vue";
import { outputKey, useOutput } from "../output";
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
const model = computed({
  get: () => editor.value[props.name],
  set: (v) => editor.set(props.name, v),
});
const own = computed(
  () =>
    Object.hasOwn(editor.draft, props.name) &&
    JSON.stringify(editor.value[props.name]) !==
      JSON.stringify(editor.settings.inherited?.[props.name]),
);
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
const values = computed(() => ({
  ...editor.settings.inherited,
  ...changes.value,
}));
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
    <button
      type="button"
      :id="name"
      class="option-link"
      aria-haspopup="dialog"
      :aria-expanded="!!changes"
      @click="open"
    >
      <slot name="icon" />
      <span class="caption">{{ title }}</span>
      <small class="summary" :title="summary">{{ summary }}</small>
      <ChevronRight aria-hidden="true" />
    </button>
    <Sheet v-if="changes" center :title="title" @close="close">
      <form ref="form" class="stack" @submit.prevent="apply">
        <slot :sheet="sheet" :model="model" />
        <p v-if="issue" role="alert" class="danger-text">{{ issue }}</p>
      </form>
      <template #footer>
        <button type="button" class="secondary" @click="close">取消</button>
        <button
          type="button"
          class="primary"
          :disabled="!!issue"
          @click="apply"
        >
          应用到草稿
        </button>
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
      <slot name="icon" />
      <span>{{ title }}</span>
      <HelpTip :label="title + '帮助与来源'" :text="source" />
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
          <div v-else-if="min !== undefined" class="quantity">
            <input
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
      <ResetButton
        :disabled="!own"
        :label="title"
        :title="title + ' · 恢复' + (editor.settings.parents[name] || '默认值')"
        @reset="editor.reset(name)"
      />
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
  width: 100%;
  padding: 11px 4px;
  gap: 9px;
  min-height: 53px;
  justify-content: flex-start;
}
.option-link + .option-link {
  border-top: 1px solid var(--line);
}
.option-link:hover,
.option-link:focus-visible {
  color: var(--accent);
}
.option-link .caption {
  flex: none;
}
.option-link .summary {
  margin-left: auto;
  font-size: 13px;
  font-weight: 400;
  white-space: nowrap;
  min-width: 0;
  text-overflow: ellipsis;
  overflow: hidden;
}
.option-link > .lucide:last-child {
  color: var(--muted);
}
@media (max-width: 520px) {
  .option-link {
    display: grid;
    grid-template-columns: 20px minmax(0, 1fr) 18px;
    gap: 3px 11px;
  }
  .option-link .caption {
    grid-column: 2;
  }
  .option-link .summary {
    grid-column: 2;
    margin: 0;
  }
  .option-link > .lucide:last-child {
    grid-column: 3;
    grid-row: 1 / 3;
  }
}
</style>
