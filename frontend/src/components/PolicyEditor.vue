<script setup lang="ts">
import RecentDialogue from "./RecentDialogue.vue";
import ContactRule from "./ContactRule.vue";
import { computed, onMounted } from "vue";
import {
  MessagesSquare,
  ChevronDown,
  Clock3,
  AudioLines,
  Timer,
  TextQuote,
  CalendarClock,
  Tags as TagsIcon,
  Moon,
  SlidersHorizontal,
} from "@lucide/vue";
import { capabilities, contactDefault, same } from "../contactPolicy";
import { kinds } from "../labels";
import { clone, focus, state, zone, type Row } from "../state";
import DateField from "./DateField.vue";
import DateList from "./DateList.vue";
import HelpTip from "./HelpTip.vue";
import InheritedField from "./InheritedField.vue";
import PolicyCapabilities from "./PolicyCapabilities.vue";
import GroupParticipation from "./GroupParticipation.vue";
import RangeField from "../ui/RangeField.vue";
import { hasPin, resetPins } from "../usePolicyScope";
import PolicyHours from "./PolicyHours.vue";
import ResetButton from "./ResetButton.vue";
import SearchSelect from "./SearchSelect.vue";
import Tags from "./Tags.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{
  form: Row;
  base: Row;
  baseCap?: number;
  pins?: string[];
  detail?: Row;
  level: "global" | "adapter" | "contact";
}>();
onMounted(() => {
  if (state.args.focus && props.detail) focus(state.args.focus);
});
const rules = computed(() => props.form.rules);
const member = computed(() => props.detail?.kind === "member");
const group = computed(() => props.detail?.kind === "group");
const source = computed(() =>
  props.level === "global"
    ? "初始值"
    : props.level === "adapter"
      ? "全局设置"
      : member.value
        ? "本群设置"
        : "平台设置",
);
const canContact = computed(() => capabilities(props.detail?.kind));
const types = computed(() =>
  Object.keys(kinds).filter(
    (k) => !props.detail || group.value === k.startsWith("group"),
  ),
);
const changed = (key: string) =>
  !!props.form.pinned?.includes(key) ||
  (key === "per_kind" && !!props.form.kindPins?.length) ||
  hasPin(props.pins, props.form, "rules." + key) ||
  !same(rules.value[key], props.base[key]);
const drawingKeys = ["draw_auto_limit", "draw_requested_limit"];
const capChanged = computed(
  () =>
    props.form.cap !== props.baseCap ||
    hasPin(props.pins, props.form, "account_cap"),
);
function resetCap() {
  props.form.cap = props.baseCap;
  resetPins(props.pins, props.form, "account_cap");
}
const custom = computed(
  () =>
    Object.keys(rules.value).some(
      (k) => !drawingKeys.includes(k) && changed(k),
    ) ||
    (props.detail
      ? canContact.value.some(
          (k) =>
            props.form.permissions[k] &&
            props.form.permissions[k].effect !== "inherit",
        )
      : capChanged.value),
);
function reset(key: string) {
  resetPins(props.pins, props.form, "rules." + key);
  if (props.form.pinned)
    props.form.pinned = props.form.pinned.filter((k: string) => k !== key);
  rules.value[key] = clone(props.base[key]);
}
const expiredKeys = computed(() =>
  props.detail && props.form.expiredRules
    ? Object.keys(props.detail.rules).filter(
        (k) => !["expires_at", "contacts"].includes(k) && !changed(k),
      )
    : [],
);
function importExpired() {
  if (!props.detail) return;
  for (const key of expiredKeys.value) {
    const value = props.detail.rules[key];
    if (key === "per_kind" && props.form.kindPins) {
      props.form.kindPins = [...props.detail.kind_pins];
      // Missing pinned entries explicitly remove a category override.
      for (const kind of props.form.kindPins) {
        if (value[kind] == null) delete rules.value.per_kind[kind];
        else rules.value.per_kind[kind] = value[kind];
      }
    } else {
      rules.value[key] = clone(value);
      props.form.pinned.push(key);
    }
  }
}
function restore() {
  const drawings = Object.fromEntries(
    drawingKeys.filter((k) => k in rules.value).map((k) => [k, rules.value[k]]),
  );
  props.form.rules = { ...clone(props.base), ...drawings };
  if (!props.detail) {
    for (const key of Object.keys(props.base)) {
      if (!drawingKeys.includes(key))
        resetPins(props.pins, props.form, "rules." + key);
    }
    resetCap();
    return;
  }
  if (props.form.kindPins) props.form.kindPins = [];
  props.form.pinned = props.form.pinned.filter((k: string) =>
    drawingKeys.includes(k),
  );
  for (const key of canContact.value) {
    if (props.detail.permissions[key])
      props.form.permissions[key] = { effect: "inherit", expires_at: null };
    else delete props.form.permissions[key];
  }
}
defineExpose({ restore, custom });
const fields = [
  { key: "interval", title: "最短间隔（分钟）", max: 43200 },
  { key: "recent", title: "聊天后等待（分钟）", max: 1440 },
  { key: "topic_gap", title: "同话题间隔（分钟）", max: 525600 },
  {
    key: "silence_days",
    title: "无互动后暂停（天）",
    max: 3650,
    help: "设为 0 时不按未互动天数暂停。",
  },
];
const airDaily = computed({
  get: () => (rules.value.air_daily === -1 ? "" : rules.value.air_daily),
  set: (value: number | string) => {
    rules.value.air_daily = value === "" ? -1 : Number(value);
  },
});
const airDailyLabel = (value: number) =>
  value === -1 ? "不限" : value + " 次";
