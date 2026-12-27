<script setup lang="ts">
import { computed, defineAsyncComponent } from "vue";
import type { Row } from "../state";
import {
  provideOutput,
  messageIssue,
  voiceFields,
  voiceIssue,
} from "../output";
const props = defineProps<{
  section: "messages" | "voice";
  data: Row;
  values: Row;
}>();
const MessageSettings = defineAsyncComponent(
  () => import("./MessageSettings.vue"),
);
const VoiceSettings = defineAsyncComponent(() => import("./VoiceSettings.vue"));
const e = provideOutput(
  props.section === "voice" ? "speech" : "messages",
  () => props.data,
  () => ({
    level: "global",
    channel: "all",
    overrides: props.values,
    revision: props.data.revision,
  }),
);
const issue = computed(() => {
  const v = e.value;
  if (props.section === "messages") return messageIssue(v);
  return voiceIssue(v);
});
defineExpose({ issue });
</script>
<template>
  <MessageSettings v-if="section === 'messages'" embedded studio />
  <template v-else>
    <p v-if="e.value.voice" class="callout warn">
      自动合成语音会调用所选服务，可能产生费用。这里设置全局通用回复，单独调整过的场景会保留。
    </p>
    <VoiceSettings
      embedded
      guide
      scene="全局通用"
      :overrides-count="
        Object.keys(values).filter((k) => voiceFields.has(k)).length
      "
    />
  </template>
</template>
