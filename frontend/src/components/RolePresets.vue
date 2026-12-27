<script setup lang="ts">
import { computed, ref, watchEffect } from "vue";
import { Check, ChevronDown, Sparkles } from "@lucide/vue";
import light from "../assets/characters/preset-light.webp";
import natural from "../assets/characters/preset-natural.webp";
import activeBadge from "../assets/characters/preset-active.webp";
import customBadge from "../assets/characters/preset-custom.webp";
import { clone, type Row } from "../state";
import { contactDefault } from "../contactPolicy";
import { applyPreset, presetContacts } from "../presets";
import { hasPin, resetPins } from "../usePolicyScope";
import HelpTip from "./HelpTip.vue";
import SourcePill from "../ui/SourcePill.vue";
import ResetButton from "./ResetButton.vue";
const props = defineProps<{
  config: Row;
  source: Row;
  defaults: Row;
  pins?: string[];
  form?: Row;
  data: Row;
  global: boolean;
  session?: boolean;
  autoPlan?: boolean;
}>();
const emit = defineEmits<{ apply: [value: Row, autoPlan?: boolean] }>();
const custom = ref<{ value: Row; autoPlan?: boolean }>();
const captions: Record<string, string> = {
  quiet: "轻声回应，少打扰",
  balanced: "适时问候，顺着聊",
  lively: "多聊聊，懂气氛",
  custom: "按习惯自由搭配",
};
const overview = ref(false);
const parentName = computed(() => (props.session ? "平台" : "全局"));
const windowRules = computed(() => props.config.rules);
const icons: Record<string, string> = {
  quiet: light,
  balanced: natural,
  lively: activeBadge,
  custom: customBadge,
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
// Restrict reset to the fields and switches managed by the four preset cards.
const inherited = computed(() => {
  if (props.global || !props.defaults?.rules) return;
  const next = applyPreset(
    props.config,
    props.defaults,
    props.defaults.preset,
    props.data,
  );
  next.base_preset = props.defaults.base_preset;
  const order: string[] = props.config.features;
  next.features = [
    ...order.filter((k) => next.features.includes(k)),
    ...next.features.filter((k: string) => !order.includes(k)),
  ];
  return next;
});
const managed = computed<string[]>(() => [
  "preset",
  "base_preset",
  "account_cap",
  "proactive_delivery",
  "creative.auto_draw",
  "creative.auto_space",
  ...props.data.preset_features.map((k: string) => "features." + k),
  ...props.data.preset_fields.map((k: string) => "rules." + k),
  ...presetContacts.map((k) => "rules.contacts." + k),
]);
function differs(path: string) {
  const fields = path.split(".");
  const read = (row: Row) =>
    fields[0] === "features"
      ? row.features.includes(fields[1])
      : fields.reduce((value, field) => value[field], row);
  return read(props.config) !== read(props.defaults);
}
const customPreset = computed(
  () =>
    !!inherited.value &&
    managed.value.some(
      (path) =>
        differs(path) || (props.form && hasPin(props.pins, props.form, path)),
    ),
);
// Editing a released value again cancels its reset, including edits in the quiet-hours panel.
watchEffect(() => {
  const released: string[] = props.form?.inherit || [];
  if (!released.length || !props.form || !inherited.value) return;
  const keep = released.filter(
    (path) => !managed.value.includes(path) || !differs(path),
  );
  if (keep.length !== released.length) props.form.inherit = keep;
});
function inherit() {
  if (!inherited.value) return;
  if (active.value === "custom")
    custom.value = { value: clone(props.config), autoPlan: props.autoPlan };
  emit("apply", inherited.value);
  if (props.form) {
    for (const path of managed.value) resetPins(props.pins, props.form, path);
  }
}
function choose(id: string) {
  if (active.value === id) return;
  if (id === "custom") {
    const manual = custom.value?.value || props.source.custom;
    if (manual) use(manual, id);
    else emit("apply", { ...clone(props.config), preset: "custom" });
    return;
  }
  const item = options.value.find((x) => x.key === id);
  if (item) use(item, id);
}
function use(source: Row, id: string) {
  if (active.value === "custom")
    custom.value = { value: clone(props.config), autoPlan: props.autoPlan };
  const next = applyPreset(props.config, source, id, props.data);
  // Returning from a preview must preserve the user's ordering and the original base.
  const prior = id === "custom" ? custom.value : undefined;
  if (prior) {
    next.base_preset = prior.value.base_preset;
    next.preset = prior.value.preset;
  }
  const order: string[] = (prior?.value || props.source).features;
  next.features = [
    ...order.filter((k) => next.features.includes(k)),
    ...next.features.filter((k: string) => !order.includes(k)),
  ];
  emit(
    "apply",
    next,
    props.global
      ? prior
        ? prior.autoPlan
        : id === "custom"
          ? props.autoPlan
          : true
      : undefined,
  );
}
</script>
<template>
  <section class="card presets" id="interaction-presets" tabindex="-1">
    <header class="row between wrap">
      <h2 class="row">
        <span class="mini-icon brand"><Sparkles /></span>
        互动预设
        <HelpTip
          :label="
            (global ? '全局' : session ? '会话' : '平台') + '互动预设说明'
          "
          text="预设同时调整日程、主动联系、群聊参与和自主创作。联系频率和勿扰时段也会跟随所选预设变化，保存前可以继续微调。"
        />
      </h2>
      <div class="row tight wrap preset-actions">
        <template v-if="inherited">
          <SourcePill :own="customPreset" :parent="parentName" />
          <ResetButton
            v-if="customPreset"
            label="互动预设"
            :title="'恢复' + parentName + '互动预设'"
            @reset="inherit"
          />
        </template>
        <UiButton
          class="effect"
          :aria-expanded="overview"
          @click="overview = !overview"
        >
          {{ overview ? "收起详情" : "预设会改什么？" }}<ChevronDown />
        </UiButton>
      </div>
    </header>
    <div class="modes" role="group" aria-label="互动预设">
      <UiButton
        v-for="x in options"
        :class="x.key"
        :key="x.key"
        :aria-pressed="active === x.key"
        :title="x.description"
        @click="choose(x.key)"
      >
        <img
          class="cat-art preset-icon"
          :src="icons[x.key]"
          width="72"
          height="72"
          alt=""
          decoding="async"
        />
        <span class="caption"
          ><strong>{{ x.title }}</strong
          ><small>{{ captions[x.key] || x.description }}</small></span
        >
        <span class="mark" v-if="active === x.key"
          ><Check aria-hidden="true"
        /></span>
      </UiButton>
    </div>
    <div class="breakdown" :class="{ open: overview }" :inert="!overview">
      <div class="inside">
        <p class="fine">
          {{ global ? "全局默认" : session ? "当前会话" : "当前平台" }} ·
          {{ options.find((item) => item.key === active)?.description }}
        </p>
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
            >主动消息
            <b>{{ config.proactive_delivery ? "开启" : "关闭" }}</b></span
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
              config.creative?.auto_space &&
              config.features.includes("public_wall")
                ? "开启"
                : "关闭"
            }}</b></span
          >
          <span
            >勿扰
            <b>{{
              windowRules.quiet_start === windowRules.quiet_end
                ? "关闭"
                : windowRules.quiet_start + " – " + windowRules.quiet_end
            }}</b></span
          >
        </div>
      </div>
    </div>
  </section>
