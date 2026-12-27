<script setup lang="ts">
import { computed, reactive } from "vue";
import {
  CalendarCheck,
  CalendarHeart,
  Clock3,
  Coffee,
  Heart,
  MessageCircleHeart,
  MessageCircleMore,
  MessagesSquare,
  Moon,
  MoonStar,
  Send,
  Users,
} from "@lucide/vue";
import { contactDefault, same } from "../contactPolicy";
import { kinds } from "../labels";
import type { Row } from "../state";
import DayBand from "../ui/DayBand.vue";
import RangeField from "../ui/RangeField.vue";
import GroupParticipation from "./GroupParticipation.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{ defaults: Row }>();
const rules = computed(() => props.defaults.rules);
const channels = [
  {
    key: "private",
    title: "主动私聊",
    icon: MessageCircleHeart,
    hint: "按下方偏好联系好友",
  },
  {
    key: "group_open",
    title: "群聊主动消息",
    icon: Users,
    hint: "在群里发起新话题",
  },
];
const occasions = [
  { key: "daily", title: "日常分享", icon: Coffee },
  { key: "interest", title: "兴趣延续", icon: Heart },
  { key: "promise", title: kinds.promise, icon: CalendarCheck },
  { key: "care", title: kinds.care, icon: Moon },
  { key: "ritual", title: kinds.ritual, icon: CalendarHeart },
  { key: "reconnect", title: kinds.reconnect, icon: MessageCircleMore },
];
const controls = [
  {
    key: "daily_cap",
    title: "每日联系上限",
    unit: "次",
    max: 100,
    steps: [0, 1, 2, 3, 4, 5],
  },
  {
    key: "interval",
    title: "最短联系间隔",
    unit: "分钟",
    max: 43200,
    steps: [0, 60, 240, 480],
  },
];
const times = [
  { key: "quiet_start", title: "开始勿扰" },
  { key: "quiet_end", title: "结束勿扰" },
];
const invalidTime = reactive<Record<string, boolean>>({});
const issue = computed(() => {
  for (const { key, title, max } of controls) {
    const n = rules.value[key];
    if (!Number.isInteger(n) || n < 0 || n > max)
      return "请将" + title + "设为 0 到 " + max + " 之间的整数。";
  }
  for (const { key, title } of times)
    if (invalidTime[key] || !/^([01]\d|2[0-3]):[0-5]\d$/.test(rules.value[key]))
      return "请检查“" + title + "”的时间。";
  return "";
});
defineExpose({ issue });

function on(key: string): boolean {
  return rules.value.contacts[key] ?? contactDefault(rules.value, key);
}
// Keep sparse defaults sparse if a choice is undone before closing the sheet.
const originalContacts = { ...rules.value.contacts };
const originalPreset = props.defaults.preset;
const originalAir = rules.value.air;
const managed = () => [
  props.defaults.proactive_delivery,
  rules.value.air,
  ...channels.map((item) => on(item.key)),
  ...["observe", "group_reply", "air_model"].map(on),
  ...[...controls, ...times].map((item) => rules.value[item.key]),
];
const initial = managed();
function updatePreset() {
  props.defaults.preset = same(initial, managed()) ? originalPreset : "custom";
}
function setContact(key: string, next: boolean) {
  if (on(key) === next) return;
  if (!(key in originalContacts) && next === contactDefault(rules.value, key))
    delete rules.value.contacts[key];
  else rules.value.contacts[key] = next;
  if (key === "private" || key === "group_open") updatePreset();
}
function change(target: Row, key: string, value: unknown) {
  if (target[key] === value) return;
  target[key] = value;
  updatePreset();
}
const participation = computed({
  get(): string {
    if (!on("observe")) return "disabled";
    if (!on("group_reply") || rules.value.air === "watch") return "watch";
    if (rules.value.air === "off") return "rules";
    return on("air_model") ? rules.value.air : "watch";
  },
  set(mode: string) {
    if (mode === participation.value) return;
    const model = ["quiet", "natural", "active"].includes(mode);
    if (mode === initialMode) {
      rules.value.air = originalAir;
      for (const key of ["observe", "group_reply", "air_model"]) {
        if (key in originalContacts)
          rules.value.contacts[key] = originalContacts[key];
        else delete rules.value.contacts[key];
      }
    } else {
      rules.value.air = model || mode === "watch" ? mode : "off";
      Object.assign(rules.value.contacts, {
        observe: mode !== "disabled",
        group_reply: model || mode === "rules",
        air_model: model,
      });
    }
    updatePreset();
  },
});
const initialMode = participation.value;
const restricted = computed(() => {
  const r = rules.value;
  return [
    ...occasions,
    channels[1],
    { key: "group_reply", title: kinds.group_reply },
  ]
    .filter(
      ({ key }) =>
        on(key) &&
        (!r.types.includes(key) ||
          r.per_kind[key] === 0 ||
          (key === "group_reply" && r.air_daily === 0)),
    )
    .map(({ title }) => title);
});
const pause = computed(() => {
  if (props.defaults.account_cap === 0) return "账号每日上限为 0";
  if (rules.value.daily_cap === 0) return "每日联系上限为 0";
  return "";
});
</script>
<template>
  <div class="guide-contact">
    <div class="master-line" :class="{ enabled: defaults.proactive_delivery }">
      <span class="stamp"><Send /></span>
      <div>
        <strong>主动消息</strong>
        <p>
          {{
            defaults.proactive_delivery
              ? "只在已启用的平台联系。平台和会话单独设置的选项会保留。"
              : "当前已关闭。可以先选好偏好，之后再开启。"
          }}
        </p>
      </div>
      <Toggle
        label="主动消息总开关"
        :model-value="defaults.proactive_delivery"
        @update:model-value="change(defaults, 'proactive_delivery', $event)"
      />
    </div>

    <section>
      <div class="channels">
        <div v-for="item in channels" :key="item.key" class="channel">
          <component :is="item.icon" aria-hidden="true" />
          <div>
            <strong>{{ item.title }}</strong>
            <p>{{ item.hint }}</p>
          </div>
          <Toggle
            :label="item.title"
            :model-value="on(item.key)"
            @update:model-value="setContact(item.key, $event)"
          />
        </div>
      </div>
      <div class="subheading">
        <strong>私聊时机</strong
        ><small v-if="!on('private')">开启主动私聊后生效</small>
      </div>
      <div class="occasions">
        <div v-for="item in occasions" :key="item.key" class="occasion">
          <component :is="item.icon" aria-hidden="true" />
          <span>{{ item.title }}</span>
          <Toggle
            :label="item.title"
            :model-value="on(item.key)"
            @update:model-value="setContact(item.key, $event)"
          />
        </div>
      </div>
      <p v-if="restricted.length" class="warm-text">
        {{ restricted.join("、") }}仍受单独设置的类型或次数限制。
      </p>
    </section>

    <section>
      <h3><Clock3 />联系频率</h3>
      <p :class="{ 'warm-text': pause }">
        {{
          pause
            ? pause + "，暂不主动私聊或在群里开话题。"
            : "每位好友和每个群分别计算。"
        }}群聊接话另计。
      </p>
      <div class="limits">
        <div v-for="item in controls" :key="item.key">
          <strong>{{ item.title }}</strong>
          <RangeField
            required
            :label="item.title"
            :min="0"
            :max="item.max"
            :steps="item.steps"
            :unit="item.unit"
            :model-value="rules[item.key]"
            @update:model-value="change(rules, item.key, $event)"
          />
        </div>
      </div>
    </section>

    <section>
      <h3><MoonStar />勿扰时段</h3>
      <p>拖动两端调整时间。起止时间相同时，不限制时段。</p>
      <DayBand
        :labels="['开始勿扰', '结束勿扰']"
        :start="rules.quiet_start"
        :end="rules.quiet_end"
        @update:start="change(rules, 'quiet_start', $event)"
        @update:end="change(rules, 'quiet_end', $event)"
      />
      <div class="hours">
        <label v-for="item in times" :key="item.key" class="field"
          >{{ item.title }}
          <UiDate
            type="time"
            :aria-label="item.title"
            :model-value="rules[item.key]"
            @invalid="invalidTime[item.key] = $event"
            @update:model-value="change(rules, item.key, $event)"
          />
        </label>
      </div>
    </section>

    <section>
      <h3><MessagesSquare />群聊参与方式</h3>
      <p>这里决定何时接上大家的话，与在群里主动开话题分开设置。</p>
      <GroupParticipation
        v-model="participation"
        :effects="{}"
        :modes="{ disabled: '关闭', watch: '仅观察', rules: '规则接话' }"
      />
    </section>
  </div>
