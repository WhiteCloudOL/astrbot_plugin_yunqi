<script setup lang="ts">
import { computed, ref, watch } from "vue";
import DialogRow from "./DialogRow.vue";
import {
  ArrowRight,
  ArrowLeft,
  Moon,
  Sun,
  Settings2,
  CheckCheck,
} from "@lucide/vue";
import {
  action,
  api,
  clone,
  current,
  dark,
  go,
  ready,
  state,
  sync,
  worldTitle,
  type Row,
} from "../state";
import { usePreferences } from "../preferences";
import Toggle from "./Toggle.vue";
import Feedback from "./Feedback.vue";
import ProviderPicker from "./ProviderPicker.vue";
import ModuleModels from "./ModuleModels.vue";
import ModelRetry from "./ModelRetry.vue";
import ResetButton from "./ResetButton.vue";
import ProviderHelp from "./ProviderHelp.vue";
import HelpTip from "./HelpTip.vue";
import DraftActions from "./DraftActions.vue";
import RolePresets from "./RolePresets.vue";
import { applyPreset } from "../presets";
const props = defineProps<{ first?: boolean }>();
const { data, loading, error, reload, draft, save, reset } = usePreferences(
  ["models", "model_policy", "auto_plan"],
  props.first,
);
const steps = ["模型与服务", "互动方式", "生活与记忆", "确认启用"];
const step = ref(0);
const roleDraft = ref<Row>();
const memory = ref(true);
const globalRevision = ref(0);
watch(data, (value) => {
  if (!props.first || !value || roleDraft.value) return;
  roleDraft.value = clone(value.role_defaults);
  if (value.settings.guide === "new" && roleDraft.value?.preset === "custom") {
    const recommended = value.presets.find((p: Row) => p.key === "balanced");
    if (recommended)
      roleDraft.value = applyPreset(
        roleDraft.value!,
        recommended,
        "balanced",
        value,
      );
  }
  globalRevision.value = value.global_revision;
  memory.value = value.settings.yunjian_enabled;
});
const selectedPreset = computed(() =>
  data.value?.presets.find((p: Row) => p.key === roleDraft.value?.preset),
);
const count = computed(() => {
  const { models = {}, model_policy = {} } = draft.form;
  return (data.value?.slots || []).filter(
    (k: string) =>
      k !== "text" &&
      (models[k] ||
        model_policy[k]?.attempts != null ||
        model_policy[k]?.fallback != null),
  ).length;
});
function setText(value: string) {
  if (value) draft.form.models.text = value;
  else delete draft.form.models.text;
}
function submit() {
  if (!props.first) return save();
  return action(async () => {
    const latest = await api("setup", {}, true);
    if (
      latest.settings.revision !== draft.form.revision ||
      latest.global_revision !== globalRevision.value
    )
      throw new Error("设置已更新，请载入最新设置后继续。");
    const updated = await api("preferences_save", {
      ...draft.form,
      yunjian_enabled: memory.value,
    });
    draft.form.revision = updated.revision;
    state.host.preferences = updated;
    globalRevision.value++;
    if (
      roleDraft.value &&
      JSON.stringify(roleDraft.value) !== JSON.stringify(latest.role_defaults)
    ) {
      const global = await api("global_save", {
        revision: globalRevision.value,
        role_defaults: roleDraft.value,
      });
      globalRevision.value = global.revision;
    }
    const finished = await api("preferences_save", {
      revision: updated.revision,
      guide: "saved",
    });
    draft.discard();
    state.host.preferences = finished;
    state.host.guide = finished.guide;
    go("today");
    await sync();
    state.version++;
  }, "设置向导已完成");
}
async function resetGuide() {
  roleDraft.value = undefined;
  await reload(true);
  reset();
}
</script>
<template>
  <div :class="first ? 'first-run' : 'limited'">
    <header v-if="first" class="row between">
      <div class="brandmark">
        <img src="../yunqi.webp" alt="" />云栖 <span>Yunqi</span>
      </div>
      <div class="row">
        <button
          class="icon"
          aria-label="切换主题"
          @click="state.theme = dark ? 'light' : 'dark'"
        >
          <Sun v-if="dark" /><Moon v-else />
        </button>
        <button
          class="defer"
          @click="state.host.guide === 'new' ? save({}, true) : go('settings')"
          :disabled="!!state.busy"
        >
          稍后配置
        </button>
      </div>
    </header>
    <div :class="['card', first ? 'setup-grid' : 'stack']">
      <aside v-if="first" class="poster">
        <strong>让角色拥有<br />连贯的日常</strong>
        <img src="../cup.svg" alt="" />
        <div class="recognition">
          <template v-if="ready">
            <strong class="row confirmed"
              ><CheckCheck />{{ worldTitle(current) }}</strong
            >
            <small
              >已载入
              {{ state.worlds.filter((w) => w.state === "active").length }}
              个人设 · {{ current?.sessions || 0 }} 个会话</small
            >
          </template>
          <template v-else>
            <strong class="row"><Settings2 />全局设置</strong>
            <small>新角色默认使用这些模型</small>
          </template>
        </div>
      </aside>
      <component
        :is="first ? 'main' : 'section'"
        :class="['stack', { guide: first }]"
        :id="first ? 'main' : undefined"
        tabindex="-1"
      >
        <div v-if="first">
          <span class="eyebrow"
            >配置向导 · {{ step + 1 }} / {{ steps.length }}</span
          >
          <h1>{{ steps[step] }}</h1>
          <nav class="guide-steps" aria-label="配置进度">
            <button
              v-for="(title, i) in steps"
              :key="title"
              :disabled="i > step || !!state.busy"
              :class="{ selected: i === step, done: i < step }"
              @click="step = i"
            >
              <span>{{ i < step ? "✓" : i + 1 }}</span>{{ title }}
            </button>
          </nav>
        </div>
        <div v-else>
          <h2>
            全局模型<HelpTip
              label="全局模型优先级"
              text="角色指定的模型优先。普通聊天沿用 AstrBot 的会话模型。"
            />
          </h2>
        </div>
        <Feedback
          v-if="!data || !draft.form.models || error"
          :loading="loading"
          :error="error"
          @retry="reload()"
        />
        <template v-else>
          <template v-if="!first || step === 0">
            <p v-if="first" class="fine">
              选择日程、主动消息及其他后台任务使用的模型。推荐指定响应快的文字模型，并设置备选模型以处理服务异常。
            </p>
            <ProviderHelp
              v-if="!data.rules.text.ids.length"
              empty
              @refresh="reload(true)"
            />
            <ModelRetry
              v-if="!first"
              global
              purpose="default"
              :catalog="data"
              :picks="draft.form.models"
              v-model="draft.form.model_policy"
            />
            <div class="field" id="model-text" tabindex="-1">
              <div class="row between">
                <strong>默认文字模型</strong>
                <ModelRetry
                  global
                  purpose="text"
                  :catalog="data"
                  :picks="draft.form.models"
                  v-model="draft.form.model_policy"
                />
              </div>
              <div class="row">
                <ProviderPicker
                  class="grow"
                  purpose="text"
                  global
                  featured
                  :picks="draft.form.models"
                  :catalog="data"
                  @choose="setText"
                />
                <ResetButton
                  label="默认文字模型"
                  :disabled="!draft.form.models.text"
                  @reset="setText('')"
                />
              </div>
            </div>
            <DialogRow
              v-if="first"
              title="分模块设置与重试"
              :summary="count ? count + ' 项已指定' : '后台、图片、语音等'"
              :record="draft.form"
              wide
            >
              <ModelRetry
                global
                purpose="default"
                :catalog="data"
                :picks="draft.form.models"
                v-model="draft.form.model_policy"
              />
              <ModuleModels
                v-model:policy="draft.form.model_policy"
                :picks="draft.form.models"
                :catalog="data"
                global
                :dirty="draft.dirty"
              />
            </DialogRow>
            <template v-else>
              <div class="row between">
                <strong>分模块设置</strong>
                <small>{{
                  count ? count + " 项单独设置" : "跟随默认模型"
                }}</small>
              </div>
              <ModuleModels
                v-model:policy="draft.form.model_policy"
                :picks="draft.form.models"
                :catalog="data"
                global
                :dirty="draft.dirty"
              />
            </template>
          </template>
          <template v-if="first && step === 1 && roleDraft">
            <p class="fine">
              选择全局默认互动方式。预设会一并调整联系间隔、主动意愿、群聊接话和后台能力，也可随时单独调整角色。
            </p>
            <RolePresets
              :config="roleDraft"
              :source="data.role_defaults"
              :defaults="data.factory_defaults"
              :data="data"
              global
              :auto-plan="draft.form.auto_plan"
              @apply="
                roleDraft = $event;
                if ($event.preset !== 'custom') draft.form.auto_plan = true;
              "
            />
            <div class="softbox stack tight guide-note">
              <strong>联系与接话</strong
              ><small
                >主要用户默认继承 AstrBot
                管理员，普通用户可在私聊允许日常或兴趣联系。预设中的群聊能力可按群单独调整。长时间无回应时逐步降低主动意愿。</small
              >
            </div>
          </template>
          <template v-if="!first || step === 2">
            <p v-if="first" class="fine">
              让角色拥有连贯的日常，并在授权的范围内使用记忆与学习能力。
            </p>
            <div class="row between plan" id="auto-plan" tabindex="-1">
              <div class="grow">
                <strong>自动生成日程</strong
                ><HelpTip
                  label="自动生成日程说明"
                  text="为已开启日程规划的角色在其时区每天零点生成当天日程。错过零点时，从剩余可用时段生成。每日规划会调用模型，可能计费。"
                />
              </div>
              <div class="row plan-tools">
                <Toggle
                  v-model="draft.form.auto_plan"
                  label="自动生成日程"
                  @update:model-value="
                    if (first && roleDraft && !$event)
                      roleDraft.preset = 'custom';
                  "
                />
                <ResetButton
                  label="自动生成日程"
                  :disabled="draft.form.auto_plan"
                  @reset="draft.form.auto_plan = true"
                />
              </div>
            </div>
            <template v-if="first">
              <div class="row between plan">
                <div class="grow">
                  <strong>云笺记忆联动</strong
                  ><small class="guide-small">{{
                    state.memory === "connected"
                      ? "已连接，可以使用记忆。"
                      : "推荐安装云笺记忆，未安装时自动跳过。"
                  }}</small>
                </div>
                <Toggle v-model="memory" label="云笺记忆联动" />
              </div>
              <div class="row between plan">
                <div class="grow">
                  <strong>表达与黑话学习</strong
                  ><small class="guide-small"
                    >默认学习并提交人工审核。在设置中可以选择模型审核。</small
                  >
                </div>
                <span
                  class="badge"
                  :class="
                    roleDraft?.features.includes('learning') ? 'good' : 'brand'
                  "
                  >{{
                    roleDraft?.features.includes("learning")
                      ? "已启用"
                      : "已关闭"
                  }}</span
                >
              </div>
            </template>
          </template>
          <template v-if="first && step === 3">
            <div class="softbox stack tight guide-note">
              <div class="row between">
                <strong>默认互动预设</strong
                ><span class="badge brand">{{
                  selectedPreset?.title || "自定义"
                }}</span>
              </div>
              <div class="row between">
                <strong>自动生成日程</strong
                ><span>{{ draft.form.auto_plan ? "已开启" : "已关闭" }}</span>
              </div>
              <div class="row between">
                <strong>云笺联动</strong
                ><span>{{ memory ? "已开启" : "已关闭" }}</span>
              </div>
            </div>
            <div class="row between plan">
              <div class="grow">
                <strong>全局主动消息</strong>
                <small class="guide-small"
                  >继承全局互动预设的角色按许可范围参与联系和接话。</small
                >
              </div>
              <span
                class="badge"
                :class="roleDraft?.proactive_delivery ? 'good' : 'brand'"
                >{{ roleDraft?.proactive_delivery ? "开启" : "关闭" }}</span
              >
            </div>
            <div v-if="!ready" class="softbox stack tight guide-note">
              <strong>接入角色</strong
              ><small
                >完成后，在 AstrBot
                选择人设并从目标平台正常聊天。新接入角色继承全局互动设置。</small
              >
            </div>
            <div class="stack tight guide-note">
              <strong>完成后可以继续设置</strong
              ><small
                >在「角色」从人设生成档案和世界书；在「用户与群聊」设置备注、关系与兴趣；在「设置」调整天气、语音、绘图和每个角色的能力。</small
              >
            </div>
          </template>
          <div
            v-if="first && draft.form.revision !== data.settings.revision"
            class="callout warn"
          >
            设置已变更，已为你保留草稿。<button
              class="link"
              @click="resetGuide"
            >
              载入最新设置
            </button>
          </div>
          <div class="finish">
            <ProviderHelp
              v-if="(!first || step === 0) && data.rules.text.ids.length"
              :empty="false"
              @refresh="reload(true)"
            />
            <button
              v-if="first && step > 0"
              class="secondary guide-back"
              @click="step--"
              :disabled="!!state.busy"
            >
              <ArrowLeft />上一步
            </button>
            <button
              v-if="first && step < steps.length - 1"
              class="primary"
              @click="step++"
              :disabled="!!state.busy || !roleDraft"
            >
              下一步<ArrowRight />
            </button>
            <button
              v-if="first && step === steps.length - 1"
              class="primary"
              @click="submit"
              :disabled="
                !!state.busy || draft.form.revision !== data.settings.revision
              "
            >
              完成设置<ArrowRight />
            </button>
          </div>
          <DraftActions
            v-if="!first"
            :draft="draft"
            :revision="data.settings.revision"
            @save="submit"
            @reset="reset"
          />
        </template>
      </component>
    </div>
  </div>
