<script setup lang="ts">
import { ref, watch, computed, nextTick } from "vue";
import {
  Search,
  ArrowUpRight,
  CornerDownLeft,
  ChevronRight,
} from "@lucide/vue";
import {
  state,
  ready,
  titles,
  go,
  api,
  worldTitle,
  current,
  type Row,
} from "../state";
import { modules } from "../labels";
import Sheet from "./Sheet.vue";
import Avatar from "./Avatar.vue";
const catalog = [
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
  ["privacy", "互动预设与角色能力", "轻量 自然 活跃 自定义 预设 模板 启用"],
  ["policy", "全局联系策略", "全局 群聊 频率 接话 主动", "", "global"],
  ["models", "重试与备选模型", "失败 次数 尝试 备选 后备 模型"],
  ["persona", "天气与节日", "地区 天气 城市 节假日 日历", "weather"],
  ["messages", "消息分段", "智能 语义 分段 句号 标点 拆分 气泡", "mode"],
  ["messages", "发送节奏", "间隔 速度 语速 文字 停顿", "pace"],
  ["messages", "插话与兼容", "打断 消息取消 流式 原生分段 接管", "compat"],
  ["messages", "分段提示词", "空行 格式 智能分段 场景", "formats"],
  ["speech", "语音服务", "TTS BreezeTTS 朗读 语音合成 试听", "voice"],
  ["speech", "语音概率", "主动语音 触发 几率 概率 冷却", "chance"],
  ["speech", "动态语调", "语气 轻笑 声音标签 试听", "tone"],
  ["speech", "语音勿扰", "夜间安静 禁用语音", "voice-rest"],
  ["defaults", "自动生成日程", "自动 日程 每日 零点 规划", "auto-plan"],
  ["persona", "日程生成设置", "预设 日程 生成 倾向 密度 作息", "plan-settings"],
  ["runtime", "禁止所有外发", "总开关 暂停", "runtime-outbound_guard"],
  ["runtime", "暂停额外模型调用", "后台 模型 调用", "runtime-background_guard"],
  ["defaults", "默认文字模型", "模型 文字 服务商", "model-text"],
  ["outreach", "发送状态", "没发 阻塞 主动 待处理"],
  ["policy", "开启主动消息", "外发 开关 投递", "delivery"],
  ["policy", "勿扰与联系时间", "安静 延后 频率 冷却 间隔", "quiet"],
  ["policy", "群聊接话", "读空气 接话 群聊 模型复核群话题 参与策略", "air"],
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
    "data",
    "导入关系资料",
    "旧资料 旧关系资料 迁入关系 导入资料 陪伴插件",
    "profile-import",
  ],
  [
    "people",
    "调整亲密度",
    "关系设置 关系阶段 关系分 熟悉度 信任 共同经历",
    "closeness",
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
    .filter(([k]) => !["host", "chat", "images", "text"].includes(k))
    .map(([k, title]) => [
      "models",
      title + "模型",
      k + " 服务商",
      "model-" + k,
    ]),
  ...Object.entries(titles).map(([k, v]) => [k, v, ""]),
];
const query = ref("");
const people = ref<Row[]>([]),
  index = ref(0);
