<script setup lang="ts">
import { current, type Row } from "../state";
import { useDirectory } from "../directory";
import { places } from "../labels";
import Avatar from "./Avatar.vue";
const props = defineProps<{
  person: Row;
  source?: boolean;
  grouped?: boolean;
}>();
const entry = useDirectory(() => props.person, {
  source: () => !!props.source,
});
const { info } = entry;
</script>
<template>
  <Avatar
    :label="info.title"
    :image="info.avatar"
    :group="person.kind === 'group'"
  />
  <span class="grow" :ref="entry.anchor">
    <slot :info="info"
      ><strong class="truncate">{{ info.title }}</strong>
      <small class="truncate">{{
        [
          places[person.kind],
          person.kind === "member" ? info.groupName : "",
          info.remark && info.platformName !== info.title
            ? info.platformName
            : "",
          source ? "原范围" : grouped ? "" : person.adapter || current?.adapter,
        ]
          .filter(Boolean)
          .join(" · ")
      }}</small></slot
    ></span
  >
</template>
