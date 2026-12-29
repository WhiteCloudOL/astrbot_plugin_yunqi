<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import {
  UsersRound,
  UserRoundPlus,
  Undo2,
  RefreshCw,
  ChevronDown,
  Check,
} from "@lucide/vue";
import {
  action,
  api,
  current,
  focus,
  state,
  ready,
  useDraft,
  useList,
  useLoad,
  worldTitle,
  type Row,
} from "../state";
import Feedback from "../components/Feedback.vue";
import HelpTip from "../components/HelpTip.vue";
import PrimaryList from "../components/PrimaryList.vue";
import PrimaryOptions from "../components/PrimaryOptions.vue";
import Sheet from "../components/Sheet.vue";
import SaveDock from "../components/SaveDock.vue";
import DraftReview from "../components/DraftReview.vue";
import SettingsHeading from "../components/SettingsHeading.vue";
import SettingScope from "../components/SettingScope.vue";

import {
  defaults,
  fields,
  metrics,
  capabilities,
  validPrimary,
  type Preferences,
} from "../primaryOptions";
const kind = ref<"active" | "excluded">(
  state.args.list === "excluded" ? "excluded" : "active",
);
const level = ref<string>(
  ready.value && (state.args.contact || state.args.level === "contact")
    ? "contact"
    : state.args.level === "adapter"
      ? "adapter"
      : "global",
);
const endpoint = ref<string>(state.args.endpoint || "");
const contact = ref<string>(state.args.contact || "");
const caption = ref<string>(state.args.label || "");
const platformLoading = ref(false);
const adding = ref(ready.value && state.args.list === "candidate");
const added = ref(0);
const pendingPrimary = shallowRef<{
  row: Row;
  mode: "add" | "inherit";
  revision: number;
}>();
// The directory is independent of the preferences being edited above it.
// Preview the representative chat's saved settings, never the current draft.
const {
  data: example,
  loading: exampleLoading,
  error: exampleError,
  reload: retryExample,
} = useLoad(
  async () => {
    const row = pendingPrimary.value?.row;
    if (!row) return {};
    return api(
      "platform_policy",
      { contact: row.kind === "member" ? row.audience : row.id },
      true,
    );
  },
  () => pendingPrimary.value?.row.id,
);
const effectivePrimary = computed(() => [
  ...capabilities
    .filter((cap) => example.value?.primary_settings?.[cap.key])
    .map((cap) => cap.label),
  "按要求发表空间",
]);
const list = useList(
  "primary",
  () => ({ kind: kind.value }),
  140,
  () => ready.value,
);
const candidates = useList(
  "primary",
  () => ({ kind: "candidate" }),
  140,
  () => ready.value && adding.value,
);
const query =
  typeof state.args.q === "string" ? state.args.q.trim().slice(0, 120) : "";
