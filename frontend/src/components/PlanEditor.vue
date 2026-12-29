<script setup lang="ts">
import SearchSelect from "./SearchSelect.vue";
import AudiencePicker from "./AudiencePicker.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import { computed, reactive, ref, onBeforeUnmount, watch } from "vue";
import {
  ArrowRight,
  Check,
  ChevronDown,
  CalendarDays,
  MessageCircleHeart,
  Clock3,
  PlusCircle,
} from "@lucide/vue";
import Sheet from "./Sheet.vue";
import QueuePlan from "./QueuePlan.vue";
import Picker from "./Picker.vue";
import DateField from "./DateField.vue";
import Toggle from "./Toggle.vue";
import { kinds, permissions } from "../labels";
import {
  api,
  state,
  current,
  useDraft,
  useLoad,
  FOREVER,
  action,
  go,
  zone,
  when,
  zoneName,
  type Row,
} from "../state";
const emit = defineEmits<{ close: [] }>();
const jobId = state.planSeed.jobId as string | undefined;
const contact = ref<Row>(),
  event = ref<Row>();
const options = Object.fromEntries(
  Object.entries(kinds).filter(([k]) => !k.startsWith("group")),
);
const start =
  state.planSeed.start || Math.ceil((state.clock + 3600) / 900) * 900;
