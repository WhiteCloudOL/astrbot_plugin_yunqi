<script setup lang="ts">
import { computed } from "vue";
import { ChevronRight, Radio, Compass } from "@lucide/vue";
import { current, go, worldTitle, ready } from "../state";
defineProps<{ compact?: boolean }>();
const enabled = computed(() => current.value?.enabled_platforms ?? []);
</script>
<template>
  <section
    class="platform-summary"
    :class="{ compact, missing: !enabled.length }"
  >
    <UiButton class="launch" @click="go('platforms')">
      <span class="mini-icon"><Radio /></span>
      <span class="summary-copy">
        <span class="summary-name"
          ><strong>启用平台</strong>
          <span :class="['badge', enabled.length ? 'good' : 'brand']">{{
            enabled.length ? enabled.length + " 个已开启" : "全部关闭"
          }}</span>
        </span>
        <span class="summary-detail" :title="enabled.join('、')">
          <template v-if="!ready">选择角色和使用云栖的机器人</template>
          <template v-else-if="enabled.length"
            >{{ worldTitle(current) }} · {{ enabled.slice(0, 3).join("、")
            }}{{ enabled.length > 3 ? " 等" : "" }}</template
          >
          <template v-else
            >为{{ worldTitle(current) }}选择要接入的机器人</template
          >
        </span>
      </span>
      <span class="launch-action"
        >{{ enabled.length ? "管理" : "选择平台" }}<ChevronRight
      /></span>
    </UiButton>
    <UiButton v-if="!compact" class="go-guide" @click="go('guide')"
      ><Compass />配置向导</UiButton
    >
  </section>
</template>
<style scoped>
.platform-summary {
  display: flex;
  align-items: center;
  border: 1px solid var(--line);
  border-radius: 20px;
  background: var(--surface);
  min-width: 0;
  box-shadow: var(--shadow);
  grid-column: 1/-1;
}
.platform-summary.missing {
  background: linear-gradient(108deg, var(--soft), var(--surface) 65%);
}
.launch {
  display: flex;
  align-items: center;
  gap: 13px;
  min-width: 0;
  flex: 1;
  text-align: left;
  padding: 14px 20px;
  border-radius: inherit;
}
.launch:hover {
  background: var(--subtle);
}
.mini-icon {
  width: 41px;
  height: 41px;
  background: var(--soft);
  color: var(--accent);
}
.missing .mini-icon {
  background: var(--surface);
}
.summary-copy {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 4px;
}
.summary-name,
.launch-action,
.go-guide {
  display: flex;
  align-items: center;
  gap: 9px;
}
.summary-name {
  flex-wrap: wrap;
  line-height: 1.4;
}
.summary-name strong {
  font-size: 15px;
}
.summary-detail {
  font-size: 13px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 450;
}
.launch-action,
.go-guide {
  flex-shrink: 0;
  color: var(--accent);
  font-weight: 620;
  font-size: 14px;
  gap: 4px;
}
.launch-action svg {
  height: 16px;
  width: 16px;
}
.go-guide {
  border-left: 1px solid var(--line);
  padding: 10px 22px;
  gap: 8px;
  color: var(--ink);
}
.go-guide:hover {
  color: var(--accent);
}
@media (max-width: 680px) {
  .launch {
    padding: 12px;
    gap: 9px;
  }
  .launch-action {
    font-size: 0;
    gap: 0;
  }
  .mini-icon {
    height: 33px;
    width: 33px;
  }
  .go-guide {
    font-size: 12px;
    padding: 7px 10px;
    flex-direction: column;
    gap: 4px;
  }
  .summary-name {
    gap: 4px;
  }
  .summary-detail {
    font-size: 12px;
  }
  .summary-name strong {
    font-size: 14px;
  }
  .summary-name .badge {
    font-size: 11px;
    padding: 2px 6px;
  }
}
@media (max-width: 375px) {
  .platform-summary:not(.compact) .mini-icon {
    display: none;
  }
}
</style>
