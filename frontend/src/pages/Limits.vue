<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import SearchSelect from "../components/SearchSelect.vue";
import ModelName from "../components/ModelName.vue";
import SettingScope from "../components/SettingScope.vue";
import DailyQuota from "../components/DailyQuota.vue";
import { dailyQuota, validBudget } from "../dailyQuota";
import { useModelScope } from "../modelScope";
import { ref, computed, watch } from "vue";
import SettingsHeading from "../components/SettingsHeading.vue";
import Filter from "../components/Filter.vue";
import {
  Plus,
  Trash2,
  ChevronRight,
  Gauge,
  CirclePause,
  Infinity as Unlimited,
  Goal,
  CalendarDays,
} from "@lucide/vue";
import {
  state,
  ready,
  zone,
  day,
  useDraft,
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

const {
  level,
  levels,
  endpoint,
  contact,
  selected,
  params,
  scopeId,
  prompt,
  scopeName,
} = useModelScope();
const dimensions = computed<Record<string, string>>(() => {
  const choices: Record<string, string> = {
    global: scopeName.value + "总额",
    module: "任务模块",
    model: "模型",
  };
  if (data.value?.person) choices.person = "个人账号";
  return choices;
});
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
const { data, error, loading, reload } = useLoad(
  async () =>
    selected.value
      ? api("quotas", params.value, true)
      : { select: true, items: [] },
  () => params.value,
);
const models = useLoad(() => api("model_scope", { level: "global" }, true));
const quota = useDraft();
const daily = computed<Row>({
  get: () => quota.form.daily,
  set: (value) => {
    // A hidden mode is not a change if the saved limit is still unlimited.
    quota.form.daily =
      value.cap === null && stored.value?.cap === null
        ? { ...stored.value }
        : value;
  },
});
const stored = computed(() =>
  data.value?.key ? dailyQuota(data.value) : null,
);
const dirty = computed(
  () =>
    !!daily.value &&
    !!stored.value &&
    (daily.value.cap !== stored.value.cap ||
      (daily.value.cap !== null && daily.value.mode !== stored.value.mode)),
);
const stale = computed(
  () =>
    daily.value?.revision !== stored.value?.revision ||
    daily.value?.id !== stored.value?.id,
);
watch(stored, (next) => {
  if (!next) return;
  quota.open("daily/" + scopeId.value, { daily: next });
  if (!dirty.value && quota.restored) daily.value = { ...next };
});
function saveDaily() {
  if (!daily.value || !validBudget(daily.value) || !dirty.value || stale.value)
    return;
  action(
    async () => {
      await api("quota_save", { ...params.value, ...daily.value });
      quota.discard();
      state.version++;
      await sync();
    },
    "已保存" + scopeName.value + "每日上限",
  );
}
const item = ref<Row>(),
  f = ref<Row>({}),
  step = ref("");
const budget = ref("unlimited");
const form = computed(() => f.value);
const label = (r: Row) =>
  r.dimension === "module"
    ? modules[r.selector] || r.selector
    : r.dimension === "global" || r.dimension === "person"
      ? ""
      : r.label;
const query = ref("");
const visible = computed(() => {
  const term = query.value.trim().toLowerCase();
  return (data.value?.items || [])
    .filter(
      (r: Row) =>
        !term ||
        [
          dimensions.value[r.dimension],
          r.source,
          label(r),
          periods[r.period],
          modes[r.mode],
          metrics[r.metric],
        ].some((t) =>
          String(t || "")
            .toLowerCase()
            .includes(term),
        ),
    )
    .sort((a: Row, b: Row) => Number(a.inherited) - Number(b.inherited));
});
function fraction(r: Row) {
  return r.cap
    ? Math.min(100, Math.round(((r.used + r.reserved) * 1000) / r.cap) / 10)
    : 0;
}
const validCap = computed(
  () =>
    Number.isInteger(form.value.cap) &&
    (form.value.cap > 0 ||
      (form.value.cap === 0 && form.value.mode === "notify")) &&
    form.value.cap <= 1e13,
);
const badDays = computed(
  () =>
    form.value.period === "cycle" &&
    (!Number.isInteger(form.value.period_days) ||
      form.value.period_days < 1 ||
      form.value.period_days > 3660 ||
      !form.value.anchor),
);
const zoned = computed(() =>
  ["day", "month", "cycle"].includes(form.value.period),
);
function edit(r?: Row) {
  const blank = {
    dimension: "global",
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
  budget.value =
    r?.cap === 0 && r?.mode !== "notify"
      ? "pause"
      : r?.cap == null
        ? "unlimited"
        : "cap";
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
  if (step.value === "edit" && level.value === "global") {
    step.value = "confirm";
    return;
  }
  const remove = step.value === "remove";
  action(
    async () => {
      await api(
        remove ? "quota_remove" : "quota_save",
        remove
          ? {
              ...params.value,
              ...pick(item.value!, ["id", "revision", "selector", "dimension"]),
            }
          : {
              ...params.value,
              ...form.value,
              cap: n.value,
              mode:
                budget.value === "pause" && form.value.mode === "notify"
                  ? "estimate"
                  : form.value.mode,
              ...(form.value.period !== "cycle"
                ? {
                    period_days:
                      Number.isInteger(form.value.period_days) &&
                      form.value.period_days >= 1 &&
                      form.value.period_days <= 3660
                        ? form.value.period_days
                        : 30,
                    anchor: form.value.anchor || day(),
                  }
                : {}),
              ...(!zoned.value && !form.value.timezone?.trim()
                ? { timezone: zone.value }
                : {}),
            },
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
    (budget.value === "cap" && !validCap.value) ||
    badDays.value ||
    (zoned.value && !form.value.timezone?.trim()) ||
    (["module", "model"].includes(form.value.dimension) &&
      !form.value.selector),
);
</script>
<template>
  <div class="stack budgets">
    <section class="card stack">
      <SettingScope
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        kind=""
        :levels="levels"
        :disabled="dirty || !!state.busy || !!step"
      />
      <SettingsHeading
        :icon="Gauge"
        title="用量限额"
        hint="每个任务需要同时满足所有适用的规则"
      >
        <template #help>
          <HelpTip
            label="限额生效范围"
            text="默认不限量。测试与自动任务共用额度，须同时满足所有生效规则。普通聊天单独计量。"
          />
        </template>
        <UiButton
          class="primary"
          :disabled="!data?.key || dirty || !!state.busy"
          :id="data?.key ? 'add-quota' : undefined"
          @click="edit()"
          ><Plus />添加限额</UiButton
        >
      </SettingsHeading>
      <DailyQuota
        id="daily-quota"
        tabindex="-1"
        v-if="daily && data?.key && stored"
        :key="data.key"
        class="softbox"
        :scope="scopeName"
        v-model="daily"
      >
        <div v-if="dirty" class="row between wrap">
          <small v-if="stale" class="danger-text"
            >这项限额已在其他地方更新，请重新载入。</small
          >
          <small v-else>{{
            level === "global" ? "会影响所有平台和会话" : "上级限额仍同时生效"
          }}</small>
          <div class="row">
            <UiButton
              class="secondary"
              :disabled="!!state.busy"
              @click="daily = { ...stored }"
              >撤销</UiButton
            >
            <UiButton
              class="primary"
              :disabled="!!state.busy || !validBudget(daily) || stale"
              @click="saveDaily"
              >保存每日总额</UiButton
            >
          </div>
        </div>
      </DailyQuota>
      <div v-if="data?.items.length" class="summary">
        <Filter
          v-if="data.items.length > 3 || query"
          v-model="query"
          placeholder="查找对象、模块或周期…"
        />
        <small v-else
          >共 {{ data.items.length }} 条规则 · 用量含已预留的额度</small
        >
        <UiButton
          v-if="ready"
          class="link"
          @click="go('usage', { unknown: true })"
          >查看未结算请求<ChevronRight
        /></UiButton>
      </div>
    </section>
    <section class="card" v-if="!selected">
      <Feedback
        :empty="prompt"
        description="选好范围后可查看已经生效的规则。"
      />
    </section>
    <section class="card" v-else-if="!data?.items.length || !visible.length">
      <Feedback
        :loading="loading"
        :error="error"
        @retry="reload()"
        :empty="query ? '未找到匹配的规则' : '尚未设置限额'"
        :description="
          query
            ? '试试其他名称或周期。'
            : '可直接调整上方每日总额，或为模块、模型和不同周期添加限额。'
        "
      />
    </section>
    <div v-else class="rules">
      <UiButton
        class="card quota"
        v-for="r in visible"
        :key="r.id"
        :class="{
          warn: r.warning,
          paused: r.cap === 0 && r.mode !== 'notify',
          inherited: r.inherited,
        }"
        :disabled="r.inherited || dirty || !!state.busy"
        @click="edit(r)"
      >
        <span class="summary row">
          <span class="quota-title"
            ><b
              >{{ r.inherited ? r.source + " · " : ""
              }}{{
                r.dimension === "global"
                  ? r.inherited
                    ? "总额"
                    : scopeName + "总额"
                  : dimensions[r.dimension]
              }}</b
            >
            {{ label(r) }}</span
          >
          <span class="period"><CalendarDays />{{ periods[r.period] }}</span
          ><small v-if="r.inherited">上级规则</small><ChevronRight v-else />
        </span>
        <span class="reading">
          <span class="donut">
            <svg
              v-if="r.cap && r.period !== 'call'"
              viewBox="0 0 100 100"
              aria-hidden="true"
            >
              <circle
                cx="50"
                cy="50"
                r="44"
                fill="none"
                stroke="var(--line)"
                stroke-width="8"
              />
              <circle
                cx="50"
                cy="50"
                r="44"
                fill="none"
                stroke="currentColor"
                stroke-width="8"
                stroke-linecap="round"
                pathLength="100"
                :stroke-dasharray="fraction(r) + ' 100'"
              />
            </svg>
            <b v-if="r.cap && r.period !== 'call'">{{ fraction(r) }}%</b>
            <CirclePause v-else-if="r.cap === 0 && r.mode !== 'notify'" />
            <Unlimited v-else-if="r.cap === null" />
            <Goal v-else />
          </span>
          <span class="limit">
            <small>{{ metrics[r.metric] }} · {{ modes[r.mode] }}</small>
            <b
              >{{
                r.cap === null
                  ? "不限"
                  : r.cap === 0 && r.mode !== "notify"
                    ? "暂停"
                    : amount(r.cap)
              }}
              <small v-if="r.cap">Token</small></b
            >
            <small v-if="r.warning" class="warn-text"
              >用量已达上限的 {{ r.warning }}%</small
            >
          </span>
        </span>
        <span class="meter" v-if="r.period !== 'call'">
          <span
            ><small>已用</small><b>{{ amount(r.used) }}</b></span
          >
          <span
            ><small>预留</small><b>{{ amount(r.reserved) }}</b></span
          >
          <span v-if="r.cap !== null"
            ><small>剩余</small><b>{{ amount(r.remaining) }}</b></span
          >
        </span>
      </UiButton>
    </div>
    <UiButton
      class="link"
      v-if="ready && selected && !data?.items.length"
      @click="go('usage', { unknown: true })"
      >查看未结算请求<ChevronRight
    /></UiButton>
  </div>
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
        level === "global" ? "此修改会影响所有平台和会话。" : ""
      }}
    </p>
    <p v-else-if="step === 'confirm'" class="callout warn">
      此限制会影响所有平台和会话。{{ periods[form.period] }} ·
      {{ metrics[form.metric] }} ·
      {{
        n === null
          ? "不设限"
          : n === 0 && budget === "pause"
            ? "暂停调用"
            : amount(n) + " Token"
      }}。
    </p>
    <template v-else>
      <label class="field"
        >限制对象<SearchSelect
          v-model="form.dimension"
          @change="change"
          :disabled="!!item"
          label="限制对象"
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
        <p v-else-if="form.dimension === 'person'" class="softbox">
          同一平台登录账号下，该用户的私聊与群内互动共用这项限额。
        </p>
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
          >起始日期<UiDate type="date" v-model="form.anchor" /></label
        ><label class="field"
          >每隔天数<UiInput
            type="number"
            min="1"
            max="3660"
            v-model.number="form.period_days"
        /></label>
      </div>
      <label class="field" v-if="zoned"
        >结算时区<UiInput required v-model.trim="form.timezone" maxlength="120"
      /></label>
      <small v-if="badDays" role="alert" class="danger-text"
        >请选择起始日期并输入 1 至 3660 之间的整数天数。</small
      >
      <InheritedField
        v-if="item"
        title="已保存限额"
        :effective="
          item.cap === null
            ? '不限'
            : item.cap === 0 && item.mode !== 'notify'
              ? '暂停'
              : amount(item.cap) + ' Token'
        "
        :source="dimensions[item.dimension] + ' · ' + periods[item.period]"
        restricted="移除此规则后，其他适用的限额继续生效。"
      />
      <div class="field">
        额度
        <div v-rail class="segmented">
          <UiButton
            v-for="(name, k) in {
              unlimited: '不限',
              pause: '暂停',
              cap: '指定上限',
            }"
            :key="k"
            :class="{ active: budget === k }"
            :aria-pressed="budget === k"
            @click="budget = k"
          >
            {{ name }}
          </UiButton>
        </div>
      </div>
      <template v-if="budget === 'cap'">
        <label class="field"
          >Token 上限<UiInput
            v-model.number="form.cap"
            type="number"
            min="1"
            max="10000000000000"
            :aria-invalid="form.cap != null && !validCap"
            required
        /></label>
        <div class="quick-cap" role="group" aria-label="常用额度">
          <UiButton
            v-for="limit in form.period === 'call'
              ? [1000, 2000, 4000, 8000]
              : [10000, 100000, 500000, 1000000]"
            :key="limit"
            :aria-pressed="form.cap === limit"
            @click="form.cap = limit"
            >{{
              limit >= 10000 ? limit / 10000 + " 万" : amount(limit)
            }}</UiButton
          >
        </div>
        <small
          class="danger-text"
          role="alert"
          v-if="form.cap != null && !validCap"
          >请输入有效整数。设为零暂停时，请选择「暂停」。</small
        >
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
      <UiButton
        class="link danger-text"
        v-if="item && step === 'edit'"
        @click="step = 'remove'"
      >
        <Trash2 />移除限额</UiButton
      ><span class="grow" />
      <UiButton
        class="secondary"
        @click="step === 'edit' ? (step = '') : (step = 'edit')"
      >
        返回
      </UiButton>
      <UiButton
        :class="step === 'remove' ? 'destructive' : 'primary'"
        :disabled="!!state.busy || (step !== 'remove' && invalid)"
        v-check-dates
        @click="save"
      >
        {{ step === "remove" ? "确认移除" : "保存限额" }}
      </UiButton>
    </template>
  </Sheet>
</template>
<style scoped>
.budgets {
  container: budgets/inline-size;
}
.summary {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
}
.summary .filter {
  flex: 1 1 260px;
  max-width: min(320px, 100%);
}
.rules {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 386px), 1fr));
  gap: var(--gap);
}
.quota {
  display: flex;
  align-items: stretch;
  flex-direction: column;
  gap: 20px;
  justify-content: start;
  text-align: left;
  min-width: 0;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
  --meter: var(--brand);
}
.quota:nth-child(even) {
  --meter: var(--lilac);
}
.quota.warn {
  --meter: var(--orange);
}
.quota.paused {
  --meter: var(--red);
}
.quota.inherited:disabled {
  opacity: 1;
  cursor: default;
  background: var(--subtle);
}
.quota:hover:not(:disabled) {
  background: var(--surface);
  border-color: var(--berry);
}
.quota .summary {
  flex-wrap: nowrap;
}
.quota-title {
  font-size: 16px;
  flex: 1;
  min-width: 0;
  color: var(--ink);
}
.quota .period {
  display: inline-flex;
  align-items: center;
  color: var(--meter);
  background: var(--subtle);
  font-size: 13px;
  white-space: nowrap;
  gap: 5px;
  border-radius: 999px;
  padding: 6px 10px;
}
.period svg,
.summary > svg {
  width: 15px;
  height: 15px;
  flex: none;
}
.reading {
  display: flex;
  align-items: center;
  gap: 20px;
}
.donut {
  display: grid;
  place-items: center;
  width: 88px;
  aspect-ratio: 1;
  border-radius: 50%;
  background: var(--subtle);
  position: relative;
  color: var(--meter);
  flex: none;
  font-size: 16px;
}
.donut svg:not(.lucide) {
  width: 100%;
  height: 100%;
  position: absolute;
  inset: 0;
  rotate: -90deg;
}
.donut svg.lucide {
  width: 28px;
  height: 28px;
}
.limit {
  display: grid;
  gap: 5px;
  min-width: 0;
}
.limit b {
  font-size: clamp(21px, 2vw, 29px);
  line-height: 1.22;
  color: var(--ink);
}
.limit small,
.meter small {
  font-size: 13px;
  color: var(--muted);
  font-weight: 480;
}
.limit .warn-text {
  color: var(--orange);
}
.meter {
  display: flex;
  align-items: stretch;
  gap: 9px;
  margin-top: auto;
}
.meter > span {
  background: var(--subtle);
  border-radius: 13px;
  padding: 10px 12px;
  display: grid;
  gap: 3px;
  flex: 1;
  min-width: 0;
}
.meter b {
  font-size: 15px;
  color: var(--ink);
}
.meter > span:last-child b {
  color: var(--meter);
}
.quick-cap {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 7px;
}
.quick-cap button {
  background: var(--subtle);
  color: var(--muted);
  border-radius: 999px;
  min-height: 36px;
  font-size: 13px;
}
.quick-cap button:is(:hover, [aria-pressed="true"]) {
  background: var(--tint);
  color: var(--brand);
  font-weight: 620;
}
@container budgets (max-width:435px) {
  .summary {
    gap: 5px;
  }
  .quota-title {
    font-size: 15px;
  }
  .quota {
    gap: 15px;
  }
  .donut {
    width: 70px;
    font-size: 14px;
  }
  .reading {
    gap: 13px;
  }
  .meter {
    gap: 5px;
  }
  .meter > span {
    padding: 8px;
  }
  .meter b {
    font-size: 13px;
  }
}
</style>
