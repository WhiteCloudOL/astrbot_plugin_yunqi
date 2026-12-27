import { creativeTargets } from "./creativeTargets";
import { profileFields, profileSections } from "./personaProfile";
import { features, modules } from "./labels";
import { globalPages, ready, titles, type Row } from "./state";
export const normalize = (s: string) => s.normalize("NFKC").toLowerCase();
type Shortcut = {
  pattern: RegExp;
  page: string;
  title: string;
  focus?: string;
  tab?: string;
  kind?: string;
};
export const shortcuts: Shortcut[] = [
  { pattern: /发送状态/, page: "outreach", title: "发送状态" },
  {
    pattern: /读空气/,
    page: "people",
    title: "读空气",
    tab: "policy",
    focus: "air",
    kind: "group",
  },
  { pattern: /联系策略/, page: "people", title: "联系策略", tab: "policy" },
  {
    pattern: /勿扰时段|免打扰|勿扰|联系时段/,
    page: "people",
    title: "勿扰与联系时段",
    tab: "policy",
    kind: "target",
    focus: "quiet",
  },
  {
    pattern: /每日联系上限|每日上限|联系次数|联系级别/,
    page: "people",
    title: "每日联系上限",
    tab: "policy",
    kind: "target",
    focus: "initiative-limits",
  },
  {
    pattern: /消息语气|主动语音|主动消息语音|判断时机|附加表情/,
    page: "people",
    title: "发送时机与表达",
    tab: "policy",
    kind: "target",
    focus: "voice-policy",
  },
  {
    pattern: /自动整理资料|自动整理|群备注|备注与语言|常用语言|备注|语言/,
    page: "people",
    title: "备注与语言",
    tab: "profile",
    kind: "",
    focus: "contact-basics",
  },
  {
    pattern: /群聊资料|群定位|群氛围|共同活动|群文化/,
    page: "people",
    title: "群聊资料",
    tab: "profile",
    kind: "group",
    focus: "group-profile",
  },
  {
    pattern: /个人资料|生日|个人背景|职业学业/,
    page: "people",
    title: "个人资料",
    tab: "profile",
    focus: "person-info",
  },
  {
    pattern: /回复偏好|主动联系偏好|回复风格|群规则/,
    page: "people",
    title: "回复偏好",
    tab: "profile",
    kind: "",
    focus: "contact-voice",
  },
  {
    pattern: /避开话题|不聊的话题|话题禁忌/,
    page: "people",
    title: "避开话题",
    tab: "profile",
    kind: "",
    focus: "contact-avoid",
  },
  {
    pattern: /群聊兴趣|关注的领域|喜欢的事物|不喜欢的事物|喜欢与不喜欢/,
    page: "people",
    title: "兴趣与喜好",
    tab: "profile",
    kind: "",
    focus: "contact-topics",
  },
  {
    pattern: /交流偏好|安慰与支持|相处偏好|聊天习惯|支持偏好|角色参与偏好/,
    page: "people",
    title: "交流偏好",
    tab: "profile",
    kind: "",
    focus: "contact-preferences",
  },
  {
    pattern: /交流边界|近期印象|印象有效期|本场合笔记|印象与笔记|联系笔记/,
    page: "people",
    title: "边界、印象与笔记",
    tab: "profile",
    kind: "",
    focus: "contact-notes",
  },
  {
    pattern:
      /参考近期公开讨论|参考近期会话|近期讨论|最近对话|最多参考消息|参考消息条数/,
    page: "people",
    title: "参考近期会话",
    tab: "policy",
    kind: "target",
    focus: "recent-dialogue",
  },
  {
    pattern: /绘图额度|每日自主绘图|每日按要求绘图/,
    page: "people",
    title: "绘图额度",
    tab: "access",
    kind: "target",
    focus: "drawing-quota",
  },
  {
    pattern: /调整亲密度|亲密度|关系设置|关系阶段|关系分|熟悉度|共同经历|信任/,
    page: "people",
    title: "调整亲密度",
    tab: "relation",
    focus: "closeness",
  },
  {
    pattern: /怎么叫|怎么称呼|锁定称呼|称呼|别名|别叫/,
    page: "people",
    title: "修改称呼",
    tab: "address",
    focus: "address",
  },
  {
    pattern: /(?:不要|禁止)?(?:@我?|＠我?|艾特|点名)/,
    page: "people",
    title: "点名权限",
    kind: "member",
    tab: "access",
    focus: "permission-mention",
  },
];
export function contactFilter(route: Shortcut | undefined, query: string) {
  if (route?.kind !== "") return route?.kind;
  if (/群规则|群聊兴趣|群友关注|角色参与偏好/.test(query)) return "group";
  if (
    /主动联系偏好|喜欢的事物|聊天习惯|支持偏好|相处偏好|安慰与支持/.test(query)
  )
    return "private";
  return "";
}

