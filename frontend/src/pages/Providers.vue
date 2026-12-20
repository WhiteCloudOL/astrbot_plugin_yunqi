<script setup lang="ts">
import { ref } from "vue";
import { ChevronRight, Plus, Trash2 } from "@lucide/vue";
import ModuleModels from "../components/ModuleModels.vue";
import ModelRetry from "../components/ModelRetry.vue";
import ModelName from "../components/ModelName.vue";
import ProviderHelp from "../components/ProviderHelp.vue";
import HelpTip from "../components/HelpTip.vue";
import { api, go, useLoad } from "../state";

import { useWorld } from "../world";
import DraftActions from "../components/DraftActions.vue";
import Trial from "../components/Trial.vue";
import VoiceAudition from "../components/VoiceAudition.vue";
import Feedback from "../components/Feedback.vue";
const {
  data: w,
  draft,
  config,
  save,
  reset,
  error: fail,
  reload: again,
} = useWorld();
const { data: models, error, reload } = useLoad(() => api("models", {}, true));
const test = ref(""),
  price = ref(""),
  prices = ref(false);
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
  };
  price.value = "";
}
</script>
<template>
  <Feedback
    v-if="!models || !w || !config"
    :loading="!error && !fail"
    :error="error || fail"
    @retry="
      reload();
      again();
    "
  />
  <section v-else class="card stack limited">
    <div class="toolbar">
      <h2>
        角色模型<HelpTip
          label="角色模型优先级"
          text="角色设置优先于全局模型。多个会话共用角色时，请单独选择后台模型。"
        />
      </h2>
      <button class="link" @click="go('drawing')">
        独立绘图服务<ChevronRight />
      </button>
    </div>
    <ProviderHelp
      :empty="!models.rules.text.ids.length"
      @refresh="reload(true)"
    />
    <div v-if="models.models_blocked" class="callout warn">
      额外模型调用已暂停。<button class="link" @click="go('runtime')">
        运行设置
      </button>
    </div>
    <div class="row between">
      <button class="link" @click="go('defaults')">
        全局模型与自动规划<ChevronRight />
      </button>
      <button class="secondary" @click="prices = !prices">
        {{ prices ? "返回选择模型" : "设置价格" }}
      </button>
    </div>
    <ModelRetry
      v-show="!prices"
      purpose="default"
      v-model="config.model_policy"
      :picks="config.models"
      :catalog="models"
    />
    <ModuleModels
      v-show="!prices"
      v-model:policy="config.model_policy"
      :picks="config.models"
      :catalog="models"
      :dirty="draft.dirty"
      @test="test = $event"
    />
    <template v-if="prices">
      <h3>
        模型价格<HelpTip
          label="价格估算"
          text="使用同一货币填写。缓存价留空时采用输入价。新价格从下一次结算生效。"
        />
      </h3>
      <div class="row">
        <ModelName
          class="grow"
          v-model="price"
          :catalog="models"
          label="价格对应模型"
        />
        <button
          class="secondary"
          :disabled="!price || price in config.prices"
          @click="add"
        >
          <Plus />新增
        </button>
      </div>
      <article v-for="(x, k) in config.prices" :key="k" class="softbox stack">
        <div class="row between">
          <strong>{{ k }}</strong><button
            class="icon danger-text"
            aria-label="移除价格"
            @click="delete config.prices[k]"
          >
            <Trash2 />
          </button>
        </div>
        <div class="fields">
          <label v-for="(name, part) in rates" :key="part" class="field"
            >{{ name
            }}<input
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
    <DraftActions
      :draft="draft"
      :revision="w.revision"
      @save="save"
      @reset="reset()"
    />
  </section>
  <VoiceAudition
    v-if="test === 'tts' && config && models"
    :catalog="models"
    :provider="config.models.tts || models.defaults.tts || ''"
    @close="test = ''"
  />
  <Trial v-else-if="test && test !== 'tts'" :slot="test" @close="test = ''" />
</template>
