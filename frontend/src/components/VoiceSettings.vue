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
import { go, ready, type Row } from "../state";
import { kinds } from "../labels";
import { useOutput } from "../output";
import OutputField from "./OutputField.vue";
import VoiceAudition from "./VoiceAudition.vue";
import ProviderPicker from "./ProviderPicker.vue";
import SearchSelect from "./SearchSelect.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import HelpTip from "./HelpTip.vue";

const e = useOutput();
const sources: Record<string, string> = {
  module: "跟随模型设置",
  follow: "跟随 AstrBot 当前会话",
  provider: "指定语音服务商",
  breeze: "BreezeTTS",
  external: "交给其他语音插件",
};
const reading: Record<string, string> = {
  mixed: "文字与语音交替",
  best: "只读最合适的一段",
  whole: "朗读整条回复",
  merge: "合并相邻段落",
  transcript: "单段语音附原文",
  text: "仅文字",
};
const fallback: Record<string, string> = {
  text: "改发文字",
  stop: "停止后续消息",
};
const stage = ref<string>(e.settings.stages[0]?.key || "");
const kind = ref("interest");
const active = computed(() =>
  ["all", "direct", "broadcast", "air"].includes(e.channel),
);
const context = computed(() => e.settings);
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
function setChance(event: Event) {
  const value = Number((event.target as HTMLInputElement).value);
  e.set("chance", Math.max(0, Math.min(100, Math.round(value))));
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
  <div class="row between">
    <div class="row">
      <span class="mini-icon brand"><AudioLines /></span>
      <h3>语音服务</h3>
    </div>
    <button
      type="button"
      class="secondary listen"
      aria-haspopup="dialog"
      @click="audition = true"
    >
      <Headphones />单独试听
    </button>
  </div>
  <OutputField
    name="voice"
    title="自动语音"
    help="私聊中，对方可发送「/云栖 允许 语音」授权。"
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
      global
      @choose="
        e.set('provider', $event);
        if (!$event) e.set('source', 'follow');
      "
    />
  </OutputField>
  <OutputField
    name="chance"
    title="每轮语音概率"
    help="每轮判断一次。设为 0% 时只发文字，100% 时对获准且适合朗读的内容使用语音。"
  >
    <div class="row range">
      <input
        type="range"
        min="0"
        max="100"
        :value="e.value.chance"
        aria-label="语音概率滑块"
        @input="setChance"
      />
      <input
        type="number"
        min="0"
        max="100"
        :value="e.value.chance"
        aria-label="每轮语音概率"
        @change="setChance"
      />
      <span>%</span>
    </div>
  </OutputField>
  <OutputField
    name="transcript"
    title="附带文字原文"
    help="在对应语音前发送一次文字原文。"
  />
  <div
    v-if="e.value.voice && (context.authorization || (active && ready))"
    class="row wrap access"
  >
    <button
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
      {{ context.authorization.allowed ? "已获语音许可" : "查看语音限制" }}
    </button>
    <HelpTip
      v-if="context.authorization"
      label="语音许可来源"
      :text="context.authorization.source"
    />
    <template v-if="active && ready">
      <button
        type="button"
        class="link"
        @click="go('privacy', { focus: 'feature-voice' })"
      >
        主动语音 · {{ context.feature ? "已开启" : "已关闭" }}
      </button>
      <button
        type="button"
        class="link"
        @click="go('policy', { id: e.payload.contact, focus: 'voice-policy' })"
      >
        联系策略 · {{ context.active_allowed ? "允许" : "未开启" }}
      </button>
    </template>
  </div>

  <div class="sections">
    <OutputField
      name="voice-length"
      title="朗读方式与长度"
      :summary="reading[e.value.narration] + ' · ' + e.value.seconds + ' 秒内'"
      :validate="
        (v) => (v.voice_min > v.voice_max ? '最短字数不能超过最长字数。' : '')
      "
    >
      <template #icon><ListMusic /></template>
      <template #default="{ sheet }">
        <OutputField name="narration" title="朗读方式" :options="reading" />
        <OutputField
          name="max_voices"
          v-if="sheet.value.narration === 'mixed'"
          title="每轮最多语音"
          :min="1"
          :max="4"
          unit="条"
        />
        <div class="fields">
          <OutputField
            name="voice_min"
            title="最短朗读"
            :min="1"
            :max="80"
            unit="字"
          />
          <OutputField
            name="voice_max"
            title="最长朗读"
            :min="1"
            :max="1200"
            unit="字"
          />
        </div>
        <OutputField
          name="seconds"
          title="单条语音时长上限"
          :min="1"
          :max="180"
          unit="秒"
        />
      </template>
    </OutputField>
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
              <input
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
          <div v-if="Object.keys(sheet.value.by_stage).length" class="row wrap">
            <button
              type="button"
              class="link"
              v-for="(v, k) in sheet.value.by_stage"
              :key="k"
              @click="stage = String(k)"
            >
              {{ context.stages.find((s: Row) => s.key === k)?.name || k }}
              {{ v }}%
            </button>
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
              <input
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
          <div v-if="Object.keys(sheet.value.by_kind).length" class="row wrap">
            <button
              type="button"
              class="link"
              v-for="(v, k) in sheet.value.by_kind"
              :key="k"
              @click="kind = String(k)"
            >
              {{ kinds[String(k)] }} {{ v }}%
            </button>
          </div>
        </OutputField>
      </template>
    </OutputField>
    <OutputField name="voice-rest" title="频率与勿扰" :summary="rhythm">
      <template #icon><Clock /></template>
      <template #default="{ sheet }">
        <div class="fields">
          <OutputField
            name="cooldown"
            title="最短语音间隔"
            :min="0"
            :max="86400"
            unit="秒"
          />
          <OutputField
            name="daily"
            title="每个会话每日上限"
            help="同一群聊共享次数。达到上限后改用文字。"
            :min="0"
            :max="500"
            unit="条"
          />
        </div>
        <OutputField name="quiet" title="语音勿扰时段" />
        <template v-if="sheet.value.quiet">
          <TimeWindowEditor
            mode="hours"
            :start="sheet.value.quiet_start"
            :end="sheet.value.quiet_end"
            :tz="context.timezone"
            :labels="['开始静音', '恢复语音']"
            @update:start="sheet.set('quiet_start', $event)"
            @update:end="sheet.set('quiet_end', $event)"
          />
          <div class="row between">
            <span
              >时段来源<HelpTip
                :text="
                  context.parents.quiet_start +
                  ' · ' +
                  context.parents.quiet_end
                "
            /></span>
            <button
              type="button"
              class="link"
              v-if="'quiet_start' in sheet.draft || 'quiet_end' in sheet.draft"
              @click="
                sheet.reset('quiet_start');
                sheet.reset('quiet_end');
              "
            >
              恢复上级时段
            </button>
          </div>
        </template>
      </template>
    </OutputField>
    <OutputField
      name="tone"
      title="语调与表达"
      :summary="
        (e.value.dynamic ? '动态语调' : '默认语调') +
        ' · ' +
        (e.value.voice_guidance ? '已启用提示' : '无额外提示')
      "
    >
      <template #icon><AudioWaveform /></template>
      <template #default="{ sheet }">
        <OutputField
          name="dynamic"
          title="动态语调"
          help="使用当前语音服务支持的语气和声音效果。"
        />
        <OutputField
          v-if="
            sheet.value.dynamic &&
            !['breeze', 'external'].includes(sheet.value.source) &&
            provider !== 'BreezeTTS'
          "
          name="native_style"
          title="自动选择音色风格"
          help="语音服务提供多种风格时，可额外调用一次语气模型。"
        />
        <OutputField name="voice_guidance" title="朗读前引导表达" />
        <OutputField
          v-if="sheet.value.voice_guidance"
          name="voice_rule"
          title="语音提示词"
        >
          <textarea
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
          <button
            type="button"
            class="link reset-rule"
            @click="sheet.set('voice_rule', context.default.voice_rule)"
          >
            恢复默认提示词
          </button>
        </OutputField>
      </template>
    </OutputField>
    <OutputField
      name="voice-failure"
      title="合成超时与失败处理"
      :summary="e.value.timeout + ' 秒 · ' + fallback[e.value.fallback]"
    >
      <template #icon><ShieldCheck /></template>
      <template #default>
        <OutputField
          name="timeout"
          title="单次合成超时"
          :min="2"
          :max="60"
          unit="秒"
        />
        <OutputField
          name="fallback"
          title="合成失败时"
          :options="fallback"
          help="重试和备选模型均未成功后生效。改发文字会保留消息在本轮中的位置。"
        />
      </template>
    </OutputField>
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
.range input[type="range"] {
  flex: 1;
  accent-color: var(--solid);
  cursor: pointer;
  padding: 0;
}
.range input[type="number"] {
  max-width: 80px;
}
.range span,
.percentage span {
  color: var(--muted);
  font-size: 13px;
}
.percentage input {
  flex: 1;
}
.listen {
  min-height: 38px;
  padding-inline: 13px;
  font-size: 14px;
}
.sections {
  min-width: 0;
}
.access {
  gap: 5px 15px;
}
.access .link,
.reset-rule {
  font-size: 13px;
  justify-self: start;
}
</style>
