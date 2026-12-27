<script setup lang="ts">
import type { Component } from "vue";
import { RotateCcw } from "@lucide/vue";
import Toggle from "./Toggle.vue";
import HelpTip from "./HelpTip.vue";

defineProps<{
  icon: Component;
  tone?: "mint" | "peach" | "sky" | "lilac" | "berry";
  title: string;
  description: string;
  help?: string;
  hint?: string;
  parent: string;
  own: boolean;
  blocked?: boolean;
  disabled?: boolean;
}>();
const enabled = defineModel<boolean>({ required: true });
const emit = defineEmits<{ reset: [] }>();
</script>

<template>
  <div class="contact-rule">
    <span class="rule-icon" :class="tone"
      ><component :is="icon" aria-hidden="true"
    /></span>
    <div class="copy">
      <strong>
        {{ title }}<HelpTip v-if="help" :label="title + '说明'" :text="help" />
      </strong>
      <p>{{ description }}</p>
      <small class="warm-text" v-if="hint">{{ hint }}</small>
    </div>
    <div class="metadata">
      <UiButton
        type="button"
        v-if="own"
        class="source own"
        :title="'恢复' + parent"
        :aria-label="title + ' · 单独调整，恢复' + parent"
        :disabled="disabled"
        @click="emit('reset')"
        >单独调整<RotateCcw aria-hidden="true"
      /></UiButton>
      <span class="source" v-else>{{
        parent === "默认值" ? parent : "沿用" + parent
      }}</span>
      <slot />
    </div>
    <div class="setting">
      <slot name="control"
        ><Toggle
          v-model="enabled"
          :label="title"
          :disabled="disabled || blocked"
      /></slot>
    </div>
  </div>
</template>
<style scoped>
.contact-rule {
  scroll-margin-block: calc(var(--mast-height, 74px) + 20px) 165px;
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr) auto auto;
  gap: 5px 15px;
  align-items: center;
  padding: 18px 0;
  min-width: 0;
}
.rule-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border-radius: 15px;
  color: var(--brand);
  background: var(--tint);
}
.rule-icon svg {
  width: 21px;
  height: 21px;
}
.mint {
  background: var(--mint);
  color: var(--ok);
}
.peach {
  background: var(--peach);
  color: var(--orange);
}
.sky {
  background: var(--sky-bg);
  color: var(--sky);
}
.lilac {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.copy {
  display: grid;
  gap: 3px;
  min-width: 0;
}
.copy strong {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 15px;
  font-weight: 650;
  line-height: 1.55;
  margin: 0;
}
.copy p {
  font-size: 13px;
  line-height: 1.6;
  color: var(--muted);
  margin: 0;
}
.copy small {
  font-size: 12px;
}
.metadata {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 3px;
  min-width: 0;
}
.contact-rule .source {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  line-height: 1.5;
  min-height: 26px;
  padding: 4px 10px;
  color: var(--muted);
  background: var(--subtle);
  font-weight: 550;
  border-radius: 999px;
  white-space: nowrap;
}
.contact-rule .source.own {
  color: var(--brand);
  background: var(--tint);
}
.source svg {
  width: 14px;
  height: 14px;
}
.metadata :deep(button),
.setting :deep(button) {
  scroll-margin-block: calc(var(--mast-height, 74px) + 18px) 175px;
}
.setting {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
}
@container (max-width:540px) {
  .contact-rule {
    grid-template-columns: 36px minmax(0, 1fr) auto;
    gap: 8px 10px;
    padding: 16px 0;
    align-items: start;
  }
  .rule-icon {
    width: 36px;
    height: 36px;
    border-radius: 13px;
  }
  .rule-icon svg {
    width: 19px;
    height: 19px;
  }
  .setting {
    grid-column: 3;
    grid-row: 1;
    padding-top: 2px;
  }
  .metadata {
    grid-column: 2/-1;
    grid-row: 2;
    flex-direction: row;
    align-items: center;
    flex-wrap: wrap;
    gap: 4px 10px;
  }
  .contact-rule .source {
    padding: 3px 8px;
  }
  .copy strong {
    font-size: 14px;
  }
}
</style>
