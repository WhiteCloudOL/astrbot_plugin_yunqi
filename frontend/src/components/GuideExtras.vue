<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from "vue";
import {
  ChevronRight,
  MessagesSquare,
  AudioLines,
  CloudSun,
  MoonStar,
  UserRoundStar,
  BookOpen,
  Gauge,
  NotebookPen,
  Palette,
  Check,
} from "@lucide/vue";
import {
  current,
  state,
  api,
  clone,
  worldTitle,
  message,
  type Row,
} from "../state";
import type { GuideProfile } from "../setupGuide";
import { validPrimary } from "../primaryOptions";
import type { BudgetDrafts } from "../dailyQuota";
import Toggle from "./Toggle.vue";
import Sheet from "./Sheet.vue";
import Feedback from "./Feedback.vue";

const GuideBudget = defineAsyncComponent(() => import("./GuideBudget.vue"));

const GuideRoutine = defineAsyncComponent(() => import("./GuideRoutine.vue"));
const BookOptions = defineAsyncComponent(() => import("./BookOptions.vue"));
const PrimaryOptions = defineAsyncComponent(
  () => import("./PrimaryOptions.vue"),
);
const GuideContact = defineAsyncComponent(() => import("./GuideContact.vue"));
const GuideOutput = defineAsyncComponent(() => import("./GuideOutput.vue"));
const GuideFeatures = defineAsyncComponent(() => import("./GuideFeatures.vue"));
const props = defineProps<{
  data: Row;
  form: Row;
  defaults: Row;
  profile?: GuideProfile;
  shared: Row;
  edited: Set<string>;
  pending: boolean;
  profileError: string;
}>();
const emit = defineEmits<{ retry: [] }>();
const output = defineModel<{ data: Row; settings: Row }>("output");
const budgets = defineModel<BudgetDrafts>("budgets", { required: true });
const options = [
  {
    key: "contact",
    title: "主动联系与群聊",
    desc: "频率、勿扰时段、接话方式",
    icon: MoonStar,
    color: "lilac",
  },
  {
    key: "messages",
    title: "消息分段与打字",
    desc: "分段数、速度、气泡预览",
    icon: MessagesSquare,
    color: "rose",
  },
  {
    key: "voice",
    title: "语音回复",
    desc: "合成服务、概率与试听",
    icon: AudioLines,
    color: "sky",
  },
  {
    key: "memory",
    title: "记忆与学习",
    desc: "云笺联动、表达学习与审核",
    icon: BookOpen,
    color: "mint",
  },
  {
    key: "life",
    title: "生活与创作",
    desc: "日程、心情、项目和创作",
    icon: Palette,
    color: "peach",
  },
  {
    key: "context",
    title: "对话与世界书",
    desc: "生活、兴趣、表达和世界书触发",
    icon: NotebookPen,
    color: "lilac",
  },
  {
    key: "primary",
    title: "主要用户",
    desc: "管理员继承、亲密度和互动偏好",
    icon: UserRoundStar,
    color: "rose",
  },
  {
    key: "budget",
    title: "每日用量",
    desc: "全局、平台或会话上限",
    icon: Gauge,
    color: "sky",
  },
] as const;
const roles = [
  {
    key: "routine",
    title: "作息与环境",
    desc: "时区、天气、日历和日程",
    icon: CloudSun,
    color: "peach",
  },

  {
    key: "book",
    title: "世界书生成",
    desc: "按人设提取词条的生成偏好",
    icon: NotebookPen,
    color: "lilac",
  },
] as const;
type Entry = (typeof options)[number] | (typeof roles)[number];
const item = ref<Entry>();
const busy = ref(false),
  error = ref(""),
  discard = ref(false);
const panel = ref<{ issue?: string }>();
const record = ref<Row>({});
const previous = ref("");
const changed = computed(
  () => !!previous.value && previous.value !== JSON.stringify(record.value),
);
const isRole = computed(() => roles.some((x) => x.key === item.value?.key));
const issue = computed(() => {
  const draft = record.value;
  if (
    item.value?.key === "primary" &&
    draft.primary &&
    !validPrimary(draft.primary)
  )
    return "请检查互动强度和起始亲密度。";

  return panel.value?.issue || "";
});
const selected = computed(() => worldTitle(current.value));
const code = (key: string) =>
  key +
  ":" +
  (roles.some((r) => r.key === key) ? props.profile?.world || "" : "");
