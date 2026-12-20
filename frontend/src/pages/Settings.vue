<script setup lang="ts">
import { defineAsyncComponent, computed } from "vue";
import {
  MessagesSquare,
  AudioLines,
  Settings2,
  ShieldCheck,
  Brush,
  Database,
  ChevronRight,
  ChartNoAxesColumn,
  NotebookText,
  Link2,
  Send,
  CloudSun,
  Images,
  Check,
  Palette,
  BookOpenText,
  UserRoundStar,
  Compass,
} from "@lucide/vue";
import { ready, go, state } from "../state";
const RuntimeSettings = defineAsyncComponent(
  () => import("../components/RuntimeSettings.vue"),
);
const Privacy = defineAsyncComponent(() => import("./Privacy.vue"));
const Primary = defineAsyncComponent(() => import("./Primary.vue"));
const Drawing = defineAsyncComponent(() => import("./Drawing.vue"));
const CreativeSettings = defineAsyncComponent(
  () => import("../components/CreativeSettings.vue"),
);
const Memory = defineAsyncComponent(() => import("./Memory.vue"));
const Data = defineAsyncComponent(() => import("./Data.vue"));
const OutputPage = defineAsyncComponent(() => import("./OutputPage.vue"));
const groups = computed(() => [
  {
    title: "对话与互动",
    rows: [
      { title: "消息分段与发送", icon: MessagesSquare, page: "messages" },
      { title: "语音合成与试听", icon: AudioLines, page: "speech" },
      { title: "主要用户", icon: UserRoundStar, page: "primary", role: true },
      {
        title: "主动联系与群聊参与",
        icon: Send,
        page: "policy",
        args: { level: "global" },
        role: true,
      },
      {
        title: "角色能力",
        icon: ShieldCheck,
        page: "privacy",
        args: { level: "global" },
      },
    ],
  },
  {
    title: "模型与服务",
    rows: [
      { title: "模型选择与用量", icon: ChartNoAxesColumn, page: "defaults" },
      { title: "绘图服务", icon: Brush, page: "drawing", role: true },
      {
        title: "QQ 空间发布",
        icon: Images,
        page: "space",
        role: true,
      },
      {
        title: "云笺记忆",
        icon: NotebookText,
        page: "memory",
        status:
          state.memory === "connected"
            ? "已连接"
            : state.memory === "disabled"
              ? "已关闭"
              : state.memory === "missing"
                ? "推荐安装"
                : "待连接",
      },
    ],
  },
  {
    title: "角色与运行",
    rows: [
      { title: "平台与人设", icon: Link2, page: "binding" },
      { title: "配置向导", icon: Compass, page: "guide" },
      {
        title: "天气与节日",
        icon: CloudSun,
        page: "persona",
        args: { focus: "weather" },
        role: true,
      },
      { title: "运行设置", icon: Settings2, page: "runtime" },
      {
        title: "表达与黑话学习",
        icon: BookOpenText,
        page: "learn",
        role: true,
      },
    ],
  },
]);
</script>
<template>
  <OutputPage
    v-if="['messages', 'speech'].includes(state.page)"
    :key="state.page + state.visit"
  />
  <RuntimeSettings v-else-if="state.page === 'runtime'" />
  <Privacy v-else-if="state.page === 'privacy'" />
  <Primary v-else-if="state.page === 'primary'" />
  <Drawing v-else-if="state.page === 'drawing'" />
  <CreativeSettings v-else-if="state.page === 'space'" mode="space" />
  <Data v-else-if="state.page === 'data'" />
  <Memory v-else-if="state.page === 'memory'" />
  <div v-else class="setting-home">
    <div class="overview-preset">
      <Privacy preset-only />
    </div>
    <section
      v-for="(group, i) in groups"
      :key="group.title"
      class="card option-group"
      :class="'area-' + i"
    >
      <h2>{{ group.title }}</h2>
      <button
        class="entry row"
        v-for="item in group.rows.filter((x) => !x.role || ready)"
        :key="item.page"
        @click="go(item.page, 'args' in item ? item.args : undefined)"
      >
        <span class="mini-icon"><component :is="item.icon" /></span>
        <span class="grow">{{ item.title }}</span><small
          v-if="'status' in item && item.status"
          >{{ item.status }}</small
        ><ChevronRight />
      </button>
    </section>
    <section class="card appearance stack">
      <h2 class="row"><Palette />外观与数据</h2>
      <div class="theme-grid">
        <button
          v-for="(name, key) in {
            host: '跟随 AstrBot',
            light: '浅色',
            dark: '深色',
          }"
          :key="key"
          :aria-pressed="state.theme === key"
          @click="state.theme = key"
        >
          <span :class="['sample', key]"
            ><i /><b /><b /><span v-if="state.theme === key"
              ><Check /></span></span
          >{{ name }}
        </button>
      </div>
      <button class="row entry" @click="go('data')">
        <span class="mini-icon"><Database /></span>
        <span class="grow">备份与诊断</span><ChevronRight />
      </button>
    </section>
  </div>
