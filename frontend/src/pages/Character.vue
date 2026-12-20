<script setup lang="ts">
import { defineAsyncComponent, type Component } from "vue";
import { state } from "../state";
const life = defineAsyncComponent(() => import("./Life.vue"));
const library = defineAsyncComponent(() => import("./Library.vue"));
const content: Record<string, Component> = {
  calendar: life,
  journal: life,
  books: library,
  persona: defineAsyncComponent(() => import("./Persona.vue")),
};
</script>
<template><component :is="content[state.page]" /></template>
