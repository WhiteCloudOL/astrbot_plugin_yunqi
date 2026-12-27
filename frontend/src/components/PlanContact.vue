<script setup lang="ts">
import { defineAsyncComponent } from "vue";
import Sheet from "./Sheet.vue";

const People = defineAsyncComponent(() => import("../pages/People.vue"));
defineProps<{
  contact: string;
  label: string;
  tab?: "policy" | "access";
}>();
defineEmits<{ close: [] }>();
</script>
<template>
  <Sheet
    wide
    :title="label ? label + ' · 会话设置' : '会话设置'"
    @close="$emit('close')"
  >
    <People :key="contact" :contact="contact" :initial-tab="tab || 'policy'" />
  </Sheet>
</template>
