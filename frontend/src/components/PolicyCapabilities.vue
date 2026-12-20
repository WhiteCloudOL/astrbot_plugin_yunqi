<script setup lang="ts">
import DialogRow from "./DialogRow.vue";
import { computed } from "vue";
import { contactDefault, direct, groups, membership } from "../contactPolicy";
import { permissions, kinds } from "../labels";
import type { Row } from "../state";
import DateField from "./DateField.vue";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import Toggle from "./Toggle.vue";
const props = defineProps<{
  form: Row;
  base: Row;
  detail?: Row;
  level: "global" | "world" | "contact";
}>();
const rules = computed(() => props.form.rules);
const scopes = computed(() => {
  if (props.detail?.kind === "member")
    return [{ title: "本群内的参与方式", keys: membership }];
  const sections = [];
  if (props.detail?.kind !== "group")
    sections.push({ title: "私聊", keys: direct });
  if (props.detail?.kind !== "private")
    sections.push({
      title: "群聊主动消息",
      keys: groups.filter((k) => k === "group_open"),
    });
  return sections;
});
const titles: Record<string, string> = {
  private: "主动私聊",
  group_open: "主动开启群聊话题",
  observe: "群消息观察",
  group_reply: "主动接话",
  air_model: "群聊语境交给模型",
};
const notes: Record<string, string> = {
  private: "控制此范围的主动私聊。角色主动消息开关、暂停与本人授权仍然生效。",
  group_open: "在合适时机主动开启或延续群聊话题，可以分享公开活动。",
  observe:
    "开启群聊主动接话或读空气时，未单独设置的观察权限自动跟随参与方式。可按群单独关闭。",
  group_reply:
    "独立控制是否主动参与群聊。模型读空气模式默认启用；规则模式可单独开启。",
  air_model:
    "模型读空气模式默认跟随开启；相关成员的明确关闭和上级限制始终生效。规则模式可以单独授权模型使用当前窗口原文。",
};
const consent: Record<string, string> = {
  interest: "兴趣",
  daily: "日常",
  care: "关心",
  reconnect: "重拾",
  ritual: "仪式",
};
const choices = [
  { value: "inherit", text: "继承" },
  { value: "allow", text: "开启" },
  { value: "deny", text: "关闭" },
];
const ownLabel: Record<string, string> = {
  member: "当前成员",
  private: "本次私聊",
  group: "本群",
};
function local(k: string) {
  if (props.detail) return props.form.permissions[k]?.effect || "inherit";
  const v = rules.value.contacts[k];
  return v === props.base.contacts[k] ? "inherit" : v ? "allow" : "deny";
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
    if (setting === "inherit" && !(k in props.base.contacts)) delete values[k];
    else
      values[k] =
        setting === "inherit" ? props.base.contacts[k] : setting === "allow";
  }
}
function status(k: string) {
  if (locked(k)) return locked(k);
  if (!enabled(k)) return "";
  if (k in kinds && !rules.value.types.includes(k)) return "联系类型已限制";
  if (
    props.detail?.kind === "private" &&
    consent[k] &&
    props.detail.grants[k]?.effect !== "allow"
  )
    return "待本人授权";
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
    return "尚未授权群消息观察";
  if (k === "group_reply" && rules.value.air === "watch") return "当前仅观察";
  if (
    k === "group_reply" &&
    !["off", "watch"].includes(rules.value.air) &&
    !enabled("air_model")
  )
    return "读空气尚未获模型权限";
  return "";
}
function help(k: string) {
  if (locked(k))
    return locked(k) === "本人拒绝"
      ? "由本人在原会话恢复授权。"
      : "需先解除上级限制。";
  if (props.detail?.kind === "private" && consent[k])
    return "由本人在私聊中发送 /云栖 允许 " + consent[k] + "。";
  return notes[k];
}
</script>
<template>
  <section class="capabilities" v-for="part in scopes" :key="part.title">
    <h3>{{ part.title }}</h3>
    <div
      class="capability"
      v-for="k in part.keys"
      :key="k"
      :id="'permission-' + k"
      tabindex="-1"
    >
      <div class="name">
        <b
          >{{ titles[k] || permissions[k]
          }}<HelpTip v-if="help(k)" :label="permissions[k]" :text="help(k)"
        /></b>
        <small v-if="status(k)" class="warm-text">{{ status(k) }}</small>
        <small v-else-if="level !== 'global' && local(k) === 'inherit'">
          {{
            level === "world"
              ? ["observe", "group_reply", "air_model"].includes(k) &&
                base.contacts[k] === undefined
                ? "参与方式"
                : "全局"
              : detail?.kind === "member"
                ? "本群"
                : ["observe", "group_reply", "air_model"].includes(k) &&
                    base.contacts[k] === undefined
                  ? "参与方式"
                  : "角色"
          }}
          · {{ inherited(k) ? "已开启" : "已关闭" }}
        </small>
      </div>
      <div class="row options">
        <Toggle
          v-if="level === 'global'"
          :model-value="enabled(k)"
          :label="titles[k] || permissions[k]"
          @update:model-value="change(k, $event ? 'allow' : 'deny')"
        />
        <div
          v-else
          class="segmented"
          role="group"
          :aria-label="titles[k] || permissions[k]"
        >
          <button
            v-for="option in choices"
            :key="option.value"
            type="button"
            :class="{ active: local(k) === option.value }"
            :aria-pressed="local(k) === option.value"
            :disabled="option.value === 'allow' && !!locked(k)"
            @click="change(k, option.value)"
          >
            {{ option.text }}
          </button>
        </div>
        <ResetButton
          :label="titles[k] || permissions[k]"
          :disabled="local(k) === 'inherit'"
          @reset="change(k, 'inherit')"
        />
      </div>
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
    </div>
  </section>
</template>
<style scoped>
.capabilities {
  container-type: inline-size;
  display: grid;
  gap: 0;
}
.capabilities h3 {
  margin: 0 0 4px;
}
.capability {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 5px 12px;
  padding: 11px 0;
  border-bottom: 1px solid var(--line);
}
.capability:last-child {
  border: 0;
}
.name {
  display: grid;
  gap: 3px;
  font-size: 14px;
}
.name b {
  font-weight: 560;
}
.options {
  gap: 4px;
}
.options .segmented {
  margin: 0;
  display: flex;
  min-width: 0;
}
.options .segmented button {
  font-size: 13px;
  min-width: 52px;
  padding: 7px 10px;
}
.expires {
  grid-column: 1/-1;
  font-size: 13px;
  color: var(--muted);
}
@container (max-width:366px) {
  .capability:has(.segmented) {
    grid-template-columns: minmax(0, 1fr);
  }
  .options .segmented {
    flex: 1;
  }
  .options .segmented button {
    flex: 1;
  }
}
</style>
