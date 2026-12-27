<script setup lang="ts">
import { computed, ref, useId } from "vue";
import {
  BookHeart,
  CalendarHeart,
  ChevronDown,
  MessagesSquare,
  Palette,
  SlidersHorizontal,
} from "@lucide/vue";
import type { Row } from "../state";
import { modelPolicy } from "../modelPolicy";
import RangeField from "../ui/RangeField.vue";
import SettingsHeading from "./SettingsHeading.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{
  defaults: Row;
  form: Row;
  section: "memory" | "life";
  data: Row;
}>();

const probe = computed(() => props.data.memory || {});
const connected = computed(() => probe.value.status === "connected");
const connectionLabels: Record<string, string> = {
  connected: "已连接",
  disabled: "当前已关闭",
  missing: "未安装",
  unauthorized: "暂未开放",
  incompatible: "版本不匹配",
  unavailable: "暂不可用",
};
const memoryHint = computed(() => {
  if (!props.form.yunjian_enabled)
    return "关闭后暂停记忆召回、待办跟进与生活事实同步，云栖仍可独立运行。";
  if (probe.value.status === "disabled")
    return "保存后再检查云笺连接。未连接时，云栖会跳过记忆联动。";
  if (!connected.value)
    return (
      (probe.value.message || "暂未连接云笺。") +
      " 可以先保留偏好，云栖会独立运行。"
    );
  if (!enabled("memory"))
    return "已保留联动设置。仅在单独开启云笺记忆的平台或会话中使用。";
  if (props.form.memory_scope === "conversation")
    return "只参考这次私聊或本群里的记忆。其他会话里提到的饮品偏好不会带过来。";
  return (
    "和同一角色再聊到饮品时，可以记得对方改喝了无糖乌龙茶。" +
    (probe.value.same_user_cross_session
      ? "群聊只参考适合在本群提及的内容。"
      : "当前群聊仅使用本群的记忆。")
  );
});
const studyOptions = [
  { key: "expression", title: "表达学习", hint: "从对话里整理语气与句式。" },
  { key: "jargon", title: "黑话学习", hint: "结合上下文分辨圈内用语。" },
];
const limits = [
  {
    key: "sample_count",
    title: "每批对话",
    min: 3,
    max: 24,
    unit: "条",
    steps: [4, 8, 16, 24],
    hint: "群聊需至少两位发言者。",
  },
  {
    key: "interval",
    title: "最短学习间隔",
    min: 1,
    max: 1440,
    unit: "分钟",
    steps: [5, 15, 30, 60],
    hint: "同一会话多久可以再提炼一次。",
  },
  {
    key: "lifetime",
    title: "新条目有效期",
    min: 1,
    max: 730,
    unit: "天",
    steps: [7, 30, 90, 365],
    hint: "到期后不再用于回复。",
  },
  {
    key: "spacing",
    title: "表达使用间隔",
    min: 1,
    max: 30,
    unit: "轮",
    steps: [2, 5, 10, 20],
    hint: "控制表达重复频率，不限制黑话匹配。",
  },
];
const activities = [
  { key: "diary", title: "睡前整理日记", hint: "回顾当天已经完成的事。" },
  {
    key: "feeling",
    title: "活动后更新心情",
    hint: "让刚经历的事影响接下来的语气。",
  },
  { key: "project", title: "项目灵感", hint: "根据已有进展，想想下次做什么。" },
  {
    key: "analysis",
    title: "答后分析",
    hint: "按需提取约定、偏好和进度建议。",
  },
];
const expanded = ref(false);
const tuningId = useId();
const issue = computed<string>(() => {
  if (props.section !== "memory") return "";
  for (const { key, title, min, max } of limits) {
    const value = props.defaults.study[key];
    if (!Number.isInteger(value) || value < min || value > max)
      return (
        "请将「" + title + "」设为 " + min + " 到 " + max + " 之间的整数。"
      );
  }
  return "";
});
const showLimits = computed(() => expanded.value || !!issue.value);
defineExpose({ issue });

