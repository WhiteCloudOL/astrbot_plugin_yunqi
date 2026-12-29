import {
  computed,
  nextTick,
  onBeforeUnmount,
  reactive,
  ref,
  shallowRef,
  watch,
} from "vue";

export type Row = Record<string, any>;
type DeliveryScope = { endpoint?: string; contact?: string };
export type World = {
  id: string;
  epoch: number;
  label: string;
  persona_name: string;
  adapter: string;
  account: string;
  platform: string;
  group_key: string;
  timezone: string;
  state: string;
  delivery: number;
  delivery_target?: DeliveryScope;
  partial_delivery?: boolean;
  pause_until: number;
  latest_pause?: number;
  pause_target?: DeliveryScope;
  revision: number;
  follow_rename: number;
  avatar_key?: string;
  channels?: Row[];
  enabled_platforms?: string[];
  bound_adapter?: string;
  sessions?: number;
  recent?: number;
};
export type Target = {
  id: string;
  profile?: boolean;
  platform: string;
  adapter: string;
  account: string;
  persona: string;
  current: boolean;
  groups: string[];
};
interface Bridge {
  ready(): Promise<{ isDark: boolean }>;
  onContext(cb: (context: { isDark: boolean }) => void): () => void;
  apiPost(endpoint: string, body: Row): Promise<Row>;
  upload(endpoint: string, file: File): Promise<Row>;
  download(endpoint: string, params: Row, filename: string): Promise<unknown>;
}
declare global {
  interface Window {
    AstrBotPluginView: Bridge;
  }
}
export const bridge = () => window.AstrBotPluginView;
export const titles: Record<string, string> = {
  today: "今天",
  outreach: "主动消息",
  policy: "主动互动设置",
  decisions: "决定记录",
  people: "用户与群聊",
  calendar: "日程与兴趣",
  journal: "日记与物品",
  persona: "角色档案",
  binding: "平台与人设",
  books: "世界书",
  learn: "表达与黑话",
  works: "创作空间",
  usage: "用量统计",
  models: "平台与会话模型",
  defaults: "全局模型",
  runtime: "运行设置",
  limits: "限额",
  prompts: "提示词",
  settings: "设置",
  messages: "消息",
  speech: "语音",
  primary: "主要用户",
  drawing: "绘图服务",
  space: "空间发布",
  privacy: "功能开关",
  data: "备份与诊断",
  memory: "云笺记忆",
};
export const globalPages = new Set([
  "binding",
  "platforms",
  "guide",
  "defaults",
  "data",
  "runtime",
  "messages",
  "speech",
  "memory",
  "settings",
  "models",
  "prompts",
  "limits",
  "policy",
  "primary",
  "privacy",
]);
export const sections: Record<string, string[]> = {
  today: ["today"],
  outreach: ["outreach", "policy", "decisions"],
  people: ["people"],
  calendar: ["calendar", "journal", "persona", "binding", "books"],
  learn: ["learn"],
  works: ["works"],
  usage: ["defaults", "models", "usage", "limits", "prompts"],
  settings: [
    "settings",
    "messages",
    "speech",
    "primary",
    "privacy",
    "runtime",
    "drawing",
    "space",
    "memory",
    "data",
  ],
};
export const state = reactive({
  page: "today",
  args: {} as Row,
  visit: 0,
  active: "",
  worlds: [] as World[],
  options: [] as Target[],
  host: {} as Row,
  loading: true,
  ready: false,
  error: "",
  clock: Math.floor(Date.now() / 1000),
  offset: 0,
  version: 0,
  planSeed: {} as Row,
  pending: 0,
  lastSync: 0,
  recentScope: "",
  recentPeople: [] as Row[],
  memory: "",
  theme: "host",
  hostDark: false,
  compact: false,
  narrow: false,
  busy: 0,
  saving: false,
  toast: "",
  alert: "",
  finder: false,
  switcher: false,
  platformEditor: false,
  pause: false,
  newPlan: false,
});
export const current = computed(() =>
  state.worlds.find((w) => w.id === state.active),
);
export const ready = computed(() => current.value?.state === "active");
export const zone = computed(
  () => current.value?.timezone || state.host.timezone || "Asia/Shanghai",
);
export const section = computed(
  () =>
    Object.keys(sections).find((s) => sections[s].includes(state.page)) ||
    "today",
);
export const dark = computed(
  () => state.theme === "dark" || (state.theme === "host" && state.hostDark),
);
export const paused = computed(
  () =>
    Math.max(current.value?.pause_until || 0, state.host.global_pause || 0) >
    state.clock,
);
export const partialPause = computed(
  () => !paused.value && (current.value?.latest_pause || 0) > state.clock,
);
export const deliveryScope = computed(() => ({
  ...current.value?.delivery_target,
  focus: "delivery",
}));
export const deliveryStatus = computed(() => {
  if (!state.host.enabled || state.host.guard || paused.value) return "已暂停";
  if (current.value?.enabled_platforms?.length === 0) return "选择平台";
  if (!current.value?.delivery) return "未启用";
  if (partialPause.value) return "部分暂停";
  return current.value.partial_delivery ? "部分开启" : "运行中";
});
export const FOREVER = 253402214400;
export function snapshot() {
  return state.active + "|" + (current.value?.epoch || 0);
}
export function worldTitle(w: World | undefined) {
  return w?.label || w?.persona_name || "选择人设";
}
export function go(page: string, args: Row = {}) {
  if (page === "platforms") {
    state.finder = state.switcher = false;
    state.platformEditor = true;
    return;
  }
  if (page === "policy" && args.id) {
    args = { ...args, level: "contact", contact: args.id };
  }

  if (!ready.value && page === "usage") page = "defaults";
  state.finder = state.switcher = false;
  if (
    state.page !== page ||
    Object.keys(args).length ||
    Object.keys(state.args).length
  ) {
    state.args = { ...args };
    state.page = page;
    state.visit++;
  }
  state.alert = "";
  nextTick(() => {
    const main = document.querySelector<HTMLElement>("#main");
    if (navigator.userActivation?.hasBeenActive)
      main?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  });
}
export function select(w: string, landing?: "guide" | "binding") {
  state.active = w;
  state.pending = 0;
  state.recentScope = "";
  state.recentPeople = [];
  state.newPlan = state.pause = false;
  state.planSeed = {};
  go(landing || (current.value?.state === "active" ? "today" : "binding"));
}
let timer = 0;
export function notice(text: string) {
  window.clearTimeout(timer);
  state.toast = text;
  timer = window.setTimeout(() => (state.toast = ""), 3100);
}
export function message(error: unknown) {
  return error instanceof Error
    ? error.message
    : typeof error === "string"
      ? error
      : "暂时无法完成，请重试。";
}
export class Passed extends Error {}
export const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x));
const inFlight = new Map<string, Promise<Row>>();
// Keep long-running model calls and cancellable previews interactive. These
// operations replace an editor, pending decision, or role when they finish.
const committing = new Set([
  "activate",
  "arrange",
  "batch_remove",
  "bind",
  "book_import",
  "bulk",
  "enqueue",
  "follow_rename",
  "forget",
  "import",
  "job_change",
  "mapping",
  "mapping_remove",
  "moment_change",
  "person_change",
  "person_undo",
  "persona_book_import",
  "phrase_review",
  "prompt_reset",
  "quota_remove",
  "remove",
  "restore",
  "rollback",
  "setup_finish",
  "transfer",
]);
export async function api(
  operation: string,
  params: Row = {},
  read = false,
): Promise<Row> {
  const key = snapshot();
  const body = clone({
    world: state.active,
    epoch: current.value?.epoch || 0,
    params,
  });
  const code = operation + JSON.stringify(body);
  if (
    state.busy &&
    !read &&
    (operation.endsWith("_save") || committing.has(operation))
  )
    state.saving = true;
  const same = read && inFlight.get(code);
  const request = same || bridge().apiPost(operation, body);
  if (read) inFlight.set(code, request);
  try {
    const result = await request;
    if (!read) inFlight.clear();
    if (key !== snapshot()) throw new Passed();
    if (result?.status === "error") throw new Error(result.message);
    return result;
  } finally {
    if (inFlight.get(code) === request) inFlight.delete(code);
  }
}
let latestSync = 0;
export async function sync(id = state.active, refresh = false) {
  const serial = ++latestSync;
  const data = await api("bootstrap", { refresh }, true).catch((error) => {
    if (serial === latestSync && !(error instanceof Passed)) state.lastSync = 0;
    throw error;
  });
  if (serial !== latestSync) return;
  state.host = data;
  state.lastSync = data.now;
  state.worlds = data.worlds;
  state.options = data.options;
  state.memory = data.memory || "";
  state.clock = data.now;
  state.offset = data.now - Math.floor(Date.now() / 1000);
  state.active =
    state.worlds.find((w) => w.id === id)?.id ||
    state.worlds.find((w) => w.state === "active")?.id ||
    state.worlds.find((w) => w.state !== "retired")?.id ||
    "";
}
export async function action(fn: () => Promise<unknown>, ok = "") {
  if (state.busy) return false;
  state.busy++;
  state.alert = "";
  state.toast = "";
  try {
    await fn();
    if (ok) notice(ok);
    return true;
  } catch (error) {
    if (!(error instanceof Passed)) {
      state.alert = message(error);
    }
    return false;
  } finally {
    state.saving = false;
    state.busy--;
  }
}
let clearFocus: (() => void) | undefined;
export function focus(id: string) {
  if (!id) return;
  nextTick(() => {
    const el = document.getElementById(id);
    if (!el || el.closest(".page-outlet[inert]")) return;
    clearFocus?.();
    for (const old of document.querySelectorAll(".targeted"))
      if (old !== el) old.classList.remove("targeted");
    if (el.tabIndex < 0 && !el.hasAttribute("tabindex")) el.tabIndex = -1;
    if (state.args.focus === id) delete state.args.focus;
    let parent: HTMLElement | null = el;
    while (parent) {
      if (parent.tagName === "DETAILS")
        (parent as HTMLDetailsElement).open = true;
      parent = parent.parentElement;
    }
    const align = () =>
      el.scrollIntoView({
        block: el.clientHeight > window.innerHeight * 0.74 ? "start" : "center",
        behavior: "instant",
      });
    align();
    // Async settings panels can finish above the target. Stop anchoring on user input.
    const outlet = el.closest(".page-outlet");
    if (outlet) {
      const input = new AbortController();
      const observer = new ResizeObserver(() => {
        if (!el.isConnected) return stop();
        const bounds = el.getBoundingClientRect();
        if (bounds.bottom < 76 || bounds.top > window.innerHeight - 90) align();
      });
      const timeout = window.setTimeout(stop, 2400);
      function stop() {
        window.clearTimeout(timeout);
        observer.disconnect();
        input.abort();
        clearFocus = undefined;
      }
      clearFocus = stop;
      for (const type of ["wheel", "pointerdown", "touchstart", "keydown"])
        window.addEventListener(type, stop, {
          passive: true,
          capture: true,
          signal: input.signal,
        });
      // The outlet is display: contents. Watch its actual layout boxes, including
      // siblings above the result that may still be loading their settings.
      if (outlet.parentElement) observer.observe(outlet.parentElement);
      for (const child of outlet.children) {
        if (child instanceof HTMLElement) observer.observe(child);
      }
      observer.observe(el);
    }
    if (!document.querySelector("dialog[open]") || el.closest("dialog[open]"))
      el.focus({ preventScroll: true });
    el.classList.add("targeted");
    window.setTimeout(() => el.classList.remove("targeted"), 2400);
  });
}
export function useLoad(
  task: () => Promise<Row>,
  deps: () => unknown = () => null,
  delay = 0,
) {
  const data = shallowRef<Row>();
  const error = ref(""),
    loading = ref(false);
  let seq = 0,
    timer = 0,
    accepted = -1;
  function reload(soft = true) {
    const id = ++seq;
    window.clearTimeout(timer);
    if (!soft) data.value = undefined;
    error.value = "";
    loading.value = true;
    timer = window.setTimeout(
      async () => {
        try {
          const result = await task();
          if (id === seq) {
            data.value = result;
            if (state.args.focus) focus(state.args.focus);
          }
        } catch (ex) {
          if (id === seq && !(ex instanceof Passed)) {
            error.value = message(ex);
            if (soft && data.value) state.alert = error.value;
          }
        } finally {
          if (id === seq) loading.value = false;
        }
      },
      soft ? 0 : delay,
    );
  }
  // A write returning the complete detail already contains its new revision.
  // Publish it before edits resume and invalidate older reads of this view.
  function accept(value: Row) {
    seq++;
    window.clearTimeout(timer);
    error.value = "";
    loading.value = false;
    data.value = value;
    accepted = ++state.version;
  }
  // Other views revalidate in place. A new scope always needs its own snapshot.
  watch(
    () => [state.version, JSON.stringify(deps())] as const,
    (next, previous) => {
      const sameScope = !!previous && next[1] === previous[1];
      if (!sameScope || next[0] !== accepted) reload(sameScope);
    },
    { immediate: true },
  );
  onBeforeUnmount(() => {
    seq++;
    window.clearTimeout(timer);
  });
  return { data, loading, error, reload, accept };
}
export function useList(
  op: string | (() => string),
  params: () => Row = () => ({}),
  delay = 120,
  enabled: () => boolean = () => true,
) {
  const rows = shallowRef<Row[]>([]),
    platforms = shallowRef<Row[]>([]),
    summary = shallowRef<Row>({}),
    end = ref(""),
    search = ref(""),
    loading = ref(false),
    error = ref("");
  let seq = 0,
    timer = 0;
  function load(more = false, quiet = true) {
    if (more && (!end.value || loading.value)) return;
    const id = ++seq;
    window.clearTimeout(timer);
    if (!more && !quiet) {
      rows.value = [];
      end.value = "";
    }
    error.value = "";
    loading.value = enabled();
    if (!loading.value) return;
    timer = window.setTimeout(
      async () => {
        try {
          const operation = typeof op === "string" ? op : op();
          const query: Row = { q: search.value.trim(), ...params() };
          const wanted = !more && quiet ? rows.value.length : 0;
          if (wanted > (query.limit || 24)) query.limit = Math.min(60, wanted);
          const items = more ? [...rows.value] : [];
          const keys = new Set(items.map((x) => x.id).filter(Boolean));
          const cursors = new Set<string>();
          let after = more ? end.value : "";
          let first: Row | undefined;
          // The server caps a page at 60. Refresh the loaded window atomically,
          // keeping its last cursor so the next page still follows the visible rows.
          do {
            cursors.add(after);
            const page = await api(operation, { ...query, after }, true);
            if (seq !== id) return;
            first ??= page;
            for (const item of page.items) {
              if (item.id && keys.has(item.id)) continue;
              if (item.id) keys.add(item.id);
              items.push(item);
            }
            after = page.next;
            if (
              !after ||
              items.length >= wanted ||
              !page.items.length ||
              cursors.has(after)
            )
              break;
            query.limit = Math.min(60, wanted - items.length);
          } while (true);
          platforms.value = first.platforms || [];
          summary.value = first.summary || {};
          rows.value = items;
          end.value = after;
        } catch (ex) {
          if (id === seq && !(ex instanceof Passed)) error.value = message(ex);
        } finally {
          if (id === seq) loading.value = false;
        }
      },
      more || quiet ? 0 : delay,
    );
  }
  watch(
    () =>
      [
        state.version,
        JSON.stringify([
          search.value,
          params(),
          typeof op === "string" ? op : op(),
          enabled(),
        ]),
      ] as const,
    (next, previous) => load(false, !!previous && next[1] === previous[1]),
    { immediate: true },
  );
  onBeforeUnmount(() => {
    seq++;
    window.clearTimeout(timer);
  });
  return reactive({
    rows,
    platforms,
    summary,
    end,
    search,
    loading,
    error,
    load,
  });
}

