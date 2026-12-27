<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from "vue";
import { modelPolicy } from "../modelPolicy";
import { Cpu, SlidersHorizontal } from "@lucide/vue";
import { ready, type Row } from "../state";
import DialogRow from "./DialogRow.vue";
import SettingsHeading from "./SettingsHeading.vue";
import ModuleModels from "./ModuleModels.vue";
import ModelRetry from "./ModelRetry.vue";
import ProviderHelp from "./ProviderHelp.vue";
import HelpTip from "./HelpTip.vue";

const Trial = defineAsyncComponent(() => import("./Trial.vue"));
const VoiceAudition = defineAsyncComponent(() => import("./VoiceAudition.vue"));
const props = defineProps<{
  compact?: boolean;
  scope?: { level: string; endpoint: string; contact: string };
  data: Row;
  form: Row;
  dirty: boolean;
}>();
defineEmits<{ refresh: [] }>();
const local = computed(() => props.scope && props.scope.level !== "global");
const testing = ref("");
const canTest = computed(() => !props.compact && ready.value);
watch([() => props.scope, canTest], () => {
  testing.value = "";
});
const count = computed(() => {
  const { models = {}, model_policy = {} } = props.form;
  return (props.data.slots || []).filter(
    (k: string) =>
      !["text", "background"].includes(k) &&
      (models[k] ||
        model_policy[k]?.attempts != null ||
        model_policy[k]?.fallback != null),
  ).length;
});
const title = computed(() =>
  local.value ? props.data.scopeName + "模型" : "全局模型",
);
const hint = computed(() =>
  !local.value
    ? "未单独设置的任务会使用这里的模型"
    : props.data.scopeName === "平台"
      ? "同一实例共用设置，已单独配置的会话优先"
      : "仅影响所选会话，未单独调整时沿用上级设置",
);
</script>
<template>
  <section :class="compact ? 'stack' : 'card stack model-hero'">
    <SettingsHeading v-if="!compact" :icon="Cpu" :title="title" :hint="hint">
      <template #help
        ><HelpTip
          label="模型优先级"
          text="先看会话，再看平台，最后使用全局模型。没有目标的后台任务若只启用了一个平台，就沿用该平台，否则使用全局。"
      /></template>
      <slot name="actions" />
    </SettingsHeading>
    <ModuleModels
      featured
      v-model:policy="form.model_policy"
      :picks="form.models"
      :catalog="data"
      :global="!local"
      :dirty="dirty"
      :can-test="canTest"
      @test="testing = $event"
    />
    <div class="model-source" id="model-retry" tabindex="-1">
      <ProviderHelp
        :empty="!data.rules.text.ids.length"
        @refresh="$emit('refresh')"
      />
      <ModelRetry
        :global="!local"
        purpose="default"
        :catalog="data"
        :picks="form.models"
        v-model="form.model_policy"
      />
    </div>
    <slot />
  </section>
  <DialogRow
    v-if="compact"
    title="分模块设置与重试"
    :summary="count ? count + ' 项已指定' : '图片、语音、主动消息等'"
    :record="form"
    wide
  >
    <ModuleModels
      v-model:policy="form.model_policy"
      :picks="form.models"
      :catalog="data"
      global
      :dirty="dirty"
    />
  </DialogRow>
  <section v-else class="card stack">
    <SettingsHeading :icon="SlidersHorizontal" title="分模块设置" tone="mint">
      <small
        >{{
          count ? count + " 项已单独设置 · " : ""
        }}点击次数可调整重试与备选模型</small
      >
    </SettingsHeading>
    <ModuleModels
      v-model:policy="form.model_policy"
      :picks="form.models"
      :catalog="data"
      :global="!local"
      :dirty="dirty"
      :can-test="canTest"
      @test="testing = $event"
    />
  </section>
  <VoiceAudition
    v-if="testing === 'tts'"
    :catalog="data"
    :level="scope?.level || 'global'"
    :endpoint="scope?.endpoint"
    :contact="scope?.contact"
    :provider="
      modelPolicy(data, form.models, form.model_policy, 'tts', !local).primary
    "
    @close="testing = ''"
  />
  <Trial
    v-else-if="testing"
    :group="scope?.contact"
    :endpoint="scope?.endpoint"
    :slot="testing"
    @close="testing = ''"
  />
</template>
<style scoped>
.model-hero {
  order: -2;
}
.model-source {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(240px, 38%);
  gap: 12px;
  align-items: center;
  container: tools / inline-size;
}
.model-source .help {
  min-width: 0;
  border-radius: 13px;
  background: var(--subtle);
  padding: 6px 14px;
  min-height: 44px;
  display: grid;
  align-content: center;
}
.model-source :deep(.retry.defaults) {
  min-height: 44px;
  border-radius: 13px;
}
.model-source :deep(.restore-value:disabled) {
  display: none;
}
@container tools (max-width: 600px) {
  .model-source > * {
    grid-column: 1 / -1;
  }
}
</style>
