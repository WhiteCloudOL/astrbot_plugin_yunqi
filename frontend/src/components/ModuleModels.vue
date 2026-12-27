<script setup lang="ts">
import { computed, ref } from "vue";
import Filter from "./Filter.vue";
import { Headphones, TestTubeDiagonal, SearchX } from "@lucide/vue";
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
  featured?: boolean;
  canTest?: boolean;
  dirty: boolean;
}>();
const emit = defineEmits<{ test: [key: string] }>();
const purposeHelp: Record<string, string> = {
  text: "用于主动消息、读空气等额外任务，普通聊天仍跟随 AstrBot。",
  background:
    "用于日程、日记和资料生成。没有明确会话的后台任务建议选择固定服务商。",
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
  common: props.featured
    ? ["text", "background"]
    : ["vision", "embedding", "rerank", "tts", "stt"],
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
  props.featured
    ? "common"
    : Object.keys(keys).find((k) =>
        keys[k].some((s) => state.args.focus === "model-" + s),
      ) || "common",
);
const query = ref("");
const current = computed(() => {
  const text = query.value.trim().toLowerCase();
  const pool = text ? Object.values(keys).flat() : keys[view.value];
  return pool.filter(
    (s) =>
      props.catalog.rules[s] &&
      (!text ||
        [modules[s], s, props.picks[s], purposeHelp[s]].some((v) =>
          String(v || "")
            .toLowerCase()
            .includes(text),
        )),
  );
});
function chooseView(key: string) {
  view.value = key;
  query.value = "";
}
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
  <div class="stack tight module-models" :class="{ featured }">
    <div class="module-nav" v-if="!featured">
      <div v-rail class="segmented" role="group" aria-label="模型用途">
        <UiButton
          v-for="(title, k) in sections"
          :key="k"
          :aria-pressed="!query.trim() && view === k"
          :class="{ active: !query.trim() && view === k }"
          @click="chooseView(k)"
        >
          {{ title }}
        </UiButton>
      </div>
      <Filter v-model="query" placeholder="查找用途或已选模型…" />
    </div>
    <div v-if="!current.length" class="no-matches">
      <SearchX />没有匹配的用途<UiButton class="link" @click="query = ''"
        >查看本组</UiButton
      >
    </div>
    <div class="module-grid" v-else>
      <div
        class="module-pick"
        :class="{ custom: selected.includes(s) }"
        v-for="s in current"
        :key="s"
        :id="'model-' + s"
        tabindex="-1"
      >
        <div class="purpose">
          <strong>{{ modules[s] }}</strong>
          <HelpTip
            v-if="purposeHelp[s]"
            :label="modules[s] + '说明'"
            :text="purposeHelp[s]"
          />
          <i v-if="selected.includes(s)" title="已单独设置" />
        </div>
        <div class="module-tools">
          <ModelRetry
            :purpose="s"
            :picks="picks"
            :catalog="catalog"
            :global="global"
            v-model="policy"
          />
          <UiButton
            v-if="canTest"
            class="link"
            @click="emit('test', s)"
            :aria-label="(s === 'tts' ? '试听' : '测试') + modules[s]"
            :title="
              dirty
                ? '请先保存修改再测试'
                : !available.has(s)
                  ? '暂无匹配服务商'
                  : (s === 'tts' ? '试听' : '测试') + modules[s]
            "
            :disabled="dirty || !available.has(s)"
          >
            <Headphones v-if="s === 'tts'" /><TestTubeDiagonal v-else />
            <span>{{ s === "tts" ? "试听" : "测试" }}</span>
          </UiButton>
        </div>
        <div class="module-value">
          <div class="row module-choice">
            <ProviderPicker
              :featured="featured && s === 'text'"
              class="grow"
              :purpose="s"
              :picks="picks"
              :catalog="catalog"
              :global="global"
              @choose="update(s, $event)"
            />
            <ResetButton
              :label="modules[s]"
              v-if="picks[s]"
              @reset="update(s, '')"
            />
          </div>
          <small v-if="!available.has(s)" class="unavailable"
            >暂无匹配服务商</small
          >
        </div>
      </div>
    </div>
    <div class="row between wrap" v-if="!featured">
      <small v-if="query.trim()">找到 {{ current.length }} 个用途</small>
      <ResetButton
        v-else
        group
        :label="
          '本组恢复继承' + (selected.length ? ' · ' + selected.length : '')
        "
        aria-description="恢复本组模型和重试策略的继承设置"
        :disabled="!selected.length"
        @reset="clear"
      />
      <small v-if="canTest && dirty">请先保存修改再测试</small>
    </div>
  </div>
