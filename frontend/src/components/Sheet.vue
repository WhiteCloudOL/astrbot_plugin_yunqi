<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, nextTick } from "vue";
import { X } from "@lucide/vue";
import { state } from "../state";
import NoticeToast from "./NoticeToast.vue";
const props = defineProps<{
  title: string;
  sub?: string;
  wide?: boolean;
  studio?: boolean;
  center?: boolean;
  busy?: boolean;
}>();
const emit = defineEmits<{ close: [] }>();
const el = ref<HTMLDialogElement>();
const body = ref<HTMLElement>();
const previous = document.activeElement as HTMLElement | null;
const pending = computed(() => props.busy || !!state.busy);
function close() {
  if (!pending.value) emit("close");
}
onMounted(() => {
  state.alert = state.toast = "";
  el.value?.showModal();
  nextTick(() =>
    body.value
      ?.querySelector<HTMLElement>("[data-focus]")
      ?.focus({ preventScroll: true }),
  );
});
onBeforeUnmount(() => {
  el.value?.close();
  state.alert = "";
  if (previous?.isConnected && previous !== document.activeElement)
    previous.focus({ preventScroll: true });
});
</script>
<template>
  <Teleport to="body">
    <dialog
      ref="el"
      :class="['sheet', { wide, center, studio }]"
      :aria-label="title"
      @cancel.prevent="close"
      @click.self="close"
    >
      <section class="surface" :inert="state.saving" :aria-busy="state.saving">
        <header class="row between">
          <div>
            <h2>{{ title }}</h2>
            <p v-if="sub">{{ sub }}</p>
          </div>
          <UiButton
            class="icon"
            :busy="pending"
            :aria-label="pending ? '正在处理' : '关闭'"
            @click="close"
          >
            <X v-if="!pending" />
          </UiButton>
        </header>
        <div ref="body" class="sheet-body stack" tabindex="0">
          <slot />
        </div>
        <footer v-if="$slots.footer" class="row wrap end">
          <slot name="footer" />
        </footer>
      </section>
      <NoticeToast dialog />
    </dialog>
  </Teleport>
</template>
