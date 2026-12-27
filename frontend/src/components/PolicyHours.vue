<script setup lang="ts">
import SourcePill from "../ui/SourcePill.vue";
import HelpTip from "./HelpTip.vue";
import { computed } from "vue";
import { api, when, useLoad, zone, type Row } from "../state";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import ResetButton from "./ResetButton.vue";
const props = defineProps<{
  rules: Row;
  parent?: Row;
  source: string;
  modified: (key: string) => boolean;
}>();
const emit = defineEmits<{ reset: [key: string] }>();
const tz = computed(() => props.rules.zone || zone.value);
const windows = computed(() =>
  [...(props.parent ? [props.parent] : []), props.rules].map((r) => ({
    quiet_start: r.quiet_start,
    quiet_end: r.quiet_end,
    from_time: r.from_time,
    to_time: r.to_time,
    zone: r.zone || tz.value,
    weekdays: r.weekdays,
    exceptions: r.exceptions,
    holidays: r.holidays,
    holiday_mode: r.holiday_mode,
  })),
);
const { data, error } = useLoad(
  () => api("availability", { rules: windows.value }, true),
  () => windows.value,
  260,
);
</script>
<template>
  <div class="stack">
    <div class="row between wrap">
      <strong>勿扰时间</strong>
      <SourcePill
        :own="modified('quiet_start') || modified('quiet_end')"
        :parent="source"
      />
    </div>
    <div class="range">
      <TimeWindowEditor
        mode="hours"
        band="quiet"
        v-model:start="rules.quiet_start"
        v-model:end="rules.quiet_end"
        :tz="tz"
        :labels="['勿扰开始', '勿扰结束']"
      />
      <ResetButton
        label="勿扰时间"
        :disabled="!modified('quiet_start') && !modified('quiet_end')"
        @reset="
          emit('reset', 'quiet_start');
          emit('reset', 'quiet_end');
        "
      />
    </div>
    <div class="row between wrap">
      <strong>允许联系时段</strong>
      <SourcePill
        :own="modified('from_time') || modified('to_time')"
        :parent="source"
      />
    </div>
    <div class="range">
      <TimeWindowEditor
        mode="hours"
        band="allow"
        v-model:start="rules.from_time"
        v-model:end="rules.to_time"
        :tz="tz"
        :labels="['允许联系开始', '允许联系结束']"
      />
      <ResetButton
        label="允许联系时段"
        :disabled="!modified('from_time') && !modified('to_time')"
        @reset="
          emit('reset', 'from_time');
          emit('reset', 'to_time');
        "
      />
    </div>
    <div class="chip-group" role="group" aria-label="允许联系的星期">
      <label v-for="n in 7" :key="n" class="chip"
        ><UiInput type="checkbox" :value="n" v-model="rules.weekdays" />周{{
          "一二三四五六日"[n - 1]
        }}</label
      >
      <ResetButton
        label="允许联系的星期"
        :disabled="!modified('weekdays')"
        @reset="emit('reset', 'weekdays')"
      />
    </div>
    <div
      class="callout"
      :class="{ warn: error || (data && !data.next) }"
      role="status"
    >
      <strong>{{
        error
          ? "时间、时区或日期无效"
          : !data
            ? "正在比较时段…"
            : data.status === "eligible"
              ? "当前时段允许联系"
              : data.next
                ? "下次允许 · " + when(data.next, tz)
                : "未来两周没有可用时段，请检查时间冲突"
      }}</strong>
      <HelpTip
        label="可联系时段"
        :text="
          parent
            ? '取当前设置与上层设置的共同可用时段。'
            : '按日历和勿扰时段计算。'
        "
      />
    </div>
  </div>
</template>
<style scoped>
.range {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
}
</style>
