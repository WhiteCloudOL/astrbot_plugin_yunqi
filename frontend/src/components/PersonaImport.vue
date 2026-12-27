<script setup lang="ts">
import { computed, ref, onBeforeUnmount } from "vue";
import { Check, Sparkles, Square } from "@lucide/vue";
import {
  action,
  api,
  clone,
  current,
  notice,
  state,
  message,
  type Row,
} from "../state";
import Sheet from "./Sheet.vue";
import PersonaModelPicker from "./PersonaModelPicker.vue";
import Tags from "./Tags.vue";
import HelpTip from "./HelpTip.vue";
import ResetButton from "./ResetButton.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import { profileFields, profileSections } from "../personaProfile";

const props = defineProps<{
  kind: "profile" | "books";
  profile?: Row;
  preference?: string;
  defaults?: Row;
  catalog?: Row;
  initialProvider?: string;
  stageBooks?: boolean;
}>();
const emit = defineEmits<{
  close: [];
  apply: [values: Row];
  staged: [items: Row[]];
  imported: [];
}>();
type ProfileItem = {
  key: string;
  value: string;
  old: string;
  selected: boolean;
};
type BookItem = {
  title: string;
  body: string;
  keywords: string[];
  always: boolean;
  category?: string;
  selected: boolean;
};
const bookCategories: Record<string, string> = {
  world: "世界观",
  location: "地点",
  organization: "组织",
  person: "人物与关系",
  rule: "规则",
  concept: "专有名词",
  history: "历史",
  artifact: "设定物件",
};
const profileItems = ref<ProfileItem[]>([]);
const profileGroups = computed(() =>
  Object.values(profileSections)
    .map((section) => ({
      title: section.title,
      items: profileItems.value.filter((r) => section.keys.includes(r.key)),
    }))
    .filter((section) => section.items.length),
);
type RoutineTime = {
  key: "sleep" | "wake";
  title: string;
  value: string;
  old: string;
  evidence: string;
  selected: boolean;
};
type AnchorItem = {
  title: string;
  start: string;
  end: string;
  days: number[];
  location: string;
};
type RoutineAnchor = AnchorItem & { selected: boolean; evidence: string };
const routineTimes = ref<RoutineTime[]>([]);
const anchors = ref<RoutineAnchor[]>([]);
const existingAnchors = computed<AnchorItem[]>(
  () => props.profile?.anchors || [],
);
const provider = ref(props.initialProvider || "");
const picker = ref<InstanceType<typeof PersonaModelPicker>>();
const canGenerate = computed(
  () => !!picker.value?.ready && !state.busy && !state.host.model_guard,
);
const preference = ref(props.preference || "");
const preferenceChanged = computed(
  () => preference.value !== (props.preference || ""),
);
const anchorKey = (x: AnchorItem) =>
  JSON.stringify([
    x.title.trim().normalize("NFKC"),
    x.start,
    x.end,
    [...new Set(x.days)].sort(),
  ]);
const chosenAnchors = computed(() => anchors.value.filter((r) => r.selected));
const anchorCount = computed(
  () => existingAnchors.value.length + chosenAnchors.value.length,
);
function anchorInvalid(r: AnchorItem) {
  return (
    !r.title.trim() || !r.start || !r.end || r.start === r.end || !r.days.length
  );
}
const anchorDuplicates = computed(() => {
  const seen = new Set(existingAnchors.value.map(anchorKey));
  for (const row of chosenAnchors.value) {
    const key = anchorKey(row);
    if (seen.has(key)) return true;
    seen.add(key);
  }
  return false;
});
const sameHours = computed(() => {
  const values = Object.fromEntries(
    routineTimes.value.filter((r) => r.selected).map((r) => [r.key, r.value]),
  );
  return (
    (values.sleep || props.profile?.sleep) ===
      (values.wake || props.profile?.wake) &&
    routineTimes.value.some((r) => r.selected)
  );
});
const books = ref<BookItem[]>([]);
const result = ref<Row>();
const title = computed(() =>
  props.kind === "profile" ? "生成角色档案" : "生成世界书",
);
const profileMode = computed(() => props.kind === "profile");
const selectedCount = computed(() =>
  profileMode.value
    ? [...profileItems.value, ...routineTimes.value, ...anchors.value].filter(
        (r) => r.selected,
      ).length
    : books.value.filter((r) => r.selected).length,
);
const invalid = computed(() =>
  profileMode.value
    ? profileItems.value.some((r) => r.selected && !r.value.trim()) ||
      routineTimes.value.some((r) => r.selected && !r.value) ||
      chosenAnchors.value.some(anchorInvalid) ||
      anchorCount.value > 36 ||
      anchorDuplicates.value ||
      sameHours.value
    : books.value.some(
        (r) =>
          r.selected &&
          (!r.title.trim() ||
            !r.body.trim() ||
            (!r.always && !r.keywords.length) ||
            r.keywords.length > 8 ||
            r.keywords.some((k) => k.length > 120)),
      ),
);