const catalog = [
  [
    "platforms",
    "启用平台",
    "平台开关 机器人 启用云栖 开平台 平台启用 开启平台 开启云栖 按平台 关闭平台 停用云栖 适配器 实例 平台管理",
  ],
  [
    "guide",
    "配置向导",
    "初始化 初始 引导 向导 重新进入 再次设置 新手 配置 新手引导 初始化向导 选择平台 人设生成 角色生成",
  ],
  [
    "primary",
    "主要用户",
    "主要用户设置 继承 AstrBot 管理员 主人 添加用户 排除 互动强度 互动权重",
  ],
  [
    "primary",
    "发起与接收转述",
    "转述 传话 跨群 跨用户 带话 接收转述",
    "primary-relay",
  ],
  [
    "settings",
    "互动预设",
    "轻量 自然 活跃 自定义 预设 模板",
    "interaction-presets",
  ],
  ["privacy", "功能开关", "角色能力 全局 平台 会话 开启 模块 允许 关闭"],
  ["privacy", "全局限制", "禁用 禁止 权限 运行 允许 控制", "restrictions"],
  ["privacy", "忽略的机器人账号", "排除 机器人 账号 Bot", "ignore-bots"],
  ["privacy", "自主绘图", "自动画画 生成图片", "feature-auto_draw"],
  ["privacy", "空间自主发布开关", "自主空间 动态 自动", "feature-auto_space"],
  ...Object.entries(features).map(([key, title]) => [
    "privacy",
    title,
    "功能开关 " + key,
    "feature-" + key,
  ]),
  [
    "settings",
    "外观主题",
    "夜间模式 跟随 AstrBot 草莓奶霜 黑巧莓果 浅色 深色",
    "appearance",
  ],
  [
    "settings",
    "全部设置索引",
    "设置中心 设置导航 选项 目录",
    "setting-directory",
  ],
  ["runtime", "运行云栖", "启用 停用 插件总开关", "runtime-enabled"],
  ["runtime", "默认时区", "新建角色 时差 角色时间", "new-world-zone"],
  [
    "primary",
    "主要用户名单",
    "添加主要用户 添加用户 排除 移除 手动指定",
    "primary-roster",
  ],
  ["primary", "继承 AstrBot 管理员", "继承管理名单 主要用户", "primary-admin"],
  ["primary", "互动强度", "互动权重 主要用户", "primary-weight"],
  ["primary", "初始亲密度", "初始关系 主要用户", "primary-starting_intimacy"],
  ["primary", "主要用户语音", "主要用户 语音回复", "primary-voice"],
  ["primary", "主要用户图片理解", "主要用户 图片", "primary-vision"],
  ["primary", "主要用户主动联系", "主要用户 主动消息", "primary-proactive"],
  ["primary", "接收转述", "带话 转述接收", "primary-receive"],
  ["policy", "口吻、时机与语音", "消息语气 主动消息风格", "voice-policy"],
  [
    "policy",
    "由模型判断时机",
    "主动联系 时机判断 发送时机 适合联系 时间选择",
    "policy-use_timing",
  ],
  [
    "policy",
    "允许主动消息使用语音",
    "主动语音 发送语音 主动联系语音",
    "policy-voice",
  ],
  ["policy", "主动消息语气", "口吻 文案 主动语气 风格", "policy-tone"],
  ["policy", "附加表情", "表情包 表情符号 emoji", "policy-emoji"],
  [
    "policy",
    "节假日与例外",
    "节日 休息日 例外日期 只在 工作日 特殊日",
    "calendar-policy",
  ],
  [
    "policy",
    "分类型联系上限",
    "消息次数 约定上限 逐类 私聊群聊",
    "kind-limits",
  ],
  ["policy", "主动私聊", "私聊总开关 私聊主动消息", "permission-private"],
  ["policy", "日常分享", "自发日常 生活分享 自动分享", "permission-daily"],
  [
    "policy",
    "群聊主动消息",
    "向群里分享 群消息 群内主动联系",
    "permission-group_open",
  ],
  ["policy", "兴趣延续", "兴趣分享 话题延续", "permission-interest"],
  ["policy", "约定兑现", "约定提醒 定时提醒 跟进", "permission-promise"],
  ["policy", "晚安关心", "后续关心 关怀 问候", "permission-care"],
  ["policy", "重拾话题", "重新联系 重启话题", "permission-reconnect"],
  ["policy", "定期仪式", "重复约定 纪念日", "permission-ritual"],
  ["messages", "模拟打字与随机停顿", "模拟打字速度 固定间隔 节奏", "pace"],
  ["speech", "单独试听", "试听语音 测试声音 试音 播放音频", "voice-audition"],
  ["speech", "语音提示词", "TTS 提示词 语音风格 引导词", "voice-prompt"],
  ["speech", "自动选择音色风格", "音色 表达方式 语音风格", "native_style"],
  ["speech", "指定语音服务商", "指定模型 指定 TTS 语音供应商", "provider"],
  ["speech", "语音来源", "跟随模型 指定服务商 TTS 来源", "source"],
  ["speech", "语音附带文字", "同时发送文字 文本转写", "transcript"],
  [
    "speech",
    "分场景概率",
    "关系阶段概率 关系阶段 亲密度 语音概率",
    "voice-rates",
  ],
  ["speech", "最短语音间隔", "语音间隔 语音冷却 冷却时间", "cooldown"],
  ["speech", "每日语音上限", "语音条数 语音次数 每天朗读", "daily"],
  ["speech", "朗读前引导表达", "合成语气 朗读提示", "voice_guidance"],
  ["speech", "语音长度", "合成长度 朗读字数 音频 文本限制", "voice-length"],
  ["speech", "合成失败处理", "语音失败 语音回退", "voice-failure"],
  [
    "memory",
    "记忆召回范围",
    "角色记忆 记忆分隔 可见范围 联动范围",
    "memory-range",
  ],
  ["memory", "云笺连接状态", "记忆接口 单次跟进 授权", "memory-status"],
  ["memory", "启用云笺联动", "接入云笺记忆 联动开关", "memory-switch"],
  ["books", "世界书词条管理", "词条列表 编辑词条 导入导出", "book-list"],
  ["learn", "词条与审核", "待审核 黑话审核 表达审核 词条管理", "learning-list"],
  ["books", "世界书触发设置", "规则 词条 注入 触发", "book-options"],
  ["books", "世界书注入上限", "条目 字数 上下文 预算 token", "book-tokens"],
  ["books", "世界书关联触发", "一跳 关联触发", "book-one-hop"],
  ["books", "世界书生成偏好", "模型生成世界书 书籍偏好", "book-preference"],
  ["learn", "表达与黑话设置", "学习设置 学习选项", "learning-options"],
  ["learn", "自动学习", "学习开关", "learning-enabled"],
  ["learn", "学习表达", "提炼表达 说话方式", "learning-expression"],
  ["learn", "学习黑话", "理解黑话 释义", "learning-jargon"],
  ["learn", "审核方式", "模型 自动审核 人工审核 学习审核", "learning-review"],
  ["learn", "每批对话", "采样 采集样本 学习条数", "learning-sample_count"],
  ["learn", "学习间隔", "学习频率 采集间隔", "learning-interval"],
  ["learn", "学习保留时间", "学习有效期 过期 天数", "learning-lifetime"],
  ["learn", "表达使用间隔", "黑话冷却 表达间隔", "learning-spacing"],
  ["limits", "每日总额", "总量 额度 预算 模型花费", "daily-quota"],
  ["limits", "添加限额", "指定额度 任务限额", "add-quota"],
  ["usage", "服务用量", "服务统计 花费", "service-usage-title"],
  ["models", "模型价格", "价格 单价 计价 费用 币种", "model-prices", "global"],
  ["defaults", "全局模型重试", "重试次数 尝试 轮换", "model-retry"],
  ["policy", "全局联系策略", "全局 群聊 频率 接话 主动", "", "global"],
  ["models", "重试与备选模型", "失败 次数 尝试 备选 后备 模型", "model-retry"],
  ["persona", "天气与节日", "地区 天气 城市 节假日 日历", "weather"],
  ["persona", "休息与起床时间", "睡眠 作息 睡觉 起床 休息 日夜条", "hours"],
  ["persona", "固定事项", "重复 每周 课表 上班 固定安排", "fixed-items"],
  ["persona", "关系阶段", "关系分 关系阶段 态度", "stages"],
  ["persona", "关系预设", "亲密度 熟悉度 信任 共同经历", "templates"],
  [
    "privacy",
    "自动参考日程与生活状态",
    "生活状态 生活上下文 提示注入 聊天",
    "feature-chat_life_context",
  ],
  [
    "privacy",
    "自动参考兴趣与喜好",
    "兴趣 喜好 上下文",
    "feature-chat_preference_context",
  ],
  [
    "privacy",
    "优化角色表达",
    "人设 个性 表达 示例 语气",
    "feature-persona_hint",
  ],
  ["messages", "消息分段", "智能 语义 分段 句号 标点 拆分 气泡", "mode"],
  [
    "messages",
    "打字速度与停顿",
    "间隔 速度 语速 文字 停顿 频率 节奏 实时预览 打字中",
    "rhythm",
  ],
  ["messages", "每轮最多发送", "分段数 分段条数 条数上限 限制", "limit"],
  [
    "messages",
    "分段长度与节奏",
    "最短分段 最长分段 超长内容 长文本 等待 句号 精力",
    "tempo-details",
  ],
  ["messages", "图片与表情", "图文 位置 媒体 表情包", "lengths"],
  [
    "messages",
    "收到新消息时",
    "插话 打断 消息取消 叫停 智能判断",
    "interruption",
  ],
  ["messages", "不分段短语", "关键词 例外 白名单 原文匹配", "literals"],
  ["messages", "回复处理与兼容", "流式 原生分段 接管", "compat"],
  ["messages", "分段提示词", "空行 格式 智能分段 场景", "formats"],
  ["speech", "语音服务", "TTS BreezeTTS 朗读 语音合成", "voice"],
  ["speech", "语音概率", "主动语音 触发 几率 概率 冷却", "chance"],
  ["speech", "动态语调", "语气 轻笑 声音标签 试听", "tone"],
  ["speech", "语音勿扰", "夜间安静 禁用语音", "voice-rest"],
  ["defaults", "自动生成日程", "自动 日程 每日 零点 规划", "auto-plan"],
  ["persona", "日程生成设置", "预设 日程 生成 倾向 密度 作息", "plan-settings"],
  ["runtime", "禁止所有外发", "总开关 暂停", "runtime-outbound_guard"],
  ["runtime", "暂停额外模型调用", "后台 模型 调用", "runtime-background_guard"],
  [
    "outreach",
    "待发队列与历史",
    "没发 阻塞 主动 待处理 发送状态 安排 取消 计划",
  ],
  ["decisions", "决定记录", "读空气 评估 生活分享 群内观察"],
  [
    "policy",
    "每日联系上限",
    "每日上限 每天上限 联系次数 每日次数 主动消息频率",
    "initiative-limits",
  ],
  [
    "policy",
    "自主联系级别",
    "主动程度 积极程度 互动级别 主动级别",
    "initiative-limits",
  ],
  [
    "policy",
    "频率与间隔",
    "最短间隔 聊天后等待 同话题间隔 账号总上限 账号每日主动联系上限",
    "frequency",
  ],
  ["policy", "话题与消息类型", "话题偏好 约定兑现 关心", "topics"],
  [
    "policy",
    "参考近期会话",
    "近期公开讨论 近期讨论 最近对话 最多参考消息 参考消息条数",
    "recent-dialogue",
  ],
  ["prompts", "提示词与模型测试", "提示词 模板 LLM 请求", ""],
  ["policy", "开启主动消息", "外发 开关 投递", "delivery"],
  [
    "policy",
    "勿扰与联系时间",
    "夜间 安静 延后 频率 冷却 间隔 时区 日夜条 免打扰",
    "quiet",
  ],
  [
    "policy",
    "群聊接话",
    "读空气 接话 群聊 模型复核群话题 参与策略 参与方式 群聊参与 观察 被呼唤 公开邀请 追问 兴趣话题 接话称呼 回复 群聊冷却",
    "air",
  ],
  [
    "people",
    "备注与语言",
    "群备注 常用语言 备注 自动整理资料",
    "contact-basics",
  ],
  ["people", "群聊资料", "群定位 群氛围 共同活动 群文化", "group-profile"],
  ["people", "个人资料", "生日 个人背景 职业学业", "person-info"],
  [
    "people",
    "回复偏好",
    "回复风格 主动联系偏好 群规则 语气 表达形式",
    "contact-voice",
  ],
  ["people", "避开话题", "话题禁忌 不聊的话题 回避", "contact-avoid"],
  [
    "people",
    "兴趣与喜好",
    "群聊兴趣 群友关注的领域 喜欢的事物 不喜欢的事物 喜欢与不喜欢",
    "contact-topics",
  ],
  [
    "people",
    "交流偏好",
    "安慰与支持 相处偏好 聊天习惯 支持偏好 角色参与偏好",
    "contact-preferences",
  ],
  [
    "people",
    "边界、印象与笔记",
    "交流边界 近期印象 印象有效期 本场合笔记 联系笔记",
    "contact-notes",
  ],
  [
    "people",
    "成员点名权限",
    "不要@我 不要＠我 不要点名 取消艾特 群成员",
    "permission-mention",
  ],
  [
    "people",
    "称呼与别名",
    "怎么叫 怎么称呼 别名 锁定称呼 禁用称呼 昵称",
    "address",
  ],
  [
    "people",
    "调整亲密度",
    "关系设置 关系阶段 关系分 熟悉度 信任 共同经历",
    "closeness",
  ],
  [
    "books",
    "世界书生成与触发",
    "关键词 语义触发 关联触发 世界书规则 词条 生成偏好 世界书上限",
    "book-options",
  ],
  ["binding", "平台与人设", "重绑 改名 登录 平台 迁移"],
  ["usage", "缓存统计", "缓存 命中 token 明细 成本", "cache"],
  ["limits", "限额与预算", "剩余 暂停模型 总量 额度"],
  ["drawing", "绘图服务", "图片 生成 模型 密钥 测试连接"],
  ["works", "创作空间", "素材 发布 空间 动态墙 照片"],
  [
    "learn",
    "表达与黑话",
    "学习 梗 纠正 词条 待审 批量审核 人工审核 LLM 自动审核 例句 释义 学习设置",
  ],
  ["memory", "云笺记忆", "信任 跟进 连接"],
  ["data", "备份与恢复", "迁移 导出 导入 恢复"],
  ...Object.entries(modules)
    .filter(([k]) => !["host", "chat", "images"].includes(k))
    .flatMap(([k, title]) => [
      [
        "defaults",
        title.endsWith("模型") ? title : title + "模型",
        k + " 全局 服务商",
        "model-" + k,
      ],
      [
        "models",
        "平台与会话 · " + (title.endsWith("模型") ? title : title + "模型"),
        k + " 平台 会话 服务商",
        "model-" + k,
        "adapter",
      ],
      ...(![
        "text",
        "background",
        "stt",
        "tts",
        "embedding",
        "rerank",
        "vision",
      ].includes(k)
        ? [
            [
              "prompts",
              title + "提示词",
              k + " 模板 LLM 提示词",
              "prompt-editor",
              "",
              k,
            ],
          ]
        : []),
    ]),
  ...Object.entries(creativeTargets).flatMap(([page, items]) =>
    items.map((item) => [
      page,
      item.title,
      item.group + " " + item.keywords,
      item.value,
    ]),
  ),
  ...Object.entries(profileSections).map(([key, section]) => [
    "persona",
    section.title,
    "角色 档案",
    key,
  ]),
  ...Object.entries(profileFields).map(([key, field]) => [
    "persona",
    field.title,
    [field.placeholder, field.help].filter(Boolean).join(" "),
    "persona-" + key,
  ]),
  ...Object.entries(titles).map(([k, v]) => [k, v, ""]),
];

