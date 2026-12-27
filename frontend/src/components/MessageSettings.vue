<script setup lang="ts">
import { computed, ref } from "vue";
import { focus } from "../state";
import {
  MessagesSquare,
  ChevronsDown,
  MessageCircleHeart,
  Timer,
  ChevronDown,
  Image as ImageIcon,
  TextQuote,
  Waypoints,
} from "@lucide/vue";
import TempoSlider from "./TempoSlider.vue";
import MessagePreview from "./MessagePreview.vue";
import SourcePill from "../ui/SourcePill.vue";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import OutputField from "./OutputField.vue";
import Toggle from "./Toggle.vue";
import Tags from "./Tags.vue";
import {
  useOutput,
  messageRanges,
  messageIssue,
  media,
  modes,
  overflow,
  owners,
  interruption,
} from "../output";

const e = useOutput();
defineProps<{ embedded?: boolean; studio?: boolean }>();
const preview = ref<InstanceType<typeof MessagePreview>>();
const issue = computed(() => messageIssue(e.value));
const problematic = computed(() => {
  if (!issue.value) return "";
  return (
    Object.keys(messageRanges).find((key) =>
      messageIssue({ [key]: e.value[key] }),
    ) ||
    (e.value.low > e.value.high
      ? "low"
      : e.value.literals?.length > 48
        ? "literals"
        : "format_rule")
  );
});
const hidden = computed(() => {
  const key = problematic.value;
  return (
    (key === "limit" && !active.value) ||
    (key === "cps" && e.value.pace !== "typing") ||
    (key === "gap" && e.value.pace !== "fixed") ||
    (["low", "high"].includes(key) && e.value.pace === "fixed")
  );
});
function restoreHidden() {
  if (
    e.value.low > e.value.high &&
    ["low", "high"].includes(problematic.value)
  ) {
    e.reset("low");
    e.reset("high");
  } else e.reset(problematic.value);
}
const active = computed(() => !["off", "host"].includes(e.value.mode));
const previous = ref("hybrid");
function toggle(on: boolean) {
  if (!on && active.value) previous.value = e.value.mode;
  e.set("mode", on ? previous.value : "off");
}
</script>

