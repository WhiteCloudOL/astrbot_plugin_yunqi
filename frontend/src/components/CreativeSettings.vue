<script setup lang="ts">
import { computed, ref, watch } from "vue";
import CreativeSearch from "./CreativeSearch.vue";
import CreativeLabel from "./CreativeLabel.vue";
import SettingScope from "./SettingScope.vue";
import { hasPin, resetPins, usePolicyScope } from "../usePolicyScope";
import RangeField from "../ui/RangeField.vue";
import ContactRule from "./ContactRule.vue";
import {
  Brush,
  Images,
  Save,
  Plus,
  X,
  Clock,
  Camera,
  Sparkles,
  MessageCircleHeart,
  ContactRound,
  ChevronDown,
  Album,
  BookHeart,
  Palette,
} from "@lucide/vue";
import {
  action,
  api,
  clone,
  current,
  focus,
  worldTitle,
  go,
  state,
  when,
  useDraft,
  useLoad,
  type Row,
} from "../state";
import Feedback from "./Feedback.vue";
import HelpTip from "./HelpTip.vue";
import Picker from "./Picker.vue";
import Thumb from "./Thumb.vue";
import ResetButton from "./ResetButton.vue";
import DraftReview from "./DraftReview.vue";
import SaveDock from "./SaveDock.vue";
import SearchSelect from "./SearchSelect.vue";
import PublisherAccountSelect from "./PublisherAccountSelect.vue";
import { publisherOption } from "../publication";
import Toggle from "./Toggle.vue";
import Tags from "./Tags.vue";
const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
const slotLabels: Record<string, string> = {
  waiting: "待生成",
  running: "处理中",
  published: "已发布",
  unknown: "待确认，请先核对空间",
  cancelled: "已取消或过期",
};

const props = defineProps<{
  mode: "draw" | "space";
  quotaView?: boolean;
  globalQuotaDirty?: boolean;
}>();
const space = computed(() => props.mode === "space");
const { data, loading, error, reload } = useLoad(async () => {
  const [world, service] = await Promise.all([
    api("world", {}, true),
    space.value ? api("models", {}, true) : Promise.resolve({}),
  ]);
  return { world, service };
});
const draft = useDraft();
const identity = useDraft();
const {
  level,
  endpoint,
  contact,
  id,
  pending,
  target,
  selected,
  empty,
  inherited,
  pins,
  label,
  data: scope,
  loading: scopeLoading,
  error: scopeError,
  reload: reloadScope,
} = usePolicyScope();
const quotaKeys = ["draw_auto_limit", "draw_requested_limit"] as const;
const globalQuotaTargets = ["draw-global-quota", "draw-meter"];
if (!space.value && globalQuotaTargets.includes(state.args.focus))
  level.value = "global";
const dailyField = space.value ? "space_daily" : "draw_daily";
const autoField = space.value ? "auto_space" : "auto_draw";
const requestField = space.value ? "requested_space" : "requested_draw";
const policyFields = space.value
  ? [
      "auto_space",
      "requested_space",
      "space_daily",
      "space_visibility",
      "space_image",
      "space_image_probability",
      "space_timed",
      "space_days",
      "space_start",
      "space_end",
      "space_read_own",
      "space_read_friends",
      "space_watch",
      "space_interval",
      "space_reply_mode",
      "space_actions",
      "space_reply_probability",
      "space_reply_daily",
    ]
  : ["auto_draw", "requested_draw", "draw_daily"];
