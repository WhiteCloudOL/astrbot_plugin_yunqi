<script setup lang="ts">
import {
  Lock,
  Unlock,
  PencilLine,
  Check,
  Plus,
  Tag,
  CalendarDays,
  BookHeart,
} from "@lucide/vue";
import { computed, ref } from "vue";
import type { Row } from "../state";
import { when } from "../state";
import Tags from "./Tags.vue";
import HelpTip from "./HelpTip.vue";

const props = withDefaults(
  defineProps<{
    profile: Row;
    field: string;
    title: string;
    kind?: "input" | "textarea" | "tags" | "phrases";
    compact?: boolean;
    lockable?: boolean;
    hint?: string;
    placeholder?: string;
  }>(),
  { kind: "textarea", lockable: true },
);
const locked = computed(() =>
  props.profile.locked_fields.includes(props.field),
);
const editing = ref(false);
const phrases = computed(() =>
  props.kind === "phrases"
    ? String(props.profile[props.field] || "")
        .split(/[，、,\n]/)
        .map((p) => p.trim())
        .filter(Boolean)
    : [],
);
const inline = computed(
  () => props.compact && ["tags", "phrases"].includes(props.kind),
);
function toggleLock() {
  props.profile.locked_fields = locked.value
    ? props.profile.locked_fields.filter((key: string) => key !== props.field)
    : [...props.profile.locked_fields, props.field];
}
</script>

<template>
  <div
    class="field profile-field"
    :class="{ compact, inline, activity: field === 'group_activities' }"
  >
    <div class="row between profile-field-title">
      <span class="row tight"
        ><component
          v-if="inline"
          :is="
            kind === 'phrases'
              ? BookHeart
              : field === 'group_activities'
                ? CalendarDays
                : Tag
          "
          aria-hidden="true" />{{ title }}
        <HelpTip v-if="hint" :label="title + '说明'" :text="hint"
      /></span>
      <span class="row tight flags">
        <small
          v-if="!inline && profile.model_updated?.[field]"
          class="learned"
          :title="when(profile.model_updated[field])"
          >模型整理</small
        >
        <UiButton
          v-if="lockable"
          type="button"
          class="icon lock-field"
          :class="{ locked }"
          :aria-pressed="locked"
          :aria-label="(locked ? '解锁' : '锁定') + title"
          :title="
            (profile.model_updated?.[field]
              ? '模型整理于' + when(profile.model_updated[field]) + ' · '
              : '') + (locked ? '已锁定模型更新' : '锁定模型更新')
          "
          @click="toggleLock"
        >
          <Lock v-if="locked" /><Unlock v-else />
        </UiButton>
      </span>
    </div>
    <div v-if="kind === 'phrases'" class="phrases">
      <template v-if="editing">
        <UiTextarea
          v-model.trim="profile[field]"
          maxlength="600"
          rows="2"
          :aria-label="title"
          placeholder="用顿号分开群里的小习惯和默契"
        />
        <UiButton type="button" class="link done" @click="editing = false"
          ><Check />完成编辑</UiButton
        >
      </template>
      <template v-else>
        <span class="phrase" v-for="(phrase, index) of phrases" :key="index">{{
          phrase
        }}</span>
        <UiButton type="button" class="edit-phrases" @click="editing = true">
          <PencilLine v-if="phrases.length" /><Plus v-else />{{
            phrases.length ? "编辑" : "添加群文化"
          }}
        </UiButton>
      </template>
    </div>
    <Tags
      v-else-if="kind === 'tags'"
      v-model="profile[field]"
      :label="title"
      :placeholder="placeholder || (inline ? '添加' + title : '输入后回车')"
    />
    <UiInput
      v-else-if="kind === 'input'"
      v-model.trim="profile[field]"
      maxlength="120"
      :aria-label="title"
      :placeholder="placeholder"
    />
    <UiTextarea
      v-else
      v-model.trim="profile[field]"
      maxlength="600"
      :rows="compact ? 1 : 2"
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

.compact:not(.inline) textarea {
  field-sizing: content;
  min-height: 44px;
  max-height: 150px;
  resize: vertical;
}
.profile-field.inline {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr) 30px;
  grid-template-rows: max-content;
  align-items: center;
  gap: 10px;
  --tag-ink: var(--lilac);
  --tag-bg: var(--lilac-bg);
}
.profile-field.activity {
  --tag-ink: var(--ok);
  --tag-bg: var(--mint);
}
.profile-field.inline > .profile-field-title {
  display: contents;
}
.inline > .profile-field-title > span:first-child {
  min-width: 78px;
  gap: 7px;
  font-size: 14px;
  font-weight: 600;
}
.inline > .profile-field-title > span:first-child > svg {
  width: 17px;
  height: 17px;
  color: var(--brand);
}
.inline .flags {
  grid-column: 3;
  grid-row: 1;
  justify-self: end;
}
.inline .phrases,
.inline :deep(.tag-input) {
  grid-column: 2;
  grid-row: 1;
}
.inline .phrases {
  display: flex;
  gap: 7px;
  align-items: center;
  flex-wrap: wrap;
  min-width: 0;
}
.inline .phrases textarea {
  width: 100%;
}
.phrase,
.edit-phrases {
  font-size: 13px;
  border-radius: 999px;
  padding: 6px 11px;
  line-height: 1.5;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.phrase {
  background: var(--tag-bg);
  color: var(--tag-ink);
  font-weight: 550;
}
.edit-phrases {
  background: var(--surface);
  color: var(--muted);
  border: 1px dashed var(--line);
  gap: 5px;
}
.edit-phrases:hover {
  color: var(--brand);
  border-color: var(--berry);
}
.done {
  font-size: 13px;
}
.edit-phrases svg,
.done svg {
  width: 15px;
  height: 15px;
}
@container (max-width:450px) {
  .profile-field.inline {
    grid-template-columns: minmax(0, 1fr) 30px;
    gap: 7px;
  }
  .inline .phrases,
  .inline :deep(.tag-input) {
    grid-column: 1/-1;
    grid-row: 2;
  }
  .inline .flags {
    grid-column: 2;
  }
}
.profile-field.compact:not(.inline) {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  align-items: start;
  gap: 6px;
}
.profile-field.compact:not(.inline) textarea {
  margin-top: 0;
}
.inline :deep(.tag-input) {
  padding: 0;
  border: 0;
  background: transparent;
  box-shadow: none;
  min-height: 34px;
}
.inline :deep(.tag-chip) {
  min-height: 32px;
}
.inline :deep(.tag-input > input.ui-input.ui-input) {
  flex: 0 1 114px;
  min-width: 90px;
  min-height: 34px;
  padding-inline: 12px;
  border: 1px dashed var(--line);
  border-radius: 999px;
  color: var(--ink);
  font-size: 13px;
}
.inline :deep(.tag-input > input.ui-input.ui-input:focus) {
  flex-grow: 1;
  border: 1px solid var(--berry);
  border-radius: 13px;
  min-height: 36px;
  padding: 6px 10px;
}
</style>
