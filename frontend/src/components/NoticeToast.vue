<script setup lang="ts">
import { AlertCircle, Check, X } from "@lucide/vue";
import { state } from "../state";

defineProps<{ dialog?: boolean }>();
function dismiss() {
  state.alert = "";
  state.toast = "";
}
</script>

<template>
  <Transition>
    <div
      v-if="state.alert || state.toast"
      :class="['toast', { 'toast-error': state.alert, 'toast-dialog': dialog }]"
      :role="state.alert ? 'alert' : 'status'"
    >
      <AlertCircle v-if="state.alert" />
      <Check v-else />
      <span>{{ state.alert || state.toast }}</span>
      <UiButton class="icon" aria-label="关闭提示" @click="dismiss"
        ><X
      /></UiButton>
    </div>
  </Transition>
</template>
