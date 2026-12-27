<script setup lang="ts">
import { computed, watch } from "vue";
import {
  Heart,
  Lock,
  ChevronRight,
  SlidersHorizontal,
  ChevronDown,
} from "@lucide/vue";
import { go, type Row } from "../state";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{
  form: Row;
  person: Row;
  config?: Row;
  invalid: boolean;
  changed: boolean;
}>();
const rel = computed(() => props.form.relation);
const scales = { familiarity: "熟悉度", trust: "信任度", shared: "共同经历" };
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
  <article id="closeness" tabindex="-1" class="closeness stack tight">
    <div class="row between wrap">
      <h3 class="row">
        <Heart fill="var(--berry)" />{{
          person.kind === "member" ? "本群亲密度" : "亲密度"
        }}<HelpTip
          label="亲密度"
          text="由熟悉度 45%、信任 35% 和共同经历 20% 合成。有效交流每天最多累计四次熟悉度变化，互动反馈与共同经历也会影响关系。锁定后停止自动调整。"
        />
        <span v-if="stage" class="stage">{{ stage.name }}</span>
        <HelpTip v-if="attitude" label="当前关系阶段" :text="attitude" />
      </h3>
      <span class="row status">
        <Lock v-if="rel.locked" aria-label="已锁定自动调整" />
        {{ rel.locked ? "已锁定" : "锁定关系" }}
        <Toggle label="锁定关系" v-model="rel.locked" />
      </span>
    </div>
    <div class="bond" :class="{ locked: rel.locked }">
      <div
        class="score"
        role="meter"
        aria-label="亲密度"
        :aria-valuenow="score"
        aria-valuemin="0"
        aria-valuemax="100"
      >
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle cx="50" cy="50" r="44" stroke="var(--line)" />
          <circle
            cx="50"
            cy="50"
            r="44"
            stroke="var(--berry)"
            pathLength="100"
            :stroke-dasharray="score + ' 100'"
            transform="rotate(-90 50 50)"
          />
        </svg>
        <strong :class="{ decimal: !Number.isInteger(score) }">{{
          score
        }}</strong>
        <small>满分 100</small>
      </div>
      <div class="scales">
        <label v-for="(name, key) in scales" :key="key">
          <span>{{ name }}</span>
          <UiInput
            type="range"
            :aria-label="name"
            min="0"
            max="100"
            v-model.number="rel[key]"
            :disabled="!!rel.locked"
          />
          <b>{{ rel[key] }}</b>
        </label>
      </div>
    </div>
    <div class="fine-tune">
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

      <details class="adjust">
        <summary><SlidersHorizontal />调整总分<ChevronDown /></summary>
        <div class="row dial">
          <UiInput
            type="range"
            aria-label="调整亲密度"
            :aria-valuetext="String(score)"
            :value="score"
            :min="low"
            :max="high"
            step="1"
            :disabled="invalid || low === high || rel.locked"
            @input="adjust"
          />
          <UiInput
            type="number"
            aria-label="亲密度分数"
            :value="score"
            :min="low"
            :max="high"
            step="any"
            :disabled="invalid || low === high || rel.locked"
            @input="adjust"
            @change="adjust"
          />
          <ResetButton
            label="亲密度"
            :title="preset ? '恢复当前预设的亲密度' : '恢复默认亲密度'"
            :disabled="invalid || !config || !changedAxes || rel.locked"
            @reset="reset"
          />
        </div>
        <div class="row stage-link">
          <UiButton class="link" @click="go('persona', { focus: 'stages' })">
            编辑关系阶段<ChevronRight />
          </UiButton>
        </div>
      </details>
    </div>
    <small v-if="!invalid && (low || high !== 100)" class="range-note">
      {{
        low === high ? "亲密度固定为 " + low : "可调范围 " + low + " 至 " + high
      }}
      <span v-if="raw !== score"> · 三项合计 {{ raw }}</span>
    </small>
  </article>
