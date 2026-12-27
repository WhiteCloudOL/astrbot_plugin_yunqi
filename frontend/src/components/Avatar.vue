<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Users } from "@lucide/vue";
const props = defineProps<{
  label?: string;
  group?: boolean;
  role?: boolean;
  image?: string;
}>();
const broken = ref(false);
watch(
  () => props.image,
  () => (broken.value = false),
);
const glyph = computed(
  () => Array.from((props.label || "栖").replace(/^[小阿](?=.)/, ""))[0],
);
const index = computed(() => (glyph.value.codePointAt(0) || 0) % 5);
</script>
<template>
  <span aria-hidden="true" :class="['avatar', 'tone-' + index, { role }]">
    <img
      v-if="role && (!image || broken)"
      class="cat-art"
      src="../assets/characters/avatar-xiaoqi.webp"
      alt=""
      decoding="async"
    />
    <img
      v-else-if="!broken && image?.startsWith('data:image/jpeg;base64,')"
      :src="image"
      alt=""
      decoding="async"
      loading="lazy"
      @error="broken = true"
    />
    <Users v-else-if="group" />
    <template v-else>{{ glyph }}</template>
  </span>
</template>
<style scoped>
.avatar img {
  width: 100%;
  height: 100%;
  border-radius: inherit;
  object-fit: cover;
}
</style>
