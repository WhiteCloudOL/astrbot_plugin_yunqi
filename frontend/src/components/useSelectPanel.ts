import { nextTick, onBeforeUnmount, ref, shallowRef } from "vue";

export function useSelectPanel(detailed: () => boolean, focus: () => void) {
  const trigger = ref<HTMLButtonElement>();
  const panel = ref<HTMLElement>();
  const host = shallowRef<HTMLElement>();
  const open = ref(false);
  let frame = 0;
  let observer: ResizeObserver | undefined;
  let visibility: IntersectionObserver | undefined;
  function place() {
    const menu = panel.value;
    const button = trigger.value;
    if (!open.value || !menu || !button) return;
    const r = button.getBoundingClientRect();
    const viewport = window.visualViewport;
    const x = viewport?.offsetLeft ?? 0;
    const y = viewport?.offsetTop ?? 0;
    const height = viewport?.height ?? innerHeight;
    const width = viewport?.width ?? document.documentElement.clientWidth;
    const margin = 10;
    const below = y + height - r.bottom;
    const above = r.top - y;
    if (
      r.width === 0 ||
      r.height === 0 ||
      r.right <= x ||
      r.left >= x + width
    ) {
      hide(false);
      return;
    }
    const upward = below < (detailed() ? 270 : 185) && above > below;
    const available = (upward ? above : below) - margin - 6;
    const w = Math.min(
      width - 2 * margin,
      Math.max(r.width, detailed() ? 294 : 192),
    );
    const limit = Math.min(352, Math.max(144, available), height - 2 * margin);
    menu.style.width = w + "px";
    menu.style.maxHeight = limit + "px";
    menu.style.left =
      Math.max(x + margin, Math.min(x + width - w - margin, r.left)) + "px";
    const h = menu.offsetHeight;
    menu.style.top =
      Math.max(
        y + margin,
        Math.min(
          y + height - h - margin,
          upward ? r.top - 6 - h : r.bottom + 6,
        ),
      ) + "px";
  }

  function layout(e?: Event) {
    if (
      frame ||
      !open.value ||
      (e?.target instanceof Node && panel.value?.contains(e.target))
    )
      return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      place();
    });
  }

  function outside(e: Event) {
    if (
      !panel.value?.contains(e.target as Node) &&
      !trigger.value?.contains(e.target as Node)
    )
      hide(false);
  }

  function hide(focus = true) {
    if (!open.value) return;
    open.value = false;
    observer?.disconnect();
    visibility?.disconnect();
    cancelAnimationFrame(frame);
    frame = 0;
    if (panel.value?.isConnected) panel.value.hidePopover?.();
    document.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("focusin", outside, true);
    document.removeEventListener("scroll", layout, true);
    window.removeEventListener("resize", layout);
    window.visualViewport?.removeEventListener("resize", layout);
    window.visualViewport?.removeEventListener("scroll", layout);
    if (focus) trigger.value?.focus({ preventScroll: true });
  }

  async function show() {
    const button = trigger.value;
    if (open.value || !button || button.matches(":disabled")) return;
    // Stay inside native modal dialogs. The rest of the document is inert there.
    host.value = button.closest("dialog[open]") ?? document.body;
    open.value = true;
    await nextTick();
    if (!panel.value?.isConnected || !open.value) return;
    panel.value.showPopover?.();
    place();
    if (!open.value) return;
    focus();
    observer = new ResizeObserver(() => layout());
    observer.observe(button);
    observer.observe(panel.value);
    visibility = new IntersectionObserver(([entry]) => {
      if (entry && !entry.isIntersecting) hide(false);
    });
    visibility.observe(button);
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("focusin", outside, true);
    document.addEventListener("scroll", layout, true);
    window.addEventListener("resize", layout);
    window.visualViewport?.addEventListener("resize", layout);
    window.visualViewport?.addEventListener("scroll", layout);
  }

  onBeforeUnmount(() => hide(false));
  return { trigger, panel, host, open, show, hide, place };
}
