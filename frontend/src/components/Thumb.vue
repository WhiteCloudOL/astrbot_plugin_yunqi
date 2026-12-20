<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from "vue";
import { ImageOff } from "@lucide/vue";
import { api } from "../state";
const props = defineProps<{ id: string; revision: number; alt?: string }>();
const host = ref<HTMLElement>(),
  src = ref(""),
  fail = ref(false);
let ob: IntersectionObserver,
  generation = 0,
  visible = false;
async function show() {
  const g = ++generation;
  src.value = "";
  fail.value = false;
  if (!visible || !props.id) return;
  try {
    const o = await api(
      "thumbnail",
      { id: props.id, revision: props.revision },
      true,
    );
    if (g === generation) src.value = o.src;
  } catch {
    if (g === generation) fail.value = true;
  }
}
watch(() => [props.id, props.revision], show);
onMounted(() => {
  ob = new IntersectionObserver(
    (v) => {
      if (v[0]?.isIntersecting) {
        visible = true;
        ob.disconnect();
        show();
      }
    },
    { rootMargin: "120px" },
  );
  ob.observe(host.value!);
});
onBeforeUnmount(() => {
  generation++;
  ob?.disconnect();
});
</script>
<template>
  <span class="thumb" ref="host"
    ><img
      v-if="src"
      :src="src"
      :alt="alt || '作品'"
      decoding="async" /><ImageOff v-else-if="fail" aria-label="素材不可用"
  /></span>
</template>
<style>
.thumb {
  display: grid;
  place-items: center;
  overflow: hidden;
  color: var(--muted);
}
.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.thumb.media-large img {
  max-height: 45dvh;
  object-fit: contain;
}
.tile .thumb {
  aspect-ratio: 4/3;
  background: var(--subtle);
}
</style>
