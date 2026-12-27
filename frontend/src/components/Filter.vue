<script setup lang="ts">
import { Search, X } from "@lucide/vue";
const value = defineModel<string>({ required: true });
defineProps<{ placeholder: string }>();
</script>
<template>
  <div class="filter">
    <Search /><UiInput
      v-model="value"
      type="search"
      :aria-label="placeholder"
      :placeholder="placeholder"
      maxlength="120"
    /><UiButton
      v-if="value"
      class="icon"
      aria-label="清空搜索"
      @click="value = ''"
    >
      <X />
    </UiButton>
  </div>
</template>
