<template>
  <div v-if="dirty && !inline" class="save-dock-space" aria-hidden="true"></div>
  <div
    :class="['save-dock', { inline, dirty }]"
    role="group"
    aria-label="设置操作"
  >
    <slot />
  </div>
</template>
<script setup lang="ts">
defineProps<{ inline?: boolean; dirty: boolean }>();
</script>
<style scoped>
.save-dock-space {
  height: 78px;
  flex: none;
}
.save-dock {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 9px;
  flex-wrap: wrap;
  background: transparent;
  max-width: 100%;
  min-width: 0;
  margin-left: auto;
}
.save-dock.dirty {
  position: fixed;
  inset-inline: 0;
  width: max-content;
  margin-inline: auto;
  bottom: max(24px, env(safe-area-inset-bottom));
  z-index: 20;
  padding: 9px 12px;
  animation: ui-arrive 0.34s var(--ease-spring);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 22px;
  border-color: color-mix(in srgb, var(--berry) 52%, var(--line));
  box-shadow: var(--ui-pop);
  max-width: calc(100vw - 32px);
}
.save-dock.dirty.inline,
dialog .save-dock.dirty {
  position: sticky;
  inset-inline: auto;
  margin-right: 0;
  bottom: 0;
  max-width: 100%;
  margin-left: auto;
}
dialog .save-dock-space {
  display: none;
}
@media (max-width: 760px) {
  .save-dock:not(.inline).dirty:not(dialog *) {
    bottom: calc(80px + env(safe-area-inset-bottom));
    padding: 7px 9px;
    gap: 6px;
    justify-content: center;
    max-width: calc(100vw - 24px);
  }
}
.save-dock :deep(.primary) {
  font-size: 14px;
}
.save-dock.dirty :deep(.dock-review) {
  min-height: 36px;
  white-space: nowrap;
}
.save-dock :deep(.dock-review) {
  color: var(--brand);
}
@media (max-width: 480px) {
  .save-dock :deep(.primary),
  .save-dock :deep(.secondary) {
    font-size: 13px;
    min-height: 38px;
    padding: 7px 11px;
    gap: 5px;
  }
  .save-dock :deep(.link) {
    font-size: 13px;
    gap: 4px;
  }
  .save-dock :deep(.dock-review svg) {
    display: none;
  }
  .save-dock :deep(.row) {
    gap: 7px;
  }
  .save-dock :deep(.restore-value) {
    width: 27px;
  }
}
@media (max-width: 380px) {
  .save-dock :deep(.primary svg) {
    display: none;
  }
}
</style>
