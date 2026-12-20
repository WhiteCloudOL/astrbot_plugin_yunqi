<script setup lang="ts">
import { computed, watch } from "vue";
import { Heart, Lock, ChevronRight } from "@lucide/vue";
import { go, type Row } from "../state";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";

const props = defineProps<{
  form: Row;
  person: Row;
  config?: Row;
  invalid: boolean;
  changed: boolean;
}>();
const rel = computed(() => props.form.relation);
const low = computed(() =>
  props.invalid ? 0 : props.form.profile.relation_min,
);
const high = computed(() =>
  props.invalid ? 100 : props.form.profile.relation_max,
);
function axes(row: Row) {
  return [row.familiarity, row.trust, row.shared] as const;
}
const raw = computed(
  () =>
    (9 * rel.value.familiarity + 7 * rel.value.trust + 4 * rel.value.shared) /
    20,
);
const score = computed(() =>
  Math.max(low.value, Math.min(high.value, raw.value)),
);
const preset = computed(() => {
  const templates = props.config?.templates;
  return templates && Object.hasOwn(templates, rel.value.template)
    ? templates[rel.value.template]
    : undefined;
});
const defaults = computed(
  () => preset.value || { familiarity: 0, trust: 0, shared: 0 },
);
const changedAxes = computed(() =>
  axes(rel.value).some((value, i) => value !== axes(defaults.value)[i]),
);
const stage = computed(() => {
  const saved = props.person.relation.attitude;
  if (!props.changed && saved.end >= low.value && saved.start <= high.value)
    return saved;
  return props.config?.stages?.find(
    (s: Row) =>
      s.start <= Math.floor(score.value) && s.end >= Math.floor(score.value),
  );
});
const strength = computed(() => {
  const p = props.person;
  if (
    !props.changed ||
    props.invalid ||
    !["record", "reference", "relation"].every(
      (key) => p.effects?.[key]?.allowed,
    )
  )
    return p.interaction_strength;
  const n = score.value;
  let weight = Math.min(200, Math.round(p.initiative_weight * (1 + n / 250)));
  if (!p.primary && p.kind === "private") {
    if (n < 20 || stage.value?.tone === "new")
      weight = Math.min(weight, 35 + Math.min(29, Math.floor(n * 1.5)));
    else if (n < 45 || stage.value?.tone === "familiar")
      weight = Math.min(weight, 70 + Math.min(24, Math.floor(n) - 20));
  }
  return weight;
});
const attitude = computed(
  () =>
    stage.value &&
    [
      stage.value.style,
      stage.value.joke,
      stage.value.initiative,
      stage.value.boundary,
    ]
      .filter(Boolean)
      .join(" · "),
);
let anchor: ReturnType<typeof axes> | undefined;
let moving = false;
watch(
  () => [rel.value, ...axes(rel.value)],
  () => {
    if (!moving) anchor = undefined;
  },
  { flush: "sync" },
);

function reset() {
  const { familiarity, trust, shared } = defaults.value;
  Object.assign(rel.value, { familiarity, trust, shared });
}

