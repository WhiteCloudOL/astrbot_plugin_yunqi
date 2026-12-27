<script setup lang="ts">
import {
  ArrowDown,
  Sprout,
  Lightbulb,
  MessagesSquare,
  BookOpenCheck,
} from "@lucide/vue";
import { focus, type Row } from "../state";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import Toggle from "./Toggle.vue";
import RangeField from "../ui/RangeField.vue";
import SourcePill from "../ui/SourcePill.vue";
import FeatureSettings from "./FeatureSettings.vue";

defineProps<{ pending?: number }>();
const emit = defineEmits<{ saved: [] }>();
const sources = [
  {
    key: "expression",
    title: "表达学习",
    icon: MessagesSquare,
    help: "提炼适合不同场合的语气和句式。关闭后暂停提炼和使用自动学到的表达。",
  },
  {
    key: "jargon",
    title: "黑话学习",
    icon: Lightbulb,
    help: "识别同一用词在不同语境下的含义。关闭后暂停提炼和使用自动学到的黑话。",
  },
] as const;
const limits = [
  {
    key: "sample_count",
    title: "每批对话",
    min: 3,
    max: 24,
    unit: "条",
    steps: [4, 8, 16, 24],
    help: "积累不同的有效消息后再提炼。群聊至少需要两位说话者。",
  },
  {
    key: "interval",
    title: "最短学习间隔",
    min: 1,
    max: 1440,
    unit: "分钟",
    steps: [5, 15, 30, 60],
    help: "同一会话两批学习之间的最短间隔。",
  },
  {
    key: "lifetime",
    title: "新条目有效期",
    min: 1,
    max: 730,
    unit: "天",
    steps: [7, 30, 90, 365],
    help: "到期后不再用于回复。可在条目中修改。",
  },
  {
    key: "spacing",
    title: "表达使用间隔",
    min: 1,
    max: 30,
    unit: "轮",
    steps: [2, 5, 10, 20],
    help: "同一会话每隔多少轮可以再次参考表达。黑话只在语境相关时匹配。",
  },
] as const;

function validate(form: Row) {
  for (const { key, title, min, max } of limits) {
    const n = form.study[key];
    if (!Number.isInteger(n) || n < min || n > max)
      return title + "需填写 " + min + " 到 " + max + " 之间的整数。";
  }
  return "";
}
function restricted(source: Row) {
  return [...(source.denied || []), ...(source.config.denied || [])].some((k) =>
    ["learn", "record", "reference"].includes(k),
  );
}
</script>
<template>
  <FeatureSettings
    id="learning-options"
    title="学习设置"
    feature="learning"
    :fields="['study']"
    :validate="validate"
    @saved="emit('saved')"
  >
    <template #link>
      <UiButton class="link" @click="focus('learning-list')">
        词条与审核<span v-if="pending"> · {{ pending }} 待审</span><ArrowDown />
      </UiButton>
    </template>
    <template #default="{ form, parent, source, own, restore }">
      <div class="study-switches">
        <div class="study-toggle main" id="learning-enabled" tabindex="-1">
          <span class="study-icon"><Sprout /></span>
          <div class="study-caption">
            <strong
              >自动学习<HelpTip
                label="自动学习"
                text="关闭后暂停采集和使用自动学到的条目。手动添加的条目仍按会话权限使用。"
            /></strong>
            <div class="setting-origin">
              <SourcePill :parent="parent" :own="own('learning')" />
              <ResetButton
                label="自动学习"
                :title="'自动学习 · 恢复' + parent"
                :disabled="!own('learning')"
                @reset="restore('learning')"
              />
            </div>
          </div>
          <Toggle label="自动学习" v-model="form.learning" />
        </div>
        <div
          v-for="s in sources"
          :key="s.key"
          :class="['study-toggle', s.key]"
          :id="'learning-' + s.key"
          tabindex="-1"
        >
          <span class="study-icon"><component :is="s.icon" /></span>
          <div class="study-caption">
            <strong
              >{{ s.title }}<HelpTip :label="s.title" :text="s.help"
            /></strong>
            <div class="setting-origin">
              <SourcePill :parent="parent" :own="own('study.' + s.key)" />
              <ResetButton
                :label="s.title"
                :title="s.title + ' · 恢复' + parent"
                :disabled="!own('study.' + s.key)"
                @reset="restore('study.' + s.key)"
              />
            </div>
          </div>
          <Toggle
            :label="s.title"
            :disabled="!form.learning"
            v-model="form.study[s.key]"
          />
        </div>
      </div>
      <p v-if="!form.learning" class="study-warning">
        自动学习已暂停。重新开启后，表达与黑话将沿用这里的选择。
      </p>
      <p v-else-if="restricted(source)" class="study-warning">
        当前范围限制了记录、学习或引用，已开启的项目仍会遵守相应限制。
      </p>
      <p
        v-else-if="!form.study.expression && !form.study.jargon"
        class="study-warning"
      >
        两类学习都已关闭，暂时不会提炼新条目。
      </p>
      <div class="review" id="learning-review" tabindex="-1">
        <div class="review-caption">
          <div class="row wrap">
            <strong><BookOpenCheck />新词条审核</strong>
            <div class="setting-origin">
              <SourcePill :parent="parent" :own="own('study.review')" />
              <ResetButton
                label="审核方式"
                :title="'审核方式 · 恢复' + parent"
                :disabled="!own('study.review')"
                @reset="restore('study.review')"
              />
            </div>
          </div>
          <p>
            {{
              form.study.review === "model"
                ? "每批额外调用一次审核模型，判断不清的词条仍交给你。"
                : "新词条先进入待审核列表，可接受、拒绝，或将黑话设为仅理解。"
            }}
          </p>
        </div>
        <div v-rail class="segmented" role="group" aria-label="新词条审核">
          <UiButton
            v-for="(title, k) in { manual: '人工审核', model: '模型自动审核' }"
            :key="k"
            :class="{ active: form.study.review === k }"
            :aria-pressed="form.study.review === k"
            @click="form.study.review = k"
            >{{ title }}</UiButton
          >
        </div>
      </div>
      <div class="learning-limits">
        <div
          v-for="r in limits"
          :key="r.key"
          :id="'learning-' + r.key"
          tabindex="-1"
          class="study-limit"
        >
          <div class="row wrap between">
            <strong
              >{{ r.title }}<HelpTip :label="r.title" :text="r.help"
            /></strong>
            <div class="setting-origin">
              <SourcePill :parent="parent" :own="own('study.' + r.key)" />
              <ResetButton
                :label="r.title"
                :title="r.title + ' · 恢复' + parent"
                :disabled="!own('study.' + r.key)"
                @reset="restore('study.' + r.key)"
              />
            </div>
          </div>
          <RangeField
            :label="r.title"
            :min="r.min"
            :max="r.max"
            :steps="[...r.steps]"
            :unit="r.unit"
            v-model="form.study[r.key]"
            required
          />
        </div>
      </div>
    </template>
  </FeatureSettings>