</template>
<style scoped>
.first-run {
  min-height: 100dvh;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: clamp(18px, 2.7vw, 40px) 4vw;
  gap: clamp(18px, 3.4vh, 44px);
}
.first-run > header {
  width: 100%;
  max-width: 1450px;
}
.brandmark {
  margin: 0;
  padding: 0;
}
.defer {
  color: var(--muted);
  font-weight: 500;
  min-height: 44px;
}
.setup-grid {
  width: min(100%, 1120px);
  display: grid;
  grid-template-columns: minmax(235px, 37%) 1fr;
  padding: clamp(12px, 1.2vw, 18px);
  border-radius: 26px;
  box-shadow: 0 4px 0 color-mix(in srgb, var(--line) 70%, transparent);
  margin: auto;
}
.poster {
  display: flex;
  flex-direction: column;
  justify-content: space-around;
  background: var(--hero);
  border-radius: 20px;
  padding: clamp(24px, 2.8vw, 42px) clamp(17px, 2vw, 32px);
  gap: 18px;
  align-self: stretch;
  max-height: 710px;
  position: sticky;
  top: 15px;
}
.poster > strong {
  font-size: clamp(23px, 2.26vw, 35px);
  line-height: 1.54;
  margin-left: 6px;
  letter-spacing: 0.06em;
}
.poster img {
  width: 100%;
  max-width: 360px;
  align-self: center;
  aspect-ratio: 330/222;
  object-fit: contain;
}
.recognition {
  display: grid;
  gap: 7px;
  background: var(--surface);
  padding: clamp(14px, 1.5vw, 23px);
  border-radius: 16px;
  overflow-wrap: anywhere;
}
.recognition strong {
  gap: 8px;
}
.recognition svg,
.eyebrow {
  color: var(--accent);
}
.confirmed,
.confirmed svg {
  color: var(--ok);
}
.guide {
  padding: clamp(20px, 3.4vw, 52px) clamp(24px, 4.3vw, 72px);
  gap: clamp(16px, 2.45vh, 28px);
  font-size: 1.03rem;
  justify-content: center;
}
.guide:focus,
.guide .field:focus,
.plan:focus {
  outline: none;
}
.eyebrow {
  font-weight: 650;
  font-size: 0.95rem;
}
.guide h1 {
  font-size: clamp(27px, 2.55vw, 38px);
  letter-spacing: 0.01em;
  margin: 12px 0 7px;
}
.guide p {
  line-height: 1.7;
  margin: 4px 0 0;
}
.guide .field {
  gap: 12px;
}
.guide .fine {
  font-size: 0.92rem;
}
.guide-steps {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 7px;
  margin-top: 17px;
}
.guide-steps button {
  display: grid;
  justify-items: start;
  gap: 6px;
  background: var(--subtle);
  padding: 9px 7px;
  border-radius: 10px;
  color: var(--muted);
  font-size: 0.79rem;
  text-align: left;
  white-space: normal;
}
.guide-steps button span {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--surface);
  font-weight: 650;
}
.guide-steps button.selected {
  background: var(--selected);
  color: var(--accent);
}
.guide-steps button.selected span {
  background: var(--accent);
  color: white;
}
.guide-steps button.done {
  color: var(--ok);
}
.guide-note small,
.guide-small {
  color: var(--muted);
  line-height: 1.6;
}
.guide-small {
  display: block;
  margin-top: 5px;
}
.guide :deep(.presets) {
  padding: 14px;
  box-shadow: none;
}
.guide .finish > .guide-back {
  margin-left: 0;
}
.plan {
  border-top: 1px solid var(--line);
  padding-top: 17px;
  gap: 22px;
}
.plan-tools {
  flex-shrink: 0;
}
.finish {
  display: flex;
  gap: 12px;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
}
.finish:empty {
  display: none;
}
.finish > button {
  min-height: 52px;
  padding-inline: 23px;
  margin-left: auto;
  font-size: 1.04rem;
  border-radius: 14px;
}
.guide .link {
  white-space: nowrap;
}

