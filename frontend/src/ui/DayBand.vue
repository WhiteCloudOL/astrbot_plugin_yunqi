<script setup lang="ts">
import { computed, ref } from "vue";
import {
  Moon,
  Sun,
  Sunrise,
  Sunset,
  MoonStar,
  GripVertical,
} from "@lucide/vue";
const props = defineProps<{
  labels?: [string, string];
  allow?: boolean;
  title?: string;
}>();
const start = defineModel<string | number | null>("start");
const end = defineModel<string | number | null>("end");
const active = ref<number>();
const track = ref<HTMLElement>();
const mins = (v: typeof start.value) => {
  const s = String(v || "");
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(s)
    ? Number(s.slice(0, 2)) * 60 + Number(s.slice(3))
    : null;
};
const positions = computed(() => [mins(start.value), mins(end.value)]);
const minutes = computed(() => {
  const [s, e] = positions.value;
  return s == null || e == null ? 0 : (e - s + 1440) % 1440;
});
const intervals = computed(() => {
  const [s, e] = positions.value;
  if (!minutes.value || s == null || e == null) return [];
  return (
    s < e
      ? [[s, e]]
      : [
          [0, e],
          [s, 1440],
        ]
  ).map(([a, b]) => ({ left: a / 14.4 + "%", width: (b - a) / 14.4 + "%" }));
});
const caption = computed(() =>
  minutes.value
    ? [
        Math.floor(minutes.value / 60) &&
          Math.floor(minutes.value / 60) + " 小时",
        minutes.value % 60 && (minutes.value % 60) + " 分",
      ]
        .filter(Boolean)
        .join(" ")
    : "不限制",
);
function setTime(index: number, n: number) {
  const value = Math.max(0, Math.min(1439, n));
  const text =
    String(Math.floor(value / 60)).padStart(2, "0") +
    ":" +
    String(value % 60).padStart(2, "0");
  if (index === 0) start.value = text;
  else end.value = text;
}
function pos(event: PointerEvent) {
  const bounds = track.value!.getBoundingClientRect();
  return Math.min(
    1439,
    Math.max(
      0,
      Math.round(((event.clientX - bounds.left) / bounds.width) * 96) * 15,
    ),
  );
}
function down(event: PointerEvent, choice?: number) {
  if (event.button !== 0 || !event.isPrimary) return;
  const target = pos(event);
  const [s, e] = positions.value;
  const i =
    choice ??
    (Math.abs(target - (s ?? 0)) <= Math.abs(target - (e ?? 1440)) ? 0 : 1);
  active.value = i;
  track.value!.setPointerCapture(event.pointerId);
  if (choice === undefined) setTime(i, target);
}
function move(event: PointerEvent) {
  if (
    active.value != null &&
    event.isPrimary &&
    track.value?.hasPointerCapture(event.pointerId)
  )
    setTime(active.value, pos(event));
}
function keyboard(event: KeyboardEvent, i: number) {
  const base = positions.value[i] ?? 0;
  const map: Record<string, number> = {
    Home: 0,
    End: 1439,
    PageUp: base + 60,
    PageDown: base - 60,
    ArrowLeft: base - 15,
    ArrowDown: base - 15,
    ArrowRight: base + 15,
    ArrowUp: base + 15,
  };
  if (!(event.key in map)) return;
  event.preventDefault();
  setTime(i, map[event.key]);
}
</script>
<template>
  <div class="day-band" :class="{ allow }">
    <div class="row between">
      <span
        ><Moon v-if="!allow" /><Sun v-else />{{
          title || (allow ? "可联系" : "勿扰")
        }}
        · {{ minutes && positions[0]! > positions[1]! ? "跨天 · " : ""
        }}{{ caption }}</span
      >
      <small>{{ start || "—" }} – {{ end || "—" }}</small>
    </div>
    <div class="ruler">
      <div
        ref="track"
        class="track-24"
        :class="{ dragging: active != null }"
        @pointerdown="down($event)"
        @pointermove="move"
        @lostpointercapture="active = undefined"
        @pointercancel="active = undefined"
      >
        <span class="skyline" aria-hidden="true"
          ><Moon /><Sunrise /><Sun /><Sunset /><MoonStar
        /></span>
        <span
          v-for="(style, i) in intervals"
          :key="i"
          :style="style"
          class="period"
        />
        <UiButton
          v-for="(n, i) in positions"
          :key="i"
          class="pin-hour"
          :class="{
            lift: Math.abs((positions[0] || 0) - (positions[1] || 0)) < 120,
          }"
          role="slider"
          :aria-label="
            '拖动调节' + (props.labels?.[i] || (i ? '结束时间' : '开始时间'))
          "
          :aria-valuemin="0"
          :aria-valuemax="1439"
          :aria-valuenow="n ?? 0"
          :aria-valuetext="String((i ? end : start) || '未设置')"
          :style="{ left: (n || 0) / 14.4 + '%' }"
          @pointerdown.stop="down($event, i)"
          @keydown="keyboard($event, i)"
          ><span class="grip"><GripVertical /></span
          ><span
            v-if="active === i"
            class="reading"
            aria-hidden="true"
            :class="{ west: (n ?? 0) < 150, east: (n ?? 0) > 1290 }"
            >{{ i ? end : start }}</span
          ></UiButton
        >
      </div>
      <div class="hours">
        <span v-for="n in [0, 6, 12, 18, 24]" :key="n">{{
          String(n).padStart(2, "0") + ":00"
        }}</span>
      </div>
    </div>
  </div>
