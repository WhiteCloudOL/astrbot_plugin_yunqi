<script setup lang="ts">
import { computed, ref } from "vue";
import { ChevronRight, CopyPlus, Save, ShieldCheck, Trash2 } from "@lucide/vue";
import {
  action,
  api,
  go,
  pick,
  state,
  useDraft,
  when,
  type Row,
} from "../state";
import { status } from "../labels";
import AudiencePicker from "./AudiencePicker.vue";
import DateField from "./DateField.vue";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import Sheet from "./Sheet.vue";
import Tags from "./Tags.vue";

const props = defineProps<{ item?: Row; seed: Row }>();
const emit = defineEmits<{ close: []; saved: []; sense: [seed: Row] }>();
const draft = useDraft();
const removing = ref(false);
const form = computed(() => draft.form);
const jargon = computed(() => form.value.kind === "jargon");
const labels: Record<string, string> = { expression: "表达", jargon: "黑话" };
const reviews: Record<string, string> = {
  manual: "手动添加",
  human: "人工审核",
  model: "模型审核",
  pending: "待审核",
};
const choices = computed(() =>
  jargon.value
    ? ["pending", "understand", "use", "disabled"]
    : ["pending", "use", "disabled"],
);
const outdated = computed(
  () => props.item && props.item.revision !== form.value.revision,
);
const frozen = computed(() => !choices.value.includes(form.value.state));
const heading = computed(() => {
  if (removing.value) return "删除词条";
  if (props.item)
    return (
      (props.item.state === "pending" ? "审核" : "编辑") +
      labels[props.item.kind]
    );
  return props.seed.source ? "新增释义" : "新增词条";
});
const selected = ref<Row>({});
function open(discard = false) {
  const seed = props.seed;
  const defaults = {
    audience: seed.audience || "",
    kind: seed.kind,
    term: seed.term || "",
    meaning: "",
    example: "",
    avoid: "",
    triggers: [],
    confidence: 0.8,
    expires: null,
    state: "pending",
  };
  const values = props.item
    ? {
        ...defaults,
        ...pick(props.item, ["id", "revision", ...Object.keys(defaults)]),
      }
    : defaults;
  const key =
    props.item?.id ||
    (seed.source
      ? "sense/" + seed.source
      : "new/" + seed.kind + "/" + seed.audience);
  draft.open("phrase/" + key, values, discard);
  selected.value = {};
}
open();
const issue = computed(() => {
  const f = form.value;
  if (outdated.value) return "词条已更新，请载入最新内容。";
  if (frozen.value) return "请重新选择审核结果。";
  if (
    f.triggers.length > 8 ||
    f.triggers.some((t: string) => [...t].length > 24)
  )
    return "最多 8 个语境词，每个词不超过 24 个字。";
  if (f.state === "use" && f.confidence < 0.75)
    return "允许使用需达到 75% 置信度。";
  return "";
});
const invalid = computed(
  () =>
    !!(
      issue.value ||
      !form.value.audience ||
      !form.value.term.trim() ||
      !form.value.meaning.trim()
    ),
);
function choose(k: string) {
  form.value.kind = k;
  if (k === "expression" && form.value.state === "understand")
    form.value.state = "pending";
}
function sense() {
  const row = props.item!;
  emit("sense", {
    source: row.id,
    kind: "jargon",
    term: row.term,
    audience: row.audience,
    scope_name: row.scope_name,
    scope_contact: row.scope_contact,
  });
}
async function save() {
  const remove = removing.value;
  if (remove ? !props.item || outdated.value : invalid.value) return;
  await action(
    async () => {
      if (remove)
        await api("remove", {
          collection: "phrases",
          ...pick(props.item!, ["id", "revision"]),
          confirm: true,
        });
      else await api("phrase_save", form.value);
      draft.discard();
      emit("saved");
    },
    remove ? "已删除词条" : "已保存词条",
  );
}
</script>
<template>
  <Sheet
    center
    :wide="!removing"
    :title="heading"
    :sub="item?.scope_name || (seed.source ? seed.scope_name : undefined)"
    @close="removing ? (removing = false) : emit('close')"
  >
    <p v-if="removing" class="callout warn">
      将删除「{{ item?.term }}」的这条{{
        jargon ? "释义" : "表达"
      }}和关联证据。此操作无法撤销。
    </p>
    <template v-else>
      <div
        v-if="draft.restored"
        class="callout row wrap"
        :class="{ warn: outdated }"
      >
        {{ outdated ? "已保留旧版草稿。" : "已恢复未保存的草稿。" }}
        <button type="button" class="link" @click="open(true)">
          {{ outdated ? "载入最新内容" : "放弃草稿" }}
        </button>
      </div>
      <section v-if="item" class="origins">
        <div class="provenance">
          <div>
            <small>来源</small>
            <b>{{
              item.sources
                ? item.sources + " 条证据 · " + item.speakers + " 人"
                : item.review === "manual"
                  ? "手动添加"
                  : "暂无关联证据"
            }}</b>
            <small v-if="item.last_seen"
              >最近学习 {{ when(item.last_seen) }}</small
            >
          </div>
          <div>
            <small>审核</small>
            <b>{{ reviews[item.review] || status[item.state] }}</b>
            <small v-if="item.reviewed_at">{{ when(item.reviewed_at) }}</small>
          </div>
          <div>
            <small
              >对话参考<HelpTip
                label="对话参考"
                text="这条内容被选入对话参考的次数。实际回复由模型结合当时语境组织。"
            /></small>
            <b>{{ item.hits }} 次</b>
            <small v-if="item.last_hit">最近 {{ when(item.last_hit) }}</small>
          </div>
        </div>
        <p v-if="item.review_note" class="reason">{{ item.review_note }}</p>
      </section>
      <div class="scope-tools" v-if="item">
        <button
          v-if="item.scope_contact"
          type="button"
          class="link"
          @click="
            go('people', {
              id: item.scope_contact,
              tab: 'access',
              focus: 'permission-learn',
            })
          "
        >
          <ShieldCheck />会话权限<ChevronRight />
        </button>
        <button v-if="jargon" class="soft" type="button" @click="sense">
          <CopyPlus />新增释义
        </button>
      </div>
      <div class="where" v-else-if="!seed.source">
        <div class="segmented" role="group" aria-label="词条分类">
          <button
            v-for="(text, k) in labels"
            :key="k"
            :aria-pressed="form.kind === k"
            :class="{ active: form.kind === k }"
            type="button"
            @click="choose(k)"
          >
            {{ text }}
          </button>
        </div>
        <AudiencePicker
          v-model="form.audience"
          field="audience"
          kind="target"
          placeholder="选择私聊或群聊"
          :caption="
            selected.label ||
            (form.audience === seed.audience ? seed.scope_name : '')
          "
          @change="selected = $event"
        />
      </div>
      <div class="stack tight">
        <label class="field"
          >{{ jargon ? "词语" : "使用情境" }}
          <input
            v-model.trim="form.term"
            :readonly="!!seed.source"
            :data-focus="seed.source ? undefined : ''"
            :placeholder="jargon ? '本会话中的说法' : '通常在什么场合使用'"
            required
            maxlength="120"
          />
        </label>
        <label class="field"
          >{{ jargon ? "释义" : "表达方式" }}
          <textarea
            v-model.trim="form.meaning"
            :data-focus="seed.source ? '' : undefined"
            rows="2"
            required
            maxlength="600"
            :placeholder="
              jargon ? '在这一语境下的具体含义' : '描述句式、语气或习惯用法'
            "
          />
        </label>
        <label class="field"
          ><span
            >语境词<HelpTip
              label="语境词说明"
              text="同词有多种释义时，用语境词区分适用场合。最多 8 个，每个不超过 24 个字。"
          /></span>
          <Tags
            v-model="form.triggers"
            label="语境词"
            placeholder="用逗号分隔"
          />
        </label>
        <div class="fields">
          <label class="field"
            >例句<textarea
              v-model="form.example"
              maxlength="600"
              rows="2"
              placeholder="典型用法"
            />
          </label>
          <label class="field"
            >避免使用的情况<textarea
              v-model="form.avoid"
              maxlength="600"
              rows="2"
              placeholder="不适用的场合"
            />
          </label>
        </div>
        <div class="review-controls">
          <div class="field">
            <b
              >审核结果<HelpTip
                label="审核结果"
                :text="
                  jargon
                    ? '仅理解用于辨认含义。允许使用后还需会话的黑话和模仿权限。'
                    : '允许使用后，需匹配情境并已获会话的模仿权限。'
                "
            /></b>
            <div class="decision segmented" role="group" aria-label="审核结果">
              <button
                type="button"
                v-for="k in choices"
                :key="k"
                :aria-pressed="form.state === k"
                :class="{ active: form.state === k }"
                @click="form.state = k"
              >
                {{ k === "disabled" ? "禁用" : status[k] }}
              </button>
            </div>
          </div>
          <label class="field">
            <span class="row between"
              >置信度
              <strong>{{ Math.round(form.confidence * 100) }}%</strong></span
            >
            <input
              type="range"
              min="0"
              max="1"
              step=".01"
              aria-label="置信度"
              v-model.number="form.confidence"
            />
          </label>
        </div>
        <div class="field">
          <div class="row between">
            <span
              >有效至
              <small>{{
                form.expires
                  ? form.expires <= state.clock
                    ? "已过期"
                    : ""
                  : "长期"
              }}</small></span
            >
            <ResetButton
              label="有效期"
              :disabled="!form.expires"
              title="恢复长期有效"
              @reset="form.expires = null"
            />
          </div>
          <DateField v-model="form.expires" label="有效至" />
        </div>
        <div class="callout warn" v-if="issue" role="alert">{{ issue }}</div>
      </div>
    </template>
    <template #footer>
      <button
        v-if="item && !removing"
        class="link danger-text"
        :disabled="!!state.busy || !!outdated"
        @click="removing = true"
      >
        <Trash2 />删除
      </button>
      <span class="grow" />
      <button
        class="secondary"
        :disabled="!!state.busy"
        @click="removing ? (removing = false) : emit('close')"
      >
        返回
      </button>
      <button
        :class="removing ? 'destructive' : 'primary'"
        :disabled="!!state.busy || (!removing && (invalid || !draft.dirty))"
        @click="save"
      >
        <Save v-if="!removing" />{{ removing ? "确认删除" : "保存词条" }}
      </button>
    </template>
  </Sheet>
