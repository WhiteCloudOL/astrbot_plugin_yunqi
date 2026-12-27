<script setup lang="ts">
import { computed } from "vue";
import {
  Pause,
  Play,
  MoonStar,
  CirclePause,
  Timer,
  MessagesSquare,
  Layers3,
} from "@lucide/vue";
import { state, action, api, when, FOREVER, sync, current } from "../state";
import { usePolicyScope } from "../usePolicyScope";
import Sheet from "./Sheet.vue";
import SettingScope from "./SettingScope.vue";
import Feedback from "./Feedback.vue";

const {
  level,
  endpoint,
  contact,
  global,
  pending,
  target,
  selected,
  data,
  loading,
  error,
  reload,
  label,
  empty,
} = usePolicyScope({ start: "global", ignoreRoute: true });
const held = current.value?.pause_target;
if (
  (state.host.global_pause || 0) <= state.clock &&
  (current.value?.latest_pause || 0) > state.clock
) {
  if (held?.contact) {
    level.value = "contact";
    contact.value = held.contact;
  } else if (held?.endpoint) {
    level.value = "adapter";
    endpoint.value = held.endpoint;
  }
}
const active = computed(() => data.value?.pause > state.clock);
const options = [
  { value: 3600, title: "一小时", icon: Timer },
  { value: 86400, title: "一天", icon: MoonStar },
  { value: 0, title: "直到手动恢复", icon: CirclePause },
];
function describe(t: number) {
  return t >= FOREVER ? "，需手动恢复" : "至 " + when(t);
}
async function pause(to: number) {
  const before = data.value;
  if (!selected.value || !before?.revision || state.busy) return;
  await action(
    async () => {
      if (global.value)
        await api("global_save", {
          revision: before.global_revision,
          pause: to,
        });
      else
        await api("platform_policy_save", {
          ...target.value,
          revision: before.revision,
          pause: to,
        });
      state.pause = false;
      await sync();
      state.version++;
    },
    (to ? "已暂停" : "已解除") + label.value + (to ? "主动消息" : "暂停"),
  );
}
</script>
<template>
  <Sheet title="暂停主动消息" center @close="state.pause = false">
    <div class="stack pause-content">
      <SettingScope
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        :disabled="!!state.busy"
        @loading="pending = $event"
      />
      <div v-if="!selected" class="scope-prompt" role="status">
        <span class="mini-icon"
          ><MessagesSquare v-if="level === 'contact'" /><Layers3 v-else
        /></span>
        {{ empty }}
      </div>
      <Feedback
        v-else-if="!data?.config"
        :loading="loading"
        :error="error"
        @retry="reload()"
      />
      <template v-else>
        <div class="scope-state">
          <span class="mini-icon"><Pause v-if="active" /><Play v-else /></span>
          <div>
            <b v-if="active">{{ label }}已暂停{{ describe(data.pause) }}</b>
            <b v-else>{{
              global
                ? "所有平台"
                : level === "adapter"
                  ? endpoint
                  : "仅所选会话"
            }}</b>
            <p v-if="level === 'contact'">其他会话与空间动态保持原状。</p>
            <p v-else>同时暂停该范围内的空间动态与互动。</p>
          </div>
        </div>
        <p v-if="data.parent_pause > state.clock" class="callout warn">
          上级已暂停{{ describe(data.parent_pause) }}。{{
            active ? "解除本级后仍会沿用。" : "以较晚的恢复时间为准。"
          }}
        </p>
        <UiButton
          v-if="active"
          class="primary"
          :disabled="!!state.busy"
          @click="pause(0)"
          ><Play />解除这项暂停</UiButton
        >
        <div v-else class="durations">
          <UiButton
            v-for="item in options"
            :key="item.value"
            class="secondary"
            :disabled="!!state.busy"
            @click="pause(item.value ? state.clock + item.value : FOREVER)"
            ><component :is="item.icon" />{{ item.title }}</UiButton
          >
        </div>
        <p class="muted">
          暂停期间到期的消息不补发。<template
            v-if="state.memory === 'connected'"
            >云笺单次跟进需重新申请。</template
          >
        </p>
      </template>
    </div>
  </Sheet>
</template>
<style scoped>
:global(.sheet.center .sheet-body:has(> .pause-content)) {
  height: 25rem;
}
.pause-content {
  flex: 1 0 auto;
  gap: 10px;
}
.pause-content > .setting-scope {
  flex: none;
}
.pause-content :deep(.target) {
  flex-basis: 100%;
  max-width: none;
}
.pause-content > .empty,
.scope-prompt {
  display: grid;
  justify-items: center;
  align-content: center;
  text-align: center;
  flex: auto;
  color: var(--muted);
  gap: 12px;
}
.pause-content > .warn,
.pause-content > .muted {
  font-size: 13px;
  line-height: 1.5;
  text-wrap: balance;
}
.pause-content > .warn {
  padding: 7px 12px;
}
.pause-content > .primary,
.durations {
  margin-top: auto;
}
.scope-state {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--subtle);
  border-radius: 16px;
  padding: 12px;
  margin-top: auto;
}
.scope-state div {
  min-width: 0;
  overflow-wrap: anywhere;
}
p {
  color: var(--muted);
  font-size: 14px;
  line-height: 1.65;
}
.durations {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr)) minmax(146px, 1.3fr);
  gap: 10px;
}
@media (max-width: 520px) {
  :global(.sheet.center .sheet-body:has(> .pause-content)) {
    height: 27rem;
  }
  .durations {
    grid-template-columns: 1fr 0.9fr 1.5fr;
    gap: 7px;
  }
  .durations button {
    padding-inline: 4px;
    gap: 4px;
    font-size: 13px;
  }
  .durations svg {
    width: 16px;
  }
}
@media (max-width: 360px) {
  :global(.sheet.center .sheet-body:has(> .pause-content)) {
    height: 29rem;
  }
  .durations svg {
    display: none;
  }
}
</style>