const session = computed(() => level.value === "contact");
const editableFields = computed(() =>
  session.value ? [requestField] : policyFields,
);
const options = computed(() => [
  { value: "", title: "请选择发布账号" },
  ...(data.value?.service.publisher?.accounts || [])
    .filter((item: Row) => item.target === "qzone")
    .map(publisherOption),
]);
const presetDefaults = {
  self_reference: "",
  self_prompt: "",
  scene_presets: [],
};
function openProfile(fresh = false) {
  if (!data.value) return;
  const w = data.value.world;
  identity.open(
    "creative-profile/" + props.mode,
    {
      revision: w.revision,
      ...(space.value
        ? { space_account: w.config.creative.space_account }
        : {
            presets: Object.fromEntries(
              Object.keys(presetDefaults).map((key) => [key, w.config[key]]),
            ),
          }),
    },
    fresh,
  );
}
function openPolicy(fresh = false) {
  if (!scope.value?.config || !selected.value) return;
  const s = scope.value;
  draft.open(
    "creative-policy/" + props.mode + "/" + id.value,
    {
      revision: s.revision,
      inherit: [],
      ...(!space.value && level.value !== "global"
        ? {
            quotas: Object.fromEntries(
              quotaKeys.map((key) => [key, s.overrides?.rules?.[key] ?? null]),
            ),
          }
        : {}),
      values: Object.fromEntries(
        editableFields.value.map((key) => [key, s.config.creative[key]]),
      ),
      ...(space.value && !session.value
        ? { enabled: s.config.features.includes("public_wall") }
        : {}),
    },
    fresh,
  );
}
watch(data, () => openProfile(), { immediate: true });
watch(scope, () => openPolicy(), { immediate: true });
const v = computed<Row>(() =>
  scope.value?.config && selected.value ? draft.form.values : undefined,
);
const defaults = computed<Row>(() => scope.value?.parent.creative);
const defaultEnabled = computed(
  () => !!scope.value?.parent.features.includes("public_wall"),
);
const presets = computed<Row>(() => identity.form.presets);
const dirty = computed(() => draft.dirty || identity.dirty);
const quotaDirty = computed(
  () =>
    draft.dirty &&
    quotaKeys.some(
      (k) => draft.form.quotas?.[k] !== draft.original.quotas?.[k],
    ),
);
const styleDirty = computed(
  () =>
    identity.dirty ||
    (draft.dirty &&
      (!quotaDirty.value ||
        !!draft.form.inherit?.length ||
        JSON.stringify(draft.form.values) !==
          JSON.stringify(draft.original.values))),
);
const quotaInvalid = computed(
  () =>
    quotaDirty.value &&
    quotaKeys.some((k) => {
      const n = draft.form.quotas?.[k];
      return n != null && (!Number.isInteger(n) || n < -1 || n > 10000);
    }),
);
const staleProfile = computed(
  () =>
    identity.dirty &&
    data.value &&
    identity.form.revision !== data.value.world.revision,
);
const stalePolicy = computed(
  () =>
    draft.dirty && scope.value && draft.form.revision !== scope.value.revision,
);
const review = computed(() => {
  function fields(side: "original" | "form") {
    const entry: Row = {};
    if (draft.dirty) {
      const rule = draft[side];
      if (quotaDirty.value) {
        entry[session.value ? "当前会话每日额度" : "平台内每个会话的每日额度"] =
          Object.fromEntries(
            quotaKeys.map((key) => {
              const n = rule.quotas?.[key];
              return [
                key === "draw_auto_limit" ? "自主绘图" : "按要求绘图",
                n == null
                  ? "沿用上级"
                  : n === -1
                    ? "不限"
                    : n === 0
                      ? "禁用"
                      : n + " 次/日",
              ];
            }),
          );
      }
      entry[label.value + "规则"] = {
        ...rule.values,
        inherit: rule.inherit,
        ...(space.value && !session.value
          ? { 启用空间发布: rule.enabled }
          : {}),
      };
    }
    if (identity.dirty) {
      const profile = identity[side];
      const selected = options.value.find(
        (item) => item.value === profile.space_account,
      );
      entry[worldTitle(current.value) + "的档案"] = space.value
        ? {
            space_account: profile.space_account
              ? [selected?.title, selected?.description]
                  .filter(Boolean)
                  .join(" · ") || "不可用的账号"
              : "未选择",
          }
        : profile.presets;
    }
    return entry;
  }
  return { original: fields("original"), form: fields("form") };
});
const restored = computed(() => identity.restored || draft.restored);
const path = (key: string) =>
  key === "enabled" ? "features.public_wall" : "creative." + key;
function own(key: string): boolean {
  if (hasPin(pins.value, draft.form, path(key))) return true;
  if (key === "enabled") return draft.form.enabled !== defaultEnabled.value;
  return JSON.stringify(v.value[key]) !== JSON.stringify(defaults.value[key]);
}
function restore(key: string) {
  resetPins(pins.value, draft.form, path(key));
  if (key === "enabled") draft.form.enabled = defaultEnabled.value;
  else v.value[key] = clone(defaults.value[key]);
}
function field(key: string, title: string) {
  return {
    title,
    own: own(key),
    parent: inherited.value,
    onReset: () => restore(key),
  };
}
const invalidPresets = computed(() => {
  if (space.value) return false;
  const list: Row[] = presets.value?.scene_presets || [];
  return (
    list.some(
      (p) =>
        !p.name.trim() ||
        !(p.prompt.trim() || p.references.length) ||
        p.references.includes("") ||
        new Set(p.references).size !== p.references.length,
    ) ||
    new Set(list.map((p) => p.name.trim().normalize("NFKC").toLowerCase()))
      .size !== list.length
  );
});
const chooseRoleWork = (r: Row) =>
  r.reference && !r.contact && r.visibility !== "removed";
