<script setup lang="ts">
const value = defineModel<boolean>({ required: true });
defineProps<{ label: string; disabled?: boolean }>();
</script>
<template>
  <button
    type="button"
    class="toggle"
    role="switch"
    :aria-checked="!!value"
    :aria-label="label"
    :disabled="disabled"
    @click="value = !value"
  >
    <span />
  </button>
</template>
