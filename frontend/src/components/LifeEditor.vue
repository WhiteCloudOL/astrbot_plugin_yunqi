<script setup lang="ts">
import HelpTip from "./HelpTip.vue";
import SearchSelect from "./SearchSelect.vue";
import AudiencePicker from "./AudiencePicker.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import { ref, computed } from "vue";
import { Save, Plus, Trash2, Sparkles, Unlock } from "@lucide/vue";
import {
  state,
  go,
  api,
  action,
  useDraft,
  pick,
  day,
  when,
  stamp,
  zoneName,
  type Row,
} from "../state";
import { status, noteKinds } from "../labels";
import Sheet from "./Sheet.vue";
import Tags from "./Tags.vue";
import Picker from "./Picker.vue";
import Toggle from "./Toggle.vue";
import DateField from "./DateField.vue";
const props = defineProps<{ entry: Row }>();
const emit = defineEmits<{
  close: [];
  saved: [date: string];
  task: [task: Row];
  next: [project: string];
}>();
const { type, date, item, project, moved } = props.entry;
const d = useDraft(),
  f = computed(() => d.form);
const start =
  date === day()
    ? Math.ceil((state.clock + 300) / 900) * 900
    : stamp(date + "T10:00");
const defaults: Record<string, Row> = {
  event: {
    title: "",
    start,
    end: start + 3600,
    project: project || "",
    depends_on: "",
    facts: "",
    status: date < day() ? "finished" : "planned",
    visibility: "character",
    locked: false,
    location: "",
    outfit: "",
    mood: "neutral",
    energy: 0,
    topic: "",
    importance: 50,
    share: false,
    image: false,
  },
  project: {
    title: "",
    state: "active",
    goal: "",
    next: "",
    progress: 0,
    skill: 0,
    resources: [],
    interests: [],
  },
  note: {
    kind: props.entry.kind || "diary",
    title: "",
    body: "",
    at: state.clock,
    expires_at: null,
    ref: "",
    location: "",
    activity: "",
  },
};
const names: Record<string, string> = {
  event: "日程",
  project: "兴趣项目",
  note: "生活记录",
};
const moods = {
  neutral: "平静",
  happy: "开心",
  mixed: "复杂",
  tired: "疲倦",
  sad: "低落",
};
const locked = !!item?.locked;
const finished =
  type === "event" &&
  (["finished", "cancelled"].includes(item?.status) ||
    (item?.status === "blocked" && item?.facts && item.end <= state.clock));
