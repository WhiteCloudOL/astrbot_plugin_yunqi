<script setup lang="ts">
import type { Component } from "vue";

defineProps<{
  icon: Component;
  tone?: "mint" | "sky" | "lilac" | "peach";
  title: string;
  hint?: string;
}>();
</script>

<template>
  <header class="setting-title">
    <div class="lead">
      <span :class="['emblem', tone]"
        ><component :is="icon" aria-hidden="true"
      /></span>
      <div class="main">
        <h2>{{ title }}<slot name="help" /></h2>
        <small v-if="hint">{{ hint }}</small>
      </div>
    </div>
    <slot />
  </header>
</template>
<style scoped>
.setting-title,
.lead,
.main h2,
.emblem {
  display: flex;
  align-items: center;
  min-width: 0;
}
.setting-title {
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 10px;
}
.lead {
  gap: 10px;
}
.main {
  min-width: 0;
}
.main h2 {
  font-size: clamp(16px, 1.25vw, 18px);
  gap: 6px;
  line-height: 1.35;
}
.main small {
  font-size: 13px;
  line-height: 1.45;
  margin-top: 3px;
  display: block;
  color: var(--muted);
}
.emblem {
  flex: none;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 12px;
  color: var(--brand);
  background: var(--tint);
}
.emblem svg {
  width: 19px;
  height: 19px;
}
.emblem.mint {
  color: var(--ok);
  background: var(--mint);
}
.emblem.sky {
  color: var(--sky);
  background: var(--sky-bg);
}
.emblem.lilac {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.emblem.peach {
  color: var(--orange);
  background: var(--peach);
}
@media (max-width: 480px) {
  .emblem {
    width: 30px;
    height: 30px;
    border-radius: 10px;
  }
  .lead {
    gap: 7px;
  }
  .main small {
    font-size: 12px;
  }
}
</style>