const form = reactive<Row>({
  contact: "",
  topic: "",
  start,
  end: start + 7200,
  kind: "promise",
  event: "",
  asset: "",
  needs_image: false,
  shared: "",
  mention: "",
  approved_text: "",
  repeat: "once",
  until: null,
});
const group = computed(() => contact.value?.kind === "group");
const {
  data: policy,
  loading,
  error,
  reload,
} = useLoad(
  () =>
    form.contact
      ? api("person", { id: form.contact }, true)
      : Promise.resolve({}),
  () => form.contact,
);
const limits = computed(() =>
  form.contact && policy.value?.id === form.contact ? policy.value : undefined,
);
const z = computed(() => limits.value?.effective_rules.zone || zone.value);
const enabled = computed(
  () => !!(limits.value?.platform_enabled && limits.value.delivery),
);
const blocked = computed(() => {
  const effects = limits.value?.effects;
  if (!effects || !enabled.value) return "";
  return (
    ["record", ...(group.value ? [] : ["private"]), form.kind].find(
      (key) => effects[key]?.allowed === false,
    ) || ""
  );
});
const pauseHint = computed(() => {
  if (state.host.guard || !state.host.enabled) return "当前已暂停对外发送。";
  const until = Number(limits.value?.paused_until || 0);
  if (until <= state.clock) return "";
  return until >= FOREVER
    ? "此会话已暂停，需手动恢复。"
    : "此会话已暂停至 " + when(until, z.value) + "。";
});
if (!jobId && state.planSeed.id) {
  form.contact = state.planSeed.id;
  form.topic = state.planSeed.topic || "";
  changeContact(state.planSeed);
  if (state.planSeed.scenario) form.kind = state.planSeed.scenario;
}
if (!jobId && state.planSeed.event) {
  form.event = state.planSeed.event.id;
  chooseEvent(state.planSeed.event);
}
const draft = useDraft();
if (!jobId) {
  // A profile shortcut, an event and the general composer must not exchange
  // recipients or content. Only explicit cancellation abandons a draft.
  const { id, event: seed, scenario, start, topic } = state.planSeed;
  draft.open(
    "arrange/" +
      JSON.stringify([id, seed?.id, seed?.revision, scenario, start, topic]),
    {
      values: form,
      contact: contact.value ?? null,
      event: event.value ?? null,
    },
  );
  Object.assign(form, draft.form.values);
  draft.form.values = form;
  contact.value = draft.form.contact ?? undefined;
  event.value = draft.form.event ?? undefined;
  watch([contact, event], ([target, source]) => {
    draft.form.contact = target ?? null;
    draft.form.event = source ?? null;
  });
}
function cancel() {
  if (review.value) review.value = false;
  else {
    draft.discard();
    emit("close");
  }
}
onBeforeUnmount(() => (state.planSeed = {}));
const valid = computed(
  () =>
    enabled.value &&
    !blocked.value &&
    !loading.value &&
    !error.value &&
    form.contact &&
    form.topic.trim() &&
    form.end > Math.max(form.start, state.clock) &&
    form.start &&
    (!group.value || !form.event || event.value?.visibility === "public") &&
    !(form.kind === "ritual" && form.repeat !== "once" && form.event),
);
const review = ref(false);
function changeContact(r: Row) {
  if (contact.value?.id && contact.value.id === r.id) return;
  const switched = contact.value?.id && contact.value.id !== r.id;
  contact.value = r;
  if (switched || group.value) {
    form.kind = group.value ? "group_open" : "promise";
    form.repeat = "once";
    form.until = null;
    form.shared = "";
  }
  if (
    switched ||
    (group.value && event.value?.id && event.value.visibility !== "public")
  ) {
    form.event = "";
    form.topic = "";
    form.needs_image = false;
    form.asset = form.mention = form.approved_text = "";
    event.value = undefined;
  }
}
function chooseEvent(r: Row) {
  event.value = r;
  form.asset = "";
  if (!r.id) return;
  form.topic = r.topic || r.title;
  form.needs_image = !!r.image;
  if (r.end > form.start) {
    form.start = r.end;
    form.end = r.end + 7200;
  }
}
async function save() {
  if (!valid.value) return;
  if (!review.value) {
    review.value = true;
    return;
  }
  await action(async () => {
    const result = await api("arrange", {
      ...form,
      repeat: form.kind === "ritual" ? form.repeat : "once",
      until:
        form.kind === "ritual" && form.repeat !== "once" ? form.until : null,
    });
    if (typeof result.pending === "number") state.pending = result.pending;
    draft.discard();
    emit("close");
    state.version++;
    if (state.page !== "people") go("outreach", { id: result.id });
  }, "已保存联系安排");
}
function openSettings() {
  emit("close");
  if (
    limits.value?.platform_enabled === false ||
    (!form.contact && current.value?.enabled_platforms?.length === 0)
  )
    go("platforms");
  else go("policy", { contact: form.contact, focus: "delivery" });
}
</script>
<template>
  <Sheet v-if="jobId" wide title="联系安排" @close="emit('close')">
    <QueuePlan
      :id="jobId"
      :contact="state.planSeed.id"
      drawer
      @close="emit('close')"
    />
  </Sheet>
  <Sheet
    v-else
    :title="review ? '确认联系安排' : '新建联系安排'"
    @close="emit('close')"
  >
    <template v-if="!review">
      <div class="plan-form stack">
        <p v-if="draft.restored" class="callout" role="status">
          已恢复未保存的安排。请核对联系对象和时间，点「取消」可放弃草稿。
        </p>
        <div class="who">
          <div class="field">
            <span>联系对象</span
            ><AudiencePicker
              v-model="form.contact"
              kind="target"
              :caption="contact?.label"
              placeholder="选择私聊或群聊"
              @change="changeContact"
            />
          </div>
          <div class="field">
            联系类型<SearchSelect
              v-model="form.kind"
              label="联系类型"
              :options="group ? { group_open: '群聊主动消息' } : options"
            />
          </div>
        </div>
        <div
          v-if="form.contact && error"
          class="callout warn row wrap between"
          role="alert"
        >
          <span>{{ error }}</span>
          <UiButton class="link" @click="reload(false)">重新读取</UiButton>
        </div>
        <div
          v-else-if="
            limits?.platform_enabled === false ||
            (!form.contact && current?.enabled_platforms?.length === 0)
          "
          class="callout warn row wrap between"
          role="status"
        >
          <span>{{
            form.contact
              ? "此会话尚未接入当前角色。"
              : "请先为当前角色启用平台。"
          }}</span>
          <UiButton class="link" @click="openSettings"
            >查看平台<ArrowRight
          /></UiButton>
        </div>
        <div
          v-else-if="limits && !enabled"
          class="callout warn row wrap between"
          role="status"
        >
          <span>此会话的主动消息已关闭。可以更换对象，或调整会话设置。</span>
          <UiButton class="link" @click="openSettings"
            >会话设置<ArrowRight
          /></UiButton>
        </div>
        <p v-else-if="form.contact && loading" class="fine" role="status">
          正在读取会话设置…
        </p>
        <p v-else-if="enabled && pauseHint" class="callout warn" role="status">
          {{ pauseHint }}可以先安排，过期后不会补发。
        </p>
        <label class="field"
          >主题<UiInput
            v-model="form.topic"
            maxlength="120"
            placeholder="填写主题或约定事项"
        /></label>
        <TimeWindowEditor
          mode="range"
          v-model:start="form.start"
          v-model:end="form.end"
          :tz="z"
          :labels="['开始', '最晚联系']"
          title="预计联系时段"
          :suggest="7200"
        />
        <p v-if="limits" class="fine">
          <span
            v-if="
              limits.effective_rules.quiet_start !==
              limits.effective_rules.quiet_end
            "
            >勿扰 {{ limits.effective_rules.quiet_start }} 至
            {{ limits.effective_rules.quiet_end }} ·
          </span>
          <span
            :class="{ 'warm-text': limits.effective_rules.daily_cap === 0 }"
            >{{
              limits.effective_rules.daily_cap === 0
                ? "此会话的每日上限为 0，已暂停主动联系。"
                : "每天最多 " + limits.effective_rules.daily_cap + " 次。"
            }}</span
          >
        </p>
        <div v-if="blocked" class="callout warn row wrap between" role="status">
          <span>当前会话未允许「{{ permissions[blocked] }}」。</span>
          <UiButton
            class="link"
            @click="
              emit('close');
              go('people', {
                id: form.contact,
                tab: 'access',
                focus: 'permission-' + blocked,
              });
            "
            >查看权限<ArrowRight
          /></UiButton>
        </div>
        <div v-if="form.kind === 'ritual'" class="fields plan-repeat">
          <div class="field">
            <span>重复</span
            ><SearchSelect
              v-model="form.repeat"
              label="重复"
              :options="{
                once: '仅一次',
                daily: '每天',
                workday: '工作日',
                weekly: '每周',
                yearly: '每年',
              }"
            />
          </div>
          <label class="field" v-if="form.repeat !== 'once'"
            ><span>截止 <small>留空直到取消</small></span
            ><DateField label="截止" v-model="form.until" :tz="z"
          /></label>
        </div>
        <p
          v-if="form.kind === 'ritual' && form.repeat !== 'once' && form.event"
          class="callout warn"
        >
          重复安排不能关联一次性日程，请移除关联或改为仅一次。
        </p>

        <label class="field"
          ><span class="row between"
            >固定文案<small>{{ form.approved_text.length }} / 600</small></span
          ><UiTextarea
            v-model="form.approved_text"
            maxlength="600"
            rows="3"
            placeholder="留空时由角色根据主题撰写"
          />
        </label>

        <details
          class="extra"
          :open="
            !!form.event ||
            !!form.needs_image ||
            !!form.shared ||
            !!form.mention
          "
        >
          <summary>
            <PlusCircle />关联日程、图片与{{ group ? "点名" : "共同经历"
            }}<ChevronDown />
          </summary>
          <div class="stack tight">
            <div class="field">
              <span>关联日程 <small>可选</small></span
              ><Picker
                v-model="form.event"
                op="events"
                nullable
                placeholder="独立安排，不依赖活动"
                :filter="
                  (r) =>
                    r.visibility !== 'private' &&
                    (!group || r.visibility === 'public') &&
                    r.status !== 'cancelled'
                "
                @change="chooseEvent"
              />
            </div>

            <div class="row between">
              随消息附图<Toggle
                v-model="form.needs_image"
                label="需要随消息附图"
                @update:model-value="form.asset = ''"
              />
            </div>
            <div v-if="form.needs_image" class="field">
              <Picker
                v-model="form.asset"
                op="works"
                nullable
                placeholder="先等待素材，稍后选择"
                :filter="
                  (r) =>
                    (r.visibility === 'public' ||
                      (r.visibility === 'contact' &&
                        r.contact === form.contact)) &&
                    (!r.event || !form.event || r.event === form.event)
                "
              />
            </div>

            <label class="field" v-if="!group"
              >共同经历<UiTextarea
                v-model="form.shared"
                maxlength="600"
                placeholder="只在这个私聊中使用"
              />
            </label>
            <div v-else class="field">
              <span>点名成员 <small>群聊与成员均开启时可用</small></span
              ><AudiencePicker
                kind="member"
                :group="contact?.id"
                v-model="form.mention"
                nullable
                placeholder="不点名"
              />
            </div>
          </div>
        </details>
      </div>
    </template>
    <template v-else>
      <article class="softbox stack plan-confirm">
        <h3 class="row"><MessageCircleHeart />{{ form.topic }}</h3>
        <p>{{ contact?.label }} · {{ kinds[form.kind] }}</p>
        <p class="row">
          <Clock3 /> {{ when(form.start, z) }} 至 {{ when(form.end, z) }} ·
          {{ zoneName(z) }}
        </p>
        <p v-if="event?.title" class="row">
          <CalendarDays />关联日程 · {{ event.title }}
        </p>
        <p v-if="form.needs_image">
          {{ form.asset ? "已经选择图片" : "还需要合适的素材" }}
        </p>
        <p v-if="form.approved_text" class="plan-copy">
          {{ form.approved_text }}
        </p>
        <p v-else class="fine">由角色结合主题和当时的情境撰写文案。</p>
      </article>
      <div v-if="limits?.effective_rules.daily_cap === 0" class="callout warn">
        每日联系上限为 0。保存后会排期，恢复额度后才能发送。
      </div>
      <div v-else class="callout">保存后将按会话的联系策略发送。</div>
      <p v-if="pauseHint" class="fine">
        {{ pauseHint }}恢复后只在有效时段内联系。
      </p>
      <p v-if="!enabled && !loading" class="callout warn" role="alert">
        {{ error || "此会话暂不可用，请返回修改联系对象。" }}
      </p>
    </template>
    <template #footer>
      <UiButton class="secondary" @click="cancel">
        {{ review ? "返回修改" : "取消" }}
      </UiButton>
      <UiButton
        class="primary"
        :disabled="!valid || !!state.busy"
        v-check-dates
        @click="save"
      >
        {{ review ? "保存安排" : "下一步" }}<Check v-if="review" /><ArrowRight
          v-else
        />
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.plan-form {
  container-type: inline-size;
  min-width: 0;
}
.who {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
  gap: 12px;
  align-items: end;
}
.who .field {
  min-width: 0;
}
.plan-form :deep(.selectlike),
.plan-form :deep(.input-shell) {
  min-width: 0;
  max-width: 100%;
}
.plan-form :deep(.time-editor) {
  padding: 15px 16px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--subtle);
}
.plan-form > p.fine {
  margin: -5px 0 0;
  font-size: 13px;
}
.plan-form .field small {
  color: var(--muted);
  font-weight: 400;
}
.extra {
  border-top: 1px solid var(--line);
}
.extra summary {
  display: flex;
  align-items: center;
  gap: 9px;
  list-style: none;
  cursor: pointer;
  font-size: 14px;
  font-weight: 550;
  min-height: 46px;
}
.extra summary::-webkit-details-marker {
  display: none;
}
.extra summary svg,
.plan-confirm svg {
  width: 18px;
  height: 18px;
  flex: none;
  color: var(--brand);
}
.extra summary svg:last-child {
  margin-left: auto;
  color: var(--muted);
}
.extra[open] summary svg:last-child {
  transform: rotate(180deg);
}
.extra .stack {
  padding-top: 8px;
}
.plan-confirm {
  overflow-wrap: anywhere;
}
.plan-confirm p {
  margin: 0;
}
.plan-copy {
  white-space: pre-wrap;
  background: var(--surface);
  padding: 14px;
  border-radius: 15px;
}
@container (max-width:435px) {
  .who,
  .plan-repeat,
  .plan-form :deep(.time-editor .fields) {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
