<script setup lang="ts">
import { ChevronDown, SlidersHorizontal } from "@lucide/vue";
import { ref, computed } from "vue";
import { permissions } from "../labels";
import type { Row } from "../state";
import PermissionRow from "./PermissionRow.vue";
const props = defineProps<{ detail: Row; keys?: string[] }>();
const model = defineModel<Row>({ required: true });
const only = ref(false);
const quick = ["learn", "jargon", "memory", "relay_send"];
const items = computed(() =>
  (props.keys || Object.keys(permissions)).filter(
    (k) =>
      !only.value || (model.value[k] && model.value[k].effect !== "inherit"),
  ),
);
const main = computed(() =>
  quick.filter(
    (k) =>
      (props.keys || Object.keys(permissions)).includes(k) &&
      (k !== "relay_send" || props.detail.kind !== "group"),
  ),
);
const more = computed(() => items.value.filter((k) => !main.value.includes(k)));
</script>
<template>
  <div class="permission-groups">
    <div class="primary-permissions">
      <slot name="first" />
      <PermissionRow
        v-for="k in main"
        :key="k"
        :detail="detail"
        :purpose="k"
        v-model="model"
        quick
      />
      <slot name="after" />
    </div>
    <details class="more-permissions">
      <summary>
        <SlidersHorizontal />更多权限<span>回复、资料、图片和语音等</span
        ><ChevronDown />
      </summary>
      <label class="check inline">
        <UiInput type="checkbox" v-model="only" />只看改过的项
      </label>
      <PermissionRow
        v-for="k in more"
        :key="k"
        :detail="detail"
        :purpose="k"
        v-model="model"
      />
      <p v-if="!more.length" class="muted">这组权限还没有单独改动。</p>
    </details>
  </div>
</template>
<style scoped>
.permission-groups {
  display: grid;
  container-type: inline-size;
  min-width: 0;
}
.primary-permissions {
  display: flex;
  flex-direction: column;
}
.primary-permissions > :not(:first-child) {
  border-top: 1px solid var(--line);
}
.more-permissions {
  border-top: 1px solid var(--line);
  padding-top: 9px;
}
.more-permissions summary {
  list-style: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 32px;
  font-size: 14px;
  font-weight: 600;
}
.more-permissions summary::-webkit-details-marker {
  display: none;
}
.more-permissions summary:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: 2px;
}
.more-permissions summary svg {
  color: var(--brand);
  width: 17px;
  height: 17px;
  flex: none;
}
.more-permissions[open] summary svg:last-child {
  transform: rotate(180deg);
}
.more-permissions summary span {
  font-size: 13px;
  font-weight: 450;
  color: var(--muted);
  margin-left: auto;
}
.more-permissions .check {
  margin: 15px 0 8px;
}
@container (max-width:380px) {
  .more-permissions summary span {
    display: none;
  }
  .more-permissions summary svg:last-child {
    margin-left: auto;
  }
}
</style>