<template>
  <section class="card rhythm" :class="{ embedded }" id="rhythm" tabindex="-1">
    <header class="row between wrap">
      <h2 class="row">
        <span class="mini-icon"><MessagesSquare /></span
        ><span>消息分段<span class="wide">与打字速度</span></span>
        <HelpTip
          text="第一条准备好后立即发出。滑块演示后续文字消息的发送间隔，适用于当前设置范围。"
        />
      </h2>
      <div class="row tight">
        <Toggle
          label="开启消息分段"
          :model-value="active"
          @update:model-value="toggle"
        />
      </div>
    </header>
    <div class="stage">
      <div class="knobs">
        <OutputField
          name="mode"
          title="分段方式"
          :options="modes"
          help="语义分段以空行为界。混合模式也会根据句意和标点拆分长回复。"
        />
        <div class="shortcuts" id="pace" tabindex="-1">
          <span class="pace-label">发送节奏</span>
          <div role="group" aria-label="发送节奏" class="speed-tabs" v-rail>
            <UiButton
              v-for="(label, key) in {
                typing: '模拟打字',
                random: '随机停顿',
                fixed: '固定间隔',
              }"
              :key="key"
              :aria-pressed="e.value.pace === key"
              @click="e.set('pace', key)"
              >{{ label }}</UiButton
            >
          </div>
          <SourcePill
            class="pace-source"
            :own="'pace' in e.draft"
            :parent="e.settings.parents.pace"
          />
          <ResetButton
            v-if="'pace' in e.draft"
            label="发送节奏"
            @reset="e.reset('pace')"
          />
        </div>
        <UiButton
          class="compact-preview"
          title="查看完整气泡预览"
          @click="preview?.open()"
        >
          <MessageCircleHeart /><strong>预览</strong>
          <span>{{ preview?.snippet }}</span>
          <small>{{ preview?.progress }}</small>
          <ChevronsDown />
        </UiButton>
        <TempoSlider
          v-if="active"
          name="limit"
          unit="条"
          from="一条说完"
          to="多条发送"
          :stops="[1, 2, 3, 5]"
        />
        <p v-else class="info" id="limit" tabindex="-1">
          {{
            e.value.mode === "host"
              ? "交由 AstrBot 分段。"
              : "当前保留整条回复。"
          }}
          <UiButton
            type="button"
            class="link"
            @click="
              toggle(true);
              focus('limit');
            "
            >启用云栖分段并调整每轮条数</UiButton
          >
        </p>
        <TempoSlider
          v-if="e.value.pace === 'typing'"
          name="cps"
          unit="字/秒"
          from="慢慢说"
          to="快一点"
          :stops="[8, 16, 24, 36]"
        />
        <TempoSlider
          v-if="e.value.pace === 'fixed'"
          name="gap"
          unit="秒"
          from="连续发送"
          to="稍作停顿"
          :stops="[0.5, 1, 2]"
        />
        <TempoSlider
          v-else
          name="low"
          unit="秒"
          from="不等待"
          to="最长 12 秒"
        />
        <TempoSlider
          v-if="e.value.pace !== 'typing'"
          name="max_delay"
          unit="秒"
          from="立刻"
          to="最多 15 秒"
          :stops="[1, 3, 5]"
        />
        <p
          v-if="
            e.value.pace === 'random' &&
            e.value.low !== (e.draft.low ?? e.settings.inherited.low)
          "
          class="warm-text"
        >
          原最短等待超过当前上限，暂按
          {{ e.value.low }} 秒执行。提高上限后会恢复原值。
        </p>
        <div class="danger-text row wrap" role="alert" v-if="issue">
          {{ issue }}
          <UiButton v-if="hidden" class="link" @click="restoreHidden"
            >恢复无效项</UiButton
          >
          <UiButton
            v-else
            class="link"
            @click="focus(problematic === 'high' ? 'low' : problematic)"
            >前往修改</UiButton
          >
        </div>
        <div class="info" v-else-if="e.value.owner === 'host'">
          回复仍交由 AstrBot 处理。
          <UiButton class="link" @click="focus('owner')"
            >调整回复处理方式</UiButton
          >
        </div>
      </div>
      <MessagePreview ref="preview" />
    </div>
  </section>
  <slot />
  <div class="more" :class="{ embedded }">
    <section class="card advanced-form" id="tempo-details" tabindex="-1">
      <h2 class="row" id="message-more" tabindex="-1">
        <span class="mini-icon"><Timer /></span>分段长度与节奏
      </h2>
      <div class="fields">
        <OutputField name="minimum" v-bind="messageRanges.minimum" unit="字" />
        <OutputField name="maximum" v-bind="messageRanges.maximum" unit="字" />
      </div>
      <div class="fields">
        <OutputField
          name="long_text"
          title="超长内容"
          :options="overflow"
          help="代码、公式和引用优先保留完整结构。超出条数的余文会合并发送。"
        />
        <OutputField
          v-if="e.value.pace === 'typing'"
          name="max_delay"
          v-bind="messageRanges.max_delay"
          unit="秒"
        />
      </div>
      <OutputField
        v-if="active"
        name="omit_period"
        title="省略单句末尾的句号"
        help="仅省略日常单句末尾的中文句号，保留引文和技术内容。"
      />
      <div class="fields" v-if="e.value.pace !== 'fixed'">
        <OutputField
          name="state_pace"
          title="随角色精力调整"
          help="精力较低时，回复节奏会稍慢。"
        />
        <OutputField name="media_pace" title="按媒体类型调整间隔" />
      </div>
    </section>
    <section class="card advanced-form media" id="lengths" tabindex="-1">
      <h2 class="row">
        <span class="mini-icon"><ImageIcon /></span>图片、表情与插话
      </h2>
      <div class="fields">
        <OutputField name="image" title="图片位置" :options="media" />
        <OutputField name="face" title="表情位置" :options="media" />
      </div>
      <OutputField
        name="interruption"
        title="收到新消息时"
        :options="interruption"
        help="群聊会结合发言人和引用关系判断是否打断。明确要求停止时，会取消后续消息。"
      />
      <OutputField
        name="literals"
        title="包含这些短语时不分段"
        help="按原文匹配，最多 48 项。"
      >
        <Tags
          label="不分段短语"
          :model-value="e.value.literals"
          @update:model-value="e.set('literals', $event)"
        />
      </OutputField>
    </section>
    <section class="card advanced-form" id="compat" tabindex="-1">
      <h2 class="row">
        <span class="mini-icon"><Waypoints /></span>回复处理与兼容
      </h2>
      <div class="fields">
        <OutputField
          name="owner"
          title="回复处理方式"
          :options="owners"
          help="自动兼容会优先沿用会话中已有的语音、流式或分段设置。"
        />
        <OutputField
          name="stream"
          title="流式回复"
          :options="{
            complete: '生成完整回复后再分段',
            host: '交给 AstrBot 处理',
          }"
        />
      </div>
      <div class="fields">
        <OutputField name="ttl" v-bind="messageRanges.ttl" unit="秒" />
        <OutputField
          name="format_enabled"
          title="生成前引导分段"
          help="使用语义分段时，提示角色以自然换行分隔完整消息，保留结构化内容。"
        />
      </div>
      <details id="formats" tabindex="-1">
        <summary>
          <TextQuote />分段提示词<small>{{
            e.value.format_enabled ? "已启用" : "未启用"
          }}</small
          ><ChevronDown />
        </summary>
        <OutputField name="format_rule" title="通用规则">
          <UiTextarea
            aria-label="分段通用规则"
            rows="5"
            maxlength="1800"
            :value="e.value.format_rule"
            @input="
              e.set('format_rule', ($event.target as HTMLTextAreaElement).value)
            "
          />
        </OutputField>
      </details>
    </section>
  </div>