const resettable = computed(
  () =>
    !!v.value &&
    (editableFields.value.some(own) ||
      (space.value && !session.value && own("enabled"))),
);
const hasProfilePresets = computed(
  () =>
    !!presets.value &&
    !!(
      presets.value.self_prompt ||
      presets.value.self_reference ||
      presets.value.scene_presets?.length
    ),
);
const readEnabled = computed(
  () =>
    space.value &&
    (v.value?.space_read_own ||
      v.value?.space_read_friends ||
      v.value?.space_watch?.length > 0),
);
const timeInvalid = computed(
  () =>
    !!space.value &&
    !!v.value &&
    (!v.value.space_start ||
      !v.value.space_end ||
      v.value.space_start === v.value.space_end ||
      !v.value.space_days.length),
);
const intervalInvalid = computed(
  () =>
    !!space.value &&
    !!v.value &&
    (!Number.isInteger(v.value.space_interval) ||
      v.value.space_interval < 5 ||
      v.value.space_interval > 1440),
);
const repliesInvalid = computed(
  () =>
    !!space.value &&
    !!v.value &&
    (!Number.isInteger(v.value.space_reply_daily) ||
      v.value.space_reply_daily < 1 ||
      v.value.space_reply_daily > 50),
);
const badImageChance = computed(
  () =>
    space.value &&
    v.value &&
    (!Number.isInteger(v.value.space_image_probability) ||
      v.value.space_image_probability < 0 ||
      v.value.space_image_probability > 100),
);
const badReplyChance = computed(
  () =>
    space.value &&
    v.value &&
    (!Number.isInteger(v.value.space_reply_probability) ||
      v.value.space_reply_probability < 0 ||
      v.value.space_reply_probability > 100),
);
const activeScene = ref<Row>();
const spaceError = computed(() => {
  if (!space.value || !v.value || session.value) return "";
  const p = v.value;
  if (timeInvalid.value) return "请至少选择一天，开始和结束时间不能相同。";
  if (
    p.space_watch.length > 10 ||
    p.space_watch.some((x: string) => !/^[1-9][0-9]{4,11}$/.test(x))
  )
    return "最多填写 10 个 QQ 号，每个为 5 至 12 位数字。";
  if (badImageChance.value || badReplyChance.value)
    return "概率应为 0 至 100 之间的整数。";
  if (intervalInvalid.value) return "读取间隔应为 5 至 1440 分钟。";
  if (repliesInvalid.value) return "每天可互动 1 至 50 次。";
  return "";
});
const invalid = computed(
  () =>
    quotaInvalid.value ||
    staleProfile.value ||
    stalePolicy.value ||
    !data.value ||
    (identity.dirty && invalidPresets.value) ||
    (draft.dirty &&
      (!v.value ||
        (!session.value &&
          (!!spaceError.value ||
            !Number.isInteger(v.value[dailyField]) ||
            v.value[dailyField] < 1 ||
            v.value[dailyField] > 10)))),
);
const account = computed<Row | undefined>(() =>
  data.value?.service.publisher?.accounts?.find(
    (item: Row) =>
      item.target === "qzone" && item.key === identity.form.space_account,
  ),
);
const accountSelected = computed(() => !!account.value);
const mismatch = computed(
  () =>
    level.value === "adapter" &&
    !!endpoint.value &&
    !!account.value?.adapter &&
    account.value.adapter !== endpoint.value,
);
const jumpTarget = ref("");
function jump(key: string) {
  if (
    !space.value &&
    (key.startsWith("draw-session-") || globalQuotaTargets.includes(key))
  ) {
    if (
      level.value !== "global" &&
      (!selected.value || globalQuotaTargets.includes(key))
    ) {
      if (draft.dirty || state.busy) {
        state.alert = "请先保存或还原当前范围的修改，再切换到全局额度。";
        return;
      }
      level.value = "global";
    }
    focus(key);
    return;
  }
  if (
    key === "space-account" ||
    key === "self-prompt" ||
    key === "self-reference" ||
    key === "scene-presets" ||
    (selected.value && (!session.value || key.endsWith("-request")))
  ) {
    focus(key);
    return;
  }
  if (draft.dirty || props.globalQuotaDirty || state.busy) {
    state.alert = "请先保存或还原当前会话的修改，再切换到上级设置。";
    return;
  }
  const dest =
    (space.value && !key.endsWith("-request") ? account.value?.adapter : "") ||
    scope.value?.endpoint;
  endpoint.value = dest || "";
  level.value = dest ? "adapter" : "global";
  jumpTarget.value = key;
}
watch(v, (values) => {
  if (values && jumpTarget.value) {
    focus(jumpTarget.value);
    jumpTarget.value = "";
  }
});
const accountPending = computed(
  () =>
    space.value &&
    (draft.form.enabled || readEnabled.value || v.value?.requested_space) &&
    !accountSelected.value,
);
function reset() {
  if (!v.value) return;
  for (const key of editableFields.value) restore(key);
  if (space.value && !session.value) restore("enabled");
}
function revert() {
  openPolicy(true);
  openProfile(true);
}
function save() {
  if (invalid.value || !dirty.value) return Promise.resolve(false);
  return action(async () => {
    if (!data.value) return;
    let updated = false;
    try {
      if (identity.dirty) {
        const config = clone(data.value.world.config);
        if (space.value)
          config.creative.space_account = identity.form.space_account;
        else Object.assign(config, presets.value);
        await api("world_save", {
          revision: identity.form.revision,
          config,
          profile_only: true,
        });
        identity.discard();
        updated = true;
      }
      if (draft.dirty && scope.value?.config && v.value) {
        const config = clone(scope.value.config);
        Object.assign(config.creative, v.value);
        if (space.value && !session.value) {
          config.features = config.features.filter(
            (key: string) => key !== "public_wall",
          );
          if (draft.form.enabled) config.features.push("public_wall");
        }
        const inherit = [...draft.form.inherit];
        const pin_drawing = [];
        if (quotaDirty.value) {
          for (const key of quotaKeys) {
            const n = draft.form.quotas[key];
            if (n === draft.original.quotas[key]) continue;
            config.rules[key] = n ?? scope.value.parent.rules[key];
            if (n == null) inherit.push("rules." + key);
            else pin_drawing.push(key);
          }
        }
        await api("platform_policy_save", {
          ...target.value,
          revision: draft.form.revision,
          inherit,
          pin_drawing,
          config,
        });
        draft.discard();
        updated = true;
      }
    } finally {
      if (updated) state.version++;
    }
  }, "已保存创作设置");
}
defineExpose({
  review,
  jump,
  dirty,
  styleDirty,
  quotaDirty,
  quotaInvalid,
  invalid,
  resettable,
  reset,
  revert,
  save,
});
</script>
<template>
  <Feedback v-if="!data" :loading="loading" :error="error" @retry="reload" />
  <div v-else class="creative-layout stack">
    <div class="creative-tools card">
      <SettingScope
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        :disabled="
          draft.dirty ||
          (globalQuotaDirty && level === 'global') ||
          !!state.busy
        "
        @loading="pending = $event"
      />
      <CreativeSearch v-if="space" page="space" @jump="jump" />
      <p v-if="!selected" class="muted">{{ empty }}</p>
      <p v-else-if="globalQuotaDirty" class="scope-hint">
        {{
          level === "global"
            ? "已修改全局绘图额度，保存或还原后可切换范围。"
            : "已恢复全局额度草稿。切换到全局可继续编辑。"
        }}
      </p>
      <p v-else-if="draft.dirty" class="scope-hint">
        已修改{{ label }}规则，保存或还原后可切换范围。
      </p>
    </div>
    <div
      v-if="restored || staleProfile || stalePolicy"
      class="callout row wrap between"
      :class="{ warn: staleProfile || stalePolicy }"
    >
      <span>{{
        staleProfile || stalePolicy
          ? "已保存的配置发生变化，请先还原相应草稿。"
          : "已恢复上次未保存的更改。"
      }}</span>
      <UiButton v-if="identity.dirty" class="link" @click="openProfile(true)"
        >还原档案</UiButton
      >
      <UiButton v-if="draft.dirty" class="link" @click="openPolicy(true)"
        >还原{{ label }}规则</UiButton
      >
    </div>
    <div v-if="!space" v-show="quotaView">
      <Feedback
        v-if="selected && level !== 'global' && !v"
        :loading="scopeLoading"
        :error="scopeError"
        @retry="reloadScope"
      />
      <slot
        name="limits"
        :level="level"
        :contact="session ? contact : ''"
        :values="v ? draft.form.quotas : undefined"
        :invalid="quotaInvalid"
        :parent="scope?.parent?.rules"
      />
    </div>
    <div v-show="!quotaView" :class="{ 'space-columns': space }">
      <div class="stack creative-main">
        <Feedback
          v-if="selected && !v"
          :loading="scopeLoading"
          :error="scopeError"
          @retry="reloadScope"
        />
        <template v-if="v">
          <section class="card stack creative-card">
            <div class="row between wrap">
              <h2 class="row">
                <component :is="space ? Images : Brush" />{{
                  space ? "空间发布" : "绘图能力"
                }}
              </h2>
              <ResetButton
                v-if="resettable"
                group
                :label="level === 'global' ? '恢复默认' : '沿用' + inherited"
                :title="
                  '恢复' + label + '的' + (space ? '空间' : '绘图') + '规则'
                "
                @reset="reset"
              />
            </div>
            <p v-if="session" class="muted">
              此处调整会话中的{{ space ? "发布" : "绘图" }}请求。{{
                space
                  ? "定时发布、配图、读取和互动由发布账号所在的平台决定。"
                  : "没有会话的创作按唯一启用的平台处理，启用多个平台时沿用全局。"
              }}
              <UiButton
                class="link"
                :disabled="draft.dirty || !!state.busy"
                @click="jump(space ? 'space-enabled' : 'draw-auto')"
                >{{ space ? "查看发布规则" : "查看自主绘图" }}</UiButton
              >
            </p>
            <CreativeLabel
              v-if="space && !session"
              id="space-enabled"
              tabindex="-1"
              v-bind="field('enabled', '启用空间发布')"
              help="允许发布动态、点赞、评论和回复。关闭后仍可浏览和定期读取。"
            >
              <Toggle v-model="draft.form.enabled" label="启用空间发布" />
            </CreativeLabel>
            <div class="features">
              <ContactRule
                v-if="!session"
                :id="space ? 'space-auto' : 'draw-auto'"
                tabindex="-1"
                :icon="Sparkles"
                tone="berry"
                :title="space ? '自主发表空间' : '自主发起绘图'"
                :description="
                  space
                    ? '公开活动结束后，可写一条动态分享近况。'
                    : '活动结束后，可把适合的场景画下来。'
                "
                :help="
                  space
                    ? '可在日程偏好中调整活动的公开范围。'
                    : '开启主动消息且对方允许时，可随消息分享作品。'
                "
                :parent="inherited"
                :own="own(autoField)"
                v-model="v[autoField]"
                @reset="restore(autoField)"
              />
              <ContactRule
                :id="space ? 'space-request' : 'draw-request'"
                tabindex="-1"
                :icon="MessageCircleHeart"
                tone="lilac"
                :title="space ? '按要求发表空间' : '按要求绘图'"
                :description="
                  space
                    ? '允许主要用户在聊天中请求发布动态。'
                    : '收到绘图请求后，可将作品发回原会话。'
                "
                :parent="inherited"
                :own="own(requestField)"
                v-model="v[requestField]"
                @reset="restore(requestField)"
              />
            </div>
            <div
              v-if="!session"
              class="daily-setting"
              :id="space ? 'space-daily' : 'draw-daily'"
              tabindex="-1"
            >
              <CreativeLabel
                v-bind="
                  field(
                    dailyField,
                    space ? '每日自主发布上限' : '每日自主绘图上限',
                  )
                "
                :help="
                  space
                    ? '按角色当地日期统计，定时动态优先占用额度。'
                    : '按角色当地日期统计，同时受全局绘图额度限制。'
                "
              />
              <RangeField
                required
                :label="space ? '每日自主发布上限' : '每日自主绘图上限'"
                v-model="v[dailyField]"
                :min="1"
                :max="10"
                :steps="[1, 3, 5, 10]"
                unit="次"
              />
            </div>
            <p
              v-if="
                space &&
                !session &&
                !draft.form.enabled &&
                (v.space_timed ||
                  v.auto_space ||
                  v.requested_space ||
                  (readEnabled && v.space_reply_mode !== 'off'))
              "
              class="callout warn"
            >
              空间发布已关闭，不能发动态、点赞或评论。
            </p>
            <p v-if="accountPending" class="callout warn row between wrap">
              <span>发布和定期读取需要选择已连接的空间账号。</span>
              <UiButton class="link" @click="focus('space-account')"
                >选择账号</UiButton
              >
            </p>
          </section>
          <template v-if="space && !session">
            <section class="card stack creative-card">
              <h2 class="row"><Camera />动态与配图</h2>
              <div class="field" id="space-visibility" tabindex="-1">
                <CreativeLabel v-bind="field('space_visibility', '可见范围')" />
                <SearchSelect
                  v-model="v.space_visibility"
                  label="可见范围"
                  :options="{
                    private: '仅自己',
                    friends: '好友',
                    public: '公开',
                  }"
                />
              </div>
              <CreativeLabel
                id="space-image"
                tabindex="-1"
                v-bind="field('space_image', '自主发布时配图')"
                help="根据人设、当前场景与绘图预设生成。无法配图时，会发布纯文字。"
              >
                <Toggle v-model="v.space_image" label="自主发布时配图" />
              </CreativeLabel>
              <div class="daily-setting" id="space-image-chance" tabindex="-1">
                <CreativeLabel
                  v-bind="field('space_image_probability', '配图概率')"
                />
                <RangeField
                  label="配图概率"
                  required
                  :min="0"
                  :max="100"
                  :steps="[0, 25, 50, 75, 100]"
                  v-model="v.space_image_probability"
                  unit="%"
                />
                <small>{{
                  v.space_image
                    ? "每条动态独立决定是否配图。"
                    : "可预先调整，开启配图后生效。"
                }}</small>
              </div>
            </section>
            <section class="card stack creative-card">
              <h2 class="row"><Clock />发布日历</h2>
              <CreativeLabel
                id="space-timing"
                tabindex="-1"
                v-bind="field('space_timed', '定时主动发布')"
                help="在所选日期的时间段内随机发布一次。无需等日程结束，优先占用每日自主发布额度。"
              >
                <Toggle v-model="v.space_timed" label="定时主动发布" />
              </CreativeLabel>
              <div id="space-days" class="field" tabindex="-1">
                <CreativeLabel v-bind="field('space_days', '发布日')">
                  <UiButton
                    class="link"
                    @click="v.space_days = [1, 2, 3, 4, 5, 6, 7]"
                    >每天</UiButton
                  >
                </CreativeLabel>
                <div class="week">
                  <label v-for="(name, i) in weekdays" :key="i">
                    <UiInput
                      type="checkbox"
                      :value="i + 1"
                      v-model="v.space_days"
                    /><span>周{{ name }}</span></label
                  >
                </div>
              </div>
              <div id="space-hours" class="stack" tabindex="-1">
                <CreativeLabel
                  title="发布时间段"
                  :parent="inherited"
                  :own="own('space_start') || own('space_end')"
                  @reset="
                    restore('space_start');
                    restore('space_end');
                  "
                />
                <div class="hours">
                  <div
                    class="field"
                    v-for="(name, key) in {
                      space_start: '开始时间',
                      space_end: '结束时间',
                    }"
                    :key="key"
                  >
                    <span class="muted">{{ name }}</span>
                    <UiDate type="time" :aria-label="name" v-model="v[key]" />
                  </div>
                </div>
              </div>
              <small class="muted"
                >{{ data.world.config.timezone }} · {{ v.space_start }} 至
                {{ v.space_end < v.space_start ? "次日 " : ""
                }}{{ v.space_end }}。{{
                  v.space_timed
                    ? "明确失败后从 5 分钟起延后重试，最迟到次日同一开始时间。结果未知时暂停重发。"
                    : "开启定时主动发布后生效。"
                }}</small
              >
            </section>
            <section class="card stack creative-card">
              <h2 class="row"><Album />定期读取</h2>
              <CreativeLabel
                id="space-read-own"
                tabindex="-1"
                v-bind="field('space_read_own', '我的空间评论')"
              >
                <Toggle label="我的空间评论" v-model="v.space_read_own" />
              </CreativeLabel>
              <CreativeLabel
                id="space-read-friends"
                tabindex="-1"
                v-bind="field('space_read_friends', '好友动态与评论')"
              >
                <Toggle label="好友动态与评论" v-model="v.space_read_friends" />
              </CreativeLabel>
              <div class="field" id="space-watch" tabindex="-1">
                <CreativeLabel
                  v-bind="field('space_watch', '指定 QQ 的空间')"
                  help="最多设置 10 个 QQ 号，每个 5 至 12 位。"
                />
                <Tags
                  label="指定 QQ 的空间"
                  placeholder="选填，多个 QQ 号用逗号分隔"
                  v-model="v.space_watch"
                />
              </div>
              <div class="daily-setting" id="space-interval" tabindex="-1">
                <CreativeLabel v-bind="field('space_interval', '读取间隔')" />
                <RangeField
                  v-model="v.space_interval"
                  label="读取间隔（分钟）"
                  required
                  :min="5"
                  :max="1440"
                  unit="分钟"
                  :steps="[15, 30, 60, 120]"
                />
                <small v-if="!readEnabled"
                  >选择一种读取来源后，才会定期检查新内容。</small
                >
              </div>
            </section>
            <section class="card stack creative-card">
              <h2 class="row"><MessageCircleHeart />点赞、评论与回复</h2>
              <div class="field" id="space-reply" tabindex="-1">
                <CreativeLabel v-bind="field('space_reply_mode', '自主互动')" />
                <SearchSelect
                  label="自主互动"
                  v-model="v.space_reply_mode"
                  :options="{
                    off: '只读，不自动互动',
                    model: '由模型判断时机',
                    probability: '按概率触发互动',
                  }"
                />
                <small class="muted" v-if="v.space_reply_mode !== 'off'"
                  >仅考虑开启后的新内容。模型会读取相关正文和评论，不合适时会跳过。</small
                >
              </div>
              <div class="field" id="space-like" tabindex="-1">
                <CreativeLabel v-bind="field('space_actions', '互动方式')" />
                <div
                  v-rail
                  class="segmented space-actions"
                  role="group"
                  aria-label="互动方式"
                >
                  <UiButton
                    v-for="(label, key) in {
                      comment: '评论与回复',
                      like: '只点赞',
                      either: '点赞或评论',
                    }"
                    :key="key"
                    :class="{ active: v.space_actions === key }"
                    :aria-pressed="v.space_actions === key"
                    @click="v.space_actions = key"
                    >{{ label }}</UiButton
                  >
                </div>
                <small
                  >{{
                    v.space_actions === "like"
                      ? "仅考虑好友或指定 QQ 的新动态，不发表文字，也不回复评论。"
                      : v.space_actions === "either"
                        ? "好友或指定 QQ 的新动态可点赞或评论，二选一。收到评论时可回复。"
                        : "可评论好友或指定 QQ 的新动态，也可回复收到的评论，不自动点赞。"
                  }}{{
                    v.space_reply_mode === "off"
                      ? "当前为只读，手动操作不受此开关影响。"
                      : ""
                  }}</small
                >
              </div>
              <div class="daily-setting" id="space-reply-chance" tabindex="-1">
                <CreativeLabel
                  v-bind="field('space_reply_probability', '互动概率')"
                />
                <RangeField
                  v-model="v.space_reply_probability"
                  label="互动概率"
                  required
                  :min="0"
                  :max="100"
                  unit="%"
                  :steps="[0, 25, 50, 75, 100]"
                />
                <small v-if="v.space_reply_mode !== 'probability'"
                  >仅在选择「按概率触发互动」时生效。</small
                >
              </div>
              <div class="daily-setting" id="space-reply-daily" tabindex="-1">
                <CreativeLabel
                  v-bind="field('space_reply_daily', '每日自主互动上限')"
                  help="点赞、评论与回复共用额度，手动操作不计入。"
                />
                <RangeField
                  v-model="v.space_reply_daily"
                  label="每日自主互动上限（次）"
                  required
                  :min="1"
                  :max="50"
                  unit="次"
                  :steps="[1, 5, 10, 20]"
                />
              </div>
            </section>
            <p class="danger-text" role="alert" v-if="spaceError">
              {{ spaceError }}
            </p>
          </template>
        </template>
        <template v-if="!space && presets">
          <section class="card stack creative-card">
            <div class="row between wrap">
              <h2 class="row"><Palette />绘图提示词预设</h2>
              <ResetButton
                v-if="hasProfilePresets"
                group
                label="重置形象与场景"
                @reset="identity.form.presets = clone(presetDefaults)"
              />
            </div>
            <div class="row wrap between">
              <p class="identity-hint">
                <b>{{ worldTitle(current) }} · 当前档案</b>
                <small
                  >自我形象与场景预设跟随当前档案，所有平台和会话共用。</small
                >
              </p>
              <UiButton
                class="link"
                v-if="identity.dirty"
                @click="openProfile(true)"
                >还原档案</UiButton
              >
            </div>
            <label class="field">
              自我形象提示词
              <UiTextarea
                id="self-prompt"
                v-model.trim="presets.self_prompt"
                maxlength="3000"
                rows="4"
                placeholder="角色稳定的外貌、服饰或画风"
              />
            </label>
            <div class="field" id="self-reference" tabindex="-1">
              <span
                >自我参考图
                <HelpTip
                  text="画到当前角色时自动使用所选参考图，包括空间配图。手动选择的参考图优先。"
              /></span>
              <Picker
                v-model="presets.self_reference"
                op="works"
                nullable
                :filter="chooseRoleWork"
                placeholder="不使用自我参考图"
              >
                <template #option="{ item }">
                  <Thumb
                    :id="item.id"
                    :revision="item.revision"
                    :alt="item.title"
                    class="preset-thumb"
                  />
                  <span class="grow">{{ item.title }}</span>
                </template>
              </Picker>
            </div>
          </section>
          <section
            class="card stack creative-card"
            id="scene-presets"
            tabindex="-1"
          >
            <div class="row between wrap">
              <h2 class="row">
                <BookHeart />
                场景预设
                <HelpTip
                  text="可只填写提示词、只选参考图或同时设置。手动绘图可选用预设，聊天请求和角色活动明确提及唯一匹配的预设名称时也可使用。"
                />
              </h2>
              <UiButton
                type="button"
                class="link"
                :disabled="presets.scene_presets.length >= 20"
                @click="
                  presets.scene_presets.push({
                    name: '',
                    prompt: '',
                    references: [],
                  });
                  activeScene = presets.scene_presets.at(-1);
                "
              >
                <Plus />添加场景
              </UiButton>
            </div>
            <p v-if="!presets.scene_presets.length" class="empty-scenes">
              把常用的场景、光线和参考图存成预设。下次绘图时，选一个名字就能复用。
            </p>
            <div
              v-for="(preset, i) in presets.scene_presets"
              :key="i"
              class="scene"
            >
              <UiButton
                type="button"
                class="scene-head"
                :aria-expanded="activeScene === preset"
                @click="
                  activeScene = activeScene === preset ? undefined : preset
                "
              >
                <span class="scene-count">{{ Number(i) + 1 }}</span>
                <span class="grow truncate"
                  ><strong>{{ preset.name || "新场景" }}</strong
                  ><small class="truncate">{{
                    preset.prompt || "还没有画面描述"
                  }}</small></span
                >
                <small>{{ preset.references.length }} 张参考图</small
                ><ChevronDown />
              </UiButton>
              <div v-if="activeScene === preset" class="stack scene-form">
                <div class="row">
                  <label class="field grow"
                    >场景名称<UiInput
                      v-model.trim="preset.name"
                      maxlength="120"
                      placeholder="如 午后咖啡馆"
                  /></label>
                  <UiButton
                    type="button"
                    class="icon"
                    aria-label="移除场景预设"
                    @click="presets.scene_presets.splice(i, 1)"
                  >
                    <X />
                  </UiButton>
                </div>
                <label class="field"
                  >提示词<UiTextarea
                    v-model.trim="preset.prompt"
                    maxlength="3000"
                    rows="3"
                    placeholder="场景布置、色调、光线和氛围"
                  />
                </label>
                <div class="row between">
                  <span>参考图 · {{ preset.references.length }}</span>
                  <UiButton
                    type="button"
                    class="link"
                    :disabled="preset.references.length >= 4"
                    @click="preset.references.push('')"
                  >
                    <Plus />添加参考图
                  </UiButton>
                </div>
                <div
                  v-for="(_, index) in preset.references"
                  :key="index"
                  class="row"
                >
                  <Picker
                    class="grow"
                    v-model="preset.references[index]"
                    op="works"
                    :filter="
                      (r) =>
                        chooseRoleWork(r) &&
                        (r.id === preset.references[index] ||
                          !preset.references.includes(r.id))
                    "
                    placeholder="选择参考图"
                  >
                    <template #option="{ item }">
                      <Thumb
                        :id="item.id"
                        :revision="item.revision"
                        :alt="item.title"
                        class="preset-thumb"
                      />
                      <span class="grow">{{ item.title }}</span>
                    </template>
                  </Picker>
                  <UiButton
                    type="button"
                    class="icon"
                    aria-label="移除参考图"
                    @click="preset.references.splice(index, 1)"
                  >
                    <X />
                  </UiButton>
                </div>
              </div>
            </div>
            <p v-if="invalidPresets" class="danger-text" role="alert">
              请为每个场景设置唯一名称和提示词或完整的参考图。
            </p>
          </section>
        </template>
      </div>
      <aside v-if="space" class="stack creative-aside">
        <section
          id="space-account"
          tabindex="-1"
          class="card stack creative-card profile-card"
        >
          <div class="row between wrap">
            <h2 class="row"><ContactRound />发布账号</h2>
            <span :class="['badge', accountSelected ? 'good' : 'warm']">{{
              accountSelected ? "已选择" : "待配置"
            }}</span>
          </div>
          <p class="identity-hint">
            <b>{{ worldTitle(current) }} · 当前档案</b>
            <small>发布和定期读取共用此账号，切换设置范围时保持不变。</small>
          </p>
          <PublisherAccountSelect
            v-model="identity.form.space_account"
            label="QQ 空间发布账号"
            :options="options"
          />
          <UiButton
            v-if="!accountSelected && options.length === 2"
            class="secondary"
            @click="identity.form.space_account = options[1].value"
            >使用唯一可用账号</UiButton
          >
          <small
            v-if="identity.form.space_account && !accountSelected"
            class="warm-text"
            >原账号当前不可用，请重新选择或检查平台连接。</small
          >
          <div v-if="mismatch" class="callout warn">
            已选账号属于 {{ account?.adapter }}，当前规则适用于 {{ endpoint }}。
            <UiButton
              class="link"
              :disabled="draft.dirty || !!state.busy"
              @click="endpoint = account?.adapter"
              >查看账号所在平台</UiButton
            >
          </div>
          <small class="muted"
            >需使用已连接 SnowLuma 的 AiocqHttp（OneBot）账号。</small
          >
          <div v-if="identity.dirty" class="row wrap between">
            <small class="warm-text">档案未保存</small
            ><UiButton class="link" @click="openProfile(true)"
              >还原账号</UiButton
            >
          </div>
        </section>
        <section class="card stack creative-card creative-links">
          <h2 class="row"><Images />发布与作品</h2>
          <div
            v-if="!identity.dirty && data.service.space_status?.slot"
            class="stack"
          >
            <b
              >定时动态 ·
              {{ slotLabels[data.service.space_status.slot.state] }}</b
            >
            <small
              >{{ when(data.service.space_status.slot.due)
              }}<template
                v-if="
                  data.service.space_status.slot.attempts &&
                  data.service.space_status.slot.state === 'running'
                "
              >
                · 下次重试
                {{ when(data.service.space_status.slot.next_at) }}</template
              ></small
            >
          </div>
          <div
            v-if="!identity.dirty && data.service.space_status?.scan?.checked"
            class="stack"
          >
            <b>上次读取 · {{ when(data.service.space_status.scan.checked) }}</b>
            <small
              >{{ data.service.space_status.scan.posts }} 条动态 ·
              {{ data.service.space_status.scan.comments }} 条评论</small
            >
            <small v-if="data.service.space_status.scan.status !== 'ok'"
              >部分请求未完成，请核对账号和接口权限。</small
            >
          </div>
          <UiButton
            class="secondary"
            @click="go('drawing', { ...target, focus: 'self-prompt' })"
            >绘图与形象预设</UiButton
          >
          <UiButton
            class="secondary"
            @click="go('people', { id: target.contact, tab: 'access' })"
            >用户与群聊权限</UiButton
          >
          <UiButton class="primary" @click="go('works', { tab: 'moments' })">
            查看空间动态
          </UiButton>
        </section>
      </aside>
    </div>
    <SaveDock v-if="space" :dirty="dirty">
      <DraftReview
        v-if="dirty"
        :draft="review"
        :invalid="invalid || !!state.busy"
        :scope="
          [
            draft.dirty && label + '规则',
            identity.dirty && worldTitle(current) + '的账号',
          ]
            .filter(Boolean)
            .join(' · ')
        "
        @save="save"
      />
      <UiButton
        class="secondary"
        v-if="dirty"
        @click="revert"
        :disabled="!!state.busy"
        >还原</UiButton
      >
      <UiButton
        class="primary"
        :disabled="!dirty || invalid || !!state.busy"
        v-check-dates
        @click="save"
        ><Save />保存设置</UiButton
      >
    </SaveDock>
  </div>
