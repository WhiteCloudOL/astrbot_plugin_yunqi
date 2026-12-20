<script setup lang="ts">
import {
  Check,
  Clock,
  Moon,
  MessageCircleMore,
  Shield,
  CornerUpLeft,
  Sparkles,
} from "@lucide/vue";
import { go, time, when, day, type Row } from "../state";
import { tint, reasons } from "../labels";
defineProps<{ items: Row[]; short?: boolean; embedded?: boolean }>();
const labels: Record<string, string> = {
  consider: "正在考虑",
  wait: "等待时机",
  offer: "值得分享",
  next_chat: "留到下次聊天",
  drop: "这次不打扰",
};
function symbol(x: Row) {
  if (x.decision) return Sparkles;
  if (!x.job_id && x.contact_id) return MessageCircleMore;
  if (["quiet", "window", "rest", "busy"].includes(x.reason)) return Moon;
  if (x.reason === "chat_takeover") return CornerUpLeft;
  return tint(x.reason) === "good"
    ? Check
    : tint(x.reason) === "danger"
      ? Shield
      : Clock;
}
function open(x: Row) {
  if (x.job_id) go("outreach", { id: x.job_id });
  else if (x.decision)
    go("calendar", { id: x.id, date: day(x.event_start || x.at) });
  else if (x.contact_id) go("people", { id: x.contact_id });
}
</script>
<template>
  <ul class="decision-list">
    <li v-for="x in items" :key="x.id">
      <component
        :is="embedded ? 'div' : 'button'"
        :class="{ inline: embedded }"
        @click="!embedded && open(x)"
      >
        <span :class="['mini-icon', tint(x.reason)]"
          ><component :is="symbol(x)"
        /></span>
        <div class="grow">
          <strong>{{
            [x.label, labels[x.decision] || reasons[x.reason] || "已记录"]
              .filter(Boolean)
              .join(" · ")
          }}</strong>
          <p>{{ x.message }}</p>
          <small v-if="x.topic" class="clamp">{{ x.topic }}</small>
        </div>
        <time>{{
          short && day(x.at) === day() ? time(x.at) : when(x.at)
        }}</time>
      </component>
      <slot name="actions" :item="x" />
    </li>
  </ul>
</template>
<style scoped>
.inline {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 0;
}
.inline strong {
  font-size: 0.92rem;
}
.inline p {
  font-size: 0.85rem;
}
.inline time {
  font-size: 0.82rem;
  white-space: nowrap;
}
</style>