const modes: Record<string, string> = {
  disabled: "关闭",
  rules: "规则接话",
  watch: "仅观察",
  quiet: "读空气 · 克制",
  natural: "读空气 · 自然",
  active: "读空气 · 活跃",
};
const participationKeys = ["observe", "group_reply", "air_model"];
function participationAllowed(key: string) {
  const effect = props.detail?.effects?.[key];
  if (effect?.hard && !effect.local) return false;
  const local = props.detail ? props.form.permissions[key]?.effect : undefined;
  if (local && local !== "inherit") return local === "allow";
  return (
    (props.detail ? props.base.contacts[key] : rules.value.contacts[key]) ??
    contactDefault(rules.value, key)
  );
}
const participation = computed({
  get() {
    if (!participationAllowed("observe")) return "disabled";
    if (!participationAllowed("group_reply") || rules.value.air === "watch")
      return "watch";
    if (rules.value.air === "off") return "rules";
    return participationAllowed("air_model") ? rules.value.air : "watch";
  },
  set(mode: string) {
    rules.value.air = mode === "disabled" || mode === "rules" ? "off" : mode;
    if (props.form.pinned && !props.form.pinned.includes("air"))
      props.form.pinned.push("air");
    for (const key of participationKeys) {
      const allowed =
        mode !== "disabled" &&
        (key === "observe" || mode !== "watch") &&
        (key !== "air_model" || mode !== "rules");
      if (props.detail) {
        props.form.permissions[key] = {
          effect: allowed ? "allow" : "deny",
          expires_at: props.form.permissions[key]?.expires_at ?? null,
        };
      } else rules.value.contacts[key] = allowed;
    }
  },
});
const participationChanged = computed(
  () =>
    changed("air") ||
    participationKeys.some((key) =>
      props.detail
        ? !!props.form.permissions[key] &&
          props.form.permissions[key].effect !== "inherit"
        : rules.value.contacts[key] !== props.base.contacts[key] ||
          hasPin(props.pins, props.form, "rules.contacts." + key),
    ),
);
function resetParticipation() {
  reset("air");
  for (const key of participationKeys) {
    resetPins(props.pins, props.form, "rules.contacts." + key);
    if (props.detail) {
      if (props.detail.permissions[key])
        props.form.permissions[key] = { effect: "inherit", expires_at: null };
      else delete props.form.permissions[key];
    } else if (Object.hasOwn(props.base.contacts, key))
      rules.value.contacts[key] = props.base.contacts[key];
    else delete rules.value.contacts[key];
  }
}
const initiativeLevels = {
  quiet: "克制 · 重要进展与明确延续",
  natural: "自然 · 日常分享和兴趣话题",
  active: "活跃 · 更积极寻找合适话题",
};
const ruleTriggers = [
  { key: "reply_call", title: "被呼唤" },
  { key: "reply_interest", title: "兴趣话题" },
  { key: "reply_invitation", title: "公开邀请与追问" },
];
const topicFields = [
  {
    key: "reply_aliases",
    title: "角色别名",
    placeholder: "输入昵称或简称后回车",
    help: "自动识别人设名称，也可以添加群友常用的称呼。",
  },
  {
    key: "reply_interests",
    title: "关注话题",
    placeholder: "如摄影、游戏、猫咪",
    help: "作为规则触发依据，也供读空气判断参考。群聊兴趣和公开项目兴趣也会考虑。",
  },
];
const calendars: Record<string, string> = {
  normal: "正常联系",
  skip_cn: "跳过大陆假期和指定日期",
  only_cn: "仅大陆假期和指定日期",
  skip: "跳过指定日期",
  only: "仅指定日期",
};
const toggles = [
  {
    key: "use_timing",
    title: "由模型判断时机",
    icon: Clock3,
    tone: "peach",
    description: "发送前结合近期对话判断是否适合打扰。",
  },
  {
    key: "voice",
    title: "允许主动消息使用语音",
    icon: AudioLines,
    tone: "lilac",
    description: "按语音设置决定是否朗读，遵守勿扰与频率限制。",
  },
] as const;
function resetLimit(key: string) {
  resetPins(props.pins, props.form, "rules.per_kind." + key);
  const value = props.base.per_kind[key];
  if (value === undefined) delete rules.value.per_kind[key];
  else rules.value.per_kind[key] = value;
  if (props.form.kindPins)
    props.form.kindPins = props.form.kindPins.filter((k: string) => k !== key);
  else if (props.detail && same(props.base.per_kind, rules.value.per_kind))
    reset("per_kind");
}
function setLimit(key: string, ev: Event) {
  const value = (ev.target as HTMLInputElement).value;
  if (value === "" && props.detail) resetLimit(key);
  else if (value === "") delete rules.value.per_kind[key];
  else rules.value.per_kind[key] = Number(value);
}
</script>
<template>
  <div
    class="stack policy-editor"
    :class="{ personal: !!detail, inGroup: group }"
  >
    <div v-if="detail" class="row wrap warnings">
      <span class="badge warm" v-if="state.host.guard">全局已禁止外发</span>
      <span class="badge warm" v-else-if="!detail.delivery"
        >此会话的主动消息已关闭</span
      >
      <span class="badge warm" v-if="detail.paused_until > state.clock"
        >联系已暂停</span
      >
      <span
        class="badge warm"
        v-if="rules.expires_at && rules.expires_at <= state.clock"
        >截止时间已过，请清除或延长有效期</span
      >
    </div>
    <div v-if="detail && form.expiredRules" class="callout warn">
      原策略已到期。当前从上级设置开始调整，保存时仅应用草稿里的变更。
      <UiButton
        v-if="expiredKeys.length"
        class="link"
        title="把原规则加入草稿，保留已修改的项目，不沿用过期时间"
        @click="importExpired"
        >带入原规则</UiButton
      >
    </div>

    <PolicyCapabilities
      :pins="pins"
      v-if="!group"
      :form="form"
      :base="base"
      :detail="detail"
      :level="level"
    />
    <section v-if="!member" class="style-area" id="voice-policy" tabindex="-1">
      <h3 class="row"><TextQuote />发送时机与表达</h3>
      <div class="timing-options">
        <ContactRule
          v-for="item in toggles"
          :key="item.key"
          :id="'policy-' + item.key"
          tabindex="-1"
          :icon="item.icon"
          :tone="item.tone"
          :title="item.title"
          :description="item.description"
          :parent="
            level === 'global'
              ? '默认值'
              : level === 'adapter'
                ? '全局'
                : member
                  ? '本群'
                  : '平台'
          "
          :own="changed(item.key)"
          v-model="rules[item.key]"
          @reset="reset(item.key)"
        />
      </div>
      <div class="fields style-inputs">
        <InheritedField
          title="主动消息语气"
          :custom="changed('persona_style')"
          :source="source + ' · ' + (base.persona_style || '跟随人设')"
          @reset="reset('persona_style')"
        >
          <UiTextarea
            id="policy-tone"
            aria-label="主动消息语气"
            v-model="rules.persona_style"
            maxlength="600"
            rows="2"
            placeholder="例如轻松自然，先聊近况，别连续追问"
          />
        </InheritedField>
        <InheritedField
          title="附加表情"
          :custom="changed('emoji')"
          :source="source + ' · ' + (base.emoji || '不额外添加')"
          @reset="reset('emoji')"
        >
          <UiInput
            id="policy-emoji"
            placeholder="可选，最多 12 个字符"
            aria-label="附加表情"
            maxlength="12"
            v-model="rules.emoji"
          />
        </InheritedField>
      </div>
    </section>
    <template v-if="!member">
      <section
        v-if="group || !detail"
        class="stack tight participation"
        id="air"
        tabindex="-1"
      >
        <div class="row between">
          <h3 class="row">
            <MessagesSquare />群聊参与方式<HelpTip
              label="群聊参与方式"
              text="关闭后不主动接话。仅观察时只记录群聊节奏。规则接话会考虑呼唤、兴趣和邀请。读空气还会结合近期讨论和角色自己的发言来判断时机。"
            />
          </h3>
          <ResetButton
            label="群聊参与方式"
            :disabled="!participationChanged"
            @reset="resetParticipation"
          />
        </div>
        <GroupParticipation
          v-model="participation"
          :effects="detail?.effects || {}"
          :modes="modes"
        />
        <div
          class="stack air-options"
          v-if="!['disabled', 'watch'].includes(participation)"
          id="air-settings"
          tabindex="-1"
        >
          <div v-if="participation === 'rules'" class="stack tight">
            <small class="muted">规则触发</small>
            <div
              class="row between"
              v-for="item in ruleTriggers"
              :key="item.key"
            >
              <span>{{ item.title }}</span>
              <div class="row">
                <Toggle :label="item.title" v-model="rules[item.key]" />
                <ResetButton
                  :label="item.title"
                  :disabled="!changed(item.key)"
                  @reset="reset(item.key)"
                />
              </div>
            </div>
          </div>
          <div class="fields">
            <InheritedField
              v-for="field in topicFields"
              :key="field.key"
              :title="field.title"
              :help="field.help"
              :custom="changed(field.key)"
              :source="
                source + ' · ' + (base[field.key]?.join('、') || '未设置')
              "
              @reset="reset(field.key)"
            >
              <Tags
                :label="field.title"
                v-model="rules[field.key]"
                :placeholder="field.placeholder"
              />
            </InheritedField>
          </div>
          <div class="fields">
            <InheritedField
              title="合并等待（秒）"
              :custom="changed('air_delay')"
              :source="source + ' · ' + base.air_delay"
              @reset="reset('air_delay')"
            >
              <UiInput
                type="number"
                aria-label="合并等待（秒）"
                min="3"
                max="8"
                v-model.number="rules.air_delay"
              />
            </InheritedField>
            <InheritedField
              title="每日接话上限"
              help="留空表示不限次数，0 表示暂停接话。模型读空气遵循 Token 预算。"
              :custom="changed('air_daily')"
              :source="source + ' · ' + airDailyLabel(base.air_daily)"
              :effective="
                detail
                  ? '当前生效 ' +
                    airDailyLabel(detail.effective_rules.air_daily)
                  : undefined
              "
              @reset="reset('air_daily')"
            >
              <UiInput
                type="number"
                aria-label="每日接话上限"
                min="0"
                max="100"
                placeholder="不限"
                v-model.number="airDaily"
              />
            </InheritedField>
          </div>
        </div>
      </section>

      <PolicyCapabilities
        :pins="pins"
        v-if="group"
        :form="form"
        :base="base"
        :detail="detail"
        :level="level"
      />

      <section
        class="stack limits-section"
        id="initiative-limits"
        tabindex="-1"
      >
        <h3 class="row">
          <SlidersHorizontal />联系偏好<HelpTip
            label="主动联系规则"
            text="总开关、暂停和上级设置共同生效。会话的时段和次数上限也受上级约束。"
          />
        </h3>
        <div class="limits-grid">
          <InheritedField
            title="自主联系级别"
            help="决定参与讨论的积极程度、交流间隔和未获回应后的降频程度。所有级别遵守联系上限和对象许可。"
            :custom="changed('initiative_level')"
            :source="
              source +
              ' · ' +
              initiativeLevels[
                base.initiative_level as keyof typeof initiativeLevels
              ]
            "
            @reset="reset('initiative_level')"
          >
            <SearchSelect
              v-model="rules.initiative_level"
              label="自主联系级别"
              :options="initiativeLevels"
            />
          </InheritedField>
          <InheritedField
            title="每日联系上限"
            :custom="changed('daily_cap')"
            :source="source + ' · ' + base.daily_cap + ' 次'"
            :effective="
              detail
                ? '当前生效 ' + detail.effective_rules.daily_cap + ' 次'
                : undefined
            "
            help="按对象每天可主动联系的次数。设置为 0 时停止主动联系，各层额度同时生效。群聊接话另行计算。"
            @reset="reset('daily_cap')"
          >
            <RangeField
              :min="0"
              :max="100"
              v-model="rules.daily_cap"
              label="每日联系上限"
              unit="次"
              :steps="[0, 1, 3, 5]"
              required
            />
            <small
              v-if="detail && rules.daily_cap > base.daily_cap"
              class="warm-text"
              >{{
                base.daily_cap === 0
                  ? "上级每日上限为 0，暂不主动联系。"
                  : "上级上限更低，保存后每天最多联系 " +
                    base.daily_cap +
                    " 次。"
              }}</small
            >
          </InheritedField>
        </div>
      </section>
      <div id="quiet" tabindex="-1" class="stack quiet-section">
        <h3 class="row"><Moon />勿扰与联系时段</h3>
        <PolicyHours
          :source="source"
          :rules="rules"
          :parent="detail ? base : undefined"
          :modified="changed"
          @reset="reset"
        />
        <div class="field">
          <div class="row between">
            <label for="policy-zone">联系时区</label
            ><ResetButton
              label="联系时区"
              :disabled="!changed('zone')"
              @reset="reset('zone')"
            />
          </div>
          <UiInput
            id="policy-zone"
            v-model.trim="rules.zone"
            :placeholder="zone"
          />
        </div>
      </div>

      <section class="stack direct-section" id="frequency" tabindex="-1">
        <h3 class="row"><Timer />频率与间隔</h3>
        <div class="fields frequency-caps">
          <InheritedField
            v-for="field in fields"
            :key="field.key"
            :title="field.title"
            :help="field.help"
            :custom="changed(field.key)"
            :effective="
              detail
                ? '当前生效 ' + detail.effective_rules[field.key]
                : undefined
            "
            :source="source + ' · ' + base[field.key]"
            @reset="reset(field.key)"
          >
            <RangeField
              :min="0"
              :max="field.max"
              v-model="rules[field.key]"
              :label="field.title"
            />
          </InheritedField>
          <InheritedField
            v-if="!detail"
            title="账号每日主动联系上限"
            help="默认不限（-1）。需要限制整个账号的主动私聊与群聊总次数时填写数值，0 为关闭。各会话的上限独立生效。"
            :custom="capChanged"
            :source="source + ' · ' + (baseCap === -1 ? '不限' : baseCap)"
            @reset="resetCap"
          >
            <RangeField
              :min="-1"
              :max="10000"
              v-model="form.cap"
              label="账号每日主动联系上限"
            />
          </InheritedField>
        </div>
      </section>
      <section id="topics" class="stack direct-section" tabindex="-1">
        <h3 class="row"><TagsIcon />话题与消息类型</h3>
        <div class="stack tight">
          <RecentDialogue
            :pins="pins"
            :base="base"
            :form="form"
            :contact="!!detail"
            :group="group"
            :parent="
              level === 'global'
                ? '默认值'
                : level === 'adapter'
                  ? '全局'
                  : member
                    ? '本群'
                    : '平台'
            "
          />
          <div class="field" v-for="key in ['topics', 'blocked']" :key="key">
            <div class="row between">
              <b
                >{{ key === "topics" ? "限定话题" : "禁用话题"
                }}<HelpTip
                  v-if="key === 'topics'"
                  label="限定话题范围"
                  text="留空时不限话题。填写后，主动联系需匹配至少一个限定话题。"
              /></b>
              <ResetButton
                :label="key === 'topics' ? '限定话题' : '禁用话题'"
                :disabled="!changed(key)"
                @reset="reset(key)"
              />
            </div>
            <Tags
              :label="key === 'topics' ? '限定话题' : '禁用话题'"
              v-model="rules[key]"
              :placeholder="
                key === 'topics' && group ? '如摄影、书法' : '输入话题后回车'
              "
            />
          </div>
          <div class="field">
            <div class="row between">
              <b
                >允许的联系类型<HelpTip
                  label="联系类型"
                  text="只有同时已开启且在允许范围内的类型才能发送。"
              /></b>
              <ResetButton
                label="允许的联系类型"
                :disabled="!changed('types')"
                @reset="reset('types')"
              />
            </div>
            <div class="chip-group">
              <label v-for="k in types" :key="k" class="chip">
                <UiInput
                  type="checkbox"
                  :value="k"
                  v-model="rules.types"
                  :disabled="!!detail && !base.types.includes(k)"
                />{{ kinds[k] }}
              </label>
            </div>
          </div>
          <details class="settings-fold" id="kind-limits">
            <summary>
              各类消息的每日上限<small
                >已指定 {{ Object.keys(rules.per_kind).length }} 类</small
              ><ChevronDown />
            </summary>
            <div class="fields kind-caps">
              <InheritedField
                v-for="k in types"
                :key="k"
                :title="kinds[k] + '每日上限'"
                :custom="
                  rules.per_kind[k] !== base.per_kind[k] ||
                  !!form.kindPins?.includes(k) ||
                  hasPin(pins, form, 'rules.per_kind.' + k)
                "
                :source="
                  source +
                  ' · ' +
                  (base.per_kind[k] != null
                    ? base.per_kind[k] + ' 次/日'
                    : k === 'group_reply'
                      ? '跟随每日接话上限'
                      : '跟随每日联系上限')
                "
                :restricted="
                  detail &&
                  base.per_kind[k] != null &&
                  rules.per_kind[k] > base.per_kind[k]
                    ? '实际不超过上级的 ' + base.per_kind[k] + ' 次/日。'
                    : undefined
                "
                @reset="resetLimit(k)"
              >
                <UiInput
                  :id="'limit-' + k"
                  :aria-label="kinds[k] + '每日上限'"
                  type="number"
                  max="100"
                  min="0"
                  :placeholder="
                    k === 'group_reply'
                      ? '跟随每日接话上限'
                      : '跟随每日联系上限'
                  "
                  :value="rules.per_kind[k]"
                  @input="setLimit(k, $event)"
                />
              </InheritedField>
            </div>
          </details>
        </div>
      </section>
      <section class="stack direct-section" id="calendar-policy" tabindex="-1">
        <h3 class="row"><CalendarClock />节假日与例外</h3>
        <div class="stack tight">
          <div class="field">
            <div class="row between">
              <b
                >节假日策略<HelpTip
                  label="放假安排"
                  text="大陆假期按中国大陆公布的放假安排计算，普通周末和调休上班日按星期设置。日历尚未覆盖的年份只使用指定日期。" /></b
              ><ResetButton
                label="节假日策略"
                :disabled="!changed('holiday_mode')"
                @reset="reset('holiday_mode')"
              />
            </div>
            <SearchSelect
              v-model="rules.holiday_mode"
              label="节假日策略"
              :options="calendars"
            />
          </div>
          <div class="field" v-for="k in ['holidays', 'exceptions']" :key="k">
            <div class="row between">
              <b
                >{{ k === "holidays" ? "指定日期" : "例外日期"
                }}<HelpTip
                  :label="k === 'holidays' ? '指定日期' : '例外日期'"
                  :text="
                    k === 'holidays'
                      ? '选择跳过或仅在指定日期联系时生效。'
                      : '当天忽略本级的星期、时段和节假日限制，仍遵守上级规则和暂停设置。'
                  "
              /></b>
              <ResetButton
                :label="k === 'holidays' ? '指定日期' : '例外日期'"
                :disabled="!changed(k)"
                @reset="reset(k)"
              />
            </div>
            <DateList
              v-model="rules[k]"
              :label="k === 'holidays' ? '指定日期' : '例外日期'"
            />
          </div>
        </div>
      </section>
      <div class="field" v-if="detail">
        <div class="row between">
          <b
            >联系时段与频率有效至<HelpTip
              label="有效期"
              text="此截止时间适用于单独修改的联系规则。各项权限可独立设置期限。"
          /></b>
          <ResetButton
            label="规则有效期"
            :disabled="!changed('expires_at')"
            @reset="reset('expires_at')"
          />
        </div>
        <DateField v-model="rules.expires_at" label="策略有效期" />
      </div>
    </template>
    <div class="row wrap between rules-head" v-if="custom">
      <span class="fine"
        >{{
          detail ? "本次会话" : level === "global" ? "全局" : "当前平台"
        }}已单独修改联系策略</span
      >
      <ResetButton
        group
        :label="
          level === 'global'
            ? '恢复默认'
            : level === 'adapter'
              ? '跟随全局'
              : '恢复继承'
        "
        @reset="restore"
      />
    </div>
  </div>
