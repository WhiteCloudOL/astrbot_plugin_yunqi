<script setup lang="ts">
import MetricCard from "../ui/MetricCard.vue";
import DialogRow from "../components/DialogRow.vue";
import HelpTip from "../components/HelpTip.vue";
import SearchSelect from "../components/SearchSelect.vue";
import AudiencePicker from "../components/AudiencePicker.vue";
import { ref, computed, watch } from "vue";
import {
  Download,
  SlidersHorizontal,
  ChevronRight,
  RefreshCw,
  Check,
  ClipboardCheck,
  ArrowDownToLine,
  ArrowUpFromLine,
  Gauge,
  Activity,
  Cpu,
  ChartSpline,
  History,
} from "@lucide/vue";
import {
  api,
  action,
  when,
  day,
  shift,
  stamp,
  zoneName,
  state,
  go,
  amount,
  percent,
  useLoad,
  exportFile,
  type Row,
} from "../state";
import { status, tint, modules } from "../labels";
import Feedback from "../components/Feedback.vue";
import UsageTrend from "../components/UsageTrend.vue";

import Sheet from "../components/Sheet.vue";
const changes: Record<string, string> = {
  system: "系统说明",
  tools: "工具顺序",
  history: "历史上下文",
  turn: "当前轮",
  same: "未观察到变化",
};
const categories: Record<string, string> = {
  plugin: "插件调用",
  trial: "模型测试",
  host: "普通聊天",
};
const category = ref<string>(
  state.args.category in categories ? state.args.category : "plugin",
);
const start = ref(shift(day(), -6)),
  end = ref(day());
const emptyFilters = { module: "", model: "", state: "", failure: false };
const filters = ref<Row>({
  ...emptyFilters,
  module: state.args.module || "",
  state: state.args.unknown ? "unknown" : "",
});
const target = ref(""),
  scope = ref("contact_id");
const pending = ref<Row>();
const filterCount = computed(
  () =>
    Object.values(filters.value).filter(Boolean).length +
    Number(!!target.value),
);
const extra = ref<Row[]>([]),
  cursor = ref(""),
  chosen = ref<Row>();
const step = ref(""),
  actual = ref<Row>({});
const query = computed(() => ({
  start: stamp(start.value || day()),
  end: stamp(shift(end.value || day(), 1)),
  filters: {
    ...filters.value,
    category: category.value,
    [scope.value]: target.value,
  },
}));
const { data, error, loading, reload } = useLoad(
  () => api("usage", query.value, true),
  () => [
    filters.value,
    start.value,
    end.value,
    target.value,
    scope.value,
    category.value,
  ],
  220,
);
const totals = computed<Row>(() => data.value?.totals || {});
const budgets = computed<Row[]>(() =>
  category.value === "host"
    ? []
    : (data.value?.quotas || []).filter(
        (q: Row) => q.cap != null && q.metric !== "injection",
      ),
);
const summary = computed(() => {
  const basic = budgets.value
    .filter(
      (q) =>
        q.dimension === "global" &&
        q.period !== "call" &&
        ["total", "injection"].includes(q.metric),
    )
    .sort((a, b) => a.remaining - b.remaining)[0];
  if (!basic)
    return budgets.value.length
      ? "全局总量不限 · 有 " + budgets.value.length + " 项单独限额"
      : "全局不限";
  return (
    (basic.source || "全局") +
    " · 当前周期剩余 " +
    amount(basic.remaining) +
    " / " +
    amount(basic.cap) +
    (basic.reserved ? " · 预留 " + amount(basic.reserved) : "") +
    (basic.mode === "notify" && basic.cap ? " · 仅提醒" : "")
  );
});
const rows = computed<Row[]>(() => [
  ...(data.value?.items || []),
  ...extra.value,
]);
const trend = computed<Row[]>(() => data.value?.trend || []);
const cache = (r: Row) =>
  r.state === "reserved" || r.state === "released"
    ? "不适用"
    : r.cache_state === "unsupported"
      ? "不支持"
      : r.cached === null
        ? "未上报"
        : amount(r.cached);
