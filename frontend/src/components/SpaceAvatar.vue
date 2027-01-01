<script setup lang="ts">
import { ref, watch } from "vue";
import Avatar from "./Avatar.vue";
const props = defineProps<{ qq: string; label: string }>();
const failed = ref(false);
watch(
  () => props.qq,
  () => (failed.value = false),
);
</script>
<template>
  <img
    v-if="!failed && /^[1-9][0-9]{4,11}$/.test(qq)"
    class="portrait"
    alt=""
    :src="'https://q1.qlogo.cn/g?b=qq&nk=' + qq + '&s=100'"
    referrerpolicy="no-referrer"
    loading="lazy"
    decoding="async"
    @error="failed = true"
  />
  <Avatar v-else class="portrait" :label="label" />
</template>
<style scoped>
.portrait {
  width: var(--portrait, 42px);
  height: var(--portrait, 42px);
  border-radius: 50%;
  flex: none;
  object-fit: cover;
  background-color: var(--subtle);
}
</style>
