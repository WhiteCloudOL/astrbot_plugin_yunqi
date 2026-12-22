<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { useSelectPanel } from "./useSelectPanel";
import { Check, ChevronDown, X } from "@lucide/vue";
import { useList, type Row } from "../state";
import Filter from "./Filter.vue";
import More from "./More.vue";

const props = withDefaults(
  defineProps<{
    op?: string;
    kind?: string;
    group?: string;
    placeholder?: string;
    nullable?: boolean;
    field?: string;
    filter?: (r: Row) => boolean;
    caption?: string;
  }>(),
  { op: "people", kind: "", group: "", placeholder: "请选择", field: "id" },
);
const value = defineModel<string>({ default: "" });
const emit = defineEmits<{ change: [r: Row] }>();
const selected = ref<Row>();
const { trigger, open, panel, host, show, hide } = useSelectPanel(
  () => true,
  () => panel.value?.querySelector("input")?.focus({ preventScroll: true }),
);
const list = useList(
  () => props.op,
  () => ({ kind: props.kind, group: props.group, limit: 30 }),
  80,
  () => open.value || (!!value.value && !props.caption),
);
watch(open, (visible) => {
  if (!visible) list.search = "";
});
const options = computed(() =>
  props.filter ? list.rows.filter(props.filter) : list.rows,
);
const label = (r: Row) => r.label || r.title || r.name || r.topic || "未命名";
const picked = computed(
  () =>
    options.value.find((r) => r[props.field] === value.value) ||
    (selected.value?.[props.field] === value.value
      ? selected.value
      : undefined),
);
function choose(r?: Row) {
  selected.value = r;
  value.value = r?.[props.field] || "";
  hide();
  emit("change", r || {});
}
</script>
<template>
  <div class="picker">
    <button
      type="button"
      class="selectlike row between"
      ref="trigger"
      :aria-label="placeholder + (picked ? '，' + label(picked) : '')"
      :aria-expanded="open"
      @click="open ? hide() : show()"
    >
      <span class="truncate" :class="{ muted: !value }">{{
        !value
          ? placeholder
          : picked
            ? label(picked)
            : caption || "已选择 · " + value.slice(-6)
      }}</span><ChevronDown />
    </button>
    <Teleport v-if="open && host" :to="host">
      <div
        class="choices"
        ref="panel"
        popover="manual"
        @click.stop
        @keydown.esc="
          if (!$event.isComposing) {
            $event.preventDefault();
            $event.stopPropagation();
            hide();
          }
        "
      >
        <div class="row">
          <Filter v-model="list.search" placeholder="按名称搜索" /><button
            class="icon"
            aria-label="关闭选项"
            title="关闭选项"
            type="button"
            @click.prevent="hide()"
          >
            <X />
          </button>
        </div>
        <button
          v-if="nullable"
          type="button"
          @click="choose()"
          class="choice muted"
        >
          {{ placeholder }}
        </button>
        <button
          type="button"
          v-for="r in options"
          :key="r.id"
          class="choice row"
          @click="choose(r)"
        >
          <slot name="option" :item="r"
            ><span class="grow"
              >{{ label(r)
              }}<small v-if="r.id"> · {{ r.id.slice(-6) }}</small></span
            ></slot
          ><Check v-if="r[field] === value" />
        </button>
        <More :list="list" empty="没有找到匹配项" />
        <p v-if="!options.length && list.rows.length && !list.end">
          没有符合可见范围的选项
        </p>
      </div>
    </Teleport>
  </div>
</template>
