<script setup lang="ts">
import { computed, ref } from "vue";
import type { Row } from "../state";
import PersonaField from "./PersonaField.vue";
import RegionPicker from "./RegionPicker.vue";
import SearchSelect from "./SearchSelect.vue";
import DayBand from "../ui/DayBand.vue";

const props = defineProps<{ config: Row; base: Row }>();
const waiting = ref(false);
const zones = computed(() => {
  const values = [
    ...new Set([
      props.config.timezone,
      props.base.timezone,
      Intl.DateTimeFormat().resolvedOptions().timeZone,
      "Asia/Shanghai",
      "Asia/Hong_Kong",
      "Asia/Taipei",
      "Asia/Tokyo",
      "UTC",
      ...Intl.supportedValuesOf("timeZone"),
    ]),
  ].filter(Boolean) as string[];
  const localNames: Record<string, string> = {
    "Asia/Shanghai": "上海 · 中国标准时间",
    "Asia/Hong_Kong": "香港",
    "Asia/Taipei": "台北",
    "Asia/Tokyo": "东京",
    UTC: "协调世界时",
    "America/New_York": "纽约",
    "Europe/London": "伦敦",
    "Australia/Sydney": "悉尼",
    "Asia/Seoul": "首尔",
    "Asia/Singapore": "新加坡",
    "America/Los_Angeles": "洛杉矶",
  };
  return values.map((id) => ({
    value: id,
    title: localNames[id] ? localNames[id] + " · " + id : id,
    keywords: id,
  }));
});

const issue = computed(() => {
  if (waiting.value) return "请选择天气城市，或先关闭天气。";
  if (
    !props.config.sleep ||
    !props.config.wake ||
    (props.config.sleep === props.config.wake &&
      (props.config.sleep !== props.base.sleep ||
        props.config.wake !== props.base.wake))
  )
    return "请检查休息与起床时间。";
  return "";
});
defineExpose({ issue });
</script>
<template>
  <div class="stack">
    <div class="fields field-pairs">
      <div class="field">
        <div class="row">角色时区</div>
        <SearchSelect
          label="角色时区"
          search="搜索城市或时区"
          v-model="config.timezone"
          :options="zones"
        />
      </div>
      <PersonaField
        :target="config"
        :base="base"
        name="calendar_mode"
        title="日历"
        :options="{
          cn: '中国节假日与调休',
          festivals: '只参考节日',
          off: '关闭',
        }"
      />
    </div>
    <RegionPicker
      v-model="config.weather_city"
      :initial="base.weather_city"
      @pending="waiting = $event"
    />
    <DayBand
      title="休息"
      :labels="['休息时间', '起床时间']"
      v-model:start="config.sleep"
      v-model:end="config.wake"
    />
    <div class="fields field-pairs">
      <PersonaField
        :target="config"
        :base="base"
        kind="time"
        name="sleep"
        title="休息时间"
      />
      <PersonaField
        :target="config"
        :base="base"
        kind="time"
        name="wake"
        title="起床时间"
      />
      <PersonaField
        :target="config"
        :base="base"
        name="plan_density"
        title="日程密度"
        :options="{ relaxed: '舒缓', balanced: '均衡', full: '充实' }"
      />
      <PersonaField
        :target="config"
        :base="base"
        name="plan_visibility"
        title="新活动的可见范围"
        :options="{ character: '仅角色可见', public: '允许公开分享' }"
        help="设置新活动能否用于公开分享。自动发布还需满足发布设置。"
      />
    </div>
    <PersonaField
      :target="config"
      :base="base"
      kind="long"
      name="plan_preference"
      title="日程生成偏好"
    />
  </div>
</template>
<style scoped>
@media (max-width: 610px) {
  .fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
