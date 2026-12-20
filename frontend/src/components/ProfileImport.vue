<script setup lang="ts">
import { computed, ref } from "vue";
import { Check, CircleCheck, ArrowRight } from "@lucide/vue";
import {
  action,
  api,
  current,
  go,
  ready,
  state,
  worldTitle,
  type Row,
} from "../state";
import Sheet from "./Sheet.vue";
import AudienceLabel from "./AudienceLabel.vue";
import AudiencePicker from "./AudiencePicker.vue";

const props = defineProps<{ initial?: Row }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const person = ref<Row | undefined>(
  props.initial?.kind === "private" ? props.initial : undefined,
);
const preview = ref<Row>();
const fields = ref<string[]>([]);
const verified = ref(false);
const completed = ref<number>();
const available = computed(
  () =>
    !!preview.value?.matched &&
    preview.value.fields?.length > 0 &&
    !!preview.value.stamp,
);
const allowed = computed(
  () =>
    !!person.value?.id &&
    person.value.kind === "private" &&
    completed.value === undefined &&
    ready.value &&
    !state.busy &&
    (!preview.value ||
      (available.value &&
        fields.value.length > 0 &&
        (!preview.value.manual || verified.value))),
);
function reset() {
  preview.value = undefined;
  fields.value = [];
  verified.value = false;
}
function choose(row?: Row) {
  if (state.busy) return;
  person.value = row;
  reset();
}
async function submit() {
  if (!allowed.value) return;
  const contact = person.value!.id;
  const snapshot = preview.value;
  const ok = await action(async () => {
    if (!snapshot) {
      preview.value = await api("profile_preview", { contact }, true);
      return;
    }
    const result = await api("profile_import", {
      contact,
      revision: snapshot.revision,
      stamp: snapshot.stamp,
      fields: [...fields.value],
      manual: !!snapshot.manual,
      confirm: true,
    });
    completed.value = result.updated;
    emit("saved");
  });
  if (!ok && snapshot) reset();
}
</script>
<template>
  <Sheet
    center
    title="导入关系资料"
    :sub="'旧陪伴插件 · 导入到 ' + worldTitle(current)"
    @close="emit('close')"
  >
    <div v-if="!person" class="stack tight">
      <AudiencePicker
        kind="private"
        placeholder="选择私聊用户"
        @change="choose"
      />
      <small
        >只补充该私聊缺少的称呼、关系名称或相处偏好，保留云栖已有设置。</small
      >
    </div>
    <div v-else class="row target softbox">
      <AudienceLabel :person="person" />
      <button
        v-if="completed === undefined"
        class="link"
        :disabled="!!state.busy"
        @click="choose()"
      >
        更换
      </button>
    </div>
    <div v-if="completed !== undefined" class="callout ok row" role="status">
      <CircleCheck />已备份本机数据，补充了 {{ completed }} 项资料。
    </div>
    <template v-else-if="preview">
      <p v-if="!available" class="callout" role="status">
        {{ preview.reason || "没有可补充的资料。" }}
      </p>
      <template v-else>
        <div class="stack tight">
          <h3>选择要补充的资料</h3>
          <label
            v-for="field in preview.fields"
            :key="field.key"
            class="check field-choice"
          >
            <input
              type="checkbox"
              v-model="fields"
              :value="field.key"
              :disabled="!!state.busy"
            />
            <span>{{ field.title }}</span>
          </label>
        </div>
        <div v-if="preview.manual" class="callout warn stack tight">
          <span>{{ preview.reason || "旧资料未记录对应的人设。" }}</span>
          <label class="check"
            ><input
              type="checkbox"
              v-model="verified"
              :disabled="!!state.busy"
            />我确认旧资料属于此私聊和人设「{{
              current?.persona_name || worldTitle(current)
            }}」</label
          >
        </div>
        <small v-else-if="preview.reason">{{ preview.reason }}</small>
      </template>
    </template>
    <template #footer>
      <button class="secondary" :disabled="!!state.busy" @click="emit('close')">
        {{ completed === undefined ? "取消" : "完成" }}
      </button>
      <button
        v-if="completed !== undefined"
        class="primary"
        @click="
          go('people', {
            id: person!.id,
            tab: fields.includes('relation')
              ? 'relation'
              : fields.includes('address')
                ? 'address'
                : 'profile',
          })
        "
      >
        查看资料<ArrowRight />
      </button>
      <button
        v-else-if="!preview || available"
        class="primary"
        :disabled="!allowed"
        @click="submit"
      >
        <Check v-if="preview" />{{
          !preview
            ? "检查可导入项"
            : fields.length
              ? "备份并导入 " + fields.length + " 项"
              : "备份并导入"
        }}
      </button>
      <button v-else class="primary" :disabled="!!state.busy" @click="choose()">
        另选用户
      </button>
    </template>
  </Sheet>
</template>
<style scoped>
.target {
  padding: 12px 16px;
}
.target :deep(small) {
  margin-top: 4px;
}
.field-choice {
  cursor: pointer;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--line);
}
.field-choice:has(:checked) {
  background: var(--soft);
  border-color: var(--focus);
}
</style>