const common = [
  "启用平台",
  "配置向导",
  "角色档案",
  "打字速度与停顿",
  "勿扰与联系时间",
  "群聊接话",
  "世界书",
  "云笺记忆",
];

const readyForSearch = catalog.map(
  ([page, title, aliases, focus, level, slot]) => ({
    page,
    title,
    focus,
    level,
    slot,
    name: normalize(title),
    keywords: normalize(aliases).split(/\s+/).filter(Boolean),
    text: normalize([title, aliases, titles[page]].join(" ")).replace(
      /\s/g,
      "",
    ),
  }),
);
export function findSettings(query: string) {
  const q = normalize(query).replace(/\s+/g, "");
  const match: {
    title: string;
    sub: string;
    page: string;
    params: Row;
    score: number;
  }[] = [];
  const terms = normalize(query).trim().split(/\s+/);
  const found = new Set<string>();
  for (const item of readyForSearch) {
    const { page, title, focus, level, slot, name, keywords, text } = item;
    if (
      !ready.value &&
      (focus === "primary-roster" ||
        (!globalPages.has(page) && page !== "today"))
    )
      continue;
    let score = 0;
    if (!q) {
      const n = common.indexOf(title);
      if (n < 0) continue;
      score = common.length - n;
    } else if (name === q) score = 100;
    else if (name.startsWith(q)) score = 94;
    else if (name.includes(q)) score = 89;
    else if (keywords.includes(q)) score = 83;
    else if (terms.every((t) => text.includes(t))) score = 75;
    else if (
      q.length >= 3 &&
      keywords.some((t) => t.length >= 2 && q.includes(t))
    )
      score = 20;
    if (score === 0 || found.has(title)) continue;
    found.add(title);
    const route =
      page === "people" && focus
        ? shortcuts.find((r) => r.focus === focus)
        : undefined;
    const kind = contactFilter(route, q) ?? "private";
    match.push({
      title,
      sub: route
        ? kind === "member"
          ? "选择群成员"
          : kind === "group"
            ? "选择群聊"
            : kind === ""
              ? "选择用户或群聊"
              : "选择用户"
        : titles[page] === title
          ? "打开页面"
          : titles[page] || "设置",
      page,
      score,
      params: {
        focus,
        level,
        ...(route ? { tab: route.tab, kind, action: title } : {}),
        ...(slot ? { slot } : {}),
        ...(focus === "model-prices" ? { prices: true } : {}),
      },
    });
  }

  return match.sort((a, b) => b.score - a.score);
}