</template>
<style scoped>
.closeness {
  container-type: inline-size;
}
.bond {
  display: grid;
  grid-template-columns: minmax(85px, 116px) minmax(0, 1fr);
  align-items: center;
  gap: clamp(15px, 4cqi, 34px);
  padding: 20px clamp(12px, 4cqi, 28px);
  border-radius: 19px;
  background: linear-gradient(
    108deg,
    color-mix(in srgb, var(--soft) 60%, var(--surface)),
    var(--surface) 87%
  );
  border: 1px solid var(--line);
  margin-top: 5px;
}
.score {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  aspect-ratio: 1;
  font-variant-numeric: tabular-nums;
}
.score svg {
  width: 100%;
  height: 100%;
  fill: none;
  stroke-width: 7;
  stroke-linecap: round;
  position: absolute;
  inset: 0;
}
.score circle {
  transition: stroke-dasharray 0.4s var(--ease-smooth);
}
.score strong {
  font-size: 33px;
  line-height: 1.2;
  color: var(--brand);
  font-weight: 750;
}
.score strong.decimal {
  font-size: 22px;
}
.score small {
  color: var(--muted);
  font-size: 11px;
}
.scales {
  display: grid;
  gap: 7px;
  min-width: 0;
}
.scales label {
  display: grid;
  grid-template-columns: 4.4em minmax(0, 1fr) 2em;
  gap: 10px;
  align-items: center;
  font-size: 14px;
  font-weight: 550;
}
.scales b {
  color: var(--brand);
  font-variant-numeric: tabular-nums;
  text-align: right;
}
.scales input[type="range"] {
  width: 100%;
  margin: 0;
  min-width: 0;
}
.locked .scales {
  color: var(--muted);
}
.fine-tune {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  min-height: 29px;
}
.fine-tune > .status {
  grid-column: 1;
  grid-row: 1;
  align-self: start;
  min-height: 30px;
  pointer-events: none;
  z-index: 1;
}
.fine-tune > .status :deep(button) {
  pointer-events: auto;
}
.adjust {
  grid-column: 1/-1;
  grid-row: 1;
}
.adjust summary {
  display: flex;
  align-items: center;
  gap: 6px;
  list-style: none;
  min-height: 30px;
  width: fit-content;
  margin-left: auto;
  font-weight: 550;
  transition: color 0.2s;
}
.adjust summary::-webkit-details-marker {
  display: none;
}
.adjust summary:hover,
.adjust[open] summary {
  color: var(--brand);
}
.adjust summary:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: 2px;
}
.adjust summary svg {
  width: 15px;
  height: 15px;
}
.adjust[open] summary svg:last-child {
  transform: rotate(180deg);
}
.stage-link {
  justify-content: flex-end;
  margin-top: 7px;
}
.stage-link .link {
  font-size: 13px;
}
.adjust summary {
  cursor: pointer;
  color: var(--muted);
  font-size: 13px;
}
.adjust[open] summary {
  margin-bottom: 10px;
}
.status {
  font-size: 13px;
  color: var(--muted);
}
.stage {
  font-size: 12px;
  padding: 3px 10px;
  border-radius: 999px;
  color: var(--lilac);
  background: var(--lilac-bg);
}
@container (max-width:435px) {
  .bond {
    grid-template-columns: 82px minmax(0, 1fr);
    gap: 14px;
    padding: 15px 12px;
  }
  .scales label {
    grid-template-columns: minmax(0, 1fr) 2em;
    grid-template-areas: "label value" "control control";
    row-gap: 0;
  }
  .scales label b {
    grid-area: value;
  }
  .scales label :deep(input) {
    grid-area: control;
  }
  .scales {
    gap: 2px;
  }
  .score strong {
    font-size: 21px;
  }
  .score strong.decimal {
    font-size: 16px;
  }
  .score small {
    font-size: 10px;
  }
  .scales label {
    font-size: 12px;
    gap: 5px;
  }
}
@container (max-width:284px) {
  .fine-tune {
    display: flex;
    flex-direction: column;
    align-items: stretch;
  }
  .fine-tune > .status {
    align-self: auto;
  }
  .adjust summary {
    margin-left: 0;
  }
  .bond {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .score {
    width: 80px;
    justify-self: center;
  }
  .scales label {
    font-size: 13px;
    gap: 8px;
  }
}
.closeness .status,
.closeness h3 {
  gap: 5px;
  flex-wrap: wrap;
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
