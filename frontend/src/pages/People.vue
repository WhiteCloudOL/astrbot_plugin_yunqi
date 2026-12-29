<script setup lang="ts">
import DialogRow from "../components/DialogRow.vue";
import Closeness from "../components/Closeness.vue";
import ContactProfileField from "../components/ContactProfileField.vue";
import SearchSelect from "../components/SearchSelect.vue";
import HelpTip from "../components/HelpTip.vue";
import OutputLinks from "../components/OutputLinks.vue";
import DrawingQuotaField from "../components/DrawingQuotaField.vue";
import ResetButton from "../components/ResetButton.vue";
import {
  capabilities,
  contactChanges,
  contactDraft,
  same,
} from "../contactPolicy";
import {
  ref,
  computed,
  watch,
  nextTick,
  defineAsyncComponent,
  onBeforeUnmount,
} from "vue";
import {
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  AtSign,
  Check,
  CalendarClock,
  ListFilter,
  IdCard,
  MessagesSquare,
  Paintbrush,
  Tags as TopicTags,
  Heart,
  Settings2,
  ShieldCheck,
  Users,
  Star,
  Lock,
  CalendarPlus,
  Pause,
  Play,
  Clock3,
  CircleCheck,
  History,
  ListChecks,
  Trash2,
  PencilLine,
  Square,
  SquareCheck,
} from "@lucide/vue";
import {
  state,
  go,
  api,
  action,
  useLoad,
  useList,
  useDraft,
  pick,
  clearDrafts,
  focus,
  when,
  FOREVER,
  type Row,
} from "../state";
import { kinds, permissions, places, shortReason } from "../labels";
import { useDirectory } from "../directory";
import Filter from "../components/Filter.vue";
import Feedback from "../components/Feedback.vue";
import More from "../components/More.vue";
import Sheet from "../components/Sheet.vue";
import Tags from "../components/Tags.vue";
import Avatar from "../components/Avatar.vue";
import DateField from "../components/DateField.vue";
import DraftActions from "../components/DraftActions.vue";
import AudienceLabel from "../components/AudienceLabel.vue";
import Permissions from "../components/Permissions.vue";
import PolicyCapabilities from "../components/PolicyCapabilities.vue";
import RecentDialogue from "../components/RecentDialogue.vue";
import Toggle from "../components/Toggle.vue";
const Bulk = defineAsyncComponent(() => import("../components/Bulk.vue"));
const Suggest = defineAsyncComponent(() => import("../components/Suggest.vue"));
const PolicyEditor = defineAsyncComponent(
  () => import("../components/PolicyEditor.vue"),
);
const props = defineProps<{
  contact?: string;
  initialTab?: "policy" | "access";
}>();
const embedded = computed(() => props.contact !== undefined);
const tab = ref(
  embedded.value
    ? props.initialTab || "policy"
    : state.args.focus === "address"
      ? "address"
      : state.args.tab || "profile",
);
const kind = ref(state.args.kind || ""),
  group = ref(state.args.group || ""),
  adapter = ref<string>(state.args.adapter || ""),
  modified = ref(false);
const expandFilters = ref(false);
const filters = [
  { key: "", label: "全部" },
  { key: "private", label: "私聊" },
  { key: "group", label: "群聊" },
  { key: "member", label: "群成员" },
];
function clearFilters() {
  list.search = "";
  modified.value = false;
  if (!group.value) {
    adapter.value = "";
    kind.value = "";
  }
}
function moveSelection(event: KeyboardEvent) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  const options = Array.from(
    (event.currentTarget as HTMLElement).querySelectorAll<HTMLButtonElement>(
      "button:not(:disabled)",
    ),
  );
  const selected = options.indexOf(event.target as HTMLButtonElement);
  if (selected < 0) return;
  event.preventDefault();
  const index =
    event.key === "Home"
      ? 0
      : event.key === "End"
        ? options.length - 1
        : (selected + (event.key === "ArrowRight" ? 1 : -1) + options.length) %
          options.length;
  options[index].focus();
  options[index].click();
}
const list = useList(
  "people",
  () => ({
    kind: kind.value,
    group: group.value,
    adapter: adapter.value,
    modified: modified.value,
  }),
  120,
  () => !embedded.value,
);
const platformNames: Record<string, string> = {
  aiocqhttp: "QQ",
  qq_official: "QQ 官方",
  qq_official_webhook: "QQ 官方",
  lark: "飞书",
  telegram: "Telegram",
  discord: "Discord",
  wecom: "企业微信",
};
function channel(row: Row) {
  const name = platformNames[row.platform] || row.platform || "";
  if (name && row.adapter?.startsWith(name + " ")) return row.adapter;
  return (
    [name, name === row.adapter ? "" : row.adapter]
      .filter(Boolean)
      .join(" · ") || "其他平台"
  );
}
const sections = computed(() => {
  const groups = new Map<string, { name: string; rows: Row[] }>();
  for (const row of list.rows) {
    const key = row.adapter || row.platform || "";
    if (!groups.has(key)) groups.set(key, { name: channel(row), rows: [] });
    groups.get(key)!.rows.push(row);
  }
  return [...groups.values()];
});
const editor = ref<HTMLElement>();
const id = ref<string>(props.contact ?? state.args.id ?? ""),
  mode = ref(""),
  pos = ref(0);
const check = ref(false),
  checked = ref<Row[]>([]);