</template>
<style scoped>
.rhythm {
  display: grid;
  gap: 16px;
  min-width: 0;
  container: rhythm / inline-size;
}
.rhythm.embedded,
.more.embedded > .card {
  background: transparent;
  border: 0;
  box-shadow: none;
  padding: 0;
}
.rhythm h2,
.more h2 {
  font-size: 18px;
  gap: 9px;
}
.mini-icon {
  width: 34px;
  height: 34px;
  border-radius: 12px;
  background: var(--mint);
  color: var(--ok);
}
.mini-icon svg {
  width: 19px;
}
.stage {
  display: grid;
  grid-template-columns: minmax(0, 1.47fr) minmax(314px, 1fr);
  gap: clamp(28px, 4.2cqi, 52px);
  align-items: start;
}
.knobs {
  display: grid;
  align-self: stretch;
  align-content: space-between;
  gap: 17px;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
}
.shortcuts,
.speed-tabs {
  display: flex;
  align-items: center;
  gap: 5px;
}
.pace-label {
  display: none;
  font-size: 14px;
  font-weight: 550;
}
.speed-tabs {
  padding: 4px;
  background: var(--subtle);
  border: 1px solid var(--line);
  border-radius: 999px;
  min-width: 0;
}
.speed-tabs button {
  border-radius: 999px;
  min-height: 31px;
  padding: 6px 15px;
  font-size: 13px;
  color: var(--muted);
}
.speed-tabs button[aria-pressed="true"],
.speed-tabs button:hover {
  color: var(--brand);
  font-weight: 620;
}
.speed-tabs button[aria-pressed="true"] {
  background: var(--surface);
}
.stage:has(.chat-preview details[open]) .knobs {
  align-self: start;
  gap: 26px;
}
.info {
  padding: 15px;
  background: var(--subtle);
  border-radius: 15px;
  color: var(--muted);
}
.danger-text {
  color: var(--red);
  font-size: 13px;
}
.more {
  container: more / inline-size;
  min-width: 0;
}
.more {
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1fr);
}
.media .mini-icon {
  color: var(--brand);
  background: var(--tint);
}
#compat .mini-icon {
  color: var(--lilac);
  background: var(--lilac-bg);
}
summary {
  cursor: pointer;
  min-height: 46px;
  list-style: none;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  font-size: 15px;
  font-weight: 620;
  border-radius: 11px;
}
summary::-webkit-details-marker {
  display: none;
}
summary svg {
  width: 18px;
  height: 18px;
  color: var(--brand);
  flex: none;
}
summary small {
  margin-left: auto;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 500;
}
summary svg:last-child {
  width: 16px;
  color: var(--muted);
  transition: rotate 0.28s var(--ease-smooth);
}
details[open] > summary > svg:last-child {
  rotate: 180deg;
}
summary:hover {
  color: var(--brand);
}
.advanced-form {
  display: grid;
  min-width: 0;
  gap: 15px;
  grid-template-columns: minmax(0, 1fr);
}
.advanced-form .fields {
  align-items: start;
}
.advanced-form .fields :deep(.output-field.line) {
  min-height: 38px;
  align-self: center;
}
.advanced-form textarea {
  min-height: 117px;
  resize: vertical;
}
.advanced-form details {
  padding: 4px 14px;
  border: 1px solid var(--line);
  background: var(--subtle);
  border-radius: 16px;
}
.advanced-form details[open] {
  padding-bottom: 13px;
}
@container more (max-width:726px) {
  .advanced-form .fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .advanced-form {
    gap: 12px;
  }
}
@container more (max-width:500px) {
  .more h2 {
    font-size: 16px;
  }
  summary {
    font-size: 14px;
    gap: 6px;
  }
  summary small {
    font-size: 12px;
  }
}
.compact-preview {
  display: none;
}
@container rhythm (max-width:740px) {
  .compact-preview {
    display: flex;
    align-items: center;
    gap: 6px;
    background: linear-gradient(
      110deg,
      color-mix(in srgb, var(--tint) 65%, var(--surface)),
      var(--subtle)
    );
    border-radius: 13px;
    min-width: 0;
    min-height: 38px;
    padding: 6px 9px;
    cursor: pointer;
    font-size: 12px;
    color: var(--brand);
    margin-block: -6px;
  }
  .compact-preview svg {
    flex: none;
    width: 15px;
    height: 15px;
  }
  .compact-preview > span {
    white-space: nowrap;
    text-overflow: ellipsis;
    min-width: 0;
    flex: 1;
    text-align: left;
    overflow: hidden;
    color: var(--ink);
  }
  .compact-preview small {
    font-size: 12px;
    white-space: nowrap;
    color: var(--muted);
  }
  .compact-preview strong {
    flex: none;
    font-size: 12px;
  }
  .shortcuts {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
  }
  .pace-label {
    display: block;
  }
  .speed-tabs {
    grid-column: 1/-1;
    grid-row: 2;
  }
  .speed-tabs button {
    flex: 1;
  }
  .stage {
    grid-template-columns: minmax(0, 1fr);
    gap: 17px;
  }
  .knobs {
    align-content: start;
  }
}
@container rhythm (max-width:456px) {
  .rhythm h2 .wide {
    display: none;
  }
  .rhythm h2 {
    font-size: 16px;
    gap: 5px;
  }
  .mini-icon {
    width: 29px;
    height: 29px;
  }
  .shortcuts {
    gap: 3px;
  }
  .speed-tabs {
    flex: 1;
    gap: 2px;
    padding: 3px;
  }
  .speed-tabs button {
    flex: 1;
    min-height: 34px;
    padding: 5px 4px;
    font-size: 12.5px;
  }
  .knobs {
    gap: 18px;
  }
}
@container rhythm (max-width:287px) {
  .rhythm h2 .mini-icon {
    display: none;
  }
}
</style>
