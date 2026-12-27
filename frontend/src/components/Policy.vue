<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Clock3,
  MessagesSquare,
  AudioLines,
  Globe,
  Monitor,
  MessageCircle,
  SlidersHorizontal,
  Tags,
} from "@lucide/vue";
import { api, state, action, sync, useDraft, focus, type Row } from "../state";
import { contactDraft, contactRuleChanges, same } from "../contactPolicy";
import { hasPin, resetPins, usePolicyScope } from "../usePolicyScope";
import SettingScope from "./SettingScope.vue";
import Feedback from "./Feedback.vue";
import Sheet from "./Sheet.vue";
import DraftActions from "./DraftActions.vue";
import OutputLinks from "./OutputLinks.vue";
import HelpTip from "./HelpTip.vue";
import PolicyEditor from "./PolicyEditor.vue";
import Toggle from "./Toggle.vue";
import ResetButton from "./ResetButton.vue";
import SourcePill from "../ui/SourcePill.vue";

const {
  level,
  endpoint,
  contact,
  id,
  data: world,
  selected,
  pending,
  empty,
  target,
  global,
  label,
  inherited,
  pins,
  error,
  loading,
  reload,
} = usePolicyScope({ person: true });
const draft = useDraft();
const editor = ref<InstanceType<typeof PolicyEditor>>();
const detail = computed(() => world.value?.detail);
const base = computed(() => world.value?.parent);
const source = computed(() => world.value?.config);
const revision = computed(() => world.value?.revision);
const enable = ref(false);
const caption = computed(
  () => detail.value?.name || target.value.endpoint || "全局",
);
function fresh(discard = false) {
  if (!source.value) return;
  const p = detail.value;
  draft.open(
    "policy/" + id.value,
    {
      revision: revision.value,
      cap: source.value.account_cap,
      inherit: [],
      delivery: source.value.proactive_delivery,
      ...(p
        ? { ...contactDraft(p), permissions: p.permissions }
        : { rules: source.value.rules }),
    },
    discard,
  );
  if (state.args.focus) focus(state.args.focus);
}
watch(world, () => fresh());
const deliveryChanged = computed(
  () =>
    draft.form.delivery !== base.value?.proactive_delivery ||
    hasPin(pins.value, draft.form, "proactive_delivery"),
);
function restorePolicy() {
  editor.value?.restore();
  restoreDelivery();
}
function restoreDelivery() {
  draft.form.delivery = base.value.proactive_delivery;
  resetPins(pins.value, draft.form, "proactive_delivery");
}
async function save(confirmed = false) {
  if (!source.value || !selected.value) return;
  const next = !!draft.form.delivery;
  if (!confirmed && next && !source.value.proactive_delivery) {
    enable.value = true;
    return;
  }
  const config = {
    ...source.value,
    proactive_delivery: next,
    account_cap: draft.form.cap,
  };
  const p = detail.value;
  let session: Row | undefined;
  if (p) {
    const changes = contactRuleChanges(draft.form, p);
    const permissions = draft.form.permissions;
    if (changes || !same(permissions, p.permissions))
      session = {
        contact: p.id,
        revision: p.revision,
        ...changes,
        permissions,
      };
  } else config.rules = draft.form.rules;
  await action(
    async () => {
      await api("platform_policy_save", {
        ...target.value,
        revision: draft.form.revision,
        config,
        inherit: draft.form.inherit,
        session,
        confirm: confirmed,
      });
      enable.value = false;
      draft.discard();
      await sync();
      state.version++;
    },
    "已保存" + label.value + "互动设置",
  );
}
</script>
<template>
  <section class="card policy-console">
    <header class="policy-head">
      <SettingScope
        v-model:level="level"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        :caption="detail?.name"
        :disabled="draft.dirty || !!state.busy"
        @loading="pending = $event"
      />
    </header>
    <div v-if="!selected" class="callout" role="status">{{ empty }}</div>
    <Feedback
      v-else-if="!source || !draft.form.rules"
      :loading="loading"
      :error="error"
      @retry="reload()"
    />
    <template v-else>
      <div class="scope" id="delivery" tabindex="-1">
        <div class="identity">
          <component
            :is="global ? Globe : level === 'adapter' ? Monitor : MessageCircle"
          />
          <div class="copy">
            <h3>
              {{ label }}主动消息<HelpTip
                text="控制主动私聊、群聊分享和群内接话。发送前还会检查联系频率、勿扰时段和会话权限。"
              />
            </h3>
            <p v-if="state.host.guard" class="warm-text">全局外发已暂停。</p>
            <p v-else-if="global">
              作为所有平台的默认值。已单独调整的选项保持不变。
            </p>
            <p v-else-if="level === 'adapter'">
              应用到 {{ caption }} 的所有会话，保留会话单独设置。
            </p>
            <p v-else>仅影响 {{ caption }} · {{ world?.endpoint }}。</p>
          </div>
        </div>
        <div class="row tight delivery-meta">
          <SourcePill :own="deliveryChanged" :parent="inherited" />
          <ResetButton
            v-if="deliveryChanged"
            label="主动消息"
            @reset="restoreDelivery"
          />
          <Toggle
            v-model="draft.form.delivery"
            :disabled="!!state.busy"
            label="主动消息状态"
          />
        </div>
      </div>
      <nav class="policy-shortcuts" aria-label="定位互动设置">
        <UiButton class="link" @click="focus('voice-policy')"
          ><AudioLines />时机与语音</UiButton
        >
        <UiButton class="link" @click="focus('quiet')"
          ><Clock3 />勿扰时段</UiButton
        >
        <UiButton
          v-if="!detail || detail.kind === 'group'"
          class="link"
          @click="focus('air')"
          ><MessagesSquare />群聊参与</UiButton
        >
        <UiButton class="link" @click="focus('initiative-limits')"
          ><SlidersHorizontal />每日上限</UiButton
        >
        <UiButton class="link" @click="focus('frequency')"
          ><Clock3 />频率与间隔</UiButton
        >
        <UiButton class="link" @click="focus('topics')"
          ><Tags />话题偏好</UiButton
        >
      </nav>
      <PolicyEditor
        ref="editor"
        :key="id"
        :form="draft.form"
        :base="detail?.inherited || base.rules"
        :base-cap="base.account_cap"
        :pins="detail ? undefined : pins"
        :level="level"
        :detail="detail"
      />
      <OutputLinks
        class="policy-links"
        :level="level"
        :endpoint="target.endpoint"
        :contact="target.contact"
        :caption="detail?.name"
        :channel="detail?.kind === 'group' ? 'group' : 'direct'"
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
  <Sheet
    v-if="enable && world"
    center
    title="开启主动消息"
    :sub="caption"
    @close="enable = false"
  >
    <p>开启后，符合联系策略的会话可能在保存后收到主动消息。</p>
    <template #footer>
      <UiButton class="secondary" @click="enable = false">返回</UiButton>
      <UiButton class="primary" :disabled="!!state.busy" @click="save(true)"
        >确认开启</UiButton
      >
    </template>
  </Sheet>