async function open(next: Entry) {
  item.value = next;
  previous.value = "";
  busy.value = true;
  error.value = "";
  discard.value = false;
  const p = props.profile;
  const k = next.key;
  try {
    if (k === "messages" || k === "voice") {
      let source = output.value;
      if (!source) {
        const data = await api(
          "output",
          { level: "global", channel: "all" },
          true,
        );
        source = { data, settings: clone(data.overrides) };
        output.value = source;
      }
      record.value = { values: clone(source.settings) };
    } else if (k === "contact" || k === "memory" || k === "life") {
      record.value = {
        defaults: clone(props.defaults),
        form: clone(props.form),
      };
    } else if (k === "budget") {
      record.value = { budgets: clone(budgets.value) };
    } else if (k === "primary") {
      record.value = { primary: clone(props.shared.primary_settings) };
    } else if (k === "context") {
      record.value = {
        context: {
          ...props.shared.interactions,
          semantic: props.defaults.features.includes("semantic"),
        },
      };
    } else if (p) record.value = { config: clone(p.config) };
    previous.value = JSON.stringify(record.value);
  } catch (e) {
    error.value = message(e);
  } finally {
    busy.value = false;
  }
}
function close() {
  if (busy.value || state.busy) return;
  if (changed.value) {
    discard.value = true;
    return;
  }
  item.value = undefined;
}
function apply() {
  if (busy.value || !!issue.value || !item.value) return;
  const p = props.profile,
    d = record.value;
  if (changed.value) {
    props.edited.add(code(item.value.key));
    if (d.values && output.value) output.value.settings = d.values;
    if (d.defaults) {
      Object.assign(props.defaults, d.defaults);
      Object.assign(props.form, d.form);
    }
    if (d.config && p) p.config = d.config;
    if (d.primary) props.shared.primary_settings = d.primary;
    if (d.context) {
      const { semantic, ...options } = d.context;
      props.shared.interactions = options;
      if (semantic !== props.defaults.features.includes("semantic")) {
        props.defaults.features = semantic
          ? [...props.defaults.features, "semantic"]
          : props.defaults.features.filter((k: string) => k !== "semantic");
      }
    }
    if (d.budgets) {
      budgets.value = d.budgets;
      if (!Object.keys(d.budgets).length) props.edited.delete(code("budget"));
    }
  }
  item.value = undefined;
}
</script>
<template>
  <div class="extras">
    <section>
      <h2>全局默认</h2>
      <div class="choice-grid">
        <UiButton
          v-for="x in options"
          :key="x.key"
          class="extra"
          @click="open(x)"
        >
          <span :class="['mini-icon', x.color]"
            ><component :is="x.icon"
          /></span>
          <span class="grow"
            ><strong>{{ x.title }}</strong
            ><small>{{ x.desc }}</small></span
          >
          <Check
            v-if="edited.has(code(x.key))"
            class="done"
            aria-label="已调整"
          /><ChevronRight v-else />
        </UiButton>
      </div>
    </section>
    <section v-if="pending || profileError || profile || $slots.role">
      <div class="row between wrap">
        <h2>角色档案</h2>
        <slot name="role"
          ><span class="badge brand">{{ selected }}</span></slot
        >
      </div>
      <Feedback
        v-if="pending || profileError"
        :loading="pending"
        :error="profileError"
        @retry="emit('retry')"
      />
      <div v-else-if="profile" class="choice-grid">
        <UiButton
          v-for="x in roles"
          :key="x.key"
          class="extra"
          @click="open(x)"
        >
          <span :class="['mini-icon', x.color]"
            ><component :is="x.icon"
          /></span>
          <span class="grow"
            ><strong>{{ x.title }}</strong
            ><small>{{ x.desc }}</small></span
          >
          <Check
            v-if="edited.has(code(x.key))"
            class="done"
            aria-label="已调整"
          /><ChevronRight v-else />
        </UiButton>
      </div>
    </section>
    <p v-else class="note">
      绑定人设后，还能在这里调整作息、天气和世界书生成偏好。
    </p>
  </div>
  <Sheet
    v-if="item"
    center
    wide
    :studio="item.key === 'messages' || item.key === 'voice'"
    :title="item.title"
    :sub="
      isRole
        ? '角色档案 · ' + selected
        : item.key === 'budget'
          ? '按需选择范围，最后统一保存'
          : '全局默认 · 已单独调整的选项会保留'
    "
    :busy="busy"
    @close="close"
  >
    <Feedback
      v-if="busy || error"
      :loading="busy"
      :error="error"
      @retry="open(item)"
    />
    <div v-else class="stack option-panel">
      <GuideContact
        v-if="item.key === 'contact'"
        ref="panel"
        :defaults="record.defaults"
      />
      <GuideFeatures
        v-else-if="item.key === 'memory' || item.key === 'life'"
        :section="item.key"
        ref="panel"
        :data="data"
        :form="record.form"
        :defaults="record.defaults"
      />
      <GuideOutput
        v-else-if="(item.key === 'messages' || item.key === 'voice') && output"
        ref="panel"
        :section="item.key"
        :data="output.data"
        :values="record.values"
      />
      <GuideRoutine
        v-else-if="item.key === 'routine' && profile"
        ref="panel"
        :config="record.config"
        :base="profile.config"
      />
      <BookOptions
        v-else-if="item.key === 'book' && profile"
        profile-only
        ref="panel"
        :config="record.config"
        :base="profile.defaults"
      />
      <template v-else-if="item.key === 'context'">
        <div
          v-for="(title, key) in {
            chat_life_context: '参考日程与生活状态',
            chat_preference_context: '参考角色的兴趣和生活习惯',
            persona_hint: '用角色档案补充表达细节',
          }"
          :key="key"
          class="row between"
        >
          <span>{{ title }}</span><Toggle
            :label="title"
            v-model="record.context[key]"
          />
        </div>
        <BookOptions
          policy-only
          ref="panel"
          :config="record.context"
          :base="{
            ...data.interactions,
            semantic: data.role_defaults.features.includes('semantic'),
          }"
        />
      </template>
      <PrimaryOptions
        v-else-if="item.key === 'primary'"
        :draft="record.primary"
        level="global"
      />
      <GuideBudget
        v-else-if="item.key === 'budget'"
        ref="panel"
        v-model="record.budgets"
      />
    </div>
    <template #footer>
      <template v-if="discard">
        <span class="grow">放弃这一项的更改？</span>
        <UiButton class="secondary" @click="discard = false">继续编辑</UiButton>
        <UiButton class="secondary danger-text" @click="item = undefined"
          >放弃更改</UiButton
        >
      </template>
      <template v-else>
        <small v-if="issue" class="grow danger-text" role="alert">{{
          issue
        }}</small>
        <UiButton
          class="secondary"
          :disabled="busy || !!state.busy"
          @click="close"
          >返回</UiButton
        >
        <UiButton
          class="primary"
          :disabled="!!error || busy || !!issue || !!state.busy"
          @click="apply"
          ><Check />{{ changed ? "加入草稿" : "完成" }}</UiButton
        >
      </template>
    </template>
  </Sheet>
