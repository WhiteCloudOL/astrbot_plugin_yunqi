<script setup lang="ts">
import {
  computed,
  defineAsyncComponent,
  onMounted,
  onUnmounted,
  ref,
  watchEffect,
  watch,
  type Component,
} from "vue";
import {
  CalendarDays,
  ArrowRight,
  Clock3,
  ClipboardList,
  NotepadText,
  Languages,
  UserRoundCog,
  AudioLines,
  CalendarRange,
  MessageCircleHeart,
  MessageCircleMore,
  Users,
  Sparkles,
  Images,
  BookOpenText,
  ChartNoAxesColumn,
  Settings,
  SlidersHorizontal,
  Layers3,
  Palette,
  NotebookText,
  Database,
  PanelLeft,
  ChevronRight,
  ChevronDown,
  Ellipsis,
  Pause,
  Play,
  Plus,
} from "@lucide/vue";
import {
  state,
  snapshot,
  warnDrafts,
  type Row,
  ready,
  api,
  current,
  bridge,
  worldTitle,
  globalPages,
  focus,
  sync,
  action,
  section,
  dark,
  sections,
  titles,
  go,
  select,
  paused,
  partialPause,
  deliveryScope,
  deliveryStatus,
  zoneName,
  message,
  local,
} from "./state";
import WorkbenchBar from "./ui/WorkbenchBar.vue";
import AudienceLabel from "./components/AudienceLabel.vue";
import SearchSelect from "./components/SearchSelect.vue";
import ScopePicker from "./components/ScopePicker.vue";
const SetupGuide = defineAsyncComponent(() => import("./pages/SetupGuide.vue"));
const PlatformManager = defineAsyncComponent(
  () => import("./components/PlatformManager.vue"),
);
import DiscoveryStatus from "./components/DiscoveryStatus.vue";
import Feedback from "./components/Feedback.vue";
import Sheet from "./components/Sheet.vue";
import NoticeToast from "./components/NoticeToast.vue";
import RoleAvatar from "./components/RoleAvatar.vue";
import Today from "./pages/Today.vue";
const PauseDelivery = defineAsyncComponent(
  () => import("./components/PauseDelivery.vue"),
);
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
  ["today", "今天", CalendarDays],
  ["outreach", "主动消息", MessageCircleMore],
  ["people", "用户与群聊", Users],
  ["calendar", "角色", Sparkles],
  ["works", "创作空间", Images],
  ["learn", "表达与黑话", BookOpenText],
  ["usage", "模型与用量", ChartNoAxesColumn],
  ["settings", "设置", Settings],
] as const;
const sideItems = [
  nav[0],
  nav[1],
  nav[2],
  nav[7],
  nav[3],
  nav[4],
  nav[5],
  nav[6],
];
const sectionIcons: Record<string, Component> = {
  settings: Settings,
  privacy: SlidersHorizontal,
  runtime: Layers3,
  drawing: Palette,
  space: Images,
  memory: NotebookText,
  data: Database,
  messages: MessageCircleMore,
  speech: AudioLines,
  primary: Users,
  outreach: Clock3,
  policy: MessageCircleHeart,
  decisions: ClipboardList,
  calendar: CalendarRange,
  journal: BookOpenText,
  persona: UserRoundCog,
  binding: Users,
  books: NotepadText,
  defaults: Sparkles,
  models: UserRoundCog,
  usage: ChartNoAxesColumn,
  limits: Clock3,
  prompts: Languages,
};
const people = computed(() =>
  ready.value && state.recentScope === snapshot() ? state.recentPeople : [],
);
watch(
  () => state.version,
  async (_, __, onCleanup) => {
    if (!ready.value || state.page === "today" || !people.value.length) return;
    let live = true;
    onCleanup(() => {
      live = false;
    });
    try {
      const result = await api("people", { kind: "target", limit: 4 }, true);
      if (live) state.recentPeople = result.items || [];
    } catch {
      if (live) state.recentPeople = [];
    }
  },
);
function showPerson(person: Row) {
  go("people", { id: person.id, adapter: person.adapter });
}
const firstRun = computed(
  () => state.host.guide === "new" || state.page === "guide",
);
const accessible = (page: string) => ready.value || globalPages.has(page);
const enabledPages = computed(() => sections[section.value].filter(accessible));
const compactPicker = computed(
  () =>
    state.narrow &&
    enabledPages.value.length > 3 &&
    section.value !== "settings",
);
const pageItems = computed(() =>
  enabledPages.value.map((value) => ({ value, title: titles[value] })),
);
const shortTitles: Record<string, string> = {
  settings: "全部设置",
  outreach: "待发队列与历史",
};
const pageView = computed(() => {
  if (state.page === "binding") return views.binding;
  if (!accessible(state.page)) return DiscoveryStatus;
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
const title = computed(() =>
  section.value === "settings"
    ? "设置中心"
    : nav.find((i) => i[0] === section.value)?.[1] || "云栖",
);

const subtitle = computed(() => {
  const d = local(state.clock);
  return (
    Number(d.slice(5, 7)) +
    "月" +
    Number(d.slice(8, 10)) +
    "日 星期" +
    "日一二三四五六"[new Date(d.slice(0, 10) + "T12:00:00Z").getUTCDay()]
  );
});
const updating = ref(false);
const switching = ref(false);
function pageReady() {
  switching.value = false;
  if (state.args.focus) focus(state.args.focus);
}
const pageKey = computed(() =>
  [state.active, current.value?.epoch, state.page, state.visit].join(":"),
);
const mobileMenu = ref(false);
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
    !firstRun.value &&
    !state.platformEditor &&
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
  if (e.isComposing || firstRun.value || state.saving) return;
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
  document.title =
    (firstRun.value ? "配置向导" : titles[state.page] || "今天") + " · 云栖";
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
  window.addEventListener("beforeunload", warnDrafts);
  document.addEventListener("visibilitychange", tick);
  interval = window.setInterval(tick, 15000);
  init();
});
onUnmounted(() => {
  off?.();
  window.removeEventListener("resize", size);
  window.removeEventListener("keydown", keydown);
  window.removeEventListener("beforeunload", warnDrafts);
  document.removeEventListener("visibilitychange", tick);
  clearInterval(interval);
});
async function refresh() {
  updating.value = true;
  try {
    await action(async () => {
      await sync(state.active, true);
      state.version++;
    }, "已刷新");
  } finally {
    updating.value = false;
  }
}
</script>
<template>
  <div v-if="state.loading || state.error" class="initial">
    <div class="brandmark">
      <img src="../../logo.png" alt="" />云栖 <span>Yunqi</span>
    </div>
    <Feedback :loading="state.loading" :error="state.error" @retry="init" />
  </div>
  <Suspense v-else-if="firstRun"
    ><SetupGuide /><template #fallback
      ><div class="initial"><div class="skeleton" /></div></template
  ></Suspense>
  <div
    v-else
    class="workspace"
    :class="{ compact: state.compact }"
    :inert="state.saving"
    :aria-busy="state.saving"
  >
    <WorkbenchBar
      title="云栖"
      name="Yunqi"
      home-label="云栖 Yunqi 首页"
      search-label="全局搜索"
      search-text="搜索设置、联系人"
      refresh-label="刷新"
      theme-label="切换主题"
      :dark="dark"
      :busy="!!state.busy"
      :connected="!!state.lastSync"
      :reading="updating"
      @home="go('today')"
      @find="state.finder = true"
      @refresh="refresh"
      @theme="theme"
    >
      <UiButton
        class="switch role-chip"
        @click="state.switcher = true"
        title="切换角色"
        id="role-switch"
        aria-label="切换角色"
        aria-labelledby="role-switch role-status"
      >
        <RoleAvatar
          :label="worldTitle(current)"
          :account="current?.avatar_key"
        />
        <span id="role-status"
          ><strong>{{ worldTitle(current) }}</strong
          ><small>{{
            current
              ? (current.enabled_platforms?.length ??
                  current.channels?.length ??
                  0) +
                " 平台 " +
                (current.sessions || 0) +
                " 会话"
              : "平台与人设"
          }}</small></span
        >
        <ChevronDown />
      </UiButton>
    </WorkbenchBar>
    <div class="desk-layout">
      <aside class="sidenav" aria-label="应用导航">
        <div class="rail-caption rail-start">
          <span>工作台</span>
          <UiButton
            class="rail-collapse"
            :title="state.compact ? '展开侧栏' : '折叠侧栏'"
            :aria-label="state.compact ? '展开侧栏' : '折叠侧栏'"
            @click="state.compact = !state.compact"
            ><PanelLeft
          /></UiButton>
        </div>
        <nav v-rail aria-label="主导航">
          <template v-for="[id, name, icon] in sideItems" :key="id">
            <div v-if="id === 'calendar'" class="rail-caption">角色与工具</div>
            <UiButton
              :title="name"
              :aria-label="
                id === 'outreach' && state.pending
                  ? name +
                    ' ' +
                    (state.pending > 99 ? '99+' : state.pending) +
                    ' 条待发'
                  : name
              "
              :class="{ active: id === section }"
              :aria-current="id === section ? 'page' : undefined"
              @click="navigate(id)"
            >
              <component :is="icon" /><span>{{ name }}</span
              ><small v-if="id === 'outreach' && state.pending">{{
                state.pending > 99 ? "99+" : state.pending
              }}</small>
            </UiButton>
          </template>
        </nav>
        <section
          v-if="people.length"
          class="side-people"
          aria-label="快捷联系人"
        >
          <UiButton
            class="rail-caption"
            @click="go('people')"
            title="全部用户与群聊"
            >快捷联系人<ArrowRight
          /></UiButton>
          <UiButton
            v-for="person in people"
            :key="person.id"
            class="short-person"
            :class="{
              viewing: state.page === 'people' && state.args.id === person.id,
            }"
            @click="showPerson(person)"
          >
            <AudienceLabel :person="person" v-slot="{ info }">
              <span class="truncate">{{ info.title }}</span>
            </AudienceLabel>
            <small v-if="person.kind === 'group'">群</small>
          </UiButton>
        </section>
        <UiButton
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
        </UiButton>
      </aside>
      <div class="main-area">
        <div class="frame">
          <main id="main" tabindex="-1">
            <div
              class="heading row between"
              :class="{ 'heading-action': section === 'outreach' }"
            >
              <h1 class="view-title">{{ title }}</h1>
              <div
                v-if="section === 'today'"
                class="date"
                :title="local(state.clock).slice(11) + ' · ' + zoneName()"
              >
                <CalendarDays />{{ subtitle }}
                <span
                  >{{ local(state.clock).slice(11) }} · {{ zoneName() }}</span
                >
              </div>
              <div
                class="plan-actions row"
                v-if="section === 'outreach' && ready"
              >
                <UiButton
                  class="pausebtn"
                  :class="{
                    running:
                      deliveryStatus === '运行中' ||
                      deliveryStatus === '部分开启',
                  }"
                  :title="
                    !state.host.enabled || state.host.guard
                      ? '查看暂停原因'
                      : deliveryStatus === '选择平台'
                        ? '启用平台'
                        : paused || partialPause
                          ? '管理暂停或恢复'
                          : current?.delivery
                            ? '暂停主动消息'
                            : '主动互动设置'
                  "
                  @click="
                    () => {
                      if (!state.host.enabled || state.host.guard)
                        return go('runtime');
                      if (deliveryStatus === '选择平台') return go('platforms');
                      if (!current?.delivery && !paused)
                        return go('policy', deliveryScope);
                      state.pause = true;
                    }
                  "
                >
                  <Play v-if="paused || !current?.delivery" /><Pause v-else />{{
                    deliveryStatus
                  }}
                  <span
                    v-if="
                      deliveryStatus === '运行中' ||
                      deliveryStatus === '部分开启'
                    "
                  >
                    · 暂停全部</span
                  >
                  <span
                    v-else-if="
                      partialPause && !state.host.guard && state.host.enabled
                    "
                  >
                    · 管理暂停</span
                  >
                </UiButton>
                <UiButton
                  class="primary create-plan"
                  @click="state.newPlan = true"
                  aria-label="新建安排"
                >
                  <Plus />新建安排
                </UiButton>
              </div>
            </div>
            <div v-if="!state.host.enabled" class="callout warn">
              云栖已停用。资料仍可查看，消息与额外模型调用暂停。<UiButton
                class="link"
                @click="go('runtime')"
              >
                运行设置
              </UiButton>
            </div>
            <div
              v-if="enabledPages.length > 1"
              class="page-tools"
              :class="{
                'picker-nav': compactPicker,
                'settings-nav': section === 'settings',
                'outreach-nav': section === 'outreach',
              }"
            >
              <template v-if="compactPicker">
                <SearchSelect
                  label="页面"
                  placeholder="选择页面"
                  :model-value="state.page"
                  :options="pageItems"
                  @update:model-value="go($event)"
                />
              </template>
              <nav v-rail v-else class="tabs" aria-label="页面导航">
                <UiButton
                  v-for="name in enabledPages"
                  :key="name"
                  :class="{ active: name === state.page }"
                  :aria-current="name === state.page ? 'page' : undefined"
                  @click="go(name)"
                >
                  <component
                    v-if="sectionIcons[name]"
                    :is="sectionIcons[name]"
                  />{{ shortTitles[name] || titles[name] }}
                </UiButton>
              </nav>
            </div>
            <div class="page-outlet" :inert="switching" :aria-busy="switching">
              <Suspense @pending="switching = true" @resolve="pageReady">
                <component :is="pageView" :key="pageKey" />
                <template #fallback><div class="skeleton" /></template>
              </Suspense>
            </div>
          </main>
        </div>
      </div>
    </div>
    <nav v-rail class="bottom" aria-label="移动导航">
      <UiButton
        v-for="[id, name, icon] in sideItems.slice(0, 4)"
        :key="id"
        :class="{ active: section === id }"
        :aria-current="section === id ? 'page' : undefined"
        @click="navigate(id)"
      >
        <component :is="icon" />{{ name }}
      </UiButton>
      <UiButton
        :class="{ active: sideItems.slice(4).some(([id]) => id === section) }"
        aria-label="更多页面"
        :aria-expanded="mobileMenu"
        @click="mobileMenu = true"
        ><Ellipsis />更多</UiButton
      >
    </nav>
    <Sheet
      v-if="mobileMenu"
      center
      title="更多页面"
      @close="mobileMenu = false"
    >
      <div class="more-pages">
        <UiButton
          v-for="[id, name, icon] in sideItems.slice(4)"
          :key="id"
          :aria-current="section === id ? 'page' : undefined"
          @click="
            mobileMenu = false;
            navigate(id);
          "
          ><component :is="icon" />{{ name }}</UiButton
        >
      </div>
    </Sheet>
    <Sheet
      v-if="state.switcher"
      center
      title="切换角色"
      @close="state.switcher = false"
    >
      <ScopePicker :model-value="state.active" @update:model-value="select" />
      <UiButton class="link" @click="go('platforms')"
        >启用平台<ChevronRight
      /></UiButton>
      <UiButton class="link" @click="go('binding')">
        平台与人设<ChevronRight />
      </UiButton>
    </Sheet>
    <PauseDelivery v-if="state.pause" />
    <PlatformManager v-if="state.platformEditor" />
    <Finder v-if="state.finder" />
    <PlanEditor v-if="state.newPlan" @close="state.newPlan = false" />
    <NoticeToast />
  </div>
