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
    label: "每日绘图总量",
    help: "所有角色、自主与按要求绘图合计。",
  },
  { key: "auto", label: "每日自主绘图总量", help: "所有角色自行发起的绘图。" },
  {
    key: "requested",
    label: "每日按要求绘图总量",
    help: "聊天请求和工作台手动发起的绘图。",
  },
  {
    key: "session_auto",
    label: "单会话每日自主绘图",
    help: "用于指定会话的自主绘图，角色独立创作只计入全局和角色上限。",
  },
  {
    key: "session_requested",
    label: "单会话每日按要求绘图",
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
      <h2 class="row"><ChartNoAxesColumn />全局绘图额度</h2>
      <p class="muted">
        按安装时区每日计算，填 0 禁用，填 -1 不限次数。每次加入绘图队列计一次。
      </p>
      <template v-for="field in fields" :key="field.key">
        <h3 v-if="field.key === 'session_auto'">单会话默认额度</h3>
        <label class="field">
          <div class="row between">
            <span>{{ field.label }} <HelpTip :text="field.help" /></span>
            <ResetButton
              v-if="values[field.key] !== defaults[field.key]"
              :label="field.label"
              @reset="values[field.key] = defaults[field.key]"
            />
          </div>
          <div class="row">
            <input
              v-model.number="values[field.key]"
              type="number"
              min="-1"
              max="10000"
              :aria-label="field.label"
            /><small>次/日</small>
          </div>
        </label>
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
