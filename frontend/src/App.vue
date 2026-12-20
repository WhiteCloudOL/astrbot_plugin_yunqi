<script setup lang="ts">
import {
  computed,
  defineAsyncComponent,
  onMounted,
  onUnmounted,
  ref,
  watchEffect,
  type Component,
} from "vue";
import {
  House,
  MessageCircleMore,
  Users,
  Sparkles,
  Images,
  BookOpenText,
  ChartNoAxesColumn,
  Settings,
  PanelLeft,
  ChevronRight,
  ChevronDown,
  Search,
  Moon,
  Sun,
  Pause,
  Play,
  Plus,
  RefreshCw,
} from "@lucide/vue";
import {
  state,
  ready,
  api,
  current,
  bridge,
  worldTitle,
  sync,
  action,
  section,
  dark,
  sections,
  titles,
  go,
  select,
  paused,
  when,
  zoneName,
  message,
  FOREVER,
  local,
} from "./state";
import SearchSelect from "./components/SearchSelect.vue";
import ScopePicker from "./components/ScopePicker.vue";
const ModelSetup = defineAsyncComponent(
  () => import("./components/ModelSetup.vue"),
);
import DiscoveryStatus from "./components/DiscoveryStatus.vue";
import Feedback from "./components/Feedback.vue";
import Sheet from "./components/Sheet.vue";
import NoticeToast from "./components/NoticeToast.vue";
import RoleAvatar from "./components/RoleAvatar.vue";
import Today from "./pages/Today.vue";
const Finder = defineAsyncComponent(() => import("./components/Finder.vue"));
const PlanEditor = defineAsyncComponent(
  () => import("./components/PlanEditor.vue"),
);
const views: Record<string, Component> = {
  today: Today,
  outreach: defineAsyncComponent(() => import("./pages/Outreach.vue")),
  people: defineAsyncComponent(() => import("./pages/People.vue")),
  learn: defineAsyncComponent(() => import("./pages/Learning.vue")),
  works: defineAsyncComponent(() => import("./pages/Works.vue")),
  calendar: defineAsyncComponent(() => import("./pages/Character.vue")),
  usage: defineAsyncComponent(() => import("./pages/Models.vue")),
  settings: defineAsyncComponent(() => import("./pages/Settings.vue")),
  binding: defineAsyncComponent(() => import("./pages/Binding.vue")),
};
const nav = [
  ["today", "今天", House],
  ["outreach", "主动消息", MessageCircleMore],
  ["people", "用户与群聊", Users],
  ["calendar", "角色", Sparkles],
  ["works", "创作空间", Images],
  ["learn", "表达与黑话", BookOpenText],
  ["usage", "模型与用量", ChartNoAxesColumn],
  ["settings", "设置", Settings],
] as const;
const firstRun = computed(
  () => state.host.guide === "new" || state.page === "guide",
);
const enabledPages = computed(() =>
  ready.value
    ? sections[section.value]
    : sections[section.value].filter((x) =>
        [
          "settings",
          "messages",
          "speech",
          "runtime",
          "data",
          "defaults",
          "memory",
          "privacy",
          "binding",
        ].includes(x),
      ),
);
const pageItems = computed(() =>
  enabledPages.value
    .filter((key) => key !== "settings")
    .map((value) => ({ value, title: titles[value] })),
);
const pageView = computed(() => {
  if (state.page === "binding") return views.binding;
  if (
    !ready.value &&
    ![
      "defaults",
      "memory",
      "settings",
      "messages",
      "speech",
      "runtime",
      "data",
      "privacy",
    ].includes(state.page)
  )
    return DiscoveryStatus;
  return views[section.value];
});
const navigate = (id: string) =>
  go(
    id === "usage"
      ? ready.value
        ? "models"
        : "defaults"
      : id === "calendar" && !ready.value
        ? "binding"
        : id,
  );
const title = computed(
  () => nav.find((i) => i[0] === section.value)?.[1] || "云栖",
);