const cost = (n: number | null) =>
  n == null
    ? "未定价"
    : n.toLocaleString("zh-CN", { maximumFractionDigits: 8 });
const details: Record<string, string> = {
  input_tokens: "已知输入",
  output_tokens: "已知输出",
  output_cached: "输出缓存",
  cache_write: "缓存写入",
  reasoning: "推理 Token",
  units: "图片张数",
  latency: "耗时（毫秒）",
  template_version: "模板版本",
};
const errors: Record<string, string> = {
  timeout: "服务超时",
  http_401: "认证失败（HTTP 401），请检查服务商凭据。",
  http_403: "服务拒绝访问（HTTP 403），请检查模型权限。",
  http_404: "找不到模型或服务地址（HTTP 404）。",
  http_429: "服务请求过于频繁或配额不足（HTTP 429）。",
  unavailable: "模型未启用或不支持此用途。",
  http_400: "请求被拒绝（HTTP 400），请检查模型和请求参数。",
  empty: "模型未返回正文",
  reasoning_blocked: "上游未返回正文，请检查模型的思考强度设置。",
  provider: "服务错误",
  cancelled: "本次请求已取消，服务商未返回完整结果。",
  format: "格式无效",
  interrupted: "中断",
  host: "普通对话异常",
};
const requestStatus = (r: Row) => {
  if (!r.error) return status[r.state];
  if (r.error === "cancelled") return "已取消";
  if (r.error === "timeout") return "请求超时";
  if (r.error === "format") return "格式错误";
  if (/^http_[345]\d\d$/.test(r.error)) return "HTTP " + r.error.slice(5);
  return "失败";
};
const periods = [1, 7, 14, 30];
const metricMarks = [
  { color: "berry", icon: ArrowDownToLine },
  { color: "mint", icon: ArrowUpFromLine },
  { color: "lilac", icon: Gauge },
  { color: "peach", icon: Activity },
];
const metrics = computed(() => [
  [
    "实际输入",
    amount(totals.value.input),
    totals.value.cached == null
      ? "缓存未上报"
      : "缓存 " + amount(totals.value.cached),
  ],
  [
    "实际输出",
    amount(totals.value.output),
    totals.value.output_cached == null
      ? "缓存未上报"
      : "缓存 " + amount(totals.value.output_cached),
  ],
  ["输入缓存读取率", percent(totals.value.hit_rate), "按已上报数据统计"],
  [
    "请求记录",
    amount(totals.value.requests),
    "失败 " +
      amount(totals.value.failures) +
      " · 已取消 " +
      amount(totals.value.cancelled),
  ],
]);
watch(data, (x) => {
  extra.value = [];
  cursor.value = x?.next || "";
});
function choose(r: Row) {
  chosen.value = r;
  step.value = "detail";
  actual.value = {
    input: r.input_tokens,
    output: r.output_tokens,
    cached: r.cached,
    release: false,
  };
}
function applyFilters() {
  if (!pending.value) return;
  const { scope: nextScope, target: nextTarget, ...criteria } = pending.value;
  filters.value = criteria;
  scope.value = nextScope;
  target.value = nextTarget;
  pending.value = undefined;
}
function reset() {
  filters.value = { ...emptyFilters };
  target.value = "";
  scope.value = "contact_id";
}
function page(k: string) {
  category.value = k;
  reset();
}
function more() {
  const q = query.value;
  action(async () => {
    const result = await api("usage", { ...q, after: cursor.value }, true);
    if (q !== query.value) return;
    extra.value.push(...result.items);
    cursor.value = result.next;
  });
}
function save() {
  const v = actual.value;
  action(async () => {
    await api("reconcile", {
      id: chosen.value!.id,
      ...(v.release
        ? { release: true }
        : {
            input: v.input,
            output: v.output,
            cached: v.cached === "" ? null : v.cached,
          }),
    });
    step.value = "";
    reload();
  }, "对账已保存");
}
function download() {
  action(async () => {
    await exportFile("usage", { report: query.value });
    step.value = "";
  }, "已生成用量归档");
}
</script>
<template>
  <div class="stack usage-layout">
    <section class="card stack usage-filters">
      <div class="toolbar">
        <div v-rail class="segmented" role="group" aria-label="用量分类">
          <UiButton
            v-for="(name, k) in categories"
            :key="k"
            :class="{ active: category === k }"
            :aria-pressed="category === k"
            @click="page(k)"
          >
            {{ name }}
          </UiButton>
        </div>
        <div class="row wrap">
          <UiButton
            class="secondary"
            aria-haspopup="dialog"
            @click="pending = { ...filters, target, scope }"
          >
            <SlidersHorizontal />筛选{{
              filterCount ? " · " + filterCount : ""
            }}
          </UiButton>
          <UiButton v-if="filterCount" class="link" @click="reset"
            >清空筛选</UiButton
          >
          <UiButton
            class="secondary"
            @click="step = 'export'"
            :disabled="!data || !totals.requests || loading"
          >
            <Download />导出
          </UiButton>
          <UiButton class="icon" aria-label="刷新统计" @click="reload(true)">
            <RefreshCw />
          </UiButton>
        </div>
      </div>
      <div class="toolbar time-filter">
        <div class="row report-date">
          <UiDate type="date" aria-label="开始日期" v-model="start" /><small
            >至</small
          ><UiDate type="date" aria-label="截止日期" v-model="end" />
        </div>
        <div class="row wrap range-picker">
          <div class="segmented" v-rail role="group" aria-label="统计时段">
            <UiButton
              v-for="n in periods"
              :key="n"
              :aria-pressed="end === day() && start === shift(end, 1 - n)"
              @click="
                end = day();
                start = shift(end, 1 - n);
              "
              >{{ n === 1 ? "今天" : "近 " + n + " 天" }}</UiButton
            >
          </div>
          <small>{{ zoneName() }}</small>
        </div>
      </div>
      <div v-if="filterCount" class="row wrap chips">
        <span class="badge brand" v-if="filters.module">{{
          modules[filters.module] || filters.module
        }}</span>
        <span class="badge brand" v-if="filters.model">{{
          filters.model
        }}</span>
        <span class="badge brand" v-if="filters.state">{{
          status[filters.state] || filters.state
        }}</span>
        <span class="badge brand" v-if="filters.failure">仅失败</span>
        <span class="badge brand" v-if="target"
          >已限定{{
            scope === "audience_id"
              ? "群聊"
              : scope === "person_id"
                ? "用户"
                : "会话"
          }}</span
        >
      </div>
    </section>
    <section class="stack usage-results">
      <Feedback
        v-if="!data || error"
        :error="error"
        :loading="loading"
        @retry="reload"
      />
      <template v-else>
        <div class="usage-stats">
          <MetricCard
            v-for="([label, num, detail], i) in metrics"
            :key="label"
            v-bind="metricMarks[i]"
            :label="label"
            :value="num"
            ><small>{{ detail }}</small></MetricCard
          >
        </div>
        <section class="card stack usage-trend">
          <div class="row between wrap" v-if="category !== 'host'">
            <span>当前限额 · {{ summary }}</span
            ><UiButton class="link" @click="go('limits')">
              管理限额<ChevronRight />
            </UiButton>
          </div>
          <template v-if="totals.requests">
            <h2 class="row">
              <ChartSpline class="accent" />
              Token 趋势
              <HelpTip
                label="用量统计范围"
                :text="
                  category === 'host'
                    ? '普通聊天中服务商已上报的实际用量。'
                    : '服务商已上报的实际用量。缓存属于相应输入或输出总量。'
                "
              />
            </h2>
            <UsageTrend :rows="trend" :start="start" :end="end" />
            <div class="callout warn row between wrap" v-if="totals.missing">
              <span>{{ totals.missing }} 条请求缺少用量</span
              ><UiButton class="link" @click="filters.state = 'unknown'">
                查看明细<ChevronRight />
              </UiButton>
            </div>
          </template>
          <Feedback
            v-else
            empty="这个范围没有请求"
            description="可切换统计类型、调整日期或清空筛选。"
            ><UiButton class="link" @click="go('models')">
              查看服务商<ChevronRight /></UiButton
          ></Feedback>
        </section>
        <section class="card stack model-list">
          <div class="row between wrap">
            <h2 id="service-usage-title" tabindex="-1" class="row">
              <Cpu />按服务与模型统计
            </h2>
            <small v-if="data.services?.length"
              >{{ data.services.length }} 项 · Token</small
            >
          </div>
          <p v-if="!data.services?.length" class="muted">
            这个范围内暂无模型调用，产生用量后会按服务和模型汇总。
          </p>
          <div v-else class="service-grid">
            <article
              v-for="(item, i) in data.services"
              :key="i"
              class="service"
            >
              <header class="row between">
                <div class="grow">
                  <h3>{{ item.model || "未识别模型" }}</h3>
                  <small>{{ item.provider_id || "未识别服务" }}</small>
                </div>
                <span class="badge">{{ amount(item.calls) }} 条记录</span>
              </header>
              <dl>
                <div>
                  <dt>实际输入</dt>
                  <dd>{{ amount(item.input) }}</dd>
                </div>
                <div>
                  <dt>实际输出</dt>
                  <dd>{{ amount(item.output) }}</dd>
                </div>
                <div>
                  <dt>输入缓存</dt>
                  <dd>
                    {{ item.cached == null ? "未上报" : amount(item.cached) }}
                  </dd>
                </div>
                <div>
                  <dt>输出缓存</dt>
                  <dd>
                    {{
                      item.output_cached == null
                        ? "未上报"
                        : amount(item.output_cached)
                    }}
                  </dd>
                </div>
              </dl>
            </article>
          </div>
        </section>
        <section class="card cache-meta">
          <DialogRow
            id="cache"
            :auto-open="state.args.focus === 'cache'"
            title="缓存、耗时与费用"
            :summary="'缓存读取 ' + amount(totals.cached)"
            wide
          >
            <div class="fields wide">
              <div>
                <div class="fact">
                  <span
                    >缓存读取<HelpTip
                      label="缓存读取率"
                      text="读取率只统计有缓存明细的输入。长输入从 1,024 Token 起算。预留中和已释放的记录不计入未上报。" /></span
                  ><b>{{ amount(totals.cached) }}</b>
                </div>
                <div class="fact">
                  已知未命中<b>{{ amount(totals.uncached) }}</b>
                </div>
                <div class="fact">
                  含缓存明细的输入占比<b>{{ percent(totals.coverage) }}</b>
                </div>
                <div class="fact">
                  零命中 / 其中长输入<b
                    >{{ amount(totals.zero_hits) }} /
                    {{ amount(totals.long_zero) }}</b
                  >
                </div>
                <div class="fact">
                  未上报 / 不支持<b
                    >{{
                      amount(
                        (totals.missing_cache || 0) - (totals.unsupported || 0),
                      )
                    }}
                    / {{ amount(totals.unsupported) }}</b
                  >
                </div>
              </div>
              <div>
                <div class="fact">
                  推理 Token<b>{{ amount(totals.reasoning) }}</b>
                </div>
                <div class="fact">
                  缓存写入<b>{{ amount(totals.cache_write) }}</b>
                </div>
                <div class="fact">
                  <span
                    >延迟 P95<HelpTip
                      label="延迟 P95"
                      text="按最近最多 1,000 条有耗时的记录计算，排除预留中和已释放的记录。95% 的请求耗时不超过该数值。" /></span
                  ><b>{{ amount(totals.p95) }} ms</b>
                </div>
                <div class="fact">
                  失败请求<b>{{ amount(totals.failures) }}</b>
                </div>
                <div class="fact">
                  已取消<b>{{ amount(totals.cancelled) }}</b>
                </div>
                <div class="fact">
                  已定价 {{ totals.priced }} 次<b>{{ cost(totals.cost) }}</b>
                </div>
              </div>
            </div>
            <h2>
              提示词发生变化的位置<HelpTip
                label="前缀变化统计范围"
                text="对比当前角色最近 15 分钟内获授权的普通聊天。按模型和会话分别统计，独立于日期筛选。"
              />
            </h2>
            <div class="fields" v-if="Object.keys(data.prefix || {}).length">
              <div class="fact" v-for="(title, key) in changes" :key="key">
                {{ title }}<b>{{ data.prefix[key] || 0 }} 次</b>
              </div>
            </div>
            <p v-else class="muted">
              暂无可比的相邻请求。<UiButton
                class="link"
                @click="go('privacy', { focus: 'feature-fingerprints' })"
              >
                前缀变化诊断<ChevronRight />
              </UiButton>
            </p>
          </DialogRow>
        </section>
      </template>
    </section>
    <section v-if="rows.length" class="card stack">
      <div class="row between">
        <h2 class="row"><History />请求明细</h2>
        <UiButton class="link" @click="go('limits')">
          查看限额<ChevronRight />
        </UiButton>
      </div>
      <div class="compact-list">
        <UiButton
          v-for="r in rows"
          :key="r.id"
          class="row full usage-row"
          @click="choose(r)"
        >
          <div class="grow">
            <strong>{{ modules[r.module] || r.module }}</strong>
            <p>{{ r.model || "未识别模型" }} · {{ when(r.started_at) }}</p>
          </div>
          <div class="grow">
            <b>{{
              amount(r.input_tokens) +
              " 入 / " +
              amount(r.output_tokens) +
              " 出"
            }}</b>
            <p>
              输入缓存 {{ cache(r) }} · 输出缓存
              {{ r.output_cached == null ? "未上报" : amount(r.output_cached) }}
            </p>
          </div>
          <span
            :class="[
              'badge',
              tint(
                r.error === 'cancelled'
                  ? 'cancelled'
                  : r.error
                    ? 'failed'
                    : r.state,
              ),
            ]"
            :title="r.error ? errors[r.error] : undefined"
            >{{ requestStatus(r) }}</span
          >
        </UiButton>
      </div>
      <UiButton
        v-if="cursor"
        class="soft"
        @click="more"
        :disabled="!!state.busy"
      >
        加载更多
      </UiButton>
    </section>
  </div>
  <Sheet v-if="pending" center title="筛选用量" @close="pending = undefined">
    <div class="fields">
      <label class="field"
        >任务模块<SearchSelect
          v-model="pending.module"
          label="任务模块"
          :options="{ '': '全部模块', ...modules }"
      /></label>
      <label class="field"
        >模型名称<UiInput
          v-model.trim="pending.model"
          maxlength="120"
          placeholder="输入完整模型名称"
      /></label>
      <label class="field"
        >对象范围<SearchSelect
          v-model="pending.scope"
          @change="pending.target = ''"
          label="对象范围"
          :options="{
            contact_id: '单个会话',
            audience_id: '整个群组',
            person_id: '个人账号',
          }"
      /></label>
      <div class="field">
        对象<AudiencePicker
          v-model="pending.target"
          :key="pending.scope"
          nullable
          :kind="pending.scope === 'audience_id' ? 'group' : ''"
          :field="
            pending.scope === 'person_id'
              ? 'person'
              : pending.scope === 'audience_id'
                ? 'audience'
                : 'id'
          "
          :filter="(x) => pending?.scope !== 'person_id' || !!x.person"
          placeholder="不限对象"
        />
      </div>
      <label class="field"
        >结算状态<SearchSelect
          v-model="pending.state"
          label="结算状态"
          :options="{
            '': '全部状态',
            unknown: status.unknown,
            settled: status.settled,
            reserved: status.reserved,
            released: status.released,
          }"
      /></label>
      <div class="row between">
        <label class="check"
          ><UiInput
            type="checkbox"
            v-model="pending.failure"
          />仅失败请求</label
        >
      </div>
    </div>
    <template #footer>
      <UiButton
        class="link"
        @click="pending = { ...emptyFilters, target: '', scope: 'contact_id' }"
      >
        清空条件
      </UiButton>
      <span class="grow" />
      <UiButton class="secondary" @click="pending = undefined">取消</UiButton>
      <UiButton class="primary" @click="applyFilters">应用筛选</UiButton>
    </template>
  </Sheet>
  <Sheet
    v-if="step"
    center
    :title="
      step === 'export'
        ? '导出用量'
        : step === 'detail'
          ? '请求明细'
          : '人工对账'
    "
    @close="step = ''"
  >
    <p v-if="step === 'export'">
      导出当前角色「{{ categories[category] }}」在 {{ start }} 至
      {{ end }} 的筛选结果，包含统计数据与请求编号。
    </p>
    <template v-else-if="chosen">
      <div class="softbox">
        <h3>
          {{ modules[chosen.module] }} · {{ chosen.model || "未识别模型" }}
        </h3>
        <p>
          {{ chosen.provider_id }} · {{ when(chosen.started_at) }} ·
          {{ requestStatus(chosen) }}
        </p>
        <small>编号 {{ chosen.id }}</small>
      </div>
      <p
        :class="['callout', chosen.error === 'cancelled' ? '' : 'bad']"
        v-if="chosen.error"
      >
        {{
          errors[chosen.error] ||
          (/^http_[345]\d\d$/.test(chosen.error)
            ? "模型服务错误（HTTP " + chosen.error.slice(5) + "）"
            : "请求未正常结束")
        }}
      </p>
      <template v-if="step === 'detail'">
        <div>
          <div v-for="(l, k) in details" :key="k" class="fact">
            {{ l }}<b>{{ amount(chosen[k]) }}</b>
          </div>
          <div class="fact">
            缓存读取<b>{{ cache(chosen) }}</b>
          </div>
          <div class="fact">
            估算费用<b>{{ cost(chosen.cost) }}</b>
          </div>
        </div>
      </template>
      <template v-else>
        <p class="callout warn">
          请以服务商账单为准。结算后不能再次修改。确认未计费时才可释放预留。
        </p>
        <label class="check"
          ><UiInput
            type="checkbox"
            v-model="actual.release"
          />已核实未计费，释放本次预留</label
        >
        <div class="fields" v-if="!actual.release">
          <label class="field"
            >输入总量<UiInput
              v-model.number="actual.input"
              type="number"
              min="0"
          /></label>
          <label class="field"
            >已知输出<UiInput
              v-model.number="actual.output"
              type="number"
              min="0"
          /></label>
          <label class="field"
            >其中缓存读取<UiInput
              v-model.number="actual.cached"
              type="number"
              min="0"
              placeholder="留空表示未知"
          /></label>
        </div>
      </template>
    </template>
    <template #footer>
      <UiButton
        class="secondary"
        @click="step === 'reconcile' ? (step = 'detail') : (step = '')"
      >
        返回
      </UiButton>
      <UiButton
        v-if="step === 'export'"
        class="primary"
        :disabled="!!state.busy"
        @click="download"
      >
        确认导出
      </UiButton>
      <UiButton
        v-else-if="step === 'detail' && chosen?.state === 'unknown'"
        class="primary"
        @click="step = 'reconcile'"
      >
        <ClipboardCheck />人工对账
      </UiButton>
      <UiButton
        v-else-if="step === 'reconcile'"
        class="primary"
        @click="save"
        :disabled="
          !!state.busy ||
          (!actual.release &&
            (!Number.isInteger(actual.input) ||
              !Number.isInteger(actual.output)))
        "
      >
        <Check />确认结算
      </UiButton>
    </template>
  </Sheet>