const reviewValues = computed(() =>
  JSON.stringify([
    profileItems.value,
    routineTimes.value,
    anchors.value,
    books.value,
  ]),
);
const originalReview = ref("");
const replacing = ref(false);
const requestId = ref("");
const elapsed = ref(0);
const cancelling = ref(false);
let tick = 0;
async function cancel() {
  const id = requestId.value;
  if (!id || cancelling.value) return;
  cancelling.value = true;
  try {
    const response = await api("persona_cancel", { id });
    if (!response.cancelled && requestId.value === id) cancelling.value = false;
  } catch (e) {
    if (requestId.value === id) {
      state.alert = message(e);
      cancelling.value = false;
    }
  }
}
onBeforeUnmount(() => {
  window.clearInterval(tick);
  if (requestId.value) void cancel();
});
function generate() {
  if (!canGenerate.value) return;
  if (
    result.value &&
    !replacing.value &&
    originalReview.value !== reviewValues.value
  ) {
    replacing.value = true;
    return;
  }
  replacing.value = false;
  action(async () => {
    const started = Date.now();
    requestId.value =
      started.toString(36) + "-" + Math.random().toString(36).slice(2);
    elapsed.value = 0;
    tick = window.setInterval(() => {
      elapsed.value = Math.floor((Date.now() - started) / 1000);
    }, 1000);
    let response: Row;
    try {
      response = await api("persona_generate", {
        kind: props.kind,
        provider: provider.value,
        request_id: requestId.value,
        preference: profileMode.value ? preference.value : props.preference,
      });
    } finally {
      requestId.value = "";
      cancelling.value = false;
      window.clearInterval(tick);
    }
    if (response.cancelled) {
      notice("已停止生成，原有内容已保留");
      return;
    }
    if (profileMode.value) {
      profileItems.value = Object.keys(profileFields)
        .filter(
          (key) =>
            response.profile[key] &&
            response.profile[key] !== props.profile?.[key],
        )
        .map((key) => ({
          key,
          value: response.profile[key],
          old: props.profile?.[key] || "",
          selected: !props.profile?.[key],
        }));
      const times = { sleep: "休息时间", wake: "起床时间" } as const;
      routineTimes.value = (Object.keys(times) as ("sleep" | "wake")[])
        .filter(
          (key) =>
            response.profile[key] &&
            response.profile[key] !== props.profile?.[key],
        )
        .map((key) => ({
          key,
          title: times[key],
          value: response.profile[key],
          old: props.profile?.[key] || "",
          evidence: response.routine_evidence?.[key] || "",
          selected:
            !props.profile?.[key] ||
            props.profile[key] === props.defaults?.[key],
        }));
      const seen = new Set(existingAnchors.value.map(anchorKey));
      const generated = (response.profile.anchors || []) as AnchorItem[];
      anchors.value = generated.flatMap((anchor, i) => {
        const key = anchorKey(anchor);
        if (seen.has(key)) return [];
        seen.add(key);
        return [
          {
            ...clone(anchor),
            evidence: response.routine_evidence?.anchors?.[i] || "",
            selected: seen.size <= 36,
          },
        ];
      });
    } else {
      books.value = response.items.map((item: Omit<BookItem, "selected">) => ({
        ...item,
        selected: true,
      }));
    }
    originalReview.value = reviewValues.value;
    result.value = response;
  });
}