</template>

<style scoped>
.page-tools.settings-nav {
  container: settings-nav / inline-size;
}
.settings-nav > nav.tabs {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr)) minmax(105px, 1fr);
  gap: 4px;
  width: 100%;
  padding: 6px;
  border-radius: 22px;
  overflow: visible;
}
.settings-nav > .tabs button {
  min-width: 0;
  padding-inline: 3px;
  min-height: 39px;
  gap: 6px;
}
@container settings-nav (min-width: 990px) {
  .settings-nav > nav.tabs {
    grid-template-columns: repeat(9, minmax(0, 1fr)) minmax(105px, 1fr);
    border-radius: 999px;
  }
  .settings-nav > .tabs button {
    font-size: 14px;
  }
}
@container settings-nav (max-width: 545px) {
  .settings-nav > nav.tabs {
    grid-template-columns: repeat(4, minmax(0, 1fr)) minmax(64px, 1fr);
    gap: 2px;
    padding: 4px;
    border-radius: 18px;
  }
  .settings-nav > .tabs button {
    font-size: clamp(12px, 3.45cqi, 14px);
    min-height: 38px;
    padding: 4px 0;
    gap: 3px;
  }
  .settings-nav > .tabs button svg {
    display: none;
  }
}
@container settings-nav (max-width: 285px) {
  .settings-nav > nav.tabs {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
</style>
