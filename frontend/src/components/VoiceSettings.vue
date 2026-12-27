<script setup lang="ts">
import { ref, computed } from "vue";
import {
  AudioLines,
  Headphones,
  SlidersHorizontal,
  Clock,
  AudioWaveform,
  ShieldCheck,
  ListMusic,
} from "@lucide/vue";
import { focus, go, ready, type Row } from "../state";
import { kinds } from "../labels";
import {
  useOutput,
  sources,
  reading,
  fallback,
  voiceIssue,
  voiceRanges,
} from "../output";
import OutputField from "./OutputField.vue";
import VoiceAudition from "./VoiceAudition.vue";
import ProviderPicker from "./ProviderPicker.vue";
import SearchSelect from "./SearchSelect.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import SourcePill from "../ui/SourcePill.vue";
import ResetButton from "./ResetButton.vue";
import HelpTip from "./HelpTip.vue";

defineProps<{
  embedded?: boolean;
  guide?: boolean;
  scene: string;
  overridesCount: number;
}>();
const e = useOutput();
const stage = ref<string>(e.settings.stages[0]?.key || "");
const kind = ref("interest");
const active = computed(() =>
  ["all", "direct", "broadcast", "air"].includes(e.channel),
);
const context = computed(() => e.settings);
// Group members have individual output and permission settings. Active contact
// rules and feature switches, however, belong to the group conversation.
const policyTarget = computed(() => ({
  level: e.payload.level,
  ...(e.payload.contact
    ? {
        contact: context.value.member
          ? context.value.audience
          : e.payload.contact,
      }
    : e.payload.endpoint
      ? { endpoint: e.payload.endpoint }
      : {}),
}));
const issue = computed(() => voiceIssue(e.value));
const stages = computed(() =>
  e.settings.stages.map((s: Row) => ({ value: s.key, title: s.name })),
);
const overrides = computed(() => {
  const relation = Object.keys(e.value.by_stage).length;
  const kinds = active.value ? Object.keys(e.value.by_kind).length : 0;
  return relation + kinds
    ? "已设 " + (relation + kinds) + " 项"
    : "跟随每轮概率";
});
const rhythm = computed(() => {
  const v = e.value;
  return (
    "每天 " +
    v.daily +
    " 条 · " +
    (v.quiet && v.quiet_start !== v.quiet_end
      ? v.quiet_start + "–" + v.quiet_end + " 勿扰"
      : "不限时段")
  );
});
const audition = ref(false);
const sameSource = computed(() =>
  ["source", "provider"].every(
    (k) => e.value[k] === (e.settings.overrides[k] ?? e.settings.inherited[k]),
  ),
);
const provider = computed(
  () =>
    (sameSource.value && context.value.provider) ||
    (e.value.source === "provider"
      ? e.value.provider
      : sources[e.value.source]),
);
const canPick = computed(() =>
  context.value.catalog.items.some(
    (item: Row) =>
      !item.disabled && context.value.catalog.rules.tts.ids.includes(item.id),
  ),
);
const pluginVoice = computed(
  () =>
    ["breeze", "external"].includes(e.value.source) ||
    provider.value === "BreezeTTS",
);
const sourceHint = computed(() => {
  if (e.value.source === "external") return "请在对应插件中试听";
  if (pluginVoice.value) return "试听时需选用已接入的会话";
  if (e.value.source === "follow") return "由当前会话的语音模型合成";
  return sameSource.value && context.value.provider
    ? "当前使用 " + context.value.provider
    : "按当前范围的语音模型设置合成";
});
function setChance(event: Event) {
  const input = event.target as HTMLInputElement;
  const n = input.valueAsNumber;
  const value = Number.isFinite(n)
    ? Math.max(0, Math.min(100, Math.round(n)))
    : e.value.chance;
  input.value = String(value);
  e.set("chance", value);
}
function override(
  form: ReturnType<typeof useOutput>,
  field: string,
  key: string,
  event: Event,
) {
  const dict = { ...form.value[field] };
  const raw = (event.target as HTMLInputElement).value;
  if (!raw) delete dict[key];
  else dict[key] = Number(raw);
  form.set(field, dict);
}
</script>
<template>
  <div class="voice-workspace" :class="{ embedded }">
    <section class="card voice-console">
      <div class="voice-core">
        <header class="row wrap between">
          <h2 class="row">
            <span class="mini-icon"><AudioLines /></span>语音回复
          </h2>
          <span class="status-chip"
            >{{ scene }} ·
            {{
              overridesCount
                ? "已单独修改 " + overridesCount + " 项"
                : e.channel === "all"
                  ? e.payload.level === "global"
                    ? "默认设置"
                    : "沿用上级设置"
                  : "场景默认"
            }}</span
          >
        </header>
        <OutputField
          name="voice"
          title="自动语音"
          help="按全局、平台、会话依次生效。单独调整过的会话会保留自己的设置。"
        />
        <OutputField
          name="source"
          title="语音来源"
          :options="sources"
          help="默认跟随模型页的语音设置，可在那里选择 BreezeTTS。"
        />
        <OutputField
          v-if="e.value.source === 'provider'"
          name="provider"
          title="语音服务商"
        >
          <ProviderPicker
            :catalog="context.catalog"
            :picks="{ tts: e.value.provider }"
            purpose="tts"
            :global="e.payload.level === 'global' && e.channel === 'all'"
            @choose="
              e.set('provider', $event);
              if (!$event) e.set('source', 'follow');
            "
          />
        </OutputField>
        <div v-else id="provider" tabindex="-1" class="inline-hint">
          <span>{{ sourceHint }}</span>
          <UiButton
            v-if="canPick"
            type="button"
            class="link"
            @click="
              e.set('source', 'provider');
              focus('provider');
            "
            >指定服务商</UiButton
          >
          <UiButton v-else type="button" class="link" @click="focus('source')"
            >切换来源</UiButton
          >
        </div>

        <OutputField
          name="transcript"
          title="附带文字原文"
          help="在对应语音前发送一次文字原文。"
        />
        <div
          v-if="
            !guide &&
            e.value.voice &&
            (context.authorization || (active && ready))
          "
          class="row wrap access"
        >
          <UiButton
            v-if="context.authorization"
            type="button"
            class="link"
            @click="
              go('people', {
                id: e.payload.contact,
                tab: 'access',
                focus: 'permission-voice',
              })
            "
          >
            {{
              context.authorization.allowed ? "已获语音许可" : "查看语音限制"
            }}
          </UiButton>
          <HelpTip
            v-if="context.authorization"
            label="语音许可来源"
            :text="context.authorization.source"
          />
          <template v-if="active && ready">
            <UiButton
              type="button"
              class="link"
              @click="
                go('privacy', {
                  ...policyTarget,
                  focus: 'feature-voice',
                })
              "
            >
              {{ context.member ? "本群主动语音" : "主动语音" }} ·
              {{ context.feature ? "已开启" : "已关闭" }}
            </UiButton>
            <UiButton
              type="button"
              class="link"
              @click="
                go('policy', {
                  ...policyTarget,
                  focus: 'voice-policy',
                })
              "
            >
              {{ context.member ? "本群联系策略" : "联系策略" }} ·
              {{ context.active_allowed ? "允许" : "未开启" }}
            </UiButton>
          </template>
        </div>
      </div>
      <div class="voice-preview" id="voice-audition" tabindex="-1">
        <header class="row between wrap">
          <div class="row tight"><Headphones /><strong>声音与概率</strong></div>
          <UiButton
            type="button"
            class="secondary listen"
            aria-haspopup="dialog"
            :disabled="!!issue"
            @click="audition = true"
            >单独试听<Headphones
          /></UiButton>
        </header>
        <div class="wave" aria-hidden="true">
          <i
            v-for="(height, i) in [
              12, 15, 23, 16, 26, 19, 27, 22, 12, 32, 22, 39, 29, 24, 12, 18,
              27, 44, 26, 18, 28, 35, 45, 39, 32, 29, 18, 12, 21, 27, 18, 12,
              30, 23, 14, 13, 23, 12, 17, 14, 9,
            ]"
            :key="i"
            :style="{ height: height + 'px' }"
            :class="{ lit: (i * 100) / 41 < e.value.chance }"
          />
        </div>
        <OutputField
          name="chance"
          title="每轮语音概率"
          help="每轮判断一次。设为 0% 时只发文字，100% 时对获准且适合朗读的内容使用语音。"
        >
          <div class="row range">
            <UiInput
              type="range"
              min="0"
              max="100"
              :value="e.value.chance"
              aria-label="语音概率滑块"
              @input="setChance"
            />
            <UiInput
              type="number"
              min="0"
              max="100"
              :value="e.value.chance"
              aria-label="每轮语音概率"
              @change="setChance"
            />
            <span>%</span>
          </div>
          <div class="chance-steps" role="group" aria-label="常用语音概率">
            <UiButton
              v-for="n in [0, 15, 30, 50, 100]"
              :key="n"
              :aria-pressed="e.value.chance === n"
              :aria-label="'语音概率设为 ' + n + '%'"
              @click="e.set('chance', n)"
              >{{ n }}%</UiButton
            >
          </div>
        </OutputField>

        <p v-if="issue" role="alert" class="danger-text">{{ issue }}</p>
        <p v-else class="chance-hint">
          {{
            !e.value.voice
              ? "自动语音已关闭，仍可单独试听。"
              : !e.value.chance
                ? "当前基础概率为 0%，分场景与关系设置可单独指定。"
                : "按每轮对话判断，符合时段和次数要求后再播放。"
          }}
        </p>
      </div>
    </section>
    <section class="card advanced-voice" id="voice-length" tabindex="-1">
      <header class="row wrap between">
        <h2 class="row">
          <span class="mini-icon"><ListMusic /></span>朗读方式与长度
        </h2>
      </header>
      <div class="fields">
        <OutputField name="narration" title="朗读方式" :options="reading" />
        <OutputField
          name="max_voices"
          v-bind="voiceRanges.max_voices"
          help="仅在文字与语音交替时生效。"
        />
        <OutputField name="voice_min" v-bind="voiceRanges.voice_min" />
        <OutputField name="voice_max" v-bind="voiceRanges.voice_max" />
        <p
          v-if="
            e.value.voice_min !==
            (e.draft.voice_min ?? e.settings.inherited.voice_min)
          "
          class="warm-text bounded-note"
        >
          原最短朗读字数超过当前上限，暂按
          {{ e.value.voice_min }} 字执行。提高上限后会恢复原值。
        </p>
        <OutputField name="seconds" v-bind="voiceRanges.seconds" />
        <OutputField
          name="voice-rates"
          :title="active ? '分场景概率' : '关系阶段概率'"
          :summary="overrides"
        >
          <template #icon><SlidersHorizontal /></template>
          <template #default="{ sheet }">
            <OutputField
              name="by_stage"
              title="关系阶段"
              help="优先使用主动联系类型，其次是关系阶段，留空则沿用每轮概率。"
            >
              <div class="fields">
                <SearchSelect
                  v-model="stage"
                  label="选择关系阶段"
                  :options="stages"
                />
                <div class="row percentage">
                  <UiInput
                    type="number"
                    min="0"
                    max="100"
                    aria-label="关系阶段概率"
                    :placeholder="'跟随 ' + sheet.value.chance + '%'"
                    :value="sheet.value.by_stage[stage]"
                    @input="override(sheet, 'by_stage', stage, $event)"
                  />
                  <span>%</span>
                </div>
              </div>
              <div
                v-if="Object.keys(sheet.value.by_stage).length"
                class="row wrap"
              >
                <UiButton
                  type="button"
                  class="link"
                  v-for="(v, k) in sheet.value.by_stage"
                  :key="k"
                  @click="stage = String(k)"
                >
                  {{ context.stages.find((s: Row) => s.key === k)?.name || k }}
                  {{ v }}%
                </UiButton>
              </div>
            </OutputField>
            <OutputField
              v-if="active"
              name="by_kind"
              title="主动联系类型"
              help="留空时沿用关系阶段或每轮概率。"
            >
              <div class="fields">
                <SearchSelect
                  v-model="kind"
                  label="选择主动类型"
                  :options="kinds"
                />
                <div class="row percentage">
                  <UiInput
                    type="number"
                    min="0"
                    max="100"
                    aria-label="主动类型概率"
                    placeholder="跟随上级概率"
                    :value="sheet.value.by_kind[kind]"
                    @input="override(sheet, 'by_kind', kind, $event)"
                  />
                  <span>%</span>
                </div>
              </div>
              <div
                v-if="Object.keys(sheet.value.by_kind).length"
                class="row wrap"
              >
                <UiButton
                  type="button"
                  class="link"
                  v-for="(v, k) in sheet.value.by_kind"
                  :key="k"
                  @click="kind = String(k)"
                >
                  {{ kinds[String(k)] }} {{ v }}%
                </UiButton>
              </div>
            </OutputField>
          </template>
        </OutputField>
      </div>
      <p
        v-if="e.value.voice_min > e.value.voice_max"
        class="danger-text"
        role="alert"
      >
        最短朗读字数不能超过最长朗读字数。
      </p>
    </section>
    <section class="card advanced-voice rest" id="voice-rest" tabindex="-1">
      <header class="row wrap between">
        <h2 class="row">
          <span class="mini-icon"><Clock /></span>频率与勿扰
        </h2>
        <small>{{ rhythm }}</small>
      </header>
      <div class="fields">
        <OutputField name="cooldown" v-bind="voiceRanges.cooldown" />
        <OutputField
          name="daily"
          v-bind="voiceRanges.daily"
          help="同一群聊共享次数。达到上限后改用文字。"
        />
      </div>
      <OutputField name="quiet" title="语音勿扰时段" />
      <template
        v-if="e.value.quiet || !e.value.quiet_start || !e.value.quiet_end"
      >
        <TimeWindowEditor
          mode="hours"
          band="quiet"
          :start="e.value.quiet_start"
          :end="e.value.quiet_end"
          :tz="context.timezone"
          :labels="['开始静音', '恢复语音']"
          @update:start="e.set('quiet_start', $event)"
          @update:end="e.set('quiet_end', $event)"
        />
        <div class="window-sources">
          <div
            class="row tight"
            v-for="(key, index) in ['quiet_start', 'quiet_end']"
            :key="key"
          >
            {{ index ? "结束" : "开始" }}
            <SourcePill :own="key in e.draft" :parent="context.parents[key]" />
            <ResetButton
              v-if="key in e.draft"
              :label="index ? '恢复语音' : '开始静音'"
              @reset="e.reset(key)"
            />
          </div>
        </div>
      </template>
      <div v-else class="inline-hint">
        <span>当前不限制时段</span>
        <UiButton type="button" class="link" @click="e.set('quiet', true)"
          >启用并调整时段</UiButton
        >
      </div>
    </section>
    <section class="card advanced-voice tone" id="tone" tabindex="-1">
      <h2 class="row">
        <span class="mini-icon"><AudioWaveform /></span>语调与表达
      </h2>
      <div class="fields">
        <OutputField
          name="dynamic"
          title="动态语调"
          help="使用当前语音服务支持的语气和声音效果。"
        />
        <OutputField
          v-if="e.value.dynamic && !pluginVoice"
          name="native_style"
          title="自动选择音色风格"
          help="语音服务提供多种风格时，可额外调用一次语气模型。"
        />
        <div v-else id="native_style" tabindex="-1" class="inline-hint">
          <template v-if="pluginVoice">
            <span>音色风格由语音插件管理</span>
            <UiButton type="button" class="link" @click="focus('source')"
              >切换来源</UiButton
            >
          </template>
          <template v-else>
            <span>自动选择音色风格需要动态语调</span>
            <UiButton
              type="button"
              class="link"
              @click="
                e.set('dynamic', true);
                focus('native_style');
              "
              >开启动态语调</UiButton
            >
          </template>
        </div>
        <OutputField name="voice_guidance" title="朗读前引导表达" />

        <OutputField
          name="voice-prompt"
          title="语音提示词"
          :summary="
            !e.value.voice_guidance
              ? '引导已关闭，仍可编辑'
              : e.value.voice_rule.length > 72
                ? e.value.voice_rule.slice(0, 72) + '…'
                : e.value.voice_rule
          "
          :validate="
            (v) =>
              String(v.voice_rule || '').trim() ? '' : '请填写语音提示词。'
          "
        >
          <template #icon><AudioWaveform /></template>
          <template #default="{ sheet }">
            <OutputField name="voice_rule" title="语音提示词">
              <UiTextarea
                rows="5"
                aria-label="语音提示词"
                maxlength="1800"
                :value="sheet.value.voice_rule"
                @input="
                  sheet.set(
                    'voice_rule',
                    ($event.target as HTMLTextAreaElement).value,
                  )
                "
              />
              <UiButton
                type="button"
                class="link reset-rule"
                @click="sheet.set('voice_rule', context.default.voice_rule)"
              >
                恢复默认提示词
              </UiButton>
            </OutputField>
          </template>
        </OutputField>
      </div>
    </section>
    <section
      class="card advanced-voice fallback"
      id="voice-failure"
      tabindex="-1"
    >
      <h2 class="row">
        <span class="mini-icon"><ShieldCheck /></span>合成超时与失败处理
      </h2>
      <div class="fields">
        <OutputField name="timeout" v-bind="voiceRanges.timeout" />
        <OutputField
          name="fallback"
          title="合成失败时"
          :options="fallback"
          help="重试和备选模型均未成功后生效。改发文字会保留消息在本轮中的位置。"
        />
      </div>
    </section>
  </div>
  <VoiceAudition
    v-if="audition"
    :draft="e.payload"
    :settings="e.settings"
    :provider="provider"
    @close="audition = false"
  />