</template>
<style scoped>
.policy-console {
  container-type: inline-size;
  min-width: 0;
}
.policy-head {
  gap: 12px;
  margin-bottom: 18px;
}
.scope {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  background: var(--subtle);
  border-radius: 16px;
  padding: 14px 18px;
}
.identity {
  display: flex;
  gap: 12px;
  align-items: center;
  flex: 1;
  min-width: min(254px, 100%);
}
.identity > svg,
.identity :deep(.avatar) {
  flex: none;
  width: 38px;
  height: 38px;
  border-radius: 50%;
  color: var(--brand);
}
.copy {
  min-width: 0;
  overflow-wrap: anywhere;
}
.identity h3 {
  font-size: 15px;
}
.identity p {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.55;
}
.identity b {
  color: var(--accent);
}
.delivery-meta {
  margin-left: auto;
}
.policy-shortcuts {
  display: flex;
  gap: 14px;
  justify-content: flex-start;
  flex-wrap: wrap;
  margin: 12px 0 5px;
  row-gap: 4px;
}
.policy-shortcuts button {
  font-size: 13px;
  min-height: 32px;
}
.policy-shortcuts svg {
  width: 16px;
  height: 16px;
}
.policy-links {
  margin-top: 16px;
}
@container (max-width:520px) {
  .scope {
    padding: 12px;
    gap: 8px;
  }
  .identity {
    gap: 9px;
  }
  .policy-shortcuts {
    justify-content: flex-start;
    gap: 10px;
    flex-wrap: wrap;
  }
  .policy-shortcuts button {
    padding-inline: 3px;
  }
}
</style>
