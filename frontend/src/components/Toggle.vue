<script setup lang="ts">
const value = defineModel<boolean>({ required: true });
defineProps<{ label: string; disabled?: boolean }>();
</script>
<template>
  <UiButton
    type="button"
    class="toggle"
    role="switch"
    :aria-checked="!!value"
    :aria-label="label"
    :disabled="disabled"
    @click="value = !value"
  >
    <span />
  </UiButton>
</template>
