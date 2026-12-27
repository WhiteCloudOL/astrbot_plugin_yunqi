<script setup lang="ts">
import { ref } from "vue";
import { Plus, X } from "@lucide/vue";

defineProps<{ label: string }>();
const dates = defineModel<string[]>({ required: true });
const next = ref("");
const invalid = ref(false);
function addDay() {
  if (
    invalid.value ||
    !/^\d{4}-\d\d-\d\d$/.test(next.value) ||
    dates.value.length >= 366
  )
    return;
  dates.value = [...new Set([...dates.value, next.value])].sort();
  next.value = "";
}
</script>
<template>
  <div class="stack tight">
    <div class="row">
      <UiDate
        v-model="next"
        :aria-label="label"
        type="date"
        min="0001-01-01"
        max="9999-12-31"
        @invalid="invalid = $event"
        @keydown.enter.prevent="addDay"
      />
      <UiButton
        type="button"
        class="secondary"
        :disabled="
          invalid || !next || dates.includes(next) || dates.length >= 366
        "
        @click="addDay"
      >
        <Plus />添加
      </UiButton>
    </div>
    <div
      v-if="dates.length"
      class="chip-group date-chips"
      :aria-label="label"
      role="group"
    >
      <UiButton
        v-for="day in dates"
        :key="day"
        type="button"
        class="chip"
        :aria-label="'移除 ' + day"
        @click="dates = dates.filter((d) => d !== day)"
      >
        {{ day }} <X />
      </UiButton>
    </div>
  </div>
</template>
<style scoped>
input {
  flex: 1;
  min-width: 0;
}
.date-chips {
  flex-wrap: wrap;
  max-height: 11rem;
  overflow-y: auto;
}
.chip svg {
  width: 15px;
}
</style>
