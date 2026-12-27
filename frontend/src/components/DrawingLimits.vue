<script setup lang="ts">
import { computed } from "vue";
import { ChartNoAxesColumn, Gauge } from "@lucide/vue";
import { usePreferences } from "../preferences";
import { go, type Row } from "../state";
import Feedback from "./Feedback.vue";
import DrawingQuotaField from "./DrawingQuotaField.vue";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
const { data, draft, save, reset, loading, error, reload } = usePreferences([
  "drawing_limits",
]);
const props = defineProps<{
  meter?: Row;
  level: string;
  contact: string;
  local?: Row;
  localInvalid?: boolean;
  parent?: Row;
}>();
const global = computed(() => props.level === "global");
const values = computed<Row>(() => draft.form.drawing_limits);
const defaults = {
  total: 20,
  auto: 5,
  requested: 15,
  session_auto: 2,
  session_requested: 5,
};
const totals = [
  {
    key: "total",
    label: "绘图合计",
    help: "所有平台的自主和按要求绘图合计。",
  },
  { key: "auto", label: "自主绘图", help: "所有平台自行发起的绘图。" },
  {
    key: "requested",
    label: "按要求绘图",
    help: "聊天请求和工作台手动发起的绘图。",
  },
] as const;
const sessions = [
  {
    key: "session_auto",
    id: "draw-session-auto",
    rule: "draw_auto_limit",
    label: "自主绘图",
    help: "用于指定会话的自主绘图，独立创作不占用会话额度。",
  },
  {
    key: "session_requested",
    id: "draw-session-requested",
    rule: "draw_requested_limit",
    label: "按要求绘图",
    help: "每个私聊或群聊的默认额度，群内各成员共享群聊额度。",
  },
] as const;
const fields = [...totals, ...sessions];
const sessionTitle = computed(() =>
  props.level === "global"
    ? "会话默认额度"
    : props.level === "adapter"
      ? "平台会话默认额度"
      : "当前会话额度",
);
const localChanged = computed(
  () => !!props.local && sessions.some((x) => props.local?.[x.rule] != null),
);
function restore() {
  if (global.value) Object.assign(values.value, defaults);
  else if (props.local)
    for (const { rule } of sessions) props.local[rule] = null;
}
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
const review = computed(() => ({
  original: { 每日绘图额度: draft.original.drawing_limits },
  form: { 每日绘图额度: draft.form.drawing_limits },
}));
defineExpose({
  review,
  dirty: computed(() => draft.dirty),
  invalid,
  resettable: computed(() =>
    global.value ? changed.value : localChanged.value,
  ),
  reset: restore,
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
  <div v-else-if="global || local" class="stack">
    <aside
      v-if="global"
      id="draw-meter"
      tabindex="-1"
      class="card stack stats"
      aria-label="今日绘图统计"
    >
      <div class="row between wrap">
        <h2 class="row"><ChartNoAxesColumn />今日绘图</h2>
        <small v-if="draft.dirty">按当前草稿预览上限</small>
      </div>
      <div class="stat-cards">
        <div
          v-for="field in totals"
          :key="field.key"
          class="quota-fact"
          :class="field.key"
        >
          <span>{{ field.label }}</span>
          <strong
            >{{ meter?.used?.[field.key] ?? "—" }}
            <small
              >/ {{ values[field.key] < 0 ? "不限" : values[field.key] }}</small
            ></strong
          >
          <div class="quota-track">
            <span
              :style="{
                width:
                  values[field.key] > 0
                    ? Math.min(
                        100,
                        (100 * (meter?.used?.[field.key] || 0)) /
                          values[field.key],
                      ) + '%'
                    : '0%',
              }"
            />
          </div>
        </div>
      </div>
    </aside>
    <section v-if="global" class="card stack">
      <h2 id="draw-global-quota" tabindex="-1" class="row">
        <Gauge />全局上限
        <HelpTip
          text="按安装时区统计，接受一项绘图任务记一次，任务内的重试不会重复计入。"
        />
      </h2>
      <p class="fine">所有平台共用。设为 0 禁用，-1 不限。</p>
      <div class="quota-grid">
        <DrawingQuotaField
          v-for="field in totals"
          :key="field.key"
          :class="{ 'quota-total': field.key === 'total' }"
          :label="field.label"
          :help="field.help"
          scope="全局上限"
          :base="defaults[field.key]"
          v-model="values[field.key]"
        />
      </div>
    </section>
    <section id="draw-session-quota" tabindex="-1" class="card stack">
      <div class="row between wrap">
        <h2 class="row"><Gauge />{{ sessionTitle }}</h2>
        <ResetButton
          v-if="!global && localChanged"
          group
          label="恢复继承"
          title="恢复两项绘图额度的继承"
          @reset="restore"
        />
      </div>
      <p class="fine" v-if="global">
        每个私聊或群聊单独计数。可在上方切换平台或会话单独调整。
      </p>
      <p class="fine" v-else>
        {{
          level === "adapter"
            ? "每个私聊或群聊各有一份额度，已单独调整的会话保持原值。"
            : "只影响这一个私聊或群聊，群成员共享群聊额度。"
        }}清空沿用上级，0 禁用，-1 不单独限额。仍受全局总量限制。
      </p>
      <div class="quota-grid">
        <template v-for="field in sessions" :key="field.key">
          <DrawingQuotaField
            v-if="global"
            :id="field.id"
            tabindex="-1"
            :scope="sessionTitle"
            :label="field.label"
            :help="field.help"
            :base="defaults[field.key]"
            v-model="values[field.key]"
          />
          <DrawingQuotaField
            v-else-if="local"
            :id="field.id"
            tabindex="-1"
            :scope="sessionTitle"
            :label="field.label"
            :help="field.help"
            :base="defaults[field.key]"
            :inherited="
              parent?.[field.rule] ?? draft.original.drawing_limits[field.key]
            "
            :parent="
              level === 'contact' && parent?.[field.rule] != null
                ? '平台'
                : '全局'
            "
            v-model="local[field.rule]"
          />
        </template>
      </div>
      <p
        class="danger-text"
        role="alert"
        v-if="global ? invalid : localInvalid"
      >
        请输入 -1 至 10000 之间的整数。
      </p>
      <UiButton
        v-if="global || contact"
        class="secondary"
        @click="
          go('people', {
            ...(contact ? { id: contact } : {}),
            tab: 'access',
            focus: 'drawing-quota',
          })
        "
        >{{
          contact ? "查看这个会话的档案" : "到用户与群聊查看绘图额度"
        }}</UiButton
      >
    </section>
  </div>
</template>
<style scoped>
.stats,
.stats .row {
  gap: 13px;
}
.stat-cards,
.quota-grid {
  display: grid;
  gap: 14px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.quota-fact {
  display: grid;
  gap: 8px;
  padding: 15px;
  background: var(--subtle);
  border-radius: 16px;
  --meter: var(--brand);
}
.quota-fact.auto {
  --meter: var(--ok);
  background: var(--mint);
}
.quota-fact.requested {
  --meter: var(--lilac);
  background: var(--lilac-bg);
}
.quota-fact > span,
.quota-fact strong small {
  font-size: 13px;
  color: var(--ink);
  font-weight: 500;
}
.quota-fact strong {
  font-size: 22px;
  color: var(--meter);
  line-height: 1.25;
}
.quota-track {
  height: 6px;
  border-radius: 999px;
  background: var(--surface);
  overflow: hidden;
}
.quota-track span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--meter);
  transition: width 0.3s var(--ease-smooth);
}
.quota-grid:not(:has(.quota-total)) {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.stack h2 svg {
  color: var(--brand);
}
@container draw (max-width:620px) {
  .quota-grid {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
  .quota-total {
    grid-column: 1/-1;
  }
  .quota-fact {
    padding: 12px;
  }
  .stat-cards {
    gap: 9px;
  }
}
@container draw (max-width:465px) {
  .stat-cards {
    grid-template-columns: 1fr;
  }
  .quota-fact {
    grid-template-columns: 1fr auto;
    align-items: center;
    padding: 11px 14px;
  }
  .quota-fact strong {
    font-size: 19px;
  }
  .quota-track {
    grid-column: 1/-1;
  }
  .quota-grid,
  .quota-grid:not(:has(.quota-total)) {
    grid-template-columns: 1fr;
  }
}
</style>