</template>
<style scoped>
.usage-layout {
  container: report / inline-size;
}
.usage-layout,
.usage-results {
  gap: var(--gap);
}
.usage-filters {
  padding-block: 18px;
  gap: 15px;
}
.usage-filters .segmented {
  min-width: 0;
}
.usage-filters .segmented button {
  font-size: 13px;
  padding-inline: 13px;
}
.usage-filters .secondary {
  min-height: 36px;
  padding: 7px 13px;
}
.usage-filters .chips span {
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
}
.report-date {
  max-width: 100%;
  gap: 9px;
}
.report-date .ui-date {
  width: 156px;
  flex: 1;
}
.usage-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: clamp(12px, 1.6cqi, 20px);
}
.usage-trend > .row:first-child:not(h2) {
  padding: 8px 14px;
  background: var(--subtle);
  border-radius: 15px;
  font-size: 13px;
}
.usage-trend .link {
  min-height: 26px;
}
.usage-layout h2 svg {
  width: 19px;
  height: 19px;
  color: var(--brand);
}
.service-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(340px, 100%), 1fr));
  gap: 12px;
}
.service {
  background: var(--subtle);
  border-radius: 16px;
  padding: 16px 18px;
  content-visibility: auto;
  contain-intrinsic-size: auto 154px;
}
.service .badge {
  font-weight: 600;
  color: var(--brand);
  background: var(--surface);
  max-width: 42%;
  white-space: normal;
}
.service h3 {
  font-size: 15px;
}
.service dl {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(107px, 45%), 1fr));
  margin: 14px 0 0;
  gap: 10px;
}
.service dd {
  font-size: 16px;
  font-weight: 620;
  margin: 1px 0 0;
}
.service dt {
  font-size: 12px;
  color: var(--muted);
}
.cache-meta {
  padding-block: 10px;
}
@container report (width < 906px) {
  .usage-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container report (width < 690px) {
  .usage-filters {
    padding: 14px;
    gap: 10px;
  }
  .usage-filters .segmented {
    width: 100%;
    display: flex;
  }
  .usage-filters .segmented button {
    padding-inline: 5px;
    font-size: 12px;
  }
  .usage-filters .toolbar {
    gap: 10px;
  }
  .usage-filters .toolbar > .row,
  .report-date {
    width: 100%;
  }
  .usage-filters .toolbar .row {
    justify-content: flex-end;
  }
  .range-picker {
    flex-direction: row;
    align-items: center;
  }
  .range-picker small {
    width: 100%;
  }
  .report-date .ui-date {
    min-width: 0;
  }
  .usage-trend > .row:first-child:not(h2) {
    gap: 6px;
    align-items: center;
  }
  .report-date :deep(input.ui-input[type="text"]) {
    padding-inline: 8px 27px;
    font-size: 12px;
  }
  .usage-filters .toolbar .secondary {
    font-size: 13px;
    padding-inline: 10px;
  }
  .service {
    padding: 13px;
  }
}
@container report (width < 340px) {
  .usage-filters .segmented button {
    font-size: 11px;
    padding-inline: 3px;
  }
  .report-date {
    flex-wrap: wrap;
  }
  .report-date .ui-date {
    flex-basis: 100%;
  }
  .report-date small {
    display: none;
  }
}
.usage-row {
  text-align: left;
}
.usage-row:hover strong {
  color: var(--accent);
}
.usage-row p {
  font-size: 13px;
}
@media (max-width: 580px) {
  .usage-row {
    font-size: 13px;
    gap: 8px;
  }
  .usage-row p {
    font-size: 12px;
  }
}
</style>
