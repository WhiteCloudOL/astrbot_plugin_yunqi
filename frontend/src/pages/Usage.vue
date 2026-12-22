<script setup lang="ts">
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
        ["world", "global"].includes(q.dimension) &&
        q.period !== "call" &&
        ["total", "injection"].includes(q.metric),
    )
    .sort((a, b) => a.remaining - b.remaining)[0];
  if (!basic)
    return budgets.value.length
      ? "总量不限 · 有 " + budgets.value.length + " 项单独限额"
      : "不限";
  return (
    (basic.dimension === "world" ? "角色" : "所有角色") +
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
  r.cache_state === "unsupported"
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
  ["调用次数", amount(totals.value.requests), ""],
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
  <div class="stack">
    <div class="toolbar">
      <div class="segmented">
        <button
          v-for="(name, k) in categories"
          :key="k"
          :class="{ active: category === k }"
          @click="page(k)"
        >
          {{ name }}
        </button>
      </div>
      <div class="row wrap">
        <button
          class="secondary"
          aria-haspopup="dialog"
          @click="pending = { ...filters, target, scope }"
        >
          <SlidersHorizontal />筛选{{ filterCount ? " · " + filterCount : "" }}
        </button>
        <button v-if="filterCount" class="link" @click="reset">清空筛选</button>
        <button
          class="secondary"
          @click="step = 'export'"
          :disabled="!data || !totals.requests || loading"
        >
          <Download />导出
        </button>
        <button class="icon" aria-label="刷新统计" @click="reload(true)">
          <RefreshCw />
        </button>
      </div>
    </div>
    <section class="card stack">
      <div class="toolbar">
        <div class="row report-date">
          <input type="date" aria-label="开始日期" v-model="start" /><small
            >至</small
          ><input type="date" aria-label="截止日期" v-model="end" />
        </div>
        <div class="row wrap">
          <button
            class="link"
            v-for="(name, n) in ['今天', '近 7 天', '近 30 天']"
            :key="name"
            @click="
              end = day();
              start = shift(end, -[0, 6, 29][n]);
            "
          >
            {{ name }}</button><small>{{ zoneName() }}</small>
        </div>
      </div>
      <Feedback
        v-if="!data || error"
        :error="error"
        :loading="loading"
        @retry="reload"
      />
      <template v-else>
        <div class="stats-strip usage-stats">
          <div v-for="[label, num, detail] in metrics" :key="label">
            <small>{{ label }}</small><strong>{{ num }}</strong
            ><small v-if="detail">{{ detail }}</small>
          </div>
        </div>
        <div class="row between wrap" v-if="category !== 'host'">
          <span>当前限额 · {{ summary }}</span
          ><button class="link" @click="go('limits')">
            管理限额<ChevronRight />
          </button>
        </div>
        <template v-if="totals.requests">
          <h3 class="row">
            Token 趋势
            <HelpTip
              label="用量统计范围"
              :text="
                category === 'host'
                  ? '普通聊天中服务商已上报的实际用量。'
                  : '服务商已上报的实际用量。缓存属于相应输入或输出总量。'
              "
            />
          </h3>
          <UsageTrend :rows="trend" :start="start" :end="end" />
          <section v-if="data.services?.length" class="stack tight">
            <div class="row between">
              <h3>按服务与模型统计</h3>
              <small>{{ data.services.length }} 项</small>
            </div>
            <div class="service-table">
              <table>
                <thead>
                  <tr>
                    <th>服务 / 模型</th>
                    <th>调用</th>
                    <th>实际输入</th>
                    <th>输入缓存</th>
                    <th>实际输出</th>
                    <th>输出缓存</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(item, i) in data.services" :key="i">
                    <td>
                      <b>{{ item.model || "未识别模型" }}</b><small>{{
                        item.provider_id || "未识别服务"
                      }}</small>
                    </td>
                    <td>{{ amount(item.calls) }}</td>
                    <td>{{ amount(item.input) }}</td>
                    <td>
                      {{ item.cached == null ? "未上报" : amount(item.cached) }}
                    </td>
                    <td>{{ amount(item.output) }}</td>
                    <td>
                      {{
                        item.output_cached == null
                          ? "未上报"
                          : amount(item.output_cached)
                      }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
          <div class="callout warn row between wrap" v-if="totals.missing">
            <span>{{ totals.missing }} 条请求缺少用量</span
            ><button class="link" @click="filters.state = 'unknown'">
              查看明细<ChevronRight />
            </button>
          </div>
        </template>
        <Feedback
          v-else
          empty="这个范围没有请求"
          description="可切换统计类型、调整日期或清空筛选。"
          ><button class="link" @click="go('models')">
            查看服务商<ChevronRight /></button
        ></Feedback>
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
                    text="读取率仅统计有缓存明细的输入。长输入从 1,024 Token 起算。" /></span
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
                    text="按最近最多 1,000 条已报告样本计算。95% 的请求耗时不超过该数值。" /></span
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
          <h3>
            提示词发生变化的位置<HelpTip
              label="前缀变化统计范围"
              text="对比当前角色最近 15 分钟内获授权的普通聊天。按模型和会话分别统计，独立于日期筛选。"
            />
          </h3>
          <div class="fields" v-if="Object.keys(data.prefix || {}).length">
            <div class="fact" v-for="(title, key) in changes" :key="key">
              {{ title }}<b>{{ data.prefix[key] || 0 }} 次</b>
            </div>
          </div>
          <p v-else class="muted">
            暂无可比的相邻请求。<button
              class="link"
              @click="go('privacy', { focus: 'feature-fingerprints' })"
            >
              前缀变化诊断<ChevronRight />
            </button>
          </p>
        </DialogRow>
      </template>
    </section>
    <section v-if="rows.length" class="card stack">
      <div class="row between">
        <h2>请求明细</h2>
        <button class="link" @click="go('limits')">
          查看限额<ChevronRight />
        </button>
      </div>
      <div class="compact-list">
        <button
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
            :class="['badge', tint(r.error === 'cancelled' ? 'cancelled' : r.error ? 'failed' : r.state)]"
            :title="r.error ? errors[r.error] : undefined"
          >{{ requestStatus(r) }}</span>
        </button>
      </div>
      <button v-if="cursor" class="soft" @click="more" :disabled="!!state.busy">
        加载更多
      </button>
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
        >模型名称<input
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
          ><input type="checkbox" v-model="pending.failure" />仅失败请求</label
        >
      </div>
    </div>
    <template #footer>
      <button
        class="link"
        @click="pending = { ...emptyFilters, target: '', scope: 'contact_id' }"
      >
        清空条件
      </button>
      <span class="grow" />
      <button class="secondary" @click="pending = undefined">取消</button>
      <button class="primary" @click="applyFilters">应用筛选</button>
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
      <p :class="['callout', chosen.error === 'cancelled' ? '' : 'bad']" v-if="chosen.error">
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
          ><input
            type="checkbox"
            v-model="actual.release"
          />已核实未计费，释放本次预留</label
        >
        <div class="fields" v-if="!actual.release">
          <label class="field"
            >输入总量<input v-model.number="actual.input" type="number" min="0"
          /></label>
          <label class="field"
            >已知输出<input
              v-model.number="actual.output"
              type="number"
              min="0"
          /></label>
          <label class="field"
            >其中缓存读取<input
              v-model.number="actual.cached"
              type="number"
              min="0"
              placeholder="留空表示未知"
          /></label>
        </div>
      </template>
    </template>
    <template #footer>
      <button
        class="secondary"
        @click="step === 'reconcile' ? (step = 'detail') : (step = '')"
      >
        返回
      </button>
      <button
        v-if="step === 'export'"
        class="primary"
        :disabled="!!state.busy"
        @click="download"
      >
        确认导出
      </button>
      <button
        v-else-if="step === 'detail' && chosen?.state === 'unknown'"
        class="primary"
        @click="step = 'reconcile'"
      >
        <ClipboardCheck />人工对账
      </button>
      <button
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
      </button>
    </template>
  </Sheet>
</template>
<style scoped>
.report-date {
  max-width: 100%;
  gap: 8px;
}
.report-date input {
  width: 151px;
  flex: 1;
  max-width: 100%;
}
.service-table {
  overflow-x: auto;
  border: 1px solid var(--line);
  border-radius: 12px;
}
.service-table table {
  width: 100%;
  border-collapse: collapse;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.service-table th,
.service-table td {
  padding: 12px 14px;
  border-bottom: 1px solid var(--line);
  white-space: nowrap;
}
.service-table th {
  color: var(--muted);
  font-size: 0.8rem;
  font-weight: 500;
  background: var(--subtle);
}
.service-table th:first-child,
.service-table td:first-child {
  text-align: left;
}
.service-table td:first-child small {
  display: block;
  margin-top: 4px;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.service-table tr:last-child td {
  border-bottom: none;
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
.usage-stats strong {
  font-size: clamp(16px, 1.7vw, 24px);
}
@media (max-width: 580px) {
  .usage-stats {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 15px;
  }
  .usage-stats > div:nth-child(odd) {
    border: 0;
  }
  .report-date input {
    padding-inline: 5px;
    font-size: 13px;
  }
  .usage-row {
    font-size: 13px;
    gap: 8px;
  }
  .usage-row p {
    font-size: 12px;
  }
}
</style>
