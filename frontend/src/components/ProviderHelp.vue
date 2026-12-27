<script setup lang="ts">
import { RefreshCw } from "@lucide/vue";
import HelpTip from "./HelpTip.vue";
defineProps<{ empty: boolean }>();
defineEmits<{ refresh: [] }>();
</script>
<template>
  <div :class="['help', { callout: empty }]">
    <div class="row between wrap">
      <span
        >{{ empty ? "暂无可用的文字模型" : "AstrBot 服务商"
        }}<HelpTip
          label="添加模型服务商"
          text="在 AstrBot 的「模型提供商」里新增并启用服务商，再刷新清单。"
      /></span>
      <UiButton class="link" @click="$emit('refresh')">
        <RefreshCw />刷新清单
      </UiButton>
    </div>
  </div>
</template>
<style scoped>
.help {
  font-size: 0.9rem;
}
</style>
