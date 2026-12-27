<script setup lang="ts">
import { MessageCircleHeart, Tag, BookHeart, Send } from "@lucide/vue";
import ContactRule from "./ContactRule.vue";
import DialogRow from "./DialogRow.vue";
import SearchSelect from "./SearchSelect.vue";
import { computed } from "vue";
import { permissions } from "../labels";
import type { Row } from "../state";
import DateField from "./DateField.vue";
import InheritedField from "./InheritedField.vue";
const props = defineProps<{ purpose: string; detail: Row; quick?: boolean }>();
const model = defineModel<Row>({ required: true });
const current = computed(() => props.detail.effects[props.purpose]);
const local = computed(() => model.value[props.purpose]?.effect || "inherit");
const locks = computed(
  () =>
    current.value?.hard &&
    current.value.source !==
      (
        { group: "本群", private: "本次私聊", member: "当前成员" } as Record<
          string,
          string
        >
      )[props.detail.kind],
);
const info = computed(() => {
  const group = props.detail.kind === "group";
  switch (props.purpose) {
    case "learn":
      return {
        icon: MessageCircleHeart,
        tone: "mint",
        title: group ? "允许群内学习表达" : "学习表达",
        description: group
          ? "从群友的公开对话中整理常用的说法。"
          : "从这段对话中整理自然的措辞和语气。",
      } as const;
    case "jargon":
      return {
        icon: Tag,
        tone: "lilac",
        title: group ? "理解群内黑话" : "理解黑话",
        description: group
          ? "识别本群特有的缩写、梗和习惯用语。"
          : "了解这段会话中特有的缩写和习惯用语。",
      } as const;
    case "memory":
      return {
        icon: BookHeart,
        tone: "berry",
        title: group ? "群内联动云笺记忆" : "联动云笺记忆",
        description: group
          ? "联动时，只参考本群可用的记忆。"
          : "联动时，允许参考当前会话可用的记忆。",
      } as const;
    default:
      return {
        icon: Send,
        tone: "sky",
        title: "允许发起转述",
        description: "允许对方请角色把话转述给其他联系人。",
      } as const;
  }
});
const own = computed(() => local.value !== "inherit");
const reverting = computed(
  () => !own.value && !!props.detail.permissions[props.purpose] && !locks.value,
);
const enabled = computed(
  () =>
    !locks.value &&
    (own.value ? local.value === "allow" : !!current.value?.allowed),
);
const parent = computed(() =>
  locks.value
    ? current.value.source
    : !own.value && !reverting.value && current.value?.source === "主要用户"
      ? "主要用户"
      : props.detail.kind === "member"
        ? "本群"
        : "平台",
);
const note = computed(() =>
  locks.value
    ? current.value.source + "已禁止，需先调整上层设置。"
    : reverting.value
      ? "恢复继承后，保存时重新计算。"
      : "",
);
function set(effect: string) {
  if (effect === "allow" && locks.value) return;
  if (effect === "inherit" && !props.detail.permissions[props.purpose]) {
    delete model.value[props.purpose];
    return;
  }
  model.value[props.purpose] = {
    effect,
    expires_at:
      effect === "inherit"
        ? null
        : model.value[props.purpose]?.expires_at || null,
  };
}
</script>
<template>
  <div
    v-if="quick"
    class="quick-permission"
    :id="'permission-' + purpose"
    tabindex="-1"
  >
    <ContactRule
      :icon="info.icon"
      :tone="info.tone"
      :title="info.title"
      :description="info.description"
      :model-value="enabled"
      :parent="parent"
      :own="own"
      :blocked="!!locks"
      :hint="note"
      :help="
        '已保存的设置为' +
        (current?.allowed ? '允许' : '禁止') +
        '，来自' +
        (current?.source || '全局默认') +
        '。'
      "
      @reset="set('inherit')"
      @update:model-value="set($event ? 'allow' : 'deny')"
    >
      <template #control v-if="reverting">
        <SearchSelect
          :model-value="local"
          :label="permissions[purpose]"
          @change="set"
          :options="{ inherit: '继承', allow: '允许', deny: '禁止' }"
        />
      </template>
      <DialogRow
        v-if="own"
        compact
        title="有效期"
        :summary="model[purpose].expires_at ? '已设置' : '长期'"
        :record="model[purpose]"
      >
        <DateField v-model="model[purpose].expires_at" label="权限截止时间" />
      </DialogRow>
    </ContactRule>
  </div>
  <div v-else class="perm" :id="'permission-' + purpose" tabindex="-1">
    <InheritedField
      :title="permissions[purpose]"
      :effective="current?.allowed ? '当前允许' : '当前不允许'"
      :source="current?.source || '全局默认'"
      :restricted="note"
      :custom="local !== 'inherit'"
      @reset="set('inherit')"
    >
      <SearchSelect
        :model-value="local"
        @change="set"
        :label="permissions[purpose]"
        :options="[
          { value: 'inherit', title: '继承' },
          { value: 'allow', title: '允许', disabled: !!locks },
          { value: 'deny', title: '禁止' },
        ]"
      />
    </InheritedField>
    <DialogRow
      v-if="local !== 'inherit'"
      compact
      title="权限有效期"
      :summary="model[purpose].expires_at ? '已设置' : '长期'"
      :record="model[purpose]"
    >
      <DateField v-model="model[purpose].expires_at" label="权限截止时间" />
    </DialogRow>
  </div>
</template>
<style scoped>
.quick-permission :deep(.search-select) {
  width: 95px;
}
.perm,
.quick-permission {
  scroll-margin-top: calc(var(--mast-height, 74px) + 18px);
}
</style>
