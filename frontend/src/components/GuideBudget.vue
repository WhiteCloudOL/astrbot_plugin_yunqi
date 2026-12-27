<script setup lang="ts">
import { computed, ref } from "vue";
import { api, current, state, useLoad, type Row } from "../state";
import { dailyQuota, validBudget, type BudgetDrafts } from "../dailyQuota";
import { useModelScope } from "../modelScope";
import SettingScope from "./SettingScope.vue";
import Feedback from "./Feedback.vue";
import DailyQuota from "./DailyQuota.vue";

const budgets = defineModel<BudgetDrafts>({ required: true });
const {
  level,
  levels,
  contact,
  endpoint,
  selected,
  params,
  prompt,
  scopeName,
} = useModelScope("global", false);
const name = ref("");
const { data, error, loading, reload } = useLoad(
  async () =>
    selected.value ? api("quotas", params.value, true) : { select: true },
  () => params.value,
);
const initial = computed(() =>
  data.value?.items ? dailyQuota(data.value) : null,
);
const entry = computed(() => data.value?.key && budgets.value[data.value.key]);
const issue = computed(() =>
  Object.values(budgets.value).some((b) => !validBudget(b.values))
    ? "请输入有效的每日用量上限。"
    : "",
);
function stage(values: Row) {
  const key = data.value?.key;
  if (!key || !initial.value) return;
  if (
    values.cap === initial.value.cap &&
    (values.cap === null || values.mode === initial.value.mode)
  ) {
    delete budgets.value[key];
    return;
  }
  const route =
    level.value === "contact"
      ? { world: state.active, epoch: current.value?.epoch }
      : {};
  budgets.value[key] = {
    label:
      params.value.endpoint ||
      (params.value.contact && name.value) ||
      scopeName.value,
    values: { ...values, ...params.value, ...route },
  };
}
defineExpose({ issue });
</script>
<template>
  <div class="stack">
    <SettingScope
      v-model:level="level"
      v-model:endpoint="endpoint"
      v-model:contact="contact"
      kind=""
      :levels="levels"
      :disabled="!!issue"
      @change="
        (r: Row) =>
          (name = [
            r.adapter,
            r.kind === 'member' && r.group,
            r.label || r.display || r.title || r.name || '当前会话',
          ]
            .filter(Boolean)
            .join(' · '))
      "
    />
    <Feedback v-if="!selected" :empty="prompt" />
    <Feedback
      v-else-if="!initial || !data"
      :error="error"
      :loading="loading"
      @retry="reload()"
    />
    <DailyQuota
      v-else
      :key="data.key"
      :scope="scopeName"
      :model-value="entry?.values || initial"
      @update:model-value="stage"
    >
      <small v-if="entry"
        >当前范围已调整。<UiButton
          class="link"
          @click="delete budgets[data.key]"
          >撤销此项</UiButton
        ></small
      >
    </DailyQuota>
    <small
      >可以依次调整多个范围。上级限额仍会生效，普通聊天沿用 AstrBot
      的设置。</small
    >
    <div v-if="Object.keys(budgets).length" class="row wrap">
      <span v-for="(draft, id) in budgets" :key="id" class="badge"
        >{{ draft.label }} ·
        {{
          draft.values.cap == null ? "不限" : draft.values.cap.toLocaleString()
        }}</span
      >
    </div>
  </div>
</template>