</template>
<style scoped>
.module-models {
  container: modules / inline-size;
  min-width: 0;
}
.featured .module-grid {
  column-gap: 24px;
}
.featured .module-pick {
  border: 0;
  padding: 0;
  gap: 6px;
  background: transparent;
}
.featured .purpose {
  font-size: 15px;
}
.featured .module-choice :deep(.selectlike) {
  min-height: 66px;
  padding-inline: 14px;
}
.featured .module-choice :deep(.featured .selectlike) {
  border-color: var(--berry);
  background: var(--tint);
}
.module-nav,
.module-tools,
.module-choice,
.purpose,
.no-matches {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.module-nav {
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 4px;
}
.module-nav .filter {
  max-width: 100%;
  flex: 0 1 255px;
}
.module-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  gap: 13px;
}
.module-pick {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 13px 15px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-rows: auto 1fr;
  align-content: start;
  align-items: center;
  gap: 7px 3px;
  min-width: 0;
  transition: border-color 0.2s var(--ease-smooth);
}
@supports (grid-template-rows: subgrid) {
  .module-pick {
    grid-row: span 2;
    grid-template-rows: subgrid;
    align-items: start;
  }
}
.module-pick:hover,
.module-pick.custom {
  border-color: color-mix(in srgb, var(--berry) 55%, var(--line));
}
.module-pick.custom {
  background: color-mix(in srgb, var(--tint) 23%, var(--surface));
}
.module-pick:deep(.restore-value:disabled) {
  display: none;
}
.purpose {
  align-items: flex-start;
  padding-top: 6px;
  min-height: 32px;
  gap: 3px;
}
.purpose strong {
  font-size: 14px;
  font-weight: 640;
  line-height: 20px;
  overflow-wrap: anywhere;
}
.purpose i {
  margin-top: 7px;
  margin-inline: 3px;
  display: block;
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--berry);
}
.module-tools {
  align-self: start;
  grid-row: 1;
  grid-column: 2;
  gap: 5px;
}
.module-tools .link {
  font-size: 13px;
  gap: 4px;
  min-inline-size: 44px;
  min-block-size: 32px;
  justify-content: center;
  border-radius: 12px;
  padding: 4px 7px;
}
.module-tools .link:hover,
.module-tools .link:focus-visible {
  background-color: var(--tint);
}
.module-tools .link svg {
  width: 15px;
}
.module-tools :deep(.retry) {
  font-size: 13px;
  padding: 4px 7px;
  min-height: 32px;
  white-space: nowrap;
}
@media (pointer: coarse) {
  .purpose {
    min-height: 38px;
    padding-top: 9px;
  }
  .module-tools :deep(.retry),
  .module-tools .link {
    min-height: 38px;
  }
}
.module-value {
  min-width: 0;
  grid-column: 1/-1;
  align-self: start;
  display: grid;
  gap: 6px;
}
.module-choice :deep(.selectlike) {
  min-width: 0;
  min-height: 52px;
  padding: 8px 11px;
  font-size: 14px;
  background: var(--subtle);
  border: 1px solid transparent;
}
.module-choice :deep(.selectlike:hover),
.module-choice :deep(.selectlike[aria-expanded="true"]) {
  border-color: var(--berry);
}
.unavailable {
  font-size: 12px;
  color: var(--muted);
}
.no-matches {
  padding: 22px 5px;
  justify-content: center;
  font-size: 14px;
  color: var(--muted);
  flex-wrap: wrap;
}
@container modules (max-width:655px) {
  .module-nav .filter {
    flex: 1 1 100%;
  }
  .module-nav .segmented {
    width: 100%;
    justify-content: space-between;
  }
  .module-nav .segmented button {
    flex: auto;
    font-size: 13px;
    padding-inline: 6px;
  }
}
@container modules (max-width:410px) {
  .module-grid {
    gap: 10px;
  }
  .module-pick {
    padding: 11px 12px;
  }
  .module-tools .link svg {
    display: none;
  }
}
@container modules (max-width:285px) {
  .module-nav .segmented button {
    font-size: 12px;
    padding-inline: 4px;
  }
  .module-pick {
    padding-inline: 10px;
  }
}
</style>