</template>
<style scoped>
.study-switches,
.learning-limits {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.study-toggle,
.setting-origin,
.study-icon,
.review,
.review strong,
.study-limit strong {
  display: flex;
  align-items: center;
}
.study-toggle {
  gap: 12px;
  background: var(--subtle);
  border-radius: 16px;
  padding: 14px 16px;
  min-width: 0;
}
.study-icon {
  flex: none;
  width: 38px;
  height: 38px;
  justify-content: center;
  border-radius: 13px;
  background: var(--mint);
  color: var(--ok);
}
.study-icon svg {
  width: 21px;
  height: 21px;
}
.expression .study-icon {
  background: var(--tint);
  color: var(--brand);
}
.jargon .study-icon {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.study-caption {
  display: grid;
  gap: 1px;
  margin-right: auto;
}
.study-caption strong {
  line-height: 1.6;
}
.setting-origin {
  gap: 2px;
  flex-shrink: 0;
  min-height: 32px;
}
.study-caption .setting-origin {
  margin-bottom: -4px;
}
.study-warning {
  font-size: 13px;
  color: var(--orange);
  line-height: 1.5;
}
.review {
  padding: 0 3px 16px;
  gap: 12px 20px;
  justify-content: space-between;
  border-bottom: 1px solid var(--line);
  flex-wrap: wrap;
}
.review strong {
  gap: 8px;
}
.review strong svg {
  color: var(--brand);
  width: 18px;
}
.review-caption p {
  font-size: 13px;
  color: var(--muted);
  line-height: 1.6;
}
.review .segmented {
  flex-shrink: 0;
  max-width: 100%;
}
.review .segmented button {
  white-space: nowrap;
  flex: auto;
  font-size: 14px;
}
.learning-limits {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 18px;
}
.study-limit {
  display: grid;
  min-width: 0;
  gap: 6px;
  align-content: space-between;
}
.study-limit strong {
  font-size: 14px;
}
.study-limit .row {
  gap: 3px;
}
.learning-limits .setting-origin:has(button:disabled) :deep(button) {
  display: none;
}
@container feature-settings (width < 960px) {
  .learning-limits {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px 28px;
  }
}
@container feature-settings (width < 800px) {
  .study-toggle {
    padding: 11px;
    gap: 8px;
  }
  .study-icon {
    width: 32px;
    height: 32px;
  }
}
@container feature-settings (width < 710px) {
  .study-switches {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }
  .study-toggle {
    padding: 10px 14px;
    gap: 12px;
  }
  .study-caption {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    flex: 1;
    gap: 4px;
  }
  .study-caption .setting-origin {
    margin-bottom: 0;
  }
  .review {
    padding-inline: 0;
  }
  .review .segmented {
    width: 100%;
  }
}
@container feature-settings (width < 530px) {
  .learning-limits {
    grid-template-columns: minmax(0, 1fr);
  }
  .study-limit:not(:last-child) {
    border-bottom: 1px dashed var(--line);
    padding-bottom: 14px;
  }
}
@container feature-settings (width < 345px) {
  .study-caption {
    display: grid;
    gap: 0;
  }
  .study-caption .setting-origin {
    margin-bottom: -4px;
  }
  .study-toggle {
    padding-block: 8px;
  }
  .review .segmented button {
    font-size: 13px;
    padding-inline: 6px;
  }
}
</style>
