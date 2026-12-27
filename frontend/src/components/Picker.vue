<script setup lang="ts">
import { ref, computed, watch, useId } from "vue";
import { useSelectPanel } from "./useSelectPanel";
import { Check, ChevronDown, X } from "@lucide/vue";
import { useList, type Row } from "../state";
import Filter from "./Filter.vue";
import More from "./More.vue";

const props = withDefaults(
  defineProps<{
    op?: string;
    kind?: string;
    adapter?: string;
    group?: string;
    placeholder?: string;
    nullable?: boolean;
    disabled?: boolean;
    field?: string;
    filter?: (r: Row) => boolean;
    caption?: string;
  }>(),
  { op: "people", kind: "", group: "", placeholder: "请选择", field: "id" },
);
const value = defineModel<string>({ default: "" });
const id = useId();
const emit = defineEmits<{ change: [r: Row] }>();
const selected = ref<Row>();
const { trigger, open, panel, host, show, hide } = useSelectPanel(
  () => true,
  () => panel.value?.querySelector("input")?.focus({ preventScroll: true }),
);
const list = useList(
  () => props.op,
  () => ({
    kind: props.kind,
    group: props.group,
    limit: 30,
    ...(props.adapter && props.op === "people"
      ? { adapter: props.adapter }
      : {}),
  }),
  80,
  () => open.value || (!!value.value && !props.caption),
);
watch(open, (visible) => {
  if (!visible) list.search = "";
});
watch(
  () => [props.op, props.kind, props.group, props.field, props.adapter],
  () => {
    selected.value = undefined;
  },
);
const options = computed(() =>
  props.filter ? list.rows.filter(props.filter) : list.rows,
);
const label = (r: Row) => r.label || r.title || r.name || r.topic || "未命名";
const picked = computed(
  () =>
    options.value.find((r) => r[props.field] === value.value) ||
    (selected.value?.[props.field] === value.value &&
    (!props.filter || props.filter(selected.value))
      ? selected.value
      : undefined),
);
const display = computed(() => {
  if (!value.value) return props.placeholder;
  return picked.value
    ? label(picked.value)
    : props.caption || "已选择 · " + String(value.value).slice(-6);
});
function choose(r?: Row) {
  selected.value = r;
  value.value = r?.[props.field] || "";
  hide();
  emit("change", r || {});
}
function move(event: KeyboardEvent) {
  const menu = panel.value;
  if (!menu || event.isComposing || event.keyCode === 229) return;
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  const edit = target instanceof HTMLInputElement;
  const confirm = edit && event.key === "Enter";
  if (event.key === "Tab") {
    const stops = menu.querySelectorAll("input:enabled,button:enabled");
    if (target === stops[event.shiftKey ? 0 : stops.length - 1]) hide();
    return;
  }
  if (event.key === "Escape") hide();
  else if (confirm && (list.loading || !options.value.length)) {
    // Empty results must never activate the nullable reset button.
    event.preventDefault();
    event.stopPropagation();
    return;
  } else if (
    confirm &&
    list.search.trim() &&
    options.value.length === 1 &&
    !list.end
  ) {
    choose(options.value[0]);
  } else if (
    confirm ||
    event.key === "ArrowDown" ||
    event.key === "ArrowUp" ||
    (!edit && (event.key === "Home" || event.key === "End"))
  ) {
    const items = [
      ...menu.querySelectorAll<HTMLElement>(":scope > button:enabled"),
    ];
    const index = items.indexOf(target);
    let item: HTMLElement | undefined;
    if (confirm || (edit && event.key === "ArrowDown"))
      item = items.find((el) => el.matches(".choice.row"));
    else if (event.key === "Home") item = items[0];
    else if (event.key === "End") item = items.at(-1);
    else if (event.key === "ArrowDown")
      item = items[Math.min(index + 1, items.length - 1)];
    else item = index < 0 ? items.at(-1) : items[index - 1];
    if (item) {
      item.focus({ preventScroll: true });
      const rect = item.getBoundingClientRect();
      const top = menu.firstElementChild!.getBoundingClientRect().bottom;
      const bottom = menu.getBoundingClientRect().bottom - 5;
      if (rect.top < top) menu.scrollTop += rect.top - top;
      else if (rect.bottom > bottom) menu.scrollTop += rect.bottom - bottom;
    } else menu.querySelector("input")?.focus();
  } else return;
  event.preventDefault();
  event.stopPropagation();
}
</script>
<template>
  <div class="picker">
    <UiButton
      type="button"
      class="selectlike row between"
      ref="trigger"
      :disabled="disabled"
      :aria-label="value ? placeholder + '，' + display : placeholder"
      :aria-expanded="open"
      aria-haspopup="dialog"
      :aria-controls="open ? id : undefined"
      @click="open ? hide() : show()"
      @keydown.down.prevent="show"
      @keydown.up.prevent="show"
    >
      <span class="truncate" :class="{ muted: !value }">{{
        display
      }}</span><ChevronDown />
    </UiButton>
    <Teleport v-if="open && host" :to="host">
      <div
        class="choices"
        ref="panel"
        popover="manual"
        role="dialog"
        :aria-label="placeholder"
        :aria-busy="list.loading"
        :id="id"
        @click.stop
        @keydown="move"
      >
        <div class="row">
          <Filter v-model="list.search" placeholder="按名称搜索" /><UiButton
            class="icon"
            aria-label="关闭选项"
            title="关闭选项"
            type="button"
            @click.prevent="hide()"
          >
            <X />
          </UiButton>
        </div>
        <UiButton
          v-if="nullable"
          type="button"
          @click="choose()"
          class="choice muted"
          :aria-pressed="!value"
        >
          {{ placeholder }}
        </UiButton>
        <UiButton
          type="button"
          v-for="r in options"
          :key="r.id"
          class="choice row"
          :aria-pressed="r[field] === value"
          @click="choose(r)"
        >
          <slot name="option" :item="r"
            ><span class="grow"
              >{{ label(r)
              }}<small v-if="r.id"> · {{ r.id.slice(-6) }}</small></span
            ></slot
          ><Check v-if="r[field] === value" />
        </UiButton>
        <More :list="list" empty="没有找到匹配项" />
        <p v-if="!options.length && list.rows.length && !list.end">
          没有符合可见范围的选项
        </p>
      </div>
    </Teleport>
  </div>
</template>
<style scoped>
.choices {
  overflow-wrap: anywhere;
}
.choices > button:focus-visible {
  outline-offset: -3px;
}
@media (pointer: coarse) {
  .choices :deep(input[type="search"]) {
    font-size: 16px;
  }
}
</style>
