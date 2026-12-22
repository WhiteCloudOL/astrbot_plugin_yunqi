<script setup lang="ts">
import DialogRow from "./DialogRow.vue";
import { computed } from "vue";
import { capabilities, contactDefault, same } from "../contactPolicy";
import { kinds } from "../labels";
import { clone, state, zone, type Row } from "../state";
import DateField from "./DateField.vue";
import DateList from "./DateList.vue";
import HelpTip from "./HelpTip.vue";
import InheritedField from "./InheritedField.vue";
import PolicyCapabilities from "./PolicyCapabilities.vue";
import PolicyHours from "./PolicyHours.vue";
import ResetButton from "./ResetButton.vue";
import SearchSelect from "./SearchSelect.vue";
import Tags from "./Tags.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{
  form: Row;
  base: Row;
  baseCap?: number;
  detail?: Row;
  level: "global" | "world" | "contact";
}>();
const rules = computed(() => props.form.rules);
const member = computed(() => props.detail?.kind === "member");
const group = computed(() => props.detail?.kind === "group");
const source = computed(() =>
  props.level === "global"
    ? "初始值"
    : props.level === "world"
      ? "全局设置"
      : member.value
        ? "本群设置"
        : "角色设置",
);
const canContact = computed(() => capabilities(props.detail?.kind));
const types = computed(() =>
  Object.keys(kinds).filter(
    (k) => !props.detail || group.value === k.startsWith("group"),
  ),
);
const changed = (key: string) =>
  !!props.form.pinned?.includes(key) ||
  !same(rules.value[key], props.base[key]);