function enabled(key: string): boolean {
  return props.defaults.features.includes(key);
}
function customize() {
  if (props.defaults.preset !== "custom") {
    props.defaults.base_preset = props.defaults.preset;
    props.defaults.preset = "custom";
  }
}
function change(key: string, on: boolean) {
  if (key === "auto_plan") props.form.auto_plan = on;
  else if (key === "auto_draw" || key === "auto_space")
    props.defaults.creative[key] = on;
  else {
    if (enabled(key) === on) return;
    const order: string[] = props.data.role_defaults.features;
    const active: string[] = props.defaults.features;
    if (on) {
      const next = [...active, key];
      props.defaults.features = [
        ...order.filter((item) => next.includes(item)),
        ...next.filter((item) => !order.includes(item)),
      ];
    } else props.defaults.features = active.filter((item) => item !== key);
    if (!props.data.preset_features.includes(key)) return;
  }
  customize();
}
const review = computed(() => {
  if (!enabled("learning"))
    return "已暂停提炼和使用自动学到的词句。以下偏好会保留。";
  if (!props.defaults.study.expression && !props.defaults.study.jargon)
    return "两类学习都已关闭，暂时不会提炼新条目。";
  if (props.defaults.study.review === "manual")
    return "新词句先进入待审核列表，你可以选择采用、仅理解或拒绝。";
  return "每批会额外调用一次审核模型，拿不准的条目仍交给你。";
});
const planModel = computed(
  () =>
    modelPolicy(
      props.data,
      props.form.models,
      props.form.model_policy || {},
      "plan",
      true,
    ).primaryName,
);
</script>