</template>
<style scoped>
.origins {
  background: var(--subtle);
  padding: 16px;
  border-radius: 15px;
  display: grid;
  gap: 12px;
}
.provenance {
  display: grid;
  grid-template-columns: 1.3fr 1fr 1fr;
  gap: 12px;
}
.provenance > div {
  display: grid;
  align-content: start;
  gap: 3px;
  font-size: 14px;
  min-width: 0;
}
.provenance b,
.review-controls b {
  font-weight: 570;
}
.provenance small {
  line-height: 1.55;
}
.reason {
  font-size: 13px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: var(--muted);
  padding-top: 10px;
  border-top: 1px solid var(--line);
}
.scope-tools,
.where {
  display: flex;
  align-items: center;
  gap: 10px;
  justify-content: space-between;
  flex-wrap: wrap;
}
.where :deep(.picker) {
  flex: 1 1 225px;
}
.review-controls {
  display: grid;
  grid-template-columns: 1.6fr 1fr;
  gap: 18px;
  align-items: start;
}
.review-controls input[type="range"] {
  width: 100%;
  margin: 0;
  height: 42px;
  padding: 0;
}
.decision {
  display: flex;
  min-width: 0;
}
.decision button {
  flex: 1;
  font-size: 13px;
  padding-inline: 6px;
  white-space: nowrap;
}
@media (max-width: 640px) {
  .origins {
    padding: 12px;
  }
  .provenance {
    gap: 8px;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .provenance > div:first-child {
    grid-column: 1/-1;
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }
  .review-controls {
    grid-template-columns: 1fr;
    gap: 12px;
  }
  .decision button {
    padding-inline: 4px;
    font-size: 13px;
  }
  .where .segmented {
    flex: 1 0 100%;
    display: flex;
  }
  .where .segmented button {
    flex: 1;
  }
}
</style>
