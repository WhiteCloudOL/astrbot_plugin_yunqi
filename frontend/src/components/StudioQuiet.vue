<script setup lang="ts">
import { computed, ref } from "vue";
import { Moon, ArrowUpRight } from "@lucide/vue";
import { go, zone, zoneName } from "../state";
import type { useInteractionDraft } from "./useInteractionDraft";
import DayBand from "../ui/DayBand.vue";
import SourcePill from "../ui/SourcePill.vue";
import Toggle from "./Toggle.vue";
import ResetButton from "./ResetButton.vue";
const props = defineProps<{
  policy: ReturnType<typeof useInteractionDraft>;
  level: string;
  contact: string;
  endpoint: string;
}>();
const rules = computed(() => props.policy.rules);
const labels: [string, string] = ["勿扰开始", "勿扰结束"];
const span = ["quiet_start", "quiet_end"] as const;
const remembered = ref<[string, string]>();
const enabled = computed({
  get: () =>
    !rules.value.quiet_start ||
    !rules.value.quiet_end ||
    rules.value.quiet_start !== rules.value.quiet_end,
  set: (on: boolean) => {
    const policy = props.policy;
    if (!on) {
      const { quiet_start: start, quiet_end: end } = rules.value;
      if (start && end) remembered.value = [start, end];
      if (!start) policy.setHour("quiet_start", "00:00");
      policy.setHour("quiet_end", start || "00:00");
      return;
    }
    const { quiet_start: a, quiet_end: b } = policy.base;
    const [start, end] =
      remembered.value || (a !== b ? [a, b] : ["22:30", "08:30"]);
    policy.setHour("quiet_start", start);
    policy.setHour("quiet_end", end);
  },
});
const parent = computed(() =>
  props.policy.global ? "默认" : props.policy.individual ? "平台" : "全局",
);
const tz = computed(() => props.policy.source?.rules.zone || zone.value);
</script>
<template>
  <section id="quiet" tabindex="-1" class="card quiet-editor">
    <header class="row wrap between">
      <h2 class="row">
        <span class="mini-icon"><Moon /></span>勿扰时段
      </h2>
      <div class="row tight">
        <SourcePill :own="span.some(policy.own)" :parent="parent" />
        <Toggle v-model="enabled" label="开启主动消息勿扰时段" />
      </div>
    </header>
    <p class="fine">
      按{{ zoneName(tz) }}暂停主动联系{{
        policy.individual ? "，同时遵守上级的联系时段" : ""
      }}。
      <UiButton
        v-if="policy.individual || policy.source"
        class="jump"
        @click="
          policy.individual
            ? go('people', { id: contact, tab: 'policy', focus: 'quiet' })
            : go('policy', {
                level,
                ...(level === 'adapter' ? { endpoint } : {}),
                focus: 'quiet',
              })
        "
        >完整联系策略<ArrowUpRight
      /></UiButton>
    </p>
    <div class="window" :class="{ open: enabled }" :inert="!enabled">
      <div class="inside">
        <DayBand
          :labels="labels"
          :start="rules.quiet_start"
          :end="rules.quiet_end"
          @update:start="policy.setHour('quiet_start', String($event))"
          @update:end="policy.setHour('quiet_end', String($event))"
        />
        <div class="hour-controls">
          <div class="hour-input" v-for="(key, i) in span" :key="key">
            <label
              >{{ labels[i] }}
              <UiDate
                type="time"
                :model-value="rules[key]"
                required
                :aria-label="labels[i]"
                @update:model-value="policy.setHour(key, $event)"
              />
            </label>
            <div class="row tight">
              <SourcePill :own="policy.own(key)" :parent="parent" />
              <ResetButton
                :label="labels[i]"
                :disabled="!policy.own(key)"
                :title="labels[i] + ' · 恢复' + parent + '时段'"
                @reset="policy.restoreHour(key)"
              />
            </div>
          </div>
          <small>拖动两端，每格 15 分钟</small>
        </div>
      </div>
    </div>
    <div v-if="!enabled" class="disabled-note">
      <span>当前未设置勿扰时段</span>
      <UiButton
        v-if="span.some(policy.own)"
        class="link"
        @click="span.forEach(policy.restoreHour)"
        >恢复{{ parent }}时段</UiButton
      >
    </div>
  </section>
</template>
<style scoped>
.quiet-editor {
  display: grid;
  min-width: 0;
  container: quiet / inline-size;
}
h2 {
  font-size: 18px;
  gap: 9px;
}
.mini-icon {
  width: 34px;
  height: 34px;
  border-radius: 12px;
  background: var(--lilac-bg);
  color: var(--lilac);
}
.mini-icon svg {
  width: 19px;
}
p.fine {
  font-size: 13px;
  margin: 10px 0 0;
  color: var(--muted);
}
.jump {
  gap: 2px;
  display: inline-flex;
  vertical-align: middle;
  font-weight: 550;
  color: var(--brand);
  font-size: 13px;
  padding: 2px 6px;
  border-radius: 8px;
}
.jump:hover {
  background: var(--tint);
}
.jump svg {
  width: 14px;
  height: 14px;
}
.window {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.4s var(--ease-smooth);
}
.window.open {
  grid-template-rows: 1fr;
}
.inside {
  overflow: clip;
  overflow-clip-margin: 4px;
}
.inside :deep(.day-band) {
  padding: 10px 6px 16px;
  background: transparent;
}
.inside :deep(.day-band .row) {
  justify-content: flex-end;
}
.inside :deep(.day-band .row small) {
  display: none;
}
.disabled-note,
.hour-controls,
.hour-input,
label {
  display: flex;
  align-items: center;
  gap: 10px;
}
.disabled-note {
  justify-content: space-between;
  background: var(--subtle);
  padding: 12px 15px;
  margin-top: 15px;
  font-size: 14px;
  border-radius: 13px;
}
label {
  font-weight: 570;
  font-size: 14px;
}
label :deep(.ui-date) {
  width: 112px;
}
.hour-input .row {
  gap: 2px;
}
.hour-controls {
  gap: 15px;
  flex-wrap: wrap;
}
.hour-controls small {
  margin-left: auto;
  color: var(--muted);
  font-size: 12px;
}
@container quiet (min-width:708px) {
  .inside :deep(.day-band) {
    margin-top: -28px;
    padding-top: 0;
  }
  .inside {
    padding-top: 2px;
  }
  .window.open .inside {
    overflow: visible;
  }
  .jump {
    position: relative;
    z-index: 1;
  }
}
@container quiet (max-width:664px) {
  .hour-controls {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .hour-input,
  label {
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
  }
  .hour-input {
    gap: 3px;
  }
  .hour-input label {
    width: 100%;
  }
  label :deep(.ui-date) {
    width: 100%;
  }
  .hour-controls small {
    margin-left: 0;
    grid-column: 1/-1;
  }
  .inside :deep(.day-band .row) {
    justify-content: space-between;
  }
  .inside :deep(.day-band .row small) {
    display: block;
  }
}
@container quiet (max-width:418px) {
  h2 {
    font-size: 16px;
    gap: 6px;
  }
  .mini-icon {
    width: 30px;
    height: 30px;
  }
  .quiet-editor header {
    gap: 6px;
  }
  .inside :deep(.day-band .row) {
    font-size: 12px;
  }
}
</style>
