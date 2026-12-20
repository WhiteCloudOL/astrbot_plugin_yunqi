<script setup lang="ts">
import { computed, ref } from "vue";
import {
  Feather,
  SunMedium,
  Flame,
  SlidersHorizontal,
  Check,
} from "@lucide/vue";
import { clone, type Row } from "../state";
import { contactDefault } from "../contactPolicy";
import { applyPreset } from "../presets";
import HelpTip from "./HelpTip.vue";
const props = defineProps<{
  config: Row;
  source: Row;
  defaults: Row;
  data: Row;
  global: boolean;
  autoPlan?: boolean;
}>();
const emit = defineEmits<{ apply: [value: Row] }>();
const custom = ref<Row>();
const icons: Row = {
  quiet: Feather,
  balanced: SunMedium,
  lively: Flame,
  custom: SlidersHorizontal,
};
const names: Row = {
  off: "规则触发",
  quiet: "克制",
  natural: "自然",
  active: "活跃",
  watch: "仅观察",
};
const activityNames: Row = { quiet: "克制", natural: "自然", active: "活跃" };
const options = computed<Row[]>(() => [
  ...props.data.presets,
  { key: "custom", title: "自定义", description: "保留手动调整的组合" },
]);
const active = computed(() => {
  const id = props.config.preset;
  const item = props.data.presets.find((x: Row) => x.key === id);
  return item && fits(item) ? id : "custom";
});
function fits(option: Row) {
  return (
    props.config.account_cap === option.account_cap &&
    props.config.proactive_delivery === option.proactive_delivery &&
    props.config.creative?.auto_draw === option.creative.auto_draw &&
    props.config.creative?.auto_space === option.creative.auto_space &&
    (!props.global || props.autoPlan !== false) &&
    props.data.preset_features.every(
      (k: string) =>
        props.config.features.includes(k) === option.features.includes(k),
    ) &&
    props.data.preset_fields.every(
      (k: string) => props.config.rules[k] === option.rules[k],
    ) &&
    Object.entries(option.contacts || {}).every(
      ([key, val]) =>
        (props.config.rules.contacts[key] ??
          contactDefault(props.config.rules, key)) === val,
    )
  );
}
function choose(id: string) {
  if (active.value === id) return;
  if (id === "custom") {
    const manual = custom.value || props.source.custom;
    if (manual) use(manual, id);
    else emit("apply", { ...clone(props.config), preset: "custom" });
    return;
  }
  const item = options.value.find((x) => x.key === id);
  if (item) use(item, id);
}
function use(source: Row, id: string) {
  if (active.value === "custom") custom.value = clone(props.config);
  emit("apply", applyPreset(props.config, source, id, props.data));
}
</script>
<template>
  <section class="card presets">
    <header class="row between wrap">
      <h2 class="row">
        {{ global ? "全局互动预设" : "角色互动预设"
        }}<HelpTip
          text="统一设置自动日程、主动联系、群聊接话和自主创作。运行暂停、用户和群聊授权及角色独立设置继续生效。"
        />
      </h2>
    </header>
    <div class="modes" role="group" aria-label="互动预设">
      <button
        v-for="x in options"
        :class="x.key"
        :key="x.key"
        :aria-pressed="active === x.key"
        @click="choose(x.key)"
      >
        <span class="row"
          ><span class="preset-icon"><component :is="icons[x.key]" /></span
          ><strong>{{ x.title }}</strong
          ><Check v-if="active === x.key"
        /></span>
        <small>{{ x.description }}</small>
      </button>
    </div>
    <div class="summary">
      <span
        >自动日程
        <b>{{
          autoPlan !== false && config.features.includes("planner")
            ? "开启"
            : "关闭"
        }}</b></span
      >
      <span
        >主动消息 <b>{{ config.proactive_delivery ? "开启" : "关闭" }}</b></span
      >
      <span
        >自主联系
        <b>{{ activityNames[config.rules.initiative_level] }}</b></span
      >
      <span
        >单个会话 <b>每天最多 {{ config.rules.daily_cap }} 次</b></span
      >
      <span
        >最短间隔
        <b>{{
          config.rules.interval >= 60 && config.rules.interval % 60 === 0
            ? config.rules.interval / 60 + " 小时"
            : config.rules.interval + " 分钟"
        }}</b></span
      >
      <span
        >群聊接话
        <b>{{
          (config.rules.contacts.group_reply ??
          contactDefault(config.rules, "group_reply"))
            ? names[config.rules.air]
            : "关闭"
        }}</b></span
      >
      <span
        >读空气
        <b>{{
          (config.rules.contacts.air_model ??
          contactDefault(config.rules, "air_model"))
            ? "开启"
            : "关闭"
        }}</b></span
      >
      <span
        >自主绘图
        <b>{{ config.creative?.auto_draw ? "开启" : "关闭" }}</b></span
      >
      <span
        >自主空间
        <b>{{
          config.creative?.auto_space && config.features.includes("public_wall")
            ? "开启"
            : "关闭"
        }}</b></span
      >
      <span
        >勿扰
        <b>{{
          config.rules.quiet_start === config.rules.quiet_end
            ? "关闭"
            : config.rules.quiet_start + " – " + config.rules.quiet_end
        }}</b></span
      >
    </div>
  </section>
</template>
<style scoped>
.presets {
  display: grid;
  gap: 16px;
  container: presets / inline-size;
}
.modes {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.modes button {
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  text-align: left;
  gap: 9px;
  align-items: stretch;
  min-width: 0;
  padding: 15px 16px;
  background: var(--subtle);
  border: 1px solid transparent;
  border-radius: 14px;
}
.modes .row {
  gap: 9px;
  justify-content: flex-start;
}
.modes button:hover {
  border-color: var(--focus);
}
.modes button[aria-pressed="true"] {
  background: var(--selected);
  border-color: var(--accent);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--accent) 20%, transparent);
}
.preset-icon {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  color: var(--accent);
  background: var(--soft);
}
.quiet .preset-icon {
  background: var(--mint);
  color: var(--ok);
}
.balanced .preset-icon {
  background: var(--peach);
  color: var(--orange);
}
.lively .preset-icon {
  background: var(--pink);
  color: var(--red);
}
.row > svg {
  color: var(--accent);
  margin-left: auto;
}
.modes small {
  white-space: normal;
  line-height: 1.5;
  font-size: 0.84rem;
}
.summary {
  display: flex;
  flex-wrap: wrap;
  gap: 7px 26px;
  color: var(--muted);
  font-size: 0.87rem;
  font-variant-numeric: tabular-nums;
}
.summary b {
  font-weight: 550;
  color: var(--ink);
  margin-left: 5px;
}
@container presets (max-width:850px) {
  .modes {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container presets (max-width:480px) {
  .modes {
    gap: 7px;
  }
  .modes button {
    padding: 10px;
  }
  .preset-icon {
    height: 23px;
    width: 23px;
    border-radius: 7px;
  }
  .preset-icon svg,
  .modes .row > svg {
    width: 16px;
  }
  .modes .row {
    gap: 5px;
  }
  .modes small {
    font-size: 0.8rem;
  }
  .summary {
    gap: 6px 16px;
  }
}
</style>
