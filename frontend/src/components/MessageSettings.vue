<script setup lang="ts">
import { computed, ref } from "vue";
import {
  MessagesSquare,
  Timer,
  Image as ImageIcon,
  TextQuote,
  Waypoints,
} from "@lucide/vue";
import ResetButton from "./ResetButton.vue";
import OutputField from "./OutputField.vue";
import Toggle from "./Toggle.vue";
import Tags from "./Tags.vue";
import { useOutput, media, modes } from "../output";

const e = useOutput();
const active = computed(() => !["off", "host"].includes(e.value.mode));
const previous = ref("hybrid");
const pacing = { typing: "按打字速度", random: "随机间隔", fixed: "固定间隔" };
const overflow = {
  keep: "保留全文",
  sentences: "按完整句子分段",
  paragraphs: "优先按自然段分段",
};
const owners = {
  auto: "自动兼容",
  unified: "由云栖统一发送",
  split_only: "仅由云栖分段",
  breeze: "普通回复交给 BreezeTTS",
  host: "交给 AstrBot",
  proactive_only: "仅处理主动消息",
};
const interruption = {
  smart: "智能判断",
  stop: "停止后续消息",
  finish: "继续当前回复",
};
function toggle(on: boolean) {
  if (!on && active.value) previous.value = e.value.mode;
  e.set("mode", on ? previous.value : "off");
}
</script>

<template>
  <div class="row between">
    <div class="row">
      <span class="mini-icon brand"><MessagesSquare /></span>
      <h3>消息分段</h3>
    </div>
    <div class="row tight">
      <Toggle
        label="开启消息分段"
        :model-value="active"
        @update:model-value="toggle"
      />
      <ResetButton
        label="消息分段"
        :disabled="!Object.hasOwn(e.draft, 'mode')"
        @reset="e.reset('mode')"
      />
    </div>
  </div>
  <OutputField
    name="mode"
    title="分段方式"
    :options="modes"
    help="语义分段以空行为界。混合模式也会根据句意和标点拆分长回复。"
  />
  <div v-if="active" class="fields">
    <OutputField
      name="limit"
      title="每轮最多发送"
      :min="1"
      :max="10"
      unit="条"
    />
    <OutputField
      name="pace"
      title="发送节奏"
      :options="pacing"
      help="第一条准备好后立即发出，后续消息按所选节奏发送。"
    />
  </div>
  <OutputField
    v-if="active"
    name="omit_period"
    title="省略单句末尾的句号"
    help="仅省略日常单句末尾的中文句号，保留引文和技术内容。"
  />

  <section id="rhythm" class="message-section stack" tabindex="-1">
    <h3 class="row"><Timer />间隔与速度</h3>
    <OutputField
      v-if="e.value.pace === 'fixed'"
      name="gap"
      title="固定间隔"
      :min="0"
      :max="12"
      :step="0.1"
      unit="秒"
    />
    <div v-else class="fields">
      <OutputField
        name="low"
        title="最短等待"
        :min="0"
        :max="12"
        :step="0.1"
        unit="秒"
      />
      <OutputField
        name="high"
        title="最长基础等待"
        :min="0"
        :max="12"
        :step="0.1"
        unit="秒"
      />
    </div>
    <p v-if="e.value.low > e.value.high" class="danger-text" role="alert">
      最短等待不能超过最长等待。
    </p>
    <div class="fields">
      <OutputField
        v-if="e.value.pace === 'typing'"
        name="cps"
        title="打字速度"
        :min="1"
        :max="180"
        unit="字/秒"
      />
      <OutputField
        name="max_delay"
        title="单次等待上限"
        :min="0"
        :max="15"
        :step="0.1"
        unit="秒"
      />
    </div>
    <template v-if="e.value.pace !== 'fixed'">
      <OutputField
        name="state_pace"
        title="随角色精力调整"
        help="精力较低时，回复节奏会稍慢。"
      />
      <OutputField name="media_pace" title="按媒体类型调整间隔" />
    </template>
  </section>
  <section id="lengths" class="message-section stack" tabindex="-1">
    <h3 class="row"><ImageIcon />长消息与图文</h3>
    <div class="fields">
      <OutputField
        name="minimum"
        title="最短分段"
        :min="1"
        :max="60"
        unit="字"
      />
      <OutputField
        name="maximum"
        title="每段建议上限"
        :min="60"
        :max="4000"
        unit="字"
      />
    </div>
    <OutputField
      name="long_text"
      title="超长内容"
      :options="overflow"
      help="代码、公式和引用优先保留完整结构。超出条数的余文会合并发送。"
    />
    <div class="fields">
      <OutputField name="image" title="图片位置" :options="media" />
      <OutputField name="face" title="表情位置" :options="media" />
    </div>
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
    <p v-if="e.value.literals.length > 48" class="danger-text" role="alert">
      最多设置 48 个不分段短语。
    </p>
  </section>
  <section id="formats" class="message-section stack" tabindex="-1">
    <h3 class="row"><TextQuote />分段规则</h3>
    <OutputField
      name="format_enabled"
      title="生成前引导分段"
      help="使用语义分段时，提示角色以自然换行分隔完整消息，保留结构化内容。"
    />
    <OutputField name="format_rule" title="通用规则">
      <textarea
        aria-label="分段通用规则"
        rows="5"
        maxlength="1800"
        :value="e.value.format_rule"
        @input="
          e.set('format_rule', ($event.target as HTMLTextAreaElement).value)
        "
      />
    </OutputField>
  </section>
  <section id="compat" class="message-section stack" tabindex="-1">
    <h3 class="row"><Waypoints />插话与兼容</h3>
    <OutputField
      name="interruption"
      title="收到新消息时"
      :options="interruption"
      help="群聊会结合发言人和引用关系判断是否打断。明确要求停止时，会取消后续消息。"
    />
    <OutputField
      name="ttl"
      title="排队与发送总时限"
      :min="15"
      :max="300"
      unit="秒"
    />
    <OutputField
      name="owner"
      title="回复处理方式"
      :options="owners"
      help="自动兼容会优先沿用会话中已有的语音、流式或分段设置。"
    />
    <OutputField
      name="stream"
      title="流式回复"
      :options="{ complete: '生成完整回复后再分段', host: '交给 AstrBot 处理' }"
    />
  </section>
</template>

<style scoped>
.message-section {
  display: grid;
  min-width: 0;
  border-top: 1px solid var(--line);
  padding-top: 23px;
  margin-top: 5px;
  gap: 17px;
}
.message-section h3 svg {
  color: var(--accent);
  width: 19px;
  height: 19px;
}
.message-section h3 {
  gap: 9px;
  margin-bottom: 2px;
}
.message-section textarea {
  min-height: 117px;
  resize: vertical;
}
.danger-text {
  color: var(--red);
  font-size: 0.86rem;
}
</style>
