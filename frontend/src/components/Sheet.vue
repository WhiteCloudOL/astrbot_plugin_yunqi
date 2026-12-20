<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, nextTick } from "vue";
import { X, LoaderCircle } from "@lucide/vue";
import { state } from "../state";
import NoticeToast from "./NoticeToast.vue";
const props = defineProps<{
  title: string;
  sub?: string;
  wide?: boolean;
  center?: boolean;
  busy?: boolean;
}>();
const emit = defineEmits<{ close: [] }>();
const el = ref<HTMLDialogElement>();
const body = ref<HTMLElement>();
const previous = document.activeElement as HTMLElement | null;
function close() {
  if (!props.busy && !state.busy) emit("close");
}
onMounted(() => {
  state.alert = "";
  el.value?.showModal();
  document.body.classList.add("locked");
  nextTick(() =>
    body.value?.querySelector<HTMLElement>("[data-focus]")?.focus(),
  );
});
onBeforeUnmount(() => {
  el.value?.close();
  if (!document.querySelector("dialog[open]"))
    document.body.classList.remove("locked");
  state.alert = "";
  previous?.focus({ preventScroll: true });
});
</script>
<template>
  <Teleport to="body">
    <dialog
      ref="el"
      :class="['sheet', { wide, center }]"
      :aria-label="title"
      @cancel.prevent="close"
      @click.self="close"
    >
      <section class="surface">
        <header class="row between">
          <div>
            <h2>{{ title }}</h2>
            <p v-if="sub">{{ sub }}</p>
          </div>
          <button class="icon" aria-label="关闭" @click="close"><X /></button>
        </header>
        <div ref="body" class="sheet-body stack">
          <slot />
        </div>
        <footer v-if="$slots.footer" class="row wrap end">
          <LoaderCircle v-if="busy || state.busy" class="spin" /><slot
            name="footer"
          />
        </footer>
      </section>
      <NoticeToast dialog />
    </dialog>
  </Teleport>
</template>
