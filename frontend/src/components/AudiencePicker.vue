<script setup lang="ts">
import { computed } from "vue";
import type { Row } from "../state";
import Picker from "./Picker.vue";
import AudienceLabel from "./AudienceLabel.vue";
const props = defineProps<{
  kind?: string;
  adapter?: string;
  op?: "mapping_people";
  field?: string;
  group?: string;
  placeholder?: string;
  caption?: string;
  filter?: (r: Row) => boolean;
  nullable?: boolean;
  disabled?: boolean;
}>();
const emit = defineEmits<{ change: [contact: Row] }>();
const value = defineModel<string>({ default: "" });
const title = computed(
  () =>
    props.placeholder ||
    (
      {
        private: "选择私聊",
        member: "选择群成员",
        group: "选择群聊",
        target: "选择私聊或群聊",
      } as Row
    )[props.kind || ""] ||
    "选择对象",
);
</script>
<template>
  <Picker
    v-model="value"
    v-bind="props"
    :op="op || 'people'"
    :placeholder="title"
    @change="emit('change', $event)"
  >
    <template #option="{ item }"
      ><AudienceLabel :person="item" :source="op === 'mapping_people'"
    /></template>
  </Picker>
</template>
