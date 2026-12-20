<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import { computed, ref, watch } from "vue";
import { ShieldCheck, ChevronRight } from "@lucide/vue";
import {
  state,
  go,
  api,
  action,
  sync,
  worldTitle,
  current,
  ready,
  useDraft,
  useLoad,
  focus,
  clone,
  type Row,
} from "../state";
import { features, permissions } from "../labels";
import ResetButton from "../components/ResetButton.vue";
import RolePresets from "../components/RolePresets.vue";
import Feedback from "../components/Feedback.vue";
import DraftActions from "../components/DraftActions.vue";
import Toggle from "../components/Toggle.vue";
import Sheet from "../components/Sheet.vue";
import Tags from "../components/Tags.vue";
import { contactDefault } from "../contactPolicy";
const props = defineProps<{ presetOnly?: boolean }>();
const global =
  props.presetOnly ||
  !ready.value ||
  state.args.level === "global" ||
  (state.args.level !== "world" && !state.args.focus);
const { data, error, loading, reload } = useLoad(async () =>
  ready.value
    ? api("world", {}, true)
    : { ...(await api("setup", {}, true)), denied: state.host.denied || [] },
);
const draft = useDraft();
const c = computed<Row>(() => draft.form.config);
const source = computed(() =>
  global ? data.value?.role_defaults : data.value?.config,
);
const defaults = computed(() =>
  global ? data.value?.factory_defaults : data.value?.role_defaults,
);
const selectedPreset = computed(
  () =>
    data.value?.presets?.find(
      (p: Row) => p.key === (c.value?.base_preset || c.value?.preset),
    ) ||
    (c.value && !c.value.base_preset && c.value.preset === "custom"
      ? data.value?.presets?.find(
          (p: Row) =>
            p.account_cap === c.value.account_cap &&
            data.value?.preset_fields.every(
              (k: string) => c.value.rules[k] === p.rules[k],
            ) &&
            data.value?.preset_features.every(
              (k: string) =>
                c.value.features.includes(k) === p.features.includes(k),
            ),
        )
      : undefined),
);
const defaultFeatures = computed<string[]>(() => {
  const inherited: string[] = defaults.value?.features || [];
  const preset = selectedPreset.value;
  if (!preset) return inherited;
  const managed: string[] = data.value?.preset_features || [];
  return [...inherited.filter((k) => !managed.includes(k)), ...preset.features];
});
const recommended = computed(() => selectedPreset.value || defaults.value);
const featuresChanged = computed(() =>
  Object.keys(features).some(
    (k) => c.value?.features?.includes(k) !== defaultFeatures.value.includes(k),
  ),
);
function restoreFeatures() {
  c.value.features = [...defaultFeatures.value];
  const recommendation = selectedPreset.value || defaults.value;
  c.value.proactive_delivery = recommendation.proactive_delivery;
  c.value.creative.auto_draw = recommendation.creative.auto_draw;
  c.value.creative.auto_space = recommendation.creative.auto_space;
  if (global && selectedPreset.value) draft.form.auto_plan = true;
  if (selectedPreset.value) {
    const p = selectedPreset.value;
    c.value.account_cap = p.account_cap;
    Object.assign(c.value.rules, clone(p.rules));
    Object.assign(c.value.rules.contacts, p.contacts || {});
    c.value.preset = p.key;
  } else {
    c.value.account_cap = defaults.value.account_cap;
    for (const k of data.value?.preset_fields || [])
      c.value.rules[k] = clone(defaults.value.rules[k]);
    for (const key of Object.keys(proactive)) {
      if (Object.hasOwn(defaults.value.rules.contacts, key))
        c.value.rules.contacts[key] = defaults.value.rules.contacts[key];
      else delete c.value.rules.contacts[key];
    }
    c.value.preset = defaults.value.preset;
    c.value.base_preset = defaults.value.base_preset || "";
  }
}
const presetChanged = computed(() => {
  const p = selectedPreset.value || defaults.value;
  return (
    !!p &&
    !!c.value &&
    (featuresChanged.value ||
      c.value.account_cap !== p.account_cap ||
      c.value.proactive_delivery !== p.proactive_delivery ||
      c.value.creative.auto_draw !== p.creative.auto_draw ||
      c.value.creative.auto_space !== p.creative.auto_space ||
      (global && !!selectedPreset.value && !draft.form.auto_plan) ||
      (data.value?.preset_fields || []).some(
        (key: string) => c.value.rules[key] !== p.rules[key],
      ) ||
      Object.keys(proactive).some(
        (key) => activeContact(key) !== presetContact(key),
      ))
  );
});
const proactive: Record<string, { title: string; help: string }> = {
  private: {
    title: "主动私聊",
    help: "角色可对已允许相关用途的私聊用户主动联系。",
  },
  group_open: {
    title: "主动群聊",
    help: "根据群聊兴趣，主动分享适合公开的角色活动。",
  },
  observe: {
    title: "群消息观察",
    help: "短时观察群消息。未单独设置时随主动接话或读空气开启，可按群限制。",
  },
  group_reply: {
    title: "群聊主动接话",
    help: "允许角色独立主动回应。读空气模式默认跟随开启，规则模式可单独开启。",
  },
  air_model: {
    title: "群聊语境交给模型",
    help: "读空气模式中默认跟随开启，明确关闭和上级限制始终生效。",
  },
};
const activeContact = (key: string) =>
  c.value.rules.contacts[key] ?? contactDefault(c.value.rules, key);
