<script setup lang="ts">
import SearchSelect from "./SearchSelect.vue";
import HelpTip from "./HelpTip.vue";
import AudiencePicker from "./AudiencePicker.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import { computed, reactive, ref, onBeforeUnmount } from "vue";
import { ArrowRight, Check } from "@lucide/vue";
import Sheet from "./Sheet.vue";
import Picker from "./Picker.vue";
import DateField from "./DateField.vue";
import Toggle from "./Toggle.vue";
import { kinds } from "../labels";
import {
  api,
  state,
  current,
  paused,
  action,
  go,
  zone,
  when,
  zoneName,
  type Row,
} from "../state";
const emit = defineEmits<{ close: [] }>();
const enabled = computed(() => !!current.value?.delivery);
const contact = ref<Row>(),
  event = ref<Row>();
const options = Object.fromEntries(
  Object.entries(kinds).filter(([k]) => !k.startsWith("group")),
);
const z = ref(zone.value);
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
const limits = ref<Row>();
if (enabled.value && state.planSeed.id) {
  form.contact = state.planSeed.id;
  form.topic = state.planSeed.topic || "";
  void changeContact(state.planSeed);
  if (state.planSeed.scenario) form.kind = state.planSeed.scenario;
}
if (enabled.value && state.planSeed.event) {
  form.event = state.planSeed.event.id;
  chooseEvent(state.planSeed.event);
}
onBeforeUnmount(() => (state.planSeed = {}));
const valid = computed(
  () =>
    enabled.value &&
    form.contact &&
    form.topic.trim() &&
    form.end > Math.max(form.start, state.clock) &&
    form.start &&
    (!group.value || !form.event || event.value?.visibility === "public") &&
    !(form.kind === "ritual" && form.repeat !== "once" && form.event),
);
const review = ref(false);
async function changeContact(r: Row) {
  contact.value = r;
  form.kind = group.value ? "group_open" : "promise";
  form.repeat = "once";
  if (group.value && event.value?.id && event.value.visibility !== "public") {
    form.event = "";
    form.topic = "";
    form.needs_image = false;
    event.value = undefined;
  }
  form.asset = form.mention = form.shared = form.approved_text = "";
  limits.value = undefined;
  if (r.id)
    try {
      const out = await api("person", { id: r.id }, true);
      if (r.id !== form.contact) return;
      limits.value = out;
      z.value = out.effective_rules.zone || zone.value;
    } catch {}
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
    emit("close");
    state.version++;
    go("outreach", { id: result.id });
  }, "已保存联系安排");
}
function openSettings() {
  emit("close");
  go("policy", { focus: "delivery" });
}
</script>
<template>
  <Sheet
    :title="
      !enabled ? '主动消息已关闭' : review ? '确认联系安排' : '新建联系安排'
    "
    :center="!enabled"
    @close="emit('close')"
  >
    <p v-if="!enabled">请先在联系策略中为当前角色开启主动消息。</p>
    <template v-else-if="!review">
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
      <label class="field"
        >联系类型<SearchSelect
          v-model="form.kind"
          label="联系类型"
          :options="group ? { group_open: '群里开话题' } : options"
      /></label>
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
      <label class="field"
        >主题<input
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
        勿扰 {{ limits.effective_rules.quiet_start }} 至
        {{ limits.effective_rules.quiet_end }}，每天最多
        {{ limits.effective_rules.daily_cap }} 次。<span
          v-if="!limits.effects[form.kind]?.allowed"
          class="danger-text"
          >当前用途受限。</span
        >
      </p>
      <div v-if="form.kind === 'ritual'" class="fields">
        <label class="field"
          >重复<SearchSelect
            v-model="form.repeat"
            label="重复"
            :options="{
              once: '仅一次',
              daily: '每天',
              workday: '工作日',
              weekly: '每周',
              yearly: '每年',
            }"
        /></label>
        <label class="field" v-if="form.repeat !== 'once'"
          >截止 <small>留空直到取消</small
          ><DateField v-model="form.until" :tz="z"
        /></label>
      </div>
      <p
        v-if="form.kind === 'ritual' && form.repeat !== 'once' && form.event"
        class="callout warn"
      >
        重复安排不能关联一次性日程，请移除关联或改为仅一次。
      </p>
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
                (r.visibility === 'contact' && r.contact === form.contact)) &&
              (!r.event || !form.event || r.event === form.event)
          "
        />
      </div>
      <section class="stack tight">
        <h3>文案与场合</h3>
        <div class="stack">
          <label class="field" v-if="!group"
            >共同经历<textarea
              v-model="form.shared"
              maxlength="600"
              placeholder="只在这个私聊中使用"
            />
          </label>
          <div v-else class="field">
            <span>点名成员 <small>仅获本人和本群许可时可用</small></span
            ><AudiencePicker
              kind="member"
              :group="contact?.id"
              v-model="form.mention"
              nullable
              placeholder="不点名"
            />
          </div>
          <label class="field"
            >固定文案<textarea
              v-model="form.approved_text"
              maxlength="600"
              placeholder="留空时由角色根据主题撰写"
            />
          </label>
        </div>
      </section>
    </template>
    <template v-else>
      <article class="softbox stack">
        <h3>{{ form.topic }}</h3>
        <p>{{ contact?.label }} · {{ kinds[form.kind] }}</p>
        <p>
          {{ when(form.start, z) }} 至 {{ when(form.end, z) }} ·
          {{ zoneName(z) }}
        </p>
        <p v-if="event?.title">关联日程 · {{ event.title }}</p>
        <p v-if="form.needs_image">
          {{ form.asset ? "已经选择图片" : "还需要合适的素材" }}
        </p>
        <p v-if="form.approved_text">{{ form.approved_text }}</p>
      </article>
      <div class="callout" v-if="!group">
        {{
          ["daily", "interest", "ritual", "reconnect"].includes(form.kind) &&
          limits?.grants?.[form.kind]?.effect === "allow" &&
          !form.shared
            ? "对方已订阅此类消息。"
            : "保存后需对方在原私聊确认。"
        }}
        <HelpTip
          label="如何确认约定"
          text="对方可发送「/云栖 我的约定」查看安排，再发送「/云栖 确认 八位编号」。"
        />
      </div>
      <div v-else class="callout">保存后将按群聊的联系策略发送。</div>
      <p v-if="paused || state.host.guard" class="fine">
        当前暂停发送，恢复后只在有效时段内联系。
      </p>
    </template>
    <template #footer>
      <button
        class="secondary"
        @click="review ? (review = false) : emit('close')"
      >
        {{ review ? "返回修改" : "取消" }}
      </button>
      <button v-if="!enabled" class="primary" @click="openSettings">
        联系策略<ArrowRight />
      </button>
      <button
        v-else
        class="primary"
        :disabled="!valid || !!state.busy"
        @click="save"
      >
        {{ review ? "保存安排" : "下一步" }}<Check v-if="review" /><ArrowRight
          v-else
        />
      </button>
    </template>
  </Sheet>
</template>