const subtitle = computed(() => {
  const d = local(state.clock);
  return (
    Number(d.slice(5, 7)) +
    " 月 " +
    Number(d.slice(8, 10)) +
    " 日，星期" +
    "日一二三四五六"[new Date(d.slice(0, 10) + "T12:00:00Z").getUTCDay()] +
    "  ·  " +
    d.slice(11) +
    (state.narrow ? "" : "  ·  " + zoneName())
  );
});
const pageKey = computed(() =>
  [state.active, current.value?.epoch, state.page, state.visit].join(":"),
);
const pauseAll = ref(false);
let off: (() => void) | undefined,
  interval = 0;
const size = () => {
  state.narrow = window.innerWidth <= 760;
};
const tick = () => {
  if (document.hidden) return;
  state.clock = Math.floor(Date.now() / 1000) + state.offset;
  if (
    state.ready &&
    !state.busy &&
    (!state.active || ["today", "people", "binding"].includes(state.page)) &&
    !state.switcher &&
    !state.finder
  ) {
    const old = current.value?.sessions;
    sync()
      .then(() => {
        if (old !== current.value?.sessions) state.version++;
      })
      .catch(() => {});
  }
};
function keydown(e: KeyboardEvent) {
  if (e.isComposing || firstRun.value) return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    if (!document.querySelector("dialog[open]")) state.finder = true;
  }
}
function theme() {
  state.theme = dark.value ? "light" : "dark";
}
watchEffect(() => {
  document.documentElement.classList.toggle("dark", dark.value);
  document.title = (titles[state.page] || "今天") + " · 云栖";
});
async function init() {
  state.error = "";
  state.loading = true;
  try {
    if (!bridge())
      throw new Error("请在 AstrBot 管理面板中打开「云栖」插件页。");
    const context = await bridge().ready();
    state.hostDark = !!context?.isDark;
    off?.();
    off = bridge().onContext((c) => (state.hostDark = !!c.isDark));
    await sync();
    state.ready = true;
  } catch (e) {
    state.error = message(e);
  } finally {
    state.loading = false;
  }
}
onMounted(() => {
  size();
  window.addEventListener("resize", size);
  window.addEventListener("keydown", keydown);
  document.addEventListener("visibilitychange", tick);
  interval = window.setInterval(tick, 15000);
  init();
});
onUnmounted(() => {
  off?.();
  window.removeEventListener("resize", size);
  window.removeEventListener("keydown", keydown);
  document.removeEventListener("visibilitychange", tick);
  clearInterval(interval);
});
async function pause(to: number) {
  const all = pauseAll.value;
  await action(
    async () => {
      if (all)
        await api("global_save", {
          revision: state.host.global_revision,
          pause: to,
        });
      else
        await api("world_save", {
          revision: current.value?.revision,
          pause: to,
        });
      await sync();
      state.pause = false;
      state.version++;
    },
    to ? "已暂停主动消息" : "已解除这项暂停",
  );
}
function refresh() {
  action(async () => {
    await sync(state.active, true);
    state.version++;
  }, "已刷新");
}
</script>
<template>
  <div v-if="state.loading || state.error" class="initial">
    <div class="brandmark">
      <img src="./yunqi.webp" alt="" />云栖 <span>Yunqi</span>
    </div>
    <Feedback :loading="state.loading" :error="state.error" @retry="init" />
  </div>
  <Suspense v-else-if="firstRun"
    ><ModelSetup first /><template #fallback
      ><div class="initial"><div class="skeleton" /></div></template
  ></Suspense>
  <div v-else class="workspace" :class="{ compact: state.compact }">
    <aside class="sidenav">
      <button class="brandmark" @click="go('today')" aria-label="云栖首页">
        <img src="./yunqi.webp" alt="" /><strong>云栖</strong><span>Yunqi</span>
      </button>
      <button
        class="switch"
        @click="state.switcher = true"
        title="切换角色"
        aria-label="切换角色"
      >
        <RoleAvatar
          :label="worldTitle(current)"
          :account="current?.avatar_key"
        />
        <span
          ><strong>{{ worldTitle(current) }}</strong
          ><small>{{
            current
              ? (current.channels?.length || 0) +
                " 平台 · " +
                (current.sessions || 0) +
                " 会话"
              : "平台与人设"
          }}</small></span
        >
        <ChevronDown />
      </button>
      <nav aria-label="主导航">
        <template v-for="[id, name, icon] in nav" :key="id">
          <hr v-if="id === 'usage'" />
          <button
            :title="name"
            :aria-label="name"
            :class="{ active: id === section }"
            :aria-current="id === section ? 'page' : undefined"
            @click="navigate(id)"
          >
            <component :is="icon" /><span>{{ name }}</span
            ><small v-if="id === 'outreach' && state.pending">{{
              state.pending > 99 ? "99+" : state.pending
            }}</small>
          </button>
        </template>
      </nav>
      <button
        class="sidefoot"
        :title="
          state.memory === 'missing'
            ? '推荐安装云笺记忆'
            : state.memory === 'connected'
              ? '云笺已连接'
              : '运行状态'
        "
        @click="
          go(
            state.memory === 'missing' || state.memory === 'connected'
              ? 'memory'
              : 'data',
          )
        "
      >
        <i :class="['dot', state.host.enabled ? 'good' : 'warm']" /><span>{{
          !state.host.enabled
            ? "已停用"
            : state.memory === "connected"
              ? "云笺已连接"
              : state.memory === "missing"
                ? "推荐安装云笺"
                : "云栖已就绪"
        }}</span
        ><ChevronRight />
      </button>
    </aside>
    <div class="main-area">
      <div class="frame">
        <header class="top">
          <div class="row desktop">
            <button
              class="icon collapse"
              aria-label="折叠侧栏"
              @click="state.compact = !state.compact"
            >
              <PanelLeft /></button
            ><span class="pipe"></span>
            <h1>{{ title }}</h1>
          </div>
          <button class="row mobile mobile-role" @click="state.switcher = true">
            <RoleAvatar
              :label="worldTitle(current)"
              :account="current?.avatar_key"
            /><strong class="truncate">{{ worldTitle(current) }}</strong
            ><small>{{ current?.adapter }}</small
            ><ChevronDown />
          </button>
          <div class="row tools">
            <button
              class="searchbtn"
              title="搜索设置或对象"
              aria-label="全局搜索"
              @click="state.finder = true"
            >
              <Search /><span>搜索设置、用户或群聊</span><kbd>Ctrl K</kbd>
            </button>
            <button
              class="icon desktop"
              :disabled="!!state.busy"
              @click="refresh"
              title="刷新"
              aria-label="刷新"
            >
              <RefreshCw />
            </button>
            <button
              class="icon desktop"
              :title="dark ? '浅色模式' : '深色模式'"
              aria-label="切换主题"
              @click="theme"
            >
              <Sun v-if="dark" /><Moon v-else />
            </button>
            <button
              class="icon mobile"
              title="设置"
              aria-label="设置"
              @click="go('settings')"
            >
              <Settings />
            </button>
          </div>
        </header>
        <main id="main" tabindex="-1">
          <div
            class="heading row between"
            v-if="state.narrow || section === 'today'"
          >
            <div>
              <h1 v-if="state.narrow">{{ title }}</h1>
              <p class="date" v-if="section === 'today'">{{ subtitle }}</p>
            </div>
            <button
              v-if="state.narrow"
              class="icon"
              :disabled="!!state.busy"
              aria-label="刷新"
              @click="refresh"
            >
              <RefreshCw />
            </button>
          </div>
          <div v-if="!state.host.enabled" class="callout warn">
            云栖已停用。资料仍可查看，消息与额外模型调用暂停。<button
              class="link"
              @click="go('runtime')"
            >
              运行设置
            </button>
          </div>
          <div
            v-if="enabledPages.length > 1"
            class="page-tools"
            :class="{ 'picker-nav': state.narrow && enabledPages.length > 3 }"
          >
            <template v-if="state.narrow && enabledPages.length > 3">
              <button
                v-if="section === 'settings'"
                class="secondary"
                @click="go('settings')"
              >
                全部设置
              </button>
              <SearchSelect
                label="页面"
                :model-value="state.page"
                :options="pageItems"
                @update:model-value="go($event)"
              />
            </template>
            <nav v-else class="tabs" aria-label="页面导航">
              <button
                v-for="name in enabledPages"
                :key="name"
                :class="{ active: name === state.page }"
                :aria-current="name === state.page ? 'page' : undefined"
                @click="go(name)"
              >
                {{
                  name === "outreach"
                    ? "待处理"
                    : name === "settings"
                      ? "全部设置"
                      : titles[name]
                }}
              </button>
            </nav>
            <button
              v-if="section === 'outreach' && ready"
              class="secondary create-plan"
              @click="state.newPlan = true"
              aria-label="新建安排"
            >
              <Plus /><span>新建安排</span>
            </button>
            <button
              v-if="section === 'outreach' && ready && current?.delivery"
              class="secondary pausebtn"
              @click="
                pauseAll = state.host.global_pause > state.clock;
                state.pause = true;
              "
            >
              <Play v-if="paused" /><Pause v-else />{{
                paused ? "恢复" : "暂停"
              }}
            </button>
          </div>
          <Suspense :timeout="0">
            <component :is="pageView" :key="pageKey" />
            <template #fallback><div class="skeleton" /></template>
          </Suspense>
        </main>
      </div>
    </div>
    <nav class="bottom" aria-label="移动导航">
      <button
        v-for="[id, name, icon] in nav.slice(0, 5)"
        :key="id"
        :class="{ active: section === id }"
        @click="navigate(id)"
      >
        <component :is="icon" />{{ name }}
      </button>
    </nav>
    <Sheet
      v-if="state.switcher"
      center
      title="切换角色"
      @close="state.switcher = false"
    >
      <ScopePicker :model-value="state.active" @update:model-value="select" />
      <button class="link" @click="go('binding')">
        平台与人设<ChevronRight />
      </button>
    </Sheet>
    <Sheet
      v-if="state.pause"
      title="主动消息"
      center
      :sub="
        pauseAll
          ? '管理所有角色的主动消息和外部动态'
          : '仅影响 ' + worldTitle(current) + ' 的主动消息和外部动态'
      "
      @close="state.pause = false"
    >
      <label class="check"
        ><input type="checkbox" v-model="pauseAll" />对所有角色生效</label
      >
      <template
        v-if="
          (pauseAll ? state.host.global_pause : current?.pause_until || 0) >
          state.clock
        "
      >
        <p>
          暂停至
          {{
            when(
              pauseAll ? state.host.global_pause : current?.pause_until || 0,
            )
          }}。
        </p>
        <button class="primary" @click="pause(0)" :disabled="!!state.busy">
          <Play />解除这项暂停
        </button>
      </template>
      <template v-else>
        <p>
          暂停期间到期的消息不会补发。<template
            v-if="state.memory === 'connected'"
            >云笺单次跟进需要重新申请。</template
          >
        </p>
        <div class="row wrap">
          <button
            v-for="[v, label] in [
              [3600, '一小时'],
              [86400, '一天'],
              [0, '直到手动恢复'],
            ] as const"
            :key="v"
            class="secondary grow"
            :disabled="!!state.busy"
            @click="pause(v ? state.clock + v : FOREVER)"
          >
            {{ label }}
          </button>
        </div>
      </template>
    </Sheet>
    <Finder v-if="state.finder" />
    <PlanEditor v-if="state.newPlan" @close="state.newPlan = false" />
    <NoticeToast />
  </div>
</template>
