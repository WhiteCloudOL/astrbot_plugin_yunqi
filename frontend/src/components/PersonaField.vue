<script setup lang="ts">
import { computed, useId } from "vue";
import { clone, type Row } from "../state";
import SearchSelect from "./SearchSelect.vue";
import Toggle from "./Toggle.vue";
import Tags from "./Tags.vue";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";

const props = defineProps<{
  target: Row;
  base: Row;
  name: string;
  title: string;
  kind?: "toggle" | "text" | "long" | "tags" | "time" | "number";
  options?: Record<string, string>;
  placeholder?: string;
  help?: string;
  restore?: string;
  min?: number;
  max?: number;
  disabled?: boolean;
}>();
const id = useId();
const value = computed({
  get: () => props.target[props.name],
  set: (v) => (props.target[props.name] = v),
});
const changed = computed(
  () =>
    Object.hasOwn(props.base, props.name) &&
    JSON.stringify(value.value) !== JSON.stringify(props.base[props.name]),
);
</script>
<template>
  <div class="field persona-field">
    <div class="row between">
      <span>
        <span v-if="options || kind === 'toggle'">{{ title }}</span>
        <label v-else :for="id">{{ title }}</label>
        <HelpTip v-if="help" :label="title + '说明'" :text="help" />
      </span>
      <div class="row compact">
        <Toggle
          v-if="kind === 'toggle'"
          v-model="value"
          :label="title"
          :disabled="disabled"
        />
        <ResetButton
          :label="title"
          :title="restore"
          :disabled="disabled || !changed"
          @reset="value = clone(base[name])"
        />
      </div>
    </div>
    <SearchSelect
      v-if="options"
      v-model="value"
      :label="title"
      :disabled="disabled"
      :options="options"
    />
    <Tags
      v-else-if="kind === 'tags'"
      :id="id"
      :disabled="disabled"
      :label="title"
      v-model="value"
      :placeholder="placeholder"
    />
    <UiTextarea
      v-else-if="kind === 'long'"
      :disabled="disabled"
      :id="id"
      v-model="value"
      rows="3"
      maxlength="600"
      :placeholder="placeholder"
    />
    <UiInput
      v-else-if="kind === 'number'"
      :id="id"
      type="number"
      v-model.number="value"
      :disabled="disabled"
      :min="min ?? 0"
      :max="max ?? 100"
    />
    <UiDate
      v-else-if="kind === 'time'"
      :disabled="disabled"
      :id="id"
      type="time"
      v-model="value"
    />
    <UiInput
      v-else-if="kind !== 'toggle'"
      :id="id"
      v-model.trim="value"
      :placeholder="placeholder"
      :disabled="disabled"
      maxlength="120"
    />
  </div>
</template>
<style scoped>
.persona-field {
  min-width: 0;
  gap: 5px;
}
.persona-field > .row {
  gap: 5px;
}
.compact {
  flex: none;
  gap: 6px;
}
</style>