function adjust(event: Event) {
  const input = event.currentTarget as HTMLInputElement;
  const typing = input.type === "number" && event.type === "input";
  if (
    typing &&
    (!input.validity.valid || !Number.isFinite(input.valueAsNumber))
  )
    return;
  if (props.invalid || !Number.isFinite(input.valueAsNumber)) {
    input.value = String(score.value);
    return;
  }
  const goal = Math.max(low.value, Math.min(high.value, input.valueAsNumber));
  const units = Math.round(goal * 20);
  // Keep a single reference across a drag, including trips to either endpoint.
  anchor ??= axes(rel.value);
  const [f, t, s] = anchor;
  const before = 9 * f + 7 * t + 4 * s;
  const edge = units < before ? 0 : 100;
  const ratio =
    units === before ? 1 : (units - 20 * edge) / (before - 20 * edge);
  const ideal = anchor.map((v) => edge + (v - edge) * ratio);
  // The weights are 9:7:4. Among exact integer triples prefer the nearest
  // proportional one. Fractional scores near an endpoint may be unattainable.
  const equal = Math.round(units / 20);
  let best = [equal, equal, equal];
  let error = Math.abs(20 * equal - units);
  let distance = Infinity;
  for (let a = 0; a <= 100; a++) {
    const rest = units - 9 * a;
    const first = Math.max(0, Math.ceil((rest - 400 - error) / 7));
    const last = Math.min(100, Math.floor((rest + error) / 7));
    for (let b = first; b <= last; b++) {
      const c = Math.max(0, Math.min(100, Math.round((rest - 7 * b) / 4)));
      const sum = 9 * a + 7 * b + 4 * c;
      const diff = Math.abs(units - sum);
      if (diff > error || sum < 20 * low.value || sum > 20 * high.value)
        continue;
      const cost =
        (a - ideal[0]) ** 2 + (b - ideal[1]) ** 2 + (c - ideal[2]) ** 2;
      if (diff < error || cost < distance) {
        best = [a, b, c];
        error = diff;
        distance = cost;
      }
    }
  }
  moving = true;
  const [familiarity, trust, shared] = best;
  Object.assign(rel.value, { familiarity, trust, shared });
  moving = false;
  if (!typing) input.value = String(score.value);
}
</script>
<template>
  <article id="closeness" tabindex="-1" class="softbox closeness stack tight">
    <div class="row between wrap">
      <h3 class="row">
        <Heart />亲密度<HelpTip
          label="亲密度"
          text="由熟悉度 45%、信任 35% 和共同经历 20% 合成。有效交流每天最多累计四次熟悉度变化，互动反馈与共同经历也会影响关系；锁定后停止自动调整。"
        />
      </h3>
      <span class="row status">
        <Lock v-if="rel.locked" aria-label="已锁定自动调整" />
        <strong v-if="stage">{{ stage.name }}</strong>
        <HelpTip v-if="attitude" label="当前关系阶段" :text="attitude" />
      </span>
    </div>
    <div class="row dial">
      <input
        type="range"
        aria-label="调整亲密度"
        :aria-valuetext="String(score)"
        :value="score"
        :min="low"
        :max="high"
        step="1"
        :disabled="invalid || low === high"
        @input="adjust"
      />
      <input
        type="number"
        aria-label="亲密度分数"
        :value="score"
        :min="low"
        :max="high"
        step="any"
        :disabled="invalid || low === high"
        @input="adjust"
        @change="adjust"
      />
      <ResetButton
        label="亲密度"
        :title="preset ? '恢复当前预设的亲密度' : '恢复默认亲密度'"
        :disabled="invalid || !config || !changedAxes"
        @reset="reset"
      />
    </div>
    <small v-if="!invalid && (low || high !== 100)" class="range-note">
      {{
        low === high ? "亲密度固定为 " + low : "可调范围 " + low + " 至 " + high
      }}
      <span v-if="raw !== score"> · 三项合计 {{ raw }}</span>
    </small>
    <div class="row between wrap">
      <span class="row status">
        <small v-if="strength" class="weight">
          互动强度
          <template v-if="strength !== person.interaction_strength"
            >{{ person.interaction_strength }}% →
          </template>
          <b>{{ strength }}%</b>
        </small>
        <small v-else>已暂停自主联系</small>
        <HelpTip
          label="互动强度"
          :text="
            (person.primary ? '主要用户' : '默认') +
            '基础强度为 ' +
            person.initiative_weight +
            '%。亲密度影响主动联系和群聊接话的意愿，最高为 200%。初识时通常只跟进对方参与过的话题。'
          "
        />
      </span>
      <button class="link" @click="go('persona', { focus: 'stages' })">
        编辑关系阶段<ChevronRight />
      </button>
    </div>
  </article>
</template>
<style scoped>
.closeness .status,
.closeness h3 {
  gap: 5px;
}
.closeness h3 > svg {
  color: var(--accent);
  margin-right: 3px;
}
.weight {
  font-variant-numeric: tabular-nums;
}
.weight b {
  color: var(--accent);
}
.status > svg {
  color: var(--muted);
  width: 15px;
}
.status strong {
  color: var(--accent);
}
.dial {
  gap: 8px;
}
.dial input[type="range"] {
  flex: 1;
  margin: 0;
  min-height: 36px;
}
.dial input[type="number"] {
  width: 86px;
  flex: none;
  text-align: center;
  color: var(--accent);
  padding: 6px;
  font-size: 17px;
  font-weight: 650;
}
.range-note {
  color: var(--muted);
}
</style>
