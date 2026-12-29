<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { Check, RefreshCw } from "@lucide/vue";
import {
  state,
  api,
  action,
  sync,
  message,
  notice,
  useDraftWarning,
} from "../state";
import { usePlatformDraft } from "../platforms";
import Sheet from "./Sheet.vue";
import PlatformSelector from "./PlatformSelector.vue";
import Feedback from "./Feedback.vue";
const { catalog, choices, changes, original, names, load } = usePlatformDraft();
useDraftWarning(() => changes.value.length > 0);
const active = ref(state.active);
const busy = ref(false),
  error = ref(""),
  leaving = ref(false);
const removed = computed(() =>
  changes.value.reduce(
    (count, c) =>
      count +
      (original.value.get(c.world)?.filter((id) => !c.enabled.includes(id))
        .length || 0),
    0,
  ),
);
const edited = computed(() =>
  changes.value.map((r) => names.value.get(r.world)).join("、"),
);
watch(changes, () => {
  leaving.value = false;
});
async function reload() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await load();
    if (!choices.value.some((r) => r.world === active.value))
      active.value = choices.value[0]?.world || "";
  } catch (e) {
    error.value = message(e);
  } finally {
    busy.value = false;
  }
}
function close() {
  if (changes.value.length) {
    leaving.value = true;
    return;
  }
  state.platformEditor = false;
}
async function save() {
  if (!changes.value.length || busy.value) return;
  await action(async () => {
    await api("platforms_save", { roles: changes.value });
    state.platformEditor = false;
    try {
      await sync();
      state.version++;
      notice("启用平台已更新");
    } catch {
      notice("平台设置已保存，请刷新查看最新状态。");
    }
  });
}
onMounted(reload);
</script>
<template>
  <Sheet title="启用平台" sub="按角色选择使用云栖的机器人实例" @close="close">
    <Feedback
      v-if="error || !catalog"
      :loading="busy"
      :error="error"
      @retry="reload"
    />
    <template v-else>
      <PlatformSelector
        v-model="active"
        :roles="choices"
        :platforms="catalog.platforms"
        :changed="changes"
        :disabled="busy || !!state.busy"
      />
      <div v-if="removed" class="callout warn">
        将关闭 {{ removed }} 处连接，受影响的待发安排不会在恢复后补发。
      </div>
      <small v-if="changes.length" class="changed"
        >待保存的角色 · {{ edited }}</small
      >
    </template>
    <template #footer>
      <template v-if="leaving">
        <span class="grow">放弃本次更改？</span>
        <UiButton class="secondary" @click="leaving = false">继续编辑</UiButton>
        <UiButton
          class="secondary danger-text"
          @click="state.platformEditor = false"
          >放弃更改</UiButton
        >
      </template>
      <template v-else>
        <UiButton
          class="icon"
          v-if="!changes.length"
          :disabled="busy || !!state.busy"
          title="刷新平台"
          aria-label="刷新平台"
          @click="reload"
          ><RefreshCw
        /></UiButton>
        <span class="grow" />
        <UiButton class="secondary" @click="close" :disabled="!!state.busy">{{
          changes.length ? "取消" : "关闭"
        }}</UiButton>
        <UiButton
          class="primary"
          :disabled="!changes.length || !!state.busy || busy"
          @click="save"
          ><Check />保存平台</UiButton
        >
      </template>
    </template>
  </Sheet>
</template>
<style scoped>
.changed {
  overflow-wrap: anywhere;
  color: var(--brand);
  line-height: 1.7;
}
</style>
