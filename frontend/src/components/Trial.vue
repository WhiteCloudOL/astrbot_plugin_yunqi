<script setup lang="ts">
import HelpTip from "./HelpTip.vue";
import AudiencePicker from "./AudiencePicker.vue";
import { ref, watch, computed } from "vue";
import { Check, Play } from "@lucide/vue";
import { api, state, action, type Row } from "../state";
import { modules } from "../labels";
import Sheet from "./Sheet.vue";
import Picker from "./Picker.vue";
const props = defineProps<{
  slot: string;
  provider?: string;
  instruction?: string;
  group?: string;
  endpoint?: string;
}>();
const emit = defineEmits<{ close: [] }>();
const contact = ref(props.group || ""),
  asset = ref(""),
  review = ref(false),
  result = ref<Row>();
const allowed = computed(
  () =>
    !state.host.model_guard && !["stt", "memory_followup"].includes(props.slot),
);
watch(
  [
    contact,
    asset,
    () => props.provider,
    () => props.endpoint,
    () => props.slot,
    () => props.instruction,
  ],
  () => {
    result.value = undefined;
    review.value = false;
  },
);
async function trial(real = false) {
  if (real && !review.value) {
    review.value = true;
    return;
  }
  await action(async () => {
    result.value = await api("trial", {
      slot: props.slot,
      provider: props.provider || "",
      contact: contact.value,
      endpoint: props.endpoint || "",
      asset: asset.value,
      confirm: real,
      stamp: real ? result.value?.stamp || "" : "",
      instruction: props.instruction,
    });
    review.value = false;
  });
}
</script>
<template>
  <Sheet
    center
    :title="modules[slot] + ' · 服务测试'"
    sub="检查选择免费，真实试跑按已保存的策略重试和切换模型"
    @close="emit('close')"
  >
    <div v-if="!review" class="field">
      <span
        >会话环境<HelpTip
          label="测试会话用途"
          text="根据会话选择服务商、适用范围和预算。测试使用示例内容。"
      /></span>
      <small v-if="endpoint"
        >当前平台 · {{ endpoint }}。不选会话时直接测试平台设置。</small
      >
      <small v-else-if="!contact"
        >使用全局模型和额度。若要跟随会话的默认模型，请选择会话或确保仅有一个有效会话。</small
      >
      <AudiencePicker
        :adapter="endpoint"
        kind=""
        nullable
        v-model="contact"
        :placeholder="endpoint ? '仅使用当前平台' : '仅使用全局设置'"
      />
    </div>
    <div class="field" v-if="slot === 'vision' && !review">
      测试素材<Picker
        op="works"
        :filter="(r) => r.visibility === 'public'"
        v-model="asset"
        placeholder="选择公开作品"
      />
    </div>
    <div v-if="result" class="softbox stack tight">
      <h3>
        {{
          result.provider ||
          result.selection.title ||
          result.selection.id + " · " + result.selection.model
        }}
      </h3>
      <small v-if="result.attempts">
        {{ result.fallback ? "已切换备选模型" : "使用主模型" }} · 共尝试
        {{ result.attempts }} 次
      </small>
      <p>{{ result.message }}</p>
      <pre v-if="result.result">{{
        JSON.stringify(result.result, null, 2)
      }}</pre>
    </div>
    <p v-if="!allowed">
      {{
        state.host.model_guard
          ? "云栖已暂停额外模型调用。"
          : slot === "stt"
            ? "请在 AstrBot 中用录音测试语音识别。"
            : "请在原私聊中申请云笺跟进。"
      }}
    </p>
    <p class="callout warn" v-if="review">
      将向主模型和可能启用的备选模型发送{{
        slot === "vision" ? "所选图片和测试要求" : "格式示例及测试要求"
      }}。服务商可能按实际请求次数计费。
    </p>
    <template #footer>
      <UiButton
        class="secondary"
        v-if="!review"
        @click="trial()"
        :disabled="!!state.busy"
      >
        <Check />仅检查选择
      </UiButton>
      <UiButton class="secondary" v-else @click="review = false">返回</UiButton>
      <UiButton
        v-if="allowed"
        class="primary"
        :disabled="
          !!state.busy || !result?.stamp || (slot === 'vision' && !asset)
        "
        @click="trial(true)"
      >
        <Play />{{ review ? "确认调用服务" : "真实试跑" }}
      </UiButton>
    </template>
  </Sheet>
</template>
