type Item = { value: string; title: string; keywords: string; group: string };
function group(group: string, items: [string, string, string][]): Item[] {
  return items.map(([value, title, keywords]) => ({
    value,
    title,
    keywords,
    group,
  }));
}

export const creativeTargets: Record<"drawing" | "space", Item[]> = {
  drawing: [
    ...group("服务与出图", [
      ["image-base", "绘图服务地址", "绘图接口 API URL"],
      ["image-secret", "绘图服务密钥", "凭证 Key Token"],
      ["drawing-main", "绘图主模型", "图片生成 模型"],
      ["drawing-fallback", "绘图备选模型", "后备 降级"],
      ["drawing-attempts", "绘图失败重试", "尝试次数"],
      ["image-size", "尺寸与画幅", "横图 竖图 方形 比例"],
      ["image-quality", "出图质量", "清晰度"],
      ["image-format", "输出格式", "PNG JPG WebP"],
      ["image-response", "返回方式", "URL Base64"],
      ["image-background", "图片背景", "透明"],
      ["image-count", "每次张数", "生成数量"],
      ["drawing-advanced", "绘图高级设置", "超时 生成路径 编辑路径 多张参考图"],
      ["drawing-check", "检查绘图服务", "检查配置 自检"],
    ]),
    ...group("绘图与形象", [
      ["draw-auto", "自主发起绘图", "自动绘图 允许绘图"],
      ["draw-request", "按要求绘图", "请求绘图 聊天绘图"],
      ["draw-daily", "每日自主绘图上限", "主动 次数"],
      ["self-prompt", "自我形象提示词", "人物画风 外貌"],
      ["self-reference", "自我参考图", "绘图参考图 立绘"],
      ["scene-presets", "场景预设", "画面提示词 参考图"],
    ]),
    ...group("额度与用量", [
      ["draw-meter", "今日绘图", "绘图统计 用量"],
      ["draw-global-quota", "全局绘图额度", "合计次数 自主 按要求"],
      ["draw-session-quota", "会话默认绘图额度", "私聊 群聊 平台默认 单独上限"],
      [
        "draw-session-auto",
        "会话自主绘图上限",
        "draw_auto_limit 自动画图 每日次数",
      ],
      [
        "draw-session-requested",
        "会话按要求绘图上限",
        "draw_requested_limit 请求 受邀 每日次数",
      ],
    ]),
  ],
  space: [
    ...group("账号与发布", [
      ["space-account", "QQ 空间发布账号", "绑定 机器人 SnowLuma"],
      ["space-enabled", "启用空间发布", "空间总开关 动态"],
      ["space-auto", "自主发表空间", "自动发动态"],
      ["space-request", "按要求发表空间", "聊天请求 发布动态"],
      ["space-daily", "每日自主发布上限", "次数"],
      ["space-visibility", "动态可见范围", "好友 公开 仅自己"],
      ["space-image", "自主发布时配图", "图片 插图"],
      ["space-image-chance", "配图概率", "配图比例"],
    ]),
    ...group("定时主动发布", [
      ["space-timing", "定时主动发布", "定时动态"],
      ["space-days", "发布日", "每周 星期 周几"],
      ["space-hours", "发布时间段", "开始时间 结束时间 时间范围"],
    ]),
    ...group("读取与互动", [
      ["space-read-own", "我的空间评论", "定期读取"],
      ["space-read-friends", "好友动态与评论", "定期读取"],
      ["space-watch", "指定 QQ 的空间", "关注账号 读取名单"],
      ["space-interval", "读取间隔", "轮询 分钟"],
      ["space-reply", "自主互动", "只读 模型判断 评论 回复"],
      ["space-like", "互动方式", "好友动态 指定 QQ 自动点赞 只点赞 评论回复"],
      ["space-reply-chance", "互动概率", "触发回复"],
      [
        "space-reply-daily",
        "每日自主互动上限",
        "空间互动上限 限次 点赞 评论 回复",
      ],
    ]),
  ],
};