if (adding.value) candidates.search = query;
else list.search = query;
const edit = useDraft();
const original = computed<Preferences>(() => edit.form.original ?? defaults);
const draft = computed<Preferences>(() => edit.form.values ?? defaults);
const revision = ref("");
const inherited = computed<Preferences>(() => edit.form.inherited ?? defaults);
const conflict = shallowRef<Row>();
type Preference = keyof Preferences;
const pinned = computed<Preference[]>(() => edit.form.pinned ?? []);
const released = computed<Preference[]>({
  get: () => edit.form.released ?? [],
  set: (fields) => (edit.form.released = fields),
});
const samePins = computed(() =>
  pinned.value.filter(
    (key) =>
      original.value[key] === inherited.value[key] &&
      !released.value.includes(key),
  ),
);
const inherit = computed(() =>
  pinned.value.filter(
    (key) =>
      draft.value[key] === inherited.value[key] &&
      !samePins.value.includes(key),
  ),
);
function release(key: Preference) {
  if (samePins.value.includes(key)) released.value.push(key);
}
function undo() {
  edit.form.values = { ...original.value };
  released.value = [];
}
watch(
  draft,
  () => {
    // Changing a reset field again returns it to an ordinary explicit edit.
    released.value = released.value.filter(
      (key) => draft.value[key] === inherited.value[key],
    );
  },
  { deep: true, flush: "sync" },
);
const dirty = computed(() =>
  fields.filter(
    (key) =>
      draft.value[key] !== original.value[key] || released.value.includes(key),
  ),
);
const valid = computed(() => validPrimary(draft.value));
const review = computed(() => {
  function display(value: number | boolean) {
    if (typeof value === "boolean") return value ? "开启" : "关闭";
    return Number.isFinite(value) ? value + "%" : "未填写";
  }
  return dirty.value.map((key) => ({
    path: key,
    label:
      [...metrics, ...capabilities].find((x) => x.key === key)?.label ||
      "继承 AstrBot 管理员",
    before:
      display(original.value[key]) +
      (released.value.includes(key) ? " · 单独设置" : ""),
    after:
      display(draft.value[key]) +
      (inherit.value.includes(key)
        ? level.value === "contact"
          ? " · 沿用平台"
          : " · 沿用全局"
        : ""),
  }));
});
const selection = computed(() =>
  level.value === "adapter"
    ? { endpoint: endpoint.value }
    : level.value === "contact"
      ? { contact: contact.value }
      : {},
);
const chosen = computed(() =>
  level.value === "adapter"
    ? !!endpoint.value
    : level.value === "contact"
      ? !!contact.value
      : true,
);
const scopeName = computed(() =>
  level.value === "adapter"
    ? endpoint.value
    : level.value === "contact"
      ? caption.value || "当前会话"
      : "全局",
);
const {
  data: policy,
  loading,
  error,
  reload,
} = useLoad(
  async () =>
    chosen.value ? api("platform_policy", selection.value, true) : {},
  () => selection.value,
);
const heldHeight = ref(0);
const preferencePanel = ref<HTMLElement>();
watch(selection, () => {
  if (preferencePanel.value)
    heldHeight.value = preferencePanel.value.offsetHeight;
  revision.value = "";
  conflict.value = undefined;
});
const waiting = computed(() => loading.value || platformLoading.value);
const blocked = computed(
  () => !!state.busy || !!conflict.value || waiting.value,
);
let disposed = false;
onBeforeUnmount(() => {
  disposed = true;
});
function loadPreferences(stored: Row, fresh: boolean) {
  // Retain the inherited baseline as well as the edit. A change to the parent
  // while we were away must not silently become an explicit override.
  edit.open(
    "primary/" + JSON.stringify(selection.value),
    {
      revision: stored.revision,
      original: stored.primary_settings,
      values: stored.primary_settings,
      inherited: stored.primary_parent,
      pinned: fields.filter(
        (key) =>
          level.value !== "global" &&
          Object.hasOwn(stored.overrides?.primary || {}, key),
      ),
      released: [],
    },
    fresh,
  );
  revision.value = edit.form.revision;
  conflict.value = undefined;
}
function apply(stored: Row, keepDraft: boolean) {
  const resets = keepDraft ? inherit.value : [];
  const changes = keepDraft
    ? Object.fromEntries(
        dirty.value.map((key) => [
          key,
          resets.includes(key) ? stored.primary_parent[key] : draft.value[key],
        ]),
      )
    : {};
  loadPreferences(stored, true);
  Object.assign(draft.value, changes);
  released.value = resets.filter(
    (key) =>
      pinned.value.includes(key) &&
      original.value[key] === inherited.value[key],
  );
}
watch(policy, (stored) => {
  if (!stored?.primary_settings || stored.revision === revision.value) return;
  if (!revision.value) {
    loadPreferences(stored, false);
    if (state.args.focus) focus(state.args.focus);
    if (stored.revision === revision.value) return;
  }
  if (
    dirty.value.length &&
    fields.some(
      (key) =>
        stored.primary_settings[key] !== original.value[key] ||
        stored.primary_parent[key] !== inherited.value[key] ||
        (level.value !== "global" &&
          pinned.value.includes(key) !==
            Object.hasOwn(stored.overrides?.primary || {}, key)),
    )
  ) {
    conflict.value = stored;
    return;
  }
  apply(stored, true);
  if (state.args.focus) focus(state.args.focus);
});
function reconcile(keepDraft: boolean) {
  if (conflict.value) apply(conflict.value, keepDraft);
}
function refresh() {
  if (disposed || !ready.value) return;
  list.load(false, true);
  if (adding.value) candidates.load(false, true);
}
async function save() {
  if (
    blocked.value ||
    !valid.value ||
    !dirty.value.length ||
    !revision.value ||
    !chosen.value
  )
    return;
  const payload = {
    ...selection.value,
    revision: revision.value,
    primary_settings: { ...draft.value },
    ...(inherit.value.length
      ? { inherit: inherit.value.map((key) => "primary." + key) }
      : {}),
  };
  const success = await action(async () => {
    const result = await api("platform_policy_save", payload);
    if (!disposed) apply(result, false);
  }, "已保存主要用户设置");
  if (disposed) return;
  if (!success) reload();
  refresh();
}
watch(
  () => list.summary.revision,
  (next, prev) => {
    if (next && !prev && state.args.list && !adding.value)
      focus("primary-roster");
  },
);
function open() {
  added.value = 0;
  candidates.search = "";
  adding.value = true;
}
function closeList() {
  if (state.busy) return;
  adding.value = false;
  if (!added.value) return;
  kind.value = "active";
  list.search = "";
  focus("primary-roster");
}
function requestChange(row: Row, mode: "add" | "exclude" | "inherit") {
  if (
    mode === "add" ||
    (mode === "inherit" &&
      row.inherited_contexts > 0 &&
      row.source === "excluded")
  ) {
    pendingPrimary.value = {
      row,
      mode,
      revision: (adding.value ? candidates : list).summary.revision,
    };
  } else void change(row, mode);
}
async function confirmPrimary() {
  const pending = pendingPrimary.value;
  if (!pending) return;
  pendingPrimary.value = undefined;
  await change(pending.row, pending.mode, pending.revision);
}
async function change(
  row: Row,
  mode: "add" | "exclude" | "inherit",
  expected?: number,
) {
  if (state.busy || !ready.value) return;
  const target = adding.value ? candidates : list;
  const rosterRevision = target.summary.revision;
  if (
    target.loading ||
    !rosterRevision ||
    (expected && expected !== rosterRevision)
  ) {
    state.alert = "用户名单已变化，请重新选择。";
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
        : row.inherited_contexts > 0
          ? "已恢复管理员继承"
          : row.source === "excluded"
            ? "已取消排除"
            : "已移出主要用户";
  await action(
    async () => {
      await api("primary_save", {
        revision: rosterRevision,
        contact: row.id,
        mode,
      });
      if (adding.value) added.value++;
    },
    adding.value ? "" : done,
  );
  if (!disposed && level.value === "contact") reload();
  refresh();
}
</script>
<template>
  <div class="primary-page stack">
    <section class="card preferences-scope">
      <SettingScope
        id="primary-scope"
        tabindex="-1"
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        :caption="caption"
        :disabled="!!state.busy || !!dirty.length"
        @loading="platformLoading = $event"
        @change="caption = $event.label"
      >
        <UiButton
          v-if="ready"
          class="link jump-roster"
          @click="focus('primary-roster')"
        >
          <UsersRound />查看名单<span v-if="list.summary.active != null">{{
            list.summary.active
          }}</span
          ><ChevronDown />
        </UiButton>
      </SettingScope>
    </section>
    <div
      v-if="!revision"
      :style="
        waiting && heldHeight ? { minHeight: heldHeight + 'px' } : undefined
      "
    >
      <Feedback
        :loading="waiting"
        :error="error"
        :empty="level === 'adapter' ? '选择一个平台实例' : '选择一个私聊或群聊'"
        description="选择后可调整此范围的主要用户偏好，用户名单单独管理。"
        @retry="reload()"
      />
    </div>
    <div v-else ref="preferencePanel" class="stack preference-panel">
      <div
        v-if="conflict"
        class="callout warn row between wrap conflict"
        role="alert"
      >
        <span>主要用户设置已在其他页面更新。</span>
        <div class="row wrap">
          <UiButton class="secondary" @click="reconcile(false)"
            >载入最新设置</UiButton
          >
          <UiButton class="primary" @click="reconcile(true)"
            >保留我的修改</UiButton
          >
        </div>
      </div>
      <PrimaryOptions
        :draft="draft"
        :blocked="blocked"
        :level="level"
        :parent="inherited"
        :pinned="samePins"
        @restore="release"
      />
    </div>
    <p v-if="!ready" class="callout">
      开启平台并接入真实会话后，就能查看和管理主要用户名单。
    </p>
    <section
      v-else
      class="card stack roster"
      id="primary-roster"
      tabindex="-1"
      aria-label="主要用户名单"
    >
      <div class="roster-header">
        <SettingsHeading
          :icon="UsersRound"
          title="用户名单"
          tone="sky"
          :hint="worldTitle(current) + ' · 名单独立管理，调整立即生效'"
        >
          <template #help>
            <HelpTip
              label="名单范围"
              text="名单独立于上方偏好范围。手动添加和排除适用于当前角色在该登录账号下与此用户的私聊和群聊。"
            />
          </template>
        </SettingsHeading>
        <div class="tools">
          <UiButton
            class="icon"
            aria-label="刷新用户名单"
            title="刷新用户名单"
            :disabled="!!state.busy || list.loading"
            @click="refresh"
            ><RefreshCw :class="{ spin: list.loading }"
          /></UiButton>
          <UiButton class="primary" :disabled="!!state.busy" @click="open"
            ><UserRoundPlus />添加用户</UiButton
          >
        </div>
      </div>
      <PrimaryList
        :list="list"
        :kind="kind"
        :blocked="!list.summary.revision"
        @change="requestChange"
      >
        <div v-rail class="segmented" role="group" aria-label="查看名单">
          <UiButton
            :class="{ active: kind === 'active' }"
            :aria-pressed="kind === 'active'"
            @click="kind = 'active'"
          >
            主要用户 {{ list.summary.active ?? "…" }}</UiButton
          >
          <UiButton
            :class="{ active: kind === 'excluded' }"
            :aria-pressed="kind === 'excluded'"
            @click="kind = 'excluded'"
            >已排除</UiButton
          >
        </div>
      </PrimaryList>
    </section>
    <SaveDock v-if="dirty.length && revision" dirty>
      <small class="dock-hint">保存或撤销后可切换范围</small>
      <DraftReview
        :draft="{}"
        :additional="review"
        :scope="scopeName + ' · 主要用户设置'"
        :invalid="blocked || !valid"
        @save="save"
      >
        <small>仅保存互动与权限设置。名单操作单独生效。</small>
      </DraftReview>
      <UiButton
        class="secondary"
        :disabled="blocked"
        aria-label="撤销未保存的修改"
        title="撤销未保存的修改"
        @click="undo"
        ><Undo2
      /></UiButton>
      <UiButton class="primary" :disabled="blocked || !valid" @click="save"
        ><Check />保存设置</UiButton
      >
    </SaveDock>
  </div>
  <Sheet
    v-if="adding && ready"
    title="添加主要用户"
    :sub="worldTitle(current) + ' · 同一登录账号下的私聊与群聊一起生效'"
    @close="closeList"
  >
    <PrimaryList
      kind="candidate"
      :list="candidates"
      :blocked="!candidates.summary.revision"
      @change="requestChange"
    />
    <template #footer>
      <small v-if="added" class="grow good-text" role="status"
        >本次已添加 {{ added }} 人</small
      >
      <UiButton
        :class="added ? 'primary' : 'secondary'"
        :disabled="!!state.busy"
        @click="closeList"
      >
        {{ added ? "完成" : "关闭" }}
      </UiButton>
    </template>
  </Sheet>
  <Sheet
    v-if="pendingPrimary && ready"
    center
    title="确认设置主要用户"
    @close="pendingPrimary = undefined"
  >
    <div class="stack">
      <p v-if="pendingPrimary.mode === 'inherit'">
        恢复「{{
          pendingPrimary.row.label
        }}」的管理员继承，仅在拥有管理员身份的会话中生效。
      </p>
      <p v-else>
        将「{{
          pendingPrimary.row.label
        }}」设为主要用户，在当前登录账号下的所有私聊和群聊中生效。
      </p>
      <Feedback
        v-if="exampleError"
        :error="exampleError"
        @retry="retryExample()"
      />
      <template v-else-if="example?.primary_settings">
        <small
          >以{{
            pendingPrimary.row.kind === "member"
              ? "群聊「" + (pendingPrimary.row.group || "当前群聊") + "」"
              : "该用户的私聊"
          }}为例，互动强度 {{ example.primary_settings.weight }}% ·
          可能获得以下权限</small
        >
        <div class="chip-group">
          <span
            class="badge brand"
            v-for="label in effectivePrimary"
            :key="label"
            >{{ label }}</span
          >
        </div>
      </template>
      <small v-else-if="exampleLoading">正在读取已保存的偏好…</small>
      <p class="callout warn">
        实际能力遵循各平台和会话的设置。<template v-if="dirty.length"
          >本次使用已保存的偏好，未保存的改动会保留。</template
        >
      </p>
    </div>
    <template #footer>
      <UiButton class="secondary" @click="pendingPrimary = undefined"
        >取消</UiButton
      >
      <UiButton
        class="primary"
        :disabled="!!state.busy || !example?.primary_settings"
        @click="confirmPrimary"
        >确认设置</UiButton
      >
    </template>
  </Sheet>
</template>
<style scoped>
.primary-page {
  container: primary-page / inline-size;
}
.preferences-scope {
  padding-block: 14px;
}
.jump-roster {
  margin-left: auto;
  gap: 6px;
  font-size: 13px;
  align-items: center;
}
.jump-roster svg {
  width: 16px;
  height: 16px;
}
.jump-roster span {
  padding: 2px 7px;
  background: var(--tint);
  border-radius: 99px;
}
.dock-hint {
  font-size: 12px;
  color: var(--muted);
  margin-inline: 5px;
}
.preference-panel {
  min-width: 0;
}
.roster-header,
.tools {
  display: flex;
  align-items: center;
  min-width: 0;
}
.roster-header {
  justify-content: space-between;
  gap: 8px;
}

.roster {
  gap: 14px;
}
.tools {
  gap: 9px;
  flex: none;
}
.tools .icon svg {
  width: 17px;
  height: 17px;
}
.roster :deep(.segmented) {
  flex: none;
}
@container primary-page (max-width:655px) {
  .dock-hint {
    flex-basis: 100%;
    text-align: center;
  }
  .roster :deep(.segmented) {
    width: 100%;
  }
  .roster :deep(.segmented button) {
    flex: 1;
  }
}
@container primary-page (max-width:435px) {
  .roster-header :deep(.main h2) {
    font-size: 16px;
    gap: 1px;
  }
  .tools {
    gap: 2px;
  }
  .tools .primary {
    min-height: 38px;
    padding: 7px 10px;
    font-size: 13px;
    gap: 5px;
  }
}
@container primary-page (max-width:345px) {
  .roster-header :deep(.emblem),
  .tools .primary svg {
    display: none;
  }
  .tools .primary {
    min-width: 72px;
  }
}
</style>
