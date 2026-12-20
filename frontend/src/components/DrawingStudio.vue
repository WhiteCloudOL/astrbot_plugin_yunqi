<script setup lang="ts">
import HelpTip from "./HelpTip.vue";
import SearchSelect from "./SearchSelect.vue";
import AudiencePicker from "./AudiencePicker.vue";
import { ref, computed, watch } from "vue";
import { Plus, X, Brush, ChevronRight } from "@lucide/vue";
import { state, useLoad, useDraft, api, action, go, type Row } from "../state";
import Sheet from "./Sheet.vue";
import Picker from "./Picker.vue";
import Feedback from "./Feedback.vue";
import Toggle from "./Toggle.vue";
const props = defineProps<{ seed: Row }>();
const emit = defineEmits<{ close: []; tasks: [] }>();
const { data, error, loading, reload } = useLoad(() =>
  api("drawing", {}, true),
);
const d = useDraft(),
  f = computed(() => d.form);
const preview = ref<Row>();
function reset(fresh = true) {
  d.open(
    "studio/" + (props.seed.id || "new"),
    {
      title: props.seed.title || "",
      scene: "",
      framing: "",
      mode: "自由创作",
      exclusions: "",
      references: props.seed.id ? [props.seed.id] : [],
      mask: "",
      event: props.seed.event || "",
      contact: props.seed.contact || "",
      brief: false,
      use_self_reference: true,
      preset: "",
      revision: data.value!.revision,
    },
    fresh,
  );
  f.value.use_self_reference ??= true;
  f.value.preset ??= "";
}
watch(data, (r) => {
  if (r) reset(false);
});
function chooseReference(x: Row, i: number) {
  return (
    x.reference &&
    (!x.contact || x.contact === f.value.contact) &&
    (x.id === f.value.references[i] || !f.value.references.includes(x.id))
  );
}
function next() {
  action(
    async () => {
      if (!preview.value) {
        preview.value = await api("scene", f.value, true);
        return;
      }
      await api("enqueue", {
        kind: "images",
        draw: { ...f.value, preview_stamp: preview.value.stamp },
      });
      d.discard();
      emit("tasks");
    },
    preview.value ? "已加入绘图队列" : "",
  );
}
</script>
<template>
  <Sheet
    :title="preview ? '确认绘图内容' : '绘图与编辑'"
    :sub="
      data?.complete
        ? data.settings.model +
          ' · ' +
          (data.settings.size || '服务默认尺寸') +
          ' · ' +
          data.settings.count +
          ' 张'
        : '独立绘图服务'
    "
    @close="emit('close')"
  >
    <Feedback
      v-if="!data || !f.references"
      :error="error"
      :loading="loading"
      @retry="reload"
    />
    <template v-else-if="!data.complete">
      <div class="callout">绘图前，请先设置服务地址、模型和密钥。</div>
      <button class="primary" @click="go('drawing')">
        设置绘图服务<ChevronRight />
      </button>
    </template>
    <template v-else-if="preview">
      <article class="softbox stack tight">
        <h3>{{ f.title }}</h3>
        <p>{{ preview.framing }}</p>
        <p v-if="preview.preset">场景预设 · {{ preview.preset }}</p>
        <p v-for="x in preview.fixed" :key="x">{{ x }}</p>
        <p class="quote">{{ preview.scene }}</p>
        <p v-if="f.exclusions">避免 {{ f.exclusions }}</p>
        <p>
          {{
            preview.reference_count
              ? "使用 " + preview.reference_count + " 张参考图编辑"
              : "根据文字生成"
          }}
          {{ preview.self_reference ? " · 包含自我参考图" : "" }}
          {{ f.mask ? " · 使用蒙版" : "" }}
        </p>
      </article>
      <p v-if="preview.restricted" class="callout">
        所选资料仅限内部使用，生成的作品不能设为公开。
      </p>
      <p class="callout warn">
        {{
          f.brief ? "模型将先整理画面描述。" : ""
        }}绘图服务将接收以上资料和选定的参考图，可能产生费用。新作品默认私有。
      </p>
    </template>
    <template v-else>
      <div v-if="d.restored" class="callout">
        已恢复未提交的内容。<button class="link" @click="reset()">
          放弃草稿
        </button>
      </div>
      <div v-if="data.revision !== f.revision" class="callout warn">
        绘图服务已更改。<button class="link" @click="reset()">
          按新设置重新填写
        </button>
      </div>
      <div class="fields">
        <label class="field"
          >作品名称<input data-focus v-model.trim="f.title" maxlength="120"
        /></label>
        <label class="field"
          >画面用途<SearchSelect
            v-model="f.mode"
            label="画面用途"
            :options="
              ['自由创作', '角色肖像', '作品静物', '第一视角', '表情贴纸'].map(
                (value) => ({ value, title: value }),
              )
            "
        /></label>
      </div>
      <label class="field"
        >场景<textarea
          v-model.trim="f.scene"
          maxlength="3000"
          rows="5"
          placeholder="主体、动作、光线和环境"
        />
      </label>
      <label v-if="data.scene_presets.length" class="field">
        场景预设
        <SearchSelect
          v-model="f.preset"
          label="场景预设"
          :options="[
            { value: '', title: '不使用场景预设' },
            ...data.scene_presets.map((name: string) => ({
              value: name,
              title: name,
            })),
          ]"
        />
      </label>
      <label class="field"
        >取景与构图<input v-model="f.framing" maxlength="120"
      /></label>
      <label class="field"
        >不希望出现<input v-model="f.exclusions" maxlength="600"
      /></label>
      <div class="field">
        关联日程<Picker
          v-model="f.event"
          op="events"
          nullable
          :filter="(x) => x.status !== 'cancelled'"
          placeholder="不使用日程资料"
        />
      </div>
      <div class="field">
        指定对象<AudiencePicker
          v-model="f.contact"
          nullable
          placeholder="不用个人资料"
          @change="
            f.references = [];
            f.mask = '';
          "
        />
      </div>
      <div class="row between">
        <h3>
          参考图 · {{ f.references.length
          }}<HelpTip
            text="添加参考图后会使用图片编辑接口。请先在作品详情允许用作绘图参考。涉及个人资料时，还需本人允许用于绘图。"
          />
        </h3>
        <button
          class="link"
          @click="f.references.push('')"
          :disabled="f.references.length >= (data.settings.multi ? 4 : 1)"
        >
          <Plus />添加参考
        </button>
      </div>
      <div
        class="row between"
        v-if="data.self_reference && !f.references.length"
      >
        涉及角色时使用自我参考图
        <Toggle v-model="f.use_self_reference" label="使用自我参考图" />
      </div>
      <div v-for="(_, i) in f.references" :key="i" class="row">
        <Picker
          class="grow"
          v-model="f.references[i]"
          op="works"
          :filter="(r) => chooseReference(r, Number(i))"
          placeholder="选择参考图"
        />
        <button
          class="icon"
          aria-label="移除参考图"
          @click="
            f.references.splice(i, 1);
            if (!f.references.length) f.mask = '';
          "
        >
          <X />
        </button>
      </div>
      <div class="field" v-if="f.references.length">
        局部编辑蒙版<Picker
          v-model="f.mask"
          op="works"
          nullable
          :filter="(r) => chooseReference(r, -1)"
          placeholder="无需蒙版"
        />
      </div>
      <div class="row between">
        额外调用模型整理画面描述<Toggle
          v-model="f.brief"
          label="整理画面描述"
        />
      </div>
    </template>
    <template v-if="data?.complete && f.references" #footer>
      <button
        class="secondary"
        @click="preview ? (preview = undefined) : emit('close')"
      >
        返回
      </button>
      <button
        class="primary"
        @click="next"
        :disabled="
          !!state.busy ||
          !f.title ||
          (!f.scene && !f.preset) ||
          f.references.includes('') ||
          data.revision !== f.revision ||
          (!!preview && state.host.model_guard)
        "
      >
        <Brush />{{ preview ? "开始绘图" : "查看绘图内容" }}
      </button>
    </template>
  </Sheet>
</template>
