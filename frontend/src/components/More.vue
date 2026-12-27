<script setup lang="ts">
import type { Row } from "../state";
import Feedback from "./Feedback.vue";
defineProps<{ list: Row; empty?: string; description?: string }>();
</script>
<template>
  <Feedback
    v-if="!list.rows.length || list.error"
    :loading="list.loading"
    :error="list.error"
    :empty="empty || '暂无内容'"
    :description="description"
    @retry="list.load()"
    ><slot /></Feedback
  ><UiButton
    v-else-if="list.end"
    :disabled="list.loading"
    class="soft full"
    @click="list.load(true)"
  >
    {{ list.loading ? "正在读取…" : "加载更多" }}
  </UiButton>
</template>
