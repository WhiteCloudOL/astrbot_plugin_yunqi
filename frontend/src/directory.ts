import { computed, ref, shallowRef, watch, type Ref } from "vue";
import { api, current, snapshot, state, type Row } from "./state";

type Listener = (data: Row) => void;
type Lookup = {
  id: string;
  operation: string;
  listeners: Set<Listener>;
  running: boolean;
};
const queue = new Map<string, Lookup>();
const recent = new Map<string, { data: Row; until: number }>();
let loading = 0;

// Limit bridge traffic independently of backend rate limits. Scrolled-away
// rows leave the queue before a request starts.
function run() {
  for (const [key, job] of queue) {
    if (loading >= 3) break;
    if (job.running || !job.listeners.size) continue;
    job.running = true;
    loading++;
    api(job.operation, { id: job.id }, true)
      .catch(() => ({}))
      .then((data) => {
        if (!job.listeners.size) return;
        recent.set(key, { data, until: Date.now() + 30000 });
        if (recent.size > 96) recent.delete(recent.keys().next().value!);
        job.listeners.forEach((notify) => notify(data));
      })
      .finally(() => {
        queue.delete(key);
        loading--;
        run();
      });
  }
}

watch(
  () => [snapshot(), state.version, state.host.enabled, current.value?.state],
  () => recent.clear(),
  { flush: "sync" },
);

export function useDirectory(
  row: () => Row | null | undefined,
  options: { source?: () => boolean; detail?: boolean } = {},
) {
  const anchor = shallowRef<HTMLElement>();
  const visible = ref(!!options.detail);
  const onebot = computed(
    () => (row()?.platform || current.value?.platform) === "aiocqhttp",
  );
  const key = computed(() => {
    const person = row();
    if (
      !person?.id ||
      options.source?.() ||
      !onebot.value ||
      !state.host.enabled ||
      current.value?.state !== "active"
    )
      return "";
    return JSON.stringify([
      snapshot(),
      state.version,
      person.adapter,
      person.id,
      person.revision,
    ]);
  });
  if (!options.detail)
    watch(anchor, (el, _, cleanup) => {
      if (!el || typeof IntersectionObserver === "undefined") {
        visible.value = !!el;
        return;
      }
      const observer = new IntersectionObserver(
        ([record]) => (visible.value = record.isIntersecting),
        { rootMargin: "64px" },
      );
      observer.observe(el);
      cleanup(() => observer.disconnect());
    });
  const entry = useLookup(
    "directory",
    key,
    () => row()?.id,
    visible,
    !!options.detail,
  );
  const info = computed(() => {
    const person = row() || {};
    const { card, nickname, group, avatar } = entry.value;
    const remark = person.profile?.label || person.remark;
    const platformName = person.kind === "group" ? group : card || nickname;
    const usable = (value: string) =>
      onebot.value && /^(?:\d+|N\/A|(?:用户|群聊) · ••\d+)$/i.test(value)
        ? ""
        : value;
    const local = usable(person.display || person.label || person.name || "");
    const groupName =
      person.group_remark || group || usable(person.group || "");
    return {
      avatar,
      remark,
      card,
      nickname,
      group,
      groupName: groupName || "未命名群聊",
      title:
        remark ||
        platformName ||
        local ||
        (person.kind === "group" ? "未命名群聊" : "暂未获取昵称"),
      platformName: platformName || usable(person.display || ""),
      onebot: onebot.value,
    };
  });
  return { anchor, info };
}

export function usePlatformAvatar(account: () => string | undefined) {
  const key = computed(() =>
    state.host.enabled && account()
      ? JSON.stringify(["own_avatar", snapshot(), state.version, account()])
      : "",
  );
  return useLookup("own_avatar", key, account, ref(true), true);
}

function useLookup(
  operation: string,
  key: Ref<string>,
  subject: () => string | undefined,
  visible: Ref<boolean>,
  immediate: boolean,
) {
  const entry = shallowRef<Row>({});
  watch(
    [key, visible],
    ([token, shown], [old], cleanup) => {
      if (old !== token) entry.value = {};
      if (!token || !shown) return;
      const cached = recent.get(token);
      if (cached && cached.until > Date.now()) {
        entry.value = cached.data;
        return;
      }
      const receive: Listener = (data) => {
        if (key.value === token) entry.value = data;
      };
      const timer = window.setTimeout(
        () => {
          let job = queue.get(token);
          if (!job) {
            const id = subject();
            if (!id) return;
            job = { id, operation, listeners: new Set(), running: false };
            queue.set(token, job);
          }
          job.listeners.add(receive);
          run();
        },
        immediate ? 0 : 100,
      );
      cleanup(() => {
        window.clearTimeout(timer);
        const job = queue.get(token);
        job?.listeners.delete(receive);
        if (job && !job.running && !job.listeners.size) queue.delete(token);
      });
    },
    { immediate: true, flush: "sync" },
  );
  return entry;
}
