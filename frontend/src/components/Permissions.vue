<script setup lang="ts">
import { ref, computed } from "vue";
import { permissions } from "../labels";
import type { Row } from "../state";
import PermissionRow from "./PermissionRow.vue";
const props = defineProps<{ detail: Row; keys?: string[] }>();
const model = defineModel<Row>({ required: true });
const only = ref(false);
const items = computed(() =>
  (props.keys || Object.keys(permissions)).filter(
    (k) =>
      !only.value ||
      (model.value[k] && model.value[k].effect !== "inherit") ||
      props.detail.effects[k]?.source === "本人拒绝",
  ),
);
</script>
<template>
  <div>
    <label class="check inline"
      ><input type="checkbox" v-model="only" />只看改过的项</label
    >
    <PermissionRow
      v-for="k in items"
      :key="k"
      :detail="detail"
      :purpose="k"
      v-model="model"
    />
    <p v-if="!items.length" class="muted">这一组没有单独修改的项。</p>
  </div>
</template>
