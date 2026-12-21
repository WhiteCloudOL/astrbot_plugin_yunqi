<script setup lang="ts">
import { computed, watch } from "vue";
import { Brush, Images, Save, Plus, X } from "@lucide/vue";
import {
  action,
  api,
  clone,
  go,
  state,
  useDraft,
  useLoad,
  type Row,
} from "../state";
import Feedback from "./Feedback.vue";
import HelpTip from "./HelpTip.vue";
import Picker from "./Picker.vue";
import Thumb from "./Thumb.vue";
import ResetButton from "./ResetButton.vue";
import SaveDock from "./SaveDock.vue";
import SearchSelect from "./SearchSelect.vue";
import PublisherAccountSelect from "./PublisherAccountSelect.vue";
import { publisherOption } from "../publication";
import Toggle from "./Toggle.vue";

const props = defineProps<{ mode: "draw" | "space" }>();
const space = computed(() => props.mode === "space");
const { data, loading, error, reload } = useLoad(async () => {
  const [world, service] = await Promise.all([
    api("world", {}, true),
    space.value ? api("models", {}, true) : Promise.resolve({}),
  ]);
  return { world, service };
});
const draft = useDraft();
const dailyField = space.value ? "space_daily" : "draw_daily";
const defaults: Row = space.value
  ? {
      auto_space: false,
      requested_space: false,
      space_daily: 1,
      space_account: "",
      space_visibility: "friends",
      space_image: true,
    }
  : { auto_draw: false, requested_draw: false, draw_daily: 3 };
const options = computed(() => [
  { value: "", title: "请选择发布账号" },
  ...(data.value?.service.publisher?.accounts || [])
    .filter((item: Row) => item.target === "qzone")
    .map(publisherOption),
]);
const presetDefaults = {
  self_reference: "",
  self_prompt: "",
  scene_presets: [],
};
function open(fresh = false) {
  if (!data.value) return;
  const w = data.value.world;
  const fields = Object.fromEntries(
    Object.keys(defaults).map((key) => [key, w.config.creative[key]]),
  );
  const drawingPresets = Object.fromEntries(
    Object.keys(presetDefaults).map((key) => [key, w.config[key]]),
  );
  draft.open(
    "creative-" + props.mode,
    {
      revision: w.revision,
      values: fields,
      ...(space.value
        ? { enabled: w.config.features.includes("public_wall") }
        : { presets: drawingPresets }),
    },
    fresh,
  );
  if (!space.value && !draft.form.presets)
    draft.form.presets = clone(drawingPresets);
}
watch(data, () => open(), { immediate: true });
const v = computed<Row>(() => draft.form.values);
const presets = computed<Row>(() => draft.form.presets);
const invalidPresets = computed(() => {
  if (space.value) return false;
  const list: Row[] = presets.value?.scene_presets || [];
  return (
    list.some(
      (p) =>
        !p.name.trim() ||
        !(p.prompt.trim() || p.references.length) ||
        p.references.includes("") ||
        new Set(p.references).size !== p.references.length,
    ) ||
    new Set(list.map((p) => p.name.trim().normalize("NFKC").toLowerCase()))
      .size !== list.length
  );
});
const chooseRoleWork = (r: Row) =>
  r.reference && !r.contact && r.visibility !== "removed";