</template>
<style scoped>
.setting-home {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--gap);
  align-items: start;
}
.overview-preset {
  grid-column: 1 / -1;
  min-width: 0;
}
.option-group {
  --tag: var(--soft);
  --tint: var(--accent);
  padding-bottom: calc(var(--pad) - 9px);
}
.area-1 {
  --tag: var(--mint);
  --tint: var(--ok);
}
.area-2 {
  --tag: var(--peach);
  --tint: var(--orange);
}
.option-group h2 {
  margin-bottom: 12px;
}
.entry {
  width: 100%;
  text-align: left;
  padding: 12px 4px;
  gap: 13px;
  font-weight: 550;
  min-height: 58px;
  border-radius: 0;
}
.entry + .entry {
  border-top: 1px solid var(--line);
}
.entry:hover {
  color: var(--accent);
  background: var(--hover);
  border-radius: 10px;
}
.entry > svg {
  color: var(--quiet);
  width: 16px;
}
.mini-icon {
  background: var(--tag, var(--soft));
  color: var(--tint, var(--accent));
  width: 32px;
  height: 32px;
}
.mini-icon svg {
  width: 18px;
}
.appearance h2 svg {
  color: var(--accent);
}
.appearance .entry {
  border-top: 1px solid var(--line);
  padding-bottom: 0;
}
.theme-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.theme-grid button {
  display: grid;
  width: 100%;
  min-width: 0;
  justify-content: stretch;
  justify-items: center;
  gap: 9px;
  text-align: center;
  font-size: 0.88rem;
  color: var(--muted);
}
.theme-grid button[aria-pressed="true"] {
  font-weight: 650;
  color: var(--accent);
}
.sample {
  width: 100%;
  max-width: 142px;
  aspect-ratio: 1.8;
  display: grid;
  grid-template-columns: 1.35fr 1fr;
  gap: 5px;
  position: relative;
  overflow: hidden;
  background: #edf1ff;
  border: 1px solid var(--border);
  border-radius: 11px;
  padding: 0;
}
.sample i,
.sample b {
  margin: 6% 10% 8% 0;
}
.sample i,
.sample b:nth-child(2) {
  margin-left: 45%;
}
.sample i {
  margin-left: 24%;
  margin-right: 6%;
  grid-column: 1/-1;
  background: #a9b6fa;
  border-radius: 4px;
}
.sample b,
.sample:before {
  background: #fff;
  border-radius: 4px;
}
.sample:before {
  content: "";
  position: absolute;
  top: 0;
  left: 0;
  width: 21%;
  height: 100%;
  border-radius: 0;
}
.sample.dark,
.sample.host {
  background: #27334c;
}
.sample.dark b,
.sample.dark:before,
.sample.host b:nth-child(3) {
  background: #45516c;
}
.sample.host {
  background: linear-gradient(90deg, #edf1ff 59%, #27334c 59%);
}
[aria-pressed="true"] .sample {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.sample span {
  background: var(--solid);
  color: var(--on-solid);
  position: absolute;
  right: 5%;
  bottom: 8%;
  width: 19px;
  height: 19px;
  display: grid;
  place-items: center;
  border-radius: 50%;
}
.sample svg {
  width: 13px;
}
@media (max-width: 450px) {
  .theme-grid {
    gap: 8px;
  }
  .theme-grid button {
    font-size: 0.82rem;
  }
}
@media (max-width: 820px) {
  .setting-home {
    grid-template-columns: 1fr;
  }
}
</style>