function apply() {
  if ((!selectedCount.value && !preferenceChanged.value) || invalid.value)
    return;
  if (profileMode.value) {
    const patch = Object.fromEntries(
      [...profileItems.value, ...routineTimes.value]
        .filter((r) => r.selected)
        .map((r) => [r.key, r.value.trim()]),
    ) as Row;
    if (chosenAnchors.value.length) {
      patch.anchors = [
        ...existingAnchors.value,
        ...chosenAnchors.value.map(({ title, start, end, days, location }) => ({
          title: title.trim(),
          start,
          end,
          days: [...new Set(days)].sort(),
          location: location.trim(),
        })),
      ];
    }
    if (preferenceChanged.value)
      patch.profile_preference = preference.value.trim();
    emit("apply", patch);
    notice("已加入角色档案草稿");
    emit("close");
    return;
  }
  action(async () => {
    const items = books.value
      .filter((r) => r.selected)
      .map(({ title, body, keywords, always, category }) => ({
        title,
        body,
        keywords,
        always,
        category,
      }));
    if (props.stageBooks) {
      emit("staged", items);
      emit("close");
      notice("已加入世界书草稿，最后一步保存后启用");
      return;
    }
    const response = await api("persona_book_import", { items, confirm: true });
    notice(
      `已导入并启用 ${response.imported} 条${response.skipped ? `，跳过 ${response.skipped} 条重复` : ""}`,
    );
    emit("imported");
    emit("close");
  });
}
</script>
<template>
  <Sheet
    :title="title"
    :sub="current?.persona_name"
    center
    @close="emit('close')"
  >
    <PersonaModelPicker
      ref="picker"
      v-model="provider"
      :kind="kind"
      :catalog="catalog"
    />
    <section v-if="profileMode" class="stack tight preference">
      <div class="row between">
        <h3>
          档案生成偏好
          <HelpTip
            text="用于基础档案、作息与固定事项的生成。偏好将随选中的档案内容加入角色草稿。"
          />
        </h3>
        <ResetButton
          v-if="defaults && preference !== defaults.profile_preference"
          label="档案生成偏好"
          @reset="preference = defaults.profile_preference"
        />
      </div>
      <UiTextarea
        v-model="preference"
        :disabled="!!state.busy"
        maxlength="600"
        rows="4"
        aria-label="档案生成偏好"
      />
    </section>
    <template v-if="!result">
      <div class="source-note">
        <Sparkles />
        <p>
          根据当前 AstrBot 人设整理{{
            profileMode ? "基础档案、作息与固定事项" : "世界书条目"
          }}草稿，生成会消耗模型额度。
        </p>
      </div>
      <p v-if="state.host.model_guard" class="callout warn">
        后台模型已暂停，请在设置中启用后再生成。
      </p>
    </template>
    <section v-else class="stack" :inert="!!state.busy">
      <div class="row between wrap muted">
        <small v-if="result.selection" class="draft-provider"
          >草稿来自
          {{
            result.selection.title ||
            result.selection.id ||
            result.selection.model
          }}<template v-if="result.fallback"> · 备选模型</template></small
        >
        <small>{{ selectedCount }} 项已选</small>
      </div>
      <p
        class="callout"
        v-if="
          profileMode &&
          (profileItems.length || routineTimes.length || anchors.length)
        "
      >
        已有内容默认不选。将选中的内容加入档案草稿，保存后生效。
      </p>
      <p class="callout" v-else-if="!profileMode && books.length">
        逐条编辑或取消勾选。{{
          stageBooks
            ? "最后一步保存后启用选中条目。"
            : "导入后新条目默认启用，已有条目保持原状态。"
        }}
      </p>
      <small v-if="result.skipped"
        >已跳过 {{ result.skipped }} 条重复内容。</small
      >
      <small v-if="!profileMode && result.filtered"
        >已过滤 {{ result.filtered }} 条不属于外部世界设定的内容。</small
      >
      <p
        v-if="
          profileMode
            ? !profileItems.length && !routineTimes.length && !anchors.length
            : !books.length
        "
        class="muted"
      >
        没有可导入的新内容。
      </p>
      <template v-if="profileMode">
        <h3 v-if="profileItems.length" class="group-title">基础档案</h3>
        <div
          v-for="section in profileGroups"
          :key="section.title"
          class="stack tight"
        >
          <h3>{{ section.title }}</h3>
          <section
            v-for="r in section.items"
            :key="r.key"
            class="preview-item stack tight"
          >
            <label class="check"
              ><UiInput type="checkbox" v-model="r.selected" />{{
                profileFields[r.key].title
              }}</label
            >
            <details v-if="r.old" class="old-value">
              <summary>查看当前内容</summary>
              <p>{{ r.old }}</p>
            </details>
            <UiInput
              v-if="profileFields[r.key].kind !== 'long'"
              v-model="r.value"
              maxlength="120"
              :aria-label="profileFields[r.key].title"
            />
            <UiTextarea
              v-else
              v-model="r.value"
              maxlength="600"
              rows="3"
              :aria-label="profileFields[r.key].title"
            />
          </section>
        </div>
        <h3 class="group-title">作息与固定事项</h3>
        <p v-if="!routineTimes.length && !anchors.length" class="muted">
          暂无可确认的新作息或固定事项。
        </p>
        <section
          v-for="r in routineTimes"
          :key="r.key"
          class="preview-item stack tight"
        >
          <div class="row between">
            <label class="check"
              ><UiInput type="checkbox" v-model="r.selected" />{{
                r.title
              }}</label
            >
            <HelpTip v-if="r.evidence" label="人设依据" :text="r.evidence" />
          </div>
          <div class="row between">
            <UiDate type="time" v-model="r.value" :aria-label="r.title" /><small
              v-if="r.old"
              >当前 {{ r.old }}</small
            >
          </div>
        </section>
        <section
          v-for="(r, i) in anchors"
          :key="i"
          class="preview-item stack tight"
        >
          <div class="row between">
            <label class="check"
              ><UiInput type="checkbox" v-model="r.selected" />固定事项
              {{ i + 1 }}</label
            ><HelpTip v-if="r.evidence" label="人设依据" :text="r.evidence" />
          </div>
          <UiInput
            v-model.trim="r.title"
            maxlength="120"
            aria-label="事项名称"
          />
          <TimeWindowEditor
            mode="hours"
            v-model:start="r.start"
            v-model:end="r.end"
            v-model:days="r.days"
            :tz="profile?.timezone"
          />
          <UiInput
            v-model.trim="r.location"
            maxlength="120"
            aria-label="事项地点"
            placeholder="地点（可留空）"
          />
        </section>
        <small v-if="anchorCount > 36" class="danger-text"
          >最多保留 36 个固定事项。</small
        >
        <small v-if="anchorDuplicates" class="danger-text"
          >有重复的固定事项，请取消选择或调整时间。</small
        >
      </template>
      <template v-else>
        <section
          v-for="(r, i) in books"
          :key="i"
          class="preview-item stack tight"
        >
          <div class="row">
            <UiInput
              type="checkbox"
              v-model="r.selected"
              :aria-label="'选择 ' + r.title"
            />
            <UiInput
              class="grow"
              v-model.trim="r.title"
              maxlength="120"
              :aria-label="'条目标题 ' + (i + 1)"
            />
            <span
              v-if="r.category && bookCategories[r.category]"
              class="badge quiet"
              >{{ bookCategories[r.category] }}</span
            >
          </div>
          <UiTextarea
            v-model="r.body"
            rows="4"
            maxlength="1500"
            :aria-label="r.title + '正文'"
          />
          <div class="field">
            触发词<Tags v-model="r.keywords" :label="r.title + '触发词'" />
          </div>
          <label class="check"
            ><UiInput type="checkbox" v-model="r.always" />无需关键词</label
          >
        </section>
      </template>
      <p v-if="invalid" class="danger-text" role="alert">
        {{
          profileMode
            ? "请检查已选档案项目与固定事项的时段。"
            : "请填写已选条目的标题、正文和触发条件，触发词最多 8 个。"
        }}
      </p>
    </section>
    <template #footer>
      <div class="row generate-wait" v-if="requestId">
        <div class="grow">
          <strong role="status">{{
            cancelling
              ? "正在停止生成"
              : profileMode
                ? "正在整理角色档案"
                : "正在整理世界书"
          }}</strong>
          <span class="elapsed">{{ elapsed }} 秒</span>
          <small v-if="elapsed >= 20"
            >仍在等待模型回复，可停止本次生成。已发出的请求可能计入用量。</small
          >
        </div>
        <UiButton class="secondary" :disabled="cancelling" @click="cancel"
          ><Square />停止生成</UiButton
        >
      </div>
      <template v-else>
        <UiButton
          class="secondary"
          :disabled="!!state.busy"
          @click="emit('close')"
        >
          取消
        </UiButton>
        <UiButton
          v-if="profileMode && !result && preferenceChanged"
          class="secondary"
          :disabled="!!state.busy"
          @click="
            emit('apply', { profile_preference: preference.trim() });
            emit('close');
          "
        >
          应用偏好
        </UiButton>
        <UiButton
          v-if="!result"
          class="primary"
          :disabled="!canGenerate"
          @click="generate"
        >
          <Sparkles />开始生成
        </UiButton>
        <UiButton
          v-if="result"
          class="secondary"
          :disabled="!canGenerate"
          @click="generate"
        >
          重新生成
        </UiButton>
        <UiButton
          v-if="result"
          class="primary"
          :disabled="
            !!state.busy ||
            (!selectedCount && !(profileMode && preferenceChanged)) ||
            invalid
          "
          v-check-dates
          @click="apply"
        >
          <Check />{{
            profileMode
              ? "加入档案草稿"
              : stageBooks
                ? "加入世界书草稿"
                : "确认导入"
          }}
        </UiButton>
      </template>
    </template>
  </Sheet>
  <Sheet
    v-if="replacing"
    title="替换当前草稿？"
    center
    @close="replacing = false"
  >
    <p>这份草稿有改动。重新生成成功后会替换草稿，已保存的内容保持不变。</p>
    <template #footer>
      <UiButton class="secondary" @click="replacing = false">保留草稿</UiButton>
      <UiButton class="primary" :disabled="!canGenerate" @click="generate"
        >确认重新生成</UiButton
      >
    </template>
  </Sheet>