// Restoring an inherited value can change insertion order without changing a setting.
function sameDraft(current: unknown, stored: unknown): boolean {
  if (current === stored) return true;
  if (
    !current ||
    !stored ||
    typeof current !== "object" ||
    typeof stored !== "object"
  )
    return false;
  if (Array.isArray(current) || Array.isArray(stored))
    return (
      Array.isArray(current) &&
      Array.isArray(stored) &&
      current.length === stored.length &&
      current.every((item, i) => sameDraft(item, stored[i]))
    );
  for (const key of Object.keys(current))
    if (!sameDraft((current as Row)[key], (stored as Row)[key])) return false;
  return Object.keys(stored).every((key) => Object.hasOwn(current, key));
}

const drafts = new Map<string, Row>();
const openDrafts = new Set<() => boolean>();
export function useDraftWarning(pending: () => boolean) {
  openDrafts.add(pending);
  onBeforeUnmount(() => openDrafts.delete(pending));
}
export function warnDrafts(event: BeforeUnloadEvent) {
  if (!drafts.size && !Array.from(openDrafts).some((dirty) => dirty())) return;
  event.preventDefault();
  event.returnValue = true;
}
export function useDraft() {
  const original = shallowRef<Row>({}),
    form = ref<Row>({}),
    key = ref(""),
    restored = ref(false);
  const dirty = computed(() => !sameDraft(form.value, original.value));
  function retain() {
    if (!key.value) return;
    if (dirty.value) drafts.set(key.value, clone(form.value));
    else drafts.delete(key.value);
    if (drafts.size > 36) drafts.delete(drafts.keys().next().value!);
  }
  function open(id: string, value: Row, fresh = false) {
    retain();
    key.value = snapshot() + "|" + id;
    original.value = clone(value);
    restored.value = !fresh && drafts.has(key.value);
    form.value = clone(restored.value ? drafts.get(key.value)! : value);
    drafts.delete(key.value);
  }
  function discard() {
    if (key.value) drafts.delete(key.value);
    original.value = clone(form.value);
    restored.value = false;
  }
  useDraftWarning(() => !!key.value && dirty.value);
  onBeforeUnmount(retain);
  return reactive({ form, original, dirty, open, discard, restored, retain });
}
export function clearDrafts(prefix = "") {
  if (!prefix) return drafts.clear();
  const currentPrefix = snapshot() + "|" + prefix;
  for (const key of drafts.keys()) {
    if (key.startsWith(currentPrefix)) drafts.delete(key);
  }
}
const formats = new Map<string, Intl.DateTimeFormat>();
export function local(sec: number, z = zone.value) {
  if (!sec) return "";
  if (!formats.has(z))
    formats.set(
      z,
      new Intl.DateTimeFormat("sv-SE", {
        timeZone: z,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      }),
    );
  return formats
    .get(z)!
    .format(new Date(sec * 1000))
    .replace(" ", "T");
}
export function stamp(text: string, z = zone.value) {
  if (!text) return 0;
  const iso = text.includes("T") ? text.slice(0, 16) : text + "T00:00";
  const want = Date.parse(iso + ":00Z");
  if (!Number.isFinite(want)) throw new Error("日期或时间无效");
  let result = want;
  for (let i = 0; i < 3; i++) {
    const seen = local(result / 1000, z);
    if (seen === iso) return result / 1000;
    result += want - Date.parse(seen + ":00Z");
  }
  throw new Error("当前时区不存在这个时间，请调整。");
}
export const day = (sec = state.clock, z = zone.value) =>
  local(sec, z).slice(0, 10);
