import type { Row } from "./state";
import { features, kinds, permissions, modules } from "./labels";
import {
  modes,
  media,
  pacing,
  overflow,
  owners,
  interruption,
  sources,
  reading,
  fallback,
} from "./output";

const outputTitles: Record<string, string> = {
  mode: "分段方式",
  limit: "每轮最多发送",
  pace: "发送节奏",
  omit_period: "省略单句末尾的句号",
  gap: "固定间隔",
  low: "最短等待",
  high: "最长基础等待",
  cps: "打字速度",
  max_delay: "单次等待上限",
  state_pace: "随角色精力调整",
  media_pace: "按媒体类型调整间隔",
  minimum: "最短分段",
  maximum: "每段建议上限",
  long_text: "超长内容",
  image: "图片位置",
  face: "表情位置",
  literals: "包含这些短语时不分段",
  format_enabled: "生成前引导分段",
  format_rule: "通用规则",
  interruption: "收到新消息时",
  ttl: "排队与发送总时限",
  owner: "回复处理方式",
  stream: "流式回复",
  voice: "自动语音",
  source: "语音来源",
  provider: "语音服务商",
  chance: "每轮语音概率",
  transcript: "附带文字原文",
  narration: "朗读方式",
  max_voices: "每轮最多语音",
  voice_min: "最短朗读",
  voice_max: "最长朗读",
  seconds: "单条语音时长上限",
  by_stage: "关系阶段",
  by_kind: "主动联系类型",
  cooldown: "最短语音间隔",
  daily: "每个会话每日上限",
  quiet: "语音勿扰时段",
  tone: "语调与表达",
  dynamic: "动态语调",
  native_style: "自动选择音色风格",
  voice_guidance: "朗读前引导表达",
  voice_rule: "语音提示词",
  timeout: "单次合成超时",
  fallback: "合成失败时",
};
const stageNames: Record<string, string> = {
  new: "初识",
  familiar: "熟悉",
  friend: "朋友",
  close: "亲近",
};
const presetNames: Record<string, string> = {
  quiet: "轻量",
  balanced: "自然",
  lively: "活跃",
  custom: "自定义",
};
const dayNames: Record<string, string> = {
  "1": "周一",
  "2": "周二",
  "3": "周三",
  "4": "周四",
  "5": "周五",
  "6": "周六",
  "7": "周日",
};
const titles: Record<string, string> = {
  ...permissions,
  key: "编号",
  name: "名称",
  title: "标题",
  start: "开始",
  end: "结束",
  days: "生效日",
  location: "地点",
  tone: "相处阶段",
  style: "态度与表达",
  joke: "玩笑程度",
  initiative: "主动性",
  contact: "自发分享",
  disclosure: "自我披露",
  rise: "进阶缓冲分",
  fall: "回落缓冲分",
  boundary: "相处边界",
  mode: "称呼方式",
  preferred: "首选称呼",
  forbidden: "禁用称呼",
  model_updated: "资料更新时间",
  attempts: "尝试次数",
  fallback: "备选模型",
  input: "每百万输入",
  output: "每百万输出",
  cached: "每百万缓存读取",
  unit: "单张图片",
  preset: "互动预设",
  base_preset: "参考预设",
  custom: "自定义设置",
  proactive_delivery: "主动消息",
  creative: "创作与发布",
  creative_overrides: "单独指定创作设置",
  auto_draw: "自主绘图",
  auto_space: "自主发表空间",
  public_wall: "允许空间动态发布",
  rules: "联系策略",
  study: "学习设置",
  expression: "表达学习",
  review: "审核方式",
  sample_count: "每批对话",
  lifetime: "新条目有效期",
  spacing: "表达使用间隔",
  prompt: "场景描述",
  references: "参考素材",
  profile_preference: "角色档案生成偏好",
  session_auto: "单会话主动画图上限",
  session_requested: "单会话受邀画图上限",
  auto: "主动画图上限",
  requested: "受邀画图上限",
  total: "绘图总量",
  delivery_mode: "主动消息",
  delivery_override: "角色主动消息",
  delivery_inherit: "沿用主动消息设置",
  cap: "账号每日上限",
  account_cap: "账号每日上限",
  daily_cap: "每日联系上限",
  interval: "最短联系间隔",
  recent: "聊天后等待",
  topic_gap: "同话题间隔",
  silence_days: "无互动后暂停天数",
  topics: "话题偏好",
  blocked: "避开话题",
  per_kind: "分类上限",
  types: "联系类型",
  contacts: "联系策略",
  initiative_level: "主动程度",
  use_recent_dialogue: "参考近期对话",
  recent_dialogue_limit: "参考讨论条数",
  timezone: "时区",
  zone: "联系时区",
  quiet_start: "勿扰开始",
  quiet_end: "勿扰结束",
  from_time: "允许联系开始",
  to_time: "允许联系结束",
  weekdays: "联系日",
  holidays: "指定日期",
  holiday_mode: "假期安排",
  exceptions: "例外日期",
  air: "群聊参与方式",
  air_delay: "接话等待",
  air_daily: "每日接话上限",
  reply_call: "被呼唤",
  reply_interest: "兴趣话题",
  reply_invitation: "公开邀请与追问",
  reply_aliases: "角色别名",
  reply_interests: "群聊关注话题",
  persona_style: "互动风格",
  use_timing: "由模型判断时机",
  emoji: "表情",
  draw_auto_limit: "主动画图上限",
  draw_requested_limit: "受邀画图上限",
  expires_at: "有效期",
  permissions: "快捷权限",
  pinned: "单独配置项",
  kindPins: "单独设置上限的消息类型",
  effect: "选择",
  address: "称呼",
  address_lock: "锁定称呼",
  account_denied: "禁止联系",
  familiarity: "熟悉度",
  trust: "信任",
  shared: "共同经历",
  locked: "锁定关系",
  template: "关系模板",
  label: "显示名称",
  language: "语言",
  purpose: "定位",
  background: "背景",
  expertise: "擅长领域",
  interest: "兴趣",
  communication_style: "交流方式",
  reply_preference: "回复偏好",
  support_preference: "关心方式",
  contact_preference: "联系偏好",
  group_atmosphere: "群氛围",
  group_culture: "群文化",
  group_participation: "群聊参与偏好",
  group_activities: "群共同活动",
  avoidance: "不想聊的话题",
  note: "备注",
  attitude: "相处分寸",
  group_rules: "群规则",
  impression: "印象",
  impression_until: "印象有效期",
  relation_min: "亲密度下限",
  relation_max: "亲密度上限",
  auto_update: "自动更新",
  locked_fields: "锁定资料",
  aliases: "别称",
  age: "年龄",
  birthday: "生日",
  gender: "性别",
  species: "种族",
  occupation: "职业",
  persona: "人设",
  home: "住处",
  personality: "性格",
  values: "价值观",
  baseline: "日常基调",
  interests: "兴趣",
  likes: "喜欢",
  dislikes: "不喜欢",
  habits: "生活习惯",
  diet: "饮食偏好",
  skills: "技能",
  goals: "目标",
  appearance: "外貌",
  wardrobe: "衣着",
  voice: "说话风格",
  social_style: "社交风格",
  examples: "对话示例",
  boundaries: "边界",
  draft: "提示词",
  model_policy: "模型选择",
  models: "使用模型",
  prices: "计费",
  features: "功能开关",
  learning: "自动学习",
  jargon: "黑话学习",
  semantic: "世界书语义检索",
  calendar_mode: "日历",
  weather_city: "天气城市",
  travel_minutes: "出行耗时",
  plan_visibility: "默认可见性",
  plan_preference: "日程偏好",
  plan_density: "日程密度",
  sleep: "入睡",
  wake: "起床",
  anchors: "固定日程",
  constraints: "生活约束",
  stages: "关系阶段",
  templates: "关系模板",
  denied: "禁用功能",
  book_preference: "世界书偏好",
  book_tokens: "世界书预算",
  one_hop: "关联检索",
  bots: "机器人",
  persona_hint: "主聊固定建议",
  chat_life_context: "日常状态",
  chat_preference_context: "角色喜好",
  self_reference: "角色自称",
  self_prompt: "角色提示词",
  scene_presets: "场景预设",
  auto_plan: "自动规划",
  yunjian_enabled: "联动云笺记忆",
  role_life_memory: "角色生活记忆",
  memory_scope: "记忆范围",
  enabled: "启用",
  outbound_guard: "禁止所有外发",
  background_guard: "暂停额外模型调用",
  requested_draw: "受邀绘图",
  requested_space: "受邀发动态",
  draw_daily: "每日绘图",
  space_daily: "每日动态",
  space_account: "空间账号",
  space_visibility: "可见范围",
  space_image: "动态配图",
  space_image_probability: "配图概率",
  space_timed: "定时发布",
  space_days: "发布日",
  space_start: "发布开始",
  space_end: "发布结束",
  space_read_own: "查看自己的动态",
  space_read_friends: "查看好友动态",
  space_watch: "关注动态",
  space_interval: "查看间隔",
  space_reply_mode: "自主互动",
  space_actions: "互动方式",
  space_reply_probability: "互动概率",
  space_reply_daily: "每日自主互动上限",
  presets: "场景预设",
};
const options: Record<string, Record<string, string>> = {
  mode: { ...modes, inherit: "沿用上级", omit: "不称呼", custom: "自定义" },
  pace: pacing,
  long_text: overflow,
  image: media,
  face: media,
  owner: owners,
  interruption,
  source: sources,
  narration: reading,
  fallback,
  stream: { host: "交由 AstrBot 处理", complete: "等待完整回复" },
  memory_scope: { persona: "同人设跨会话", conversation: "当前私聊或群聊" },
  preset: presetNames,
  base_preset: presetNames,
  tone: stageNames,
  contact: {
    normal: "遵循联系策略",
    shared: "只分享共同话题",
    never: "不主动分享",
  },
  review: { manual: "人工审核", model: "模型审核" },
  calendar_mode: {
    cn: "节日、节气和中国大陆调休",
    festivals: "仅节日和节气",
    off: "关闭",
  },
  plan_visibility: {
    character: "角色可在私聊中提及",
    public: "可用于群聊和公开草稿",
  },
  plan_density: { relaxed: "舒缓", balanced: "均衡", full: "充实" },
  space_visibility: { private: "仅自己", friends: "好友", public: "公开" },
  space_actions: {
    comment: "评论与回复",
    like: "只点赞",
    either: "点赞或评论",
  },
  space_reply_mode: {
    off: "只读，不自动互动",
    model: "由模型判断时机",
    probability: "按概率触发互动",
  },
  initiative_level: { quiet: "克制", natural: "自然", active: "活跃" },
  air: {
    off: "规则接话或关闭",
    watch: "仅观察",
    quiet: "读空气 · 克制",
    natural: "读空气 · 自然",
    active: "读空气 · 活跃",
  },
  effect: { allow: "允许", deny: "禁止", inherit: "沿用上级" },
  delivery_mode: { on: "开启", off: "关闭", inherit: "沿用全局" },
  holiday_mode: {
    normal: "正常联系",
    skip_cn: "跳过大陆假期和指定日期",
    only_cn: "仅大陆假期和指定日期",
    skip: "跳过指定日期",
    only: "仅指定日期",
  },
};
const choices: Record<string, Record<string, string>> = {
  features,
  denied: permissions,
  days: dayNames,
  weekdays: dayNames,
  space_days: dayNames,
  types: kinds,
  pinned: titles,
  locked_fields: titles,
};
const groupLabels: Record<string, Record<string, string>> = {
  contacts: permissions,
  permissions,
  models: modules,
  model_policy: { ...modules, default: "默认设置" },
  by_stage: stageNames,
  study: { interval: "最短学习间隔" },
  by_kind: kinds,
  per_kind: kinds,
  kindPins: kinds,
};
const units: Record<string, string> = {
  cps: " 字/秒",
  low: " 秒",
  high: " 秒",
  gap: " 秒",
  max_delay: " 秒",
  interval: " 分钟",
  topic_gap: " 分钟",
  recent: " 分钟",
  daily_cap: " 次",
  chance: "%",
  limit: " 条",
  attempts: " 次",
  sample_count: " 条",
  lifetime: " 天",
  spacing: " 轮",
  space_interval: " 分钟",
  space_image_probability: "%",
  space_reply_probability: "%",
  travel_minutes: " 分钟",
  silence_days: " 天",
  max_voices: " 条",
  voice_min: " 字",
  voice_max: " 字",
  seconds: " 秒",
  cooldown: " 秒",
  daily: " 条",
  timeout: " 秒",
  minimum: " 字",
  maximum: " 字",
  ttl: " 秒",
  recent_dialogue_limit: " 条",
};
export interface Change {
  path: string;
  label: string;
  before: string;
  after: string;
}
function describe(value: unknown, key: string): string {
  if (value == null) return "未设置";
  if (typeof value === "boolean") return value ? "开启" : "关闭";
  if (typeof value === "number") return String(value) + (units[key] || "");
  if (Array.isArray(value))
    return (
      value
        .map((x) =>
          typeof x === "object"
            ? x?.title || x?.name || x?.label || "自定义内容"
            : choices[key]?.[x] || x,
        )
        .join("、") || "无"
    );
  if (typeof value === "object") return "已配置";
  return options[key]?.[String(value)] ?? (String(value) || "留空");
}