</template>
<style scoped>
.policy-editor {
  min-width: 0;
  container-type: inline-size;
  gap: 22px;
}
.warnings:empty {
  display: none;
}
.warnings {
  gap: 6px;
  margin-bottom: -8px;
}
.policy-editor h3 svg {
  width: 18px;
  height: 18px;
  color: var(--brand);
}
.participation,
.limits-section,
.quiet-section {
  border-top: 1px solid var(--line);
  padding-top: 20px;
}
.inGroup .participation {
  border-top: none;
  padding-top: 0;
}
.style-area,
.direct-section {
  border-top: 1px solid var(--line);
  padding-top: 20px;
}
.style-inputs {
  grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
  align-items: start;
  gap: 18px;
}
.style-inputs :deep(textarea) {
  min-height: 68px;
  resize: vertical;
}
.air-options {
  padding: 14px 16px;
  background: var(--subtle);
  border-radius: 16px;
}
.settings-fold > .kind-caps {
  padding-block: 8px 16px;
}
.timing-options {
  display: grid;
  grid-template-columns: 1fr;
  container-type: inline-size;
}
.timing-options > * + * {
  border-top: 1px solid var(--line);
}
@container (min-width:865px) {
  .timing-options {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 28px;
  }
  .timing-options > * + * {
    border: 0;
  }
}
@container (max-width:580px) {
  .style-inputs {
    grid-template-columns: minmax(0, 1fr);
  }
}
.policy-editor :is(section, [id]) {
  scroll-margin-block: 100px 145px;
}

