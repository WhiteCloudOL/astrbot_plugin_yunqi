<script setup lang="ts" generic="T extends string | number | boolean | null">
import { computed, nextTick, ref, useId, watch } from "vue";
import { useSelectPanel } from "./useSelectPanel";
import { Check, ChevronDown, Search, X } from "@lucide/vue";

type Option = {
  value: T;
  title: string;
  description?: string;
  disabled?: boolean;
  group?: string;
  keywords?: string;
  avatarKey?: string;
};
const props = defineProps<{
  label: string;
  modelValue: T;
  options: Readonly<Record<string, string>> | readonly Option[];
  placeholder?: string;
  search?: string;
  error?: string;
  disabled?: boolean;
}>();
const emit = defineEmits<{
  "update:modelValue": [value: T];
  change: [value: T];
}>();
const id = useId();
const input = ref<HTMLInputElement>();
const list = ref<HTMLUListElement>();
const query = ref("");
const cursor = ref(-1);
const batch = 72;
const rendered = ref(batch);
const choices = computed<readonly Option[]>(() =>
  Array.isArray(props.options)
    ? props.options
    : Object.entries(props.options).map(([value, title]) => ({
        value: value as T,
        title,
      })),
);
const selected = computed(() =>
  choices.value.find((o) => o.value === props.modelValue),
);
const hint = computed(() => props.error || selected.value?.description);
const title = computed(
  () => selected.value?.title || props.placeholder || "请选择",
);
const searchable = computed(() => choices.value.length > 7);
const words = (text: string) => text.normalize("NFKC").toLowerCase();
const index = computed(() =>
  choices.value.map((o) =>
    words([o.title, o.description, o.group, o.keywords, o.value].join(" ")),
  ),
);
const matches = computed(() => {
  const key = searchable.value && words(query.value.trim());
  if (!key) return choices.value;
  const tokens = key.split(/\s+/);
  return choices.value.filter((_, i) =>
    tokens.every((t) => index.value[i].includes(t)),
  );
});
const visible = computed(() => matches.value.slice(0, rendered.value));
const activeId = computed(() =>
  cursor.value < 0 ? undefined : id + "-" + cursor.value,
);
let typed = "";
let typedAt = 0;

const {
  trigger,
  panel,
  host,
  open,
  show: openPanel,
  hide,
  place,
} = useSelectPanel(
  () => searchable.value || !!hint.value,
  () => {
    (input.value || list.value)?.focus({ preventScroll: true });
    resetCursor();
  },
);

function show() {
  if (props.disabled || open.value) return;
  query.value = "";
  typed = "";
  return openPanel();
}

function loadMore() {
  const el = list.value;
  if (
    el &&
    el.scrollHeight - el.clientHeight - el.scrollTop < 128 &&
    rendered.value < matches.value.length
  )
    rendered.value += batch;
}

function highlight(at: number, step: 1 | -1 = 1) {
  const items = matches.value;
  while (items[at]?.disabled) at += step;
  if (!items[at]) return;
  cursor.value = at;
  if (at >= rendered.value) rendered.value = at + batch;
  nextTick(() => {
    const el = list.value;
    const option = el?.querySelector<HTMLElement>(".pointed");
    if (!el || !option) return;
    const r = option.getBoundingClientRect();
    const bounds = el.getBoundingClientRect();
    if (r.top < bounds.top) el.scrollTop += r.top - bounds.top;
    else if (r.bottom > bounds.bottom) el.scrollTop += r.bottom - bounds.bottom;
  });
}

function resetCursor() {
  cursor.value = -1;
  rendered.value = batch;
  const i = query.value
    ? -1
    : matches.value.findIndex(
        (o) => o.value === props.modelValue && !o.disabled,
      );
  highlight(Math.max(0, i));
}

function choose(option?: Option) {
  if (!option || option.disabled || props.disabled) return;
  hide();
  if (option.value === props.modelValue) return;
  emit("update:modelValue", option.value);
  emit("change", option.value);
}