const resettable = computed(
  () =>
    !!v.value &&
    (Object.keys(defaults).some((key) => v.value[key] !== defaults[key]) ||
      (space.value && draft.form.enabled) ||
      (!space.value &&
        JSON.stringify(presets.value) !== JSON.stringify(presetDefaults))),
);
const invalid = computed(
  () =>
    !v.value ||
    (!space.value && !presets.value) ||
    invalidPresets.value ||
    !Number.isInteger(v.value[dailyField]) ||
    v.value[dailyField] < 1 ||
    v.value[dailyField] > 10,
);
const accountSelected = computed(
  () =>
    !!v.value?.space_account &&
    options.value.some((x) => x.value === v.value.space_account),
);
const accountPending = computed(
  () =>
    space.value &&
    draft.form.enabled &&
    (v.value?.auto_space || v.value?.requested_space) &&
    !accountSelected.value,
);
function pickSoleAccount(enabled: boolean) {
  if (
    enabled &&
    space.value &&
    !v.value.space_account &&
    options.value.length === 2
  )
    v.value.space_account = options.value[1].value;
}
function reset() {
  Object.assign(v.value, defaults);
  if (space.value) draft.form.enabled = false;
  else draft.form.presets = clone(presetDefaults);
}
function save() {
  if (invalid.value || !data.value) return Promise.resolve(false);
  return action(async () => {
    if (!data.value) return;
    const config = clone(data.value.world.config);
    Object.assign(config.creative, v.value);
    if (space.value) {
      config.features = config.features.filter(
        (key: string) => key !== "public_wall",
      );
      if (draft.form.enabled) config.features.push("public_wall");
    } else Object.assign(config, presets.value);
    await api("world_save", { revision: draft.form.revision, config });
    draft.discard();
    state.version++;
  }, "已保存创作设置");
}
defineExpose({
  dirty: computed(() => draft.dirty),
  invalid,
  resettable,
  reset,
  revert: () => open(true),
  save,
});
</script>
<template>
  <Feedback
    v-if="!data || !v"
    :loading="loading"
    :error="error"
    @retry="reload"
  />
  <div v-else :class="space ? 'duo' : 'stack'">
    <section class="card stack">
      <h2 class="row">
        <component :is="space ? Images : Brush" />{{
          space ? "空间发布" : "绘图能力"
        }}
      </h2>
      <div v-if="space" class="creative-row">
        <b
          >启用空间发布
          <HelpTip text="此角色可以发布空间动态，独立于主动消息开关。"
        /></b>
        <Toggle
          v-model="draft.form.enabled"
          label="启用空间发布"
          @update:model-value="pickSoleAccount"
        />
      </div>
      <div class="creative-row">
        <b
          >{{ space ? "自主发表空间" : "自主发起绘图" }}
          <HelpTip
            :text="
              space
                ? '角色完成适合分享的公开活动后，可生成文案并发布。可在角色日程生成倾向中调整日程的公开范围。'
                : '角色完成适合创作的活动后可自主绘图。开启主动消息且接收对象允许时，可附消息分享作品。'
            "
        /></b>
        <div class="row">
          <Toggle
            v-model="v[space ? 'auto_space' : 'auto_draw']"
            @update:model-value="pickSoleAccount"
            :label="space ? '自主发表空间' : '自主发起绘图'"
          />
          <ResetButton
            v-if="v[space ? 'auto_space' : 'auto_draw']"
            label="自主创作"
            @reset="v[space ? 'auto_space' : 'auto_draw'] = false"
          />
        </div>
      </div>
      <div class="creative-row">
        <b
          >{{ space ? "按要求发表空间" : "按要求绘图" }}
          <HelpTip
            :text="
              space
                ? '默认允许主要用户在聊天中使用空间发布工具，可在用户与群聊中调整权限。'
                : '允许角色在聊天中调用绘图工具，完成后发送到原会话，遵循全局及会话额度。'
            "
        /></b>
        <div class="row">
          <Toggle
            v-model="v[space ? 'requested_space' : 'requested_draw']"
            @update:model-value="pickSoleAccount"
            :label="space ? '按要求发表空间' : '按要求绘图'"
          />
          <ResetButton
            v-if="v[space ? 'requested_space' : 'requested_draw']"
            label="按要求创作"
            @reset="v[space ? 'requested_space' : 'requested_draw'] = false"
          />
        </div>
      </div>
      <label class="field">
        <span
          >当前角色每日自主{{ space ? "发布" : "绘图" }}上限
          <HelpTip :text="space ? '按角色当地日期计算。' : '只限制当前角色自行创作的次数；同时受右侧所有角色额度约束。'"
        /></span>
        <div class="row">
          <input
            v-model.number="v[dailyField]"
            type="number"
            min="1"
            max="10"
          />
          <span>次</span>
          <ResetButton
            v-if="v[dailyField] !== defaults[dailyField]"
            label="每日上限"
            @reset="v[dailyField] = defaults[dailyField]"
          />
        </div>
      </label>
      <template v-if="space">
        <label class="field"
          ><span>发布账号</span>
          <PublisherAccountSelect
            v-model="v.space_account"
            label="QQ 空间发布账号"
            :options="options"
          />
        </label>
        <p v-if="accountPending" class="muted">
          选择可用发布账号后，空间发布能力才会生效。
        </p>
        <label class="field"
          ><span>可见范围</span>
          <SearchSelect
            v-model="v.space_visibility"
            label="可见范围"
            :options="{ private: '仅自己', friends: '好友', public: '公开' }"
          />
        </label>
        <div class="creative-row">
          <b
            >优先使用配图
            <HelpTip
              text="自主发表空间时结合人设、当前场景和绘图预设创作配图。"
          /></b>
          <Toggle v-model="v.space_image" label="优先使用配图" />
        </div>
      </template>
      <template v-if="!space && presets">
        <h3>绘图提示词预设</h3>
        <label class="field">
          自我形象提示词
          <textarea
            v-model.trim="presets.self_prompt"
            maxlength="3000"
            rows="4"
            placeholder="角色稳定的外貌、服饰或画风"
          />
        </label>
        <div class="field">
          <span
            >自我参考图
            <HelpTip
              text="画到当前角色时自动使用所选参考图，包括空间配图。手动选择的参考图优先。"
          /></span>
          <Picker
            v-model="presets.self_reference"
            op="works"
            nullable
            :filter="chooseRoleWork"
            placeholder="不使用自我参考图"
          >
            <template #option="{ item }">
              <Thumb
                :id="item.id"
                :revision="item.revision"
                :alt="item.title"
                class="preset-thumb"
              />
              <span class="grow">{{ item.title }}</span>
            </template>
          </Picker>
        </div>
        <div class="row between">
          <h3>
            场景预设
            <HelpTip
              text="可只填写提示词、只选参考图或同时设置。手动绘图可选用预设，聊天请求和角色活动明确提及唯一匹配的预设名称时也可使用。"
            />
          </h3>
          <button
            type="button"
            class="link"
            :disabled="presets.scene_presets.length >= 20"
            @click="
              presets.scene_presets.push({
                name: '',
                prompt: '',
                references: [],
              })
            "
          >
            <Plus />添加场景
          </button>
        </div>
        <div
          v-for="(preset, i) in presets.scene_presets"
          :key="i"
          class="softbox stack tight"
        >
          <div class="row">
            <label class="field grow"
              >场景名称<input
                v-model.trim="preset.name"
                maxlength="120"
                placeholder="如 午后咖啡馆"
            /></label>
            <button
              type="button"
              class="icon"
              aria-label="移除场景预设"
              @click="presets.scene_presets.splice(i, 1)"
            >
              <X />
            </button>
          </div>
          <label class="field"
            >提示词<textarea
              v-model.trim="preset.prompt"
              maxlength="3000"
              rows="3"
              placeholder="场景布置、色调、光线和氛围"
            />
          </label>
          <div class="row between">
            <span>参考图 · {{ preset.references.length }}</span>
            <button
              type="button"
              class="link"
              :disabled="preset.references.length >= 4"
              @click="preset.references.push('')"
            >
              <Plus />添加参考图
            </button>
          </div>
          <div v-for="(_, index) in preset.references" :key="index" class="row">
            <Picker
              class="grow"
              v-model="preset.references[index]"
              op="works"
              :filter="
                (r) =>
                  chooseRoleWork(r) &&
                  (r.id === preset.references[index] ||
                    !preset.references.includes(r.id))
              "
              placeholder="选择参考图"
            >
              <template #option="{ item }">
                <Thumb
                  :id="item.id"
                  :revision="item.revision"
                  :alt="item.title"
                  class="preset-thumb"
                />
                <span class="grow">{{ item.title }}</span>
              </template>
            </Picker>
            <button
              type="button"
              class="icon"
              aria-label="移除参考图"
              @click="preset.references.splice(index, 1)"
            >
              <X />
            </button>
          </div>
        </div>
        <p v-if="invalidPresets" class="danger-text" role="alert">
          请为每个场景设置唯一名称和提示词或完整的参考图。
        </p>
      </template>
      <SaveDock v-if="space">
        <ResetButton v-if="resettable" label="创作设置" @reset="reset" />
        <button class="secondary" v-if="draft.dirty" @click="open(true)">
          还原
        </button>
        <button
          class="primary"
          :disabled="
            !draft.dirty ||
            invalid ||
            !!state.busy ||
            !Number.isInteger(v[dailyField]) ||
            v[dailyField] < 1 ||
            v[dailyField] > 10
          "
          @click="save"
        >
          <Save />{{ space ? "保存设置" : "保存绘图能力" }}
        </button>
      </SaveDock>
    </section>
    <aside v-if="space" class="card stack pin">
      <h2>发布与作品</h2>
      <div class="row between">
        <span>账号</span
        ><span :class="['badge', accountSelected ? 'good' : 'warm']">{{
          accountSelected ? "可用" : "待配置"
        }}</span>
      </div>
      <button class="secondary" @click="go('people')">用户与群聊权限</button>
      <button class="primary" @click="go('works', { tab: 'moments' })">
        查看空间动态
      </button>
    </aside>
  </div>
</template>
<style scoped>
.creative-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 0;
  border-bottom: 1px solid var(--line);
}
.creative-row b {
  font-weight: 600;
}
.preset-thumb {
  width: 42px;
  height: 42px;
  border-radius: 6px;
  flex: none;
}
</style>