</template>

<style scoped>
.creative-tools {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding-block: 16px;
}
.creative-tools .creative-search {
  flex: 1 1 185px;
  max-width: 270px;
}
.creative-tools p {
  flex-basis: 100%;
  font-size: 13px;
}
.scope-hint {
  color: var(--brand);
}
.identity-hint {
  display: grid;
  gap: 6px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.identity-hint b {
  font-size: 14px;
  font-weight: 600;
  color: var(--lilac);
}
.identity-hint small {
  color: var(--muted);
}
.creative-layout .muted,
.identity-hint small {
  line-height: 1.65;
}
.creative-layout > div,
.creative-aside,
.creative-links,
.creative-card {
  min-width: 0;
}
.creative-main > .creative-card,
.creative-links,
.profile-card {
  animation: scene-in 0.24s var(--ease-smooth);
}
.creative-layout :deep(.targeted) {
  scroll-margin-block: calc(var(--mast-height) + 18px) 155px;
}
@media (max-width: 680px) {
  .creative-tools .creative-search {
    max-width: none;
  }
}
.space-columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(245px, 30%);
  align-items: start;
  gap: var(--gap);
}
.creative-main {
  min-width: 0;
  container: creative / inline-size;
}
.creative-card {
  gap: 15px;
}
.creative-card h2 svg,
.creative-aside h2 svg {
  color: var(--brand);
  width: 20px;
  height: 20px;
}
.creative-links > .stack {
  gap: 6px;
  background: var(--subtle);
  border-radius: 16px;
  padding: 14px;
}
.features {
  margin-block: -8px;
}
.features > * + * {
  border-top: 1px solid var(--line);
}
.daily-setting {
  display: grid;
  gap: 9px;
  background: var(--subtle);
  padding: 16px;
  border-radius: 16px;
  font-size: 14px;
  font-weight: 550;
}
.daily-setting small {
  font-size: 13px;
  color: var(--muted);
  font-weight: 450;
}
.empty-scenes {
  background: var(--subtle);
  border-radius: 16px;
  padding: 15px;
  color: var(--muted);
  line-height: 1.75;
}
.scene {
  border: 1px solid var(--line);
  border-radius: 16px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.scene-head {
  width: 100%;
  padding: 14px 15px;
  text-align: left;
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--ink);
  border-radius: 16px;
  min-width: 0;
}
.scene-head strong,
.scene-head small {
  display: block;
}
.scene-head small {
  font-size: 13px;
  color: var(--muted);
  font-weight: 450;
}
.scene-head svg {
  width: 15px;
  color: var(--brand);
  flex: none;
}
.scene-head[aria-expanded="true"] {
  background: var(--subtle);
}
.scene-head[aria-expanded="true"] svg {
  transform: rotate(180deg);
}
.scene-count {
  display: grid;
  place-items: center;
  width: 35px;
  height: 35px;
  border-radius: 13px;
  background: var(--lilac-bg);
  color: var(--lilac);
  font-weight: 650;
  flex: none;
}
.scene-form {
  padding: 15px;
  gap: 13px;
  animation: scene-in 0.22s var(--ease-smooth);
}
@keyframes scene-in {
  from {
    opacity: 0.3;
    transform: translateY(-4px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
.week,
.hours {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 7px;
}
.hours {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: end;
  gap: 14px;
}
.week label {
  position: relative;
}
.week input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
  width: 100%;
  height: 100%;
}
.week span {
  display: block;
  border-radius: 13px;
  padding: 10px 0;
  text-align: center;
  border: 1px solid var(--line);
  font-size: 13px;
}
.week input:checked + span {
  background: var(--soft);
  color: var(--brand);
  border-color: var(--berry);
  font-weight: 600;
}
.week input:focus-visible + span {
  outline: 2px solid var(--brand);
  outline-offset: 2px;
}
.preset-thumb {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  flex: none;
}
@media (min-width: 970px) and (min-height: 730px) {
  .creative-aside {
    position: sticky;
    top: calc(var(--mast-height, 74px) + 17px);
  }
}
@media (max-width: 969px) {
  .creative-aside {
    display: contents;
  }
  .space-columns > .creative-main:empty {
    display: none;
  }
  .profile-card {
    order: -1;
  }
  .space-columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
@container creative (max-width:510px) {
  .week {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
  .daily-setting {
    padding: 13px;
  }
  .hours,
  .creative-main .fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .scene-head {
    gap: 8px;
    padding: 10px;
  }
  .scene-count {
    display: none;
  }
  .scene-form {
    padding: 13px;
  }
}
.space-actions {
  width: 100%;
  display: flex;
}
.space-actions button {
  flex: 1 1 auto;
  font-size: 13px;
  padding-inline: 4px;
  white-space: nowrap;
}
</style>
