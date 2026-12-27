<script setup lang="ts">
import { computed } from "vue";
import { UserRoundStar, ShieldCheck, Gauge, Heart } from "@lucide/vue";
import type { Row } from "../state";
import SourcePill from "../ui/SourcePill.vue";
import {
  capabilities,
  metrics,
  fields,
  defaults,
  validMetric,
  type Preferences,
} from "../primaryOptions";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import Toggle from "./Toggle.vue";
import SettingsHeading from "./SettingsHeading.vue";

const props = defineProps<{
  draft: Row;
  role?: string;
  level?: string;
  parent?: Row;
  pinned?: string[];
  blocked?: boolean;
}>();
const enabledCount = computed(
  () => capabilities.filter((cap) => props.draft[cap.key]).length,
);
const inherited = computed<Row>(() => props.parent || defaults);
const parentLabel = computed(() =>
  props.level === "contact"
    ? "平台"
    : props.level === "adapter"
      ? "全局"
      : "默认",
);
const hint = computed(() =>
  props.level === "contact"
    ? "仅对当前会话生效"
    : props.level === "adapter"
      ? "同一平台的角色共享偏好"
      : "应用到沿用全局的平台和会话",
);
const emit = defineEmits<{ restore: [key: keyof Preferences] }>();
const own = (key: keyof Preferences) =>
  props.draft[key] !== inherited.value[key] || !!props.pinned?.includes(key);
