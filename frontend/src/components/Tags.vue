<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import { X } from "@lucide/vue";
const values = defineModel<string[]>({ default: () => [] });
const props = defineProps<{
  placeholder?: string;
  label?: string;
  disabled?: boolean;
  id?: string;
}>();
const container = ref<HTMLElement>();
const draft = ref("");
const announcement = ref("");
const separator = /[,，、\r\n]/;
function focusField() {
  container.value?.querySelector("input")?.focus({ preventScroll: true });
}
function append(raw: string, finish = true) {
  if (props.disabled) return;
  const parts = raw.split(separator);
  draft.value = finish ? "" : parts.pop() || "";
  const next = new Set(values.value ?? []);
  let added = 0;
  for (const piece of parts) {
    const tag = piece.trim();
    if (!tag) continue;
    if (next.has(tag)) {
      announcement.value = "已添加过 “" + tag + "”";
      continue;
    }
    next.add(tag);
    added++;
  }
  if (added) {
    values.value = [...next];
    announcement.value = "添加了 " + added + " 个标签";
  }
}
function remove(index: number) {
  if (props.disabled) return;
  announcement.value = "已移除 “" + values.value[index] + "”";
  values.value = values.value.filter((_, i) => i !== index);
  nextTick(focusField);
}
function paste(event: ClipboardEvent) {
  const insert = event.clipboardData?.getData("text/plain");
  if (!insert || !separator.test(insert)) return;
  const field = event.target as HTMLInputElement;
  event.preventDefault();
  append(
    field.value.slice(0, field.selectionStart ?? field.value.length) +
      insert +
      field.value.slice(field.selectionEnd ?? field.value.length),
  );
}
function key(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || props.disabled) return;
  if (event.key === "Enter") {
    event.preventDefault();
    event.stopPropagation();
    append(draft.value);
  } else if (
    event.key === "Backspace" &&
    !draft.value &&
    values.value?.length &&
    !event.repeat
  ) {
    event.preventDefault();
    draft.value = values.value[values.value.length - 1] || "";
    remove(values.value.length - 1);
  }
}
watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) draft.value = "";
  },
);
</script>
<template>
  <div
    ref="container"
    class="tag-input"
    :class="{ disabled }"
    @click.self="focusField"
  >
    <span v-for="(tag, i) of values" :key="tag" class="tag-chip">
      <span>{{ tag }}</span>
      <UiButton
        :aria-label="'移除' + (label || '标签') + ' ' + tag"
        :title="'移除 ' + tag"
        :disabled="disabled"
        @pointerdown.prevent
        @click.stop="remove(i)"
        ><X
      /></UiButton>
    </span>
    <UiInput
      :id="id"
      :model-value="draft"
      :disabled="disabled"
      :aria-label="label || '添加标签'"
      :placeholder="
        values?.length ? '继续添加…' : placeholder || '输入后回车，可用顿号分隔'
      "
      :title="placeholder || '回车添加，支持粘贴多行'"
      autocomplete="off"
      @update:model-value="append($event, false)"
      @keydown="key"
      @blur="append(draft)"
      @paste="paste"
    />
    <span class="spoken" role="status">{{ announcement }}</span>
  </div>
</template>
<style scoped>
.tag-input {
  width: 100%;
  min-width: 0;
  min-height: 42px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 6px 8px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 13px;
  cursor: text;
  transition:
    border-color var(--motion),
    box-shadow var(--motion);
}
.tag-input:focus-within {
  border-color: var(--focus);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--berry) 17%, transparent);
}
.tag-input.disabled {
  opacity: 0.75;
  cursor: default;
  background: var(--subtle);
}
.tag-input input.ui-input.ui-input,
.tag-input input.ui-input.ui-input:focus {
  background: transparent;
  padding: 2px 5px;
  border: 0;
  outline: none;
  box-shadow: none;
  border-radius: 0;
  flex: 1 1 100%;
  width: 0;
  min-width: 0;
  min-height: 28px;
  height: 28px;
  font: inherit;
  color: var(--ink);
  font-weight: 400;
}
.tag-chip ~ input.ui-input.ui-input {
  flex-basis: 90px;
}
.tag-chip {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  max-width: 100%;
  gap: 3px;
  padding: 2px 3px 2px 11px;
  font-size: 13px;
  line-height: 1.5;
  font-weight: 600;
  border-radius: 999px;
  background: var(--tag-bg, var(--tint));
  color: var(--tag-ink, var(--brand));
  animation: tag-pop 0.23s var(--ease-spring);
}
.tag-chip > span {
  overflow-wrap: anywhere;
  min-width: 0;
}
.tag-chip .ui-button {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 24px;
  min-width: 0;
  min-height: 24px;
  height: 24px;
  padding: 0;
  background: none;
  color: inherit;
  border: 0;
  border-radius: 50%;
}
.tag-chip .ui-button:hover {
  background: color-mix(in srgb, currentColor 12%, transparent);
}
.tag-chip .lucide {
  width: 14px;
  height: 14px;
}
.spoken {
  position: absolute;
  width: 1px;
  height: 1px;
  clip-path: inset(50%);
  overflow: hidden;
}
@keyframes tag-pop {
  from {
    opacity: 0;
    transform: scale(0.88);
  }
}
@media (pointer: coarse) {
  .tag-chip .ui-button {
    width: 28px;
    height: 28px;
  }
}
</style>