</template>
<style scoped>
.generate-wait {
  flex: 1;
  gap: 12px;
  font-size: 14px;
  min-width: min(175px, 100%);
  flex-wrap: wrap;
}
.generate-wait .grow {
  flex: 1 1 135px;
  line-height: 1.65;
}
.generate-wait strong {
  font-weight: 580;
}
.generate-wait .elapsed {
  display: inline-block;
  margin-inline-start: 9px;
  color: var(--accent);
  font-variant-numeric: tabular-nums;
}
.generate-wait small {
  display: block;
  font-size: 12px;
  color: var(--muted);
}
.generate-wait .secondary {
  flex: 0 0 auto;
}
.generate-wait .secondary svg {
  width: 14px;
  height: 14px;
}
.preference {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}
.group-title {
  margin-top: 10px;
  color: var(--accent);
}
.source-note {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  color: var(--muted);
  line-height: 1.65;
}
.source-note svg {
  color: var(--accent);
  flex: none;
  width: 20px;
  margin-top: 3px;
}
.draft-provider {
  min-width: 0;
  overflow-wrap: anywhere;
}
.source-note p {
  margin: 0;
}
.preview-item {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 12px;
}
.preview-item .check {
  font-weight: 570;
}
.preview-item > .row > input.grow {
  min-width: 0;
}
.old-value {
  color: var(--muted);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.old-value summary {
  cursor: pointer;
}
.old-value p {
  white-space: pre-wrap;
  margin: 6px 0;
}
</style>
