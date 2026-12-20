<script setup lang="ts">
import { usePlatformAvatar } from "../directory";
import Avatar from "./Avatar.vue";
const props = defineProps<{ account?: string; label: string }>();
const platform = usePlatformAvatar(() => props.account);
</script>
<template>
  <Avatar :label="label" :role="true" :image="platform.avatar" />
</template>
