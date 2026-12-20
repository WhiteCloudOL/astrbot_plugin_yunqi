<script setup lang="ts">
import { Lock, Unlock } from "@lucide/vue";
import { computed } from "vue";
import type { Row } from "../state";
import { when } from "../state";
import Tags from "./Tags.vue";
import HelpTip from "./HelpTip.vue";

const props = withDefaults(
  defineProps<{
    profile: Row;
    field: string;
    title: string;
    kind?: "input" | "textarea" | "tags";
    lockable?: boolean;
    hint?: string;
    placeholder?: string;
  }>(),
  { kind: "textarea", lockable: true },
);
const locked = computed(() =>
  props.profile.locked_fields.includes(props.field),
);
function toggleLock() {
  props.profile.locked_fields = locked.value
    ? props.profile.locked_fields.filter((key: string) => key !== props.field)
    : [...props.profile.locked_fields, props.field];
}
</script>

<template>
  <div class="field profile-field">
    <div class="row between">
      <span class="row tight"
        >{{ title }} <HelpTip v-if="hint" :label="title + '说明'" :text="hint"
      /></span>
      <span class="row tight">
        <small
          v-if="profile.model_updated?.[field]"
          class="learned"
          :title="when(profile.model_updated[field])"
          >模型整理</small
        >
        <button
          v-if="lockable"
          type="button"
          class="icon lock-field"
          :class="{ locked }"
          :aria-pressed="locked"
          :aria-label="(locked ? '解锁' : '锁定') + title"
          :title="locked ? '已锁定模型更新' : '锁定模型更新'"
          @click="toggleLock"
        >
          <Lock v-if="locked" /><Unlock v-else />
        </button>
      </span>
    </div>
    <Tags
      v-if="kind === 'tags'"
      v-model="profile[field]"
      :label="title"
      :placeholder="placeholder || '输入后回车'"
    />
    <input
      v-else-if="kind === 'input'"
      v-model.trim="profile[field]"
      maxlength="120"
      :aria-label="title"
      :placeholder="placeholder"
    />
    <textarea
      v-else
      v-model.trim="profile[field]"
      maxlength="600"
      rows="2"
      :aria-label="title"
      :placeholder="placeholder"
    />
  </div>
</template>

<style scoped>
.profile-field {
  min-width: 0;
}
.profile-field > .row {
  min-height: 29px;
}
.lock-field {
  width: 29px;
  height: 29px;
  min-height: 29px;
  color: var(--muted);
}
.lock-field svg {
  width: 15px;
  height: 15px;
}
.lock-field.locked {
  color: var(--accent);
  background: var(--soft);
}
.learned {
  color: var(--muted);
  font-size: 0.72rem;
}
.profile-field textarea {
  min-height: 70px;
  resize: vertical;
}
</style>
