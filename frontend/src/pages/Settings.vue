<script setup lang="ts">
import { defineAsyncComponent, computed, ref } from "vue";
import {
  MessagesSquare,
  Search,
  X,
  LayoutGrid,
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
  Moon,
  TextQuote,
  Gauge,
  BookOpenText,
  UserRoundStar,
  Compass,
  MessageCircleHeart,
  UsersRound,
  Clock3,
  Sparkles,
  BookMarked,
  AudioWaveform,
} from "@lucide/vue";
import PlatformSummary from "../components/PlatformSummary.vue";
import { ready, go, state, focus, notice, type Row } from "../state";
import { findSettings } from "../settingIndex";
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

const studio = ref<InstanceType<typeof OutputPage>>();
const scoped = new Set([
  "policy",
  "messages",
  "speech",
  "primary",
  "privacy",
  "learn",
  "books",
]);
function openSetting(page: string, args: Row = {}) {
  const scope = studio.value?.selection;
  if (
    page === "policy" &&
    args.focus === "quiet" &&
    document.getElementById("quiet")
  ) {
    query.value = "";
    focus("quiet");
    return;
  }
  if (!scope || args.level || !scoped.has(page)) return go(page, args);
  if (scope.level === "contact" && scope.contact && page === "policy") {
    const groupOption =
      args.focus === "air" || args.focus === "permission-group_open";
    const privateOption = args.focus?.startsWith("permission-") && !groupOption;
    if (
      (groupOption && !studio.value?.group) ||
      (privateOption && studio.value?.group)
    ) {
      notice(groupOption ? "请选择要调整的群聊" : "请选择要调整的私聊");
      return go(page, { ...args, level: "contact" });
    }
  }
  go(page, { ...args, ...scope });
}
const query = ref("");
const results = computed(() =>
  query.value.trim()
    ? findSettings(query.value).filter(
        (hit) => !["today", "works", "outreach"].includes(hit.page),
      )
    : [],
);
const links = [
  {
    title: "主动互动",
    icon: MessageCircleHeart,
    page: "policy",
    focus: "delivery",
  },
  {
    title: "时机与语音",
    icon: AudioWaveform,
    page: "policy",
    focus: "voice-policy",
  },
  { title: "群聊接话", icon: UsersRound, page: "policy", focus: "air" },
  { title: "勿扰时段", icon: Moon, page: "policy", focus: "quiet" },
  { title: "模型", icon: Sparkles, page: "defaults", focus: "model-text" },
];
const groups = computed(() => [
  {
    title: "对话与互动",
    rows: [
      {
        title: "分段长度与节奏",
        icon: MessagesSquare,
        page: "messages",
        args: { focus: "tempo-details" },
      },
      { title: "语音合成与试听", icon: AudioLines, page: "speech" },

      {
        title: "勿扰与可联系时段",
        icon: Moon,
        page: "policy",
        args: { focus: "quiet" },
      },
      { title: "主要用户", icon: UserRoundStar, page: "primary" },
      {
        title: "主动联系与群聊参与",
        icon: Send,
        page: "policy",
        args: { focus: "delivery" },
      },
      {
        title: "主动消息时机与语音",
        icon: AudioWaveform,
        page: "policy",
        args: { focus: "voice-policy" },
      },
      {
        title: "每日上限与联系级别",
        icon: Clock3,
        page: "policy",
        args: { focus: "initiative-limits" },
      },
      {
        title: "频率与间隔",
        icon: Clock3,
        page: "policy",
        args: { focus: "frequency" },
      },
      {
        title: "群聊参与与读空气",
        icon: UsersRound,
        page: "policy",
        args: { focus: "air" },
      },
      {
        title: "话题与消息类型",
        icon: MessageCircleHeart,
        page: "policy",
        args: { focus: "topics" },
      },
      {
        title: "对话上下文与功能开关",
        icon: ShieldCheck,
        page: "privacy",
        args: { focus: "feature-chat_life_context" },
      },
    ],
  },
  {
    title: "模型与服务",
    rows: [
      { title: "全局模型选择", icon: Sparkles, page: "defaults" },
      { title: "平台与会话模型", icon: Sparkles, page: "models" },
      {
        title: "用量统计与缓存",
        icon: ChartNoAxesColumn,
        page: "usage",
        role: true,
      },
      {
        title: "提示词与模型测试",
        icon: TextQuote,
        page: "prompts",
      },
      { title: "限额与预算", icon: Gauge, page: "limits" },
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
    title: "角色与学习",
    rows: [
      { title: "启用平台", icon: Link2, page: "platforms" },
      { title: "平台与人设", icon: Link2, page: "binding" },
      { title: "配置向导", icon: Compass, page: "guide" },
      {
        title: "天气与节日",
        icon: CloudSun,
        page: "persona",
        args: { focus: "weather" },
        role: true,
      },
      {
        title: "世界书与触发规则",
        icon: BookMarked,
        page: "books",
        args: { focus: "book-options" },
        role: true,
      },
      {
        title: "自动日程与作息",
        icon: Clock3,
        page: "persona",
        args: { focus: "hours" },
        role: true,
      },
      {
        title: "表达与黑话学习",
        icon: BookOpenText,
        page: "learn",
        args: { focus: "learning-options" },
        role: true,
      },
    ],
  },
  {
    title: "运行与数据",
    rows: [
      { title: "运行设置", icon: Settings2, page: "runtime" },
      {
        title: "全局暂停与模型调用",
        icon: Send,
        page: "runtime",
        args: { focus: "runtime-outbound_guard" },
      },
      { title: "备份与诊断", icon: Database, page: "data" },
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
    <section class="setting-launchpad" aria-label="查找设置">
      <div class="launch-row">
        <div class="directory-find">
          <Search /><UiInput
            v-model="query"
            type="search"
            aria-label="搜索设置项"
            placeholder="搜索设置项…"
            @keydown.enter="
              !$event.isComposing &&
              results.length &&
              openSetting(results[0].page, results[0].params)
            "
            @keydown.esc="query = ''"
          />
          <UiButton v-if="query" aria-label="清空设置搜索" @click="query = ''"
            ><X
          /></UiButton>
        </div>
        <div class="quick-links">
          <UiButton
            v-for="item in links"
            :key="item.title"
            @click="openSetting(item.page, { focus: item.focus })"
            ><component :is="item.icon" />{{ item.title }}</UiButton
          >
          <UiButton
            class="link"
            @click="
              query = '';
              focus('setting-directory');
            "
            ><LayoutGrid />全部索引</UiButton
          >
        </div>
      </div>
      <div v-if="query.trim()" class="card results">
        <header class="row between wrap">
          <b role="status">找到 {{ results.length }} 项设置</b
          ><UiButton class="link" @click="query = ''">返回设置</UiButton>
        </header>
        <div v-if="results.length" class="entries">
          <UiButton
            v-for="item in results"
            :key="item.page + item.title"
            class="entry row"
            @click="openSetting(item.page, item.params)"
          >
            <span class="grow">{{ item.title }}</span><small>{{
              item.sub
            }}</small
            ><ChevronRight />
          </UiButton>
        </div>
        <p class="muted" v-else>试试“打字速度”“主动语音”或“备份”。</p>
      </div>
    </section>
    <PlatformSummary />
    <OutputPage ref="studio" />
    <section class="card directory" id="setting-directory" tabindex="-1">
      <h2 class="row">
        <span class="mini-icon"><LayoutGrid /></span>全部设置索引
      </h2>
      <div class="directory-grid">
        <div
          v-for="(group, i) in groups"
          :key="group.title"
          :class="'area-' + i"
          class="directory-group"
        >
          <h3>{{ group.title }}</h3>
          <div class="entries">
            <UiButton
              v-for="item in group.rows.filter(
                (row) => !('role' in row && row.role) || ready,
              )"
              class="entry row"
              :key="item.title"
              @click="
                openSetting(item.page, 'args' in item ? item.args : undefined)
              "
            >
              <span class="mini-icon"><component :is="item.icon" /></span>
              <span class="grow">{{ item.title }}</span>
              <small v-if="'status' in item && item.status">{{
                item.status
              }}</small>
              <ChevronRight />
            </UiButton>
          </div>
        </div>
      </div>
      <h3 id="appearance" tabindex="-1">外观主题</h3>
      <div class="theme-grid">
        <UiButton
          v-for="(name, key) in {
            host: '跟随 AstrBot',
            light: '草莓奶霜',
            dark: '黑巧莓果',
          }"
          :key="key"
          :aria-pressed="state.theme === key"
          @click="state.theme = key"
        >
          <span :class="['sample', key]"
            ><i /><b /><b /><span v-if="state.theme === key"
              ><Check /></span></span
          >{{ name }}
        </UiButton>
      </div>
    </section>
  </div>
</template>
<style scoped>
.setting-home {
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1fr);
}
.setting-home :deep(.save-dock-space) {
  display: none;
}
.setting-home:has(.save-dock.dirty) {
  padding-bottom: 78px;
}
.directory {
  display: grid;
  gap: 16px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  container: directory / inline-size;
}
.directory h2 {
  font-size: 18px;
  gap: 9px;
}
.directory-find {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: 13px;
  padding: 0 12px;
  color: var(--muted);
  background: var(--subtle);
}
.directory-find:focus-within {
  box-shadow: var(--ui-ring);
  border-color: var(--berry);
}
.directory-find .ui-input[type="search"] {
  background: transparent;
  border: none;
  min-height: 37px;
  font-size: 13px;
  padding: 4px 0;
  box-shadow: none;
  width: 200px;
}
.directory-find svg {
  width: 16px;
  height: 16px;
  flex: none;
}
.setting-launchpad {
  container: launch / inline-size;
  min-width: 0;
}
.launch-row,
.quick-links,
.quick-links button {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.launch-row {
  justify-content: space-between;
}
.quick-links {
  gap: 4px;
}
.quick-links button {
  min-height: 38px;
  border-radius: 999px;
  font-size: 14px;
  padding: 6px 9px;
  white-space: nowrap;
  font-weight: 550;
  gap: 5px;
}
.quick-links svg {
  width: 16px;
  height: 16px;
  color: var(--brand);
  flex: none;
}
.quick-links button:hover {
  background: var(--tint);
  color: var(--brand);
}
.directory-find {
  background: var(--surface);
  flex: 1 1 235px;
  max-width: 330px;
}
.directory-find .ui-input[type="search"] {
  width: 0;
  flex: 1;
  min-width: 0;
}
.directory-find button {
  min-width: 26px;
  min-height: 34px;
}
.results {
  margin-top: 14px;
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(0, 1fr);
}
.results .entries {
  max-height: min(460px, 51svh);
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
  align-content: start;
}
.entry small {
  font-weight: 400;
  color: var(--muted);
  font-size: 12px;
  flex: none;
}
.directory-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 22px;
}
.directory-group {
  min-width: 0;
}
.directory h3 {
  font-size: 15px;
  color: var(--muted);
}
.directory-group h3 {
  margin-bottom: 8px;
}
.entries {
  display: grid;
  gap: 6px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
@container launch (width < 855px) {
  .launch-row {
    flex-direction: column;
    align-items: stretch;
    gap: 6px;
  }
  .directory-find {
    flex: auto;
    max-width: none;
  }
  .quick-links {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
  }
  .quick-links button {
    font-size: 13px;
    padding: 5px 0;
  }
}
@container launch (width < 630px) {
  .quick-links {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .quick-links button {
    font-size: clamp(12px, 3.7cqi, 14px);
    min-height: 34px;
  }
  .results .entries {
    grid-template-columns: minmax(0, 1fr);
  }
}
@container launch (width < 315px) {
  .quick-links svg {
    display: none;
  }
}
.entry {
  display: flex;
  min-width: 0;
  text-align: left;
  min-height: 48px;
  padding: 6px 8px;
  background: var(--subtle);
  border-radius: 14px;
  gap: 7px;
  font-size: 14px;
  font-weight: 550;
}
.entry:hover {
  background: var(--tint);
  color: var(--brand);
}
.entry > svg {
  width: 16px;
  color: var(--muted);
  flex: none;
}
.mini-icon {
  width: 34px;
  height: 34px;
  border-radius: 12px;
}
.area-1 .mini-icon {
  color: var(--ok);
  background: var(--mint);
}
.area-2 .mini-icon {
  color: var(--orange);
  background: var(--peach);
}
.area-3 .mini-icon {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.mini-icon svg {
  width: 19px;
  height: 19px;
}
@container directory (width < 925px) {
  .directory-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .entries {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@container directory (width < 680px) {
  .entries {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container directory (width < 460px) {
  .entries {
    grid-template-columns: minmax(0, 1fr);
  }
  .directory h2 {
    font-size: 16px;
  }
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
  background: #ffe8f0;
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
  background: #ff8cb3;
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
  background: #1c161f;
}
.sample.dark b,
.sample.dark:before,
.sample.host b:nth-child(3) {
  background: #4d3347;
}
.sample.host {
  background: linear-gradient(90deg, #ffe8f0 59%, #1c161f 59%);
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
</style>
