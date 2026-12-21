<script setup lang="ts">
import { computed } from "vue";
import { ChartNoAxesColumn } from "@lucide/vue";
import { usePreferences } from "../preferences";
import { go, state, api, useLoad, type Row } from "../state";
import Feedback from "./Feedback.vue";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
const { data, draft, save, reset, loading, error, reload } = usePreferences([
  "drawing_limits",
]);
const { data: meter } = useLoad(() => api("drawing", {}, true));
const values = computed<Row>(() => draft.form.drawing_limits);
const defaults = {
  total: 20,
  auto: 5,
  requested: 15,
  session_auto: 2,
  session_requested: 5,
};
const fields = [
  {
    key: "total",
    label: "绘图合计",
    help: "所有角色、自主与按要求绘图合计。",
  },
  { key: "auto", label: "自主绘图", help: "所有角色自行发起的绘图。" },
  {
    key: "requested",
    label: "按要求绘图",
    help: "聊天请求和工作台手动发起的绘图。",
  },
  {
    key: "session_auto",
    label: "自主绘图",
    help: "用于指定会话的自主绘图，角色独立创作只计入全局和角色上限。",
  },
  {
    key: "session_requested",
    label: "按要求绘图",
    help: "每个私聊或群聊的默认额度，群内各成员共享群聊额度。",
  },
] as const;
const invalid = computed(
  () =>
    !values.value ||
    fields.some(
      (x) =>
        !Number.isInteger(values.value[x.key]) ||
        values.value[x.key] < -1 ||
        values.value[x.key] > 10000,
    ),
);
const changed = computed(
  () =>
    !!values.value &&
    fields.some((x) => values.value[x.key] !== defaults[x.key]),
);
defineExpose({
  dirty: computed(() => draft.dirty),
  invalid,
  resettable: changed,
  reset: () => Object.assign(values.value, defaults),
  revert: reset,
  save,
});
</script>
<template>
  <Feedback
    v-if="!data || !values"
    :loading="loading"
    :error="error"
    @retry="reload"
  />
  <div v-else class="stack">
    <section class="card stack">
      <h2 class="row"><ChartNoAxesColumn />每日绘图额度 <HelpTip text="每次入队计一次。0 为禁用，-1 为不限。全部角色额度按安装时区计算，单会话可单独覆盖。" /></h2>
      <template v-for="scope in [{title: '所有角色合计', fields: fields.slice(0, 3)}, {title: '每个私聊或群聊默认额度', fields: fields.slice(3)}]" :key="scope.title">
        <h3>{{ scope.title }}</h3>
        <div class="quota-grid">
          <label v-for="field in scope.fields" :key="field.key" :class="['field', { 'quota-total': field.key === 'total' }]">
            <div class="row between">
              <span>{{ field.label }} <HelpTip :text="field.help" /></span>
              <ResetButton v-if="values[field.key] !== defaults[field.key]" :label="field.label" @reset="values[field.key] = defaults[field.key]" />
            </div>
            <div class="row">
              <input v-model.number="values[field.key]" type="number" min="-1" max="10000" :aria-label="scope.title + field.label" />
              <small class="quota-unit">次/日</small>
            </div>
          </label>
        </div>
      </template>
    </section>
    <aside class="card stack">
      <h2>今日绘图</h2>
      <div v-for="field in fields.slice(0, 3)" :key="field.key" class="fact">
        <span>{{ field.label }}</span><strong
          >{{ meter?.quota_usage?.used?.[field.key] ?? 0 }} /
          {{ values[field.key] < 0 ? "不限" : values[field.key] }}</strong
        >
      </div>
      <small>群聊或私聊可从用户与群聊的权限页独立设置。</small>
      <button class="secondary" @click="go('people')">用户与群聊权限</button>
    </aside>
  </div>
</template>

<style scoped>
.quota-grid { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%, 150px),1fr)); gap: 14px; }
.quota-total { grid-column: 1 / -1; }
.quota-unit { flex: 0 0 auto; white-space: nowrap; }
</style>
