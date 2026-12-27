<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { ArrowRight, Check, ListChecks } from "@lucide/vue";
import type { Row } from "../state";
import { draftChanges, type Change } from "../draftChanges";
import Sheet from "./Sheet.vue";

const props = defineProps<{
  draft: Row;
  invalid?: boolean;
  inherited?: Row;
  scope?: string;
  additional?: Change[];
}>();
const emit = defineEmits<{ save: [] }>();
const reviewing = ref(false);
const changes = computed(() => [
  ...(props.additional || []),
  ...draftChanges(props.draft.original, props.draft.form, props.inherited),
]);
defineExpose({
  open() {
    if (changes.value.length) reviewing.value = true;
  },
});
async function save() {
  if (props.invalid || !changes.value.length) return;
  reviewing.value = false;
  await nextTick();
  emit("save");
}
</script>
<template>
  <UiButton
    v-if="changes.length"
    class="link dock-review"
    aria-haspopup="dialog"
    title="预览改动前后的差异"
    v-check-dates
    @click="reviewing = true"
  >
    <ListChecks /><span>已改 {{ changes.length }} 项</span
    ><strong>预览<span>差异</span></strong>
  </UiButton>
  <Sheet
    v-if="reviewing"
    title="改动预览"
    :sub="(scope ? scope + ' · ' : '') + changes.length + ' 项改动尚未保存'"
    center
    @close="reviewing = false"
  >
    <slot />
    <section class="change" v-for="change in changes" :key="change.path">
      <h3>{{ change.label }}</h3>
      <div class="compare">
        <p><small>修改前</small>{{ change.before }}</p>
        <ArrowRight aria-hidden="true" />
        <p><small>修改后</small>{{ change.after }}</p>
      </div>
    </section>
    <span v-if="invalid" class="callout warn"
      >请先返回检查未填完整的内容或更新已变更的设置。</span
    >
    <template #footer>
      <UiButton class="secondary" @click="reviewing = false">回到编辑</UiButton>
      <UiButton
        class="primary"
        :disabled="invalid || !changes.length"
        @click="save"
        ><Check />确认保存</UiButton
      >
    </template>
  </Sheet>
</template>
<style scoped>
.dock-review strong {
  font-size: 13px;
  font-weight: 650;
  border-left: 1px solid var(--border);
  padding-left: 10px;
}
@media (max-width: 680px) {
  .dock-review strong {
    padding-left: 5px;
  }
  .dock-review strong span {
    display: none;
  }
}

.change {
  display: grid;
  gap: 10px;
  min-width: 0;
}
.change h3 {
  font-size: 15px;
  overflow-wrap: anywhere;
}
.compare {
  display: grid;
  align-items: stretch;
  gap: 10px;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
}
.compare > svg {
  align-self: center;
  width: 16px;
  color: var(--muted);
}
.compare p {
  padding: 12px 14px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  font-size: 14px;
  background: var(--subtle);
  border-radius: 15px;
  min-width: 0;
  margin: 0;
  color: var(--ink);
}
.compare small {
  display: block;
  font-size: 12px;
  color: var(--muted);
  margin-bottom: 6px;
}
.compare p:last-child {
  background: var(--tint);
}
.compare p:last-child small {
  color: var(--brand);
}
@media (max-width: 620px) {
  .compare {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
  }
  .compare > svg {
    display: none;
  }
}
</style>