const q = computed(() => query.value.trim().toLowerCase().replace(/\s/g, ""));
type Shortcut = {
  pattern: RegExp;
  page: string;
  title: string;
  focus?: string;
  tab?: string;
  kind?: string;
};
const shortcuts: Shortcut[] = [
  {
    pattern: /导入关系资料|导入资料|旧关系资料|旧资料|迁入关系|陪伴插件/,
    page: "data",
    title: "导入关系资料",
    focus: "profile-import",
    kind: "private",
  },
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
    pattern: /调整亲密度|亲密度|关系设置|关系阶段|关系分|熟悉度/,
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
    tab: "access",
    focus: "permission-mention",
  },
];
const target = computed(() => shortcuts.find((x) => x.pattern.test(q.value)));
let seq = 0;
watch(q, (s, _, clean) => {
  index.value = 0;
  people.value = [];
  const token = ++seq;
  if (!s || !ready.value) return;
  const route = target.value;
  const text = route ? s.replace(route.pattern, "").replace(/的$/, "") : s;
  if (!text) return;
  const timer = window.setTimeout(async () => {
    try {
      const { kind, tab } = route ?? {};
      const r = await api("people", { q: text, kind, limit: 8 }, true);
      if (token === seq)
        people.value = r.items.filter(
          (p: Row) =>
            p.kind !== "group" || !["address", "relation"].includes(tab || ""),
        );
    } catch {}
  }, 180);
  clean(() => clearTimeout(timer));
});
const items = computed(() => {
  const {
    page = "people",
    title: task = "查看资料",
    tab = "profile",
    focus,
  } = target.value ?? {};
  const match = people.value.map((p: Row) => ({
    title: p.label,
    sub: [p.group, p.adapter, task].filter(Boolean).join(" · "),
    page,
    person: p,
    params:
      page === "outreach"
        ? { contact: p.id }
        : page === "data"
          ? { focus, importContact: p }
          : { id: p.id, tab, focus },
  }));
  const found = new Set<string>();
  for (const [page, title, aliases, focus, level] of catalog) {
    if (!ready.value && focus === "profile-import") continue;
    if (
      !ready.value &&
      ![
        "binding",
        "defaults",
        "today",
        "data",
        "runtime",
        "messages",
        "speech",
        "memory",
        "settings",
        "models",
      ].includes(page)
    )
      continue;
    const text = (title + " " + aliases).toLowerCase();
    if (
      !q.value ||
      text.includes(q.value) ||
      text.split(" ").some((t) => t && q.value.includes(t))
    ) {
      if (found.has(title)) continue;
      found.add(title);
      match.push({
        title,
        sub: titles[page],
        page,
        person: undefined as any,
        params: {
          focus,
          tab:
            page === "people" && focus
              ? shortcuts.find((x) => x.focus === focus)?.tab
              : undefined,
          level,
        } as any,
      });
    }
  }
  return match.slice(0, 14);
});
function move(step: number) {
  index.value =
    (index.value + step + items.value.length) % Math.max(1, items.value.length);
  nextTick(() =>
    document
      .getElementById("option-" + index.value)
      ?.scrollIntoView({ block: "nearest" }),
  );
}
function enter(i = index.value) {
  const x = items.value[i];
  if (x) go(x.page, x.params);
}
function keys(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  if (!["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Enter") enter();
  else move(event.key === "ArrowDown" ? 1 : -1);
}
</script>
<template>
  <Sheet
    title="快速查找"
    :sub="worldTitle(current)"
    center
    @close="state.finder = false"
  >
    <div class="filter">
      <Search /><input
        data-focus
        v-model="query"
        placeholder="搜索设置、用户、群聊，或输入「昵称 亲密度」"
        maxlength="120"
        aria-label="搜索关键词"
        role="combobox"
        aria-controls="results"
        aria-expanded="true"
        :aria-activedescendant="items[index] ? 'option-' + index : undefined"
        @keydown="keys"
      /><CornerDownLeft />
    </div>
    <div id="results" role="listbox">
      <button
        class="choice row"
        v-for="(x, i) in items"
        :key="i"
        :id="'option-' + i"
        :class="{ selected: i === index }"
        @click="enter(i)"
        role="option"
        :aria-selected="i === index"
      >
        <Avatar
          v-if="x.person"
          :label="x.title"
          :group="x.person.kind === 'group'"
        /><ArrowUpRight v-else />
        <span class="grow"
          >{{ x.title }} <small>{{ x.sub }}</small></span
        ><ChevronRight />
      </button>
      <p class="empty" v-if="!items.length">
        没有匹配的入口，请试试名称、别名或功能关键词。
      </p>
    </div>
  </Sheet>
</template>
