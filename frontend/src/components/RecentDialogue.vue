<script setup lang="ts">
import { computed } from "vue";
import { MessagesSquare } from "@lucide/vue";
import type { Row } from "../state";
import { hasPin, resetPins } from "../usePolicyScope";
import ContactRule from "./ContactRule.vue";
import ResetButton from "./ResetButton.vue";
import RangeField from "../ui/RangeField.vue";
const props = defineProps<{
  form: Row;
  base: Row;
  parent: string;
  pins?: string[];
  group?: boolean;
  contact?: boolean;
}>();
const rules = computed(() => props.form.rules);
const limited = computed(
  () =>
    props.contact &&
    (props.base.use_recent_dialogue === false ||
      props.base.recent_dialogue_limit < rules.value.recent_dialogue_limit),
);
function changed(key: string) {
  return (
    props.form.pinned?.includes(key) ||
    hasPin(props.pins, props.form, "rules." + key) ||
    rules.value[key] !== props.base[key]
  );
}
function reset(key: string) {
  resetPins(props.pins, props.form, "rules." + key);
  if (props.form.pinned)
    props.form.pinned = props.form.pinned.filter((k: string) => k !== key);
  rules.value[key] = props.base[key];
}
</script>
<template>
  <section id="recent-dialogue" tabindex="-1" class="recent-dialogue">
    <ContactRule
      :icon="MessagesSquare"
      tone="sky"
      :title="group ? '参考近期公开讨论' : '参考近期会话'"
      :description="
        group
          ? '在本群主动发言时，从公开讨论中寻找可延续的话题。'
          : '主动联系时，从同一会话中寻找适合接着聊的话题。'
      "
      :hint="
        rules.use_recent_dialogue && limited && !base.use_recent_dialogue
          ? '上层设置已关闭，当前会话暂不参考。'
          : ''
      "
      :parent="parent"
      :own="changed('use_recent_dialogue')"
      v-model="rules.use_recent_dialogue"
      @reset="reset('use_recent_dialogue')"
    />
    <div class="limit">
      <div class="row between wrap">
        <h4>最多参考消息</h4>
        <div class="row">
          <small>{{ parent }} · {{ base.recent_dialogue_limit }} 条</small>
          <ResetButton
            label="最多参考消息"
            v-if="changed('recent_dialogue_limit')"
            @reset="reset('recent_dialogue_limit')"
          />
        </div>
      </div>
      <RangeField
        :min="2"
        :max="12"
        v-model="rules.recent_dialogue_limit"
        label="最多参考消息"
        unit="条"
        required
        :steps="[2, 4, 8, 12]"
      />
      <small v-if="!rules.use_recent_dialogue" class="muted"
        >开启后按这个条数参考。</small
      >
      <small v-else-if="limited && base.use_recent_dialogue" class="warm-text"
        >按上层设置，实际最多参考 {{ base.recent_dialogue_limit }} 条。</small
      >
    </div>
  </section>
</template>
<style scoped>
.recent-dialogue {
  container-type: inline-size;
  min-width: 0;
}
.limit {
  display: grid;
  gap: 8px;
  padding: 14px 18px;
  background: var(--subtle);
  border-radius: 16px;
}
.limit h4 {
  font-size: 14px;
  margin: 0;
  font-weight: 600;
}
.limit small {
  font-size: 13px;
  color: var(--muted);
}
</style>
