<script setup lang="ts">
import type { PublisherOption } from "../publication";
import RoleAvatar from "./RoleAvatar.vue";
import SearchSelect from "./SearchSelect.vue";

defineProps<{
  label: string;
  options: PublisherOption[];
  placeholder?: string;
  error?: string;
}>();
const model = defineModel<string>({ required: true });
</script>
<template>
  <SearchSelect
    v-model="model"
    :label="label"
    :options="options"
    :placeholder="placeholder"
    :error="error"
  >
    <template #icon="{ option }">
      <RoleAvatar
        v-if="option?.avatarKey"
        :account="option.avatarKey"
        :label="option.title"
      />
    </template>
    <template #option-icon="{ option }">
      <RoleAvatar
        v-if="option.avatarKey"
        :account="option.avatarKey"
        :label="option.title"
      />
    </template>
  </SearchSelect>
</template>