</template>
<style scoped>
.presets {
  display: grid;
  container: presets / inline-size;
  padding-block: clamp(16px, 1.6vw, 24px);
}
header {
  gap: 10px;
  margin-bottom: 14px;
}
h2 {
  gap: 9px;
  font-size: 18px;
}
.mini-icon {
  width: 34px;
  height: 34px;
  flex: none;
  border-radius: 12px;
}
.mini-icon svg {
  width: 19px;
  height: 19px;
}
.preset-actions {
  margin-left: auto;
}
.effect {
  display: inline-flex;
  min-inline-size: calc(7em + 32px);
  justify-content: center;
  gap: 5px;
  color: var(--muted);
  font-size: 13px;
  align-items: center;
  border-radius: 12px;
  min-height: 33px;
  padding: 4px 6px;
}
.effect:hover {
  color: var(--brand);
  background: var(--subtle);
}
.effect svg {
  width: 15px;
  height: 15px;
  transition: rotate 0.3s var(--ease-smooth);
}
.effect[aria-expanded="true"] svg {
  rotate: 180deg;
}
.modes {
  display: grid;
  gap: 13px;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.modes button {
  --wash: var(--tint);
  --tone: var(--brand);
  position: relative;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  text-align: left;
  gap: 10px;
  align-items: center;
  min-width: 0;
  min-height: 99px;
  padding: 10px 12px;
  background: color-mix(in srgb, var(--wash) 62%, var(--surface));
  border: 1px solid color-mix(in srgb, var(--tone) 13%, var(--wash));
  border-radius: 18px;
}
.modes .quiet {
  --wash: var(--lilac-bg);
  --tone: var(--lilac);
}
.modes .lively {
  --wash: var(--peach);
  --tone: var(--orange);
}
.modes .custom {
  --wash: var(--sky-bg);
  --tone: var(--sky);
}
.modes button:hover {
  border-color: var(--berry);
  translate: 0 -1.5px;
}
.modes button[aria-pressed="true"] {
  border-color: var(--berry);
  box-shadow:
    inset 0 0 0 1px var(--berry),
    0 5px 14px color-mix(in srgb, var(--berry) 10%, transparent);
}
.caption {
  display: grid;
  gap: 5px;
  min-width: 0;
}
.caption strong {
  font-weight: 680;
  font-size: 16px;
  color: var(--tone);
}
.modes button[aria-pressed="true"] strong {
  color: var(--brand);
}
.preset-icon {
  width: clamp(56px, 7.4cqi, 78px);
  height: auto;
  aspect-ratio: 1;
  --glow: 7px;
  object-fit: contain;
  transition: translate 0.4s var(--ease-spring);
}
.modes button[aria-pressed="true"] .preset-icon {
  animation: ui-badge 0.56s var(--ease-smooth);
}
.modes button:hover .preset-icon {
  translate: 0 -2px;
}
.mark {
  display: grid;
  place-items: center;
  position: absolute;
  top: 9px;
  right: 9px;
  width: 19px;
  height: 19px;
  background: var(--berry);
  border-radius: 50%;
  color: var(--on-berry);
  animation: ui-arrive 0.34s var(--ease-spring);
}
.mark svg {
  width: 13px;
  height: 13px;
  stroke-width: 2.6;
}
.modes small {
  white-space: normal;
  line-height: 1.45;
  font-size: 12.5px;
  color: color-mix(in srgb, var(--ink) 24%, var(--muted));
}
.breakdown {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.35s var(--ease-smooth);
}
.breakdown.open {
  grid-template-rows: 1fr;
}
.inside {
  overflow: hidden;
}
.inside p {
  margin: 12px 0 8px;
}
.summary {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.summary span {
  display: grid;
  gap: 4px;
  border-radius: 12px;
  background: var(--subtle);
  padding: 9px 12px;
}
.summary b {
  font-weight: 600;
  color: var(--ink);
}
@container presets (max-width:915px) {
  .modes {
    gap: 9px;
  }
  .modes button {
    padding: 8px 10px;
    gap: 6px;
  }
  .preset-icon {
    width: 54px;
  }
}
@container presets (max-width:760px) {
  .modes {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .modes button {
    min-height: 80px;
    gap: 10px;
    padding: 8px 12px;
  }
  .summary {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@container presets (max-width:445px) {
  header {
    margin-bottom: 11px;
    gap: 5px;
  }
  .effect {
    font-size: 12px;
    padding-inline: 3px;
    gap: 2px;
  }
  h2 {
    gap: 5px;
    font-size: 16px;
  }
  .modes button {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 5px 5px 10px;
    gap: 0;
    min-height: 108px;
  }
  .preset-icon {
    width: 53px;
  }
  .caption strong {
    font-size: 15px;
  }
  .modes small {
    font-size: 12px;
  }
  .caption {
    gap: 2px;
  }
  .summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
