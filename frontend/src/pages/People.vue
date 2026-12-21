<script setup lang="ts">
import DialogRow from "../components/DialogRow.vue";
import Closeness from "../components/Closeness.vue";
import ContactProfileField from "../components/ContactProfileField.vue";
import SearchSelect from "../components/SearchSelect.vue";
import HelpTip from "../components/HelpTip.vue";
import OutputLinks from "../components/OutputLinks.vue";
import ResetButton from "../components/ResetButton.vue";
import { capabilities, contactRules, same } from "../contactPolicy";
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
  MessageCircleMore,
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
import { permissions, places } from "../labels";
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
import Toggle from "../components/Toggle.vue";
const Bulk = defineAsyncComponent(() => import("../components/Bulk.vue"));
const Suggest = defineAsyncComponent(() => import("../components/Suggest.vue"));
const PolicyEditor = defineAsyncComponent(
  () => import("../components/PolicyEditor.vue"),
);
const tab = ref(
  state.args.focus === "address" ? "address" : state.args.tab || "profile",
);
const kind = ref(state.args.kind || ""),
  group = ref(state.args.group || ""),
  adapter = ref<string>(state.args.adapter || ""),
  modified = ref(false);
const list = useList("people", () => ({
  kind: kind.value,
  group: group.value,
  adapter: adapter.value,
  modified: modified.value,
}));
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
const id = ref<string>(state.args.id || ""),
  mode = ref(""),
  pos = ref(0);
const check = ref(false),
  checked = ref<Row[]>([]);
