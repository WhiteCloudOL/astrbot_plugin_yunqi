import {
  MessageSquareShare,
  MessageCircle,
  Inbox,
  AudioLines,
  Image,
} from "@lucide/vue";
import type { Row } from "./state";

export const defaults = {
  inherit_admin: true,
  weight: 135,
  starting_intimacy: 50,
  relay: true,
  receive: true,
  voice: true,
  vision: true,
  proactive: true,
};
export type Preferences = typeof defaults;
export const fields = Object.keys(defaults) as (keyof Preferences)[];
export const capabilities = [
  {
    key: "proactive",
    label: "主动联系",
    icon: MessageCircle,
    hint: "分享日常、延续兴趣话题",
    help: "主要用户可直接收到角色日常、兴趣和话题延续，仍遵守平台和会话权限、频率和勿扰时段。",
  },
  {
    key: "relay",
    label: "发起转述",
    icon: MessageSquareShare,
    hint: "确认后请角色帮忙带话",
    help: "从原私聊或群聊发送 /云栖 转述 目标 内容，按提示确认。目标也需允许接收转述。",
  },
  { key: "receive", label: "接收转述", icon: Inbox, hint: "在私聊中接收带话" },
  {
    key: "voice",
    label: "语音回复",
    icon: AudioLines,
    hint: "允许角色使用语音回应",
  },
  {
    key: "vision",
    label: "图片理解",
    icon: Image,
    hint: "聊天时可参考图片内容",
  },
] as const;
export const metrics = [
  {
    key: "weight",
    label: "互动强度",
    slider: "调整互动强度",
    max: 200,
    stops: [50, 100, 135, 175],
    hints: ["暂停", "更主动"],
    help: "100% 为常规强度。调至 0% 时暂停自主提议和非点名接话，已明确约定的事项照常处理。",
  },
  {
    key: "starting_intimacy",
    label: "起始亲密度",
    slider: "调整主要用户起始亲密度",
    max: 100,
    stops: [10, 25, 50, 75],
    hints: ["初识", "亲近"],
    help: "首次建立主要用户关系时使用，已有关系的亲密度不受影响。",
  },
] as const;

export function validMetric(value: unknown, max: number) {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= 0 &&
    value <= max
  );
}
export function validPrimary(draft: Row) {
  return metrics.every((m) => validMetric(draft[m.key], m.max));
}