const checkedIds = computed(() => new Set(checked.value.map((v) => v.id)));
const maxBatch = 50;
const end = ref<number | null>(null);
const current = useLoad(
  async () => (id.value ? api("person", { id: id.value }, true) : {}),
  () => id.value,
);
const person = computed(() =>
  current.data.value?.id === id.value ? current.data.value : null,
);
const relatedOpen = ref(false);
const related = useList(
  "people",
  () => ({ contact: id.value }),
  120,
  () => relatedOpen.value && !!id.value,
);
function openRelated() {
  related.search = "";
  relatedOpen.value = true;
}
function jumpRelated(linked: Row) {
  relatedOpen.value = false;
  go("people", {
    id: linked.id,
    kind: linked.kind,
    group: linked.kind === "member" ? linked.audience : "",
    groupLabel: linked.group,
    tab: "profile",
  });
}
const { info } = useDirectory(() => (embedded.value ? null : person.value), {
  detail: true,
});
const draft = useDraft();
const f = computed(() => draft.form);
const isGroup = computed(() => person.value?.kind === "group");
const controls = computed(() =>
  Object.keys(permissions).filter(
    (k) =>
      !capabilities(person.value?.kind).includes(k) &&
      (person.value?.kind === "private"
        ? ![
            "mention",
            "observe",
            "air_model",
            "group_open",
            "group_reply",
          ].includes(k)
        : ![
            "private",
            "promise",
            "care",
            "interest",
            "daily",
            "ritual",
            "reconnect",
            ...(member.value ? ["group_open", "relay_receive"] : []),
          ].includes(k)),
  ),
);
const permissionKeys = computed(() =>
  person.value?.kind === "private"
    ? ["private", ...controls.value]
    : controls.value,
);
const member = computed(() => person.value?.kind === "member");
const fields = ["profile", "address", "relation", "account_denied"];
const tabs = computed(() => ({
  ...(embedded.value
    ? {}
    : {
        profile: isGroup.value
          ? "群聊资料"
          : member.value
            ? "成员资料"
            : "关系与资料",
      }),
  policy: isGroup.value
    ? "接话与读空气"
    : member.value
      ? "参与方式"
      : "联系策略",
  access: isGroup.value ? "群权限" : member.value ? "成员权限" : "快捷权限",
}));
const panel = computed(() =>
  ["address", "relation"].includes(tab.value) ? "profile" : tab.value,
);
const showTools = ref(false);
const expanded = ref(false);
const pendingBlock = ref<HTMLElement>();
const jobs = useList(
  "jobs",
  () => ({ contact: id.value, limit: 30 }),
  120,
  () => !embedded.value && !!person.value && !member.value && !check.value,
);
const pending = computed(() =>
  jobs.rows.filter((job) => job.contact_id === id.value),
);
const nextPlan = computed(() => pending.value[0]);
const total = computed(() =>
  nextPlan.value ? (jobs.summary.pending ?? pending.value.length) : 0,
);
function scheduleTime(job: Row) {
  if (["next_chat", "manual_review", "awaiting_consent"].includes(job.reason))
    return shortReason(job);
  return when(Math.max(job.next_at, job.starts_at));
}
const delayNote = computed(() => {
  const job = nextPlan.value;
  const p = person.value;
  if (!p || !job) return "";
  if (state.host.guard) return "全局已禁止外发";
  if (!p.delivery && job.origin !== "yunjian") return "此会话的主动消息已关闭";
  if (p.paused_until > state.clock) return "联系已暂停";
  if (p.busy > state.clock) return "当前忙碌";
  return [
    "quiet",
    "rest",
    "daily_cap",
    "paused",
    "busy",
    "cooldown",
    "engagement_cooldown",
  ].includes(job.reason)
    ? shortReason(job)
    : "";
});
function showPlans() {
  if (total.value === 1) schedule("", nextPlan.value);
  else expanded.value = !expanded.value;
}
function findPlans() {
  if (total.value === 1) return schedule("", nextPlan.value);
  expanded.value = true;
  nextTick(() =>
    pendingBlock.value?.scrollIntoView({ block: "center", behavior: "smooth" }),
  );
}
const groupRoster = useList(
  "people",
  () => ({ kind: "member", group: id.value, limit: 4 }),
  120,
  () =>
    isGroup.value &&
    panel.value === "profile" &&
    !!person.value?.members &&
    !check.value,
);
const localMembers = computed(() =>
  groupRoster.rows.filter((p) => p.audience === id.value),
);
watch(id, () => {
  expanded.value = false;
  showTools.value = false;
});
watch(
  () => [props.contact, props.initialTab],
  () => {
    if (embedded.value) {
      id.value = props.contact || "";
      tab.value = props.initialTab || "policy";
    }
  },
);
const axes = { familiarity: "熟悉", trust: "信任", shared: "共同经历" };
const drawingFields = [
  { key: "draw_auto_limit", title: "每日自主绘图", global: "session_auto" },
  {
    key: "draw_requested_limit",
    title: "每日按要求绘图",
    global: "session_requested",
  },
];
const invalidDrawing = computed(() =>
  drawingFields.some(({ key }) => {
    const value = f.value?.rules?.[key];
    return (
      value != null && (!Number.isInteger(value) || value < -1 || value > 10000)
    );
  }),
);
function setDrawing(key: string, value: number | "" | null) {
  if (value == null || value === "") {
    f.value.pinned = f.value.pinned.filter((k: string) => k !== key);
    f.value.rules[key] = f.value.base[key];
    return;
  }
  f.value.rules[key] = Number(value);
  if (!f.value.pinned.includes(key)) f.value.pinned.push(key);
}
const invalidBounds = computed(() => {
  if (!f.value.relation) return false;
  const { relation_min: low, relation_max: high } = f.value.profile;
  return (
    !Number.isInteger(low) ||
    !Number.isInteger(high) ||
    low < 0 ||
    high > 100 ||
    low > high
  );
});
const events: Record<string, string> = {
  manual: "手动修改",
  primary_start: "主要用户起始亲密度",
  conversation: "有效对话",
  project: "共同经历",
  feedback: "互动反馈",
  undo: "撤销",
  transfer: "迁入",
};
const sources: Record<string, string> = { self: "本人设置", admin: "本地设置" };
const values = (p: Row): Row => ({
  ...pick(p, ["revision", "id", "profile", "permissions"]),
  ...contactDraft(p, state.clock),
  ...(p.person
    ? {
        address: p.address,
        relation: pick(p.relation, [
          "template",
          ...Object.keys(axes),
          "locked",
        ]),
        account_denied: p.account_denied,
      }
    : {}),
});
const needTemplates = ref(false);
watch([person, panel], ([p, active]) => {
  if (p?.person && active === "profile") needTemplates.value = true;
});
const templates = useLoad(
  async () => (needTemplates.value ? api("world", {}, true) : {}),
  () => needTemplates.value,
);
function load(p: Row, fresh = false, target = true) {
  draft.open(
    (embedded.value ? "plan-policy/" : "person/") + p.id,
    values(p),
    fresh,
  );
  if (
    !(tab.value in tabs.value) &&
    (isGroup.value || !["address", "relation"].includes(tab.value))
  )
    tab.value = "profile";
  if (!embedded.value && target && state.args.focus) focus(state.args.focus);
}
watch(person, (p, prev) => {
  if (p) load(p, false, p.id !== prev?.id);
});
let refreshingRelation = false;
const relationRefresh = window.setInterval(async () => {
  if (
    panel.value !== "profile" ||
    isGroup.value ||
    !person.value ||
    draft.dirty ||
    state.busy ||
    current.loading.value ||
    document.hidden ||
    refreshingRelation
  )
    return;
  const selected = id.value;
  const previous = person.value;
  const version = state.version;
  refreshingRelation = true;
  try {
    const latest = await api("person", { id: selected }, true);
    if (
      id.value === selected &&
      version === state.version &&
      previous === person.value &&
      !current.loading.value &&
      !draft.dirty &&
      !state.busy &&
      latest.revision !== person.value?.revision
    )
      current.data.value = latest;
  } catch {
    // A transient background refresh can be retried on the next interval.
  } finally {
    refreshingRelation = false;
  }
}, 30000);
onBeforeUnmount(() => window.clearInterval(relationRefresh));
watch(
  () => [list.search, kind.value, modified.value, adapter.value],
  () => {
    id.value = "";
  },
);
watch(
  () => [list.rows, state.narrow, check.value],
  () => {
    if (!state.narrow && !id.value && list.rows.length && !check.value)
      id.value = list.rows[0].id;
  },
);
function choose(p: Row) {
  if (state.busy) return;
  if (check.value) {
    if (checkedIds.value.has(p.id))
      checked.value = checked.value.filter((r) => r.id !== p.id);
    else if (checked.value.length < maxBatch) checked.value.push(p);
    return;
  }
  pos.value = window.scrollY;
  id.value = p.id;
  tab.value =
    state.args.focus === "address" ? "address" : state.args.tab || "profile";
  nextTick(() => {
    editor.value?.focus({ preventScroll: true });
    if (state.narrow) window.scrollTo({ top: 0 });
    else if (editor.value && editor.value.getBoundingClientRect().top < 0)
      editor.value.scrollIntoView({ block: "start" });
  });
}
function back() {
  id.value = "";
  nextTick(() => window.scrollTo({ top: pos.value }));
}
function members(p: Row) {
  go("people", {
    kind: "member",
    group: p.audience,
    adapter: p.adapter,
    groupLabel: info.value.title,
  });
}
function schedule(topic = "", job?: Row) {
  if (
    !person.value ||
    member.value ||
    state.busy ||
    (job && job.contact_id !== id.value)
  )
    return;
  state.planSeed = {
    id: id.value,
    kind: person.value!.kind,
    label: info.value.title,
    topic,
    ...(job ? { jobId: job.id } : {}),
  };
  state.newPlan = true;
}
function showSection(target: string) {
  tab.value = target;
  focus(target === "relation" ? "closeness" : target);
}
function start(m: string) {
  mode.value = m;
  end.value = m === "busy" ? state.clock + 3600 : FOREVER;
}
async function save() {
  await action(async () => {
    const body: Row = {
      contact: id.value,
      revision: f.value.revision,
      ...pick(
        f.value,
        fields.filter((k) => !same(draft.original[k], f.value[k])),
      ),
      ...contactChanges(f.value, person.value!, state.clock),
    };
    const updated = await api("person_save", body);
    draft.discard();
    current.accept(updated);
  }, "已保存当前对象的设置");
}
async function change() {
  const op = mode.value;
  const q = pick(person.value!, ["id", "revision"]);
  await action(
    async () => {
      if (op === "forget") {
        await api("forget", { ...q, confirm: true });
        draft.discard();
        clearDrafts();
        id.value = "";
        state.version++;
      } else if (op === "undo") current.accept(await api("person_undo", q));
      else {
        const changed = await api("person_change", {
          ...q,
          action: op,
          end: end.value || 0,
        });
        // A pause changes only availability. Rebase our own pending edits, never a stale draft.
        if (
          draft.dirty &&
          changed.id === f.value.id &&
          f.value.revision === q.revision
        )
          f.value.revision = changed.revision;
        current.accept(changed);
      }
      mode.value = "";
    },
    op === "forget" ? "已清除本会话的云栖个人资料" : "操作已生效",
  );
}
function templateChange(key: string) {
  const r = templates.data.value?.config?.templates[key];
  if (r)
    f.value.relation = {
      ...r,
      template: key,
      locked: f.value.relation.locked || r.locked,
    };
}
function batch() {
  mode.value = "";
  checked.value = [];
  check.value = false;
  state.version++;
}
const title: Record<string, string> = {
  pause: "暂缓联系",
  resume: "解除暂停",
  free: "结束忙碌",
  busy: "设置忙碌",
  undo: "撤销上一次关系变化",
  forget: "删除个人资料",
};
</script>
<template>
  <div
    class="people"
    :class="{ split: !embedded, embedded, drilled: !!id && !check }"
  >
    <section v-if="!embedded" class="card list-pane" aria-label="用户与群聊">
      <header class="book-head">
        <h2>
          {{ group ? "群成员" : "通讯录" }}
          <span
            v-if="!list.loading || list.rows.length"
            title="已加载的联系人数量"
            >{{ list.rows.length }}{{ list.end ? "+" : "" }}</span
          >
        </h2>
        <UiButton
          type="button"
          class="book-options"
          title="更多筛选"
          aria-label="更多筛选"
          aria-controls="address-filters"
          :aria-expanded="expandFilters"
          :class="{ 'has-filters': modified || !!adapter }"
          @click="expandFilters = !expandFilters"
          ><ListFilter
        /></UiButton>
      </header>
      <div
        class="callout"
        role="status"
        v-if="state.args.action && state.args.focus && !id"
      >
        选择{{
          state.args.kind === "member"
            ? "群成员"
            : state.args.kind === "group"
              ? "群聊"
              : state.args.kind
                ? "用户"
                : "用户或群聊"
        }}后，直接打开「{{ state.args.action }}」。
      </div>
      <Filter
        v-model="list.search"
        placeholder="搜索昵称、群名或账号"
        @keydown.enter="
          list.rows.length === 1 && !list.end && choose(list.rows[0])
        "
      />
      <div
        v-if="!group"
        v-rail
        class="segmented book-filters"
        role="group"
        aria-label="按场合查找"
        @keydown="moveSelection"
      >
        <UiButton
          v-for="item in filters"
          :key="item.key"
          :class="{ active: kind === item.key }"
          :aria-pressed="kind === item.key"
          @click="kind = item.key"
          >{{ item.label }}</UiButton
        >
      </div>
      <UiButton
        v-else
        class="link group-back"
        @click="go('people', { id: group, adapter, kind: 'group' })"
      >
        <ChevronLeft /><span class="truncate"
          >返回{{ state.args.groupLabel || "群资料" }}</span
        >
      </UiButton>
      <div id="address-filters" v-show="expandFilters">
        <div
          v-if="!group && list.platforms.length > 1"
          class="platforms"
          role="group"
          aria-label="按平台筛选"
        >
          <UiButton
            type="button"
            :aria-pressed="!adapter"
            @click="adapter = ''"
          >
            全部平台
          </UiButton>
          <UiButton
            v-for="item in list.platforms"
            :key="item.adapter"
            type="button"
            :aria-pressed="adapter === item.adapter"
            @click="adapter = item.adapter"
          >
            {{ channel(item) }} <span>{{ item.count }}</span>
          </UiButton>
        </div>

        <div class="row between list-caption">
          <label class="check small"
            ><UiInput type="checkbox" v-model="modified" />只看改过的</label
          >
          <UiButton
            v-if="list.search || modified || (!group && (kind || adapter))"
            class="link small"
            @click="clearFilters"
            >清空筛选</UiButton
          >
        </div>
      </div>
      <div v-if="!expandFilters && (modified || adapter)" class="filter-status">
        <span class="truncate">{{
          [modified ? "只看改过的" : "", adapter].filter(Boolean).join(" · ")
        }}</span>
        <UiButton type="button" class="link small" @click="clearFilters"
          >清空筛选</UiButton
        >
      </div>
      <div class="list-rows">
        <section
          v-for="section in sections"
          :key="section.name"
          :aria-label="section.name"
        >
          <h3 v-if="list.platforms.length > 1" class="channel-heading">
            {{ section.name }}
          </h3>
          <UiButton
            class="list-row contact"
            v-for="r in section.rows"
            :key="r.id"
            :disabled="
              check && checked.length >= maxBatch && !checkedIds.has(r.id)
            "
            :aria-pressed="check ? checkedIds.has(r.id) : r.id === id"
            :aria-controls="check ? undefined : 'contact-editor'"
            :class="{
              selected: check ? checkedIds.has(r.id) : r.id === id,
            }"
            @click="choose(r)"
          >
            <component
              v-if="check"
              :is="checkedIds.has(r.id) ? SquareCheck : Square"
              aria-hidden="true"
            />
            <AudienceLabel :person="r" grouped v-slot="{ info: contact }">
              <strong class="truncate">{{ contact.title }}</strong>
              <small class="truncate">{{
                r.kind === "member"
                  ? contact.groupName || "群成员"
                  : contact.remark &&
                      contact.platformName &&
                      contact.platformName !== contact.title
                    ? contact.platformName
                    : (platformNames[r.platform] || r.platform) +
                      (r.seen ? " · " + when(r.seen) : "")
              }}</small>
            </AudienceLabel>
            <span
              v-if="r.muted > state.clock"
              class="contact-pill muted-contact"
              >已暂停</span
            >
            <span
              v-else-if="r.kind === 'group'"
              class="contact-pill group-contact"
              >群聊</span
            >
            <span
              v-else-if="!group && r.kind === 'member'"
              class="contact-pill member-contact"
              >成员</span
            >
            <Check
              v-else-if="!check && r.id === id"
              class="selected-mark"
              aria-hidden="true"
            />
          </UiButton>
        </section>
        <More
          :list="list"
          :empty="list.search ? '没有匹配的用户或群聊' : '暂无会话'"
        />
        <UiButton
          v-if="
            !list.loading &&
            !list.rows.length &&
            (list.search || modified || (!group && (kind || adapter)))
          "
          type="button"
          class="link no-contacts"
          @click="clearFilters"
          >清空筛选</UiButton
        >
      </div>
      <div v-if="check" class="row between sticky-actions">
        <UiButton
          class="link"
          @click="
            check = false;
            checked = [];
          "
        >
          退出批量</UiButton
        ><UiButton
          class="primary"
          :disabled="!checked.length"
          @click="mode = 'bulk'"
        >
          批量修改 · {{ checked.length }}/{{ maxBatch }}
        </UiButton>
      </div>
      <UiButton v-else class="history-button" @click="check = true">
        <ListChecks />批量调整策略与权限<ChevronRight />
      </UiButton>
    </section>
    <section
      ref="editor"
      :class="embedded ? 'embedded-detail' : 'card detail-pane'"
      :id="embedded ? undefined : 'contact-editor'"
      tabindex="-1"
      :aria-label="
        embedded ? '会话设置' : person ? '编辑' + info.title : '资料编辑'
      "
    >
      <UiButton v-if="!embedded" class="mobile link back" @click="back">
        <ChevronLeft />返回列表
      </UiButton>
      <Feedback
        v-if="check"
        empty="批量编辑"
        :description="
          checked.length >= maxBatch
            ? '已达单批上限，取消一项后可继续选择。'
            : '已选择 ' + checked.length + ' / ' + maxBatch
        "
      />
      <Feedback
        v-else-if="!person || f.id !== id"
        :loading="!!id && current.loading.value"
        :error="current.error.value"
        @retry="current.reload()"
        empty="选择用户或群聊"
      />
      <div
        class="stack person-card"
        :class="{ 'access-pane': panel === 'access' }"
        v-else
        :key="person.id"
      >
        <header v-if="!embedded" class="person-head">
          <Avatar :label="info.title" :group="isGroup" :image="info.avatar" />
          <div class="person-copy">
            <div class="row identity">
              <h2 class="profile-heading">{{ info.title }}</h2>
              <UiButton
                v-if="!isGroup"
                type="button"
                class="tiny-action primary-link"
                @click="
                  go('primary', {
                    q: person.name.startsWith('未命名') ? '' : person.name,
                    list:
                      person.primary || person.primary_elsewhere
                        ? 'active'
                        : person.primary_excluded
                          ? 'excluded'
                          : 'candidate',
                  })
                "
              >
                <Star :fill="person.primary ? 'currentColor' : 'none'" />{{
                  person.primary
                    ? "主要用户"
                    : person.primary_elsewhere || person.primary_excluded
                      ? "主要用户设置"
                      : "设为主要用户"
                }}
              </UiButton>
            </div>
            <div class="row wrap person-meta">
              <span
                class="contact-pill"
                :class="isGroup ? 'group-contact' : 'member-contact'"
              >
                {{
                  [channel(person), places[person.kind]]
                    .filter(Boolean)
                    .join(" · ")
                }}
              </span>
              <small v-if="person.last_in"
                >上次互动 · {{ when(person.last_in) }}</small
              >
              <UiButton
                v-if="member"
                class="link"
                @click="go('people', { id: person.audience, kind: 'group' })"
              >
                {{ info.groupName }}<ChevronRight />
              </UiButton>
              <UiButton
                v-if="isGroup"
                class="tiny-action members-link"
                @click="members(person)"
              >
                <Users />群成员 · {{ person.members }}
              </UiButton>
            </div>
          </div>
          <div class="head-actions">
            <UiButton
              type="button"
              class="icon tools-button"
              aria-label="会话操作"
              title="消息、语音、暂停或忙碌"
              :aria-expanded="showTools"
              aria-controls="session-tools"
              @click="showTools = !showTools"
            >
              <Settings2 />
            </UiButton>
            <UiButton
              type="button"
              v-if="!member"
              class="primary plan"
              aria-haspopup="dialog"
              @click="schedule()"
            >
              <CalendarPlus />新建安排
            </UiButton>
          </div>
        </header>
        <div v-if="!embedded" id="session-tools" v-show="showTools">
          <OutputLinks
            :key="id"
            :contact="id"
            channel="all"
            embedded
            :caption="info.title"
          >
            <UiButton
              class="pause"
              @click="start(person.pause > state.clock ? 'resume' : 'pause')"
            >
              <span
                ><Play v-if="person.pause > state.clock" /><Pause
                  v-else /></span
              >{{ person.pause > state.clock ? "恢复联系" : "暂停联系" }}
            </UiButton>
            <UiButton
              class="busy"
              @click="start(person.busy > state.clock ? 'free' : 'busy')"
            >
              <span
                ><CircleCheck v-if="person.busy > state.clock" /><Clock3
                  v-else /></span
              >{{ person.busy > state.clock ? "结束忙碌" : "设置忙碌" }}
            </UiButton>
          </OutputLinks>
        </div>
        <div
          v-if="
            !embedded &&
            (person.pause > state.clock || person.busy > state.clock)
          "
          class="row wrap"
        >
          <span v-if="person.pause > state.clock" class="badge warm">{{
            person.pause === FOREVER
              ? "已暂停联系"
              : "暂停至 " + when(person.pause)
          }}</span>
          <span v-if="person.busy > state.clock" class="badge warm">{{
            person.busy === FOREVER ? "忙碌中" : "忙碌至 " + when(person.busy)
          }}</span>
        </div>

        <div
          v-if="!member && (nextPlan || jobs.error || expanded)"
          ref="pendingBlock"
          class="pending-block"
        >
          <div class="row wrap" v-if="jobs.error" role="alert">
            <small>{{ jobs.error }}</small>
            <UiButton class="link" @click="jobs.load()">重试</UiButton>
          </div>
          <template v-else-if="nextPlan">
            <UiButton
              class="pending-summary"
              :aria-expanded="total > 1 ? expanded : undefined"
              :aria-haspopup="total === 1 ? 'dialog' : undefined"
              @click="showPlans"
            >
              <CalendarClock />
              <span>{{
                total === 1
                  ? scheduleTime(nextPlan) + " 有 1 条待发安排"
                  : total + " 条待发安排，最近 " + scheduleTime(nextPlan)
              }}</span>
              <b>查看 / 编辑</b>
              <ChevronDown
                v-if="total > 1"
                :class="{ expanded }"
              /><ChevronRight v-else />
            </UiButton>
            <small v-if="delayNote" class="warm-text"
              >{{ total > 1 ? "最近一条" : "" }}暂缓发送 ·
              {{ delayNote }}</small
            >
            <div
              v-if="expanded && total > 1"
              class="pending-items"
              aria-label="待发安排"
            >
              <UiButton
                type="button"
                v-for="job in pending"
                :key="job.id"
                aria-haspopup="dialog"
                @click="schedule('', job)"
              >
                <time>{{ scheduleTime(job) }}</time><span class="truncate">{{
                  job.topic || kinds[job.kind] || "主动联系"
                }}</span
                ><PencilLine />
              </UiButton>
              <More :list="jobs" />
            </div>
          </template>
          <small v-else class="muted">{{
            jobs.loading ? "正在读取待发安排…" : "目前没有待发安排"
          }}</small>
        </div>
        <div
          v-rail
          class="segmented person-tabs"
          role="group"
          aria-label="编辑内容"
          @keydown="moveSelection"
        >
          <UiButton
            v-for="(label, k) in tabs"
            :key="k"
            :class="{ active: panel === k }"
            :aria-pressed="panel === k"
            @click="tab = k"
            >{{ label }}</UiButton
          >
        </div>
        <section v-if="panel === 'profile'" class="profile-content">
          <div v-if="isGroup" class="member-line">
            <h3 class="row"><Users />群成员</h3>
            <div class="members">
              <UiButton
                v-for="m in localMembers"
                :key="m.id"
                @click="jumpRelated(m)"
              >
                <AudienceLabel :person="m" grouped v-slot="{ info: data }"
                  ><strong class="truncate">{{
                    data.title
                  }}</strong></AudienceLabel
                >
              </UiButton>
              <UiButton class="link" @click="members(person)"
                >全部 {{ person.members }} 人 <ChevronRight
              /></UiButton>
            </div>
          </div>
          <template v-if="person.person && !isGroup">
            <Closeness
              :key="person.id"
              :form="f"
              :person="person"
              :config="templates.data.value?.config"
              :invalid="invalidBounds"
              :changed="!same(draft.original.relation, f.relation)"
            />

            <details class="options-row names" :open="tab === 'address'">
              <summary>
                <AtSign /><strong>称呼</strong>
                <span class="contact-pill"
                  ><span class="truncate"
                    >{{
                      f.address.mode === "omit"
                        ? "不称呼"
                        : f.address.mode === "custom"
                          ? f.address.preferred || "未设置"
                          : person.effective_address.name || "不称呼"
                    }} </span
                  ><PencilLine /></span
                ><ChevronDown />
              </summary>
              <div class="stack tight">
                <div class="callout" id="address" tabindex="-1">
                  当前{{
                    person.effective_address.name
                      ? "称呼为「" + person.effective_address.name + "」"
                      : "不称呼"
                  }}
                  ·
                  {{
                    sources[person.effective_address.source] ||
                    person.effective_address.source
                  }}
                  <HelpTip
                    label="称呼的适用范围"
                    :text="
                      member
                        ? '仅修改本群称呼。平台 @ 遵循群聊及成员设置。'
                        : '仅修改当前私聊的称呼。'
                    "
                  />
                </div>
                <div class="row between">
                  <strong class="row"
                    ><Lock />锁定称呼<HelpTip
                      label="锁定称呼"
                      text="未锁定时，角色会按语境决定是否使用资料中的称呼。锁定后，对这位用户的日常回复和主动私聊会使用指定称呼。选择不称呼时仍会省略。"
                  /></strong>
                  <div class="row">
                    <Toggle label="锁定称呼" v-model="f.profile.address_lock" />
                    <ResetButton
                      label="锁定称呼"
                      :disabled="!f.profile.address_lock"
                      @reset="f.profile.address_lock = false"
                    />
                  </div>
                </div>
                <p class="fine" v-if="person.address_source === 'self'">
                  当前称呼由本人在原会话中设置。
                </p>
                <label class="field"
                  >使用方式<SearchSelect
                    v-model="f.address.mode"
                    :disabled="
                      f.profile.address_lock || person.address_source === 'self'
                    "
                    label="使用方式"
                    :options="{
                      inherit: member ? '跟随本群名片' : '跟随当前显示名',
                      custom: '使用首选称呼',
                      omit: '不称呼',
                    }"
                /></label>
                <label v-if="f.address.mode === 'custom'" class="field"
                  >首选称呼<UiInput
                    maxlength="120"
                    v-model.trim="f.address.preferred"
                    :disabled="
                      f.profile.address_lock || person.address_source === 'self'
                    "
                /></label>
                <template v-if="!f.profile.address_lock">
                  <div class="field">
                    识别别名<Tags
                      label="识别别名"
                      v-model="f.address.aliases"
                      placeholder="仅用于搜索，可输入多个"
                    />
                  </div>
                  <div class="field">
                    禁用称呼<Tags
                      label="禁用称呼"
                      v-model="f.address.forbidden"
                      placeholder="即使显示名相同也不使用"
                    />
                  </div>
                  <ResetButton
                    group
                    label="恢复跟随显示名"
                    v-if="person.address_source !== 'self'"
                    :disabled="
                      f.address.mode === 'inherit' && !f.address.preferred
                    "
                    @reset="
                      f.address.mode = 'inherit';
                      f.address.preferred = '';
                    "
                  />
                </template>
                <UiButton
                  v-if="member"
                  class="link"
                  @click="
                    tab = 'access';
                    focus('permission-mention');
                  "
                >
                  设置平台点名权限<ChevronRight />
                </UiButton>
              </div>
            </details>
          </template>

          <div v-if="!isGroup" class="profile-quick">
            <ContactProfileField
              :profile="f.profile"
              field="interest"
              title="兴趣"
              kind="tags"
              compact
            />
          </div>
          <div
            v-else
            id="group-profile"
            tabindex="-1"
            class="profile-quick group-profile"
          >
            <div class="fields field-pairs">
              <ContactProfileField
                compact
                :profile="f.profile"
                field="purpose"
                title="群定位"
                placeholder="如游戏交流、技术讨论"
              />
              <ContactProfileField
                compact
                :profile="f.profile"
                field="group_atmosphere"
                title="群氛围"
                placeholder="如轻松活泼、专业严谨"
              />
            </div>
            <ContactProfileField
              :profile="f.profile"
              field="group_culture"
              title="群文化"
              kind="phrases"
              compact
            />
            <ContactProfileField
              :profile="f.profile"
              field="group_activities"
              title="共同活动"
              kind="tags"
              compact
            />
          </div>
          <div class="row between profile-section-head">
            <h3>备注与语言</h3>
            <div class="row tight">
              <span
                >模型自动整理<HelpTip
                  text="从实际交流中更新资料。点击字段旁的锁定图标即可保留当前内容，手动编辑始终可用。" /></span
              ><Toggle v-model="f.profile.auto_update" label="自动整理资料" />
            </div>
          </div>
          <div id="contact-basics" tabindex="-1" class="fields field-pairs">
            <div class="field">
              <div class="row between">
                <span class="row tight"
                  ><label for="contact-remark">备注</label
                  ><HelpTip
                    label="备注显示范围"
                    :text="
                      isGroup
                        ? '群备注优先于平台群名显示。'
                        : '备注仅在这里优先显示。实际称呼在「称呼」中设置。'
                    "
                /></span>
                <UiButton
                  type="button"
                  v-if="f.profile.label"
                  class="link clear-remark"
                  @click="f.profile.label = ''"
                >
                  清空备注
                </UiButton>
              </div>
              <UiInput
                id="contact-remark"
                v-model.trim="f.profile.label"
                maxlength="120"
                placeholder="留空使用平台名称"
              />
            </div>
            <ContactProfileField
              :profile="f.profile"
              field="language"
              title="常用语言"
              kind="input"
            />
          </div>
          <div class="fields field-pairs" id="contact-voice" tabindex="-1">
            <ContactProfileField
              compact
              :profile="f.profile"
              field="reply_preference"
              title="回复偏好"
              placeholder="比如简短一点，多用口语"
            />
            <ContactProfileField
              v-if="isGroup"
              compact
              :profile="f.profile"
              field="group_rules"
              title="群规则"
              :lockable="false"
              placeholder="可以接话的场景与本群禁忌"
            />
            <ContactProfileField
              v-else
              compact
              :profile="f.profile"
              field="contact_preference"
              title="主动联系偏好"
              placeholder="比如周末可以多聊聊手作"
            />
          </div>
          <ContactProfileField
            id="contact-avoid"
            tabindex="-1"
            compact
            :profile="f.profile"
            field="avoidance"
            title="避开话题"
            kind="tags"
            :lockable="false"
            placeholder="输入话题后按回车"
          />
          <div class="profile-chapters">
            <details
              v-if="person.person && !isGroup"
              class="options-row"
              :open="tab === 'relation' || invalidBounds"
            >
              <summary>
                <Heart /><strong>关系设置与变化</strong>
                <span class="truncate">{{
                  f.relation.template || "自定义"
                }}</span><ChevronDown />
              </summary>
              <div class="stack tight">
                <label
                  v-if="
                    Object.keys(templates.data.value?.config?.templates || {})
                      .length
                  "
                  class="field"
                  >套用关系预设<SearchSelect
                    :model-value="f.relation.template || ''"
                    placeholder="选择预设"
                    @change="templateChange"
                    label="套用关系预设"
                    :options="[
                      { value: '', title: '选择预设' },
                      ...Object.keys(
                        templates.data.value!.config.templates,
                      ).map((value) => ({ value, title: value })),
                    ]"
                /></label>
                <label class="field"
                  >关系名称<UiInput
                    v-model="f.relation.template"
                    maxlength="120"
                /></label>

                <div class="fields">
                  <label class="field"
                    >亲密度下限<UiInput
                      type="number"
                      min="0"
                      max="100"
                      v-model.number="f.profile.relation_min" /></label
                  ><label class="field"
                    >亲密度上限<UiInput
                      type="number"
                      min="0"
                      max="100"
                      v-model.number="f.profile.relation_max"
                  /></label>
                </div>
                <small v-if="invalidBounds" role="alert" class="danger-text"
                  >范围须为 0 到 100 的整数，下限不能高于上限。</small
                >
                <label class="field"
                  >对这个人的态度<UiTextarea
                    v-model="f.profile.attitude"
                    maxlength="600"
                  />
                </label>
                <DialogRow
                  title="关系变化"
                  :summary="person.history.length + ' 条'"
                  v-slot="{ close }"
                >
                  <div
                    v-for="h in person.history"
                    :key="h.id"
                    class="fact wrap"
                  >
                    <span
                      >{{ events[h.kind] || "互动" }} · {{ h.before }} →
                      {{ h.after }} {{ h.revoked_at ? "已撤销" : "" }}</span
                    ><time>{{ when(h.created_at) }}</time>
                  </div>
                  <UiButton
                    v-if="
                      person.history.some(
                        (r: Row) => !r.revoked_at && r.kind !== 'undo',
                      )
                    "
                    class="link"
                    @click="
                      close();
                      start('undo');
                    "
                  >
                    <History />撤销最近一次变化
                  </UiButton>
                  <p v-else>没有可撤销的关系变化。</p>
                </DialogRow>
              </div>
            </details>
            <details class="options-row" id="person-info" tabindex="-1">
              <summary>
                <IdCard /><strong>{{
                  isGroup ? "平台群名称" : "个人资料"
                }}</strong>
                <span class="truncate">{{
                  isGroup ? info.platformName || "暂未获取" : "昵称、生日与背景"
                }}</span><ChevronDown />
              </summary>
              <div class="stack">
                <div class="softbox row between wrap platform-names">
                  <div>
                    <small>{{
                      isGroup ? "群名称" : info.onebot ? "QQ 昵称" : "平台昵称"
                    }}</small>
                    <h3>
                      {{
                        member && info.onebot
                          ? info.nickname || "暂未获取"
                          : info.platformName || "暂未获取"
                      }}
                    </h3>
                  </div>
                  <div v-if="member && info.onebot">
                    <small>群名片</small>
                    <h3>
                      {{ info.card || (info.nickname ? "未设置" : "暂未获取") }}
                    </h3>
                  </div>
                  <div v-if="member && info.onebot && info.group">
                    <small>群名称</small>
                    <h3>{{ info.group }}</h3>
                  </div>
                </div>
                <div v-if="!isGroup" class="fields field-pairs">
                  <ContactProfileField
                    :profile="f.profile"
                    field="background"
                    title="个人背景与职业学业"
                  />
                  <ContactProfileField
                    :profile="f.profile"
                    field="personality"
                    title="性格与交流印象"
                  />
                  <ContactProfileField
                    :profile="f.profile"
                    field="birthday"
                    title="生日"
                    kind="input"
                    :lockable="false"
                    placeholder="如 10-16"
                  />
                  <ContactProfileField
                    :profile="f.profile"
                    field="expertise"
                    title="熟悉的领域"
                    kind="tags"
                  />
                </div>
              </div>
            </details>
            <details id="contact-topics" tabindex="-1" class="options-row">
              <summary>
                <TopicTags /><strong>{{
                  isGroup ? "兴趣与领域" : "喜欢与不喜欢"
                }}</strong>
                <span class="truncate">{{
                  isGroup ? "群聊兴趣与关注领域" : "饮食、爱好和个人偏好"
                }}</span><ChevronDown />
              </summary>
              <div class="fields field-pairs">
                <template v-if="isGroup">
                  <ContactProfileField
                    :profile="f.profile"
                    field="expertise"
                    title="群友关注的领域"
                    kind="tags"
                  />
                  <ContactProfileField
                    :profile="f.profile"
                    field="interest"
                    title="群聊兴趣"
                    kind="tags"
                  />
                </template>
                <template v-else>
                  <ContactProfileField
                    :profile="f.profile"
                    field="likes"
                    title="喜欢的事物"
                    kind="tags"
                  />
                  <ContactProfileField
                    :profile="f.profile"
                    field="dislikes"
                    title="不喜欢的事物"
                    kind="tags"
                  />
                </template>
              </div>
            </details>
            <details class="options-row" id="contact-preferences" tabindex="-1">
              <summary>
                <MessagesSquare /><strong>{{
                  isGroup ? "角色参与偏好" : "相处偏好"
                }}</strong>
                <span class="truncate">{{
                  isGroup ? "参与场景与发言习惯" : "相处方式、聊天习惯与安慰"
                }}</span><ChevronDown />
              </summary>
              <ContactProfileField
                v-if="isGroup"
                :profile="f.profile"
                field="group_participation"
                title="适合参与的讨论"
                placeholder="适合主动参与的讨论及发言习惯"
              />
              <div v-else class="fields field-pairs">
                <ContactProfileField
                  :profile="f.profile"
                  field="purpose"
                  title="相处偏好"
                />
                <ContactProfileField
                  :profile="f.profile"
                  field="communication_style"
                  title="聊天习惯"
                />
                <ContactProfileField
                  :profile="f.profile"
                  field="support_preference"
                  title="安慰与支持偏好"
                />
              </div>
            </details>
            <details class="options-row" id="contact-notes" tabindex="-1">
              <summary>
                <PencilLine /><strong>边界、印象与笔记</strong>
                <span class="truncate">{{
                  f.profile.impression || f.profile.note || "交流边界与近期印象"
                }}</span><ChevronDown />
              </summary>
              <div class="stack">
                <label class="field"
                  >交流边界<UiTextarea
                    v-model="f.profile.boundaries"
                    maxlength="600"
                  />
                </label>
                <label class="field"
                  >近期印象<UiInput
                    v-model="f.profile.impression"
                    maxlength="600"
                /></label>
                <label class="field"
                  >印象有效至<DateField v-model="f.profile.impression_until"
                /></label>
                <label class="field"
                  >本场合笔记<UiTextarea
                    v-model="f.profile.note"
                    maxlength="600"
                  />
                </label>
              </div>
            </details>
          </div>
          <section v-if="person.linked_profiles_total" class="stack tight">
            <div class="row between">
              <h3>关联资料</h3>
              <UiButton
                v-if="person.linked_profiles_total > 3"
                class="secondary"
                @click="openRelated"
                >查看全部（{{ person.linked_profiles_total }}）<ChevronRight
              /></UiButton>
            </div>
            <div class="linked-profiles">
              <UiButton
                v-for="linked in person.linked_profiles"
                :key="linked.id"
                class="secondary linked-profile"
                @click="jumpRelated(linked)"
              >
                <span>{{
                  linked.kind === "private"
                    ? "私聊 · " + linked.name
                    : (linked.group || "群成员") + " · " + linked.name
                }}</span><ChevronRight />
              </UiButton>
            </div>
          </section>
          <Suggest
            v-if="!isGroup"
            :person="person"
            @plan="schedule"
            @details="showSection"
            @plans="findPlans"
          />
        </section>

        <PolicyEditor
          v-if="tab === 'policy'"
          :key="id"
          :form="f"
          :base="f.base"
          :detail="person"
          level="contact"
        />
        <template v-if="tab === 'access'">
          <h3 class="row access-title">
            <ShieldCheck />
            {{
              isGroup ? "本群及其成员" : member ? "本群成员" : "当前私聊"
            }}权限<HelpTip
              label="权限优先级"
              text="上级限制优先。保存时重新计算生效权限。"
            />
          </h3>
          <Permissions
            v-model="f.permissions"
            :keys="controls"
            :detail="person"
          >
            <template v-if="person.kind === 'private'" #first>
              <PolicyCapabilities
                level="contact"
                :form="f"
                :base="f.base"
                :detail="person"
                quick-private
              />
            </template>
            <template v-if="isGroup" #after>
              <RecentDialogue
                :form="f"
                :base="f.base"
                group
                contact
                parent="平台"
              />
            </template>
          </Permissions>
          <details
            v-if="!member"
            class="options-row drawing"
            id="drawing-quota"
            tabindex="-1"
            :open="invalidDrawing"
          >
            <summary>
              <Paintbrush /><strong>绘图额度</strong
              ><span class="truncate">{{
                drawingFields.some(
                  ({ key }) =>
                    f.pinned.includes(key) || f.rules[key] !== f.base[key],
                )
                  ? "已单独调整"
                  : "沿用上级额度"
              }}</span
              ><ChevronDown />
            </summary>
            <div class="stack tight">
              <small class="muted"
                >留空沿用上级额度，填 0 关闭绘图，填 -1
                不单独限额。全局总量仍适用。</small
              >
              <div class="fields">
                <DrawingQuotaField
                  v-for="field in drawingFields"
                  :key="field.key"
                  :label="field.title"
                  :scope="isGroup ? '本群' : '本次私聊'"
                  :base="field.global === 'session_auto' ? 2 : 5"
                  :help="
                    field.global === 'session_auto'
                      ? '角色主动分享绘图时使用。群内所有成员共用这份额度。'
                      : '收到明确的绘图请求时使用。群内所有成员共用这份额度。'
                  "
                  :parent="f.base[field.key] != null ? '平台' : '全局'"
                  :inherited="
                    f.base[field.key] ??
                    state.host.preferences?.drawing_limits?.[field.global] ??
                    (field.global === 'session_auto' ? 2 : 5)
                  "
                  :model-value="
                    f.pinned.includes(field.key) ||
                    f.rules[field.key] !== f.base[field.key]
                      ? f.rules[field.key]
                      : null
                  "
                  @update:model-value="setDrawing(field.key, $event)"
                />
              </div>
              <p v-if="invalidDrawing" class="danger-text">
                绘图额度应为 -1 至 10000 的整数。
              </p>
            </div>
          </details>
          <DialogRow
            v-if="person.person"
            title="账号限制"
            :summary="f.account_denied.length + ' 项'"
            :record="f"
          >
            <div class="stack">
              <div class="callout warn">适用于此角色下的私聊和所有群聊。</div>
              <div class="chip-group">
                <label v-for="(name, k) in permissions" :key="k" class="chip"
                  ><UiInput
                    type="checkbox"
                    v-model="f.account_denied"
                    :value="k"
                  />禁止{{ name }}</label
                >
              </div>
            </div>
          </DialogRow>
          <ResetButton
            group
            label="恢复权限继承"
            :disabled="
              !permissionKeys.some(
                (k) =>
                  f.permissions[k] && f.permissions[k].effect !== 'inherit',
              )
            "
            @reset="
              permissionKeys.forEach((k) => {
                if (person?.permissions[k])
                  f.permissions[k] = { effect: 'inherit', expires_at: null };
                else delete f.permissions[k];
              })
            "
          />
        </template>
        <DraftActions
          :draft="draft"
          :revision="person.revision"
          :invalid="invalidBounds || invalidDrawing"
          label="保存修改"
          @save="save"
          @reset="load(person, true)"
        >
          <UiButton v-if="invalidDrawing" class="link" @click="tab = 'access'"
            >修正绘图额度</UiButton
          >
          <UiButton
            v-if="invalidBounds"
            class="link"
            @click="showSection('relation')"
          >
            修正亲密度范围
          </UiButton>
          <UiButton
            class="tertiary danger-text"
            v-if="person.person && panel === 'profile'"
            @click="start('forget')"
          >
            <Trash2 />删除资料
          </UiButton>
        </DraftActions>
      </div>
    </section>
  </div>
  <Bulk
    v-if="mode === 'bulk'"
    :items="checked"
    @close="mode = ''"
    @saved="batch"
  />
  <Sheet
    v-if="relatedOpen"
    title="关联资料"
    center
    @close="relatedOpen = false"
  >
    <Filter v-model="related.search" placeholder="搜索昵称、群名或备注" />
    <Feedback
      v-if="related.error || (related.loading && !related.rows.length)"
      :error="related.error"
      :loading="related.loading"
      @retry="related.load()"
    />
    <div v-else class="stack tight">
      <UiButton
        v-for="linked in related.rows"
        :key="linked.id"
        class="secondary linked-profile"
        @click="jumpRelated(linked)"
      >
        <span>{{
          linked.kind === "private"
            ? "私聊 · " + linked.label
            : (linked.group || "群成员") + " · " + linked.label
        }}</span><ChevronRight />
      </UiButton>
      <p v-if="!related.rows.length" class="muted">没有匹配的关联资料。</p>
      <More :list="related" />
    </div>
  </Sheet>
  <Sheet
    v-else-if="mode && person"
    center
    :title="title[mode]"
    :sub="info.title + ' · ' + places[person.kind]"
    @close="mode = ''"
  >
    <template v-if="mode === 'pause' || mode === 'busy'"
      ><div class="row wrap">
        <UiButton class="soft" @click="end = state.clock + 3600"
          >一小时</UiButton
        ><UiButton class="soft" @click="end = state.clock + 86400"
          >一天</UiButton
        ><UiButton class="soft" @click="end = FOREVER">直到手动恢复</UiButton>
      </div>
      <label v-if="end !== FOREVER" class="field"
        >恢复时间<DateField v-model="end"
      /></label>
      <p v-else>将持续暂停此对象，直到手动恢复。</p>
    </template>
    <p class="callout warn" v-else-if="mode === 'forget'">
      将清除本场合的个人资料、关系、称呼、学习依赖和约定内容，停止采集。仅保留防重和用量等必要记录。云笺资料需在云笺中单独处理。此操作无法撤销。
    </p>
    <p v-else-if="mode === 'undo'">
      将恢复到最近一次变化之前的关系值和锁定状态。
    </p>
    <p v-else>只解除这一项限制。其他暂停、时段和授权会继续生效。</p>
    <template #footer
      ><UiButton class="secondary" @click="mode = ''">返回</UiButton
      ><UiButton
        :class="mode === 'forget' ? 'destructive' : 'primary'"
        v-check-dates
        @click="change"
        :disabled="!!state.busy"
      >
        确认{{ title[mode] }}
      </UiButton></template
    >
  </Sheet>
