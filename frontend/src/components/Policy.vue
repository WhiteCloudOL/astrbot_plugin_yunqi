<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  api,
  state,
  current,
  action,
  sync,
  useLoad,
  useDraft,
  worldTitle,
  focus,
} from "../state";
import Feedback from "./Feedback.vue";
import Sheet from "./Sheet.vue";
import DraftActions from "./DraftActions.vue";
import OutputLinks from "./OutputLinks.vue";
import HelpTip from "./HelpTip.vue";
import PolicyEditor from "./PolicyEditor.vue";
import SearchSelect from "./SearchSelect.vue";
import ResetButton from "./ResetButton.vue";

const level = ref<"global" | "world">(
  state.args.level === "global" ? "global" : "world",
);
const global = computed(() => level.value === "global");
const draft = useDraft();
const editor = ref<InstanceType<typeof PolicyEditor>>();
const {
  data: world,
  error,
  loading,
  reload,
} = useLoad(() => api("world", {}, true));
const source = computed(() =>
  global.value ? world.value?.role_defaults : world.value?.config,
);
const base = computed(() => {
  const inherited = global.value
    ? world.value?.factory_defaults
    : world.value?.role_defaults;
  const selected = source.value?.base_preset || source.value?.preset;
  const preset = world.value?.presets?.find((p: any) => p.key === selected);
  return inherited && preset
    ? {
        ...inherited,
        account_cap: preset.account_cap,
        proactive_delivery: preset.proactive_delivery,
        rules: {
          ...inherited.rules,
          ...preset.rules,
          contacts: { ...inherited.rules.contacts, ...preset.contacts },
        },
      }
    : inherited;
});
const revision = computed(() =>
  global.value ? world.value?.global_revision : world.value?.revision,
);
const savedDelivery = computed(() =>
  global.value
    ? source.value?.proactive_delivery
      ? "on"
      : "off"
    : source.value?.delivery_override == null
      ? "inherit"
      : source.value.delivery_override
        ? "on"
        : "off",
);
const enable = ref(false);
function fresh(discard = false) {
  if (!source.value) return;
  draft.open(
    "policy/" + level.value,
    {
      revision: revision.value,
      rules: source.value.rules,
      cap: source.value.account_cap,
      delivery_mode: savedDelivery.value,
    },
    discard,
  );
  if (state.args.focus) focus(state.args.focus);
}
watch([world, level], () => fresh());
const defaultDelivery = computed(() =>
  global.value ? (base.value?.proactive_delivery ? "on" : "off") : "inherit",
);
const deliveryChanged = computed(
  () => draft.form.delivery_mode !== defaultDelivery.value,
);
function restorePolicy() {
  editor.value?.restore();
  draft.form.delivery_mode = defaultDelivery.value;
}
async function save(confirmed = false) {
  const next =
    draft.form.delivery_mode === "inherit"
      ? !!world.value?.role_defaults?.proactive_delivery
      : draft.form.delivery_mode === "on";
  if (
    !confirmed &&
    next &&
    !(global.value ? source.value.proactive_delivery : world.value?.delivery)
  ) {
    enable.value = true;
    return;
  }
  const updated = {
    ...source.value,
    rules: draft.form.rules,
    account_cap: draft.form.cap,
    ...(global.value ? { proactive_delivery: next } : {}),
  };
  const revision = draft.form.revision;
  await action(async () => {
    if (global.value)
      await api("global_save", { revision, role_defaults: updated });
    else
      await api("world_save", {
        revision,
        config: updated,
        ...(draft.form.delivery_mode === savedDelivery.value
          ? {}
          : draft.form.delivery_mode === "inherit"
            ? { delivery_inherit: true }
            : { delivery: next, confirm: true }),
      });
    enable.value = false;
    draft.discard();
    state.version++;
    await sync();
  }, "已保存主动联系与群聊参与设置");
}
</script>
<template>
  <div class="policy-layout">
    <aside class="card stack small-panel">
      <h2>主动联系与群聊参与</h2>
      <div class="segmented" role="group" aria-label="策略范围">
        <button
          :class="{ active: global }"
          :aria-pressed="global"
          :disabled="!!state.busy"
          @click="level = 'global'"
        >
          全局默认
        </button>
        <button
          :class="{ active: !global }"
          :aria-pressed="!global"
          :disabled="!!state.busy"
          @click="level = 'world'"
        >
          当前角色
        </button>
      </div>
      <template v-if="world">
        <div v-if="global" class="row">
          <strong>所有角色</strong>
          <HelpTip
            label="全局默认"
            text="这里的修改会同步到仍在使用全局设置的角色。已单独修改的选项保持原值。"
          />
        </div>
        <template v-else>
          <h3>{{ worldTitle(current) }}</h3>
          <OutputLinks level="world" channel="direct" />
        </template>
        <hr />
        <div
          id="delivery"
          class="stack tight"
          tabindex="-1"
          v-if="draft.form.rules"
        >
          <div class="row between">
            <b
              >{{ global ? "主动消息默认状态" : "当前角色主动消息"
              }}<HelpTip
                text="控制角色是否可以主动发起私聊、群聊及参与接话。具体会话设置和联系频率继续生效。"
            /></b>
            <ResetButton
              label="主动消息"
              :disabled="!deliveryChanged"
              @reset="draft.form.delivery_mode = defaultDelivery"
            />
          </div>
          <SearchSelect
            v-model="draft.form.delivery_mode"
            label="主动消息状态"
            :options="
              global
                ? { on: '开启', off: '关闭' }
                : { inherit: '继承全局', on: '开启', off: '关闭' }
            "
          />
          <p v-if="state.host.guard" class="warm-text">全局外发已暂停</p>
        </div>
      </template>
    </aside>
    <section class="card stack">
      <Feedback
        v-if="!world || !draft.form.rules || !base"
        :loading="loading"
        :error="error"
        @retry="reload()"
      />
      <template v-else>
        <PolicyEditor
          ref="editor"
          :key="level"
          :form="draft.form"
          :base="base.rules"
          :base-cap="base.account_cap"
          :level="level"
        />
        <DraftActions
          :draft="draft"
          :revision="revision"
          label="保存策略"
          :defaults-changed="!!editor?.custom || deliveryChanged"
          @defaults="restorePolicy"
          @save="save()"
          @reset="fresh(true)"
        />
      </template>
    </section>
  </div>
  <Sheet
    v-if="enable && world"
    center
    title="开启主动消息"
    :sub="global ? '全局默认' : worldTitle(current)"
    @close="enable = false"
  >
    <p>开启后，符合联系策略的会话可能在保存后收到主动消息。</p>
    <template #footer>
      <button class="secondary" @click="enable = false">返回</button>
      <button class="primary" :disabled="!!state.busy" @click="save(true)">
        确认开启
      </button>
    </template>
  </Sheet>
</template>