const end = ref<number | null>(null);
const current = useLoad(
  async () => (id.value ? api("person", { id: id.value }, true) : {}),
  () => id.value,
);
const person = computed(() =>
  current.data.value?.id === id.value ? current.data.value : null,
);
const relatedOpen = ref(false);
const related = useList("people", () => ({ contact: id.value }), 120, () => relatedOpen.value && !!id.value);
function openRelated() {
  related.search = "";
  relatedOpen.value = true;
}
function jumpRelated(linked: Row) {
  relatedOpen.value = false;
  go("people", { id: linked.id, kind: linked.kind, group: linked.kind === "member" ? linked.audience : "", groupLabel: linked.group, tab: "profile" });
}
const { info } = useDirectory(() => person.value, { detail: true });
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
const member = computed(() => person.value?.kind === "member");
const fields = [
  "profile",
  "permissions",
  "rules",
  "address",
  "relation",
  "account_denied",
];
const tabs: Record<string, string> = {
  profile: "资料",
  address: "称呼",
  relation: "关系",
  policy: "联系策略",
  access: "权限",
};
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
function resetDrawing(key: string) {
  f.value.pinned = f.value.pinned.filter((k: string) => k !== key);
  f.value.rules[key] = f.value.base[key];
}
function setDrawing(key: string, event: Event) {
  const value = (event.target as HTMLInputElement).value;
  if (!value) {
    resetDrawing(key);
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
  base: p.inherited,
  pinned: Object.keys(p.rules),
  rules: { ...p.inherited, ...p.rules },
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
const diff = computed(() =>
  person.value
    ? fields.filter((k) =>
        k === "rules"
          ? !same(contactRules(f.value), person.value!.rules)
          : !same(values(person.value!)[k], f.value[k]),
      )
    : [],
);
const choices = computed(() =>
  isGroup.value ? ["profile", "policy", "access"] : Object.keys(tabs),
);
const templates = useLoad(
  async () => (tab.value === "relation" ? api("world", {}, true) : {}),
  () => tab.value,
);
function load(p: Row, fresh = false, target = true) {
  draft.open("person/" + p.id, values(p), fresh);
  if (!choices.value.includes(tab.value)) tab.value = "profile";
  if (target && state.args.focus) focus(state.args.focus);
}
watch(person, (p, prev) => {
  if (p) load(p, false, p.id !== prev?.id);
});
let refreshingRelation = false;
const relationRefresh = window.setInterval(async () => {
  if (
    tab.value !== "relation" ||
    !person.value ||
    draft.dirty ||
    state.busy ||
    current.loading.value ||
    document.hidden ||
    refreshingRelation
  )
    return;
  const selected = id.value;
  refreshingRelation = true;
  try {
    const latest = await api("person", { id: selected }, true);
    if (
      id.value === selected &&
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
  () => [list.rows, state.narrow],
  () => {
    if (!state.narrow && !id.value && list.rows.length && !check.value)
      id.value = list.rows[0].id;
  },
);
function choose(p: Row) {
  if (state.busy) return;
  if (check.value) {
    if (checked.value.some((r) => r.id === p.id))
      checked.value = checked.value.filter((r) => r.id !== p.id);
    else if (checked.value.length < 50) checked.value.push(p);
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
function schedule(topic = "") {
  state.planSeed = {
    id: id.value,
    kind: person.value!.kind,
    label: info.value.title,
    topic,
  };
  state.newPlan = true;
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
      ...pick(f.value, diff.value),
    };
    if (body.rules) body.rules = contactRules(f.value);
    if (body.permissions)
      body.permissions = Object.fromEntries(
        Object.entries(f.value.permissions).filter(
          ([k, v]) => !same(v, person.value!.permissions[k]),
        ),
      );
    await api("person_save", body);
    draft.discard();
    state.version++;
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
      } else if (op === "undo") await api("person_undo", q);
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
      }
      mode.value = "";
      state.version++;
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
  <div class="split people" :class="{ drilled: !!id && !check }">
    <section class="card list-pane" aria-label="用户与群聊">
      <div
        v-if="!group && list.platforms.length > 1"
        class="platforms"
        role="group"
        aria-label="按平台筛选"
      >
        <button type="button" :aria-pressed="!adapter" @click="adapter = ''">
          全部平台
        </button>
        <button
          v-for="item in list.platforms"
          :key="item.adapter"
          type="button"
          :aria-pressed="adapter === item.adapter"
          @click="adapter = item.adapter"
        >
          {{ channel(item) }} <span>{{ item.count }}</span>
        </button>
      </div>
      <Filter
        v-model="list.search"
        placeholder="搜索备注、昵称、群名、别名或账号"
      />
      <div class="row between list-caption">
        <label v-if="!group" class="select-quiet"
          ><SearchSelect
            v-model="kind"
            label="按场合查找"
            :options="{
              '': '用户与群聊',
              private: '私聊',
              group: '群聊',
              member: '群成员',
            }"
        /></label>
        <button
          v-else
          class="link"
          @click="go('people', { id: group, adapter })"
        >
          <ChevronLeft />返回群资料
        </button>
        <label class="check small"
          ><input type="checkbox" v-model="modified" />只看改过的</label
        >
      </div>
      <div v-if="group" class="muted small truncate">
        {{ state.args.groupLabel }}
      </div>
      <div class="list-rows">
        <section
          v-for="section in sections"
          :key="section.name"
          :aria-label="section.name"
        >
          <h3 class="channel-heading">{{ section.name }}</h3>
          <button
            class="list-row contact"
            v-for="r in section.rows"
            :key="r.id"
            :aria-pressed="
              check ? checked.some((v) => v.id === r.id) : r.id === id
            "
            :aria-controls="check ? undefined : 'contact-editor'"
            :class="{
              selected: check
                ? checked.some((v) => v.id === r.id)
                : r.id === id,
            }"
            @click="choose(r)"
          >
            <component
              v-if="check"
              :is="checked.some((v) => v.id === r.id) ? SquareCheck : Square"
              aria-hidden="true"
            />
            <AudienceLabel :person="r" grouped />
            <small v-if="r.muted > state.clock" class="warm-text">已暂停</small>
            <span v-if="!check" class="edit-contact"
              ><PencilLine aria-hidden="true" />编辑</span
            >
          </button>
        </section>
        <More
          :list="list"
          :empty="list.search ? '没有匹配的用户或群聊' : '暂无会话'"
        />
      </div>
      <div v-if="check" class="row between sticky-actions">
        <button
          class="link"
          @click="
            check = false;
            checked = [];
          "
        >
          退出批量</button
        ><button
          class="primary"
          :disabled="!checked.length"
          @click="mode = 'bulk'"
        >
          批量修改 · {{ checked.length }}/50
        </button>
      </div>
      <button v-else class="history-button" @click="check = true">
        <ListChecks />批量调整策略与权限<ChevronRight />
      </button>
    </section>
    <section
      ref="editor"
      class="card detail-pane"
      id="contact-editor"
      tabindex="-1"
      :aria-label="person ? '编辑' + info.title : '资料编辑'"
    >
      <button class="mobile link back" @click="back">
        <ChevronLeft />返回列表
      </button>
      <Feedback
        v-if="check"
        empty="批量编辑"
        :description="'已选择 ' + checked.length + ' / 50'"
      />
      <Feedback
        v-else-if="!person || f.id !== id"
        :loading="!!id && current.loading.value"
        :error="current.error.value"
        @retry="current.reload()"
        empty="选择用户或群聊"
      />
      <div class="stack" v-else>
        <div class="row wrap">
          <Avatar :label="info.title" :group="isGroup" :image="info.avatar" />
          <div class="grow">
            <h2 class="profile-heading">{{ info.title }}</h2>
            <p>
              {{
                [places[person.kind], channel(person)]
                  .filter(Boolean)
                  .join(" · ")
              }}
              <button
                v-if="member"
                class="link"
                @click="go('people', { id: person.audience })"
              >
                {{ info.groupName }}<ChevronRight />
              </button>
            </p>
          </div>
          <button v-if="isGroup" class="secondary" @click="members(person)">
            <Users />群成员 · {{ person.members }}
          </button>
          <button
            v-else
            type="button"
            class="secondary"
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
          </button>
        </div>
        <OutputLinks
          :key="id"
          :contact="id"
          channel="all"
          embedded
          :caption="info.title"
        >
          <button v-if="!member" class="plan" @click="schedule()">
            <span><CalendarPlus /></span>新建安排
          </button>
          <button
            v-if="!member"
            class="pending"
            @click="go('outreach', { contact: id })"
          >
            <span><MessageCircleMore /></span>主动消息
          </button>
          <button
            class="pause"
            @click="start(person.pause > state.clock ? 'resume' : 'pause')"
          >
            <span
              ><Play v-if="person.pause > state.clock" /><Pause v-else /></span
            >{{ person.pause > state.clock ? "恢复联系" : "暂停联系" }}
          </button>
          <button
            class="busy"
            @click="start(person.busy > state.clock ? 'free' : 'busy')"
          >
            <span
              ><CircleCheck v-if="person.busy > state.clock" /><Clock3
                v-else /></span
            >{{ person.busy > state.clock ? "结束忙碌" : "设置忙碌" }}
          </button>
        </OutputLinks>
        <div
          v-if="person.pause > state.clock || person.busy > state.clock"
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
        <div class="segmented person-tabs" role="group" aria-label="编辑内容">
          <button
            v-for="k in choices"
            :key="k"
            :class="{ active: tab === k }"
            :aria-pressed="tab === k"
            @click="tab = k"
          >
            {{ tabs[k] }}
          </button>
        </div>
        <template v-if="tab === 'profile'">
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
            <div v-if="!isGroup">
              <small>实际称呼</small>
              <h3>{{ person.effective_address.name || "不称呼" }}</h3>
            </div>
            <div>
              <small>最近互动</small>
              <h3>{{ when(person.last_in) }}</h3>
            </div>
          </div>
          <section v-if="person.linked_profiles_total" class="stack tight">
            <div class="row between"><h3>关联资料</h3><button v-if="person.linked_profiles_total > 3" class="secondary" @click="openRelated">查看全部（{{ person.linked_profiles_total }}）<ChevronRight /></button></div>
            <div class="linked-profiles">
              <button v-for="linked in person.linked_profiles" :key="linked.id" class="secondary linked-profile" @click="jumpRelated(linked)">
                <span>{{ linked.kind === "private" ? "私聊 · " + linked.name : (linked.group || "群成员") + " · " + linked.name }}</span><ChevronRight />
              </button>
            </div>
          </section>
          <div class="row between profile-section-head">
            <h3>基础资料</h3>
            <div class="row tight">
              <span
                >模型自动整理<HelpTip
                  text="从实际交流中更新资料。点击字段旁的锁定图标即可保留当前内容，手动编辑始终可用。" /></span
              ><Toggle v-model="f.profile.auto_update" label="自动整理资料" />
            </div>
          </div>
          <div class="fields">
            <div class="field">
              <div class="row between">
                <span
                  ><label for="contact-remark">备注</label
                  ><HelpTip
                    label="备注显示范围"
                    :text="
                      isGroup
                        ? '群备注优先于平台群名显示。'
                        : '备注仅在这里优先显示。实际称呼在「称呼」中设置。'
                    "
                /></span>
                <button
                  type="button"
                  v-if="f.profile.label"
                  class="link"
                  @click="f.profile.label = ''"
                >
                  清空备注
                </button>
              </div>
              <input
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
          <div v-if="!isGroup" class="fields">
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
          <div v-else class="fields">
            <ContactProfileField
              :profile="f.profile"
              field="purpose"
              title="群聊定位"
              placeholder="如游戏交流、技术讨论"
            />
            <ContactProfileField
              :profile="f.profile"
              field="group_atmosphere"
              title="群聊氛围"
              placeholder="如轻松活泼、专业严谨"
            />
            <ContactProfileField
              :profile="f.profile"
              field="group_culture"
              title="群聊文化与习惯"
            />
            <ContactProfileField
              :profile="f.profile"
              field="expertise"
              title="群友关注的领域"
              kind="tags"
            />
            <ContactProfileField
              :profile="f.profile"
              field="group_activities"
              title="共同活动"
              kind="tags"
            />
          </div>
          <div class="profile-section-head"><h3>兴趣与话题</h3></div>
          <div class="fields">
            <ContactProfileField
              :profile="f.profile"
              field="interest"
              :title="isGroup ? '群聊兴趣' : '兴趣'"
              kind="tags"
            />
            <ContactProfileField
              :profile="f.profile"
              field="avoidance"
              title="避开话题"
              kind="tags"
              :lockable="false"
            />
            <template v-if="!isGroup">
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
          <div class="profile-section-head"><h3>交流偏好</h3></div>
          <div class="fields">
            <ContactProfileField
              v-if="isGroup"
              :profile="f.profile"
              field="group_participation"
              title="角色参与偏好"
              placeholder="适合主动参与的讨论及发言习惯"
            />
            <ContactProfileField
              v-else
              :profile="f.profile"
              field="purpose"
              title="相处偏好"
            />
            <ContactProfileField
              :profile="f.profile"
              field="reply_preference"
              title="回复偏好"
              placeholder="语气、详略、表达形式"
            />
            <template v-if="!isGroup">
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
              <ContactProfileField
                :profile="f.profile"
                field="contact_preference"
                title="主动联系偏好"
              />
            </template>
          </div>
          <label class="field" v-if="isGroup"
            >群规则<textarea
              v-model.trim="f.profile.group_rules"
              maxlength="600"
              placeholder="可以接话的场景与本群禁忌"
            />
          </label>
          <DialogRow
            title="边界、印象与笔记"
            :record="f.profile"
            :summary="f.profile.impression || f.profile.note || undefined"
          >
            <div class="stack">
              <label class="field"
                >交流边界<textarea
                  v-model="f.profile.boundaries"
                  maxlength="600"
                />
              </label>
              <label class="field"
                >近期印象<input v-model="f.profile.impression" maxlength="600"
              /></label>
              <label class="field"
                >印象有效至<DateField v-model="f.profile.impression_until"
              /></label>
              <label class="field"
                >本场合笔记<textarea v-model="f.profile.note" maxlength="600" />
              </label>
            </div>
          </DialogRow>
          <Suggest
            v-if="!isGroup"
            :person="person"
            @plan="schedule"
            @details="(t) => (tab = t)"
          />
        </template>
        <template v-if="tab === 'address' && person.person">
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
            >首选称呼<input
              maxlength="120"
              v-model.trim="f.address.preferred"
              :disabled="
                f.profile.address_lock || person.address_source === 'self'
              "
          /></label>
          <template v-if="!f.profile.address_lock">
            <label class="field"
              >识别别名<Tags
                v-model="f.address.aliases"
                placeholder="仅用于搜索，可输入多个"
            /></label>
            <label class="field"
              >禁用称呼<Tags
                v-model="f.address.forbidden"
                placeholder="即使显示名相同也不使用"
            /></label>
            <ResetButton
              group
              label="恢复跟随显示名"
              v-if="person.address_source !== 'self'"
              :disabled="f.address.mode === 'inherit' && !f.address.preferred"
              @reset="
                f.address.mode = 'inherit';
                f.address.preferred = '';
              "
            />
          </template>
          <button
            v-if="member"
            class="link"
            @click="
              tab = 'access';
              focus('permission-mention');
            "
          >
            设置平台点名权限<ChevronRight />
          </button>
        </template>
        <template v-if="tab === 'relation' && person.person">
          <Closeness
            :key="person.id"
            :form="f"
            :person="person"
            :config="templates.data.value?.config"
            :invalid="invalidBounds"
            :changed="diff.includes('relation')"
          />
          <label
            v-if="
              Object.keys(templates.data.value?.config?.templates || {}).length
            "
            class="field"
            >套用关系预设<SearchSelect
              :model-value="f.relation.template || ''"
              placeholder="选择预设"
              @change="templateChange"
              label="套用关系预设"
              :options="[
                { value: '', title: '选择预设' },
                ...Object.keys(templates.data.value!.config.templates).map(
                  (value) => ({ value, title: value }),
                ),
              ]"
          /></label>
          <label class="field"
            >关系名称<input v-model="f.relation.template" maxlength="120"
          /></label>
          <label class="row" v-for="(name, key) in axes" :key="key"
            ><span style="min-width: 62px">{{ name }}</span
            ><input
              class="grow"
              type="range"
              min="0"
              max="100"
              v-model.number="f.relation[key]"
            /><b>{{ f.relation[key] }}</b></label
          >
          <div class="row between">
            锁定关系，停止自动调整<Toggle
              label="锁定关系"
              v-model="f.relation.locked"
            />
          </div>
          <div class="fields">
            <label class="field"
              >亲密度下限<input
                type="number"
                min="0"
                max="100"
                v-model.number="f.profile.relation_min" /></label
            ><label class="field"
              >亲密度上限<input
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
            >对这个人的态度<textarea
              v-model="f.profile.attitude"
              maxlength="600"
            />
          </label>
          <DialogRow
            title="关系变化"
            :summary="person.history.length + ' 条'"
            v-slot="{ close }"
          >
            <div v-for="h in person.history" :key="h.id" class="fact wrap">
              <span
                >{{ events[h.kind] || "互动" }} · {{ h.before }} → {{ h.after }}
                {{ h.revoked_at ? "已撤销" : "" }}</span
              ><time>{{ when(h.created_at) }}</time>
            </div>
            <button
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
            </button>
            <p v-else>没有可撤销的关系变化。</p>
          </DialogRow>
        </template>
        <PolicyEditor
          v-if="tab === 'policy'"
          :key="id"
          :form="f"
          :base="f.base"
          :detail="person"
          level="contact"
        />
        <template v-if="tab === 'access'">
          <h3>
            {{
              isGroup ? "本群及其成员" : member ? "本群成员" : "当前私聊"
            }}权限<HelpTip
              label="权限优先级"
              text="上级限制优先。保存时重新计算生效权限。"
            />
          </h3>
          <section v-if="!member" class="stack tight">
            <h3>
              绘图额度
              <HelpTip
                text="当前会话的每日绘图上限，留空继承默认额度，0 禁用，-1 不限。全局总量仍适用。"
              />
            </h3>
            <div class="fields">
              <label
                v-for="field in drawingFields"
                :key="field.key"
                class="field"
              >
                <div class="row between">
                  <span>{{ field.title }}</span><ResetButton
                    v-if="
                      f.pinned.includes(field.key) ||
                      f.rules[field.key] !== f.base[field.key]
                    "
                    :label="field.title"
                    @reset="resetDrawing(field.key)"
                  />
                </div>
                <input
                  type="number"
                  min="-1"
                  max="10000"
                  :aria-label="field.title"
                  :value="f.rules[field.key] ?? ''"
                  :placeholder="
                    '继承 · ' +
                    (state.host.preferences?.drawing_limits?.[field.global] ??
                      (field.global === 'session_auto' ? 2 : 5)) +
                    ' 次/日'
                  "
                  @input="setDrawing(field.key, $event)"
                />
              </label>
            </div>
            <p v-if="invalidDrawing" class="danger-text">
              绘图额度应为 -1 至 10000 的整数。
            </p>
          </section>
          <Permissions
            v-model="f.permissions"
            :keys="controls"
            :detail="person"
          />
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
                  ><input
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
            title="恢复本页权限继承"
            :disabled="
              !controls.some(
                (k) =>
                  f.permissions[k] && f.permissions[k].effect !== 'inherit',
              )
            "
            @reset="
              controls.forEach((k) => {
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
          <button
            v-if="invalidBounds && tab !== 'relation'"
            class="link"
            @click="tab = 'relation'"
          >
            修正亲密度范围
          </button>
          <button
            class="tertiary danger-text"
            v-if="person.person && tab === 'profile'"
            @click="start('forget')"
          >
            <Trash2 />删除资料
          </button>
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
  <Sheet v-if="relatedOpen" title="关联资料" center @close="relatedOpen = false">
    <Filter v-model="related.search" placeholder="搜索昵称、群名或备注" />
    <Feedback v-if="related.error || (related.loading && !related.rows.length)" :error="related.error" :loading="related.loading" @retry="related.load()" />
    <div v-else class="stack tight">
      <button v-for="linked in related.rows" :key="linked.id" class="secondary linked-profile" @click="jumpRelated(linked)">
        <span>{{ linked.kind === "private" ? "私聊 · " + linked.label : (linked.group || "群成员") + " · " + linked.label }}</span><ChevronRight />
      </button>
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
        <button class="soft" @click="end = state.clock + 3600">一小时</button
        ><button class="soft" @click="end = state.clock + 86400">一天</button
        ><button class="soft" @click="end = FOREVER">直到手动恢复</button>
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
      ><button class="secondary" @click="mode = ''">返回</button
      ><button
        :class="mode === 'forget' ? 'destructive' : 'primary'"
        @click="change"
        :disabled="!!state.busy"
      >
        确认{{ title[mode] }}
      </button></template
    >
  </Sheet>
</template>
<style scoped>
.person-tabs {
  display: flex;
  max-width: 100%;
  overflow: auto;
  flex-wrap: nowrap;
}
.person-tabs button {
  flex: 1 0 auto;
  font-size: 14px;
  padding-inline: 10px;
  white-space: nowrap;
}
@media (max-width: 460px) {
  .person-tabs button {
    font-size: 13px;
    padding-inline: 6px;
  }
}
.platforms {
  display: flex;
  flex: none;
  gap: 6px;
  overflow-x: auto;
  padding-bottom: 10px;
}
.platforms button,
.edit-contact {
  flex: none;
  white-space: nowrap;
  background: var(--subtle);
  color: var(--muted);
  border-radius: 10px;
  padding: 7px 10px;
  font-size: 13px;
  font-weight: 550;
}
.platforms button[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
}
.channel-heading {
  overflow-wrap: anywhere;
  color: var(--muted);
  font-size: 13px;
  font-weight: 600;
  margin: 12px 9px 7px;
}
.edit-contact {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--accent);
  background: var(--soft);
  padding: 6px 9px;
}
.contact .edit-contact svg {
  color: inherit;
  width: 14px;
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
@media (max-width: 760px) {
  .detail-pane :deep(footer.sticky-actions) {
    bottom: calc(68px + env(safe-area-inset-bottom));
  }
}
@media (max-width: 420px), (min-width: 761px) and (max-width: 1100px) {
  .contact .edit-contact svg {
    display: none;
  }
}
.profile-heading,
.platform-names > div {
  max-width: 100%;
  overflow-wrap: anywhere;
}
.contact {
  min-height: 68px;
  align-items: center;
  padding: 11px 13px;
  margin-bottom: 4px;
}
.contact svg {
  color: var(--quiet);
  width: 16px;
}
.contact small {
  margin-top: 4px;
}
.contact .avatar {
  width: 36px;
  height: 36px;
}
</style>
