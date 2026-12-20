<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ShieldCheck } from "@lucide/vue";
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
const enable = ref(false);
function fresh(discard = false) {
  if (!source.value) return;
  draft.open(
    "policy/" + level.value,
    {
      revision: revision.value,
      rules: source.value.rules,
      cap: source.value.account_cap,
    },
    discard,
  );
  if (state.args.focus) focus(state.args.focus);
}
watch([world, level], () => fresh());
async function save() {
  const updated = {
    ...source.value,
    rules: draft.form.rules,
    account_cap: draft.form.cap,
  };
  const revision = draft.form.revision;
  await action(async () => {
    if (global.value)
      await api("global_save", { revision, role_defaults: updated });
    else await api("world_save", { revision, config: updated });
    draft.discard();
    state.version++;
    await sync();
  }, "联系策略已保存");
}
async function toggleDelivery() {
  const w = world.value!;
  await action(
    async () => {
      await api("world_save", {
        revision: w.revision,
        delivery: !w.delivery,
        confirm: true,
      });
      enable.value = false;
      state.version++;
      await sync();
    },
    w.delivery ? "主动消息已关闭" : "主动消息已开启",
  );
}
</script>
<template>
  <div class="policy-layout">
    <aside class="card stack small-panel">
      <h2>联系策略</h2>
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
          <hr />
          <div id="delivery" class="stack tight" tabindex="-1">
            <div class="row between">
              <strong
                >角色主动消息<HelpTip
                  label="主动消息范围"
                  text="开关对这个角色的全部平台和已授权会话生效。"
              /></strong>
              <span
                :class="[
                  'badge',
                  world.delivery && !state.host.guard ? 'good' : 'brand',
                ]"
              >
                {{ world.delivery && !state.host.guard ? "已开启" : "已关闭" }}
              </span>
            </div>
            <p v-if="state.host.guard" class="warm-text">全局已禁止外发</p>
            <button
              class="secondary full"
              :disabled="
                !!state.busy ||
                draft.dirty ||
                (!world.delivery && state.host.guard)
              "
              @click="enable = true"
            >
              <ShieldCheck />{{
                world.delivery ? "关闭主动消息" : "开启主动消息"
              }}
            </button>
            <small v-if="draft.dirty">请先保存或还原联系策略。</small>
          </div>
        </template>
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
          :defaults-changed="!!editor?.custom"
          @defaults="editor?.restore()"
          @save="save"
          @reset="fresh(true)"
        />
      </template>
    </section>
  </div>
  <Sheet
    v-if="enable && world"
    center
    :title="world.delivery ? '关闭主动消息' : '开启主动消息'"
    :sub="worldTitle(current)"
    @close="enable = false"
  >
    <p v-if="world.delivery">
      停止提交新主动消息，已发出的内容无法撤回。云笺单次跟进需由本人重新申请。
    </p>
    <p v-else>这个角色的已授权消息可能立即发出，模型调用可能产生费用。</p>
    <template #footer>
      <button class="secondary" @click="enable = false">返回</button>
      <button class="primary" :disabled="!!state.busy" @click="toggleDelivery">
        {{ world.delivery ? "确认关闭" : "确认允许外发" }}
      </button>
    </template>
  </Sheet>
</template>
