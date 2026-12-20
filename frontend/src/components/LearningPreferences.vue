<script setup lang="ts">
import { computed, ref } from "vue";
import {
  SlidersHorizontal,
  Lightbulb,
  MessagesSquare,
  BookOpenCheck,
} from "@lucide/vue";
import {
  current,
  state,
  sync,
  action,
  api,
  clone,
  useLoad,
  worldTitle,
  type Row,
} from "../state";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import Toggle from "./Toggle.vue";
import Sheet from "./Sheet.vue";
import Feedback from "./Feedback.vue";

const emit = defineEmits<{ saved: [] }>();
const { data, error, loading, reload } = useLoad(() => api("world", {}, true));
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
    help: "积累不同的有效消息后再提炼。群聊至少需要两位说话者。",
  },
  {
    key: "interval",
    title: "最短学习间隔",
    min: 1,
    max: 1440,
    unit: "分钟",
    help: "同一会话两批学习之间的最短间隔。",
  },
  {
    key: "lifetime",
    title: "新条目有效期",
    min: 1,
    max: 730,
    unit: "天",
    help: "到期后不再用于回复。可在条目中修改。",
  },
  {
    key: "spacing",
    title: "表达使用间隔",
    min: 1,
    max: 30,
    unit: "轮",
    help: "同一会话每隔多少轮可以再次参考表达。黑话只在语境相关时匹配。",
  },
] as const;
const selected = ref<"role" | "global">("role");
const opened = ref(false);
const forms = ref<Record<string, Row>>({});
const initial = ref<Record<string, Row>>({});
const revisions = ref<Record<string, number>>({});
const cfg = computed(() => forms.value[selected.value]);
const base = computed(() =>
  selected.value === "global"
    ? data.value?.factory_defaults
    : data.value?.role_defaults,
);
const enabled = (c: Row) => c.features.includes("learning");
const changed = computed(
  () =>
    JSON.stringify(cfg.value) !== JSON.stringify(initial.value[selected.value]),
);
const valid = computed(() =>
  limits.every(
    ({ key, min, max }) =>
      Number.isInteger(cfg.value.study[key]) &&
      cfg.value.study[key] >= min &&
      cfg.value.study[key] <= max,
  ),
);
const blocked = computed(() =>
  [...(data.value?.denied || []), ...(data.value?.config.denied || [])].some(
    (k) => ["learn", "record", "reference"].includes(k),
  ),
);
function open() {
  if (!data.value) return;
  selected.value = "role";
  initial.value = clone({
    role: data.value.config,
    global: data.value.role_defaults,
  });
  forms.value = clone(initial.value);
  revisions.value = {
    role: data.value.revision,
    global: data.value.global_revision,
  };
  opened.value = true;
}
function feature(on: boolean) {
  if (on === enabled(cfg.value)) return;
  cfg.value.features = on
    ? [...cfg.value.features, "learning"]
    : cfg.value.features.filter((f: string) => f !== "learning");
  cfg.value.preset = "custom";
}
function resetAll() {
  feature(enabled(base.value));
  cfg.value.study = clone(base.value.study);
}
async function save() {
  const scope = selected.value,
    revision = revisions.value[scope];
  await action(
    async () => {
      if (scope === "global")
        await api("global_save", { revision, role_defaults: cfg.value });
      else await api("world_save", { revision, config: cfg.value });
      opened.value = false;
      await sync();
      state.version++;
      emit("saved");
    },
    scope === "global" ? "已保存全局学习设置" : "已保存角色学习设置",
  );
}
</script>
<template>
  <Feedback v-if="!data" :loading="loading" :error="error" @retry="reload" />
  <section v-else class="card learning-setup">
    <div v-for="s in sources" :key="s.key" class="row">
      <span class="mini-icon brand"><component :is="s.icon" /></span>
      <div>
        <strong>{{ s.title }}</strong><small>{{
          blocked
            ? "权限受限"
            : enabled(data.config) && data.config.study[s.key]
              ? "已开启"
              : "已关闭"
        }}</small>
      </div>
    </div>
    <div class="row">
      <span class="mini-icon good"><BookOpenCheck /></span>
      <div>
        <strong>{{
          data.config.study.review === "model" ? "模型审核" : "人工审核"
        }}</strong><small>{{
          data.config.study.review === "model"
            ? "存疑项转人工"
            : "新条目自动入库待审"
        }}</small>
      </div>
    </div>
    <button class="secondary" @click="open">
      <SlidersHorizontal />学习设置
    </button>
  </section>
  <Sheet v-if="opened && data" center title="学习设置" @close="opened = false">
    <div class="row between wrap">
      <div class="segmented">
        <button
          v-for="scope in ['global', 'role'] as const"
          :key="scope"
          :class="{ active: selected === scope }"
          :disabled="changed && selected !== scope"
          @click="selected = scope"
        >
          {{ scope === "global" ? "全局默认" : worldTitle(current) }}
        </button>
      </div>
      <ResetButton
        group
        :label="selected === 'global' ? '恢复默认' : '跟随全局'"
        @reset="resetAll"
      />
    </div>
    <div class="stack tight">
      <div class="row between">
        <strong
          >自动学习<HelpTip
            label="自动学习"
            text="关闭后暂停采集和使用自动学到的条目。手动添加的条目仍按会话权限使用。"
        /></strong>
        <div class="row">
          <Toggle
            label="自动学习"
            :model-value="enabled(cfg)"
            @update:model-value="feature"
          />
          <ResetButton
            label="自动学习"
            :disabled="enabled(cfg) === enabled(base)"
            @reset="feature(enabled(base))"
          />
        </div>
      </div>
      <div v-for="s in sources" :key="s.key" class="row between">
        <span>{{ s.title }}<HelpTip :label="s.title" :text="s.help" /></span>
        <div class="row">
          <Toggle
            :label="s.title"
            v-model="cfg.study[s.key]"
            :disabled="!enabled(cfg)"
          />
          <ResetButton
            :label="s.title"
            :disabled="cfg.study[s.key] === base.study[s.key]"
            @reset="cfg.study[s.key] = base.study[s.key]"
          />
        </div>
      </div>
    </div>
    <div class="stack tight">
      <strong
        >新条目审核<HelpTip
          label="审核方式"
          text="自动提炼后先入库。模型审核会额外调用一次审核模型，低置信度或未能完成的条目保留待审。"
      /></strong>
      <div class="row">
        <div class="segmented grow">
          <button
            v-for="(title, key) in {
              manual: '人工审核',
              model: 'LLM 自动审核',
            }"
            :key="key"
            :class="{ active: cfg.study.review === key }"
            @click="cfg.study.review = key"
          >
            {{ title }}
          </button>
        </div>
        <ResetButton
          label="审核方式"
          :disabled="cfg.study.review === base.study.review"
          @reset="cfg.study.review = base.study.review"
        />
      </div>
    </div>
    <div class="learning-limits">
      <div v-for="r in limits" :key="r.key" class="stack tight">
        <strong
          >{{ r.title }}<HelpTip :label="r.title" :text="r.help"
        /></strong>
        <div class="row">
          <input
            type="number"
            v-model.number="cfg.study[r.key]"
            :min="r.min"
            :max="r.max"
            :aria-label="r.title"
          /><small>{{ r.unit }}</small
          ><ResetButton
            :label="r.title"
            :disabled="cfg.study[r.key] === base.study[r.key]"
            @reset="cfg.study[r.key] = base.study[r.key]"
          />
        </div>
        <small
          v-if="
            !Number.isInteger(cfg.study[r.key]) ||
            cfg.study[r.key] < r.min ||
            cfg.study[r.key] > r.max
          "
          role="alert"
          >请输入 {{ r.min }} 至 {{ r.max }} 的整数</small
        >
      </div>
    </div>
    <template #footer>
      <button class="secondary" @click="opened = false">取消</button>
      <button
        class="primary"
        :disabled="!valid || !changed || !!state.busy"
        @click="save"
      >
        保存学习设置
      </button>
    </template>
  </Sheet>
