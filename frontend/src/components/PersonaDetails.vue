<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Trash2 } from "@lucide/vue";
import { clone, type Row } from "../state";
import Sheet from "./Sheet.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import PersonaField from "./PersonaField.vue";
import ResetButton from "./ResetButton.vue";

const props = defineProps<{ config: Row; defaults: Row; saved: Row }>();
type Section = "anchors" | "templates" | "stages";
const titles = {
  anchors: "固定事项",
  templates: "关系预设",
  stages: "关系阶段",
};
const axes = { familiarity: "熟悉", trust: "信任", shared: "共同经历" };
const tones = { new: "初识", familiar: "熟悉", friend: "朋友", close: "亲近" };
const stageFields = {
  address: "称呼习惯",
  joke: "玩笑程度",
  initiative: "主动性",
  care: "关心方式",
  disclosure: "自我披露",
};
const section = ref<Section>();
const edit = ref<Row>({});
const base = ref<Row>({});
const controls = computed(() => ({ target: edit.value, base: base.value }));
const index = ref(-1),
  key = ref(""),
  adding = ref(false),
  remove = ref(false);
const original = ref<Row>({});
const previous = computed(
  () => props.config.stages[adding.value ? index.value : index.value - 1],
);
const next = computed(() => props.config.stages[index.value + 1]);
const bounds = computed(() => ({
  low: (previous.value?.start ?? -1) + 1,
  high: (next.value?.end ?? 101) - 1,
}));
const issue = computed(() => {
  if (remove.value) return "";
  const row = edit.value;
  if (section.value === "anchors") {
    if (!row.title.trim()) return "请填写事项名称。";
    if (!row.start || !row.end || row.start === row.end || !row.days.length)
      return "请设置有效时段和重复日期。";
  } else if (section.value === "templates") {
    if (!key.value.trim()) return "请填写关系名称。";
    if (adding.value && key.value in props.config.templates)
      return "请使用其他名称。";
    if (
      Object.keys(axes).some(
        (k) => !Number.isInteger(row[k]) || row[k] < 0 || row[k] > 100,
      )
    )
      return "各项分值应为 0 到 100 的整数。";
  } else if (section.value === "stages") {
    if (!row.name.trim()) return "请填写阶段名称。";
    if (
      !Number.isInteger(row.start) ||
      !Number.isInteger(row.end) ||
      row.start > row.end ||
      row.start < bounds.value.low ||
      row.end > bounds.value.high
    )
      return (
        "请将分值设在 " +
        bounds.value.low +
        " 到 " +
        bounds.value.high +
        " 之间。"
      );
    if (
      [row.rise, row.fall].some((n) => !Number.isInteger(n) || n < 0 || n > 20)
    )
      return "缓冲分应为 0 到 20 的整数。";
    if (
      row.topics.length > 48 ||
      row.topics.some((v: string) => v.length > 120)
    )
      return "最多 48 个话题，每个不超过 120 字。";
  }
  return "";
});
const title = computed(() =>
  section.value
    ? (remove.value ? "移除" : adding.value ? "新增" : "编辑") +
      titles[section.value]
    : "",
);
function open(kind: Section, id?: number | string) {
  let record: Row, initial: Row;
  adding.value = id === undefined;
  key.value = typeof id === "string" ? id : "";
  index.value = typeof id === "number" ? id : -1;
  remove.value = false;
  const config = props.config;
  if (kind === "anchors") {
    if (adding.value && config.anchors.length >= 36) return;
    record = config.anchors[index.value] || {
      title: "",
      start: "09:00",
      end: "10:00",
      location: "",
      days: [1, 2, 3, 4, 5, 6, 7],
    };
    initial = record;
  } else if (kind === "templates") {
    if (adding.value && Object.keys(config.templates).length >= 24) return;
    initial = {
      template: key.value,
      familiarity: 0,
      trust: 0,
      shared: 0,
      locked: false,
    };
    record = config.templates[key.value] || initial;
  } else {
    const stages = config.stages;
    if (adding.value) {
      if (stages.length >= 20 || stages.at(-1).start >= 100) return;
      index.value = stages.length - 1;
      const last = stages[index.value];
      record = {
        ...last,
        name: "新阶段",
        key: "stage-" + Date.now().toString(36),
        start: Math.floor((last.start + 100) / 2) + 1,
        end: 100,
      };
      initial = record;
    } else {
      record = stages[index.value];
      const match = (s: Row) => s.key === record.key;
      initial = clone(
        props.defaults.stages.find(match) ||
          props.saved.stages.find(match) ||
          record,
      );
      // Built-in boundaries can conflict with a user's later split.
      if (
        !previous.value ||
        initial.start < bounds.value.low ||
        initial.start > bounds.value.high
      )
        initial.start = record.start;
      if (
        !next.value ||
        initial.end > bounds.value.high ||
        initial.end < bounds.value.low
      )
        initial.end = record.end;
      if (initial.start > initial.end) {
        initial.start = record.start;
        initial.end = record.end;
      }
    }
  }
  edit.value = clone(record);
  original.value = clone(record);
  base.value = clone(initial);
  section.value = kind;
}
function close() {
  if (remove.value) remove.value = false;
  else section.value = undefined;
}
function apply() {
  if (issue.value || !section.value) return;
  const group = props.config[section.value];
  const i = index.value;
  const record = edit.value;
  if (section.value === "anchors") {
    if (remove.value) group.splice(i, 1);
    else if (adding.value) group.push(record);
    else group[i] = record;
  } else if (section.value === "templates") {
    if (remove.value) delete group[key.value];
    else group[key.value] = { ...record, template: key.value };
  } else if (remove.value) {
    if (group.length < 2) return;
    if (i) group[i - 1].end = group[i].end;
    else group[1].start = 0;
    group.splice(i, 1);
  } else {
    if (previous.value) previous.value.end = record.start - 1;
    if (next.value) next.value.start = record.end + 1;
    if (adding.value) group.push(record);
    else group[i] = record;
  }
  section.value = undefined;
}
watch(
  () => props.config,
  () => {
    section.value = undefined;
  },
);
defineExpose({ open });
</script>
<template>
  <Sheet
    v-if="section"
    center
    :wide="section === 'stages' && !remove"
    :title="title"
    @close="close"
  >
    <p v-if="remove" class="callout warn">
      {{
        section === "stages"
          ? "移除「" + original.name + "」并把分值范围合并到相邻阶段？"
          : "移除「" + (section === "templates" ? key : original.title) + "」？"
      }}
    </p>
    <template v-else>
      <div class="row between wrap">
        <small>{{
          section === "anchors"
            ? config.timezone
            : section === "templates"
              ? "用于设置关系起点"
              : "分值范围与相邻阶段一起调整"
        }}</small>
        <ResetButton
          group
          :disabled="JSON.stringify(edit) === JSON.stringify(base)"
          :label="section === 'anchors' ? '还原事项' : '恢复本组默认'"
          :title="
            section === 'anchors' ? '还原本次编辑前的内容' : '恢复本组默认设置'
          "
          @reset="edit = clone(base)"
        />
      </div>
      <template v-if="section === 'anchors'">
        <PersonaField
          v-bind="controls"
          name="title"
          title="事项名称"
          placeholder="固定事项"
          restore="还原事项名称"
        />
        <TimeWindowEditor
          mode="hours"
          v-model:start="edit.start"
          v-model:end="edit.end"
          v-model:days="edit.days"
          :tz="config.timezone"
        />
        <PersonaField
          v-bind="controls"
          name="location"
          title="地点"
          restore="还原地点"
        />
      </template>
      <template v-else-if="section === 'templates'">
        <label class="field"
          >关系名称<UiInput
            data-focus
            maxlength="120"
            v-model.trim="key"
            :readonly="!adding"
        /></label>
        <div class="fields three">
          <PersonaField
            v-for="(name, axis) in axes"
            :key="axis"
            v-bind="controls"
            :name="axis"
            :title="name"
            kind="number"
          />
        </div>
        <PersonaField
          v-bind="controls"
          name="locked"
          title="套用后锁定"
          kind="toggle"
        />
      </template>
      <template v-else>
        <div class="fields">
          <PersonaField v-bind="controls" name="name" title="阶段名称" />
          <PersonaField
            v-bind="controls"
            name="tone"
            title="语气"
            :options="tones"
          />
          <PersonaField
            v-bind="controls"
            name="start"
            title="起点"
            kind="number"
            :min="bounds.low"
            :max="edit.end"
            :disabled="!previous"
          />
          <PersonaField
            v-bind="controls"
            name="end"
            title="终点"
            kind="number"
            :min="edit.start"
            :max="bounds.high"
            :disabled="!next"
          />
        </div>
        <PersonaField
          v-bind="controls"
          name="style"
          title="态度与表达"
          kind="long"
        />
        <div class="fields">
          <PersonaField
            v-for="(name, field) in stageFields"
            :key="field"
            v-bind="controls"
            :name="field"
            :title="name"
          />
          <PersonaField
            v-bind="controls"
            name="contact"
            title="自发分享"
            :options="{
              normal: '遵循联系策略',
              shared: '只分享共同话题',
              never: '不主动分享',
            }"
            help="只影响自发分享，已约定事项按原规则执行。"
          />
        </div>
        <PersonaField
          v-bind="controls"
          name="topics"
          title="偏好话题"
          kind="tags"
        />
        <div class="fields">
          <PersonaField
            v-bind="controls"
            name="rise"
            title="进阶缓冲分"
            kind="number"
            :max="20"
          />
          <PersonaField
            v-bind="controls"
            name="fall"
            title="回落缓冲分"
            kind="number"
            :max="20"
          />
        </div>
        <PersonaField
          v-bind="controls"
          name="boundary"
          title="边界"
          kind="long"
        />
      </template>
      <p
        v-if="issue && (edit.title || key || section === 'stages')"
        class="danger-text"
        role="alert"
      >
        {{ issue }}
      </p>
    </template>
    <template #footer>
      <UiButton
        v-if="
          !adding &&
          !remove &&
          (section !== 'stages' || config.stages.length > 1)
        "
        class="link danger-text"
        @click="remove = true"
      >
        <Trash2 />移除
      </UiButton>
      <span class="grow" />
      <UiButton class="secondary" @click="close">取消</UiButton>
      <UiButton
        :class="remove ? 'destructive' : 'primary'"
        :disabled="!!issue"
        v-check-dates
        @click="apply"
      >
        {{ remove ? "确认移除" : "应用到草稿" }}
      </UiButton>
    </template>
  </Sheet>
</template>
