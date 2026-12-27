<script setup lang="ts">
import { computed } from "vue";
import { state } from "../state";
import { roleName, type Selection } from "../platforms";
import SearchSelect from "./SearchSelect.vue";
const props = defineProps<{
  roles: Selection[];
  disabled: boolean;
  modelValue: string;
}>();
const emit = defineEmits<{ "update:modelValue": [id: string] }>();
const options = computed(() => {
  const available = new Set(props.roles.map((r) => r.world));
  return state.worlds
    .filter((w) => available.has(w.id))
    .map((w) => ({
      value: w.id,
      title: roleName(w),
      avatarKey: w.avatar_key,
      keywords: [w.persona_name, w.group_key, w.adapter].join(" "),
    }));
});
</script>
<template>
  <div class="switch-role">
    <SearchSelect
      label="切换配置角色"
      :disabled="disabled"
      :model-value="modelValue"
      :options="options"
      search="搜索角色或人设"
      @update:model-value="emit('update:modelValue', $event)"
    />
  </div>
</template>
<style scoped>
.switch-role {
  max-width: 100%;
  width: min(70%, 295px);
  min-width: min(170px, 100%);
}
.switch-role :deep(.selectlike) {
  background: var(--tint);
  border-color: transparent;
  color: var(--accent);
  min-height: 36px;
  padding: 6px 13px;
  border-radius: 999px;
}
.switch-role :deep(.selectlike:hover) {
  border-color: var(--berry);
}
</style>