export function shift(date: string, n: number) {
  return new Date(Date.parse(date + "T12:00Z") + n * 86400000)
    .toISOString()
    .slice(0, 10);
}
export function time(sec: number, z = zone.value) {
  return sec ? local(sec, z).slice(-5) : "—";
}
export function when(sec: number, z = zone.value) {
  if (!sec) return "未设置";
  if (sec >= FOREVER) return "长期";
  const d = day(sec, z),
    today = day(state.clock, z);
  return (
    (d === today
      ? "今天"
      : d === shift(today, 1)
        ? "明天"
        : d === shift(today, -1)
          ? "昨天"
          : d.slice(5).replace("-", "月") + "日") +
    " " +
    time(sec, z)
  );
}
export const zoneName = (z = zone.value) =>
  (
    ({
      "Asia/Shanghai": "上海时间",
      "Asia/Tokyo": "东京时间",
      "Asia/Hong_Kong": "香港时间",
      "Asia/Taipei": "台北时间",
      "America/New_York": "纽约时间",
      "Europe/London": "伦敦时间",
      UTC: "世界协调时",
    }) as Record<string, string>
  )[z] || z;
export const amount = (n?: number | null) =>
  n == null ? "—" : n.toLocaleString("zh-CN", { maximumFractionDigits: 3 });
export const percent = (n?: number | null) =>
  n == null ? "未知" : (100 * n).toFixed(1) + "%";
export const pick = (r: Row, keys: string[]) =>
  Object.fromEntries(
    keys.filter((k) => r[k] !== undefined).map((k) => [k, r[k]]),
  );
export async function exportFile(kind: string, extra: Row = {}) {
  const x = await api("export", {
    kind,
    revision: current.value?.revision,
    confirm: true,
    ...extra,
  });
  await bridge().download("file", { token: x.token }, x.name);
}
