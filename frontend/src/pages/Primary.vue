<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import {
  UserRoundStar,
  UsersRound,
  UserRoundPlus,
  ShieldCheck,
  Gauge,
  MessageSquareShare,
  MessageCircle,
  Inbox,
  AudioLines,
  Image,
  Check,
  Heart,
} from "@lucide/vue";
import {
  action,
  api,
  current,
  focus,
  state,
  useList,
  worldTitle,
  type Row,
} from "../state";
import Feedback from "../components/Feedback.vue";
import HelpTip from "../components/HelpTip.vue";
import PrimaryList from "../components/PrimaryList.vue";
import ResetButton from "../components/ResetButton.vue";
import Sheet from "../components/Sheet.vue";
import Toggle from "../components/Toggle.vue";
import SaveDock from "../components/SaveDock.vue";

const defaults = {
  inherit_admin: true,
  weight: 135,
  starting_intimacy: 50,
  relay: true,
  receive: true,
  voice: true,
  vision: true,
  proactive: true,
};
type Preferences = typeof defaults;
const fields = Object.keys(defaults) as (keyof Preferences)[];
const capabilities = [
  {
    key: "proactive",
    label: "主动联系",
    icon: MessageCircle,
    help: "主要用户可直接收到角色日常、兴趣和话题延续，仍遵守角色与会话权限、频率和勿扰时段。",
  },
  {
    key: "relay",
    label: "发起转述",
    icon: MessageSquareShare,
    help: "从原私聊或群聊发送 /云栖 转述 目标 内容，按提示确认。目标也需允许接收转述。",
  },
  { key: "receive", label: "接收转述", icon: Inbox },
  { key: "voice", label: "语音回复", icon: AudioLines },
  { key: "vision", label: "图片理解", icon: Image },
] as const;
const kind = ref<"active" | "excluded">(
  state.args.list === "excluded" ? "excluded" : "active",
);
const adding = ref(state.args.list === "candidate");
const added = ref(0);
const pendingPrimary = shallowRef<{ row: Row; mode: "add" | "inherit" }>();
const effectivePrimary = computed(() => [
  ...capabilities.filter(cap => original.value[cap.key]).map(cap => cap.label),
  "按要求发表空间",
]);
const list = useList("primary", () => ({ kind: kind.value }), 140);
const candidates = useList(
  "primary",
  () => ({ kind: "candidate" }),
  140,
  () => adding.value,
);
const query =
  typeof state.args.q === "string" ? state.args.q.trim().slice(0, 120) : "";
if (adding.value) candidates.search = query;
else list.search = query;
const original = shallowRef<Preferences>({ ...defaults });
const draft = ref<Preferences>({ ...defaults });
const revision = ref(0);
const conflict = shallowRef<Row>();
const dirty = computed(() =>
  fields.filter((key) => draft.value[key] !== original.value[key]),
);
const validWeight = computed(
  () =>
    Number.isInteger(draft.value.weight) &&
    draft.value.weight >= 0 &&
    draft.value.weight <= 200,
);
const validIntimacy = computed(
  () =>
    Number.isInteger(draft.value.starting_intimacy) &&
    draft.value.starting_intimacy >= 0 &&
    draft.value.starting_intimacy <= 100,
);
const valid = computed(() => validWeight.value && validIntimacy.value);
const blocked = computed(() => !!state.busy || !!conflict.value);
const isDefault = computed(() =>
  fields.every((key) => draft.value[key] === defaults[key]),
);
let disposed = false;
onBeforeUnmount(() => {
  disposed = true;
});