</template>
<style scoped>
.person-card .field-pairs .clear-remark {
  min-height: 30px;
  padding-block: 2px;
  white-space: nowrap;
}

@media (min-width: 761px) {
  .split.people {
    grid-template-columns: clamp(267px, 31%, 336px) minmax(0, 1fr);
  }
  .people .list-pane {
    min-height: 0;
    top: calc(var(--mast-height, 74px) + 14px);
    max-height: calc(100dvh - var(--mast-height, 74px) - 28px);
  }
  .people .detail-pane {
    min-height: 0;
    padding: clamp(22px, 1.8vw, 30px);
  }
}
@media (min-width: 761px) and (max-height: 575px) {
  .people .list-pane {
    position: static;
    max-height: 520px;
  }
}
.people .list-pane {
  padding: clamp(14px, 1.13vw, 18px);
}
.book-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 0 4px 12px;
}
.book-head h2 {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 18px;
}
.book-head span {
  color: var(--brand);
  font-size: 12px;
  padding: 3px 9px;
  border-radius: 999px;
  font-weight: 650;
  background: var(--soft);
}
.book-options {
  height: 34px;
  width: 34px;
  color: var(--muted);
  border-radius: 12px;
}
.book-options:hover,
.book-options[aria-expanded="true"],
.book-options.has-filters {
  color: var(--brand);
  background: var(--soft);
}
.book-options > svg {
  width: 20px;
  height: 20px;
}
.list-pane :deep(.filter) {
  border: 1px solid var(--line);
  border-radius: 16px;
}
.list-pane :deep(.filter:focus-within) {
  border-color: var(--berry);
}
.list-pane :deep(.filter input[type="search"]) {
  font-size: 13px;
  min-width: 0;
  background: transparent;
}
.list-pane :deep(.filter input[type="search"]:focus) {
  box-shadow: none;
}
.book-filters,
.person-tabs {
  width: 100%;
  display: flex;
  align-self: stretch;
  border-radius: 999px;
  outline: 1px solid var(--line);
  outline-offset: -1px;
  overflow-x: auto;
  flex-wrap: nowrap;
  flex: none;
}
.book-filters {
  margin-top: 13px;
}
.book-filters button,
.person-tabs button {
  flex: 1 0 auto;
  min-width: 0;
  font-size: 14px;
  font-weight: 550;
  padding-inline: 10px;
  white-space: nowrap;
}
.person-tabs button {
  min-height: 38px;
}
.book-filters button {
  font-size: 13px;
  padding-inline: 6px;
}
.group-back {
  margin: 12px 0 0;
  align-self: flex-start;
  max-width: 100%;
}
.platforms {
  display: flex;
  flex: none;
  gap: 6px;
  overflow-x: auto;
  margin-top: 12px;
  padding-bottom: 3px;
}
.platforms button {
  flex: none;
  white-space: nowrap;
  background: var(--subtle);
  color: var(--muted);
  border-radius: 10px;
  padding: 6px 9px;
  font-size: 12px;
  font-weight: 550;
}
.platforms button[aria-pressed="true"] {
  background: var(--soft);
  color: var(--brand);
}
.list-caption {
  margin: 14px 3px 9px;
}
.list-caption :is(.small, .check) {
  font-size: 13px;
  color: var(--muted);
  gap: 7px;
}
.list-caption .link {
  color: var(--brand);
}
.channel-heading {
  overflow-wrap: anywhere;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  margin: 12px 9px 7px;
}
.filter-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
  color: var(--muted);
  margin: 12px 3px 0;
}
.filter-status .link {
  flex: none;
}
.no-contacts {
  display: flex;
  margin: 0 auto 10px;
}
.list-rows {
  margin-top: 13px;
  flex: 1 1 auto;
}
.people .contact {
  min-height: 70px;
  border: 1px solid transparent;
  align-items: center;
  padding: 11px;
  gap: 11px;
  margin-bottom: 4px;
  border-radius: 17px;
}
.contact.selected {
  color: var(--brand);
  border-color: color-mix(in srgb, var(--berry) 58%, var(--line));
  background: var(--soft);
}
.contact :deep(.avatar) {
  width: 42px;
  height: 42px;
  border-radius: 50%;
  flex: none;
}
.contact strong {
  font-size: 15px;
}
.contact small,
.person-meta small {
  display: block;
  color: var(--muted);
  font-size: 12px;
}
.contact small {
  margin-top: 4px;
}
.contact > svg {
  color: var(--brand);
  width: 16px;
  flex: none;
}
.selected-mark {
  stroke-width: 2.75;
}
.contact-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: 999px;
  padding: 4px 9px;
  font-size: 12px;
  font-weight: 550;
  line-height: 1.45;
  color: var(--brand);
  background: var(--soft);
}
.contact > .contact-pill {
  flex: none;
  padding: 3px 7px;
  white-space: nowrap;
}
.muted-contact {
  color: var(--orange);
  background: var(--peach);
}
.group-contact {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.member-contact {
  color: var(--sky);
  background: var(--sky-bg);
}
.history-button {
  min-height: 50px;
  font-size: 13px;
}
.person-card {
  container-type: inline-size;
  gap: 18px;
}
.person-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 15px;
}
.person-head :deep(.avatar) {
  width: 58px;
  height: 58px;
  border-radius: 50%;
  font-size: 22px;
  flex: none;
}
.person-meta {
  margin-top: 7px;
  gap: 5px 10px;
}
.person-meta :is(.link, .tiny-action) {
  font-size: 12px;
  gap: 4px;
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
}
.person-meta :is(.link, .tiny-action) svg {
  width: 14px;
  height: 14px;
}
.tiny-action {
  color: var(--brand);
  font-weight: 550;
}
.primary-link {
  color: var(--orange);
}
.tiny-action:hover {
  text-decoration: underline;
}
.person-meta .contact-pill {
  overflow-wrap: anywhere;
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.head-actions .plan {
  padding-inline: 15px;
  white-space: nowrap;
}
.tools-button {
  background: var(--subtle);
  color: var(--muted);
  height: 42px;
  width: 42px;
}
.tools-button[aria-expanded="true"] {
  background: var(--soft);
  color: var(--brand);
}
.profile-heading,
.platform-names > div {
  max-width: 100%;
  overflow-wrap: anywhere;
}
.pending-block {
  display: grid;
  gap: 8px;
  margin-top: -3px;
  justify-items: start;
}
.pending-summary {
  max-width: 100%;
  border-radius: 999px;
  padding: 9px 14px;
  background: var(--peach);
  color: var(--orange);
  font-size: 13px;
  gap: 8px;
  text-align: left;
  line-height: 1.45;
}
.pending-summary :is(svg, b) {
  flex: none;
}
.pending-summary svg {
  width: 16px;
  height: 16px;
}
.pending-summary b {
  color: inherit;
  font-weight: 600;
  white-space: nowrap;
}
.pending-summary:hover b {
  text-decoration: underline;
}
.pending-summary .expanded {
  transform: rotate(180deg);
}
.pending-block small {
  font-size: 12px;
  padding-left: 8px;
}
.pending-items {
  width: 100%;
  max-height: 255px;
  overflow-y: auto;
  padding: 5px;
  background: var(--subtle);
  border-radius: 16px;
}
.pending-items button[aria-haspopup] {
  display: grid;
  width: 100%;
  gap: 12px;
  grid-template-columns: auto minmax(0, 1fr) auto;
  padding: 12px;
  border-radius: 13px;
  font-size: 14px;
  text-align: left;
}
.pending-items button[aria-haspopup]:hover {
  background: var(--surface);
}
.pending-items :is(time, svg) {
  font-size: 13px;
  color: var(--muted);
}
.pending-items svg {
  width: 15px;
}
.member-line,
.members,
.members button,
.options-row summary {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex-wrap: wrap;
}
.member-line {
  justify-content: flex-start;
  gap: 18px;
  padding: 2px 0 13px;
  border-bottom: 1px solid var(--line);
}
.member-line h3 {
  font-size: 15px;
  gap: 7px;
}
.member-line svg,
.access-title svg {
  color: var(--brand);
  width: 17px;
}
.members {
  flex: 1;
  min-width: min(200px, 100%);
  gap: 8px 15px;
}
.members button {
  font-size: 13px;
  gap: 6px;
  max-width: 130px;
  flex-wrap: nowrap;
}
.members :deep(.avatar) {
  width: 28px;
  height: 28px;
  flex: none;
  font-size: 12px;
  border-radius: 50%;
}
.members .link {
  margin-left: auto;
}
.members strong {
  font-weight: 500;
}
.members button:hover {
  color: var(--brand);
}
.options-row {
  border-top: 1px solid var(--line);
  padding: 10px 0;
}
.options-row summary {
  list-style: none;
  cursor: pointer;
  flex-wrap: nowrap;
  font-size: 14px;
  padding: 3px;
  min-height: 34px;
  border-radius: 10px;
}
.options-row summary::-webkit-details-marker {
  display: none;
}
.options-row summary:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: 4px;
}
.options-row summary > svg {
  color: var(--brand);
  width: 17px;
  height: 17px;
  flex: none;
}
.options-row summary strong {
  white-space: nowrap;
  font-weight: 600;
}
.options-row summary > span {
  color: var(--muted);
  font-size: 13px;
  margin-left: auto;
}
.options-row summary .contact-pill {
  color: var(--brand);
  background: var(--soft);
  gap: 6px;
  min-width: 0;
  max-width: 62%;
}
.options-row summary .contact-pill svg {
  width: 13px;
  height: 13px;
}
.options-row summary:hover strong {
  color: var(--brand);
}
.options-row[open] summary > svg:last-child {
  transform: rotate(180deg);
}
.options-row > div {
  margin-top: 16px;
  padding-bottom: 8px;
}
.profile-content {
  display: flex;
  flex-direction: column;
  gap: 15px;
  min-width: 0;
}
.profile-content > .names {
  padding: 12px 0;
  border-top: 0;
  border-bottom: 1px solid var(--line);
  margin-top: -10px;
}
.names summary .contact-pill {
  margin-left: 20px;
  padding: 5px 12px;
}
.names summary .contact-pill + svg {
  margin-left: auto;
}
.identity {
  flex-wrap: wrap;
  gap: 5px 10px;
  min-width: 0;
}
.identity .primary-link {
  color: var(--orange);
  font-size: 12px;
  gap: 4px;
}
.identity .primary-link svg {
  width: 15px;
  height: 15px;
}
.profile-quick {
  display: grid;
  gap: 16px;
}
.profile-section-head {
  margin-top: 6px;
  border-top: 1px solid var(--line);
  padding-top: 19px;
}
.profile-section-head span {
  font-size: 13px;
  color: var(--muted);
}
.profile-section-head h3 {
  font-size: 16px;
}
.profile-chapters {
  display: grid;
  min-width: 0;
  padding-inline: 15px;
  background: var(--subtle);
  border-radius: 16px;
}
.profile-chapters .options-row:first-child {
  border-top: 0;
}
.profile-chapters .options-row[open] {
  padding-bottom: 15px;
}
.options-row.drawing {
  padding-bottom: 0;
}
.access-pane .access-title {
  font-size: 16px;
  margin-bottom: -12px;
}
.platform-names {
  background: var(--subtle);
  border-radius: 16px;
  padding: 13px 15px;
  justify-content: flex-start;
  gap: 12px 36px;
}
.platform-names small {
  font-size: 12px;
  color: var(--muted);
}
.platform-names h3 {
  font-size: 14px;
  font-weight: 550;
}
.detail-pane :deep(footer.sticky-actions) {
  position: sticky;
  z-index: 2;
  bottom: 0;
  padding-block: 12px;
}
.detail-pane :deep(:is(input, textarea)) {
  scroll-margin-bottom: 140px;
}
@container (max-width:555px) {
  .person-head {
    grid-template-columns: auto minmax(0, 1fr);
    gap: 12px;
  }
  .person-head :deep(.avatar) {
    width: 50px;
    height: 50px;
    font-size: 19px;
  }
  .head-actions {
    grid-column: 1/-1;
    justify-content: flex-end;
  }
  .head-actions .plan {
    flex: 1;
  }
  .person-tabs button {
    padding-inline: 6px;
    font-size: 13px;
  }
  .person-meta {
    gap: 5px 8px;
  }
  .person-card .fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .profile-section-head {
    flex-wrap: wrap;
    gap: 8px;
  }
}
@container (max-width:380px) {
  .profile-chapters {
    padding-inline: 11px;
  }
  .profile-chapters .options-row summary {
    flex-wrap: wrap;
    gap: 4px 8px;
  }
  .profile-chapters .options-row summary span {
    flex-basis: 100%;
    order: 4;
    padding-left: 25px;
  }
  .profile-chapters .options-row summary svg:last-child {
    margin-left: auto;
  }
  .member-line {
    gap: 10px;
  }
  .members {
    flex: 1 0 100%;
  }
  .profile-content > .names {
    margin-top: -4px;
  }

  .pending-summary {
    border-radius: 16px;
    width: 100%;
    font-size: 12px;
    gap: 6px;
    padding: 10px 12px;
  }
  .pending-items button[aria-haspopup] {
    gap: 6px;
    padding: 10px 8px;
    font-size: 13px;
  }
  .pending-items time {
    font-size: 12px;
    max-width: 100px;
  }
  .person-tabs button {
    padding-inline: 4px;
  }
}
@media (max-width: 760px) {
  .person-card {
    gap: 16px;
  }
  .book-filters button,
  .person-tabs button {
    min-height: 37px;
  }
  .contact {
    min-height: 70px;
  }
  .book-options {
    width: 37px;
    height: 37px;
  }
  .book-head {
    margin-bottom: 8px;
  }

  .list-rows {
    flex: none;
  }
  .detail-pane :deep(footer.sticky-actions) {
    bottom: calc(68px + env(safe-area-inset-bottom));
  }
}
</style>
