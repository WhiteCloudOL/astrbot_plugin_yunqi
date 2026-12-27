<script setup lang="ts">
import { computed } from "vue";
import { Radio, RefreshCw } from "@lucide/vue";
import { state, sync, api, action, go, type Row } from "../state";
import PlatformItem from "./PlatformItem.vue";
import HelpTip from "./HelpTip.vue";
const info = computed(() => state.host.discovery);
const restricted = computed<Row[]>(
  () => info.value?.profiles.filter((p: Row) => !p.allowed) || [],
);
const closed = computed(
  () =>
    restricted.value.length > 0 &&
    restricted.value.length === info.value.profiles.length,
);
async function refresh() {
  await action(async () => {
    await api("check_sessions");
    await sync();
    state.version++;
  }, "已更新平台和会话");
}
</script>
<template>
  <section v-if="info" class="card platforms">
    <header class="row between">
      <h2 class="row">
        <Radio />平台接入<HelpTip
          text="连接状态由 AstrBot 提供。启用对应平台后，云栖按会话实际使用的人设接入。"
        />
      </h2>
      <UiButton
        class="link"
        :disabled="!!state.busy || !state.host.enabled"
        @click="refresh"
      >
        <RefreshCw />刷新
      </UiButton>
    </header>
    <div class="callout warn" v-if="!state.host.enabled">
      云栖已停用
      <UiButton class="link" @click="go('runtime')">运行设置</UiButton>
    </div>
    <p class="callout warn" v-else-if="closed">
      请在 AstrBot 的可用插件中启用云栖。
    </p>
    <p class="callout warn" v-else-if="!info.loaded">
      未能读取 AstrBot 人设，请刷新重试。
    </p>
    <div v-if="info.platforms.length">
      <PlatformItem v-for="p in info.platforms" :key="p.label" :item="p" />
    </div>
    <p v-else>暂无已连接的平台</p>
    <div class="config-info row between" v-if="!closed && restricted.length">
      <small>{{ restricted.length }} 份配置未启用云栖</small>
      <HelpTip
        label="查看未启用的配置"
        :text="
          restricted.map((x) => x.name).join('、') +
          '。如需接入，请在对应配置的可用插件中勾选云栖。'
        "
      />
    </div>
  </section>
</template>
<style scoped>
.platforms {
  container: platform / inline-size;
}
.platforms > header {
  margin-bottom: 6px;
}
.platforms h2 > svg {
  color: var(--accent);
}
.config-info {
  border-top: 1px solid var(--line);
  margin-top: 16px;
  padding-top: 12px;
}
</style>
