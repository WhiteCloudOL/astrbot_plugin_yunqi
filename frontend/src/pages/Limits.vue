<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import SearchSelect from "../components/SearchSelect.vue";
import ModelName from "../components/ModelName.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import { ref, computed } from "vue";
import { Plus, Trash2, ChevronRight } from "@lucide/vue";
import {
  state,
  current,
  zone,
  worldTitle,
  day,
  useLoad,
  action,
  api,
  amount,
  pick,
  sync,
  go,
  type Row,
} from "../state";
import { modules } from "../labels";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import InheritedField from "../components/InheritedField.vue";

const dimensions: Record<string, string> = {
  global: "所有角色总额",
  world: "当前角色",
  module: "任务模块",
  model: "模型",
  person: "个人账号",
  contact: "单一会话对象",
  group: "整个群组",
  member: "单个群成员",
};
const metrics: Record<string, string> = {
  total: "输入与输出合计",
  uncached: "未命中输入",
  output: "输出",
  injection: "对话补充估算",
};
const periods: Record<string, string> = {
  day: "每天",
  month: "每月",
  cycle: "自定义周期",
  total: "一次性总量",
  call: "单次",
};
const modes: Record<string, string> = {
  estimate: "预估拦截",
  strict: "硬上限",
  notify: "仅提示",
};
const { data, error, loading, reload } = useLoad(() => api("quotas", {}, true));
const models = useLoad(() => api("models", {}, true));
const item = ref<Row>(),
  f = ref<Row>({}),
  step = ref("");
const budget = ref("unlimited");
const form = computed(() => f.value);
const label = (r: Row) =>
  r.dimension === "module"
    ? modules[r.selector] || r.selector
    : r.dimension === "world"
      ? worldTitle(current.value)
      : r.label;
