<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { SlidersHorizontal } from "@lucide/vue";
import {
  state,
  api,
  action,
  sync,
  focus,
  useDraft,
  pick,
  type Row,
} from "../state";
import { usePolicyScope } from "../usePolicyScope";
import DraftActions from "./DraftActions.vue";
import Feedback from "./Feedback.vue";
import ResetButton from "./ResetButton.vue";
import SettingScope from "./SettingScope.vue";

const props = defineProps<{
  title: string;
  feature: "learning" | "semantic";
  fields: string[];
  validate?: (form: Row) => string;
}>();
const emit = defineEmits<{ saved: [] }>();
const {
  level,
  endpoint,
  contact,
  id,
  data,
  selected,
  pending,
  empty,
  target,
  label,
  inherited,
  error,
  loading,
  reload,
} = usePolicyScope();
const draft = useDraft();
const panel = ref<HTMLElement>();
const height = ref(0);
const waiting = computed(() => pending.value || loading.value);
watch(id, () => {
  height.value = panel.value?.offsetHeight ?? 0;
});
function subset(cfg: Row) {
  return {
    ...pick(cfg, props.fields),
    [props.feature]: cfg.features.includes(props.feature),
  };
}
const base = computed(() =>
  data.value?.parent ? subset(data.value.parent) : undefined,
);
function reset(fresh = true) {
  if (!data.value?.config) return;
  draft.open(
    props.feature + "/" + id.value,
    {
      revision: data.value.revision,
      ...subset(data.value.config),
      inherit: [],
    },
    fresh,
  );
  if (state.args.focus) focus(state.args.focus);
}
watch(data, () => reset(false));
const fields = computed(() => [
  props.feature,
  ...props.fields.flatMap((key) =>
    key === "study"
      ? Object.keys(base.value?.study || {}).map((field) => "study." + field)
      : [key],
  ),
]);
const path = (key: string) => (key === props.feature ? "features." + key : key);
function leaf(row: Row, key: string) {
  return key.startsWith("study.") ? row.study[key.slice(6)] : row[key];
}
function pinned(key: string) {
  if (level.value === "global") return false;
  const [section, field] = path(key).split(".");
  const patch = data.value?.overrides || {};
  return field
    ? Object.hasOwn(patch[section] || {}, field)
    : Object.hasOwn(patch, section);
}
function own(key: string) {
  if (!base.value) return false;
  const inherited = leaf(base.value, key);
  return (
    leaf(draft.form, key) !== inherited ||
    (pinned(key) &&
      leaf(draft.original, key) === inherited &&
      !draft.form.inherit.includes(path(key)))
  );
}
function restore(key: string) {
  if (!base.value || !own(key)) return;
  const inherited = leaf(base.value, key);
  if (key.startsWith("study.")) draft.form.study[key.slice(6)] = inherited;
  else draft.form[key] = inherited;
  // Numeric equality alone cannot express relinquishing an explicit override.
  if (
    pinned(key) &&
    leaf(draft.original, key) === inherited &&
    !draft.form.inherit.includes(path(key))
  )
    draft.form.inherit.push(path(key));
}
watch(
  () => {
    if (!base.value || !draft.form.inherit?.length) return [];
    return fields.value
      .filter(
        (key) =>
          draft.form.inherit.includes(path(key)) &&
          leaf(draft.form, key) !== leaf(base.value!, key),
      )
      .map(path);
  },
  (removed) => {
    if (removed.length)
      draft.form.inherit = draft.form.inherit.filter(
        (key: string) => !removed.includes(key),
      );
  },
  { flush: "sync" },
);
const changed = computed(() => !!base.value && fields.value.some(own));
const issue = computed(() =>
  base.value ? props.validate?.(draft.form) || "" : "",
);
async function save() {
  const values = data.value;
  if (
    !values?.config ||
    issue.value ||
    waiting.value ||
    !selected.value ||
    !draft.dirty ||
    draft.form.revision !== values.revision
  )
    return;
  const features = new Set<string>(values.config.features);
  if (draft.form[props.feature]) features.add(props.feature);
  else features.delete(props.feature);
  const config = {
    ...values.config,
    ...pick(draft.form, props.fields),
    features: [...features],
  };
  const inherit = fields.value
    .filter((key) => pinned(key) && !own(key))
    .map(path);
  await action(
    async () => {
      await api("platform_policy_save", {
        ...target.value,
        revision: draft.form.revision,
        config,
        ...(inherit.length ? { inherit } : {}),
      });
      draft.discard();
      await sync();
      state.version++;
      emit("saved");
    },
    "已保存" + label.value + props.title,
  );
}
</script>
<template>
  <section class="card feature-settings" tabindex="-1">
    <header>
      <h2 class="row">
        <span class="mini-icon"><SlidersHorizontal /></span>{{ title }}
      </h2>
      <slot name="link" />
      <ResetButton
        v-if="changed && base"
        group
        :disabled="!!state.busy"
        :label="level === 'global' ? '恢复默认' : '恢复继承'"
        :title="title + ' · 恢复' + inherited"
        @reset="fields.forEach(restore)"
      />
    </header>
    <SettingScope
      v-model:level="level"
      v-model:endpoint="endpoint"
      v-model:contact="contact"
      :disabled="draft.dirty || !!state.busy"
      @loading="pending = $event"
    >
      <small class="muted">{{
        draft.dirty
          ? "保存或撤销后可切换范围"
          : level === "global"
            ? "作为各平台的默认设置"
            : level === "adapter"
              ? "应用于此平台的会话"
              : "仅适用于所选会话"
      }}</small>
    </SettingScope>
    <div
      ref="panel"
      class="feature-body"
      :style="waiting && height ? { minHeight: height + 'px' } : undefined"
    >
      <p v-if="!selected" class="callout" role="status">{{ empty }}</p>
      <Feedback
        v-else-if="!data?.config || !base"
        :loading="loading"
        :error="error"
        @retry="reload()"
      />
      <template v-else>
        <slot
          :form="draft.form"
          :base="base"
          :source="data"
          :parent="inherited"
          :own="own"
          :restore="restore"
        />
        <p v-if="issue" class="danger-text" role="alert">{{ issue }}</p>
        <DraftActions
          v-if="draft.dirty || draft.restored"
          :draft="draft"
          :revision="data.revision"
          :label="'保存' + title"
          :invalid="waiting || !!issue"
          @save="save"
          @reset="reset()"
        />
      </template>
    </div>
  </section>
</template>
<style scoped>
.feature-settings,
.feature-body {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  min-width: 0;
}
.feature-settings {
  scroll-margin-top: calc(var(--mast-height, 74px) + 16px);
  container: feature-settings / inline-size;
}
.feature-settings header {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.feature-settings h2 {
  margin-right: auto;
}
.feature-settings header :deep(.link) {
  font-size: 13px;
}
.feature-settings header :deep(.link svg) {
  width: 16px;
  height: 16px;
}
.feature-settings .muted {
  font-size: 12px;
}
@container feature-settings (min-width:830px) {
  .feature-settings header {
    border-bottom: 1px solid var(--line);
    padding-bottom: 12px;
  }
}
.feature-settings :deep(.save-dock-space) {
  display: none;
}
@container feature-settings (max-width:520px) {
  .feature-settings header :deep(.restore-value.group span) {
    display: none;
  }
  .feature-settings header :deep(.restore-value.group) {
    padding-inline: 4px;
  }
  .feature-settings header :deep(.link span) {
    display: none;
  }
  .feature-settings header {
    gap: 4px;
  }
  .feature-settings header h2 {
    gap: 7px;
  }
}
</style>