</template>
<style scoped>
.guide-contact {
  container: guide-contact / inline-size;
  display: grid;
  gap: 17px;
  min-width: 0;
  font-variant-numeric: tabular-nums;
}
.guide-contact section {
  min-width: 0;
  display: grid;
  gap: 12px;
}
.guide-contact section + section {
  padding-top: 18px;
  border-top: 1px solid var(--line);
}
.guide-contact h3,
.subheading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
}
.guide-contact h3 {
  font-size: 16px;
}
.guide-contact p,
.subheading small {
  color: var(--muted);
  font-size: 13px;
  line-height: 1.55;
  margin: 0;
}
.guide-contact h3 + p {
  margin-top: -7px;
}
.guide-contact p.warm-text {
  color: var(--orange);
}
.master-line,
.channel,
.occasion {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
}
.master-line {
  border-radius: 17px;
  padding: 15px;
  background: var(--subtle);
}
.master-line.enabled {
  background: var(--selected);
}
.master-line p,
.channel p {
  margin-top: 2px;
}
.master-line strong {
  font-size: 16px;
}
.stamp {
  width: 39px;
  height: 39px;
  border-radius: 14px;
  display: grid;
  place-items: center;
  background: var(--surface);
  color: var(--brand);
}
.channels,
.hours,
.limits,
.occasions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.channel {
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 13px;
}
.channel > svg,
.guide-contact h3 svg {
  color: var(--brand);
}
.channel:nth-child(2) > svg,
.guide-contact h3 .lucide-moon-star {
  color: var(--lilac);
}
.subheading {
  margin-top: 4px;
}
.occasions {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 19px;
}
.occasion {
  gap: 7px;
  min-height: 34px;
}
.occasion > svg {
  color: var(--brand);
  width: 17px;
  height: 17px;
}
.occasion:nth-child(3n + 1) > svg {
  color: var(--sky);
}
.occasion:nth-child(3n) > svg {
  color: var(--ok);
}
.limits {
  gap: 22px;
}
.limits > div {
  display: grid;
  gap: 8px;
  align-content: start;
}
.hours .field {
  min-width: 0;
  display: grid;
  align-content: start;
  gap: 6px;
}
@container guide-contact (max-width: 572px) {
  .channels,
  .limits {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
  .limits {
    gap: 18px;
  }
  .occasions {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px 16px;
  }
  .master-line,
  .channel {
    padding: 12px;
  }
  .occasion {
    min-height: 40px;
  }
  .hours {
    gap: 8px;
  }
}
@container guide-contact (max-width: 326px) {
  .stamp,
  .occasion > svg {
    display: none;
  }
  .occasion,
  .master-line {
    grid-template-columns: minmax(0, 1fr) auto;
  }
}
@container guide-contact (max-width: 270px) {
  .hours,
  .occasions {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