function apply(stored: Row, keepDraft: boolean) {
  const changes = keepDraft
    ? Object.fromEntries(dirty.value.map((key) => [key, draft.value[key]]))
    : {};
  original.value = { ...stored.settings };
  draft.value = { ...stored.settings, ...changes };
  revision.value = stored.revision;
  conflict.value = undefined;
}
function observe(stored: Row) {
  if (
    !stored.settings ||
    stored.revision <= revision.value ||
    (conflict.value && stored.revision <= conflict.value.revision)
  )
    return;
  // Filters and account edits can refresh the roster while settings are still a draft.
  if (
    dirty.value.length &&
    fields.some((key) => stored.settings[key] !== original.value[key])
  ) {
    conflict.value = stored;
    return;
  }
  const external = revision.value > 0;
  apply(stored, true);
  // A newer revision can invalidate both the other panel and a paginated cursor.
  if (external) refresh();
  if (state.args.focus) focus(state.args.focus);
}
watch(() => list.summary, observe);
watch(() => candidates.summary, observe);
function reconcile(keepDraft: boolean) {
  if (!conflict.value) return;
  apply(conflict.value, keepDraft);
  refresh();
}
function refresh() {
  if (disposed) return;
  list.load(false, true);
  if (adding.value) candidates.load(false, true);
}
async function save() {
  if (blocked.value || !valid.value || !dirty.value.length) return;
  const settings = { ...draft.value };
  await action(async () => {
    const result = await api("primary_save", {
      revision: revision.value,
      settings,
    });
    apply({ settings, revision: result.revision }, false);
  }, "已保存主要用户设置");
  refresh();
}
function open() {
  added.value = 0;
  candidates.search = "";
  adding.value = true;
}
function requestChange(row: Row, mode: "add" | "exclude" | "inherit") {
  if (mode === "add" || (mode === "inherit" && row.admin && row.source === "excluded")) {
    pendingPrimary.value = { row, mode };
  } else void change(row, mode);
}
async function confirmPrimary() {
  const pending = pendingPrimary.value;
  if (!pending) return;
  pendingPrimary.value = undefined;
  await change(pending.row, pending.mode);
}
async function change(row: Row, mode: "add" | "exclude" | "inherit") {
  if (blocked.value) return;
  const target = adding.value ? candidates : list;
  if (target.loading || target.summary.revision !== revision.value) {
    refresh();
    return;
  }
  const done =
    mode === "add"
      ? row.source === "admin"
        ? "已在该登录账号的全部会话中设为主要用户"
        : "已添加主要用户"
      : mode === "exclude"
        ? "已从主要用户中排除"
        : row.admin
          ? "已恢复管理员继承"
          : row.source === "excluded"
            ? "已取消排除"
            : "已移出主要用户";
  await action(
    async () => {
      const result = await api("primary_save", {
        revision: revision.value,
        contact: row.id,
        mode,
      });
      revision.value = result.revision;
      if (adding.value) added.value++;
    },
    adding.value ? "" : done,
  );
  refresh();
}
</script>
<template>
  <Feedback
    v-if="!revision"
    :loading="list.loading"
    :error="list.error"
    @retry="list.load()"
  />
  <div v-else class="primary-page stack">
    <section class="card stack primary-rules">
      <header class="row between wrap">
        <div class="row grow">
          <span class="mini-icon brand"><UserRoundStar /></span>
          <div class="grow">
            <h2>主要用户设置</h2>
            <small class="truncate">{{ worldTitle(current) }}</small>
          </div>
        </div>
      </header>
      <SaveDock>
        <ResetButton
          label="恢复默认"
          title="恢复互动与权限设置，保留名单"
          :disabled="blocked || isDefault"
          @reset="draft = { ...defaults }"
        />
        <button
          class="primary"
          :disabled="blocked || !valid || !dirty.length"
          @click="save"
        >
          <Check />保存设置
        </button>
      </SaveDock>
      <div v-if="conflict" class="callout warn row between wrap" role="alert">
        <span>设置已在其他页面更新。</span>
        <div class="row wrap">
          <button class="secondary" @click="reconcile(false)">
            载入最新设置
          </button>
          <button class="primary" @click="reconcile(true)">保留我的修改</button>
        </div>
      </div>
      <div class="priorities">
        <div class="option">
          <ShieldCheck />
          <strong
            >继承 AstrBot 管理员<HelpTip
              label="管理员继承"
              text="跟随每个会话的 AstrBot 管理员配置，单独排除的用户除外。"
          /></strong>
          <Toggle
            label="继承 AstrBot 管理员"
            v-model="draft.inherit_admin"
            :disabled="blocked"
          />
          <ResetButton
            label="管理员继承"
            :disabled="
              blocked || draft.inherit_admin === defaults.inherit_admin
            "
            @reset="draft.inherit_admin = defaults.inherit_admin"
          />
        </div>
        <div class="weight">
          <div class="option">
            <Gauge />
            <strong
              >互动强度<HelpTip
                label="互动强度"
                text="100% 为常规强度。调至 0% 时，暂停自主提议和非点名接话，已明确约定的事项照常处理。"
            /></strong>
            <input
              type="range"
              v-model.number="draft.weight"
              aria-label="调整互动强度"
              :aria-valuetext="draft.weight + '%'"
              min="0"
              max="200"
              :disabled="blocked"
            />
            <label class="row"
              ><input
                aria-label="互动强度百分比"
                type="number"
                min="0"
                max="200"
                step="1"
                v-model.number="draft.weight"
                :aria-invalid="!validWeight"
                :disabled="blocked"
              />%</label
            >
            <ResetButton
              label="互动强度"
              :disabled="blocked || draft.weight === defaults.weight"
              @reset="draft.weight = defaults.weight"
            />
          </div>
          <small v-if="!validWeight" class="danger-text" role="alert"
            >请输入 0 至 200 的整数</small
          >
          <small v-else-if="draft.weight === 0" role="status"
            >已选暂停自主提议和非点名接话</small
          >
        </div>
        <div class="weight">
          <div class="option">
            <Heart />
            <strong
              >起始亲密度<HelpTip
                text="首次建立主要用户关系时使用当前百分比，已有关系保持各自的亲密度。"
            /></strong>
            <input
              type="range"
              v-model.number="draft.starting_intimacy"
              aria-label="调整主要用户起始亲密度"
              :aria-valuetext="draft.starting_intimacy + '%'"
              min="0"
              max="100"
              :disabled="blocked"
            />
            <label class="row">
              <input
                type="number"
                min="0"
                max="100"
                step="1"
                v-model.number="draft.starting_intimacy"
                aria-label="起始亲密度百分比"
                :aria-invalid="!validIntimacy"
                :disabled="blocked"
              />%
            </label>
            <ResetButton
              label="起始亲密度"
              :disabled="
                blocked ||
                draft.starting_intimacy === defaults.starting_intimacy
              "
              @reset="draft.starting_intimacy = defaults.starting_intimacy"
            />
          </div>
          <small v-if="!validIntimacy" class="danger-text" role="alert"
            >请输入 0 至 100 的整数</small
          >
        </div>
      </div>
      <div class="stack tight permissions">
        <h3>
          默认权限<HelpTip
            label="主要用户的默认权限"
            text="可在「用户与群聊」调整单个会话的权限。用户本人的选择及角色和群聊限制仍然有效。"
          />
        </h3>
        <div class="caps">
          <div
            class="option"
            v-for="cap in capabilities"
            :key="cap.key"
            :id="'primary-' + cap.key"
            tabindex="-1"
          >
            <component :is="cap.icon" />
            <strong
              >{{ cap.label
              }}<HelpTip
                v-if="'help' in cap"
                :label="cap.label"
                :text="cap.help"
            /></strong>
            <Toggle
              :label="cap.label"
              v-model="draft[cap.key]"
              :disabled="blocked"
            />
            <ResetButton
              :label="cap.label"
              :disabled="blocked || draft[cap.key] === defaults[cap.key]"
              @reset="draft[cap.key] = defaults[cap.key]"
            />
          </div>
        </div>
      </div>
    </section>
    <section class="card stack roster" aria-label="主要用户名单">
      <header class="row between wrap">
        <h2 class="row">
          <UsersRound />用户名单
          <HelpTip
            label="名单范围"
            text="手动添加和排除适用于当前角色、所选平台和登录账号下该用户的所有私聊与群聊。"
          />
        </h2>
        <button class="primary" :disabled="blocked" @click="open">
          <UserRoundPlus />添加用户
        </button>
      </header>
      <PrimaryList
        :list="list"
        :kind="kind"
        :blocked="blocked || list.summary.revision !== revision"
        @change="requestChange"
      >
        <div class="segmented" role="group" aria-label="查看名单">
          <button
            :class="{ active: kind === 'active' }"
            :aria-pressed="kind === 'active'"
            @click="kind = 'active'"
          >
            主要用户 {{ list.summary.active }}
          </button>
          <button
            :class="{ active: kind === 'excluded' }"
            :aria-pressed="kind === 'excluded'"
            @click="kind = 'excluded'"
          >
            已排除
          </button>
        </div>
      </PrimaryList>
    </section>
  </div>
  <Sheet
    v-if="adding"
    title="添加主要用户"
    :sub="worldTitle(current) + ' · 同一登录账号下的私聊与群聊一起生效'"
    @close="adding = false"
  >
    <div v-if="conflict" class="callout warn" role="alert">
      主要用户设置已更新。请先返回处理未保存的修改。
    </div>
    <PrimaryList
      kind="candidate"
      :list="candidates"
      :blocked="blocked || candidates.summary.revision !== revision"
      @change="requestChange"
    />
    <template #footer>
      <small v-if="added" class="grow good-text" role="status"
        >本次已添加 {{ added }} 人</small
      >
      <button
        :class="added ? 'primary' : 'secondary'"
        :disabled="!!state.busy"
        @click="adding = false"
      >
        {{ added ? "完成" : "关闭" }}
      </button>
    </template>
  </Sheet>
  <Sheet v-if="pendingPrimary" center title="确认设置主要用户" @close="pendingPrimary = undefined">
    <div class="stack">
      <p>将「{{ pendingPrimary.row.label }}」设为主要用户后，此人将在当前登录账号下获得更高的互动强度，并可能启用以下权限。</p>
      <div class="chip-group"><span class="badge brand" v-for="label in effectivePrimary" :key="label">{{ label }}</span></div>
      <p class="callout warn">请仅将信任的人设为主要用户。实际能力遵循当前角色及会话设置。</p>
    </div>
    <template #footer>
      <button class="secondary" @click="pendingPrimary = undefined">取消</button>
      <button class="primary" @click="confirmPrimary">确认设置</button>
    </template>
  </Sheet>