</template>
<style scoped>
.extras {
  display: grid;
  gap: 22px;
  grid-template-columns: minmax(0, 1fr);
  container: extras/inline-size;
}
.extras h2 {
  font-size: 16px;
  font-weight: 670;
}
.choice-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 12px;
}
.extra {
  display: flex;
  align-items: center;
  gap: 11px;
  text-align: left;
  min-width: 0;
  padding: 14px;
  border-radius: 16px;
  border: 1px solid var(--line);
  transition:
    background 0.22s,
    border-color 0.22s;
}
.extra:hover {
  background: var(--subtle);
  border-color: var(--border);
}
.extra .grow {
  flex: 1;
}
.extra strong {
  display: block;
  font-size: 14px;
  font-weight: 630;
}
.extra small {
  display: block;
  margin-top: 4px;
  font-weight: 430;
  line-height: 1.55;
  color: var(--muted);
  font-size: 12px;
}
.extra > svg {
  width: 15px;
  color: var(--muted);
}
.extra > svg.done {
  color: var(--ok);
}
.extra .mini-icon {
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  color: var(--accent);
  background: var(--tint);
  border-radius: 13px;
}
.extra .mint {
  color: var(--ok);
  background: var(--mint);
}
.extra .lilac {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.extra .sky {
  color: var(--sky);
  background: var(--sky-bg);
}
.extra .peach {
  color: var(--orange);
  background: var(--peach);
}
.extra:last-child:nth-child(odd) {
  grid-column: 1/-1;
}
.option-panel p,
.note {
  color: var(--muted);
  line-height: 1.65;
  font-size: 13px;
}
@container extras (width < 490px) {
  .choice-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }
  .extra {
    padding: 10px 13px;
  }
  .extra .mini-icon {
    width: 34px;
    height: 34px;
  }
  .extra small {
    margin-top: 1px;
  }
  .extras h2 {
    font-size: 15px;
  }
}
</style>