const presetContact = (key: string) => {
  const preset = selectedPreset.value;
  const rules = defaults.value?.rules;
  return (
    preset?.contacts?.[key] ??
    rules?.contacts[key] ??
    contactDefault(
      {
        ...rules,
        air: preset?.rules.air ?? rules?.air ?? "off",
        contacts: preset?.contacts ?? rules?.contacts,
      },
      key,
    )
  );
};
const presetContactValue = (key: string) =>
  selectedPreset.value?.contacts?.[key] ?? defaults.value?.rules.contacts[key];
function resetContact(key: string) {
  const value = presetContactValue(key);
  if (value === undefined) delete c.value.rules.contacts[key];
  else c.value.rules.contacts[key] = value;
  c.value.preset = "custom";
}
function setContact(key: string, enabled: boolean) {
  if (selectedPreset.value) c.value.base_preset = selectedPreset.value.key;
  c.value.rules.contacts[key] = enabled;
  c.value.preset = "custom";
}
const revision = computed(() =>
  global ? data.value?.global_revision : data.value?.revision,
);
function reset(fresh = true) {
  if (!data.value) return;
  draft.open(
    props.presetOnly
      ? "privacy/presets"
      : global
        ? "privacy/defaults"
        : "world/privacy",
    {
      revision: revision.value,
      config: source.value,
      ...(global
        ? { auto_plan: state.host.preferences?.auto_plan ?? true }
        : { delivery_inherit: false }),
    },
    fresh,
  );
  if (state.args.focus) focus(state.args.focus);
}
watch(data, (v) => {
  if (v) reset(!!props.presetOnly);
});
async function save() {
  return action(
    async () => {
      if (global)
        await api("global_save", {
          revision: draft.form.revision,
          role_defaults: c.value,
          auto_plan: draft.form.auto_plan,
        });
      else
        await api("world_save", {
          ...draft.form,
          confirm: true,
          ...(!draft.form.delivery_inherit &&
          c.value.proactive_delivery !== source.value.proactive_delivery
            ? { delivery: c.value.proactive_delivery }
            : {}),
        });
      draft.discard();
      await sync();
      state.version++;
    },
    global ? "已更新全局默认设置" : "已保存角色能力",
  );
}
function setConfig(next: Row) {
  draft.form.config = next;
  if (global && next.preset !== "custom") draft.form.auto_plan = true;
  if (!global) draft.form.delivery_inherit = false;
  if (props.presetOnly && draft.dirty) mode.value = "features";
}
const notes: Record<string, string> = {
  merge:
    "经对方许可后合并连续的闲聊短句，最多等待 1.5 秒。指令和明确的问题立即处理。",
  fingerprints:
    "经本人许可后，在同一私聊中比较同一模型的相邻请求。用于比较的摘要只在内存中保留 15 分钟。",
  planner:
    "全局自动生成开启时，按角色时区每天零点调用模型生成当天日程。错过零点时，规划当天剩余的可用时段。",
  diary: "用已完成且可回顾的活动生成一篇日记。",
  project: "根据兴趣项目的新进展寻找下一步。",
  feeling: "从已完成的活动提炼短期感受。",
  analysis: "对话涉及约定、偏好或进展时，分析是否需要更新记录。",
  learning: "从已获许可的对话中整理表达习惯和词义，提交审核。",
  semantic: "用向量模型查找相关的世界书条目，按需重新排序。",
  vision: "优先使用 AstrBot 已生成的图片描述。",
  voice: "主动消息和联系人都允许语音时，才可使用语音回复。",
  public_wall: "允许将已审核并排期的动态交给支持的平台。",
  memory:
    "在私聊与群聊中使用云笺授权的相关记忆，支持本人私聊的一次待办跟进。未安装时自动跳过。",
};
const groups = [
  ["生活与项目", ["planner", "diary", "project", "feeling"]],
  [
    "交流增强",
    [
      "analysis",
      "learning",
      "semantic",
      "vision",
      "voice",
      "merge",
      "fingerprints",
    ],
  ],
  ["连接和发布", ["memory", "public_wall"]],
] as const;
const memoryLocked = computed(() => !state.host.preferences?.yunjian_enabled);
const selection = ref<string[]>([]),
  mode = ref("");
