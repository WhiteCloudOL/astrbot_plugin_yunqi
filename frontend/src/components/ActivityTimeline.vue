<script setup lang="ts">
import { Check, Lock, GripVertical, ChevronRight } from "@lucide/vue";
import { state, time, day, type Row } from "../state";
import { status } from "../labels";
defineProps<{
  items: Row[];
  compact?: boolean;
  movable?: (row: Row) => boolean;
}>();
defineEmits<{
  select: [item: Row];
  drag: [event: DragEvent, item: Row];
  end: [];
}>();
const present = (r: Row) =>
  r.start <= state.clock &&
  r.end > state.clock &&
  !["cancelled", "blocked", "finished"].includes(r.status);
const done = (r: Row) =>
  r.status === "finished" || (r.fixed && r.end <= state.clock);
</script>
<template>
  <div class="timeline" :class="{ calendar: !!movable, compact: !!compact }">
    <UiButton
      v-for="r in items"
      :key="r.id"
      :class="['time-item', { present: present(r), finished: done(r) }]"
      :title="
        compact
          ? [r.title, r.facts || r.topic, r.location]
              .filter(Boolean)
              .join(' · ')
          : undefined
      "
      :draggable="movable?.(r) || false"
      @dragstart="$emit('drag', $event, r)"
      @dragend="$emit('end')"
      @click="$emit('select', r)"
    >
      <span class="duration-label"
        ><time>{{ time(r.start) }}</time
        ><small v-if="movable"
          >{{ time(r.end) }}{{ day(r.start) !== day(r.end) ? "+1" : "" }}</small
        ></span
      >
      <span class="track"><Check v-if="done(r)" /></span>
      <div>
        <h3>{{ r.title }}</h3>
        <p v-if="!compact && r.facts && r.status === 'finished'">
          {{ r.facts }}
        </p>
        <p v-else-if="!compact && (r.topic || r.location)">
          {{ [r.topic, r.location].filter(Boolean).join(" · ") }}
        </p>
      </div>
      <ChevronRight
        v-if="compact && !present(r) && (done(r) || r.status === 'planned')"
        class="end-icon"
        aria-hidden="true"
      />
      <small v-else class="row" :class="{ 'warm-text': r.status === 'blocked' }"
        >{{ present(r) ? "进行中" : done(r) ? "已完成" : status[r.status] }}
        <Lock v-if="r.locked && movable" aria-label="已锁定" /><GripVertical
          v-else-if="movable?.(r)"
          aria-label="可拖至其他日期"
      /></small>
    </UiButton>
  </div>
</template>
<style scoped>
.duration-label {
  display: grid;
  gap: 2px;
}
.calendar {
  margin-block: 0;
}
.time-item[draggable="true"] {
  cursor: grab;
}
.time-item[draggable="true"]:active {
  cursor: grabbing;
}
.time-item small svg {
  width: 14px;
  height: 14px;
}
.time-item small {
  gap: 4px;
}
@media (max-width: 520px) {
  .time-item small svg {
    display: none;
  }
}

.timeline.compact {
  margin: 12px -10px 0;
  justify-content: flex-start;
  flex: 1;
}
.timeline.compact .time-item {
  display: grid;
  flex: 1;
  min-height: 51px;
  grid-template-columns: 45px 20px minmax(0, 1fr) auto;
  padding: 8px 11px;
  gap: 11px;
}
.timeline.compact .time-item::before,
.timeline.compact .time-item::after {
  left: 76px;
  width: 1.5px;
}
.timeline.compact .time-item h3 {
  font-size: 15px;
  font-weight: 630;
  line-height: 1.44;
}
.timeline.compact .time-item time {
  font-size: 14px;
  font-weight: 500;
}
.timeline.compact .finished :is(h3, time) {
  color: var(--muted);
}
.timeline.compact .finished .track {
  height: 17px;
  width: 17px;
}
.timeline .time-item .end-icon {
  width: 15px;
  height: 15px;
  color: var(--muted);
  stroke-width: 1.75;
}
.timeline.compact .present h3 {
  color: var(--brand);
}
.timeline.compact .present small {
  padding: 4px 9px;
  background: var(--surface);
  font-size: 12px;
  border-radius: 999px;
  white-space: nowrap;
}
@media (max-width: 490px) {
  .timeline.compact .time-item {
    padding-inline: 9px;
    gap: 6px;
    grid-template-columns: 39px 18px minmax(0, 1fr) auto;
  }
  .timeline.compact .time-item::before,
  .timeline.compact .time-item::after {
    left: 62px;
  }
  .timeline.compact .time-item time {
    font-size: 12px;
  }
  .timeline.compact .time-item h3 {
    font-size: 14px;
  }
}
</style>