<template>
  <div class="guide-features">
    <template v-if="section === 'memory'">
      <section class="feature-block">
        <SettingsHeading :icon="BookHeart" title="云笺记忆" tone="lilac">
          <span class="badge" :class="connected ? 'good' : 'quiet'"
            >{{ connectionLabels[probe.status] || "未连接"
            }}{{
              connected && probe.version ? " · " + probe.version : ""
            }}</span
          >
        </SettingsHeading>
        <div class="option-grid">
          <div class="option-cell">
            <strong>全局联动</strong>
            <Toggle v-model="form.yunjian_enabled" label="联动云笺记忆" />
            <small>全局控制云栖与云笺之间的读写。</small>
          </div>
          <div class="option-cell">
            <strong>默认参考记忆</strong>
            <Toggle
              :model-value="enabled('memory')"
              label="默认参考云笺记忆"
              @update:model-value="change('memory', $event)"
            />
            <small>默认允许角色参考相关记忆和待办。</small>
          </div>
        </div>
        <div class="choice-line">
          <strong>召回范围</strong>
          <div v-rail class="segmented" role="group" aria-label="召回范围">
            <UiButton
              v-for="(text, key) in {
                persona: '同人设跨会话',
                conversation: '当前私聊或群聊',
              }"
              :key="key"
              :aria-pressed="form.memory_scope === key"
              :class="{ active: form.memory_scope === key }"
              @click="form.memory_scope = key"
              >{{ text }}</UiButton
            >
          </div>
        </div>
        <p class="context-note" aria-live="polite">{{ memoryHint }}</p>
        <div class="option-cell">
          <strong>同步角色生活事实</strong>
          <Toggle label="同步角色生活事实" v-model="form.role_life_memory" />
          <small
            >把角色可分享的已完成活动、作品和日记中的事实写入云笺，私人素材留在云栖。<span
              v-if="
                form.role_life_memory &&
                connected &&
                probe.role_life_memory !== 'available'
              "
              class="warm-text"
              >{{
                probe.role_life_memory === "disabled"
                  ? "云笺暂未开放写入。"
                  : "当前版本未提供写入接口。"
              }}</span
            ></small
          >
        </div>
      </section>

      <section class="feature-block">
        <SettingsHeading
          :icon="MessagesSquare"
          title="表达与黑话"
          hint="积累足够的对话后调用模型提炼，可独立于云笺使用。"
        >
          <Toggle
            :model-value="enabled('learning')"
            label="提炼表达与黑话"
            @update:model-value="change('learning', $event)"
          />
        </SettingsHeading>
        <div class="option-grid">
          <div v-for="item in studyOptions" :key="item.key" class="option-cell">
            <strong>{{ item.title }}</strong>
            <Toggle :label="item.title" v-model="defaults.study[item.key]" />
            <small>{{ item.hint }}</small>
          </div>
        </div>
        <div class="choice-line">
          <strong>新条目审核</strong>
          <div v-rail class="segmented" role="group" aria-label="新条目审核">
            <UiButton
              v-for="(text, key) in {
                manual: '人工审核',
                model: '模型自动审核',
              }"
              :key="key"
              :aria-pressed="defaults.study.review === key"
              :class="{ active: defaults.study.review === key }"
              @click="defaults.study.review = key"
              >{{ text }}</UiButton
            >
          </div>
        </div>
        <p class="context-note" aria-live="polite">{{ review }}</p>
        <div>
          <UiButton
            class="tune-trigger"
            :aria-expanded="showLimits"
            :aria-controls="tuningId"
            :disabled="!!issue"
            @click="expanded = !showLimits"
          >
            <SlidersHorizontal /><strong>采样与频率</strong>
            <small v-if="!issue"
              >每批 {{ defaults.study.sample_count }} 条 · 间隔
              {{ defaults.study.interval }} 分钟</small
            >
            <small v-else class="danger-text">请先修正下面的数值</small>
            <ChevronDown class="arrow" />
          </UiButton>
          <div
            :id="tuningId"
            class="tuning"
            :class="{ open: showLimits }"
            :inert="!showLimits"
          >
            <div>
              <div class="option-grid limits">
                <div v-for="item in limits" :key="item.key" class="limit">
                  <strong>{{ item.title }}</strong>
                  <small>{{ item.hint }}</small>
                  <RangeField
                    :label="item.title"
                    :min="item.min"
                    :max="item.max"
                    :steps="item.steps"
                    :unit="item.unit"
                    v-model="defaults.study[item.key]"
                    required
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>
    </template>

    <template v-else>
      <section class="feature-block">
        <SettingsHeading
          :icon="CalendarHeart"
          title="日程与生活"
          hint="以下功能按需调用模型，可能产生额外用量。"
        />
        <div class="option-grid">
          <div class="option-cell">
            <strong>自动生成日程</strong>
            <Toggle
              label="自动生成日程"
              :model-value="form.auto_plan"
              @update:model-value="change('auto_plan', $event)"
            />
            <small>全局开关。按各角色的当地时间规划。</small>
          </div>
          <div class="option-cell">
            <strong>每日规划默认值</strong>
            <Toggle
              label="每日规划默认值"
              :model-value="enabled('planner')"
              @update:model-value="change('planner', $event)"
            />
            <small>已单独调整的平台会保留自己的选择。</small>
          </div>
        </div>
        <p class="context-note" aria-live="polite">
          <template v-if="!form.auto_plan"
            >已暂停所有角色的自动规划，保留各平台的偏好。</template
          >
          <template v-else-if="!enabled('planner')"
            >仅为单独开启每日规划的单平台角色生成日程。</template
          >
          <template v-else
            >角色默认按作息和兴趣规划每天的活动。全局日程模型为「{{
              planModel
            }}」。</template
          >
        </p>
        <div class="option-grid">
          <div v-for="item in activities" :key="item.key" class="option-cell">
            <strong>{{ item.title }}</strong>
            <Toggle
              :label="item.title"
              :model-value="enabled(item.key)"
              @update:model-value="change(item.key, $event)"
            />
            <small>{{ item.hint }}</small>
          </div>
        </div>
      </section>

      <section class="feature-block">
        <SettingsHeading :icon="Palette" title="绘图与空间" tone="peach" />
        <div class="option-cell">
          <strong>自主绘图</strong>
          <Toggle
            label="自主绘图"
            :model-value="defaults.creative.auto_draw"
            @update:model-value="change('auto_draw', $event)"
          />
          <small
            >为适合的活动绘制作品，需配置绘图服务，可能按张计费。允许主动联系时，角色也可能分享作品。</small
          >
        </div>
        <div class="option-grid">
          <div class="option-cell">
            <strong>允许空间动态发布</strong>
            <Toggle
              label="允许空间动态发布"
              :model-value="enabled('public_wall')"
              @update:model-value="change('public_wall', $event)"
            />
            <small>允许通过已配置的平台账号对外发布。</small>
          </div>
          <div class="option-cell">
            <strong>自主发表空间</strong>
            <Toggle
              label="自主发表空间"
              :model-value="defaults.creative.auto_space"
              :disabled="
                !enabled('public_wall') && !defaults.creative.auto_space
              "
              @update:model-value="change('auto_space', $event)"
            />
            <small>{{
              enabled("public_wall")
                ? "可为公开活动撰写并自动发布动态。"
                : "需先开启空间动态发布。"
            }}</small>
          </div>
        </div>
        <p
          v-if="defaults.creative.auto_space"
          class="context-note"
          :class="{ publishing: enabled('public_wall') }"
          aria-live="polite"
        >
          {{
            enabled("public_wall")
              ? "角色已配置可用的发布账号时，符合条件的活动可能直接发到空间。文案与配图可能产生额外费用。"
              : "已保留自主发表偏好。重新允许空间发布后，已配置账号的角色可自动发布动态。"
          }}
        </p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.guide-features {
  container: features / inline-size;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  color: var(--ink);
  font-size: 14px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.feature-block {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  background: var(--surface);
  border: 1px solid var(--line);
  padding: 18px;
  border-radius: 20px;
}
.guide-features .setting-title {
  border: 0;
  padding: 0;
}
.feature-block :deep(.setting-title .lead) {
  flex: 1;
}
.feature-block :deep(.setting-title .main h2) {
  font-size: 16px;
}
.option-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 24px;
}
.option-cell {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 9px;
  align-items: center;
  align-content: start;
}
.option-cell small {
  grid-column: 1/-1;
}
small,
.context-note {
  color: var(--muted);
  font-size: 13px;
  line-height: 1.55;
}
.choice-line {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.segmented {
  width: min(100%, 300px);
  overflow: clip;
}
.segmented button {
  white-space: normal;
  min-width: 0;
  padding-inline: 9px;
  font-size: 13px;
}
.context-note {
  margin: -4px 0 0;
  background: var(--tint);
  border-radius: 13px;
  padding: 10px 13px;
}
.context-note.publishing {
  color: var(--orange);
  background: var(--peach);
}
.tune-trigger {
  display: flex;
  align-items: center;
  width: 100%;
  gap: 8px;
  min-height: 36px;
  padding: 3px 0;
  color: var(--brand);
  text-align: left;
}
.tune-trigger svg {
  width: 16px;
  height: 16px;
  flex: none;
}
.tune-trigger small {
  margin-left: auto;
  font-weight: 450;
}
.tune-trigger .arrow {
  transition: transform 0.25s var(--ease-smooth);
}
.tune-trigger[aria-expanded="true"] .arrow {
  transform: rotate(180deg);
}
.tuning {
  display: grid;
  grid-template-rows: 0fr;
  visibility: hidden;
  transition:
    grid-template-rows 0.3s var(--ease-smooth),
    visibility 0s 0.3s;
}
.tuning.open {
  grid-template-rows: 1fr;
  visibility: visible;
  transition-delay: 0s;
}
.tuning > div {
  min-height: 0;
  overflow: hidden;
}
.limits {
  padding: 12px 3px 4px;
}
.limit {
  display: grid;
  gap: 6px;
  align-content: start;
}
@supports (grid-template-rows: subgrid) {
  .limit {
    grid-row: span 3;
    grid-template-rows: subgrid;
  }
}
@container features (max-width: 510px) {
  .feature-block {
    padding: 14px;
    gap: 13px;
  }
  .option-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 13px;
  }
  .choice-line {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
  }
  .segmented {
    width: 100%;
  }
  .segmented button {
    padding-inline: 5px;
  }
  .tune-trigger {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    row-gap: 1px;
  }
  .tune-trigger small {
    grid-row: 2;
    grid-column: 2;
    margin: 0;
    font-size: 12px;
  }
  .tune-trigger .arrow {
    grid-row: 1;
    grid-column: 3;
  }
}
@media (prefers-reduced-motion: reduce) {
  .tune-trigger .arrow,
  .tuning {
    transition: none;
  }
}
</style>
