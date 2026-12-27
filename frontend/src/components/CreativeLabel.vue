<script setup lang="ts">
import SourcePill from "../ui/SourcePill.vue";
import ResetButton from "./ResetButton.vue";
import HelpTip from "./HelpTip.vue";
defineProps<{ title: string; own: boolean; parent: string; help?: string }>();
defineEmits<{ reset: [] }>();
</script>
<template>
  <div class="creative-label">
    <div class="caption">
      <b
        >{{ title }} <HelpTip v-if="help" :text="help" :label="title + '帮助'"
      /></b>
      <SourcePill :own="own" :parent="parent" />
    </div>
    <div class="label-tools">
      <ResetButton
        v-if="own"
        :label="title"
        :title="'恢复' + title + '为' + parent + '设置'"
        @reset="$emit('reset')"
      />
      <slot />
    </div>
  </div>
</template>
<style scoped>
.creative-label,
.caption,
.label-tools {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.creative-label {
  justify-content: space-between;
  min-height: 32px;
}
.caption {
  flex-wrap: wrap;
  row-gap: 4px;
}
.caption b {
  font-weight: 600;
  line-height: 1.55;
}
.label-tools {
  flex: none;
}
</style>
