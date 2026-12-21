<script setup lang="ts">
import DialogRow from "./DialogRow.vue";
import SearchSelect from "./SearchSelect.vue";
import { computed } from "vue";
import { permissions } from "../labels";
import type { Row } from "../state";
import DateField from "./DateField.vue";
import InheritedField from "./InheritedField.vue";
const props = defineProps<{ purpose: string; detail: Row }>();
const model = defineModel<Row>({ required: true });
const current = computed(() => props.detail.effects[props.purpose]);
const local = computed(() => model.value[props.purpose]?.effect || "inherit");
const locks = computed(
  () =>
    current.value?.hard &&
    current.value.source !==
      (
        { group: "本群", private: "本次私聊", member: "当前成员" } as Record<
          string,
          string
        >
      )[props.detail.kind],
);
const note = computed(() => locks.value ? "上层已禁止，当前设置不能放宽限制" : "");
function set(effect: string) {
  if (effect === "inherit" && !props.detail.permissions[props.purpose]) {
    delete model.value[props.purpose];
    return;
  }
  model.value[props.purpose] = {
    effect,
    expires_at:
      effect === "inherit"
        ? null
        : model.value[props.purpose]?.expires_at || null,
  };
}
</script>
<template>
  <div class="perm" :id="'permission-' + purpose" tabindex="-1">
    <InheritedField
      :title="permissions[purpose]"
      :effective="current?.allowed ? '当前允许' : '当前不允许'"
      :source="current?.source || '角色默认'"
      :restricted="note"
      :custom="local !== 'inherit'"
      @reset="set('inherit')"
    >
      <SearchSelect
        :model-value="local"
        @change="set"
        :label="permissions[purpose]"
        :options="[
          { value: 'inherit', title: '继承' },
          { value: 'allow', title: '允许', disabled: !!locks },
          { value: 'deny', title: '禁止' },
        ]"
      />
    </InheritedField>
    <DialogRow
      v-if="local !== 'inherit'"
      compact
      title="权限有效期"
      :summary="model[purpose].expires_at ? '已设置' : '长期'"
      :record="model[purpose]"
    >
      <DateField v-model="model[purpose].expires_at" label="权限截止时间" />
    </DialogRow>
  </div>
</template>