</template>
<style scoped>
.learning-setup {
  display: grid;
  grid-template-columns: 1fr 1fr 1.28fr auto;
  align-items: center;
  gap: 16px;
  padding-block: 18px;
}
.learning-setup small {
  display: block;
  margin-top: 3px;
}
.learning-setup .mini-icon {
  flex: none;
}
.learning-limits {
  display: grid;
  gap: 18px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.learning-limits small {
  flex: none;
}
.learning-limits input {
  min-width: 0;
}
@media (max-width: 920px) {
  .learning-setup {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 500px) {
  .learning-setup {
    gap: 9px;
    padding: 13px 16px;
  }
  .learning-setup .row > div {
    display: flex;
    gap: 6px;
    align-items: center;
    flex-wrap: wrap;
  }
  .learning-setup .row strong {
    font-size: 0.94rem;
  }
  .learning-setup small {
    margin: 0;
    font-size: 0.85rem;
  }
  .learning-setup .row:nth-child(3) {
    grid-row: 2;
    grid-column: 1;
  }
  .learning-setup .row:nth-child(3) small {
    display: none;
  }
  .learning-setup .secondary {
    min-height: 34px;
    font-size: 0.91rem;
    padding-block: 5px;
  }
  .learning-setup .mini-icon {
    display: none;
  }
  .learning-limits {
    grid-template-columns: 1fr;
  }
  .learning-setup .secondary {
    padding-inline: 5px;
  }
}
</style>
