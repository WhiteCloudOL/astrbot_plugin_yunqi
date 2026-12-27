<script setup lang="ts">
import { computed } from "vue";
import type { Row } from "../state";
import PersonaField from "./PersonaField.vue";
import HelpTip from "./HelpTip.vue";
import Toggle from "./Toggle.vue";
import RangeField from "../ui/RangeField.vue";
import SourcePill from "../ui/SourcePill.vue";
import ResetButton from "./ResetButton.vue";
const props = defineProps<{
  config: Row;
  base: Row;
  parent?: string;
  own?: (key: string) => boolean;
  profileOnly?: boolean;
  policyOnly?: boolean;
}>();
const emit = defineEmits<{ restore: [key: string] }>();
function different(key: string) {
  return props.own ? props.own(key) : props.config[key] !== props.base[key];
}
function reset(key: string) {
  if (props.own) emit("restore", key);
  else props.config[key] = props.base[key];
}
const triggers = [
  {
    key: "one_hop",
    title: "允许关联触发一次",
    description: "命中条目后，再根据正文匹配一轮相关条目。",
  },
  {
    key: "semantic",
    title: "语义检索",
    description: "按对话含义匹配允许语义检索的条目，需要可用的向量模型。",
  },
] as const;
const budget = computed<number | string>({
  get: () => props.config.book_tokens ?? "",
  set(value) {
    props.config.book_tokens = value;
  },
});
const issue = computed(() =>
  !props.profileOnly &&
  props.config.book_tokens != null &&
  (!Number.isInteger(budget.value) ||
    Number(budget.value) < 0 ||
    Number(budget.value) > 200000)
    ? "每轮 Token 上限应为 0 至 200000 的整数。"
    : "",
);
defineExpose({ issue });
</script>
<template>
  <div class="book-options" :class="{ policies: policyOnly }">
    <PersonaField
      v-if="!policyOnly"
      tabindex="-1"
      :id="profileOnly ? 'book-preference' : undefined"
      :target="config"
      :base="base"
      name="book_preference"
      title="世界书生成偏好"
      kind="long"
      restore="恢复默认世界书生成偏好"
      help="从人设生成时使用。适合写入与对话有关的世界观、场所、人物与关系、组织、名词或规则。角色外貌、喜好、性格与语气可留在档案。"
    />
    <div
      v-if="!profileOnly"
      class="limits"
      :id="policyOnly ? 'book-tokens' : undefined"
      tabindex="-1"
    >
      <div class="row between wrap budget-head">
        <strong
          >每轮 Token 上限<HelpTip
            text="不单独限制时仍受总额度约束。设为 0 会停用世界书。"
        /></strong>
        <div class="origin" v-if="parent">
          <SourcePill
            :parent="parent"
            :own="different('book_tokens')"
          /><ResetButton
            label="每轮 Token 上限"
            :title="'每轮 Token 上限 · 恢复' + parent"
            :disabled="!different('book_tokens')"
            @reset="reset('book_tokens')"
          />
        </div>
        <UiButton
          class="link"
          :aria-pressed="config.book_tokens == null"
          @click="config.book_tokens = null"
          >不限</UiButton
        >
      </div>
      <div
        v-if="config.book_tokens == null"
        class="quick"
        role="group"
        aria-label="每轮 Token 上限"
      >
        <UiButton
          v-for="num in [0, 512, 1024, 2048]"
          :key="num"
          :aria-label="
            num
              ? '每轮 Token 上限设为 ' + num
              : '停用世界书，每轮 Token 上限设为 0'
          "
          @click="budget = num"
          >{{ num || "停用" }}</UiButton
        >
      </div>
      <RangeField
        v-else
        label="每轮 Token 上限"
        :min="0"
        :max="200000"
        :steps="[0, 512, 1024, 2048]"
        v-model="budget"
        required
      />
      <small v-if="!issue">{{
        config.book_tokens === 0
          ? "世界书已停用，条目仍会保留。"
          : config.book_tokens == null
            ? "跟随总额度，选择档位可单独设上限。"
            : "额度不足时优先保留高优先级条目。"
      }}</small>
    </div>
    <div class="triggers" v-if="!profileOnly">
      <div
        v-for="item in triggers.filter(
          (t) => t.key === 'one_hop' || policyOnly,
        )"
        :key="item.key"
        class="trigger"
        :id="
          policyOnly
            ? item.key === 'semantic'
              ? 'book-semantic'
              : 'book-one-hop'
            : undefined
        "
        tabindex="-1"
      >
        <div class="row between wrap">
          <strong>{{ item.title }}</strong>
          <div class="origin" v-if="parent">
            <SourcePill :parent="parent" :own="different(item.key)" />
            <ResetButton
              :label="item.title"
              :title="item.title + ' · 恢复' + parent"
              :disabled="!different(item.key)"
              @reset="reset(item.key)"
            />
          </div>
        </div>
        <Toggle v-model="config[item.key]" :label="item.title" />
        <p>{{ item.description }}</p>
      </div>
    </div>
  </div>
</template>
<style scoped>
.book-options {
  display: grid;
  gap: 18px;
  font-size: 14px;
  grid-template-columns: minmax(0, 1fr);
}
.limits {
  display: grid;
  gap: 10px;
  min-width: 0;
}
.limits strong {
  font-size: 14px;
}
.limits .link {
  font-size: 13px;
  border-radius: 99px;
  padding: 5px 11px;
}
.limits .link[aria-pressed="true"] {
  background: var(--tint);
}
.quick {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.quick button {
  min-height: 32px;
  flex: 1 0 52px;
  border-radius: 99px;
  background: var(--subtle);
  font-size: 13px;
}
.quick button:hover {
  background: var(--tint);
  color: var(--accent);
}
.limits small {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.7;
}

.budget-head {
  gap: 4px 8px;
}
.budget-head strong {
  margin-right: auto;
}
.budget-head .link {
  padding-inline: 8px;
}
.origin {
  display: flex;
  align-items: center;
  gap: 2px;
  min-height: 32px;
}
.triggers {
  display: grid;
  gap: 10px;
  min-width: 0;
}
.trigger {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0 12px;
  align-items: center;
  border-radius: 15px;
  padding: 10px 16px;
  background: var(--subtle);
}
.trigger .row {
  gap: 4px;
}
.trigger :deep([role="switch"]) {
  grid-column: 2;
  grid-row: 1/3;
}
.trigger p {
  grid-column: 1;
  font-size: 12px;
  line-height: 1.65;
  color: var(--muted);
}
@container feature-settings (width >= 732px) {
  .book-options.policies {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr);
    gap: 28px;
  }
  .limits {
    align-content: center;
  }
}
@container feature-settings (width < 365px) {
  .budget-head .link {
    order: 1;
  }
  .budget-head .origin {
    order: 2;
  }
  .trigger {
    padding: 12px;
    gap: 2px 6px;
  }
  .trigger p {
    grid-column: 1/-1;
  }
  .trigger :deep([role="switch"]) {
    grid-row: 1;
  }
}
</style>