const remove = ref(false);
function reset(fresh = true) {
  const values = defaults[type];
  d.open(
    type +
      "/" +
      (item?.id || "new/" + JSON.stringify([date, project, props.entry.kind])),
    {
      ...values,
      ...(item
        ? pick({ ...item, expires_at: item.expires || null }, [
            "id",
            "revision",
            ...Object.keys(values),
          ])
        : {}),
    },
    fresh,
  );
  if (moved && !d.restored) {
    f.value.end = moved + (f.value.end - f.value.start);
    f.value.start = moved;
    f.value.status = "planned";
  }
}
reset(finished || locked);
const canSchedule = computed(
  () =>
    f.value.id &&
    type === "event" &&
    item.visibility !== "private" &&
    item.status !== "cancelled" &&
    !d.dirty,
);
function save() {
  return action(
    async () => {
      if (remove.value)
        await api("remove", {
          collection: "notes",
          ...pick(f.value, ["id", "revision"]),
          confirm: true,
        });
      else
        await api(
          type + "_save",
          locked ? { ...f.value, locked: false } : f.value,
        );
      d.discard();
      emit("saved", type === "event" ? day(f.value.start) : date);
    },
    remove.value
      ? "已删除记录"
      : locked
        ? "已解锁，请重新打开修改"
        : "保存成功",
  );
}
function schedule() {
  state.planSeed = { event: item };
  emit("close");
  state.newPlan = true;
}
function task(kind: string) {
  emit("task", {
    kind,
    ref: item.id,
    ...(kind === "reschedule" ? { date: item.start } : {}),
  });
}
</script>
<template>
  <Sheet
    :title="
      remove
        ? '删除记录'
        : finished
          ? '已结束的日程'
          : locked
            ? '锁定的日程'
            : (moved ? '移动' : item ? '编辑' : '新建') + names[type]
    "
    :sub="type === 'event' ? zoneName() : undefined"
    @close="emit('close')"
  >
    <div v-if="remove" class="callout warn">
      确定删除「{{ f.title }}」？删除后无法撤销。
    </div>
    <template v-else>
      <div class="callout" v-if="d.restored">
        已保留未保存的内容。<UiButton class="link" @click="reset()">
          重新加载
        </UiButton>
      </div>
      <div v-if="finished || locked" class="stack">
        <article class="softbox">
          <h3>{{ f.title }}</h3>
          <p>{{ when(f.start) }} – {{ when(f.end) }}</p>
          <p>{{ f.location }} {{ f.topic }}</p>
          <p v-if="f.facts">{{ f.facts }}</p>
        </article>
        <p v-if="locked && !finished">解锁后再进行更改。</p>
        <div class="row wrap" v-if="f.status === 'finished'">
          <UiButton class="secondary" @click="go('journal', { new: true })">
            补充日记
          </UiButton>
          <UiButton
            v-if="f.visibility !== 'private'"
            class="secondary"
            @click="task('feeling')"
          >
            <Sparkles />整理心情
          </UiButton>
          <UiButton
            class="secondary"
            v-if="f.visibility === 'public'"
            @click="go('works', { event: f.id, tab: 'moments', new: true })"
          >
            起草动态
          </UiButton>
        </div>
      </div>
      <template v-else>
        <label class="field" v-if="type === 'note'"
          >记录类型<SearchSelect
            v-model="f.kind"
            :disabled="!!item"
            label="记录类型"
            :options="noteKinds"
        /></label>
        <label class="field"
          >{{
            type === "event"
              ? "活动名称"
              : type === "project"
                ? "项目名称"
                : "标题"
          }}<UiInput data-focus v-model.trim="f.title" maxlength="120"
        /></label>
        <template v-if="type === 'event'">
          <TimeWindowEditor
            mode="range"
            v-model:start="f.start"
            v-model:end="f.end"
            :suggest="3600"
          />
          <div class="fields">
            <label class="field"
              >进展<SearchSelect
                v-model="f.status"
                label="进展"
                :options="{
                  planned: '计划中',
                  ongoing: status.ongoing,
                  blocked: status.blocked,
                  finished: status.finished,
                  cancelled: status.cancelled,
                }"
            /></label>
            <label class="field"
              >使用范围<SearchSelect
                v-model="f.visibility"
                @change="f.visibility === 'private' && (f.share = false)"
                label="使用范围"
                :options="{
                  character: '私聊可提及',
                  private: '仅内部',
                  public: '可公开',
                }"
            /></label>
          </div>
          <label class="field"
            >话题或内容<UiInput
              v-model="f.topic"
              maxlength="120"
              placeholder="用于关联兴趣和后续进展"
          /></label>
          <div class="field">
            所属项目<Picker
              v-model="f.project"
              op="projects"
              nullable
              placeholder="独立活动"
            />
          </div>
          <div class="field">
            前置活动<Picker
              v-model="f.depends_on"
              op="events"
              nullable
              placeholder="无依赖"
              :filter="(r) => r.id !== f.id && r.status !== 'cancelled'"
            />
          </div>
          <label class="field" v-if="f.status === 'finished' || f.facts"
            >活动结果<UiTextarea v-model="f.facts" maxlength="600" />
          </label>
          <div class="row between">
            锁定以避免自动改期<Toggle v-model="f.locked" label="锁定活动" />
          </div>
          <div class="row between" v-if="f.visibility !== 'private'">
            <div>
              完成后考虑分享<HelpTip
                text="活动完成时，若主动消息已开启，角色会结合对话、关系和联系许可决定是否分享。"
              />
            </div>
            <Toggle v-model="f.share" label="完成后考虑分享" />
          </div>
          <label class="check" v-if="f.visibility !== 'private'"
            ><UiInput
              type="checkbox"
              v-model="f.image"
            />分享时需要作品图</label
          >
          <section class="stack tight">
            <h3>地点、服装与感受</h3>
            <div class="stack">
              <label class="field"
                >地点<UiInput v-model="f.location" maxlength="120"
              /></label>
              <label class="field"
                >服装<UiInput v-model="f.outfit" maxlength="600"
              /></label>
              <div class="fields">
                <label class="field"
                  >心情<SearchSelect
                    v-model="f.mood"
                    label="心情"
                    :options="moods"
                /></label>
                <label class="field"
                  >精力变化（−50 至 50）<UiInput
                    type="number"
                    v-model.number="f.energy"
                    min="-50"
                    max="50"
                /></label>
              </div>
              <label class="field"
                >重要程度 · {{ f.importance
                }}<UiInput
                  type="range"
                  v-model.number="f.importance"
                  min="0"
                  max="100"
              /></label>
            </div>
          </section>
          <UiButton
            v-if="item && item.start > state.clock && !d.dirty"
            class="soft"
            @click="task('reschedule')"
          >
            <Sparkles />局部重排
          </UiButton>
          <p
            class="callout warn"
            v-if="f.status === 'finished' || f.status === 'cancelled'"
          >
            标记完成后，活动记录将设为只读。
          </p>
        </template>
        <template v-if="type === 'project'">
          <label class="field"
            >项目目标<UiTextarea v-model.trim="f.goal" maxlength="600" />
          </label>
          <label class="field"
            >下一步<UiTextarea v-model.trim="f.next" maxlength="600" />
          </label>
          <div class="field">
            兴趣关键词<Tags label="兴趣关键词" v-model="f.interests" />
          </div>
          <div class="field">
            可用资源<Tags label="可用资源" v-model="f.resources" />
          </div>
          <label class="field"
            >状态<SearchSelect
              v-model="f.state"
              label="状态"
              :options="
                ['active', 'dormant', 'blocked', 'completed', 'abandoned'].map(
                  (value) => ({ value, title: status[value] }),
                )
              "
          /></label>
          <div class="fields">
            <label class="field"
              >进度 · {{ f.progress }}%<UiInput
                type="range"
                min="0"
                max="100"
                v-model.number="f.progress" /></label
            ><label class="field"
              >熟练度 · {{ f.skill
              }}<UiInput
                type="range"
                min="0"
                max="100"
                v-model.number="f.skill"
            /></label>
          </div>
          <div class="row wrap" v-if="item && f.state === 'active' && !d.dirty">
            <UiButton class="secondary" @click="emit('next', item.id)">
              <Plus />安排下一步</UiButton
            ><UiButton class="soft" @click="task('project')">
              <Sparkles />寻找灵感
            </UiButton>
          </div>
        </template>
        <template v-if="type === 'note'">
          <div class="field" v-if="['topic', 'ritual'].includes(f.kind)">
            <span
              >关联私聊<HelpTip
                text="只在该私聊提到相关话题时参考。主动联系需另行授权。" /></span
            ><AudiencePicker
              kind="private"
              v-model="f.ref"
              nullable
              placeholder="仅做笔记，不用于聊天"
            />
          </div>
          <label class="field"
            >内容<UiTextarea v-model="f.body" maxlength="3000" rows="8" />
          </label>
          <label class="field">
            <span v-if="f.kind === 'anniversary'">
              纪念日期<HelpTip
                text="按角色时区记录，每年同月同日可在相关私聊中提及。"
              />
            </span>
            <span v-else>记录时间</span>
            <DateField v-model="f.at" />
          </label>
          <label class="field"
            >有效至 <small>留空表示长期</small
            ><DateField v-model="f.expires_at"
          /></label>
          <div class="fields">
            <label class="field"
              >关联地点<UiInput v-model="f.location" maxlength="120" /></label
            ><label class="field"
              >关联活动<UiInput v-model="f.activity" maxlength="120"
            /></label>
          </div>
        </template>
      </template>
      <UiButton v-if="canSchedule" class="link" @click="schedule">
        <Plus />基于此活动安排联系
      </UiButton>
    </template>
    <template #footer>
      <UiButton
        class="link danger-text"
        v-if="type === 'note' && item && !remove"
        @click="remove = true"
      >
        <Trash2 />删除</UiButton
      ><span class="grow" />
      <UiButton
        class="secondary"
        @click="remove ? (remove = false) : emit('close')"
      >
        {{ finished ? "关闭" : "返回" }}
      </UiButton>
      <UiButton
        v-if="!finished"
        :class="remove ? 'destructive' : 'primary'"
        :disabled="!!state.busy || !f.title"
        v-check-dates
        @click="save"
      >
        <Unlock v-if="locked" /><Save v-else-if="!remove" />{{
          remove ? "确认删除" : locked ? "解锁" : "保存"
        }}
      </UiButton>
    </template>
  </Sheet>
</template>
