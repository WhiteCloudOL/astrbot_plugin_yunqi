<script setup lang="ts">
import {
  Check,
  Eye,
  ListChecks,
  MessageCircleOff,
  Sparkles,
} from "@lucide/vue";
import { computed, ref, watch } from "vue";
import type { Row } from "../state";

const props = defineProps<{ effects: Row; modes: Record<string, string> }>();
const model = defineModel<string>({ required: true });
const options = [
  {
    id: "disabled",
    icon: MessageCircleOff,
    hint: "不观察，不主动接话",
    tone: "quiet",
  },
  { id: "watch", icon: Eye, hint: "只观察群里的节奏", tone: "sky" },
  {
    id: "rules",
    icon: ListChecks,
    hint: "按呼唤、兴趣和邀请接话",
    tone: "lilac",
  },
  { id: "model", icon: Sparkles, hint: "让模型判断发言时机", tone: "pink" },
];
const variants = ["quiet", "natural", "active"];
const lastModel = ref("natural");
const modelMode = computed(() => variants.includes(model.value));
watch(
  model,
  (v) => {
    if (variants.includes(v)) lastModel.value = v;
  },
  { immediate: true },
);
function blocked(id: string) {
  if (id === "disabled") return false;
  const required = ["observe"];
  if (id !== "watch") required.push("group_reply");
  if (id !== "watch" && id !== "rules") required.push("air_model");
  return required.some(
    (k) => props.effects[k]?.hard && props.effects[k].source !== "本群",
  );
}
</script>
<template>
  <div class="participation-picker">
    <div class="mode-cards" role="group" aria-label="群聊参与方式">
      <UiButton
        v-for="option in options"
        :key="option.id"
        type="button"
        :aria-description="blocked(option.id) ? '上级权限已限制' : option.hint"
        :aria-pressed="option.id === 'model' ? modelMode : model === option.id"
        :disabled="blocked(option.id)"
        @click="model = option.id === 'model' ? lastModel : option.id"
      >
        <span class="mode-icon" :class="option.tone"
          ><component :is="option.icon"
        /></span>
        <strong>{{
          option.id === "model" ? "模型读空气" : modes[option.id]
        }}</strong>
        <small aria-hidden="true">{{
          blocked(option.id) ? "上级权限已限制" : option.hint
        }}</small>
        <Check
          v-if="option.id === 'model' ? modelMode : model === option.id"
          aria-hidden="true"
          class="mode-check"
        />
      </UiButton>
    </div>
    <div v-if="modelMode" class="participation-model">
      <div v-rail class="segmented" role="group" aria-label="读空气积极程度">
        <UiButton
          v-for="(label, key) in {
            quiet: '克制',
            natural: '自然',
            active: '活跃',
          }"
          :key="key"
          :class="{ active: model === key }"
          :aria-pressed="model === key"
          :disabled="blocked(key)"
          @click="model = key"
        >
          {{ label }}
        </UiButton>
      </div>
      <p>
        {{
          model === "quiet"
            ? "以明确的邀请为主"
            : model === "active"
              ? "更积极地参与公开讨论"
              : "结合上下文，适时接话"
        }}
      </p>
    </div>
  </div>
</template>
<style scoped>
.participation-picker {
  container-type: inline-size;
}
.mode-cards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.mode-cards button {
  display: grid;
  position: relative;
  gap: 4px;
  align-content: start;
  justify-items: start;
  justify-content: stretch;
  min-width: 0;
  text-align: left;
  white-space: normal;
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 15px;
  background: var(--surface);
}
.mode-cards button[aria-pressed="true"] {
  background: var(--selected);
  border-color: var(--berry);
}
@media (hover: hover) {
  .mode-cards button[aria-pressed="false"]:not(:disabled):hover {
    background: var(--subtle);
    border-color: var(--border);
  }
}
.mode-icon {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  border-radius: 14px;
  background: var(--subtle);
  color: var(--muted);
  margin-bottom: 4px;
}
.mode-icon svg {
  width: 20px;
  height: 20px;
}
.mode-icon.sky {
  color: var(--sky);
  background: var(--sky-bg);
}
.mode-icon.lilac {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.mode-icon.pink {
  color: var(--brand);
  background: var(--tint);
}
.mode-cards strong {
  font-size: 14px;
}
.mode-cards small {
  font-size: 13px;
  font-weight: 400;
  color: var(--muted);
  line-height: 1.5;
}
.mode-check {
  position: absolute;
  top: 12px;
  right: 12px;
  width: 21px;
  height: 21px;
  padding: 4px;
  border-radius: 50%;
  color: var(--on-berry);
  background: var(--berry);
}
.participation-model {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 15px;
  margin-top: 14px;
}
.participation-model p {
  font-size: 13px;
  color: var(--muted);
  margin: 0;
}
.participation-model .segmented {
  min-width: min(242px, 100%);
}
@container (max-width:655px) {
  .mode-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 9px;
  }
  .mode-cards button {
    padding: 12px;
  }
  .mode-cards small {
    font-size: 12px;
  }
}
@container (max-width:440px) {
  .participation-model .segmented {
    width: 100%;
  }
  .participation-model button {
    padding-inline: 8px;
  }
}
</style>
