<script setup lang="ts">
import { go, ready } from "../state";
import SettingScope from "./SettingScope.vue";
import { BadgeDollarSign } from "@lucide/vue";
import { usePreferences } from "../preferences";
import ModelDefaults from "./ModelDefaults.vue";
import Feedback from "./Feedback.vue";
import Toggle from "./Toggle.vue";
import ResetButton from "./ResetButton.vue";
import HelpTip from "./HelpTip.vue";
import DraftActions from "./DraftActions.vue";
const { data, loading, error, reload, draft, save, reset } = usePreferences([
  "models",
  "model_policy",
  "auto_plan",
]);
</script>
<template>
  <div class="global-models stack">
    <div class="scope-bar card row between wrap">
      <SettingScope
        level="global"
        :levels="
          ready ? ['global', 'adapter', 'contact'] : ['global', 'adapter']
        "
        @update:level="go('models', { level: $event })"
      />
    </div>
    <Feedback
      v-if="!data || !draft.form.models || error"
      :loading="loading"
      :error="error"
      @retry="reload()"
    />
    <template v-else>
      <ModelDefaults
        :data="data"
        :form="draft.form"
        :dirty="draft.dirty"
        @refresh="reload(true)"
      >
        <template #actions>
          <UiButton
            class="link"
            @click="go('models', { level: 'global', prices: true })"
            ><BadgeDollarSign />模型价格</UiButton
          >
        </template>
      </ModelDefaults>
      <div class="row between plan card" id="auto-plan" tabindex="-1">
        <div class="grow">
          <strong>自动生成日程</strong
          ><HelpTip
            label="自动生成日程说明"
            text="为已接入平台且开启日程规划的角色在其时区每天零点生成当天日程。错过零点时，从剩余可用时段生成。每日规划会调用模型，可能计费。"
          />
          <small class="guide-small"
            >已启用平台的角色按自己的时区生成日程。</small
          >
        </div>
        <div class="row plan-tools">
          <Toggle v-model="draft.form.auto_plan" label="自动生成日程" />
          <ResetButton
            label="自动生成日程"
            :disabled="draft.form.auto_plan"
            @reset="draft.form.auto_plan = true"
          />
        </div>
      </div>
      <DraftActions
        :draft="draft"
        :revision="data.settings.revision"
        @save="save()"
        @reset="reset"
      />
    </template>
  </div>
</template>
<style scoped>
.global-models {
  container: models/inline-size;
}
.scope-bar {
  order: -3;
  padding-block: 16px;
}
.plan {
  order: -1;
  padding-block: 16px;
}
.plan-tools {
  flex-shrink: 0;
}
.plan-tools :deep(.restore-value:disabled) {
  display: none;
}
.guide-small {
  display: block;
  margin-top: 5px;
  line-height: 1.6;
  color: var(--muted);
}
</style>