</template>
<style scoped>
.day-band {
  --period: var(--lilac);
  --band-ink: #65498e;
  padding: 8px 14px;
  background: var(--subtle);
  border-radius: 16px;
  display: grid;
  gap: 13px;
  user-select: none;
  container: band / inline-size;
}
.day-band.allow {
  --period: var(--ok);
  --band-ink: #1d7960;
}
.day-band .row {
  font-size: 13px;
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  font-weight: 600;
}
.day-band .row span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--period);
}
.day-band .row svg {
  width: 15px;
  height: 15px;
}
.ruler {
  padding: 3px 8px 0;
}
.track-24 {
  height: 30px;
  position: relative;
  background: linear-gradient(
    90deg,
    #645487,
    #8e80bd 16%,
    #ffc793 30%,
    #ffe6a7 44%,
    #ffdf9b 62%,
    #ffb486 74%,
    #9686c2 85%,
    #685590
  );
  border-radius: 999px;
  touch-action: pan-y;
  cursor: pointer;
  isolation: isolate;
}
:root.dark .track-24 {
  filter: brightness(0.94);
}
.skyline {
  display: flex;
  position: absolute;
  inset: 0;
  align-items: center;
  justify-content: space-between;
  padding: 0 14px;
  pointer-events: none;
  z-index: 1;
}
.skyline svg {
  height: 16px;
  width: 16px;
  color: #553422;
  opacity: 0.8;
}
.skyline svg:nth-child(1),
.skyline svg:nth-child(5) {
  color: white;
}
.track-24::after {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
  background: repeating-linear-gradient(
    90deg,
    transparent 0 calc(100% / 24 - 1px),
    #fff6 calc(100% / 24 - 1px) calc(100% / 24)
  );
  mask-image: linear-gradient(transparent 68%, #000 98%);
}
.period {
  position: absolute;
  height: 100%;
  background:
    repeating-linear-gradient(-50deg, #ffffff29 0 4px, transparent 4px 9px),
    color-mix(in srgb, var(--band-ink) 60%, transparent);
  border-radius: inherit;
  pointer-events: none;
}
.period:not(:only-of-type):has(+ .period) {
  border-top-right-radius: 0;
  border-bottom-right-radius: 0;
}
.period + .period {
  border-top-left-radius: 0;
  border-bottom-left-radius: 0;
}
.pin-hour {
  position: absolute;
  top: 50%;
  transform: translate(-50%, -50%);
  display: grid;
  place-items: center;
  height: 43px;
  width: 34px;
  cursor: grab;
  z-index: 2;
  touch-action: none;
  border-radius: 999px;
}
.pin-hour:focus,
.pin-hour:hover,
.pin-hour:active {
  z-index: 3;
}
.grip {
  display: grid;
  place-items: center;
  width: 20px;
  height: 39px;
  background: var(--surface);
  color: var(--period);
  border: 2px solid var(--period);
  border-radius: 999px;
  box-shadow: 0 2px 6px #32123329;
  transition: scale 0.22s var(--ease-spring);
}
.grip svg {
  height: 16px;
  width: 14px;
}
.pin-hour:hover .grip,
.pin-hour:focus-visible .grip {
  scale: 1.07;
}
.pin-hour.lift {
  top: calc(50% - 9px);
  height: 22px;
}
.pin-hour.lift:last-child {
  top: calc(50% + 9px);
}
.pin-hour.lift .grip {
  height: 20px;
}
.reading {
  position: absolute;
  top: -22px;
  padding: 3px 9px;
  line-height: 1.3;
  font-size: 12px;
  font-weight: 650;
  background: var(--surface);
  color: var(--period);
  border: 1px solid var(--line);
  box-shadow: var(--ui-pop);
  border-radius: 11px;
}
.reading.west {
  left: 3px;
}
.reading.east {
  right: 3px;
}
.dragging .pin-hour {
  cursor: grabbing;
}
.hours {
  display: flex;
  justify-content: space-between;
  color: var(--muted);
  font-size: 12px;
  margin-top: 10px;
}
@container band (max-width:360px) {
  .track-24 {
    height: 27px;
  }
  .hours {
    font-size: 11.5px;
  }
  .skyline {
    padding: 0 9px;
  }
  .skyline svg {
    width: 14px;
  }
  .grip {
    height: 33px;
  }
}
</style>