function move(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return;
  if (e.key === "Tab") {
    hide();
    return;
  }
  const edit = e.target === input.value;
  const n = matches.value.length;
  if (e.key === "Escape") hide();
  else if (e.target instanceof HTMLButtonElement) return;
  else if (e.key === "Enter" || (!edit && e.key === " "))
    choose(matches.value[cursor.value]);
  else if (e.key === "ArrowDown") highlight(cursor.value + 1);
  else if (e.key === "ArrowUp")
    highlight(cursor.value < 0 ? n - 1 : cursor.value - 1, -1);
  else if (e.key === "PageDown" && cursor.value >= 0)
    highlight(Math.min(cursor.value + 6, n - 1), -1);
  else if (e.key === "PageUp" && cursor.value >= 0)
    highlight(Math.max(cursor.value - 6, 0));
  else if (!edit && e.key === "Home") highlight(0);
  else if (!edit && e.key === "End") highlight(n - 1, -1);
  else if (
    !edit &&
    e.key.length === 1 &&
    !e.altKey &&
    !e.ctrlKey &&
    !e.metaKey
  ) {
    typed = (e.timeStamp - typedAt < 700 ? typed : "") + words(e.key);
    typedAt = e.timeStamp;
    for (let offset = 1; offset <= n; offset++) {
      const i = (cursor.value + offset) % n;
      if (
        !matches.value[i].disabled &&
        words(matches.value[i].title).startsWith(typed)
      ) {
        highlight(i);
        break;
      }
    }
  } else return;
  e.preventDefault();
  e.stopPropagation();
}

watch([matches, query], ([rows, search], [previous, oldSearch]) => {
  if (!open.value) return;
  const current = previous[cursor.value];
  const index =
    current && search === oldSearch
      ? rows.findIndex((row) => !row.disabled && row.value === current.value)
      : -1;
  if (index < 0) resetCursor();
  else if (index !== cursor.value) highlight(index);
  nextTick(() => {
    if (!open.value) return;
    place();
    if (open.value && !panel.value?.contains(document.activeElement))
      (input.value || list.value)?.focus({ preventScroll: true });
  });
});
watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) hide(false);
  },
);
</script>
<template>
  <div class="search-select">
    <UiButton
      type="button"
      ref="trigger"
      :class="[
        'selectlike',
        { expanded: open, invalid: error, detailed: hint || $slots.icon },
      ]"
      :disabled="disabled"
      :aria-label="label + '，' + title + (hint ? ' ' + hint : '')"
      :aria-invalid="!!error"
      aria-haspopup="listbox"
      :aria-expanded="open"
      :aria-controls="open ? id : undefined"
      @click="open ? hide() : show()"
      @keydown.down.prevent="show"
      @keydown.up.prevent="show"
    >
      <slot name="icon" :option="selected" />
      <span class="value" :class="{ placeholder: !selected }">
        <strong :title="title">{{ title }}</strong>
        <small v-if="hint">{{ " " + hint }}</small>
      </span>
      <ChevronDown class="arrow" aria-hidden="true" />
    </UiButton>
    <Teleport v-if="open && host" :to="host">
      <div
        ref="panel"
        popover="manual"
        class="options"
        role="region"
        :aria-label="label + '选项'"
        @keydown="move"
        @click.stop
      >
        <div v-if="searchable" class="filter">
          <Search aria-hidden="true" />
          <UiInput
            ref="input"
            v-model="query"
            type="search"
            :placeholder="search || '输入关键词搜索'"
            role="combobox"
            :aria-expanded="open"
            :aria-controls="id"
            :aria-activedescendant="activeId"
            :aria-label="'搜索' + label"
            autocomplete="off"
            aria-autocomplete="list"
          />
          <UiButton
            v-if="query"
            type="button"
            class="icon"
            tabindex="-1"
            aria-label="清空搜索"
            @mousedown.prevent
            @click="
              query = '';
              input?.focus();
            "
          >
            <X />
          </UiButton>
        </div>
        <ul
          ref="list"
          :id="id"
          role="listbox"
          tabindex="-1"
          :aria-label="label"
          :aria-activedescendant="searchable ? undefined : activeId"
          @scroll.passive="loadMore"
        >
          <template
            v-for="(o, i) in visible"
            :key="typeof o.value + ':' + o.value"
          >
            <li
              v-if="o.group && o.group !== visible[i - 1]?.group"
              class="group"
              role="presentation"
            >
              {{ o.group }}
            </li>
            <li
              :id="id + '-' + i"
              role="option"
              :class="['row', { pointed: i === cursor }]"
              :aria-selected="o.value === modelValue"
              :aria-disabled="!!o.disabled"
              :aria-setsize="matches.length"
              :aria-posinset="i + 1"
              @pointermove="
                $event.pointerType === 'mouse' && !o.disabled && (cursor = i)
              "
              @mousedown.prevent
              @click="choose(o)"
            >
              <slot name="option-icon" :option="o" />
              <span class="value">
                <strong>{{ o.title }}</strong>
                <small v-if="o.description">{{ " " + o.description }}</small>
              </span>
              <Check v-if="o.value === modelValue" aria-hidden="true" />
            </li>
          </template>
          <li v-if="!matches.length" class="empty" role="presentation">
            {{ query ? "没有匹配的选项" : "暂无可选项" }}
          </li>
        </ul>
      </div>
    </Teleport>
  </div>
