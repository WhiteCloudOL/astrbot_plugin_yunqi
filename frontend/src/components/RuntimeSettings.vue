<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Settings2 } from "@lucide/vue";
import ResetButton from "./ResetButton.vue";
import HelpTip from "./HelpTip.vue";
import { usePreferences } from "../preferences";
import Feedback from "./Feedback.vue";
import Toggle from "./Toggle.vue";
import DraftActions from "./DraftActions.vue";
import Sheet from "./Sheet.vue";
import { go } from "../state";
const fields = [
  ["enabled", "运行云栖", "关闭后暂停消息增强、规划与投递，保留管理页。"],
  [
    "outbound_guard",
    "禁止所有外发",
    "阻止所有角色主动投递、外部动态和单次跟进。",
  ],
  [
    "background_guard",
    "暂停额外模型调用",
    "停止云栖发起的模型任务，普通聊天继续。",
  ],
];
const { data, draft, loading, error, reset, reload, save } = usePreferences([
  "enabled",
  "outbound_guard",
  "background_guard",
  "timezone",
]);
const defaults: Record<string, boolean | string> = {
  enabled: true,
  background_guard: false,
  outbound_guard: false,
  timezone: "Asia/Shanghai",
};
const custom = computed(() =>
  Object.keys(defaults).some((k) => draft.form[k] !== defaults[k]),
);
const confirmation = ref(false);
watch(data, () => (confirmation.value = false));
const restore = computed(() =>
  fields.some(
    ([k]) =>
      draft.form[k] !== data.value?.settings[k] &&
      draft.form[k] === (k === "enabled"),
  ),
);
async function commit() {
  if (restore.value && !confirmation.value) {
    confirmation.value = true;
    return;
  }
  if (await save({ confirm: confirmation.value })) confirmation.value = false;
}
</script>
<template>
  <section class="card stack limited">
    <header class="row wrap between">
      <h2 class="row"><Settings2 />运行设置</h2>
      <ResetButton
        v-if="data"
        label="恢复默认设置"
        group
        :disabled="!custom"
        @reset="Object.assign(draft.form, defaults)"
      />
    </header>
    <Feedback
      v-if="!data || error"
      :loading="loading"
      :error="error"
      @retry="reload()"
    />
    <template v-else>
      <div>
        <div
          v-for="[key, title, desc] in fields"
          class="perm"
          :key="key"
          tabindex="-1"
          :id="'runtime-' + key"
        >
          <div class="grow">
            <strong>{{ title }}</strong>
            <HelpTip :label="title + '帮助'" :text="desc" />
          </div>
          <Toggle :label="title" v-model="draft.form[key]" />
          <ResetButton
            :label="title"
            :disabled="draft.form[key] === defaults[key]"
            @reset="draft.form[key] = defaults[key]"
          />
        </div>
      </div>
      <div class="field">
        <div>
          <label for="new-world-zone">新角色默认时区</label
          ><HelpTip
            label="时区格式"
            text="填写 IANA 时区名称。可在角色档案中单独修改已有角色的时区。"
          />
        </div>
        <div class="row">
          <input
            id="new-world-zone"
            v-model.trim="draft.form.timezone"
            maxlength="120"
            placeholder="Asia/Shanghai"
          />
          <ResetButton
            label="新角色默认时区"
            :disabled="draft.form.timezone === defaults.timezone"
            @reset="draft.form.timezone = defaults.timezone"
          />
        </div>
      </div>
      <div class="row between">
        <p>
          自动生成日程 ·
          {{ data.settings.auto_plan ? "已开启" : "已关闭" }}
        </p>
        <button class="link" @click="go('defaults', { focus: 'auto-plan' })">
          前往全局模型
        </button>
      </div>
      <DraftActions
        :draft="draft"
        :revision="data.settings.revision"
        :defaults-changed="
          Object.keys(defaults).some((k) => draft.form[k] !== defaults[k])
        "
        @defaults="Object.assign(draft.form, defaults)"
        @save="commit"
        @reset="reset"
      />
    </template>
    <Sheet
      v-if="confirmation"
      title="恢复运行"
      center
      @close="confirmation = false"
    >
      <p>
        所有符合条件的角色将按现有策略继续工作。恢复后可能产生模型费用，或在已经许可的范围内外发。
      </p>
      <template #footer
        ><button class="secondary" @click="confirmation = false">返回</button
        ><button class="primary" @click="commit">确认恢复</button></template
      >
    </Sheet>
  </section>
</template>
