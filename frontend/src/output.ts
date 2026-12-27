import { inject, provide, type InjectionKey } from "vue";
import type { Row } from "./state";

export const messageRanges = {
  limit: { title: "每轮最多发送", min: 1, max: 10 },
  minimum: { title: "最短分段", min: 1, max: 60 },
  maximum: { title: "每段建议上限", min: 60, max: 4000 },
  gap: { title: "固定间隔", min: 0, max: 12, step: 0.1 },
  low: { title: "最短等待", min: 0, max: 12, step: 0.1 },
  high: { title: "最长基础等待", min: 0, max: 12, step: 0.1 },
  cps: { title: "打字速度", min: 1, max: 180, step: 0.1 },
  max_delay: { title: "单次等待上限", min: 0, max: 15, step: 0.1 },
  ttl: { title: "排队与发送总时限", min: 15, max: 300 },
};

export function messageIssue(values: Row) {
  for (const [key, spec] of Object.entries(messageRanges)) {
    if (!Object.hasOwn(values, key)) continue;
    const n = values[key];
    const integer = !("step" in spec);
    if (
      !Number.isFinite(n) ||
      n < spec.min ||
      n > spec.max ||
      (integer && !Number.isInteger(n))
    )
      return `请将「${spec.title}」设为 ${spec.min} 到 ${spec.max} 之间的${integer ? "整数" : "数值"}`;
  }
  if (values.low > values.high) return "最短等待不能超过最长等待";
  if (values.literals?.length > 48) return "最多设置 48 个不分段短语";
  if ("format_rule" in values && !String(values.format_rule || "").trim())
    return "请填写分段通用规则";
  return "";
}

export const modes: Record<string, string> = {
  hybrid: "语义分段与规则回退",
  smart: "只按语义留白",
  rules: "只用本地规则",
  off: "保留原文",
  host: "交由 AstrBot 处理",
};
export const media: Record<string, string> = {
  separate: "在原位置单独发送",
  previous: "跟随前一条",
  next: "跟随后一条",
  original: "保留整条消息链",
};
export const voiceRanges = {
  max_voices: { title: "每轮最多语音", min: 1, max: 4, unit: "条" },
  voice_min: { title: "最短朗读", min: 1, max: 80, unit: "字" },
  voice_max: { title: "最长朗读", min: 1, max: 1200, unit: "字" },
  seconds: { title: "单条语音时长上限", min: 1, max: 180, unit: "秒" },
  cooldown: { title: "最短语音间隔", min: 0, max: 86400, unit: "秒" },
  daily: { title: "每个会话每日上限", min: 0, max: 500, unit: "条" },
  timeout: { title: "单次合成超时", min: 2, max: 60, unit: "秒" },
};

export function voiceIssue(values: Row) {
  if (values.source === "provider" && !values.provider)
    return "请选择语音服务商。";
  for (const [key, spec] of Object.entries(voiceRanges)) {
    const n = values[key];
    if (!Number.isInteger(n) || n < spec.min || n > spec.max)
      return `请将「${spec.title}」设为 ${spec.min} 到 ${spec.max} 之间的整数。`;
  }
  if (values.voice_min > values.voice_max)
    return "最短朗读字数不能超过最长朗读字数。";
  if (!values.quiet_start || !values.quiet_end) return "请补全语音勿扰时段。";
  if (!String(values.voice_rule || "").trim()) return "请填写语音提示词。";
  return "";
}

export const voiceFields = new Set([
  "voice",
  "source",
  "provider",
  "chance",
  "by_stage",
  "by_kind",
  "narration",
  "transcript",
  "max_voices",
  "voice_min",
  "voice_max",
  "seconds",
  "cooldown",
  "daily",
  "quiet",
  "quiet_start",
  "quiet_end",
  "dynamic",
  "native_style",
  "voice_guidance",
  "voice_rule",
  "timeout",
  "fallback",
]);

export function outputScope(level: string, endpoint: string, contact: string) {
  if (level === "adapter") return { level, endpoint };
  if (level === "contact") return { level, contact };
  return { level: "global" };
}
export const pacing = {
  typing: "按打字速度",
  random: "随机间隔",
  fixed: "固定间隔",
};
export const overflow = {
  keep: "保留全文",
  sentences: "按完整句子分段",
  paragraphs: "优先按自然段分段",
};
export const owners = {
  auto: "自动兼容",
  unified: "由云栖统一发送",
  split_only: "仅由云栖分段",
  breeze: "普通回复交给 BreezeTTS",
  host: "交给 AstrBot",
  proactive_only: "仅处理主动消息",
};
export const interruption = {
  smart: "智能判断",
  stop: "停止后续消息",
  finish: "继续当前回复",
};
export const sources: Record<string, string> = {
  module: "跟随模型设置",
  follow: "跟随 AstrBot 当前会话",
  provider: "指定语音服务商",
  breeze: "BreezeTTS",
  external: "交给其他语音插件",
};
export const reading: Record<string, string> = {
  mixed: "文字与语音交替",
  best: "只读最合适的一段",
  whole: "朗读整条回复",
  merge: "合并相邻段落",
  transcript: "单段语音附原文",
  text: "仅文字",
};
export const fallback: Record<string, string> = {
  text: "改发文字",
  stop: "停止后续消息",
};
const bounds = [
  ["low", "high"],
  ["voice_min", "voice_max"],
] as const;
export function effectiveOutput(data: Row | undefined, overrides: Row = {}) {
  const values: Row = { ...data?.inherited, ...overrides };
  // Match delivery when a stored lower bound outlives a tighter parent cap.
  // New edits must still pass the regular interval checks.
  for (const [lower, upper] of bounds) {
    if (
      values[lower] > values[upper] &&
      overrides[lower] === data?.overrides?.[lower] &&
      overrides[upper] === data?.overrides?.[upper]
    )
      values[lower] = values[upper];
  }
  return values;
}
interface Editor {
  readonly settings: Row;
  readonly value: Row;
  readonly draft: Row;
  readonly payload: Row;
  readonly page: string;
  readonly channel: string;
  set: (key: string, value: unknown) => void;
  reset: (key: string) => void;
}
export const outputKey: InjectionKey<Editor> = Symbol("output editor");
export function provideOutput(
  page: string,
  settings: () => Row,
  payload: () => Row,
) {
  const editor: Editor = {
    get settings() {
      return settings();
    },
    get value() {
      return effectiveOutput(settings(), payload().overrides);
    },
    get draft() {
      return payload().overrides;
    },
    get payload() {
      return payload();
    },
    get channel() {
      return payload().channel;
    },
    page,
    set(key, value) {
      if (JSON.stringify(value) === JSON.stringify(settings().inherited?.[key]))
        delete payload().overrides[key];
      else payload().overrides[key] = value;
    },
    reset(key) {
      delete payload().overrides[key];
    },
  };
  provide(outputKey, editor);
  return editor;
}
export function useOutput() {
  const editor = inject(outputKey);
  if (!editor) throw new Error("未找到输出设置上下文");
  return editor;
}
