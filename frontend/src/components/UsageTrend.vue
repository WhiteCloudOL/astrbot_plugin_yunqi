<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, useId, watch } from "vue";
import { amount, shift, type Row } from "../state";
const props = defineProps<{ rows: Row[]; start: string; end: string }>();
const host = ref<HTMLElement>();
const chart = ref<SVGSVGElement>();
const width = ref(920);
const height = 265;
const left = 53,
  right = 20,
  top = 14,
  bottom = 35;
const id = useId().replace(/:/g, "");
const series = [
  { key: "input", label: "实际输入", color: "var(--plot-input)" },
  { key: "output", label: "实际输出", color: "var(--plot-output)" },
  { key: "cached", label: "输入缓存", color: "var(--plot-cache)" },
  { key: "output_cached", label: "输出缓存", color: "var(--plot-history)" },
] as const;
const visible = ref<string[]>(series.map((s) => s.key));
const points = computed<Row[]>(() => {
  const map = new Map(props.rows.map((r) => [r.day, r]));
  const result: Row[] = [];
  if (!props.start || !props.end || props.start > props.end) return props.rows;
  for (
    let date = props.start, n = 0;
    date <= props.end && n < 367;
    n++, date = shift(date, 1)
  ) {
    result.push(
      map.get(date) || {
        day: date,
        calls: 0,
        input: 0,
        output: 0,
        cached: null,
        output_cached: null,
        cache_write: null,
      },
    );
  }
  return result;
});
const available = computed(() =>
  series.filter((s) => props.rows.some((r) => r[s.key] != null)),
);
const activeSeries = computed(() =>
  available.value.filter((s) => visible.value.includes(s.key)),
);
const selected = ref(0);
const current = computed(() => points.value[selected.value]);
watch(
  points,
  (newPoints) => {
    const found = newPoints.map((p) => p.calls > 0).lastIndexOf(true);
    selected.value = found >= 0 ? found : Math.max(0, newPoints.length - 1);
  },
  { immediate: true },
);
let observer: ResizeObserver | undefined;
onMounted(() => {
  if (!host.value) return;
  observer = new ResizeObserver(
    ([entry]) =>
      (width.value = Math.max(320, Math.floor(entry.contentRect.width))),
  );
  observer.observe(host.value);
});
onBeforeUnmount(() => observer?.disconnect());
const maximum = computed(() => {
  const max = Math.max(
    1,
    ...points.value.flatMap((r) =>
      activeSeries.value.map((s) => Number(r[s.key]) || 0),
    ),
  );
  const unit = 10 ** Math.floor(Math.log10(max / 4));
  return Math.max(4, Math.ceil(max / (4 * unit)) * 4 * unit);
});
const yTicks = computed(() =>
  [4, 3, 2, 1, 0].map((n) => (maximum.value * n) / 4),
);
const x = (i: number) =>
  points.value.length <= 1
    ? (width.value - left - right) / 2 + left
    : left + (i * (width.value - left - right)) / (points.value.length - 1);
const y = (n: number) =>
  top + (height - top - bottom) * (1 - n / maximum.value);