@media (max-width: 850px) {
  .guide {
    padding: 18px 24px;
  }
  .finish > button {
    width: 100%;
  }
}
@media (max-width: 720px) {
  .first-run {
    padding: 12px 15px 20px;
    gap: 13px;
    justify-content: flex-start;
  }
  .brandmark {
    font-size: 19px;
    gap: 9px;
  }
  .brandmark img {
    width: 31px;
    height: 31px;
  }
  .brandmark span {
    font-size: 14px;
  }
  .setup-grid {
    grid-template-columns: 1fr;
    padding: 9px;
    border-radius: 22px;
    margin: 0;
    width: min(100%, 520px);
  }
  .poster {
    position: static;
    min-height: 108px;
    padding: 12px 14px;
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 4px;
    border-radius: 16px;
  }
  .poster > strong {
    display: none;
  }
  .poster img {
    width: 35%;
    max-width: 152px;
    order: 2;
  }
  .recognition {
    background: transparent;
    padding: 0;
    gap: 4px;
  }
  .recognition strong {
    font-size: 0.95rem;
  }
  .recognition small {
    color: var(--art);
  }
  .guide {
    padding: 20px 11px 11px;
    gap: 16px;
    font-size: 1rem;
  }
  .guide .fine {
    font-size: 0.87rem;
  }
  .guide h1 {
    margin: 5px 0;
  }
  .eyebrow {
    font-size: 0.83rem;
  }
  .guide .field {
    gap: 7px;
  }
  .guide p {
    font-size: 0.93rem;
  }
  .finish {
    display: grid;
    grid-template-columns: 1fr;
    gap: 11px;
  }
  .finish > button {
    margin: 0;
  }
}
</style>
