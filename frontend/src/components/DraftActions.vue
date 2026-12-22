<script setup lang="ts">
import { Save, Undo2 } from "@lucide/vue";
import { state, type Row } from "../state";
import SaveDock from "./SaveDock.vue";
import ResetButton from "./ResetButton.vue";
defineProps<{
  draft: Row;
  revision: number;
  label?: string;
  invalid?: boolean;
  defaultsChanged?: boolean;
  defaultLabel?: string;
}>();
const emit = defineEmits<{ save: []; reset: []; defaults: [] }>();
</script>
<template>
  <div class="callout warn" v-if="draft.form.revision !== revision">
    设置已在其他地方更改，你的草稿仍在。<button
      class="link"
      @click="emit('reset')"
    >
      载入最新设置
    </button>
  </div>
  <div class="callout" v-else-if="draft.restored">
    已恢复未保存的草稿。<button class="link" @click="emit('reset')">
      放弃草稿
    </button>
  </div>
  <div v-if="$slots.default" class="row wrap"><slot /></div>
  <SaveDock>
    <ResetButton
      v-if="defaultsChanged"
      :label="defaultLabel || '当前设置'"
      :disabled="!!state.busy"
      @reset="emit('defaults')"
    />
    <button
      v-if="draft.dirty"
      type="button"
      class="secondary"
      :disabled="!draft.dirty || !!state.busy"
      title="撤销未保存的修改"
      aria-label="撤销未保存的修改"
      @click="emit('reset')"
    >
      <Undo2 />
    </button>
    <button
      type="button"
      class="primary"
      :disabled="
        !!state.busy ||
        invalid ||
        !draft.dirty ||
        draft.form.revision !== revision
      "
      @click="emit('save')"
    >
      <Save />{{ label || "保存设置" }}
    </button>
  </SaveDock>
</template>
