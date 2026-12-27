<script setup lang="ts">
import {
  Heart,
  Coffee,
  Moon,
  CalendarHeart,
  CalendarCheck,
  MessageCircleHeart,
  MessageCircleMore,
  Sparkles,
  Users,
  TextQuote,
  MessagesSquare,
  Eye,
} from "@lucide/vue";
import { hasPin, resetPins } from "../usePolicyScope";
import ContactRule from "./ContactRule.vue";
import DialogRow from "./DialogRow.vue";
import { computed } from "vue";
import { contactDefault, direct, membership } from "../contactPolicy";
import { permissions, kinds } from "../labels";
import type { Row } from "../state";
import DateField from "./DateField.vue";
const props = defineProps<{
  form: Row;
  pins?: string[];
  base: Row;
  detail?: Row;
  quickPrivate?: boolean;
  level: "global" | "adapter" | "contact";
}>();
const rules = computed(() => props.form.rules);
const items = computed(() => {
  if (props.quickPrivate) return ["private"];
  if (props.detail?.kind === "member") return membership;
  if (props.detail?.kind === "group") return ["group_open"];
  if (props.detail?.kind === "private") return ["private"];
  return ["private", "daily", "interest", "promise", "care", "group_open"];
});
const other = computed(() =>
  props.quickPrivate || (props.detail && props.detail.kind !== "private")
    ? []
    : direct.filter((k) => !items.value.includes(k)),
);
const parent = computed(() =>
  props.level === "global"
    ? "默认值"
    : props.level === "adapter"
      ? "全局"
      : props.detail?.kind === "member"
        ? "本群"
        : "平台",
);
const labels = {
  private: {
    icon: MessageCircleHeart,
    description: "允许角色主动开启私聊，关闭后保留下方的联系偏好。",
    tone: "berry",
  },
  daily: {
    icon: Coffee,
    description: "有新的生活经历时，挑合适的时机分享。",
    tone: "peach",
  },
  interest: {
    icon: Heart,
    description: "从一起聊过的兴趣出发，接着聊聊新进展。",
    tone: "lilac",
  },
  reconnect: {
    icon: MessageCircleMore,
    description: "有了合适的契机，再接上之前没聊完的话题。",
    tone: "sky",
  },
  promise: {
    icon: CalendarCheck,
    description: "到了约好的时间，主动提醒或联系对方。",
    tone: "mint",
  },
  ritual: {
    icon: CalendarHeart,
    description: "在设置好的周期里，延续彼此的小约定。",
    tone: "peach",
  },
  care: {
    icon: Moon,
    description: "在合适的时间关心近况，避开勿扰时段。",
    tone: "sky",
  },
  group_open: {
    icon: Users,
    description: "向允许的群聊分享公开近况，与主动私聊分开控制。",
    tone: "lilac",
  },
  observe: {
    icon: Eye,
    description: "参考这位成员在本群的公开发言。",
    tone: "berry",
  },
  group_reply: {
    icon: MessagesSquare,
    description: "群聊开启接话后，可以回应这位成员。",
    tone: "mint",
  },
  air_model: {
    icon: Sparkles,
    description: "读空气时，允许模型参考与这位成员有关的群聊语境。",
    tone: "sky",
  },
} as const;
function info(key: string) {
  return labels[key as keyof typeof labels];
}
const titles: Record<string, string> = {
  private: props.detail ? "允许主动联系" : "私聊总开关",
  daily: "日常分享",
  interest: "兴趣延续",
  group_open: "群聊主动消息",
  observe: "群消息观察",
  group_reply: "主动接话",
  air_model: "群聊语境交给模型",
};
const notes: Record<string, string> = {
  private: "控制此范围的主动私聊。遵循主动消息开关、频率和勿扰设置。",
  group_open: "优先延续近期群聊话题，合适时也可以分享公开活动。",
  observe:
    "开启群聊主动接话或读空气时，未单独设置的观察权限自动跟随参与方式。可按群单独关闭。",
  group_reply:
    "独立控制是否主动参与群聊。模型读空气模式默认启用，规则模式可单独开启。",
  air_model:
    "模型读空气模式默认跟随开启，相关成员的明确关闭和上级限制始终生效。规则模式可以单独设置模型是否参考当前窗口。",
};
const ownLabel: Record<string, string> = {
  member: "当前成员",
  private: "本次私聊",
  group: "本群",
};
function local(k: string) {
  if (props.detail) return props.form.permissions[k]?.effect || "inherit";
  const v = rules.value.contacts[k];
  return v === props.base.contacts[k] &&
    !hasPin(props.pins, props.form, "rules.contacts." + k)
    ? "inherit"
    : v
      ? "allow"
      : "deny";
}
function inherited(k: string): boolean {
  if (props.detail?.kind === "member")
    return !!props.detail.parent_effects?.[k]?.allowed;
  return (
    props.base.contacts[k] ??
    contactDefault(
      rules.value,
      k,
      k === "observe" ? enabled("group_reply") : undefined,
    )
  );
}
function locked(k: string) {
  const e = props.detail?.effects[k];
  return e?.hard && e.source !== ownLabel[props.detail!.kind] ? e.source : "";
}
function enabled(k: string): boolean {
  if (locked(k)) return false;
  return local(k) === "inherit" ? inherited(k) : local(k) === "allow";
}
function change(k: string, setting: string) {
  if (setting === "allow" && locked(k)) return;
  if (props.detail) {
    const entries = props.form.permissions;
    if (setting === "inherit" && !props.detail.permissions[k])
      delete entries[k];
    else
      entries[k] = {
        effect: setting,
        expires_at:
          setting === "inherit" ? null : (entries[k]?.expires_at ?? null),
      };
  } else {
    const values = rules.value.contacts;
    if (setting === "inherit")
      resetPins(props.pins, props.form, "rules.contacts." + k);
    if (setting === "inherit" && !(k in props.base.contacts)) delete values[k];
    else
      values[k] =
        setting === "inherit" ? props.base.contacts[k] : setting === "allow";
  }
}
function status(k: string) {
  if (locked(k)) return locked(k) + "已限制";
  if (!enabled(k)) return "";
  if (k in kinds && !rules.value.types.includes(k)) return "联系类型已限制";
  if (props.detail?.kind === "member")
    return inherited(k) ? "" : "本群尚未开启";
  if (
    k === "group_open" &&
    !rules.value.topics.length &&
    !props.detail?.profile?.interest?.length
  )
    return "可设置群聊兴趣或限定话题";
  if (k === "observe" && rules.value.air === "off" && !enabled("group_reply"))
    return "暂未启用群聊参与";
  if (["air_model", "group_reply"].includes(k) && !enabled("observe"))
    return "群消息观察未开启";
  if (k === "group_reply" && rules.value.air === "watch") return "当前仅观察";
  if (
    k === "group_reply" &&
    !["off", "watch"].includes(rules.value.air) &&
    !enabled("air_model")
  )
    return "读空气模型未启用";
  return "";
}
function help(k: string) {
  if (locked(k)) return "需先解除上级限制。";
  return notes[k];
}
</script>
<template>
  <section class="capabilities">
    <template
      v-for="(section, index) in other.length ? [items, other] : [items]"
      :key="section[0]"
    >
      <div class="group">
        <div v-if="index === 1" class="more-types">
          <TextQuote />{{ detail ? "联系类型" : "重拾话题与定期仪式"
          }}<span>{{ other.filter(enabled).length }} 项开启</span>
        </div>
        <ContactRule
          v-for="k in section"
          :key="k"
          :id="'permission-' + k"
          class="capability"
          tabindex="-1"
          :icon="info(k).icon"
          :tone="info(k).tone"
          :title="titles[k] || permissions[k]"
          :description="
            quickPrivate
              ? '允许角色按联系策略给这位好友发消息。'
              : info(k).description
          "
          :help="help(k)"
          :hint="status(k)"
          :parent="parent"
          :model-value="enabled(k)"
          :own="local(k) !== 'inherit'"
          :blocked="!!locked(k)"
          @reset="change(k, 'inherit')"
          @update:model-value="change(k, $event ? 'allow' : 'deny')"
        >
          <DialogRow
            v-if="detail && local(k) !== 'inherit'"
            compact
            class="expires"
            title="有效期"
            :summary="form.permissions[k].expires_at ? '已设置' : '长期'"
            :record="form.permissions[k]"
          >
            <DateField
              v-model="form.permissions[k].expires_at"
              label="单项设置截止时间"
            />
          </DialogRow>
        </ContactRule>
      </div>
    </template>
  </section>
</template>
<style scoped>
.capabilities {
  container-type: inline-size;
  min-width: 0;
}
.capability + .capability,
.group + .group {
  border-top: 1px solid var(--line);
}
.group .capability {
  scroll-margin-top: calc(var(--mast-height, 74px) + 24px);
}
.more-types {
  display: flex;
  align-items: center;
  gap: 9px;
  list-style: none;
  min-height: 46px;
  padding-top: 10px;
  font-size: 14px;
  font-weight: 600;
}

.more-types svg {
  width: 17px;
  height: 17px;
  color: var(--brand);
}
.more-types span {
  margin-left: auto;
  color: var(--muted);
  font-size: 13px;
  font-weight: 450;
}
@container (min-width:865px) {
  .group {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 28px;
    align-items: stretch;
  }
  .more-types {
    grid-column: 1/-1;
  }
  .group:first-child > :nth-child(2) {
    border: 0;
  }
  .group :deep(.contact-rule) {
    grid-template-columns: 38px minmax(0, 1fr) auto auto;
    column-gap: 9px;
  }
  .group :deep(.rule-icon) {
    width: 38px;
    height: 38px;
  }
}
</style>
