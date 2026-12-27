<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  shallowRef,
  watch,
} from "vue";
import {
  ChevronDown,
  Pause,
  SlidersHorizontal,
  Play,
  RotateCcw,
  Square,
} from "@lucide/vue";
import { api, current, message, Passed, state, worldTitle } from "../state";
import { messageIssue, useOutput } from "../output";
import RoleAvatar from "./RoleAvatar.vue";

const editor = useOutput();
const sample = ref(
  "刚给小茶杯画完速写。\n\n杯口那一圈淡蓝色的釉，比我想象中还要透亮。\n\n本来想把饼干也画进去，结果一不小心吃掉了。\n\n下次还是先画饼干吧！",
);
const energy = ref(65);
const stage = ref<HTMLElement>();
const steps = ref(0);
const playing = ref(false);
const paused = ref(false);
const original = sample.value;
let due = 0,
  remaining = 0;
const expanded = ref(true);
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
const keys = [
  "mode",
  "owner",
  "minimum",
  "maximum",
  "limit",
  "long_text",
  "literals",
  "omit_period",
  "pace",
  "gap",
  "low",
  "high",
  "max_delay",
  "cps",
  "state_pace",
];
const policy = computed(() =>
  Object.fromEntries(keys.map((k) => [k, editor.value[k]])),
);
const request = computed(() => ({
  policy: policy.value,
  energy: energy.value,
  sample: sample.value.trim(),
}));
const invalid = computed(() => {
  const p = policy.value;
  if (!request.value.sample) return "输入一段示例回复后，即可查看效果";
  return messageIssue(p);
});
type Part = { text: string; delay: number; note: string };
const parts = shallowRef<Part[]>([]);
const error = ref("");
const loading = ref(false);
// Retain the previous bubbles while dragging, and ignore late replies from older requests.
watch(
  [request, () => state.version],
  ([params], _, onCleanup) => {
    error.value = "";
    if (invalid.value) {
      loading.value = false;
      parts.value = [];
      return;
    }
    let current = true;
    loading.value = true;
    const check = window.setTimeout(async () => {
      try {
        const result = await api("output_preview", params, true);
        if (current) parts.value = result.parts;
      } catch (ex) {
        if (current && !(ex instanceof Passed)) {
          error.value = message(ex);
          parts.value = [];
        }
      } finally {
        if (current) loading.value = false;
      }
    }, 170);
    onCleanup(() => {
      current = false;
      window.clearTimeout(check);
    });
  },
  { immediate: true },
);
const duration = computed(() =>
  Number(parts.value.reduce((sum, p) => sum + p.delay, 0).toFixed(2)),
);
const description = computed(() => {
  const p = policy.value;
  if (p.owner === "host" || p.mode === "host")
    return "交由 AstrBot 处理，此处仅展示原文";
  if (p.mode === "off") return "已关闭云栖分段，保留原文";
  if (parts.value.some((v) => v.note)) return "已保护内容结构或命中不分段短语";
  if (p.limit === 1) return "每轮最多 1 条，余文合并发送";
  return (
    (p.pace === "fixed" ? "固定间隔" : "等待区间取中间值") +
    (p.owner === "proactive_only" ? " · 仅用于主动消息" : "")
  );
});
let timer = 0;
function stop() {
  window.clearTimeout(timer);
  playing.value = false;
  paused.value = false;
  steps.value = parts.value.length;
}
function syncScroll() {
  nextTick(() => {
    if (stage.value) stage.value.scrollTop = stage.value.scrollHeight;
  });
}
function advance() {
  steps.value++;
  const next = parts.value[steps.value];
  if (!next) playing.value = false;
  else {
    due = performance.now() + next.delay * 1000;
    timer = window.setTimeout(advance, next.delay * 1000);
  }
  syncScroll();
}
function togglePlayback() {
  if (!playing.value) {
    replay();
    return;
  }
  paused.value = !paused.value;
  if (paused.value) {
    remaining = Math.max(0, due - performance.now());
    window.clearTimeout(timer);
  } else {
    due = performance.now() + remaining;
    timer = window.setTimeout(advance, remaining);
  }
}
function replay() {
  stop();
  if (!expanded.value || !parts.value.length) return;
  steps.value = 0;
  if (reduced.matches || document.hidden) {
    steps.value = parts.value.length;
    nextTick(() => {
      if (stage.value) stage.value.scrollTop = 0;
    });
    return;
  }
  playing.value = true;
  advance();
}
// A narrow panel can follow the same preview without a second request or timer.
defineExpose({
  snippet: computed(
    () =>
      invalid.value ||
      error.value ||
      parts.value[Math.max(steps.value - 1, 0)]?.text ||
      "正在准备预览…",
  ),
  progress: computed(() =>
    parts.value.length
      ? `${Math.min(steps.value, parts.value.length)}/${parts.value.length} 条`
      : "",
  ),
  open() {
    expanded.value = true;
    nextTick(() => {
      stage.value?.focus({ preventScroll: true });
      stage.value?.closest("section")?.scrollIntoView({
        behavior: reduced.matches ? "instant" : "smooth",
        block: "center",
      });
    });
  },
});
watch(parts, replay);
watch(expanded, replay);
function slow() {
  if (reduced.matches) stop();
}
function visible() {
  if (document.hidden) stop();
}
reduced.addEventListener("change", slow);
document.addEventListener("visibilitychange", visible);
onBeforeUnmount(() => {
  window.clearTimeout(timer);
  reduced.removeEventListener("change", slow);
  document.removeEventListener("visibilitychange", visible);
});
</script>
<template>
  <section class="chat-preview" aria-label="分段预览">
    <header>
      <UiButton
        class="title"
        :aria-expanded="expanded"
        @click="expanded = !expanded"
      >
        <span class="signal" :class="{ pending: loading }"></span
        >实时预览<ChevronDown />
      </UiButton>
      <div class="metrics" role="status" v-if="parts.length">
        <b>{{ parts.length }} 条 · 间隔合计 {{ duration }} 秒</b>
      </div>
      <div class="playback" v-if="expanded && parts.length">
        <UiButton
          class="mini-play"
          :disabled="loading"
          @click="togglePlayback"
          :aria-label="!playing ? '重播' : paused ? '继续播放' : '暂停预览'"
        >
          <template v-if="!playing"><RotateCcw /><span>重播</span></template>
          <Play v-else-if="paused" /><Pause v-else />
        </UiButton>
        <UiButton
          v-if="playing"
          :disabled="loading"
          class="mini-play"
          title="显示全部"
          aria-label="显示全部"
          @click="stop"
          ><Square
        /></UiButton>
      </div>
    </header>
    <template v-if="expanded">
      <div class="device">
        <div class="from">
          <RoleAvatar
            :account="current?.avatar_key"
            :label="worldTitle(current)"
          /><b>{{ current ? worldTitle(current) : "角色" }}</b>
          <small>{{
            loading
              ? "试算中…"
              : paused
                ? "已暂停"
                : playing
                  ? "正在输入…"
                  : "预览"
          }}</small>
        </div>
        <div
          class="conversation"
          ref="stage"
          role="region"
          aria-label="消息预览内容"
          tabindex="0"
          :aria-busy="loading"
        >
          <p v-if="invalid || error" class="hint" role="status">
            {{ invalid || error }}
          </p>
          <p v-else-if="loading && !parts.length" class="hint">
            正在应用新节奏…
          </p>
          <p v-else-if="!parts.length" class="hint">
            没有可展示的文字，请换一段回复
          </p>
          <template v-else>
            <div v-if="sample === original" class="mine">
              杯子的速写画得怎么样啦？
            </div>
            <div
              class="talk"
              v-for="(part, i) in parts.slice(0, steps)"
              :key="i"
            >
              <div class="bubble">{{ part.text }}</div>
              <small v-if="i">+ {{ part.delay }} 秒</small>
            </div>
            <div class="typing" aria-label="正在输入" v-if="playing && !paused">
              <i /><i /><i />
            </div>
          </template>
        </div>
      </div>
      <details>
        <summary>
          <SlidersHorizontal />修改预览文字和精力<ChevronDown />
        </summary>
        <div class="stack tight">
          <label class="field"
            >示例回复
            <UiTextarea
              rows="4"
              v-model="sample"
              maxlength="1200"
              aria-label="预览文字"
            />
          </label>
          <label
            class="field"
            v-if="policy.state_pace && policy.pace !== 'fixed'"
          >
            参考精力 {{ energy
            }}<UiInput
              type="range"
              min="0"
              max="100"
              v-model.number="energy"
              aria-label="预览精力"
            />
          </label>
          <UiButton
            class="link"
            @click="energy = 65"
            v-if="energy !== 65 && policy.state_pace && policy.pace !== 'fixed'"
            ><RotateCcw />重置精力</UiButton
          >
          <small>仅在本机试算纯文字消息，不调用模型，不向会话发送。</small>
        </div>
      </details>
      <small class="hint-line" v-if="parts.length">{{ description }}</small>
    </template>
  </section>
