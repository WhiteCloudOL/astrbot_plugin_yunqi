<script setup lang="ts">
import { CloudOff, RefreshCw, LoaderCircle } from "@lucide/vue";
defineProps<{
  loading?: boolean;
  error?: string;
  empty?: string;
  description?: string;
}>();
defineEmits<{ retry: [] }>();
</script>
<template>
  <div v-if="error" class="empty" role="alert">
    <CloudOff /><strong>暂时无法读取</strong>
    <p>{{ error }}</p>
    <UiButton class="secondary" @click="$emit('retry')"
      ><RefreshCw />重试</UiButton
    >
  </div>
  <div v-else-if="loading" class="empty" role="status">
    <LoaderCircle class="spin" />正在读取…
  </div>
  <div v-else-if="empty" class="empty">
    <svg class="sprout" viewBox="0 0 100 68" fill="none" aria-hidden="true">
      <ellipse
        cx="50"
        cy="59"
        rx="36"
        ry="4"
        fill="currentColor"
        opacity=".1"
      />
      <circle cx="67" cy="24" r="17" fill="#ffcf83" opacity=".5" />
      <path
        d="M27 53a13 13 0 0 1-1-26 18 18 0 0 1 35 3 12 12 0 1 1 1 23Z"
        fill="var(--soft)"
        stroke="currentColor"
        stroke-width="2"
      />
      <path
        d="m44 29 0 16m-1-6q-10-1-9-9 8 0 9 9Zm2-3q1-10 11-10-1 9-11 10Z"
        stroke="currentColor"
        stroke-width="2"
        stroke-linejoin="round"
      />
      <path d="m82 32 2 7 6 2-6 1-2 7-2-7-6-1 6-2Z" fill="#ebaa5b" />
    </svg>
    <strong>{{ empty }}</strong>
    <p v-if="description">{{ description }}</p>
    <slot />
  </div>
</template>
