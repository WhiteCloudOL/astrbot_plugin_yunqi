<script setup lang="ts">
import { computed, ref, watch } from "vue";
import SettingsHeading from "./SettingsHeading.vue";
import {
  Settings2,
  CalendarHeart,
  Globe2,
  Activity,
  Radio,
  Cpu,
  ChevronRight,
} from "@lucide/vue";
import ResetButton from "./ResetButton.vue";
import HelpTip from "./HelpTip.vue";
import { usePreferences } from "../preferences";
import Feedback from "./Feedback.vue";
import Toggle from "./Toggle.vue";
import DraftActions from "./DraftActions.vue";
import Sheet from "./Sheet.vue";
import { go, zoneName, ready, worldTitle, current } from "../state";
const zoneOptions = [
  "Asia/Shanghai",
  "Asia/Tokyo",
  "Asia/Hong_Kong",
  "Asia/Taipei",
  "America/New_York",
  "Europe/London",
  "UTC",
];
const fields = [
  ["enabled", "运行云栖", "关闭后暂停消息增强、规划与投递，保留管理页。"],
  [
    "outbound_guard",
    "禁止所有外发",
    "阻止所有角色主动投递、外部动态和单次跟进。",
  ],
  [
    "background_guard",
    "暂停额外模型调用",
    "停止云栖发起的模型任务，普通聊天继续。",
  ],
];
const { data, draft, loading, error, reset, reload, save } = usePreferences([
  "enabled",
  "outbound_guard",
  "background_guard",
  "timezone",
]);
const defaults: Record<string, boolean | string> = {
  enabled: true,
  background_guard: false,
  outbound_guard: false,
  timezone: "Asia/Shanghai",
};
const custom = computed(() =>
  Object.keys(defaults).some((k) => draft.form[k] !== defaults[k]),
);
const confirmation = ref(false);
const clock = computed(() => {
  const timeZone = draft.form.timezone;
  if (!timeZone) return "";
  try {
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone,
      hourCycle: "h23",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }).format(Date.now());
  } catch {
    return "";
  }
});
watch(data, () => (confirmation.value = false));
const restore = computed(() =>
  fields.some(
    ([k]) =>
      draft.form[k] !== data.value?.settings[k] &&
      draft.form[k] === (k === "enabled"),
  ),
);
async function commit() {
  if (restore.value && !confirmation.value) {
    confirmation.value = true;
    return;
  }
  if (await save({ confirm: confirmation.value })) confirmation.value = false;
}
</script>
<template>
  <Feedback
    v-if="!data || error"
    :loading="loading"
    :error="error"
    @retry="reload()"
  />
  <div v-else class="stack runtime">
    <section class="card stack">
      <SettingsHeading
        title="运行设置"
        :icon="Settings2"
        hint="影响所有角色和会话"
      >
        <ResetButton
          v-if="custom"
          label="恢复默认设置"
          group
          @reset="Object.assign(draft.form, defaults)"
        />
      </SettingsHeading>
      <div class="control-grid">
        <div
          v-for="([key, title, desc], i) in fields"
          class="switch-card"
          :key="key"
          tabindex="-1"
          :id="'runtime-' + key"
          :class="{ paused: i ? draft.form[key] : !draft.form[key] }"
        >
          <div class="row between">
            <span class="symbol"
              ><component :is="[Activity, Radio, Cpu][i]"
            /></span>
            <div class="row tight">
              <ResetButton
                v-if="draft.form[key] !== defaults[key]"
                :label="title"
                @reset="draft.form[key] = defaults[key]"
              />
              <Toggle :label="title" v-model="draft.form[key]" />
            </div>
          </div>
          <div class="copy">
            <h3>{{ title }}</h3>
            <p>{{ desc }}</p>
          </div>
        </div>
      </div>
    </section>
    <div class="detail-grid">
      <section class="card stack">
        <SettingsHeading :icon="Globe2" title="新角色默认时区" tone="lilac">
          <template #help
            ><HelpTip
              label="时区格式"
              text="填写 IANA 时区名称。已有角色的时区可在角色档案中单独修改。"
          /></template>
          <ResetButton
            v-if="draft.form.timezone !== defaults.timezone"
            label="新角色默认时区"
            @reset="draft.form.timezone = defaults.timezone"
          />
        </SettingsHeading>
        <div class="field">
          <UiInput
            id="new-world-zone"
            aria-label="新角色默认时区"
            v-model.trim="draft.form.timezone"
            maxlength="120"
            placeholder="Asia/Shanghai"
            required
          />
          <small v-if="clock"
            >{{ zoneName(draft.form.timezone) }} · {{ clock }}</small
          >
          <small v-else class="warm-text"
            >请检查时区名称，例如 Asia/Shanghai。</small
          >
        </div>
        <div class="cities" role="group" aria-label="常用时区">
          <UiButton
            v-for="z in zoneOptions"
            :key="z"
            :aria-pressed="draft.form.timezone === z"
            @click="draft.form.timezone = z"
            >{{ zoneName(z).replace("时间", "") }}</UiButton
          >
        </div>
      </section>
      <section class="card stack links">
        <SettingsHeading :icon="CalendarHeart" title="角色日程" tone="mint" />
        <div class="row between wrap">
          <strong>自动生成日程</strong>
          <span
            class="badge"
            :class="data.settings.auto_plan ? 'good' : 'quiet'"
            >{{ data.settings.auto_plan ? "已开启" : "已关闭" }}</span
          >
        </div>
        <UiButton
          class="secondary"
          @click="go('defaults', { focus: 'auto-plan' })"
          >前往全局模型<ChevronRight
        /></UiButton>
        <UiButton
          class="link"
          v-if="ready"
          @click="go('persona', { focus: 'weather' })"
          >查看{{ worldTitle(current) }}的角色档案<ChevronRight
        /></UiButton>
      </section>
    </div>
    <DraftActions
      :draft="draft"
      :revision="data.settings.revision"
      :defaults-changed="custom"
      :invalid="!draft.form.timezone"
      @defaults="Object.assign(draft.form, defaults)"
      @save="commit"
      @reset="reset"
    />
    <Sheet
      v-if="confirmation"
      title="恢复运行"
      center
      @close="confirmation = false"
    >
      <p>
        所有符合条件的角色将按现有策略继续工作。恢复后可能产生模型费用，或在已经许可的范围内外发。
      </p>
      <template #footer
        ><UiButton class="secondary" @click="confirmation = false"
          >返回</UiButton
        ><UiButton class="primary" @click="commit">确认恢复</UiButton></template
      >
    </Sheet>
  </div>