</template>
<style scoped>
.chat-preview {
  display: grid;
  align-content: start;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-width: 0;
  padding: 13px clamp(13px, 1.4vw, 21px);
  container: preview / inline-size;
  border-radius: 20px;
  background:
    radial-gradient(
        circle at 4px 4px,
        color-mix(in srgb, var(--surface) 65%, transparent) 1.1px,
        transparent 1.2px
      )
      0 0/14px 14px,
    linear-gradient(135deg, var(--lilac-bg), var(--tint) 69%, var(--subtle));
  border: 1px solid color-mix(in srgb, var(--border) 65%, var(--lilac-bg));
}
header,
.from,
.title,
.mini-play,
.playback,
summary {
  display: flex;
  align-items: center;
}
header {
  gap: 8px;
  flex-wrap: wrap;
}
.title {
  font-weight: 650;
  gap: 6px;
  font-size: 14px;
  padding-block: 4px;
  white-space: nowrap;
}
.signal {
  width: 8px;
  height: 8px;
  background: var(--ok);
  box-shadow: 0 0 0 3px var(--mint);
  border-radius: 50%;
}
.signal.pending {
  background: var(--orange);
  box-shadow: 0 0 0 3px var(--peach);
}
.title svg,
summary svg:last-child {
  width: 14px;
  height: 14px;
  transition: rotate 0.28s var(--ease-smooth);
}
.title[aria-expanded="false"] svg {
  rotate: -90deg;
}
.playback {
  gap: 4px;
  margin-left: 0;
}
.metrics {
  font-size: 12px;
  color: var(--muted);
  margin-left: auto;
}
.metrics b {
  font-weight: 550;
  color: color-mix(in srgb, var(--ink) 26%, var(--muted));
}
.mini-play {
  gap: 4px;
  min-width: 31px;
  min-height: 31px;
  padding: 5px 7px;
  background: var(--surface);
  color: var(--brand);
  font-size: 12px;
  border-radius: 11px;
}
.mini-play:hover {
  background: var(--hover);
}
.mini-play svg {
  width: 14px;
  height: 14px;
}
.device {
  min-width: 0;
  position: relative;
  justify-self: center;
  width: min(94%, 318px);
  padding: 13px 9px 7px;
  border-radius: 26px;
  background: linear-gradient(160deg, var(--surface), var(--subtle));
  border: 4px solid var(--surface);
  box-shadow:
    0 9px 23px #7d366111,
    0 2px 6px #4921380a;
}
.device:before {
  content: "";
  position: absolute;
  left: 50%;
  top: 6px;
  translate: -50%;
  width: 51px;
  height: 4px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--muted) 35%, var(--surface));
}
.from {
  gap: 8px;
  padding: 6px 4px 9px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
}
.from b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.from small {
  margin-left: auto;
  white-space: nowrap;
  color: var(--muted);
  font-size: 11.5px;
}
.from :deep(.avatar) {
  width: 29px;
  height: 29px;
}
.conversation {
  display: flex;
  flex-direction: column;
  gap: 8px;
  height: 212px;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-color: var(--border) transparent;
  padding: 10px 5px 4px;
}
.mine {
  align-self: flex-end;
  border-radius: 14px 4px 14px 14px;
  background: var(--tint);
  color: var(--ink);
  font-size: 13px;
  padding: 8px 10px;
}
.talk {
  display: flex;
  align-items: flex-end;
  gap: 5px;
  animation: ui-arrive 0.28s var(--ease-smooth);
}
.talk small {
  white-space: nowrap;
  font-size: 10px;
  color: var(--muted);
}
.bubble,
.typing {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: var(--surface);
  border-radius: 4px 14px 14px 14px;
  padding: 8px 10px;
  font-size: 13px;
  box-shadow: var(--shadow);
  border: 1px solid color-mix(in srgb, var(--line) 55%, transparent);
  min-width: 0;
  max-width: 90%;
  line-height: 1.55;
}
.typing {
  display: flex;
  align-items: center;
  gap: 4px;
  width: fit-content;
  min-height: 30px;
}
.typing i {
  display: block;
  background: var(--berry);
  border-radius: 50%;
  height: 5px;
  width: 5px;
  animation: dot-rise 1s ease-in-out infinite;
}
.typing i:nth-child(2) {
  animation-delay: 0.12s;
}
.typing i:last-child {
  animation-delay: 0.24s;
}
@keyframes dot-rise {
  0%,
  60%,
  100% {
    translate: 0;
  }
  30% {
    translate: 0 -3px;
  }
}
.hint {
  font-size: 13px;
  align-self: center;
  text-align: center;
  margin: auto 3px;
  color: var(--muted);
}
.hint-line {
  font-size: 11.5px;
  text-align: center;
  color: color-mix(in srgb, var(--ink) 22%, var(--muted));
  margin-top: -5px;
}
details {
  min-width: 0;
}
summary {
  cursor: pointer;
  gap: 6px;
  list-style: none;
  font-size: 12px;
  color: var(--brand);
  font-weight: 600;
  justify-content: center;
  padding: 4px 0;
}
summary::-webkit-details-marker {
  display: none;
}
summary svg:first-child {
  width: 14px;
  height: 14px;
}
details[open] summary svg:last-child {
  rotate: 180deg;
}
details .stack {
  padding: 13px;
  margin: 8px 0 0;
  background: var(--surface);
  border-radius: 14px;
}
details label {
  font-size: 13px;
}
@container preview (max-width:328px) {
  .device {
    width: 100%;
  }
  .metrics {
    font-size: 11px;
  }
  .mini-play span {
    display: none;
  }
  .title {
    font-size: 13px;
  }
  .title svg {
    display: none;
  }
  header {
    gap: 5px;
  }
}
@container preview (max-width:274px) {
  .metrics {
    order: 3;
    width: 100%;
  }
  .playback {
    margin-left: auto;
  }
  .conversation {
    height: 174px;
  }
}
@media (max-width: 760px) {
  .conversation {
    height: 183px;
  }
}
</style>
