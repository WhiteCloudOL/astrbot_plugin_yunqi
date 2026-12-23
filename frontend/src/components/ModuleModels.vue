<script setup lang="ts">
import { computed, ref } from "vue";
import { Headphones, TestTubeDiagonal } from "@lucide/vue";
import { modules } from "../labels";
import { state, type Row } from "../state";
import type { ModelPolicy } from "../modelPolicy";
import ModelRetry from "./ModelRetry.vue";
import ResetButton from "./ResetButton.vue";
import ProviderPicker from "./ProviderPicker.vue";
import HelpTip from "./HelpTip.vue";
const props = defineProps<{
  catalog: Row;
  picks: Row;
  global?: boolean;
  dirty: boolean;
}>();
const emit = defineEmits<{ test: [key: string] }>();
const purposeHelp: Record<string, string> = {
  air: "分析群聊消息窗口并判断是否适合接话。默认继承文字模型，可单独指定。",
  group_line: "生成决定接话后的群聊回复正文。默认继承文字模型，可单独指定。",
  vision: "用于图片理解与描述。",
};
const policy = defineModel<ModelPolicy>("policy", { default: () => ({}) });
const sections: Record<string, string> = {
  common: "常用能力",
  contact: "主动消息",
  life: "生活与学习",
};
const keys: Record<string, string[]> = {
  common: ["text", "background", "vision", "embedding", "rerank", "tts", "stt"],
  contact: [
    "timing",
    "outreach",
    "air",
    "group_line",
    "commitment",
    "progress",
    "memory_followup",
    "voice",
  ],
  life: [
    "plan",
    "reschedule",
    "project",
    "feeling",
    "relation",
    "contact_profile",
    "diary",
    "moment",
    "space_comment",
    "image_brief",
    "expression",
    "jargon",
    "learning_review",
    "persona_profile",
    "persona_books",
  ],
};
const view = ref(
  Object.keys(keys).find((k) =>
    keys[k].some((s) => state.args.focus === "model-" + s),
  ) || "common",
);
const current = computed(() =>
  keys[view.value].filter(
    (s) => props.catalog.rules[s] && !(props.global && s === "text"),
  ),
);
const available = computed(() => {
  const live = new Set(
    props.catalog.items.filter((m: Row) => !m.disabled).map((m: Row) => m.id),
  );
  return new Set(
    current.value.filter((s) =>
      props.catalog.rules[s].ids.some((id: string) => live.has(id)),
    ),
  );
});
const selected = computed(() =>
  current.value.filter(
    (s) =>
      props.picks[s] ||
      policy.value[s]?.attempts != null ||
      policy.value[s]?.fallback != null,
  ),
);
function update(slot: string, id: string) {
  if (id) props.picks[slot] = id;
  else delete props.picks[slot];
}
function clear() {
  const updated = { ...policy.value };
  for (const slot of selected.value) {
    delete props.picks[slot];
    delete updated[slot];
  }
  policy.value = updated;
}
</script>
<template>
  <div class="stack tight module-models">
    <div class="segmented">
      <button
        v-for="(title, k) in sections"
        :key="k"
        :aria-pressed="view === k"
        :class="{ active: view === k }"
        @click="view = k"
      >
        {{ title }}
      </button>
    </div>
    <div>
      <div
        class="module-pick"
        v-for="s in current"
        :key="s"
        :id="'model-' + s"
        tabindex="-1"
      >
        <div>
          <strong>{{ modules[s] }}</strong>
          <HelpTip
            v-if="purposeHelp[s]"
            :label="modules[s] + '说明'"
            :text="purposeHelp[s]"
          />
          <p v-if="!available.has(s)" class="fine">暂无匹配服务商</p>
        </div>
        <div class="row module-choice">
          <ProviderPicker
            class="grow"
            :purpose="s"
            :picks="picks"
            :catalog="catalog"
            :global="global"
            @choose="update(s, $event)"
          />
          <ResetButton
            :label="modules[s]"
            :disabled="!picks[s]"
            @reset="update(s, '')"
          />
        </div>
        <div class="module-tools">
          <ModelRetry
            :purpose="s"
            :picks="picks"
            :catalog="catalog"
            :global="global"
            v-model="policy"
          />
          <button
            v-if="!global"
            class="link"
            @click="emit('test', s)"
            :aria-label="(s === 'tts' ? '试听' : '测试') + modules[s]"
            :disabled="dirty || !available.has(s)"
          >
            <Headphones v-if="s === 'tts'" /><TestTubeDiagonal v-else />
            <span>{{ s === "tts" ? "试听" : "测试" }}</span>
          </button>
        </div>
      </div>
    </div>
    <div class="row between wrap">
      <ResetButton
        group
        :label="
          '本组恢复继承' + (selected.length ? ' · ' + selected.length : '')
        "
        title="恢复本组模型和重试策略的继承设置"
        :disabled="!selected.length"
        @reset="clear"
      />
      <small v-if="!global && dirty">请先保存修改再测试</small>
    </div>
  </div>
</template>
<style scoped>
.module-models {
  container-type: inline-size;
}
.module-pick {
  display: grid;
  grid-template-columns: minmax(92px, 22%) minmax(0, 1fr) auto;
  gap: 12px;
  padding: 13px 0;
  align-items: center;
  border-bottom: 1px solid var(--line);
}
.module-tools {
  display: flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
}
.module-choice {
  min-width: 0;
  gap: 5px;
}
@container (max-width: 590px) {
  .module-pick {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px;
  }
  .module-choice {
    grid-column: 1 / -1;
    grid-row: 2;
  }
}
@container (max-width: 320px) {
  .module-tools .link span {
    display: none;
  }
}
</style>