const custom = computed(
  () =>
    Object.keys(rules.value).some(changed) ||
    (props.detail
      ? canContact.value.some(
          (k) =>
            props.form.permissions[k] &&
            props.form.permissions[k].effect !== "inherit",
        )
      : props.form.cap !== props.baseCap),
);
function reset(key: string) {
  if (props.form.pinned)
    props.form.pinned = props.form.pinned.filter((k: string) => k !== key);
  rules.value[key] = clone(props.base[key]);
}
function restore() {
  props.form.rules = clone(props.base);
  if (!props.detail) {
    props.form.cap = props.baseCap;
    return;
  }
  props.form.pinned = [];
  for (const key of canContact.value) {
    if (props.detail.permissions[key])
      props.form.permissions[key] = { effect: "inherit", expires_at: null };
    else delete props.form.permissions[key];
  }
}
defineExpose({ restore, custom });
const fields = [
  { key: "daily_cap", title: "每日联系上限", max: 100 },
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
  if (effect?.hard && effect.source !== "本群") return false;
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
        mode !== "disabled" && (key === "observe" || mode !== "watch");
      if (props.detail) {
        props.form.permissions[key] = {
          effect: allowed ? "allow" : "deny",
          expires_at: null,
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
        : rules.value.contacts[key] !== props.base.contacts[key],
    ),
);
function resetParticipation() {
  reset("air");
  for (const key of participationKeys) {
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
    help: "自动识别人设名称；在此添加群友常用的呼唤称呼。",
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
  { key: "use_timing", title: "由模型判断时机" },
  { key: "voice", title: "允许主动消息使用语音" },
];
function resetLimit(key: string) {
  const value = props.base.per_kind[key];
  if (value === undefined) delete rules.value.per_kind[key];
  else rules.value.per_kind[key] = value;
  if (same(props.base.per_kind, rules.value.per_kind)) reset("per_kind");
}
function setLimit(key: string, ev: Event) {
  const value = (ev.target as HTMLInputElement).value;
  if (value === "") delete rules.value.per_kind[key];
  else rules.value.per_kind[key] = Number(value);
}
</script>
<template>
  <div class="stack policy-editor">
    <div class="section-head">
      <h3>
        主动联系<HelpTip
          label="主动联系规则"
          text="总开关、暂停和上级设置共同生效。用户与群聊可以单独选择是否开启，各层的联系时段和次数上限同时适用。"
        />
      </h3>
      <ResetButton
        group
        :label="
          level === 'global'
            ? '恢复默认'
            : level === 'world'
              ? '跟随全局'
              : '恢复继承'
        "
        :title="'恢复联系策略 · ' + source"
        :disabled="!custom"
        @reset="restore"
      />
    </div>
    <div v-if="detail" class="row wrap">
      <span class="badge warm" v-if="state.host.guard">全局已禁止外发</span>
      <span class="badge warm" v-else-if="!detail.delivery"
        >角色主动消息已关闭</span
      >
      <span class="badge warm" v-if="detail.paused_until > state.clock"
        >联系已暂停</span
      >
      <span
        class="badge warm"
        v-if="rules.expires_at && rules.expires_at <= state.clock"
        >单独设置已到期</span
      >
    </div>
    <PolicyCapabilities
      :form="form"
      :base="base"
      :detail="detail"
      :level="level"
    />
    <template v-if="!member">
      <InheritedField
        title="自主联系级别"
        help="决定新话题的筛选要求、交流间隔和未获回应后的降频程度。所有级别遵守联系上限和对象许可。"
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
      <section
        v-if="group || !detail"
        class="stack tight softbox"
        id="air"
        tabindex="-1"
      >
        <div class="row between">
          <h3>
            群聊参与方式<HelpTip
              label="群聊参与方式"
              text="关闭时不主动接话；仅观察时收集群聊节奏；规则接话依据呼唤、兴趣、邀请及自然延续；读空气结合近期群聊历史、群友发言和角色自身消息判断是否参与。"
            />
          </h3>
          <ResetButton
            label="群聊参与方式"
            :disabled="!participationChanged"
            @reset="resetParticipation"
          />
        </div>
        <SearchSelect
          v-model="participation"
          label="群聊参与方式"
          :options="modes"
        />
        <div v-if="participation === 'rules'" class="stack tight">
          <small class="muted">规则触发</small>
          <div class="row between" v-for="item in ruleTriggers" :key="item.key">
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
        <div
          v-if="!['disabled', 'watch'].includes(participation)"
          class="fields"
        >
          <InheritedField
            v-for="field in topicFields"
            :key="field.key"
            :title="field.title"
            :help="field.help"
            :custom="changed(field.key)"
            :source="source + ' · ' + (base[field.key]?.join('、') || '未设置')"
            @reset="reset(field.key)"
          >
            <Tags v-model="rules[field.key]" :placeholder="field.placeholder" />
          </InheritedField>
        </div>
        <div
          v-if="!['disabled', 'watch'].includes(participation)"
          class="fields"
        >
          <InheritedField
            title="合并等待（秒）"
            :custom="changed('air_delay')"
            :source="source + ' · ' + base.air_delay"
            @reset="reset('air_delay')"
          >
            <input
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
                ? '当前生效 ' + airDailyLabel(detail.effective_rules.air_daily)
                : undefined
            "
            @reset="reset('air_daily')"
          >
            <input
              type="number"
              aria-label="每日接话上限"
              min="0"
              max="100"
              placeholder="不限"
              v-model.number="airDaily"
            />
          </InheritedField>
        </div>
      </section>
      <div id="quiet" tabindex="-1" class="stack tight">
        <h3>勿扰与联系时段</h3>
        <PolicyHours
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
          <input
            id="policy-zone"
            v-model.trim="rules.zone"
            :placeholder="zone"
          />
        </div>
      </div>
      <DialogRow
        id="frequency"
        :auto-open="state.args.focus === 'frequency'"
        title="频率与间隔"
        :record="form"
        :summary="
          '每天 ' + rules.daily_cap + ' 次 · 间隔 ' + rules.interval + ' 分钟'
        "
      >
        <div class="fields">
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
            <input
              type="number"
              min="0"
              :max="field.max"
              v-model.number="rules[field.key]"
              :aria-label="field.title"
            />
          </InheritedField>
          <InheritedField
            v-if="!detail"
            title="账号每日主动联系上限"
            help="默认不限（-1）。需要限制整个账号的主动私聊与群聊总次数时填写数值，0 为关闭。各会话的上限独立生效。"
            :custom="form.cap !== baseCap"
            :source="source + ' · ' + (baseCap === -1 ? '不限' : baseCap)"
            @reset="form.cap = baseCap"
          >
            <input
              type="number"
              min="-1"
              max="10000"
              v-model.number="form.cap"
              aria-label="账号每日主动联系上限"
            />
          </InheritedField>
        </div>
      </DialogRow>
      <DialogRow
        id="topics"
        :auto-open="state.args.focus === 'topics'"
        title="话题与消息类型"
        :record="form"
        :summary="
          rules.topics.length
            ? rules.topics.length + ' 个话题'
            : group
              ? '未设开场话题'
              : '不限话题'
        "
      >
        <div class="stack tight">
          <div class="row between">
            <strong
              >参考近期会话<HelpTip
                text="主动联系时优先从同一会话查找自然可延续的话题。资料仅在本次生成使用，群聊须具备对应权限。"
            /></strong>
            <div class="row">
              <Toggle
                v-model="rules.use_recent_dialogue"
                label="参考近期会话"
              />
              <ResetButton
                label="参考近期会话"
                :disabled="!changed('use_recent_dialogue')"
                @reset="reset('use_recent_dialogue')"
              />
            </div>
          </div>
          <InheritedField
            v-if="rules.use_recent_dialogue"
            title="最多参考消息"
            :custom="changed('recent_dialogue_limit')"
            :source="source + ' · ' + base.recent_dialogue_limit"
            @reset="reset('recent_dialogue_limit')"
          >
            <input
              type="number"
              min="2"
              max="12"
              v-model.number="rules.recent_dialogue_limit"
              aria-label="最多参考消息"
            />
          </InheritedField>
          <div class="field" v-for="key in ['topics', 'blocked']" :key="key">
            <div class="row between">
              <b
                >{{ key === "topics" ? "限定话题" : "禁用话题"
                }}<HelpTip
                  v-if="key === 'topics'"
                  label="限定话题范围"
                  text="群聊主动开场需匹配至少一个限定话题。私聊留空时不限定话题。"
              /></b>
              <ResetButton
                :label="key === 'topics' ? '限定话题' : '禁用话题'"
                :disabled="!changed(key)"
                @reset="reset(key)"
              />
            </div>
            <Tags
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
                <input
                  type="checkbox"
                  :value="k"
                  v-model="rules.types"
                  :disabled="!!detail && !base.types.includes(k)"
                />{{ kinds[k] }}
              </label>
            </div>
          </div>
          <div class="fields">
            <div class="field" v-for="k in types" :key="k">
              <div class="row between">
                <label :for="'limit-' + k">{{ kinds[k] }}每日上限</label>
                <ResetButton
                  :label="kinds[k] + '每日上限'"
                  :disabled="rules.per_kind[k] === base.per_kind[k]"
                  @reset="resetLimit(k)"
                />
              </div>
              <input
                :id="'limit-' + k"
                type="number"
                min="0"
                :placeholder="
                  k === 'group_reply' ? '跟随每日接话上限' : '跟随每日联系上限'
                "
                :value="rules.per_kind[k]"
                @input="setLimit(k, $event)"
              />
            </div>
          </div>
        </div>
      </DialogRow>
      <DialogRow
        title="节假日与例外"
        :record="form"
        :summary="calendars[rules.holiday_mode]"
      >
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
      </DialogRow>
      <DialogRow
        :auto-open="state.args.focus === 'voice-policy'"
        title="口吻、时机与语音"
        :record="form"
        :summary="rules.voice ? '可用语音' : '仅文字'"
      >
        <div class="stack tight">
          <div class="field">
            <div class="row between">
              <label for="policy-tone">主动消息语气</label
              ><ResetButton
                label="主动消息语气"
                :disabled="!changed('persona_style')"
                @reset="reset('persona_style')"
              />
            </div>
            <textarea
              id="policy-tone"
              v-model="rules.persona_style"
              maxlength="600"
            />
          </div>
          <div class="field">
            <div class="row between">
              <label for="policy-emoji">附加表情</label
              ><ResetButton
                label="附加表情"
                :disabled="!changed('emoji')"
                @reset="reset('emoji')"
              />
            </div>
            <input id="policy-emoji" maxlength="12" v-model="rules.emoji" />
          </div>
          <div
            class="row between"
            v-for="item in toggles"
            :key="item.key"
            :id="item.key === 'voice' ? 'voice-policy' : undefined"
            tabindex="-1"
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
      </DialogRow>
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
  </div>
</template>
<style scoped>
.policy-editor {
  min-width: 0;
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
