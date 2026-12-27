<script lang="ts">
let dismiss: (() => void) | undefined;
</script>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, shallowRef, useId } from "vue";
import { CircleHelp } from "@lucide/vue";

defineProps<{ label?: string; text?: string }>();
const id = useId();
const trigger = shallowRef<HTMLButtonElement>();
const tip = shallowRef<HTMLElement>();
const portal = shallowRef<HTMLElement>();
const open = ref(false);
let pinned = false;
let timer = 0;
let frame = 0;
let listeners: AbortController | undefined;
let observer: ResizeObserver | undefined;
function hide() {
  window.clearTimeout(timer);
  window.cancelAnimationFrame(frame);
  frame = 0;
  listeners?.abort();
  observer?.disconnect();
  if (dismiss === hide) dismiss = undefined;
  pinned = false;
  open.value = false;
}
function place() {
  frame = 0;
  if (!tip.value || !trigger.value) return;
  const box = trigger.value.getBoundingClientRect();
  const view = window.visualViewport;
  const left = (view?.offsetLeft || 0) + 10;
  const top = (view?.offsetTop || 0) + 10;
  const width = (view?.width || innerWidth) - 20;
  const bottom = top + (view?.height || innerHeight) - 20;
  if (box.top > bottom || box.bottom < top || !box.width) return hide();
  const panel = tip.value;
  const before = box.top - top - 7;
  const after = bottom - box.bottom - 7;
  panel.style.maxWidth = Math.max(1, Math.min(width, 330)) + "px";
  panel.style.maxHeight = Math.max(1, before, after) + "px";
  const x = box.left + (box.width - panel.offsetWidth) / 2;
  const above = before >= panel.offsetHeight || before > after;
  const y = above ? box.top - panel.offsetHeight - 7 : box.bottom + 7;
  panel.style.left =
    Math.max(left, Math.min(left + width - panel.offsetWidth, x)) + "px";
  panel.style.top =
    Math.max(top, Math.min(bottom - panel.offsetHeight, y)) + "px";
  panel.style.visibility = "visible";
}
function schedule() {
  if (!frame) frame = requestAnimationFrame(place);
}
function outside(e: Event) {
  const target = e.target as Node;
  if (!trigger.value?.contains(target) && !tip.value?.contains(target)) hide();
}
async function show() {
  window.clearTimeout(timer);
  if (open.value || !trigger.value) return;
  dismiss?.();
  dismiss = hide;
  // A modal dialog makes its sibling nodes inert. Keep its own tips inside it.
  portal.value = trigger.value.closest("dialog[open]") || document.body;
  open.value = true;
  await nextTick();
  if (
    !open.value ||
    !tip.value ||
    !trigger.value ||
    (listeners && !listeners.signal.aborted)
  )
    return;
  listeners = new AbortController();
  const opts = { signal: listeners.signal, capture: true };
  document.addEventListener("pointerdown", outside, opts);
  document.addEventListener("focusin", outside, opts);
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Escape" || e.isComposing) return;
      e.preventDefault();
      e.stopPropagation();
      hide();
    },
    opts,
  );
  document.addEventListener("scroll", schedule, opts);
  window.addEventListener("resize", schedule, opts);
  window.visualViewport?.addEventListener("resize", schedule, opts);
  window.visualViewport?.addEventListener("scroll", schedule, opts);
  if (typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(schedule);
    observer.observe(trigger.value);
    observer.observe(tip.value);
  }
  tip.value.showPopover?.();
  place();
}
function hover(event: PointerEvent) {
  if (event.pointerType === "touch" || open.value) return;
  window.clearTimeout(timer);
  timer = window.setTimeout(() => void show(), 160);
}
function toggle() {
  if (pinned) return hide();
  pinned = true;
  void show();
}
function leave() {
  if (!pinned && !trigger.value?.matches(":focus-visible")) {
    window.clearTimeout(timer);
    timer = window.setTimeout(hide, 150);
  }
}
onBeforeUnmount(hide);
</script>
<template>
  <UiButton
    type="button"
    class="help-trigger"
    ref="trigger"
    :aria-label="label || '查看帮助'"
    :aria-expanded="open"
    :aria-describedby="open ? id : undefined"
    @pointerenter="hover"
    @pointerleave="leave"
    @focus="trigger?.matches(':focus-visible') && show()"
    @blur="leave"
    @click.stop.prevent="toggle"
  >
    <CircleHelp aria-hidden="true" />
  </UiButton>
  <Teleport v-if="open && portal" :to="portal">
    <div
      ref="tip"
      :id="id"
      class="help-panel"
      role="tooltip"
      popover="manual"
      @pointerenter="show"
      @pointerleave="leave"
      @click.stop
    >
      <slot>{{ text }}</slot>
    </div>
  </Teleport>
</template>
<style scoped>
.help-trigger {
  display: inline-flex;
  flex: none;
  width: 24px;
  height: 24px;
  margin: -3px 0 -3px 3px;
  border-radius: 50%;
  vertical-align: middle;
  color: var(--muted);
}
.help-trigger svg {
  width: 16px;
  height: 16px;
}
.help-trigger:is(:hover, :focus-visible, [aria-expanded="true"]) {
  color: var(--accent);
  background: var(--soft);
}
.help-panel {
  position: fixed;
  z-index: 100;
  inset: auto;
  visibility: hidden;
  margin: 0;
  padding: 11px 14px;
  width: max-content;
  overflow: auto;
  overflow-wrap: anywhere;
  overscroll-behavior: contain;
  color: var(--ink);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 13px;
  box-shadow: 0 6px 24px -5px var(--shade);
  font-size: 14px;
  font-weight: 400;
  line-height: 1.65;
}
.help-panel :deep(p + p) {
  margin-top: 6px;
}
@media (pointer: coarse) {
  .help-trigger {
    width: 32px;
    height: 32px;
    margin-block: -5px;
  }
}
</style>