.limits-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: start;
  gap: 16px;
}
.limits-grid {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.16fr);
}
.kind-caps,
.frequency-caps {
  grid-template-columns: repeat(auto-fit, minmax(min(204px, 100%), 1fr));
}
@supports (grid-template-rows: subgrid) {
  .fields > .inherit,
  .limits-grid > .inherit {
    grid-row: span 3;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: subgrid;
    align-items: start;
    align-self: stretch;
  }
}
.rules-head {
  padding: 10px 12px;
  background: var(--subtle);
  border-radius: 14px;
}
.settings-fold {
  background: var(--subtle);
  border-radius: 14px;
  padding: 0 14px;
}
.settings-fold summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  list-style: none;
  gap: 9px;
  cursor: pointer;
  min-height: 46px;
  font-size: 14px;
  font-weight: 550;
}
.settings-fold summary::-webkit-details-marker {
  display: none;
}
.settings-fold summary small {
  margin-left: auto;
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}
.settings-fold summary svg {
  width: 16px;
  height: 16px;
  flex: none;
  color: var(--muted);
}
.settings-fold[open] summary svg {
  transform: rotate(180deg);
}
.settings-fold > .stack {
  padding: 12px 0 18px;
}
@container (max-width:695px) {
  .limits-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
}
@container (max-width:490px) {
  .settings-fold summary {
    font-size: 13px;
    flex-wrap: wrap;
    gap: 4px;
    padding-block: 9px;
  }
  .settings-fold summary small {
    width: 100%;
    order: 1;
  }
  .settings-fold .fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
.policy-editor .row.between {
  gap: 5px;
}
.policy-editor .field b {
  font-size: 14px;
  font-weight: 560;
}
.policy-editor .stack.tight {
  gap: 12px;
}
</style>
