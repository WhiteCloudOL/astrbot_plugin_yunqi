<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { Check } from "@lucide/vue";
import { worldTitle, state } from "../state";
import { bindings } from "../labels";
import Filter from "./Filter.vue";
import RoleAvatar from "./RoleAvatar.vue";
import Feedback from "./Feedback.vue";
defineProps<{ modelValue: string }>();
defineEmits<{ "update:modelValue": [value: string] }>();
const q = ref(""),
  limit = ref(16);
watch(q, () => (limit.value = 16));
const matches = computed(() =>
  state.worlds.filter(
    (w) =>
      w.state !== "retired" &&
      [
        worldTitle(w),
        w.persona_name,
        w.channels?.map((c) => c.adapter).join(" "),
        w.enabled_platforms?.join(" "),
        w.platform,
        w.account,
        w.group_key,
        w.id.slice(-6),
      ]
        .join(" ")
        .toLowerCase()
        .includes(q.value.trim().toLowerCase()),
  ),
);
</script>
<template>
  <section class="stack tight">
    <Filter
      placeholder="搜索角色或平台"
      v-model="q"
      v-if="state.worlds.length > 3"
    />
    <div>
      <UiButton
        v-for="w in matches.slice(0, limit)"
        :key="w.id"
        :aria-pressed="modelValue === w.id"
        :class="['choice', 'row', { selected: modelValue === w.id }]"
        @click="$emit('update:modelValue', w.id)"
      >
        <RoleAvatar :label="worldTitle(w)" :account="w.avatar_key" />
        <div class="grow">
          <strong>{{ worldTitle(w) }}</strong>
          <small
            >{{ w.group_key ? "独立群聊 · " : ""
            }}{{
              w.state === "active"
                ? (w.enabled_platforms?.length ?? w.channels?.length ?? 0) +
                  " 个平台 · " +
                  (w.sessions || 0) +
                  " 个会话"
                : bindings[w.state]
            }}</small
          >
        </div>
        <Check v-if="w.id === modelValue" />
      </UiButton>
      <Feedback
        v-if="!matches.length"
        :empty="q ? '未找到匹配的角色' : '暂无可用人设'"
      /><UiButton
        class="link full"
        v-if="matches.length > limit"
        @click="limit += 16"
      >
        显示更多角色
      </UiButton>
    </div>
  </section>
</template>
<style scoped>
.choice {
  border-radius: 12px;
  overflow-wrap: anywhere;
}
.choice small {
  display: block;
  margin-top: 3px;
}
</style>
