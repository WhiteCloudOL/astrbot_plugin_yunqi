<script setup lang="ts">
import { Check, Eye, X } from "@lucide/vue";
defineProps<{ jargon: boolean; disabled: boolean }>();
const emit = defineEmits<{
  review: [decision: "accept" | "reject" | "understand"];
}>();
</script>
<template>
  <div class="review-buttons">
    <UiButton
      type="button"
      class="reject"
      :disabled="disabled"
      @click="emit('review', 'reject')"
      ><X />拒绝</UiButton
    >
    <UiButton
      type="button"
      class="read"
      v-if="jargon"
      :disabled="disabled"
      @click="emit('review', 'understand')"
      ><Eye />仅理解</UiButton
    >
    <UiButton
      type="button"
      class="accept"
      :disabled="disabled"
      @click="emit('review', 'accept')"
      ><Check />接受</UiButton
    >
  </div>
</template>
<style scoped>
.review-buttons {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.review-buttons button {
  gap: 4px;
  min-height: 35px;
  padding: 7px 11px;
  border-radius: 12px;
  font-size: 13px;
  font-weight: 550;
  white-space: nowrap;
}
.reject {
  background: var(--pink);
  color: var(--red);
}
.read {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.accept {
  background: var(--mint);
  color: var(--ok);
}
.review-buttons svg {
  width: 15px;
  height: 15px;
}
@container learn (max-width:460px) {
  .review-buttons button {
    padding: 7px 9px;
    min-height: 37px;
  }
}
</style>
