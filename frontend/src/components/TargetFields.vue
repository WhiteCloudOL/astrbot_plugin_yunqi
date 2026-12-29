<script setup lang="ts">
import HelpTip from "./HelpTip.vue";
import { computed, watch } from "vue";
import SearchSelect from "./SearchSelect.vue";
import { state } from "../state";
const target = defineModel<string>("target", { required: true });
const group = defineModel<string>("group", { required: true });
const props = defineProps<{ live?: boolean; profiles?: boolean }>();
const options = computed(() =>
  state.options.filter(
    (x) => (x.current || !props.live) && (!x.profile || props.profiles),
  ),
);
const one = computed(() => options.value.find((o) => o.id === target.value));
watch(one, (choice) => {
  // Losing a verified group must not turn the current choice into a login-wide binding.
  if (group.value && !choice?.groups.includes(group.value)) {
    target.value = "";
    group.value = "";
  }
});
</script>
<template>
  <div class="field">
    <span
      >{{ profiles ? "目标人设或会话" : "会话身份"
      }}<HelpTip
        label="选择接入范围"
        :text="
          profiles
            ? '选择 AstrBot 人设可先迁入角色，再通过真实对话接入各平台。独立群聊需要已识别的群会话。'
            : '让机器人登录，在目标会话选择人设并正常聊天，然后刷新列表。'
        "
    /></span>
    <SearchSelect
      :model-value="target"
      :disabled="!!state.busy"
      :label="profiles ? '目标人设或会话' : '实际会话身份'"
      :placeholder="
        options.length
          ? '选择角色'
          : profiles
            ? '暂无可用人设或会话'
            : '暂无可用会话'
      "
      :options="
        options.map((t) => ({
          value: t.id,
          title: t.persona,
          group: profiles
            ? t.profile
              ? 'AstrBot 人设'
              : '独立平台或群聊'
            : '',
          description: t.profile
            ? '同一人设共用角色，各平台会话独立接入'
            : [t.adapter, t.platform, t.account].join(' · '),
        }))
      "
      @update:model-value="
        target = $event;
        group = '';
      "
    />
  </div>
  <div class="field" v-if="one?.groups.length">
    <span
      >会话范围<HelpTip
        label="独立群聊"
        text="独立群聊优先使用自己的角色资料。"
    /></span>
    <SearchSelect
      v-model="group"
      :disabled="!!state.busy"
      label="会话范围"
      :options="[
        { value: '', title: '按人设管理' },
        ...one.groups.map((value: string) => ({
          value,
          title: '独立角色 · 群 ' + value,
        })),
      ]"
    />
  </div>
</template>
