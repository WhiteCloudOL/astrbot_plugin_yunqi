<script setup lang="ts">
import { Check, Lock, GripVertical } from "@lucide/vue";
import { state, time, day, type Row } from "../state";
import { status } from "../labels";
defineProps<{ items: Row[]; movable?: (row: Row) => boolean }>();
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
  <div class="timeline" :class="{ calendar: !!movable }">
    <button
      v-for="r in items"
      :key="r.id"
      :class="['time-item', { present: present(r), finished: done(r) }]"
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
        <p v-if="r.facts && r.status === 'finished'">{{ r.facts }}</p>
        <p v-else-if="r.topic || r.location">
          {{ [r.topic, r.location].filter(Boolean).join(" · ") }}
        </p>
      </div>
      <small class="row" :class="{ 'warm-text': r.status === 'blocked' }"
        >{{ present(r) ? "进行中" : done(r) ? "已完成" : status[r.status] }}
        <Lock v-if="r.locked && movable" aria-label="已锁定" /><GripVertical
          v-else-if="movable?.(r)"
          aria-label="可拖至其他日期"
      /></small>
    </button>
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
</style>
