<script setup lang="ts">
import { onMounted, ref, shallowRef } from "vue";
import {
  ChevronRight,
  Clock3,
  NotebookText,
  SlidersHorizontal,
} from "@lucide/vue";
import Sheet from "./Sheet.vue";
import { clone, type Row } from "../state";
defineOptions({ inheritAttrs: false });
const props = defineProps<{
  title: string;
  summary?: string;
  record?: Row;
  autoOpen?: boolean;
  compact?: boolean;
  wide?: boolean;
}>();
const visible = ref(false),
  body = ref<HTMLElement>(),
  previous = shallowRef<Row>(),
  initial = shallowRef<Row>();
function show() {
  previous.value = props.record;
  initial.value = props.record && clone(props.record);
  visible.value = true;
}
function close(apply = false) {
  const current = props.record;
  if (current && previous.value === current && initial.value) {
    if (apply) {
      const invalid = body.value?.querySelector<HTMLInputElement>(":invalid");
      if (invalid) {
        invalid.reportValidity();
        return;
      }
    } else {
      for (const key of Object.keys(current))
        if (!(key in initial.value)) delete current[key];
      Object.assign(current, initial.value);
    }
  }
  visible.value = false;
  initial.value = undefined;
  previous.value = undefined;
}
onMounted(() => {
  if (props.autoOpen) show();
});
</script>
<template>
  <UiButton
    v-bind="$attrs"
    type="button"
    class="dialog-row"
    :class="{ compact }"
    @click="show"
    aria-haspopup="dialog"
    :aria-expanded="visible"
  >
    <slot name="icon"
      ><Clock3 v-if="compact" /><SlidersHorizontal
        v-else-if="record" /><NotebookText v-else
    /></slot>
    <span>{{ title }}</span>
    <small v-if="summary" class="truncate" :title="summary">{{
      summary
    }}</small>
    <ChevronRight />
  </UiButton>
  <Sheet v-if="visible" :title="title" :wide="wide" center @close="close()">
    <div class="stack tight" ref="body"><slot :close="close" /></div>
    <template #footer>
      <UiButton type="button" class="secondary" @click="close()">
        {{ record ? "取消" : "关闭" }}
      </UiButton>
      <UiButton
        v-if="record"
        type="button"
        class="primary"
        v-check-dates
        @click="close(true)"
      >
        应用到草稿
      </UiButton>
    </template>
  </Sheet>
</template>
<style scoped>
.dialog-row {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 10px;
  width: 100%;
  min-height: 48px;
  padding: 11px 13px;
  border-radius: 13px;
  border: 1px solid var(--line);
  font-weight: 550;
  text-align: left;
  background: var(--surface);
  font-size: 0.94rem;
}
.dialog-row > span {
  flex: 1;
  overflow-wrap: anywhere;
}
.dialog-row small {
  max-width: 48%;
  font-weight: 400;
}
.dialog-row > svg:first-child {
  color: var(--accent);
  width: 17px;
  height: 17px;
}
.dialog-row > svg:last-child {
  width: 15px;
  color: var(--muted);
  height: 15px;
}
.dialog-row:hover {
  background: var(--subtle);
  border-color: var(--focus);
  color: var(--accent);
}
.dialog-row.compact {
  border: none;
  padding: 4px 6px;
  color: var(--muted);
  min-height: 31px;
  width: fit-content;
  font-weight: 400;
  font-size: 0.85rem;
  gap: 6px;
}
.dialog-row.compact small {
  max-width: none;
}
.dialog-row.compact > svg {
  height: 14px;
  width: 14px;
}
@media (max-width: 480px) {
  .dialog-row {
    font-size: 0.92rem;
    gap: 8px;
    padding: 10px;
  }
  .dialog-row small {
    max-width: 42%;
    font-size: 0.8rem;
  }
}
</style>
