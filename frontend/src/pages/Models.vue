<script setup lang="ts">
import { defineAsyncComponent, type Component } from "vue";
import { state } from "../state";
const views: Record<string, Component> = {
  defaults: defineAsyncComponent(() => import("../components/ModelSetup.vue")),
  usage: defineAsyncComponent(() => import("./Usage.vue")),
  models: defineAsyncComponent(() => import("./Providers.vue")),
  limits: defineAsyncComponent(() => import("./Limits.vue")),
  prompts: defineAsyncComponent(() => import("./Prompts.vue")),
};
</script>
<template><component :is="views[state.page]" /></template>
