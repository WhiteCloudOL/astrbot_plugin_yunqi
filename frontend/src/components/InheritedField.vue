<script setup lang="ts">
import SourcePill from "../ui/SourcePill.vue";
import ResetButton from "./ResetButton.vue";
import HelpTip from "./HelpTip.vue";
defineProps<{
  title: string;
  help?: string;
  effective?: string;
  source: string;
  restricted?: string;
  custom?: boolean;
}>();
defineEmits<{ reset: [] }>();
</script>
<template>
  <div class="inherit">
    <div class="row wrap">
      <b
        >{{ title }}<HelpTip v-if="help" :text="help" :label="title + '帮助'"
      /></b>
      <SourcePill v-if="custom !== undefined" :own="custom" :parent="source" />
    </div>
    <div class="inherited-control">
      <div class="inherited-value"><slot /></div>
      <ResetButton
        v-if="custom !== undefined"
        :label="title"
        :disabled="!custom"
        @reset="$emit('reset')"
      />
    </div>
    <small v-if="effective">{{ effective }} · {{ source }}</small>
    <small v-else>{{ source }}</small>
    <small v-if="restricted" class="warm-text">{{ restricted }}</small>
  </div>
</template>
<style scoped>
.inherited-control {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
}
.inherited-value {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 6px;
}

.inherit {
  min-width: 0;
  flex: 1;
  display: grid;
  gap: 4px;
  line-height: 1.55;
}
.inherit b {
  font-size: 0.95rem;
}
.inherit .link {
  font-size: 0.84rem;
  min-height: 30px;
}
.inherit small {
  overflow-wrap: anywhere;
}
</style>