</template>
<style scoped>
.search-select {
  min-width: 0;
  max-width: 100%;
}
button.selectlike {
  justify-content: space-between;
  text-align: left;
  gap: 9px;
  transition:
    background var(--motion),
    border-color var(--motion),
    box-shadow var(--motion);
}
.selectlike.detailed {
  min-height: 58px;
  padding: 9px 13px;
}
.selectlike:not(:disabled):hover,
.selectlike.expanded {
  background: var(--selected);
  border-color: var(--accent);
}
.arrow {
  transition: transform var(--motion);
}
.expanded .arrow {
  transform: rotate(180deg);
}
.invalid .value small {
  color: var(--orange);
}
.value {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  flex: 1;
  min-width: 0;
  text-align: left;
  gap: 2px;
  overflow-wrap: anywhere;
  line-height: 1.45;
}
.value strong {
  font-size: 14px;
  font-weight: 450;
}
.selectlike:not(.detailed) strong {
  white-space: nowrap;
  min-width: 0;
  overflow: clip;
  text-overflow: ellipsis;
}
.detailed strong,
[aria-selected="true"] strong {
  font-weight: 600;
}
.value small {
  font-size: 12px;
  color: var(--muted);
}
.placeholder {
  color: var(--muted);
}
.options {
  position: fixed;
  inset: auto;
  margin: 0;
  border: 1px solid var(--border);
  border-radius: 15px;
  z-index: 100;
  background: var(--surface);
  color: var(--ink);
  padding: 6px;
  box-shadow:
    0 12px 34px color-mix(in srgb, var(--shade) 53%, transparent),
    0 2px 8px color-mix(in srgb, var(--shade) 14%, transparent);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  gap: 5px;
}
.options .filter {
  flex: none;
  margin: 2px;
}
.options input {
  min-width: 0;
}
.options ul {
  list-style: none;
  padding: 0;
  margin: 0;
  min-height: 42px;
  outline: none;
  overflow: auto;
  overscroll-behavior: contain;
}
.options li.row {
  min-height: 40px;
  padding: 8px 11px;
  border-radius: 10px;
  cursor: pointer;
  justify-content: space-between;
}
.options li + li {
  margin-top: 2px;
}
.options .group,
.empty {
  padding: 8px 11px;
  color: var(--muted);
  font-size: 13px;
}
.options .group {
  font-weight: 600;
}
.empty {
  text-align: center;
  padding-block: 18px;
}
li[aria-selected="true"] {
  color: var(--accent);
  background: var(--selected);
}
li.pointed {
  background: var(--soft);
}
li.pointed[aria-selected="true"] {
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 28%, transparent);
}
.options li[aria-disabled="true"] {
  color: var(--quiet);
  cursor: not-allowed;
}
.options .lucide {
  width: 17px;
}
@media (max-width: 640px) {
  .options li.row {
    min-height: 44px;
  }
  .options .filter input[type="search"] {
    font-size: 16px;
  }
}
</style>
