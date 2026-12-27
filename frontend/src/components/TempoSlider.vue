<script setup lang="ts">
import { computed, ref } from "vue";
import { messageRanges, useOutput } from "../output";
import SourcePill from "../ui/SourcePill.vue";
import ResetButton from "./ResetButton.vue";

type Parameter = "limit" | "cps" | "low" | "high" | "gap" | "max_delay";
const props = defineProps<{
  name: Parameter;
  unit: string;
  from: string;
  to: string;
  stops?: number[];
}>();
const e = useOutput();
const keys = computed<Parameter[]>(() =>
  props.name === "low" ? ["low", "high"] : [props.name],
);
const pair = computed(() => keys.value.length === 2);
const spec = computed(() => messageRanges[props.name]);
const title = computed(() => (pair.value ? "停顿等待" : spec.value.title));
const active = ref<Parameter>();
const own = (key: Parameter) => key in e.draft;
const shared = computed(
  () =>
    !pair.value ||
    (!own("low") &&
      !own("high") &&
      e.settings.parents.low === e.settings.parents.high),
);
const step = (key: Parameter) => (key === "limit" ? 1 : 0.1);
function valid(key: Parameter) {
  const n = e.value[key];
  return (
    Number.isFinite(n) &&
    n >= messageRanges[key].min &&
    n <= messageRanges[key].max &&
    (step(key) !== 1 || Number.isInteger(n))
  );
}
const issue = computed(() => keys.value.some((key) => !valid(key)));
function numberInput(key: Parameter, event: Event) {
  const value = (event.target as HTMLInputElement).valueAsNumber;
  e.set(key, Number.isFinite(value) ? value : "");
}
function set(key: Parameter, n: number) {
  if (key === "low" && valid("high")) n = Math.min(e.value.high, n);
  if (key === "high" && valid("low")) n = Math.max(e.value.low, n);
  e.set(key, n);
}
function slide(key: Parameter, event: Event) {
  const input = event.target as HTMLInputElement;
  set(key, input.valueAsNumber);
  // When both thumbs meet, the browser would otherwise keep moving a clamped thumb.
  if (valid(key) && input.valueAsNumber !== e.value[key])
    input.value = String(e.value[key]);
}
function position(key: Parameter) {
  const { min, max } = messageRanges[key];
  return valid(key) ? (e.value[key] - min) / (max - min) : 0;
}
const band = computed(() => ({
  "--start": position("low") * 100 + "%",
  "--end": position("high") * 100 + "%",
}));
// Pick the closest thumb when the user taps the gap between the two handles.
function move(event: PointerEvent) {
  if (!pair.value || !event.isPrimary || event.button > 0) return;
  const track = event.currentTarget as HTMLDivElement;
  const { left, width } = track.getBoundingClientRect();
  const ratio = Math.min(
    1,
    Math.max(0, (event.clientX - left - 9) / Math.max(1, width - 18)),
  );
  if (event.type === "pointerdown") {
    const l = position("low"),
      h = position("high");
    active.value = ratio <= (l + h) / 2 ? "low" : "high";
    track.setPointerCapture(event.pointerId);
    event.preventDefault();
    track
      .querySelector<HTMLInputElement>('[data-key="' + active.value + '"]')
      ?.focus({ preventScroll: true });
  }
  if (active.value && track.hasPointerCapture(event.pointerId)) {
    set(active.value, Math.round(ratio * 120) / 10);
  }
}
</script>
<template>
  <div class="tempo adjuster" :id="name" tabindex="-1">
    <div class="tempo-head">
      <div class="indicator">
        <strong>{{ title }}</strong>
        <SourcePill
          v-if="shared"
          :own="own(name)"
          :parent="e.settings.parents[name]"
        />
        <ResetButton
          v-if="shared && own(name)"
          :label="title"
          :title="title + ' · 恢复' + (e.settings.parents[name] || '默认值')"
          @reset="keys.forEach((k) => e.reset(k))"
        />
      </div>
      <div class="amount">
        <template v-for="(key, i) in keys" :key="key">
          <span v-if="i">–</span>
          <UiInput
            type="number"
            :aria-label="messageRanges[key].title"
            :aria-invalid="!valid(key)"
            :min="messageRanges[key].min"
            :max="messageRanges[key].max"
            :step="key === 'limit' ? 1 : 'any'"
            required
            :value="e.value[key]"
            @input="numberInput(key, $event)"
          />
        </template>
        <span>{{ unit }}</span>
      </div>
    </div>
    <div v-if="!shared" class="sources">
      <div v-for="key in keys" :key="key">
        {{ key === "low" ? "最短" : "最长" }}
        <SourcePill :own="own(key)" :parent="e.settings.parents[key]" />
        <ResetButton
          v-if="own(key)"
          :label="messageRanges[key].title"
          @reset="e.reset(key)"
        />
      </div>
    </div>
    <div
      class="tempo-track"
      :class="{ dual: pair }"
      :style="pair ? band : undefined"
      @pointerdown="move"
      @pointermove="move"
      @lostpointercapture="active = undefined"
      @pointercancel="active = undefined"
    >
      <UiInput
        v-for="key in keys"
        :key="key"
        :data-key="key"
        type="range"
        :aria-label="'拖动调节' + messageRanges[key].title"
        :aria-valuetext="e.value[key] + unit"
        :value="valid(key) ? e.value[key] : spec.min"
        :min="spec.min"
        :max="spec.max"
        :step="step(key)"
        @input="slide(key, $event)"
      />
    </div>
    <div class="limits">
      <span>{{ from }}</span>
      <div v-if="stops" class="levels">
        <UiButton
          v-for="n in stops"
          :key="n"
          :aria-label="title + '设为 ' + n + unit"
          :aria-pressed="n === e.value[name]"
          @click="e.set(name, n)"
          >{{ n }}{{ unit }}</UiButton
        >
      </div>
      <span>{{ to }}</span>
    </div>
    <small v-if="issue" class="danger-text" role="alert"
      >请输入 {{ spec.min }} 到 {{ spec.max }} 之间的{{
        name === "limit" ? "整数" : "数值"
      }}</small
    >
    <small
      v-else-if="pair && e.value.low > e.value.high"
      class="danger-text"
      role="alert"
      >最短等待不能超过最长等待。</small
    >
  </div>