</template>
<style scoped>
.bounded-note {
  grid-column: 1/-1;
  font-size: 13px;
}
.inline-hint {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  min-width: 0;
  min-height: 34px;
  font-size: 13px;
  color: var(--muted);
}
.inline-hint span {
  overflow-wrap: anywhere;
}
.inline-hint button {
  font-size: 13px;
  min-height: 30px;
}
.voice-core > .inline-hint {
  margin-top: -9px;
}
.voice-workspace {
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1fr);
  container: voice / inline-size;
}
.voice-console {
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1.25fr) minmax(280px, 1fr);
  gap: clamp(20px, 3.4cqi, 48px);
}
.voice-core,
.voice-preview,
.advanced-voice {
  display: grid;
  min-width: 0;
  gap: 16px;
  align-content: start;
  grid-template-columns: minmax(0, 1fr);
}
.voice-core h2,
.advanced-voice h2 {
  font-size: 18px;
  gap: 9px;
}
.mini-icon {
  width: 34px;
  height: 34px;
  border-radius: 12px;
  background: var(--lilac-bg);
  color: var(--lilac);
}
.mini-icon svg {
  width: 19px;
  height: 19px;
}
.advanced-voice .mini-icon {
  color: var(--brand);
  background: var(--tint);
}
.status-chip {
  font-size: 12px;
  color: var(--muted);
  font-weight: 550;
}
.voice-preview {
  background: linear-gradient(
    130deg,
    color-mix(in srgb, var(--lilac-bg) 72%, var(--surface)),
    color-mix(in srgb, var(--tint) 47%, var(--surface))
  );
  border-radius: 18px;
  border: 1px solid color-mix(in srgb, var(--lilac-bg) 58%, var(--line));
  padding: 16px 18px;
  gap: 10px;
}
.voice-preview header .row {
  font-size: 15px;
}
.voice-preview header .row svg {
  color: var(--lilac);
  width: 19px;
}
.wave {
  display: flex;
  min-height: 48px;
  gap: clamp(2px, 0.39cqi, 5px);
  justify-content: center;
  align-items: center;
}
.wave i {
  display: block;
  width: 5px;
  min-width: 1px;
  max-width: 5px;
  border-radius: 99px;
  background: color-mix(in srgb, var(--lilac) 25%, var(--surface));
  transition: background 0.24s;
}
.wave i.lit {
  background: linear-gradient(
    180deg,
    var(--berry),
    color-mix(in srgb, var(--berry) 40%, var(--lilac))
  );
}
.listen {
  min-height: 36px;
  font-size: 13px;
  gap: 6px;
  padding: 7px 13px;
  color: var(--brand);
}
.listen svg {
  width: 16px;
  height: 16px;
}
.range input[type="range"] {
  flex: 1;
  cursor: pointer;
  padding: 0;
}
.range input[type="number"] {
  max-width: 67px;
  min-height: 34px;
  text-align: center;
  padding: 5px;
  font-size: 16px;
  color: var(--brand);
  font-weight: 680;
}
.range span,
.percentage span {
  color: var(--muted);
  font-size: 13px;
}
.percentage input {
  flex: 1;
}
.chance-steps {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
}
.chance-steps button {
  font-size: 12px;
  color: var(--muted);
  background: var(--surface);
  border: 1px solid transparent;
  min-height: 29px;
  padding: 3px 9px;
  border-radius: 99px;
}
.chance-steps button:is(:hover, [aria-pressed="true"]) {
  color: var(--brand);
  border-color: var(--berry);
}
.chance-hint {
  font-size: 13px;
  color: color-mix(in srgb, var(--muted) 70%, var(--ink));
  margin: 2px 0 0;
}
.window-sources {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  font-size: 13px;
  color: var(--muted);
}
.window-sources .row {
  min-width: 0;
  min-height: 32px;
  flex-wrap: wrap;
  gap: 4px;
}
.rest .mini-icon {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.tone .mini-icon {
  background: var(--mint);
  color: var(--ok);
}
.fallback .mini-icon {
  background: var(--subtle);
  color: var(--muted);
}
.advanced-voice .fields {
  align-items: start;
}
.advanced-voice .fields :deep(.option-link) {
  align-self: center;
}
.advanced-voice .fields :deep(#voice-rates) {
  grid-row: span 2;
}
.access {
  gap: 5px 15px;
}
.access .link,
.reset-rule {
  font-size: 13px;
  justify-self: start;
}
.embedded .card {
  box-shadow: none;
  border: 0;
  padding: 0;
  background: transparent;
}

@container voice (max-width:715px) {
  .advanced-voice .fields,
  .voice-console {
    grid-template-columns: minmax(0, 1fr);
  }
  .voice-preview {
    padding: 14px;
  }
  .voice-core {
    gap: 12px;
  }
}
@container voice (max-width:550px) {
  .advanced-voice {
    gap: 12px;
  }
  .voice-core h2,
  .advanced-voice h2 {
    font-size: 16px;
  }
  .chance-steps button {
    padding-inline: 6px;
  }
  .voice-preview {
    gap: 9px;
  }
}
</style>
