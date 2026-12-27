<script setup lang="ts">
import { Trash2 } from "@lucide/vue";
import { state } from "../state";
import type { BatchRemoval } from "../batchRemove";
import Sheet from "./Sheet.vue";
defineProps<{ batch: BatchRemoval; noun: string; warning?: string }>();
</script>
<template>
  <div v-if="batch.selecting" class="row between wrap">
    <label class="check">
      <UiInput
        type="checkbox"
        :checked="batch.allSelected"
        :indeterminate="!!batch.count && !batch.allSelected"
        :disabled="!batch.canSelectAll"
        @change="batch.selectAll"
      />全选已加载
    </label>
    <div class="row wrap">
      <small>已选 {{ batch.count }}/{{ batch.max }}</small>
      <UiButton class="link" :disabled="!batch.count" @click="batch.clear">
        清空选择
      </UiButton>
      <UiButton
        class="destructive"
        :disabled="!batch.count || !!state.busy"
        @click="batch.confirming = true"
      >
        <Trash2 />删除所选
      </UiButton>
    </div>
  </div>
  <Sheet
    v-if="batch.confirming"
    :title="'删除所选' + noun"
    center
    @close="batch.confirming = false"
  >
    <p>将删除已选的 {{ batch.count }} 项。</p>
    <p v-if="warning" class="callout warn">{{ warning }}</p>
    <ul class="stack tight">
      <li v-for="row in batch.items.slice(0, 8)" :key="row.id" class="clamp">
        {{ row.title }}
      </li>
    </ul>
    <small v-if="batch.count > 8">另有 {{ batch.count - 8 }} 项</small>
    <template #footer>
      <UiButton class="secondary" @click="batch.confirming = false"
        >取消</UiButton
      >
      <UiButton
        class="destructive"
        :disabled="!!state.busy || !batch.count"
        @click="batch.remove"
      >
        <Trash2 />确认删除
      </UiButton>
    </template>
  </Sheet>
</template>