function dismiss() {
  if (props.presetOnly && mode.value === "features") reset();
  mode.value = "";
}
const changed = computed(
  () =>
    JSON.stringify(selection.value) !==
    JSON.stringify(mode.value === "role" ? c.value.denied : data.value?.denied),
);
function toggle(k: string) {
  const base = selectedPreset.value?.key;
  if (c.value.features.includes(k))
    c.value.features = c.value.features.filter((x: string) => x !== k);
  else c.value.features.push(k);
  if (data.value?.preset_features.includes(k)) {
    if (base) c.value.base_preset = base;
    c.value.preset = "custom";
  }
}
function confirm() {
  if (mode.value === "role") {
    c.value.denied = [...selection.value];
    mode.value = "";
  } else if (mode.value === "global") mode.value = "check";
  else
    action(async () => {
      await api("global_save", {
        revision: data.value!.global_revision,
        denied: selection.value,
      });
      await sync();
      mode.value = "";
      state.version++;
    }, "全局限制已更新");
}
async function submit() {
  const before = source.value;
  if (
    mode.value !== "features" &&
    (global ||
      c.value.features.some((x: string) => !before.features.includes(x)) ||
      before.preset !== c.value.preset)
  ) {
    mode.value = "features";
    return;
  }
  if (await save()) mode.value = "";
}
</script>
<template>
  <Feedback
    v-if="!data || !c"
    :loading="loading"
    :error="error"
    @retry="reload"
  />
  <div v-else class="stack">
    <div v-if="!presetOnly" class="row wrap between">
      <div class="segmented scope-tabs">
        <button
          :class="{ active: global }"
          @click="!global && go('privacy', { level: 'global' })"
        >
          全局默认
        </button>
        <button
          v-if="ready"
          :class="{ active: !global }"
          @click="global && go('privacy', { level: 'world' })"
        >
          当前角色 · {{ worldTitle(current) }}
        </button>
      </div>
      <button
        v-if="ready"
        class="link"
        @click="go('policy', { level: global ? 'global' : 'world' })"
      >
        联系策略<ChevronRight />
      </button>
    </div>
    <RolePresets
      v-if="presetOnly || !global"
      :config="c"
      :source="source"
      :defaults="defaults"
      :data="data"
      :global="global"
      :auto-plan="
        global ? draft.form.auto_plan : state.host.preferences?.auto_plan
      "
      @apply="setConfig"
    />
    <div v-if="!presetOnly" class="duo">
      <section class="card stack">
        <header class="row between wrap">
          <h2>角色能力</h2>
        </header>
        <p class="callout warn" v-if="state.host.model_guard">
          额外模型调用已暂停。
          <button
            class="link"
            @click="go('runtime', { focus: 'runtime-background_guard' })"
          >
            运行设置<ChevronRight />
          </button>
        </p>
        <section v-for="[label, keys] in groups" :key="label">
          <h3>{{ label }}</h3>
          <div
            class="perm"
            v-for="k in keys"
            :key="k"
            :id="'feature-' + k"
            tabindex="-1"
          >
            <div class="grow">
              <b>{{ features[k] }}</b>
              <HelpTip
                v-if="notes[k]"
                :text="notes[k]"
                :label="features[k] + '帮助'"
              />
            </div>
            <button
              v-if="k === 'memory'"
              class="link"
              @click="go('memory', { focus: 'memory-switch' })"
            >
              {{ memoryLocked ? "去开启" : "联动设置" }}<ChevronRight />
            </button>
            <Toggle
              :model-value="c.features.includes(k)"
              :label="features[k]"
              @update:model-value="toggle(k)"
            />
            <ResetButton
              :label="features[k]"
              :disabled="c.features.includes(k) === defaultFeatures.includes(k)"
              @reset="toggle(k)"
            />
          </div>
        </section>
        <section>
          <h3>主动互动</h3>
          <div class="perm">
            <div class="grow">
              <b>{{ global ? "全局主动消息默认" : "角色主动消息" }}</b>
              <HelpTip
                text="对继承全局设置的角色生效，仍须符合会话授权及运行限制。"
              />
            </div>
            <Toggle
              v-model="c.proactive_delivery"
              label="主动消息"
              @update:model-value="
                c.preset = 'custom';
                if (!global) draft.form.delivery_inherit = false;
              "
            />
            <ResetButton
              label="主动消息"
              :disabled="
                c.proactive_delivery === recommended.proactive_delivery &&
                (global ||
                  !!selectedPreset ||
                  source.delivery_override == null ||
                  draft.form.delivery_inherit)
              "
              @reset="
                c.proactive_delivery = recommended.proactive_delivery;
                if (!global) draft.form.delivery_inherit = !selectedPreset;
                c.preset = 'custom';
              "
            />
          </div>
          <div v-if="global" class="perm">
            <div class="grow"><b>自动生成日程</b></div>
            <Toggle
              v-model="draft.form.auto_plan"
              label="自动生成日程"
              @update:model-value="c.preset = 'custom'"
            />
            <ResetButton
              label="自动生成日程"
              :disabled="draft.form.auto_plan"
              @reset="draft.form.auto_plan = true"
            />
          </div>
          <div class="perm" v-for="(row, key) in proactive" :key="key">
            <div class="grow">
              <b>{{ row.title }}</b><HelpTip
                :label="row.title"
                :text="row.help"
              />
            </div>
            <Toggle
              :label="row.title"
              :model-value="activeContact(key)"
              @update:model-value="setContact(key, $event)"
            />
            <ResetButton
              :label="row.title"
              :disabled="c.rules.contacts[key] === presetContactValue(key)"
              @reset="resetContact(key)"
            />
          </div>
          <div
            class="perm"
            v-for="(label, key) in {
              auto_draw: '自主绘图',
              auto_space: '自主发表空间',
            }"
            :key="key"
          >
            <div class="grow">
              <b>{{ label }}</b><HelpTip
                text="需要已配置、可用的绘图服务或空间发布账号，运行限制与发布权限继续生效。"
              />
            </div>
            <Toggle
              v-model="c.creative[key]"
              :label="label"
              @update:model-value="
                c.preset = 'custom';
                key === 'auto_space' &&
                  $event &&
                  !c.features.includes('public_wall') &&
                  c.features.push('public_wall');
              "
            />
            <ResetButton
              :label="label"
              :disabled="c.creative[key] === recommended.creative[key]"
              @reset="
                c.creative[key] = recommended.creative[key];
                c.preset = 'custom';
                key === 'auto_space' &&
                  c.creative[key] &&
                  !c.features.includes('public_wall') &&
                  c.features.push('public_wall');
              "
            />
          </div>
          <div v-if="!global" class="perm">
            <div class="grow">
              <b>新活动可用于群聊分享</b>
              <HelpTip
                text="允许新规划的日常活动供群聊主动分享与接话使用。已经发生的私人活动保持原有可见范围。"
              />
            </div>
            <Toggle
              label="新活动可用于群聊分享"
              :model-value="c.plan_visibility === 'public'"
              @update:model-value="
                c.plan_visibility = $event ? 'public' : 'character'
              "
            />
            <ResetButton
              label="活动可见范围"
              :disabled="c.plan_visibility !== 'public'"
              @reset="c.plan_visibility = 'character'"
            />
          </div>
        </section>
        <button
          v-if="!global"
          class="secondary"
          @click="
            selection = [...c.denied];
            mode = 'role';
          "
        >
          当前角色限制 · {{ c.denied.length }} 项<ChevronRight />
        </button>
        <label v-if="!global" class="field"
          >忽略的机器人账号<Tags
            v-model="c.bots"
            placeholder="平台账号，用顿号分隔"
        /></label>
        <DraftActions
          :draft="draft"
          :revision="revision"
          :defaults-changed="presetChanged"
          :default-label="
            selectedPreset ? selectedPreset.title + '预设' : '角色能力'
          "
          @defaults="restoreFeatures"
          @save="submit"
          @reset="reset()"
        />
      </section>
      <aside class="card stack">
        <h2 class="row">
          <ShieldCheck />全局限制<HelpTip
            label="全局限制范围"
            text="全局限制对所有角色和会话优先生效。"
          />
        </h2>
        <div>
          <div class="fact">
            云栖服务<b>{{
              state.host.enabled ? "运行中" : "已在运行设置中暂停"
            }}</b>
          </div>
          <div class="fact">
            主动消息<b>{{
              state.host.guard
                ? "全局暂停"
                : c.proactive_delivery
                  ? "默认开启"
                  : "默认关闭"
            }}</b>
          </div>
          <div class="fact">
            额外模型调用<b>{{
              state.host.model_guard ? "全局禁止" : "受用途与额度控制"
            }}</b>
          </div>
        </div>
        <p>
          {{
            data.denied.some((k: string) => permissions[k])
              ? "全局禁用 · " +
                data.denied
                  .filter((k: string) => permissions[k])
                  .map((k: string) => permissions[k])
                  .join("、")
              : "全局禁用项 · 无"
          }}
        </p>
        <button
          class="secondary"
          @click="
            selection = [...data.denied];
            mode = 'global';
          "
        >
          管理全局限制
        </button>
        <button
          v-if="ready"
          class="link"
          @click="go('policy', { focus: 'delivery' })"
        >
          主动消息开关<ChevronRight />
        </button>
        <button
          v-if="ready"
          class="link"
          @click="go('people', { tab: 'access' })"
        >
          用户与群聊权限<ChevronRight />
        </button>
      </aside>
    </div>
  </div>
  <Sheet
    v-if="mode"
    center
    :title="
      mode === 'features'
        ? presetOnly
          ? '应用全局互动预设'
          : global
            ? '保存全局互动设置'
            : '保存角色设置'
        : mode === 'role'
          ? '当前角色限制'
          : '全局限制'
    "
    @close="dismiss"
  >
    <template v-if="mode === 'features'">
      <h3 v-if="presetOnly">
        {{ c?.preset === "custom" ? "自定义" : selectedPreset?.title }}
      </h3>
      <p v-if="global">
        更新所有仍在继承的角色。单独设置过的选项、暂停和授权会保留。
      </p>
      <p v-if="c?.proactive_delivery !== source?.proactive_delivery">
        主动消息将{{ c?.proactive_delivery ? "开启" : "关闭" }}。
      </p>
      <p v-if="c?.features.some((x: string) => !source?.features.includes(x))">
        将开启{{
          c?.features
            .filter((x: string) => !source?.features.includes(x))
            .map((x: string) => features[x])
            .join("、")
        }}。
      </p>
      <p v-if="source?.features.some((x: string) => !c?.features.includes(x))">
        将关闭{{
          source?.features
            .filter((x: string) => !c?.features.includes(x))
            .map((x: string) => features[x])
            .join("、")
        }}。
      </p>
      <p v-if="c?.preset !== source?.preset">
        同时更新联系频率、勿扰时段和接话模式。
      </p>
      <p class="callout warn">
        启用模型任务可能产生费用。关闭学习或分析会清除对应的待审核内容。
      </p>
    </template>
    <template v-else-if="mode === 'global' || mode === 'role'">
      <p v-if="mode === 'role'">
        勾选要对当前角色禁用的功能，返回后保存角色设置即可生效。
      </p>
      <div class="chip-group">
        <label class="chip" v-for="(name, k) in permissions" :key="k"
          ><input type="checkbox" :value="k" v-model="selection" />禁止{{
            name
          }}</label
        >
      </div>
    </template>
    <template v-else>
      <p class="callout warn">
        这项修改会影响全部角色。解除限制后，已有设置可能立即生效。
      </p>
      <p
        v-for="(name, k) in permissions"
        :key="k"
        v-show="selection.includes(k) !== data?.denied.includes(k)"
      >
        {{ selection.includes(k) ? "禁止" : "解除限制" }} · {{ name }}
      </p>
    </template>
    <template #footer
      ><button
        class="secondary"
        @click="mode === 'check' ? (mode = 'global') : dismiss()"
      >
        {{ presetOnly ? "取消" : "返回" }}</button
      ><button
        class="primary"
        :disabled="
          !!state.busy || (['global', 'role'].includes(mode) && !changed)
        "
        @click="mode === 'features' ? submit() : confirm()"
      >
        {{
          presetOnly
            ? "应用预设"
            : mode === "global"
              ? "查看变更"
              : mode === "role"
                ? "应用到草稿"
                : "确认保存"
        }}
      </button></template
    >
  </Sheet>
</template>

<style scoped>
.scope-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 4px;
  border-radius: 13px;
  background: var(--surface);
  border: 1px solid var(--line);
}
.scope-tabs button {
  padding: 8px 16px;
  border-radius: 10px;
  color: var(--muted);
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}
.scope-tabs .active {
  color: var(--accent);
  background: var(--soft);
  font-weight: 650;
}
.perm .link {
  font-size: 0.85rem;
}
.perm {
  gap: 8px;
  flex-wrap: nowrap;
  min-height: 59px;
}
.perm .grow {
  min-width: 0;
}
.perm :deep(.toggle) {
  flex: 0 0 auto;
}
@media (max-width: 540px) {
  .perm .link {
    max-width: 6.5em;
    white-space: normal;
    text-align: right;
  }
}
</style>