</template>
<style scoped>
.tempo {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  container: tempo / inline-size;
}
.tempo-head,
.indicator,
.amount,
.limits,
.levels,
.sources,
.sources > div {
  display: flex;
  align-items: center;
}
.tempo-head,
.limits {
  justify-content: space-between;
  gap: 5px;
}
.tempo-head,
.indicator,
.sources {
  flex-wrap: wrap;
}
.tempo-head {
  min-height: 34px;
}
.indicator {
  gap: 8px;
}
.indicator strong {
  font-size: 15px;
  font-weight: 650;
}
.amount {
  color: var(--brand);
  font-weight: 650;
  gap: 5px;
  font-size: 14px;
  margin-left: auto;
}
.amount .ui-input[type="number"] {
  width: 60px;
  min-width: 0;
  padding: 3px 5px;
  min-height: 32px;
  border-radius: 10px;
  border: 1px solid var(--line);
  text-align: center;
  font-size: 16px;
  font-weight: 700;
  background: color-mix(in srgb, var(--tint) 25%, var(--surface));
  color: var(--brand);
  font-variant-numeric: tabular-nums;
}
.amount .ui-input[aria-invalid="true"] {
  border-color: var(--red);
}
.amount .ui-input[type="number"]:focus {
  border-color: var(--berry);
}
.amount span:last-child {
  white-space: nowrap;
}
.sources {
  gap: 8px;
  font-size: 12px;
  color: var(--muted);
}
.sources > div {
  gap: 5px;
}
.tempo-track {
  display: grid;
  align-items: center;
  position: relative;
  padding: 1px 2px;
  min-height: 31px;
}
.tempo-track input.ui-input[type="range"] {
  --fill-track: linear-gradient(
    90deg,
    var(--berry) 0%,
    var(--berry) var(--filled),
    color-mix(in srgb, var(--berry) 13%, var(--line)) var(--filled)
  );
  width: 100%;
  padding: 0;
}
.tempo-track.dual {
  cursor: pointer;
  touch-action: pan-y;
}
.tempo-track.dual:before {
  content: "";
  position: absolute;
  left: 10px;
  right: 10px;
  height: 7px;
  top: calc(50% - 3.5px);
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    var(--line) var(--start),
    var(--berry) var(--start) var(--end),
    var(--line) var(--end)
  );
}
.tempo-track.dual .ui-input[type="range"] {
  --fill-track: transparent;
  pointer-events: none;
  grid-area: 1/1;
}
.tempo-track.dual input:focus {
  z-index: 1;
}
.limits {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.45;
}
.levels {
  gap: 5px;
}
.levels button {
  padding: 2px 7px;
  color: var(--muted);
  background: var(--subtle);
  font-size: 12px;
  border-radius: 999px;
  min-height: 24px;
}
.levels button:hover,
.levels button[aria-pressed="true"] {
  color: var(--brand);
  background: var(--tint);
}
.danger-text {
  font-size: 13px;
  margin-top: 5px;
}
@container tempo (max-width:410px) {
  .indicator strong {
    font-size: 14px;
  }
  .limits:has(.levels) {
    flex-wrap: wrap;
    row-gap: 7px;
  }
  .levels {
    order: 2;
    width: 100%;
    justify-content: center;
  }
  .levels button {
    flex: 1;
    min-height: 30px;
  }
  .amount .ui-input[type="number"] {
    width: 53px;
  }
  .indicator {
    gap: 4px;
  }
  .amount {
    font-size: 13px;
  }
}
@container tempo (max-width:350px) {
  .tempo-head {
    row-gap: 4px;
  }
}
</style>
