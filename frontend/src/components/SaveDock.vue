<template>
  <div class="save-dock-space" aria-hidden="true"></div>
  <div
    :class="['save-dock', { inline: inline }]"
    role="group"
    aria-label="设置操作"
  >
    <slot />
  </div>
</template>
<script setup lang="ts">
defineProps<{ inline?: boolean }>();
</script>
<style scoped>
.save-dock-space {
  height: 54px;
  flex: none;
}
.save-dock {
  position: fixed;
  right: clamp(16px, 2.4vw, 36px);
  bottom: max(24px, env(safe-area-inset-bottom));
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 9px;
  padding: 8px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 15px;
  box-shadow: 0 8px 28px rgb(20 30 75 / 12%);
  max-width: calc(100vw - 32px);
}
.save-dock.inline {
  position: sticky;
  right: auto;
  bottom: 0;
  max-width: 100%;
  margin-left: auto;
}
.save-dock-space:has(+ .inline) {
  display: none;
}
@media (max-width: 680px) {
  .save-dock:not(.inline) {
    bottom: calc(74px + env(safe-area-inset-bottom));
    right: 12px;
    max-width: calc(100vw - 24px);
  }
}
</style>