function tickLabel(n: number) {
  if (n >= 1e6)
    return (
      (n / 1e6).toLocaleString("zh-CN", { maximumFractionDigits: 1 }) + "m"
    );
  if (n >= 1000)
    return (
      (n / 1000).toLocaleString("zh-CN", { maximumFractionDigits: 1 }) + "k"
    );
  return String(Math.round(n));
}
const xTicks = computed(() => {
  const count = Math.min(
    points.value.length,
    Math.max(2, Math.floor((width.value - left - right) / 90)),
  );
  if (count <= 1) return points.value.map((_, i) => i);
  return [
    ...new Set(
      Array.from({ length: count }, (_, i) =>
        Math.round((i * (points.value.length - 1)) / (count - 1)),
      ),
    ),
  ];
});
const lines = computed(() =>
  activeSeries.value.map((s) => {
    const segments: { px: number; py: number; i: number }[][] = [];
    let part: { px: number; py: number; i: number }[] = [];
    for (const [i, r] of points.value.entries()) {
      if (r[s.key] == null) {
        if (part.length) segments.push(part);
        part = [];
        continue;
      }
      part.push({ px: x(i), py: y(Number(r[s.key])), i });
    }
    if (part.length) segments.push(part);
    return {
      ...s,
      segments,
      path: segments
        .map((part) =>
          part.map((p, i) => (i ? "L" : "M") + p.px + "," + p.py).join(" "),
        )
        .join(" "),
    };
  }),
);
function area(part: { px: number; py: number }[]) {
  return (
    "M" +
    part[0].px +
    "," +
    y(0) +
    " " +
    part.map((p) => "L" + p.px + "," + p.py).join(" ") +
    " L" +
    part[part.length - 1].px +
    "," +
    y(0) +
    " Z"
  );
}
function select(event: PointerEvent) {
  const rect = chart.value?.getBoundingClientRect();
  if (!rect || !points.value.length) return;
  const local = ((event.clientX - rect.left) / rect.width) * width.value;
  selected.value = Math.max(
    0,
    Math.min(
      points.value.length - 1,
      Math.round(
        ((local - left) / (width.value - left - right)) *
          (points.value.length - 1),
      ),
    ),
  );
}
function move(delta: number) {
  selected.value = Math.max(
    0,
    Math.min(points.value.length - 1, selected.value + delta),
  );
}
function toggle(key: string) {
  if (visible.value.includes(key)) {
    if (activeSeries.value.length > 1)
      visible.value = visible.value.filter((k) => k !== key);
  } else visible.value = [...visible.value, key];
}
function formatted(key: string) {
  const value = current.value?.[key];
  return value == null ? "未上报" : amount(value);
}
</script>
<template>
  <div class="trend" ref="host">
    <div class="legend row wrap">
      <UiButton
        v-for="s in series"
        :key="s.key"
        class="legend-item"
        :aria-pressed="
          visible.includes(s.key) && available.some((v) => v.key === s.key)
        "
        :disabled="!available.some((v) => v.key === s.key)"
        @click="toggle(s.key)"
      >
        <span class="swatch" :style="{ background: s.color }" />{{ s.label }}
        <small v-if="!available.some((v) => v.key === s.key)">未上报</small>
      </UiButton>
    </div>
    <div v-if="current" class="hover-summary row wrap" aria-live="polite">
      <strong>{{ current.day }}</strong><small>{{ current.calls }} 次</small>
      <span v-for="s in series" :key="s.key" class="datum"
        ><i :style="{ background: s.color }" />{{ s.label }}
        <b>{{ formatted(s.key) }}</b></span
      >
    </div>
    <svg
      ref="chart"
      :viewBox="'0 0 ' + width + ' ' + height"
      :height="height"
      width="100%"
      role="group"
      tabindex="0"
      aria-label="每日 Token 趋势图，左右方向键切换日期"
      @pointermove="select"
      @pointerdown="select"
      @keydown.left.prevent="move(-1)"
      @keydown.right.prevent="move(1)"
    >
      <defs>
        <linearGradient
          v-for="s in series"
          :key="s.key"
          :id="id + s.key"
          x1="0"
          y1="0"
          x2="0"
          y2="1"
        >
          <stop offset="0%" :stop-color="s.color" stop-opacity=".15" />
          <stop offset="100%" :stop-color="s.color" stop-opacity=".015" />
        </linearGradient>
      </defs>
      <g v-for="n in yTicks" :key="n">
        <line
          :x1="left"
          :x2="width - right"
          :y1="y(n)"
          :y2="y(n)"
          stroke="var(--line)"
          :stroke-dasharray="n ? '4 5' : ''"
        />
        <text :x="left - 10" :y="y(n) + 4" text-anchor="end">
          {{ tickLabel(n) }}
        </text>
      </g>
      <g v-for="line in lines" :key="line.key">
        <template v-if="line.key === 'input' || line.key === 'output'">
          <path
            v-for="(part, i) in line.segments.filter((x) => x.length > 1)"
            :key="i"
            :d="area(part)"
            :fill="'url(#' + id + line.key + ')'"
          />
        </template>
        <path
          :d="line.path"
          :stroke="line.color"
          stroke-width="2.1"
          stroke-linecap="round"
          stroke-linejoin="round"
          fill="none"
          :stroke-dasharray="line.key.includes('cached') ? '5 4' : undefined"
        />
        <circle
          v-for="part in line.segments.filter((x) => x.length === 1)"
          :key="part[0].i"
          :cx="part[0].px"
          :cy="part[0].py"
          r="3"
          :fill="line.color"
        />
      </g>
      <g v-if="current">
        <line
          :x1="x(selected)"
          :x2="x(selected)"
          :y1="top"
          :y2="y(0)"
          stroke="var(--muted)"
          stroke-opacity=".45"
          stroke-dasharray="4 4"
        />
        <template v-for="s in activeSeries" :key="s.key">
          <circle
            v-if="current[s.key] != null"
            :cx="x(selected)"
            :cy="y(current[s.key])"
            r="4"
            :fill="s.color"
            stroke="var(--surface)"
            stroke-width="1.5"
          />
        </template>
      </g>
      <text
        v-for="i in xTicks"
        :key="i"
        :x="x(i)"
        :y="height - 10"
        text-anchor="middle"
      >
        {{ points[i].day.slice(5).replace("-", "/") }}
      </text>
    </svg>
  </div>
</template>
<style scoped>
.trend {
  --plot-input: #ee548b;
  --plot-output: #24aa8c;
  --plot-cache: #a477d8;
  --plot-history: #d9952a;
}
.dark .trend {
  --plot-input: #ff85b3;
  --plot-output: #60d5b5;
  --plot-cache: #c7a4ff;
  --plot-history: #f7c373;
}
.trend {
  min-width: 0;
}
.legend {
  gap: 6px 12px;
  padding: 2px 0 10px;
}
.legend-item {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 5px 8px;
  border-radius: 8px;
  color: var(--muted);
  font-size: 0.85rem;
}
.legend-item[aria-pressed="true"] {
  background: var(--soft);
  color: var(--ink);
}
.swatch {
  width: 17px;
  height: 4px;
  border-radius: 4px;
}
.hover-summary {
  gap: 7px 14px;
  min-height: 42px;
  padding: 8px 12px;
  background: var(--subtle);
  border-radius: 9px;
  font-size: 0.82rem;
  align-items: center;
}
.datum {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}
.datum i {
  width: 7px;
  height: 7px;
  border-radius: 100%;
}
.datum b {
  font-variant-numeric: tabular-nums;
}
svg {
  display: block;
  max-width: 100%;
  touch-action: pan-y;
}
svg text {
  fill: var(--muted);
  font-size: 11.5px;
  font-family: inherit;
}
</style>