</template>
<style scoped>
.primary-page {
  container: primary-page / inline-size;
}
.primary-page h2 > svg,
.option > svg {
  color: var(--accent);
}
.primary-rules header .grow {
  min-width: 125px;
}
.primary-rules header .grow .grow {
  min-width: 0;
}
.tools {
  gap: 8px;
}
.priorities,
.caps {
  display: grid;
  align-items: start;
  gap: 16px 18px;
}
.priorities {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: center;
}
.priorities > .option {
  grid-column: 1 / -1;
}
.caps {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.permissions {
  border-top: 1px solid var(--line);
  padding-top: 16px;
}
.option {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}
.option > strong {
  flex: 1;
  font-size: 14px;
  font-weight: 550;
}
.option > svg {
  width: 17px;
}
.weight .option > strong {
  flex: none;
}
.weight input[type="range"] {
  flex: 1;
  margin: 0 5px;
  min-height: 32px;
}
.weight label {
  gap: 5px;
  font-size: 14px;
  color: var(--muted);
}
.weight label input {
  width: 72px;
  min-height: 36px;
  padding: 6px 8px;
  text-align: center;
}
.weight small {
  display: block;
  text-align: right;
  padding-right: 38px;
}
.roster {
  gap: 14px;
}
.roster .segmented {
  flex: none;
}
.roster h2 {
  gap: 8px;
}
@container primary-page (max-width: 920px) {
  .caps {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px 24px;
  }
}
@container primary-page (max-width: 710px) {
  .priorities {
    grid-template-columns: 1fr;
  }
  .primary-rules {
    gap: 14px;
  }
}
@container primary-page (max-width: 490px) {
  .caps {
    grid-template-columns: 1fr;
    gap: 8px;
  }
  .permissions {
    padding-top: 10px;
  }
  .tools {
    width: 100%;
    justify-content: space-between;
  }
  .primary-rules header .mini-icon {
    width: 36px;
    height: 36px;
  }
  .roster .primary {
    padding-inline: 10px;
    min-height: 40px;
  }
  .roster .segmented {
    width: 100%;
  }
}
@container primary-page (max-width: 365px) {
  .weight .option {
    flex-wrap: wrap;
  }
  .weight .option > strong {
    flex: 1;
  }
  .weight input[type="range"] {
    order: 1;
    flex-basis: 100%;
  }
  .roster h2 > svg {
    display: none;
  }
  .roster .primary {
    gap: 6px;
  }
}
</style>