const kind = computed(
  () =>
    (({ contact: "target", group: "group", member: "member" }) as Row)[
      form.value.dimension
    ] || "",
);
const idField = computed(
  () =>
    (({ group: "audience", person: "person" }) as Row)[form.value.dimension] ||
    "id",
);
function edit(r?: Row) {
  const blank = {
    dimension: "world",
    selector: "",
    metric: "total",
    cap: null,
    period: "day",
    mode: "estimate",
    timezone: zone.value,
    period_days: 30,
    anchor: day(),
  };
  item.value = r;
  f.value = r ? pick(r, ["id", "revision", ...Object.keys(blank)]) : blank;
  budget.value = r?.cap === 0 ? "pause" : r?.cap == null ? "unlimited" : "cap";
  step.value = "edit";
}
function change() {
  f.value.selector = "";
}
const n = computed(() =>
  budget.value === "pause"
    ? 0
    : budget.value === "unlimited"
      ? null
      : form.value.cap,
);
function save() {
  if (step.value === "edit" && form.value.dimension === "global") {
    step.value = "confirm";
    return;
  }
  const remove = step.value === "remove";
  action(
    async () => {
      await api(
        remove ? "quota_remove" : "quota_save",
        remove
          ? pick(item.value!, ["id", "revision", "selector", "dimension"])
          : { ...form.value, cap: n.value },
      );
      await sync();
      step.value = "";
      state.version++;
    },
    remove ? "已移除限额，保留本期用量" : "限额已更新",
  );
}
const invalid = computed(
  () =>
    (budget.value === "cap" && !(form.value.cap > 0)) ||
    (!["global", "world"].includes(form.value.dimension) &&
      !form.value.selector),
);
</script>
<template>
  <section class="card stack limited">
    <div class="toolbar">
      <h2>
        用量限额<HelpTip
          label="限额生效范围"
          text="默认不限量。测试与自动任务共用额度，须同时满足所有生效规则。普通聊天单独计量。"
        />
      </h2>
      <button class="primary" @click="edit()"><Plus />添加限额</button>
    </div>
    <Feedback
      v-if="!data?.items.length"
      :loading="loading"
      :error="error"
      @retry="reload"
      empty="尚未设置限额"
      description="可为角色、模块、模型、个人或群组单独设置。"
    />
    <div v-else class="compact-list">
      <button
        class="row full quota"
        v-for="r in data.items"
        :key="r.id"
        @click="edit(r)"
      >
        <div class="grow">
          <h3>{{ dimensions[r.dimension] }} {{ label(r) }}</h3>
          <p>
            {{ metrics[r.metric] }} · {{ periods[r.period] }} ·
            {{ modes[r.mode] }}
          </p>
          <p v-if="r.period !== 'call'" class="fine">
            已用 {{ amount(r.used) }} · 预留 {{ amount(r.reserved) }}
            {{ r.cap === null ? "" : " · 剩余 " + amount(r.remaining) }}
          </p>
          <progress
            v-if="r.cap && r.period !== 'call'"
            :value="r.used + r.reserved"
            :max="r.cap"
          />
        </div>
        <span
          :class="[
            'badge',
            r.cap === 0 ? 'danger' : r.warning ? 'warm' : 'brand',
          ]"
          >{{ r.cap === null ? "不限" : r.cap === 0 ? "暂停" : amount(r.cap)
          }}{{ r.warning ? " · ≥" + r.warning + "%" : "" }}</span
        ><ChevronRight />
      </button>
    </div>
    <button class="link" @click="go('usage', { unknown: true })">
      查看未结算请求<ChevronRight />
    </button>
  </section>
  <Sheet
    v-if="step"
    :title="
      step === 'remove'
        ? '移除限额'
        : step === 'confirm'
          ? '确认全局规则'
          : item
            ? '修改限额'
            : '添加限额'
    "
    @close="step = ''"
  >
    <p v-if="step === 'remove'" class="callout warn">
      移除「{{ dimensions[item!.dimension] }}
      {{ label(item!) }}」的当前规则，其他适用的限额继续生效。{{
        item!.dimension === "global" ? "此修改会影响所有角色。" : ""
      }}
    </p>
    <p v-else-if="step === 'confirm'" class="callout warn">
      此限制会影响所有角色。{{ periods[form.period] }} ·
      {{ metrics[form.metric] }} ·
      {{
        n === null ? "不设限" : n === 0 ? "暂停调用" : amount(n) + " Token"
      }}。
    </p>
    <template v-else>
      <label class="field"
        >作用范围<SearchSelect
          v-model="form.dimension"
          @change="change"
          :disabled="!!item"
          label="作用范围"
          :options="dimensions"
      /></label>
      <div v-if="item && label(item)" class="softbox">{{ label(item) }}</div>
      <template v-if="!item">
        <label class="field" v-if="form.dimension === 'module'"
          >任务模块<SearchSelect
            v-model="form.selector"
            label="任务模块"
            :options="[
              { value: '', title: '请选择', disabled: true },
              ...Object.entries(modules)
                .filter(
                  ([key]) => !['text', 'host', 'background'].includes(key),
                )
                .map(([value, title]) => ({ value, title })),
            ]"
        /></label>
        <label class="field" v-else-if="form.dimension === 'model'">
          模型名称
          <ModelName
            v-model="form.selector"
            label="模型名称"
            :catalog="models.data.value"
          />
        </label>
        <div
          v-else-if="!['world', 'global'].includes(form.dimension)"
          class="field"
        >
          <span
            >适用对象<HelpTip
              v-if="form.dimension === 'person'"
              label="账号限额范围"
              text="同一角色下，该账号的私聊和群聊共用这项限额。"
          /></span>
          <AudiencePicker
            :key="form.dimension"
            v-model="form.selector"
            :kind="kind"
            :field="idField"
            :filter="(r) => form.dimension !== 'person' || !!r.person"
          />
        </div>
      </template>
      <div class="fields">
        <label class="field"
          >计算方式<SearchSelect
            v-model="form.metric"
            label="计算方式"
            :options="metrics"
        /></label>
        <label class="field"
          >周期<SearchSelect
            v-model="form.period"
            label="周期"
            :options="periods"
        /></label>
      </div>
      <div class="fields" v-if="form.period === 'cycle'">
        <label class="field"
          >起始日期<input type="date" v-model="form.anchor" /></label
        ><label class="field"
          >每隔天数<input
            type="number"
            min="1"
            max="3660"
            v-model.number="form.period_days"
        /></label>
      </div>
      <label
        class="field"
        v-if="['day', 'month', 'cycle'].includes(form.period)"
        >结算时区<input v-model.trim="form.timezone" maxlength="120"
      /></label>
      <InheritedField
        v-if="item"
        title="已保存限额"
        :effective="
          item.cap === null
            ? '不限'
            : item.cap === 0
              ? '暂停'
              : amount(item.cap) + ' Token'
        "
        :source="dimensions[item.dimension] + ' · ' + periods[item.period]"
        restricted="移除此规则后，其他适用的限额继续生效。"
      />
      <div class="field">
        额度
        <div class="segmented">
          <button
            v-for="(name, k) in {
              unlimited: '不限',
              pause: '暂停',
              cap: '指定上限',
            }"
            :key="k"
            :class="{ active: budget === k }"
            @click="budget = k"
          >
            {{ name }}
          </button>
        </div>
      </div>
      <template v-if="budget === 'cap'">
        <label class="field"
          >Token 上限<input
            v-model.number="form.cap"
            type="number"
            min="1"
            max="10000000000000"
        /></label>
        <label class="field"
          ><span
            >达到上限时<HelpTip
              text="预估拦截按预计用量预留额度，实际用量可能略超上限。硬上限会拦截无法确定最大用量的请求。仅提示会继续执行。" /></span
          ><SearchSelect
            v-model="form.mode"
            label="达到上限时"
            :options="modes"
        /></label>
        <p class="callout warn" v-if="form.mode === 'strict'">
          无法确定最大用量的请求将被拦截。
        </p>
      </template>
      <p v-else-if="budget === 'pause'" class="warm-text">
        该范围内的额外调用或对话补充将暂停。
      </p>
    </template>
    <template #footer>
      <button
        class="link danger-text"
        v-if="item && step === 'edit'"
        @click="step = 'remove'"
      >
        <Trash2 />移除限额</button
      ><span class="grow" />
      <button
        class="secondary"
        @click="step === 'edit' ? (step = '') : (step = 'edit')"
      >
        返回
      </button>
      <button
        :class="step === 'remove' ? 'destructive' : 'primary'"
        :disabled="!!state.busy || (step !== 'remove' && invalid)"
        @click="save"
      >
        {{ step === "remove" ? "确认移除" : "保存限额" }}
      </button>
    </template>
  </Sheet>
</template>
<style scoped>
.quota {
  text-align: left;
  justify-content: flex-start;
  padding: 20px 0;
  font-size: 14px;
}
.quota progress {
  margin-top: 9px;
  width: 100%;
  max-width: 265px;
  height: 6px;
  accent-color: var(--solid);
}
.quota:hover h3 {
  color: var(--accent);
}
</style>
