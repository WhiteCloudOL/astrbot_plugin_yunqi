<script setup lang="ts">
import { computed, ref, watch } from "vue";
import SettingsHeading from "../components/SettingsHeading.vue";
import { ChevronRight, Plus, Trash2, BadgeDollarSign } from "@lucide/vue";
import ModelDefaults from "../components/ModelDefaults.vue";
import ModelName from "../components/ModelName.vue";
import HelpTip from "../components/HelpTip.vue";
import { action, api, go, state, useDraft, useLoad, type Row } from "../state";
import { useModelScope } from "../modelScope";
import SettingScope from "../components/SettingScope.vue";
import DraftActions from "../components/DraftActions.vue";
import Feedback from "../components/Feedback.vue";
const {
  level,
  levels,
  endpoint,
  contact,
  params,
  selected,
  scopeName,
  prompt,
} = useModelScope("adapter");
const draft = useDraft();
const config = computed<Row>(() => draft.form.config);
const {
  data: models,
  error,
  loading,
  reload,
} = useLoad(
  async () =>
    selected.value
      ? {
          ...(await api("model_scope", params.value, true)),
          scopeName: scopeName.value,
        }
      : { select: true },
  () => params.value,
);
const price = ref(""),
  prices = ref(!!state.args.prices || level.value === "global");
function reset(fresh = true) {
  const data = models.value;
  if (!data?.key) return;
  draft.open(
    "model/" + data.key,
    { revision: data.revision, config: data.config },
    fresh,
  );
}
watch(models, () => reset(false));
watch(params, () => {
  price.value = "";
});
function changeLevel(next: string) {
  if (next === "global" && !prices.value) go("defaults");
  else level.value = next;
}
async function save() {
  await action(
    async () => {
      await api("model_scope_save", { ...params.value, ...draft.form });
      draft.discard();
      state.version++;
    },
    "已保存" + scopeName.value + "模型设置",
  );
}
const inherited = computed(() => {
  const values = new Map<string, Row>();
  for (const parent of models.value?.parents || []) {
    for (const [model, value] of Object.entries(parent.prices || {})) {
      if (!values.has(model) && !(model in (config.value?.prices || {})))
        values.set(model, { source: parent.source, value });
    }
  }
  return values;
});
const rates = {
  input: "每百万输入",
  output: "每百万输出",
  cached: "每百万缓存读取",
  unit: "单张图片",
};
function add() {
  if (!price.value || price.value in config.value.prices) return;
  config.value.prices[price.value] = {
    input: null,
    output: null,
    cached: null,
    unit: null,
    ...inherited.value.get(price.value)?.value,
  };
  price.value = "";
}
</script>
<template>
  <div class="stack scoped-models">
    <section class="card scope-bar row between wrap">
      <SettingScope
        :level="level"
        @update:level="changeLevel"
        v-model:endpoint="endpoint"
        v-model:contact="contact"
        kind=""
        :levels="levels"
        :disabled="draft.dirty || !!state.busy"
      />
      <UiButton
        class="secondary price-toggle"
        @click="level === 'global' ? go('defaults') : (prices = !prices)"
      >
        <BadgeDollarSign v-if="!prices" />
        {{ prices ? "返回选择模型" : "模型价格" }}
      </UiButton>
    </section>
    <div v-if="!selected" class="card scope-empty">
      {{ prompt }}，再设置{{ prices ? "模型价格" : "任务模型" }}。
    </div>
    <Feedback
      v-else-if="!models?.key || !config"
      :loading="loading"
      :error="error"
      @retry="reload()"
    />
    <template v-else>
      <ModelDefaults
        v-if="!prices"
        :scope="params"
        :data="models"
        :form="config"
        :dirty="draft.dirty"
        @refresh="reload(true)"
      >
        <template #actions>
          <UiButton class="link" @click="go('drawing')"
            >独立绘图服务<ChevronRight
          /></UiButton>
        </template>
        <div v-if="models.models_blocked" class="callout warn">
          额外模型调用已暂停。<UiButton class="link" @click="go('runtime')"
            >运行设置</UiButton
          >
        </div>
        <small v-if="draft.dirty"
          >请先保存或撤销，再切换设置范围和测试模型。</small
        >
      </ModelDefaults>
      <section class="card stack" v-else id="model-prices" tabindex="-1">
        <template v-if="prices">
          <SettingsHeading
            :title="scopeName + '模型价格'"
            :icon="BadgeDollarSign"
            tone="peach"
          >
            <template #help
              ><HelpTip
                label="价格估算"
                text="使用同一货币填写。缓存价留空时采用输入价。新价格从下一次结算生效。"
            /></template>
          </SettingsHeading>
          <div class="row">
            <ModelName
              class="grow"
              v-model="price"
              :catalog="models"
              label="价格对应模型"
            />
            <UiButton
              class="secondary"
              :disabled="!price || price in config.prices"
              @click="add"
            >
              <Plus />新增
            </UiButton>
          </div>
          <div
            v-for="[name, parent] in inherited"
            :key="name"
            class="softbox row between wrap"
          >
            <div class="stack tight">
              <strong>{{ name }}</strong><small
                >沿用{{ parent.source }}价格</small
              >
            </div>
            <UiButton
              class="secondary"
              @click="
                price = name;
                add();
              "
              >单独调整</UiButton
            >
          </div>
          <article
            v-for="(x, k) in config.prices"
            :key="k"
            class="softbox stack"
          >
            <div class="row between">
              <strong>{{ k }}</strong><UiButton
                class="icon danger-text"
                aria-label="移除价格"
                @click="delete config.prices[k]"
              >
                <Trash2 />
              </UiButton>
            </div>
            <div class="fields">
              <label v-for="(name, part) in rates" :key="part" class="field"
                >{{ name
                }}<UiInput
                  type="number"
                  :value="x[part]"
                  min="0"
                  step="any"
                  @input="
                    x[part] =
                      ($event.target as HTMLInputElement).value === ''
                        ? null
                        : ($event.target as HTMLInputElement).valueAsNumber
                  "
              /></label>
            </div>
          </article>
        </template>
      </section>
      <DraftActions
        :draft="draft"
        :revision="models.revision"
        @save="save"
        @reset="reset()"
      />
    </template>
  </div>
</template>

<style scoped>
.scope-empty {
  min-height: 14rem;
  display: grid;
  place-content: center;
  color: var(--muted);
}
.scoped-models {
  container: models/inline-size;
  min-height: calc(100dvh - var(--mast-height) - 22px);
}
.price-toggle {
  min-width: 9rem;
}
.scope-bar {
  order: -3;
  padding-block: 16px;
}
</style>
