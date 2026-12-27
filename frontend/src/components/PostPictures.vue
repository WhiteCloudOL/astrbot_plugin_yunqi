<script setup lang="ts">
import { computed } from "vue";
import { ArrowLeft, ArrowRight, ImageOff, X } from "@lucide/vue";
import { type Row } from "../state";
import HelpTip from "./HelpTip.vue";
import Picker from "./Picker.vue";
import Thumb from "./Thumb.vue";

const props = defineProps<{
  pictures: Row[];
  qzone: boolean;
  shared: boolean;
  readonly?: boolean;
  warning?: string;
}>();
const emit = defineEmits<{ update: [rows: Row[]] }>();
const limit = computed(() => (props.qzone ? 9 : 1));
const byteCount = computed(() =>
  props.pictures.reduce((n, p) => n + (Number(p.size) || 0), 0),
);
function change(index: number, shift = 0) {
  const rows = [...props.pictures];
  const [item] = rows.splice(index, 1);
  if (shift) rows.splice(index + shift, 0, item);
  emit("update", rows);
}
function eligible(row: Row) {
  return (
    !row.contact &&
    (!props.shared || row.visibility === "public") &&
    !props.pictures.some((item) => item.id === row.id)
  );
}
</script>

<template>
  <section v-if="!readonly || pictures.length" class="stack tight">
    <div class="row wrap between">
      <span
        >配图
        <small
          >{{ pictures.length }}{{ readonly ? " 张" : " / " + limit }}</small
        >
        <HelpTip
          v-if="!readonly"
          :text="
            qzone
              ? '可选择作品库中允许公开使用的上传图片或生成图。云栖每篇最多添加 9 张，转为 PNG 后合计不超过 12 MiB。第一张是封面。'
              : shared
                ? '可从作品库中选择允许公开使用的图片。'
                : '可选择一张未绑定指定对象的作品，也可只发文字。'
          "
        />
      </span>
      <small v-if="qzone && byteCount"
        >{{ (byteCount / 1048576).toFixed(2) }} MiB / 12 MiB</small
      >
    </div>
    <ol class="post-grid" v-if="pictures.length">
      <li class="post-picture" v-for="(pic, i) in pictures" :key="pic.id">
        <Thumb
          v-if="pic.revision"
          :id="pic.id"
          :revision="pic.revision"
          :alt="pic.title || '动态配图'"
        />
        <div v-else class="post-missing"><ImageOff /></div>
        <small class="truncate" :title="pic.title"
          >{{ i + 1 }} · {{ pic.title || "配图不可用" }}</small
        >
        <div class="row" v-if="!readonly">
          <UiButton
            v-if="pictures.length > 1"
            type="button"
            class="icon"
            :aria-label="'前移第 ' + (i + 1) + ' 张配图'"
            title="前移"
            :disabled="i === 0"
            @click="change(i, -1)"
          >
            <ArrowLeft />
          </UiButton>
          <UiButton
            v-if="pictures.length > 1"
            type="button"
            class="icon"
            :aria-label="'后移第 ' + (i + 1) + ' 张配图'"
            title="后移"
            :disabled="i === pictures.length - 1"
            @click="change(i, 1)"
          >
            <ArrowRight />
          </UiButton>
          <UiButton
            type="button"
            class="icon danger-text"
            :aria-label="'移除第 ' + (i + 1) + ' 张配图'"
            title="移除配图"
            @click="change(i)"
          >
            <X />
          </UiButton>
        </div>
      </li>
    </ol>
    <Picker
      v-if="!readonly && pictures.length < limit"
      :key="pictures.length"
      op="works"
      :placeholder="
        shared ? '从可公开使用的作品中添加' : '从作品库添加（可选）'
      "
      :filter="eligible"
      @change="emit('update', [...pictures, $event])"
    >
      <template #option="{ item }">
        <Thumb
          class="post-option"
          :id="item.id"
          :revision="item.revision"
          :alt="item.title"
        />
        <span class="truncate grow">{{ item.title }}</span>
        <small>{{ item.width }} × {{ item.height }}</small>
      </template>
    </Picker>
    <p v-if="warning && !readonly" class="callout warn">{{ warning }}</p>
  </section>
</template>

<style scoped>
.post-grid {
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 116px), 1fr));
  gap: 10px;
  list-style: none;
}
.post-picture {
  min-width: 0;
  border: 1px solid var(--line);
  background: var(--subtle);
  border-radius: 12px;
  overflow: hidden;
}
.post-picture .thumb,
.post-missing {
  display: grid;
  place-items: center;
  aspect-ratio: 4/3;
  width: 100%;
  max-height: 220px;
}
.post-picture .thumb :deep(img) {
  object-fit: contain;
  min-height: 0;
}
.post-picture small {
  display: block;
  padding: 6px 9px;
}
.post-picture .row {
  justify-content: center;
  gap: 0;
}
.post-option {
  height: 40px;
  width: 48px;
  border-radius: 6px;
  flex: none;
}
</style>
