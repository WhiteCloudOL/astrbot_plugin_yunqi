<script setup lang="ts">
import { computed } from "vue";
import { CalendarClock } from "@lucide/vue";
import { zone, zoneName, when, day, time, state, shift, stamp } from "../state";
import DayBand from "../ui/DayBand.vue";
import DateField from "./DateField.vue";
const props = defineProps<{
  mode: "hours" | "range" | "instant";
  title?: string;
  tz?: string;
  labels?: [string, string];
  suggest?: number;
  band?: "quiet" | "allow";
}>();
const start = defineModel<string | number | null>("start");
const end = defineModel<string | number | null>("end");
const days = defineModel<number[]>("days");
const localZone = computed(() => props.tz || zone.value);
const dates = computed(() => {
  const z = localZone.value;
  try {
    zoneName(z);
    day(state.clock, z);
  } catch {
    return "请检查时区名称";
  }
  if (!start.value)
    return props.mode === "instant"
      ? "未指定时间，确认排期后尽快处理。"
      : "请补充开始时间";
  if (props.mode === "hours") {
    if (!end.value) return "请补充结束时间";
    if (start.value === end.value)
      return days.value ? "开始和结束时间不能相同" : "起止相同，此项不限制时段";
    const cross = String(end.value) < String(start.value);
    if (!days.value) return cross ? "跨午夜，次日结束" : "当天结束";
    if (!days.value.length) return "未选择生效日期";
    for (let i = -1; i <= 7; i++) {
      const d = shift(day(state.clock, z), i);
      if (!days.value.includes(new Date(d + "T12:00Z").getUTCDay() || 7))
        continue;
      try {
        const a = stamp(d + "T" + start.value, z),
          b = stamp(shift(d, Number(cross)) + "T" + end.value, z);
        if (b <= state.clock) continue;
        return (
          (a <= state.clock ? "生效中" : "下次 · " + when(a, z)) +
          " 至 " +
          (cross ? "次日 " : "") +
          time(b, z)
        );
      } catch {
        continue;
      }
    }
    return "近期没有匹配的时间";
  }
  const a = Number(start.value),
    b = Number(end.value);
  if (props.mode === "instant")
    return a <= state.clock
      ? "已经过期，确认后将尽快处理。"
      : "计划于 " + when(a, z) + " 处理";
  if (!b || b <= a) return "结束时间应晚于开始时间";
  const mins = Math.round((b - a) / 60);
  return (
    (day(a, z) !== day(b, z) ? "跨日 · " : "") +
    when(a, z) +
    " 开始，共 " +
    (mins >= 60 ? Math.floor(mins / 60) + " 小时 " : "") +
    (mins % 60 ? (mins % 60) + " 分钟" : "")
  );
});
function move(value?: number | null) {
  start.value = value;
  if (value && props.suggest && Number(end.value) <= value)
    end.value = value + props.suggest;
}
const invalid = computed(() =>
  /不能|未选择|请检查|请补充|晚于/.test(dates.value),
);
</script>
<template>
  <div class="stack tight time-editor">
    <div v-if="title" class="row between wrap">
      <strong>{{ title }}</strong><small>{{ zoneName(localZone) }}</small>
    </div>
    <DayBand
      v-if="mode === 'hours' && band"
      v-model:start="start"
      v-model:end="end"
      :labels="labels"
      :allow="band === 'allow'"
    />
    <div :class="{ fields: mode !== 'instant' }">
      <label class="field"
        >{{ labels?.[0] || (mode === "instant" ? "排期" : "开始") }}
        <UiDate v-if="mode === 'hours'" type="time" v-model="start" />
        <DateField
          v-else
          :model-value="Number(start) || null"
          :tz="localZone"
          @update:model-value="move"
        />
      </label>
      <label class="field" v-if="mode !== 'instant'"
        >{{ labels?.[1] || "结束" }}
        <UiDate v-if="mode === 'hours'" type="time" v-model="end" />
        <DateField
          v-else
          :model-value="Number(end) || null"
          :tz="localZone"
          @update:model-value="end = $event"
        />
      </label>
    </div>
    <div v-if="days" class="chip-group" role="group" aria-label="生效日期">
      <label v-for="n in 7" :key="n" class="chip"
        ><UiInput type="checkbox" v-model="days" :value="n" />周{{
          "一二三四五六日"[n - 1]
        }}</label
      >
    </div>
    <p class="fine row" aria-live="polite" :class="{ 'danger-text': invalid }">
      <CalendarClock />{{ !title ? zoneName(localZone) + " · " : ""
      }}{{ dates }}
    </p>
  </div>
</template>
<style scoped>
.time-editor .fine {
  margin: 0;
  font-size: 0.82rem;
  line-height: 1.6;
  gap: 6px;
}
.fine svg {
  width: 15px;
  height: 15px;
}
.time-editor .fields {
  gap: 10px;
}
.time-editor .chip {
  min-height: 38px;
  padding-inline: 10px;
}
@media (max-width: 430px) {
  .time-editor .chip {
    min-height: 44px;
  }
}
</style>