function restore(key: keyof Preferences) {
  props.draft[key] = inherited.value[key];
  emit("restore", key);
}
const isDefault = computed(() => !fields.some(own));
</script>
<template>
  <div class="primary-options">
    <div class="primary-rules">
      <section class="card interaction">
        <SettingsHeading
          title="主要用户设置"
          :icon="UserRoundStar"
          :hint="hint"
        >
          <ResetButton
            :class="{ reserved: isDefault }"
            group
            :label="'恢复' + parentLabel"
            :title="'恢复' + parentLabel + '互动与权限设置，保留名单'"
            :disabled="blocked || isDefault"
            @reset="fields.forEach(restore)"
          />
        </SettingsHeading>
        <div class="admin switch-line" id="primary-admin" tabindex="-1">
          <span class="symbol"><ShieldCheck /></span>
          <div class="description">
            <strong>
              <span>继承<span class="admin-brand"> AstrBot </span>管理员</span
              ><HelpTip
                label="管理员继承"
                text="跟随各会话的 AstrBot 管理员配置。手动添加和单独排除的用户不受影响。"
            /></strong>
            <div class="source-hint">
              <SourcePill :own="own('inherit_admin')" :parent="parentLabel" />
              <small>跟随各会话的管理员名单</small>
            </div>
          </div>
          <div class="controls">
            <ResetButton
              :class="{
                reserved: !own('inherit_admin'),
              }"
              label="管理员继承"
              :title="'管理员继承 · 恢复' + parentLabel + '设置'"
              :disabled="blocked || !own('inherit_admin')"
              @reset="restore('inherit_admin')"
            />
            <Toggle
              label="继承 AstrBot 管理员"
              v-model="draft.inherit_admin"
              :disabled="blocked"
            />
          </div>
        </div>
        <div
          class="metric"
          v-for="m in metrics"
          :key="m.key"
          :id="'primary-' + m.key"
          tabindex="-1"
        >
          <div class="metric-heading">
            <div class="metric-title">
              <Gauge v-if="m.key === 'weight'" /><Heart v-else />
              <strong>{{ m.label }}</strong>
              <HelpTip :text="m.help" :label="m.label" />
              <ResetButton
                :class="{ reserved: !own(m.key) }"
                :label="m.label"
                :title="m.label + ' · 恢复' + parentLabel + '设置'"
                :disabled="blocked || !own(m.key)"
                @reset="restore(m.key)"
              />
            </div>
            <SourcePill :own="own(m.key)" :parent="parentLabel" />
            <label class="amount"
              ><UiInput
                type="number"
                min="0"
                :max="m.max"
                step="1"
                v-model.number="draft[m.key]"
                :aria-label="m.label + '百分比'"
                :aria-invalid="!validMetric(draft[m.key], m.max)"
                :disabled="blocked"
              />%</label
            >
          </div>
          <UiInput
            type="range"
            :aria-label="m.slider"
            :aria-valuetext="draft[m.key] + '%'"
            min="0"
            :max="m.max"
            step="1"
            :disabled="blocked"
            v-model.number="draft[m.key]"
          />
          <div class="presets">
            <span>{{ m.hints[0] }}</span>
            <div class="levels">
              <UiButton
                v-for="n in m.stops"
                :key="n"
                :disabled="blocked"
                :aria-label="m.label + '设为 ' + n + '%'"
                :aria-pressed="n === draft[m.key]"
                @click="draft[m.key] = n"
                >{{ n }}%</UiButton
              >
            </div>
            <span>{{ m.hints[1] }}</span>
          </div>
          <small
            v-if="!validMetric(draft[m.key], m.max)"
            class="danger-text"
            role="alert"
            >请输入 0 至 {{ m.max }} 的整数</small
          >
          <small
            v-else-if="m.key === 'weight' && draft.weight === 0"
            class="warm-text"
            role="status"
            >暂停自主提议和非点名接话，已约定的事项照常处理。</small
          >
        </div>
      </section>
      <section class="card permissions">
        <SettingsHeading
          :icon="ShieldCheck"
          title="默认权限"
          tone="mint"
          hint="单个会话可在「用户与群聊」中调整"
        >
          <template #help
            ><HelpTip
              label="主要用户的默认权限"
              text="主要用户可按要求发表空间动态。其他额外权限由下方开关决定，平台和会话限制及用户本人的选择依然有效。"
          /></template>
          <span class="badge quiet enabled-total"
            >已开 {{ enabledCount }} / {{ capabilities.length }}</span
          >
        </SettingsHeading>
        <div class="caps">
          <div
            class="switch-line"
            v-for="cap in capabilities"
            :key="cap.key"
            :id="'primary-' + cap.key"
            tabindex="-1"
          >
            <span class="symbol" :class="cap.key"
              ><component :is="cap.icon"
            /></span>
            <div class="description">
              <strong
                >{{ cap.label
                }}<HelpTip
                  v-if="'help' in cap"
                  :label="cap.label"
                  :text="cap.help"
              /></strong>
              <div class="source-hint">
                <SourcePill :own="own(cap.key)" :parent="parentLabel" />
                <small>{{ cap.hint }}</small>
              </div>
            </div>
            <div class="controls">
              <ResetButton
                :class="{ reserved: !own(cap.key) }"
                :label="cap.label"
                :title="cap.label + ' · 恢复' + parentLabel + '设置'"
                :disabled="blocked || !own(cap.key)"
                @reset="restore(cap.key)"
              />
              <Toggle
                :label="cap.label"
                v-model="draft[cap.key]"
                :disabled="blocked"
              />
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
<style scoped>
.primary-options {
  container: primary-options / inline-size;
  min-width: 0;
}
.primary-rules {
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr);
}
.primary-rules .card {
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
}
.primary-rules :deep(.setting-title) {
  min-height: 47px;
  flex-wrap: nowrap;
}
.interaction :deep(.lead) {
  flex: 1;
}
.interaction :deep(.main small) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.primary-rules :deep(.setting-title .main small) {
  overflow-wrap: anywhere;
}
.interaction {
  grid-template-rows: auto auto auto auto;
}
.interaction :deep(.restore-value.group) {
  color: var(--brand);
  background: var(--tint);
  border-radius: 999px;
  font-size: 13px;
  padding-inline: 12px;
}
.permissions {
  grid-template-rows: auto 1fr;
}
.caps {
  display: grid;
  grid-template-rows: repeat(5, minmax(56px, auto));
}
.switch-line,
.metric-heading,
.metric-title,
.controls,
.description strong,
.amount,
.levels,
.presets {
  display: flex;
  align-items: center;
  min-width: 0;
}
.switch-line {
  gap: 12px;
  padding-block: 9px;
}
.caps .switch-line + .switch-line {
  border-top: 1px solid var(--line);
}
.description {
  flex: 1;
  min-width: 0;
}
.description strong,
.metric-title strong {
  font-size: 15px;
  font-weight: 625;
  gap: 2px;
}
.description :deep(.help-trigger) {
  margin-inline: 1px;
}
.source-hint {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px 7px;
  margin-top: 4px;
}
.source-hint small:not(.source-pill) {
  font-size: 13px;
  line-height: 1.45;
}
.reserved {
  visibility: hidden;
  pointer-events: none;
}
.symbol {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 12px;
  flex: none;
  color: var(--brand);
  background: var(--tint);
}
.symbol svg,
.metric-title svg {
  width: 18px;
  height: 18px;
}
.symbol.relay {
  background: var(--sky-bg);
  color: var(--sky);
}
.symbol.receive {
  background: var(--mint);
  color: var(--ok);
}
.symbol.voice {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.symbol.vision {
  background: var(--peach);
  color: var(--orange);
}
.controls {
  flex: none;
  gap: 6px;
}
.admin {
  background: var(--subtle);
  padding: 12px 14px;
  border-radius: 16px;
}
.admin .symbol {
  color: var(--brand);
  background: var(--surface);
}
.metric {
  display: grid;
  align-content: center;
  min-width: 0;
  gap: 5px;
}
.metric-heading,
.presets {
  justify-content: space-between;
  gap: 8px;
}
.metric-heading {
  min-height: 38px;
}
.metric-title {
  gap: 5px;
  color: var(--brand);
}
.metric-title :deep(.help-trigger) {
  margin-inline: 0;
}
.amount {
  margin-left: auto;
  color: var(--brand);
  gap: 5px;
  font-weight: 650;
  font-size: 14px;
  flex: none;
}
.amount input[type="number"] {
  width: 64px;
  min-height: 33px;
  text-align: center;
  padding: 5px 6px;
  font-size: 15px;
  background: var(--surface);
  color: var(--brand);
  border-radius: 11px;
}
.metric input[type="range"] {
  width: calc(100% - 4px);
  margin-inline: 2px;
}
.presets {
  color: var(--muted);
  font-size: 12px;
}
.levels {
  gap: 6px;
}
.levels button {
  background: var(--subtle);
  color: var(--muted);
  border-radius: 999px;
  padding: 3px 10px;
  min-height: 26px;
  font-size: 12px;
  font-weight: 550;
}
.levels button:hover,
.levels button[aria-pressed="true"] {
  color: var(--brand);
  background: var(--tint);
}
.enabled-total {
  white-space: nowrap;
}
@container primary-options (max-width:865px) {
  .primary-rules {
    grid-template-columns: minmax(0, 1fr);
  }
  .caps {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-rows: auto;
    column-gap: 20px;
  }
  .caps .switch-line:nth-child(2) {
    border-top: 0;
  }
}
@container primary-options (min-width:665px) and (max-width:865px) {
  .primary-rules .interaction {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-rows: auto auto 1fr;
    column-gap: 24px;
  }
  .metric {
    align-content: start;
  }
  .interaction > .setting-title,
  .admin {
    grid-column: 1/-1;
  }
  .levels {
    gap: 4px;
  }
  .levels button {
    padding-inline: 6px;
  }
}
@container primary-options (max-width:655px) {
  .caps {
    grid-template-columns: minmax(0, 1fr);
  }
  .caps .switch-line:nth-child(2) {
    border-top: 1px solid var(--line);
  }
  .switch-line {
    gap: 9px;
  }
  .levels {
    gap: 4px;
  }
  .levels button {
    padding-inline: 8px;
    min-height: 30px;
  }
  .primary-rules :deep(.setting-title) {
    min-height: 40px;
  }
}
@container primary-options (max-width:435px) {
  .enabled-total,
  .admin .symbol {
    display: none;
  }
  .admin {
    padding: 12px;
  }
  .controls {
    gap: 2px;
  }
  .primary-rules .card {
    gap: 11px;
  }
  .description strong,
  .metric-title strong {
    font-size: 14px;
  }
  .source-hint small:not(.source-pill) {
    font-size: 12px;
  }
  .metric-title {
    gap: 3px;
  }
  .amount input[type="number"] {
    width: 57px;
  }
  .levels button {
    padding-inline: 7px;
  }
}
@container primary-options (max-width:435px) or ((min-width:665px) and (max-width:790px)) {
  .metric-heading {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 2px;
  }
  .metric-heading .amount {
    grid-area: 1 / 2 / 3 / 3;
  }
  .metric-heading .source-pill {
    justify-self: start;
  }
  .source-hint {
    display: grid;
    justify-items: start;
  }
}
@container primary-options (max-width:345px) {
  .metric-title > svg,
  .admin-brand,
  .switch-line .symbol {
    display: none;
  }
  .levels button {
    padding-inline: 6px;
  }
  .presets > span {
    display: none;
  }
  .levels {
    justify-content: space-between;
    flex: 1;
  }
  .admin {
    padding: 9px;
  }
  .interaction :deep(.restore-value.group) {
    font-size: 12px;
    padding-inline: 8px;
  }
  .interaction :deep(.setting-title .emblem) {
    display: none;
  }
  .interaction :deep(.setting-title) {
    gap: 5px;
  }
}
</style>
