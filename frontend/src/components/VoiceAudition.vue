<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Headphones } from "@lucide/vue";
import { action, api, state, ready, useLoad, type Row } from "../state";
import Sheet from "./Sheet.vue";
import Feedback from "./Feedback.vue";
import SettingScope from "./SettingScope.vue";
import { outputScope } from "../output";
import ProviderPicker from "./ProviderPicker.vue";

const props = defineProps<{
  catalog?: Row;
  provider: string;
  draft?: Row;
  settings?: Row;
  level?: string;
  endpoint?: string;
  contact?: string;
}>();
const emit = defineEmits<{ close: [] }>();
const breeze = "plugin://astrbot_plugin_breezetts";
const selected = ref(props.provider);
const level = ref(
  ready.value && (props.contact || props.level === "contact")
    ? "contact"
    : props.level === "adapter"
      ? "adapter"
      : "global",
);
const endpoint = ref(props.endpoint || "");
const contact = ref(props.contact || "");
const sample = ref("傍晚的风刚刚好，想和你分享一下。");
const sound = ref("");
const summary = ref("");
const unreadable = ref(false);
const scope = computed(() => ({
  ...outputScope(level.value, endpoint.value, contact.value),
  channel: "all",
}));
const { data, error, loading, reload } = useLoad(
  async () => {
    if (props.settings) return props.settings;
    if (
      (level.value === "contact" && !contact.value) ||
      (level.value === "adapter" && !endpoint.value)
    )
      return { select: true };
    return api("output", scope.value, true);
  },
  () => [scope.value, props.settings],
);
const payload = computed(() => {
  if (props.draft) return props.draft;
  const id = selected.value;
  return {
    ...scope.value,
    revision: data.value?.revision,
    overrides: {
      ...data.value?.overrides,
      source: id === breeze ? "breeze" : id ? "provider" : "follow",
      provider: id === breeze ? "" : id,
    },
  };
});
const limit = computed(() =>
  Math.min(
    160,
    payload.value.overrides.voice_max ??
      data.value?.inherited?.voice_max ??
      160,
  ),
);
const unavailable = computed(() => {
  if (!data.value) return "";
  if (data.value.select)
    return level.value === "contact" ? "请选择会话。" : "请选择平台。";
  if (state.host.model_guard) return "额外模型调用已暂停。";
  const context = data.value;
  const saved = { ...context.inherited, ...context.overrides };
  const options = { ...context.inherited, ...payload.value.overrides };
  if (options.source === "external") return "请在所选语音插件中试听。";
  if (!context.unique) {
    if (payload.value.contact)
      return "当前会话不可用，请选择其他已接入的会话。";
    if (
      options.source === "breeze" ||
      (!props.catalog && props.provider === "BreezeTTS")
    )
      return "请先选择一个使用 BreezeTTS 的会话。";
    if (options.source === "follow")
      return "请选择要跟随的会话或指定语音模型。";
  }
  if (
    options.source === saved.source &&
    options.provider === saved.provider &&
    !context.audition
  )
    return context.problem || "请选择可用的语音服务。";
  return "";
});
const blocked = computed(
  () =>
    !!state.busy ||
    loading.value ||
    !data.value ||
    !!unavailable.value ||
    !sample.value.trim() ||
    sample.value.length > limit.value,
);
function clear() {
  sound.value = "";
  summary.value = "";
  unreadable.value = false;
}
watch([sample, payload], clear, { deep: true });
async function tryAudio() {
  if (blocked.value) return;
  clear();
  await action(async () => {
    const result = await api("output_audition", {
      ...payload.value,
      sample: sample.value.trim(),
      confirm: true,
    });
    if (!result.audio || !result.mime || !result.attempts)
      throw new Error("未收到试听音频，请检查语音模型。");
    summary.value =
      (result.fallback ? "备选模型 · " : "") +
      result.provider +
      " · 共尝试 " +
      result.attempts +
      " 次";
    sound.value = "data:" + result.mime + ";base64," + result.audio;
  });
}
</script>
<template>
  <Sheet
    center
    title="语音试听"
    :sub="catalog ? '本次选择仅用于试听' : provider"
    @close="emit('close')"
  >
    <fieldset v-if="catalog" class="stack" :disabled="!!state.busy">
      <div class="field">
        语音模型
        <ProviderPicker
          :catalog="catalog"
          :picks="{ tts: selected }"
          purpose="tts"
          audition
          @choose="selected = $event"
        />
      </div>
      <SettingScope
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        :caption="data?.label"
        :disabled="!!state.busy"
        kind=""
      />
    </fieldset>
    <Feedback v-if="error" :error="error" @retry="reload()" />
    <label class="field">
      试听文字
      <UiTextarea
        data-focus
        rows="3"
        v-model="sample"
        :disabled="!!state.busy"
        :maxlength="limit"
        aria-label="试听文字"
      />
    </label>
    <div class="row between sample-help">
      <small
        >音频仅在这里播放。按已保存的策略重试并切换备选模型，服务商可能按实际请求计费。</small
      >
      <small :class="{ 'danger-text': sample.length > limit }"
        >{{ sample.length }}/{{ limit }}</small
      >
    </div>
    <p
      class="voice-note"
      :class="unavailable ? 'warm-text' : 'muted'"
      role="status"
    >
      {{
        unavailable ||
        (loading ? "正在确认可用的语音服务…" : "试听不会把语音发给联系人。")
      }}
    </p>
    <template v-if="sound">
      <small role="status">{{ summary }}</small>
      <p v-if="unreadable" class="warm-text">
        当前浏览器无法播放此格式的音频。
      </p>
      <audio
        v-else
        controls
        :src="sound"
        aria-label="试听音频"
        @error="unreadable = true"
      />
    </template>
    <template #footer>
      <UiButton
        type="button"
        class="secondary"
        :disabled="!!state.busy"
        @click="emit('close')"
      >
        返回
      </UiButton>
      <UiButton
        type="button"
        class="primary"
        :disabled="blocked || loading"
        @click="tryAudio"
      >
        <Headphones />{{
          state.busy ? "合成中" : sound ? "再次合成" : "确认试听"
        }}
      </UiButton>
    </template>
  </Sheet>
</template>
<style scoped>
fieldset {
  min-width: 0;
  border: 0;
  padding: 0;
  margin: 0;
}
.sample-help small:first-child {
  min-width: 0;
}
.sample-help small:last-child {
  flex: none;
  font-variant-numeric: tabular-nums;
}
.voice-note {
  min-height: 1.6em;
  line-height: 1.6;
  font-size: 13px;
}
@media (max-width: 360px) {
  .voice-note {
    min-height: 3.2em;
  }
}
audio {
  width: 100%;
}
</style>