export function draftChanges(
  before: Row,
  after: Row,
  inherited?: Row,
): Change[] {
  const changes: Change[] = [];
  const object = (v: unknown): v is Row =>
    !!v && typeof v === "object" && !Array.isArray(v);
  function walk(a: unknown, b: unknown, keys: string[]) {
    if (a === b) return;
    const key = keys.at(-1) || "",
      parent = keys.at(-2) || "";
    if (key === "inherit" && Array.isArray(b)) {
      for (const path of b) {
        const fields = path.split(".");
        const field = fields.at(-1);
        const group = fields.at(-2);
        const label =
          group === "features"
            ? features[field]
            : group === "rules" && field === "voice"
              ? "主动消息语音"
              : groupLabels[group]?.[field] || titles[field] || field;
        changes.push({
          path: "inherit." + path,
          label: label || field,
          before: "单独设置",
          after: "沿用上级",
        });
      }
      return;
    }
    if (object(a) || object(b)) {
      const left = object(a) ? a : {};
      const right = object(b) ? b : {};
      for (const k of new Set([...Object.keys(left), ...Object.keys(right)])) {
        if (!keys.length && ["revision", "base", "id"].includes(k)) continue;
        walk(left[k], right[k], [...keys, k]);
      }
      return;
    }
    if (Array.isArray(a) || Array.isArray(b)) {
      if (JSON.stringify(a) === JSON.stringify(b)) return;
      if (
        [...(Array.isArray(a) ? a : []), ...(Array.isArray(b) ? b : [])].some(
          object,
        )
      ) {
        for (
          let i = 0;
          i <
          Math.max(
            Array.isArray(a) ? a.length : 0,
            Array.isArray(b) ? b.length : 0,
          );
          i++
        )
          walk(
            Array.isArray(a) ? a[i] : undefined,
            Array.isArray(b) ? b[i] : undefined,
            [...keys, String(i + 1)],
          );
        return;
      }
    }
    const label = keys
      .map((k, i) => {
        if (
          i === 0 &&
          keys.length > 1 &&
          ["rules", "values", "config", "profile", "relation"].includes(k)
        )
          return "";
        if (i === 1 && keys[0] === "config" && k === "rules") return "";
        if (keys[i - 1] === "prices" || keys[i - 1] === "templates") return k;
        if (keys.includes("stages")) {
          if (k === "start") return "最低分";
          if (k === "end") return "最高分";
          if (k === "care") return "关心方式";
        }
        if (inherited && i === 1 && outputTitles[k]) return outputTitles[k];
        if (k === "voice" && keys.includes("rules")) return "主动消息语音";
        return groupLabels[keys[i - 1]]?.[k] || titles[k] || modules[k] || k;
      })
      .filter(Boolean)
      .join(" · ");
    function shown(v: unknown) {
      if (typeof v === "number") {
        if (["by_stage", "by_kind"].includes(parent)) return v + "%";
        if (parent === "per_kind") return v + " 次";
        if (["cap", "account_cap"].includes(key))
          return v === -1 ? "不限" : v + " 次";
      }
      if (
        typeof v === "string" &&
        keys.includes("model_policy") &&
        key === "fallback"
      )
        return v || "不使用备选";
      if (
        v === undefined &&
        inherited &&
        parent === "values" &&
        Object.hasOwn(inherited, key)
      )
        return "沿用 · " + describe(inherited[key], key);
      return describe(v, key);
    }
    changes.push({
      path: keys.join("."),
      label,
      before: shown(a),
      after: shown(b),
    });
  }
  walk(before, after, []);
  return changes;
}
