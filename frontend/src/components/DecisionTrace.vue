<script setup lang="ts">
import { ref } from "vue";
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
import PlanContact from "./PlanContact.vue";
const contact = ref<Row | null>(null);
defineProps<{
  items: Row[];
  short?: boolean;
  embedded?: boolean;
  observation?: boolean;
}>();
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
  else if (x.contact_id) contact.value = x;
}
</script>
<template>
  <ul class="decision-list" :class="{ observations: observation }">
    <li v-for="x in items" :key="x.id">
      <component
        :is="embedded ? 'div' : 'button'"
        class="decision-entry"
        :class="{ inline: embedded }"
        :type="embedded ? undefined : 'button'"
        @click="!embedded && open(x)"
      >
        <span :class="['mini-icon', tint(x.reason)]"
          ><component :is="symbol(x)"
        /></span>
        <div class="grow decision-copy">
          <div v-if="observation" class="observation-title">
            <strong>{{ x.label || "群聊" }}</strong>
            <span :class="['decision-badge', tint(x.reason)]">
              {{ reasons[x.reason] || "已记录" }}
            </span>
          </div>
          <strong v-else>{{
            [x.label, labels[x.decision] || reasons[x.reason] || "已记录"]
              .filter(Boolean)
              .join(" · ")
          }}</strong>
          <p>{{ x.message }}</p>
          <small v-if="x.topic && !observation" class="clamp">{{
            x.topic
          }}</small>
        </div>
        <time>{{
          short && day(x.at) === day() ? time(x.at) : when(x.at)
        }}</time>
      </component>
      <div v-if="$slots.actions" class="decision-actions">
        <slot name="actions" :item="x" />
      </div>
    </li>
  </ul>
  <PlanContact
    v-if="contact"
    :contact="contact.contact_id"
    :label="contact.label"
    @close="contact = null"
  />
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
.decision-actions:empty {
  display: none;
}
.observations {
  container-type: inline-size;
  margin-top: 0;
}
.observations > li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 18px;
  padding: 12px 4px;
  min-width: 0;
}
.observations > li + li::before {
  left: 52px;
}
.observations .decision-entry {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding: 0;
  min-height: 46px;
}
.observation-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  column-gap: 8px;
  row-gap: 4px;
}
.observation-title strong {
  min-width: 0;
  overflow-wrap: anywhere;
  font-weight: 650;
}
.decision-badge {
  display: inline-flex;
  padding: 2px 8px;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.5;
  font-weight: 550;
}
.decision-badge.brand {
  color: var(--muted);
  background: var(--subtle);
}
.observations .decision-copy p {
  margin-top: 4px;
  line-height: 1.5;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.observations .decision-entry time {
  white-space: nowrap;
  padding-top: 0;
  color: var(--muted);
  font-size: 12px;
}
.observations .decision-actions {
  min-width: 0;
}
@container (max-width: 640px) {
  .observations > li {
    grid-template-columns: minmax(0, 1fr);
    gap: 9px;
    padding-block: 12px;
  }
  .observations .decision-actions {
    padding-left: 48px;
  }
}
@container (max-width: 360px) {
  .observations .decision-entry {
    grid-template-columns: 36px minmax(0, 1fr);
    column-gap: 10px;
    row-gap: 4px;
  }
  .observations .decision-entry time {
    grid-column: 2;
  }
  .observations .decision-actions {
    padding-left: 46px;
  }
}
</style>
