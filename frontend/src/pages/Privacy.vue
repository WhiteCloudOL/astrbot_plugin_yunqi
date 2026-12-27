<script setup lang="ts">
import SettingScope from "../components/SettingScope.vue";
import SourcePill from "../ui/SourcePill.vue";
import { hasPin, resetPins, usePolicyScope } from "../usePolicyScope";
import HelpTip from "../components/HelpTip.vue";
import { computed, ref, watch } from "vue";
import SettingsHeading from "../components/SettingsHeading.vue";
import Filter from "../components/Filter.vue";
import {
  ShieldCheck,
  ChevronRight,
  CalendarHeart,
  MessagesSquare,
  BookHeart,
  Palette,
  SearchX,
  Sparkles,
} from "@lucide/vue";
import {
  state,
  go,
  api,
  action,
  sync,
  ready,
  useDraft,
  focus,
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
const {
  level,
  endpoint,
  contact,
  global,
  pending,
  target,
  selected,
  id,
  data,
  loading,
  error,
  reload,
  label,
  inherited,
  pins,
  empty,
} = usePolicyScope();
const draft = useDraft();
const c = computed<Row>(() => draft.form.config);
const source = computed(() => data.value?.config);
const defaults = computed(() => data.value?.parent);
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
const featuresChanged = computed(() =>
  Object.keys(features).some(
    (k) => c.value?.features?.includes(k) !== defaultFeatures.value.includes(k),
  ),
);
function restoreFeatures() {
  c.value.features = [...defaultFeatures.value];
  const recommendation = selectedPreset.value || defaults.value;
  c.value.creative.auto_draw = recommendation.creative.auto_draw;
  c.value.creative.auto_space = recommendation.creative.auto_space;
  if (global.value && selectedPreset.value) draft.form.auto_plan = true;
  c.value.preset = "custom";
}
const presetChanged = computed(() => {
  const p = selectedPreset.value || defaults.value;
  return (
    !!p &&
    !!c.value &&
    (featuresChanged.value ||
      c.value.creative.auto_draw !== p.creative.auto_draw ||
      c.value.creative.auto_space !== p.creative.auto_space ||
      (global.value && !!selectedPreset.value && !draft.form.auto_plan))
  );
});
const revision = computed(() => data.value?.revision);
function reset(fresh = true) {
  if (!source.value) return;
  draft.open(
    "features/" + id.value,
    {
      revision: revision.value,
      config: source.value,
      inherit: [],
      ...(global.value
        ? { auto_plan: state.host.preferences?.auto_plan ?? true }
        : {}),
    },
    fresh,
  );
  if (state.args.focus) focus(state.args.focus);
}
watch(data, (v) => {
  if (v?.config) reset(false);
});
async function save() {
  if (!source.value || !selected.value) return false;
  return action(
    async () => {
      const auto_plan =
        draft.form.auto_plan !== draft.original.auto_plan
          ? draft.form.auto_plan
          : undefined;
      await api("platform_policy_save", {
        ...target.value,
        revision: draft.form.revision,
        config: c.value,
        inherit: draft.form.inherit,
        auto_plan,
        confirm: true,
      });
      draft.discard();
      await sync();
      state.version++;
    },
    "已保存" + label.value + "功能设置",
  );
}
function setConfig(next: Row, autoPlan?: boolean) {
  draft.form.config = next;
  if (global.value && autoPlan != null) draft.form.auto_plan = autoPlan;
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
const context = {
  chat_life_context: "参考日程与生活状态",
  chat_preference_context: "参考兴趣与喜好",
  persona_hint: "优化角色表达",
};
const groups = [
  {
    title: "对话上下文",
    icon: Sparkles,
    tone: "lilac",
    keys: ["chat_life_context", "chat_preference_context", "persona_hint"],
  },
  {
    title: "日常生活",
    icon: CalendarHeart,
    keys: ["planner", "diary", "project", "feeling"],
  },
  {
    title: "交流与表达",
    icon: MessagesSquare,
    tone: "mint",
    keys: ["merge", "analysis", "learning", "fingerprints"],
  },
  {
    title: "理解与记忆",
    icon: BookHeart,
    tone: "lilac",
    keys: ["memory", "semantic", "vision", "voice"],
  },
  {
    title: "创作与发布",
    icon: Palette,
    tone: "peach",
    keys: ["public_wall", "auto_draw", "auto_space"],
  },
] as const;
const names: Record<string, string> = {
  ...features,
  ...context,
  auto_draw: "自主绘图",
  auto_space: "自主发表空间",
};
const hints: Record<string, string> = {
  chat_life_context: "结合时间与日程聊天，群聊只参考公开活动",
  chat_preference_context: "自然带入角色的兴趣、喜好与生活习惯",
  persona_hint: "结合性格、语气和场景示例调整表达",
  planner: "按角色所在时区安排一天",
  diary: "把已完成的事记进日记",
  project: "为感兴趣的项目找下一步",
  feeling: "从最近的活动中更新感受",
  merge: "稍等片刻，一次回复连续的短句",
  analysis: "整理对话里的约定、喜好和进展",
  learning: "提取候选词句，供你审核",
  fingerprints: "短暂对比相邻的模型请求",
  memory: "在聊天时使用相关的云笺记忆",
  semantic: "按意思查找相关的世界书条目",
  vision: "优先使用现成的图片描述",
  voice: "适合时用语音主动联系",
  public_wall: "发布已审核并排期的动态",
  auto_draw: "在生活中自主生成作品",
  auto_space: "需要已配置的发布账号",
};
const query = ref("");
const visible = computed(() => {
  const text = query.value.trim().toLowerCase();
  return groups
    .map((g) => ({
      ...g,
      keys: g.keys.filter((k) =>
        [g.title, names[k], hints[k], k].some((v) =>
          v.toLowerCase().includes(text),
        ),
      ),
    }))
    .filter((g) => g.keys.length);
});
const creative = (key: string) => key === "auto_draw" || key === "auto_space";
const enabled = (key: string) =>
  key in context
    ? !!c.value[key]
    : creative(key)
      ? !!c.value.creative[key]
      : c.value.features.includes(key);
const baseline = (key: string) =>
  key in context
    ? !!defaults.value[key]
    : creative(key)
      ? !!defaults.value.creative[key]
      : defaults.value.features.includes(key);
function featurePath(key: string) {
  return key in context
    ? key
    : (creative(key) ? "creative." : "features.") + key;
}
function own(key: string) {
  return (
    enabled(key) !== baseline(key) ||
    hasPin(pins.value, draft.form, featurePath(key))
  );
}
function restore(key: string) {
  const value = baseline(key);
  if (enabled(key) !== value) update(key, value);
  resetPins(pins.value, draft.form, featurePath(key));
}
function update(key: string, value: boolean) {
  if (key in context) {
    c.value[key] = value;
    return;
  }
  if (!creative(key)) {
    if (enabled(key) !== value) toggle(key);
    return;
  }
  c.value.creative[key] = value;
  c.value.preset = "custom";
  if (key === "auto_space" && value && !enabled("public_wall"))
    c.value.features.push("public_wall");
}
const memoryLocked = computed(() => !state.host.preferences?.yunjian_enabled);
const selection = ref<string[]>([]),
  mode = ref("");
function dismiss() {
  mode.value = "";
}
function removesDerived(next: string[], prior: string[]) {
  return next.some(
    (key) =>
      ["learn", "record", "reference", "analysis", "relation"].includes(key) &&
      !prior?.includes(key),
  );
}
const withdrawing = computed(() =>
  mode.value === "features"
    ? removesDerived(c.value.denied, source.value.denied)
    : removesDerived(
        selection.value,
        mode.value === "local" ? c.value.denied : data.value?.denied,
      ),
);
function listed(key: "denied" | "bots") {
  return (
    hasPin(pins.value, draft.form, key) ||
    JSON.stringify(c.value[key]) !== JSON.stringify(defaults.value[key])
  );
}
function resetList(key: "denied" | "bots") {
  c.value[key] = [...defaults.value[key]];
  resetPins(pins.value, draft.form, key);
}
const changed = computed(
  () =>
    JSON.stringify(selection.value) !==
    JSON.stringify(
      mode.value === "local" ? c.value.denied : data.value?.denied,
    ),
);
function toggle(k: string) {
  const base = selectedPreset.value?.key;
  if (c.value.features.includes(k))
    c.value.features = c.value.features.filter((x: string) => x !== k);
  else {
    // Preserve the original order when a switch is restored.
    const order: string[] = source.value.features;
    const next = [...c.value.features, k];
    c.value.features = [
      ...order.filter((item) => next.includes(item)),
      ...next.filter((item) => !order.includes(item)),
    ];
  }
  if (data.value?.preset_features.includes(k)) {
    if (base) c.value.base_preset = base;
    c.value.preset = "custom";
  }
}
function confirm() {
  if (mode.value === "local") {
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
    (global.value ||
      c.value.features.some((x: string) => !before.features.includes(x)) ||
      removesDerived(c.value.denied, before.denied) ||
      before.preset !== c.value.preset)
  ) {
    mode.value = "features";
    return;
  }
  if (await save()) mode.value = "";
}
</script>
<template>
  <div class="stack">
    <div class="card ability-tools">
      <SettingScope
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        :disabled="draft.dirty || !!state.busy"
        @loading="pending = $event"
      />
      <Filter v-model="query" placeholder="查找功能开关…" />
    </div>
    <div v-if="!selected" class="callout" role="status">{{ empty }}</div>
    <Feedback
      v-else-if="!source || !c"
      :loading="loading"
      :error="error"
      @retry="reload()"
    />
    <template v-else-if="data">
      <RolePresets
        :pins="pins"
        :form="draft.form"
        v-show="!query.trim()"
        :key="id"
        :session="level === 'contact'"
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

      <div v-if="state.host.model_guard" class="callout warn">
        额外模型调用已暂停。
        <UiButton
          class="link"
          @click="go('runtime', { focus: 'runtime-background_guard' })"
          >运行设置<ChevronRight
        /></UiButton>
      </div>
      <div class="ability-board">
        <section class="card ability-set" v-for="g in visible" :key="g.title">
          <SettingsHeading
            :icon="g.icon"
            :tone="'tone' in g ? g.tone : undefined"
            :title="g.title"
          >
            <div v-if="global && g.title === '日常生活'" class="row tight">
              <small>日程总开关</small>
              <ResetButton
                v-if="!draft.form.auto_plan"
                label="自动生成日程"
                @reset="draft.form.auto_plan = true"
              />
              <Toggle
                v-model="draft.form.auto_plan"
                label="自动生成日程总开关"
                @update:model-value="c.preset = 'custom'"
              />
            </div>
            <small v-else
              >已开 {{ g.keys.filter(enabled).length }} /
              {{ g.keys.length }}</small
            >
          </SettingsHeading>
          <div
            class="ability-row"
            v-for="k in g.keys"
            :key="k"
            :id="'feature-' + k"
            tabindex="-1"
          >
            <div class="info">
              <div class="row tight wrap">
                <b>{{ names[k] }}</b>
                <SourcePill v-if="!global" :own="own(k)" :parent="inherited" />
                <HelpTip
                  :label="names[k] + '帮助'"
                  :text="
                    notes[k] ||
                    hints[k] ||
                    '需要已配置、可用的绘图服务或空间发布账号，运行限制与发布权限继续生效。'
                  "
                />
                <UiButton
                  v-if="k === 'memory'"
                  class="link"
                  @click="go('memory', { focus: 'memory-switch' })"
                  >{{ memoryLocked ? "去开启" : "联动设置" }}<ChevronRight
                /></UiButton>
              </div>
              <small
                v-if="
                  k === 'planner' &&
                  !(global
                    ? draft.form.auto_plan
                    : state.host.preferences?.auto_plan)
                "
                class="warm-text"
                >日程总开关已关闭，当前设置暂不生效</small
              >
              <small v-else>{{ hints[k] }}</small>
            </div>
            <div class="row tight">
              <ResetButton
                v-if="own(k)"
                :label="names[k]"
                :title="
                  names[k] +
                  ' · 恢复' +
                  (global ? '默认值' : inherited + '设置')
                "
                @reset="restore(k)"
              />
              <Toggle
                :model-value="enabled(k)"
                :label="names[k]"
                @update:model-value="update(k, $event)"
              />
            </div>
          </div>
          <UiButton
            v-if="ready && g.title === '创作与发布'"
            class="link creative-link"
            @click="go('drawing')"
            >前往绘图服务<ChevronRight
          /></UiButton>
        </section>
        <section class="card empty" v-if="!visible.length">
          <SearchX />没有匹配的功能开关
          <UiButton class="link" @click="query = ''">查看全部</UiButton>
        </section>
      </div>
      <section class="card stack rules" id="restrictions" tabindex="-1">
        <SettingsHeading :icon="ShieldCheck" title="全局限制" tone="sky">
          <template #help
            ><HelpTip
              label="全局限制范围"
              text="全局限制对所有平台和会话优先生效。"
          /></template>
          <UiButton
            v-if="ready"
            class="link"
            @click="go('policy', { level, ...target })"
          >
            主动联系与群聊参与设置<ChevronRight />
          </UiButton>
        </SettingsHeading>
        <div class="checks">
          <div>
            <small>云栖服务</small
            ><b>{{ state.host.enabled ? "运行中" : "已在运行设置中暂停" }}</b>
          </div>
          <div>
            <small>主动消息</small
            ><b>{{
              state.host.guard
                ? "全局暂停"
                : c.proactive_delivery
                  ? "默认开启"
                  : "默认关闭"
            }}</b>
          </div>
          <div>
            <small>额外模型调用</small
            ><b>{{
              state.host.model_guard ? "全局禁止" : "受用途与额度控制"
            }}</b>
          </div>
        </div>
        <div class="row wrap gates">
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
          <UiButton
            class="secondary"
            @click="
              selection = [...data.denied];
              mode = 'global';
            "
          >
            管理全局限制
          </UiButton>
          <UiButton
            v-if="ready"
            class="link"
            @click="go('people', { tab: 'access' })"
          >
            用户与群聊权限<ChevronRight />
          </UiButton>
        </div>
        <div v-if="!global" class="row wrap">
          <UiButton
            v-if="!global"
            class="secondary"
            @click="
              selection = [...c.denied];
              mode = 'local';
            "
          >
            {{ label }}限制 · {{ c.denied.length }} 项<ChevronRight />
          </UiButton>
          <SourcePill :own="listed('denied')" :parent="inherited" />
          <ResetButton
            v-if="listed('denied')"
            :label="label + '限制'"
            @reset="resetList('denied')"
          />
        </div>
        <div id="ignore-bots" tabindex="-1" class="field">
          <div class="row tight wrap">
            <span>忽略的机器人账号</span>
            <SourcePill
              v-if="!global"
              :own="listed('bots')"
              :parent="inherited"
            />
            <ResetButton
              v-if="listed('bots')"
              label="忽略的机器人账号"
              @reset="resetList('bots')"
            />
          </div>
          <Tags
            v-model="c.bots"
            label="忽略的机器人账号"
            placeholder="平台账号，用顿号分隔"
          />
        </div>
      </section>
      <DraftActions
        :draft="draft"
        :revision="revision"
        :defaults-changed="presetChanged"
        :default-label="
          selectedPreset ? selectedPreset.title + '预设' : '功能开关'
        "
        @defaults="restoreFeatures"
        @save="submit"
        @reset="reset()"
      />
    </template>
  </div>
  <Sheet
    v-if="mode"
    center
    :title="
      mode === 'features'
        ? global
          ? '保存全局互动设置'
          : '保存' + label + '设置'
        : mode === 'local'
          ? label + '限制'
          : '全局限制'
    "
    @close="dismiss"
  >
    <p v-if="withdrawing" class="callout warn">
      禁止记录、引用、学习、关系更新或分析时，会清理所选范围内相应的自动学习内容或待审建议。暂时停用请用功能开关。
    </p>
    <template v-if="mode === 'features'">
      <p v-if="global">
        更新所有沿用全局设置的平台和会话。单独调整过的选项会保留。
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
        启用模型任务可能产生费用。关闭自动学习或分析后停止新增，已有待审内容会保留。
      </p>
    </template>
    <template v-else-if="mode === 'global' || mode === 'local'">
      <p v-if="mode === 'local'">
        勾选要对当前{{ label }}禁用的功能，返回后保存即可生效。
      </p>
      <div class="chip-group">
        <label class="chip" v-for="(name, k) in permissions" :key="k"
          ><UiInput type="checkbox" :value="k" v-model="selection" />禁止{{
            name
          }}</label
        >
      </div>
    </template>
    <template v-else>
      <p class="callout warn">
        这项修改会影响全部平台。解除限制后，已有设置可能立即生效。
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
      ><UiButton
        class="secondary"
        @click="mode === 'check' ? (mode = 'global') : dismiss()"
      >
        返回</UiButton
      ><UiButton
        class="primary"
        :disabled="
          !!state.busy || (['global', 'local'].includes(mode) && !changed)
        "
        @click="mode === 'features' ? submit() : confirm()"
      >
        {{
          mode === "global"
            ? "查看变更"
            : mode === "local"
              ? "应用到草稿"
              : "确认保存"
        }}
      </UiButton></template
    >
  </Sheet>
</template>

<style scoped>
.ability-tools,
.ability-row,
.empty {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.ability-tools {
  padding-block: 16px;
  flex-wrap: wrap;
}
.ability-tools .filter {
  flex: 0 1 250px;
  max-width: 100%;
}
.ability-board {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 400px), 1fr));
  gap: var(--gap);
  min-width: 0;
}
.ability-set {
  padding-block: 20px 10px;
  min-width: 0;
}
.ability-set .setting-title {
  min-height: 38px;
  margin-bottom: 6px;
}
.ability-set header small {
  border-radius: 999px;
  background: var(--subtle);
  padding: 4px 9px;
  font-size: 12px;
}
.ability-row {
  min-height: 71px;
  padding: 10px 0;
  min-width: 0;
  gap: 7px;
}
.ability-row + .ability-row {
  border-top: 1px solid var(--line);
}
.ability-row .info {
  min-width: 0;
  overflow-wrap: anywhere;
}
.ability-row b,
.ability-row .info b {
  font-size: 15px;
  font-weight: 600;
}
.ability-row small {
  display: block;
  margin-top: 2px;
  font-size: 13px;
  color: var(--muted);
}
.ability-row .info > .row {
  min-height: 32px;
}
.ability-row .link {
  min-height: 32px;
  font-size: 13px;
  gap: 1px;
}
.ability-row .link svg {
  width: 14px;
}
.ability-row > .row {
  flex: none;
}
.creative-link {
  min-height: 60px;
}
.empty {
  flex-wrap: wrap;
  justify-content: center;
  color: var(--muted);
}
.checks {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
  gap: 10px;
}
.checks > div {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  background: var(--subtle);
  border-radius: 14px;
  gap: 5px;
  padding: 11px 15px;
}
.checks b {
  font-size: 14px;
}
.gates p {
  flex: 1 1 180px;
  min-width: 0;
}
@media (max-width: 700px) {
  .ability-tools .filter {
    flex: 1 1 100%;
  }
}
@media (max-width: 480px) {
  .ability-set {
    padding: 16px 17px 7px;
  }
  .ability-row {
    min-height: 67px;
  }
  .ability-row b,
  .ability-row .info b {
    font-size: 14px;
  }
  .ability-row small {
    font-size: 12px;
  }
  .ability-row .link {
    font-size: 12px;
  }
}
</style>