</template>
<style scoped>
.runtime {
  container: runtime / inline-size;
}
.control-grid,
.detail-grid {
  display: grid;
  gap: 14px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.switch-card {
  background: var(--subtle);
  border-radius: 16px;
  padding: 18px;
  display: grid;
  gap: 12px;
  align-content: start;
  transition: background 0.25s var(--ease-smooth);
}
.switch-card > .row {
  min-height: 38px;
}
.switch-card.paused {
  background: color-mix(in srgb, var(--peach) 72%, var(--surface));
}
.symbol {
  display: grid;
  place-items: center;
  background: var(--surface);
  width: 34px;
  height: 34px;
  border-radius: 12px;
  color: var(--brand);
}
.switch-card.paused .symbol {
  color: var(--orange);
}
.switch-card h3 {
  font-size: 16px;
  font-weight: 640;
}
.switch-card p {
  font-size: 13px;
  line-height: 1.6;
  margin-top: 4px;
  color: var(--muted);
}
.detail-grid {
  grid-template-columns: minmax(0, 1.55fr) minmax(290px, 1fr);
  gap: var(--gap);
}
.cities {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
}
.cities button {
  font-size: 13px;
  color: var(--muted);
  border-radius: 999px;
  padding: 6px 11px;
  background: var(--subtle);
  min-height: 32px;
}
.cities button:is([aria-pressed="true"], :hover) {
  background: var(--tint);
  color: var(--brand);
  font-weight: 630;
}
.links .link {
  overflow-wrap: anywhere;
  white-space: normal;
}
@container runtime (max-width:680px) {
  .control-grid,
  .detail-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .control-grid {
    gap: 9px;
  }
  .switch-card {
    gap: 7px;
    padding: 14px;
  }
  .switch-card h3 {
    font-size: 15px;
  }
}
</style>
