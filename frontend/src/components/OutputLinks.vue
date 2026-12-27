<script setup lang="ts">
import { defineAsyncComponent, ref } from "vue";
import { MessagesSquare, AudioLines } from "@lucide/vue";
import { go } from "../state";
import { outputScope } from "../output";
import Sheet from "./Sheet.vue";
const OutputPage = defineAsyncComponent(
  () => import("../pages/OutputPage.vue"),
);
const props = defineProps<{
  contact?: string;
  channel: string;
  level?: string;
  endpoint?: string;
  embedded?: boolean;
  caption?: string;
}>();
type Section = "messages" | "speech";
const section = ref<Section>();
function open(key: Section) {
  if (props.embedded && props.contact) {
    section.value = key;
    return;
  }
  go(key, {
    ...outputScope(
      props.level || (props.contact ? "contact" : "global"),
      props.endpoint || "",
      props.contact || "",
    ),
    channel: props.channel,
  });
}
</script>
<template>
  <div
    class="output-links"
    :class="{ tools: embedded && $slots.default }"
    role="group"
    aria-label="会话操作"
  >
    <UiButton type="button" @click="open('messages')">
      <span><MessagesSquare /></span>消息设置
    </UiButton>
    <UiButton type="button" class="speech" @click="open('speech')">
      <span><AudioLines /></span>语音设置
    </UiButton>
    <slot />
  </div>
  <Sheet
    v-if="section && contact"
    :title="section === 'messages' ? '消息设置' : '语音设置'"
    :sub="caption"
    wide
    @close="section = undefined"
  >
    <OutputPage
      :key="contact + section"
      :person="contact"
      :initial-scene="channel"
      :section="section"
      embedded
    />
  </Sheet>
</template>
<style scoped>
.output-links {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(126px, 100%), 1fr));
  gap: 8px;
}
.output-links.tools {
  container-type: inline-size;
  grid-template-columns: repeat(12, minmax(0, 1fr));
}
.output-links :deep(button) {
  --tint: var(--accent);
  display: flex;
  gap: 8px;
  align-items: center;
  background: var(--subtle);
  text-align: left;
  border: 1px solid var(--line);
  border-radius: 14px;
  font-size: 13px;
  font-weight: 550;
  line-height: 1.4;
  padding: 9px;
  min-width: 0;
  transition:
    border-color 0.16s,
    background 0.16s;
}
.output-links :deep(button:hover),
.output-links :deep(button:focus-visible) {
  border-color: color-mix(in srgb, var(--tint) 50%, transparent);
  background: color-mix(in srgb, var(--tint) 7%, var(--subtle));
}
.output-links :deep(button > span) {
  flex: none;
  display: grid;
  place-items: center;
  width: 31px;
  height: 31px;
  border-radius: 10px;
  color: var(--tint);
  background: color-mix(in srgb, var(--tint) 13%, transparent);
}
.output-links :deep(svg) {
  width: 17px;
  height: 17px;
}
.output-links :deep(.speech) {
  --tint: color-mix(in srgb, #9963fc 63%, var(--ink));
}
.output-links :deep(.plan) {
  --tint: var(--ok);
}
.output-links :deep(.pending) {
  --tint: color-mix(in srgb, #389fee 65%, var(--ink));
}
.output-links :deep(.pause) {
  --tint: var(--orange);
}
.output-links :deep(.busy) {
  --tint: color-mix(in srgb, #ef6788 68%, var(--ink));
}
.tools :deep(button) {
  grid-column: span 4;
  justify-content: flex-start;
}
.tools:has(> button:nth-child(4):last-child) :deep(button) {
  grid-column: span 6;
}
@container (min-width: 528px) {
  .tools:has(> button:nth-child(4):last-child) :deep(button) {
    grid-column: span 3;
  }
}
@container (max-width:425px) {
  .tools :deep(button) {
    grid-column: span 6;
  }
}
@container (max-width:260px) {
  .tools:has(> button:nth-child(4):last-child) :deep(button),
  .tools :deep(button) {
    grid-column: span 12;
  }
}
@container (min-width:790px) {
  .tools :deep(button) {
    grid-column: span 2;
  }
}
</style>
