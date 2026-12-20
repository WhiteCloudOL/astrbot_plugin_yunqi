import { inject, type InjectionKey } from "vue";
import type { Row } from "./state";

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
export const scopeNames: Record<string, string> = {
  global: "全局",
  adapter: "平台实例",
  world: "当前角色",
  contact: "指定对象",
};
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
export function useOutput() {
  const editor = inject(outputKey);
  if (!editor) throw new Error("未找到输出设置上下文");
  return editor;
}
