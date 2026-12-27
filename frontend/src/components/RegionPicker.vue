<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { CloudSun, MapPin } from "@lucide/vue";
import { api, useLoad, type Row } from "../state";
import SearchSelect from "./SearchSelect.vue";
import HelpTip from "./HelpTip.vue";
import Toggle from "./Toggle.vue";
import ResetButton from "./ResetButton.vue";
const props = defineProps<{
  modelValue: string;
  weather?: string;
  initial: string;
}>();
const emit = defineEmits<{
  "update:modelValue": [code: string];
  pending: [value: boolean];
}>();
const enabled = ref(!!props.modelValue);
const province = ref("");
const { data, error, reload } = useLoad(
  async () => (enabled.value ? api("regions", {}, true) : { items: [] }),
  () => enabled.value,
);
const cities = computed<Row[]>(() => data.value?.items || []);
const provinces = computed(() =>
  Array.from(new Set(cities.value.map((v: Row) => v.province as string))).map(
    (v) => ({ value: v, title: v }),
  ),
);
const list = computed(() =>
  cities.value
    .filter((c) => c.province === province.value)
    .map((c) => ({ value: c.code, title: c.city })),
);
watch(
  [cities, () => props.modelValue],
  () => {
    if (props.modelValue) {
      const selected = cities.value.find((c) => c.code === props.modelValue);
      if (selected) province.value = selected.province;
      enabled.value = true;
    }
  },
  { immediate: true },
);
function chooseProvince(value: string) {
  province.value = value;
  emit("update:modelValue", list.value.length === 1 ? list.value[0].value : "");
}
function toggle(value: boolean) {
  enabled.value = value;
  if (!value) {
    province.value = "";
    emit("update:modelValue", "");
  }
}
function reset() {
  province.value = "";
  enabled.value = !!props.initial;
  emit("update:modelValue", props.initial);
}
watch(
  [enabled, () => props.modelValue],
  () => emit("pending", enabled.value && !props.modelValue),
  { immediate: true },
);
</script>
<template>
  <section class="weather-block stack tight" id="weather" tabindex="-1">
    <div class="row between">
      <div class="row">
        <CloudSun /><strong>角色所在地天气</strong
        ><HelpTip
          text="选定城市后，每 30 分钟更新天气。仅用于角色的私聊和日程规划。"
        />
      </div>
      <div class="row controls">
        <Toggle
          label="角色所在地天气"
          :model-value="enabled"
          @update:model-value="toggle"
        />
        <ResetButton
          label="天气地区"
          :disabled="enabled === !!initial && modelValue === initial"
          @reset="reset"
        />
      </div>
    </div>
    <template v-if="enabled">
      <p v-if="error" role="alert">
        地区列表加载失败
        <UiButton type="button" class="link" @click="reload()">重试</UiButton>
      </p>
      <div class="fields" v-else>
        <div class="field">
          省份或地区
          <SearchSelect
            :model-value="province"
            label="省份或地区"
            :options="provinces"
            search="搜索省份或地区"
            placeholder="选择省份或地区"
            @update:model-value="chooseProvince"
          />
        </div>
        <div class="field">
          城市
          <SearchSelect
            :model-value="modelValue"
            :disabled="!province"
            label="城市"
            :options="list"
            search="搜索城市"
            placeholder="选择城市"
            @update:model-value="emit('update:modelValue', $event)"
          />
        </div>
      </div>
      <small v-if="weather && modelValue" class="row"
        ><MapPin />{{ weather }}</small
      >
      <small v-if="!modelValue">请选择城市以启用天气。</small>
      <small
        >天气数据来自
        <a
          href="https://open-meteo.com/"
          target="_blank"
          rel="noopener noreferrer"
          >Open-Meteo</a
        >，免费服务仅限非商业使用。</small
      >
    </template>
  </section>
</template>
<style scoped>
.weather-block {
  background: var(--subtle);
  border-radius: 15px;
  padding: 16px;
}
.weather-block svg,
.weather-block a {
  color: var(--accent);
}
.controls {
  flex: none;
  gap: 6px;
}
.weather-block > .row {
  gap: 6px;
}
@media (max-width: 440px) {
  .weather-block {
    padding: 12px;
  }
  .weather-block .row svg {
    display: none;
  }
}
</style>
