<script setup lang="ts">
import HelpTip from "./HelpTip.vue";
import SearchSelect from "./SearchSelect.vue";
import AudiencePicker from "./AudiencePicker.vue";
import { ref, computed, watch } from "vue";
import Thumb from "./Thumb.vue";
import {
  Plus,
  X,
  Brush,
  ChevronRight,
  ImagePlus,
  Aperture,
  Coffee,
  Smile,
  UserRound,
  WandSparkles,
  Images,
  CalendarHeart,
} from "@lucide/vue";
import {
  state,
  useLoad,
  useDraft,
  api,
  action,
  go,
  notice,
  type Row,
} from "../state";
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
        const request = JSON.stringify(f.value);
        const result = await api("scene", f.value, true);
        if (request !== JSON.stringify(f.value)) {
          notice("绘图内容已更改，请重新预览。");
          return;
        }
        preview.value = result;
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
const uses = [
  { name: "自由创作", icon: WandSparkles },
  { name: "角色肖像", icon: UserRound },
  { name: "作品静物", icon: Coffee },
  { name: "第一视角", icon: Aperture },
  { name: "表情贴纸", icon: Smile },
];
</script>
<template>
  <Sheet
    wide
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
      <div class="unready">
        <ImagePlus />
        <h3>先连接绘图服务</h3>
        <p>填写服务地址、模型和密钥后，就可以绘图或编辑已有作品。</p>
        <UiButton class="primary" @click="go('drawing')">
          设置绘图服务<ChevronRight />
        </UiButton>
      </div>
    </template>
    <template v-else-if="preview">
      <article class="softbox stack tight drawing-review">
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
        已恢复未提交的内容。<UiButton class="link" @click="reset()">
          放弃草稿
        </UiButton>
      </div>
      <div v-if="data.revision !== f.revision" class="callout warn">
        绘图服务已更改。<UiButton class="link" @click="reset()">
          按新设置重新填写
        </UiButton>
      </div>
      <div class="scene-builder">
        <div class="field purpose">
          <strong>画面用途</strong>
          <div class="purpose-grid" role="group" aria-label="画面用途">
            <UiButton
              type="button"
              v-for="use in uses"
              :key="use.name"
              :aria-pressed="f.mode === use.name"
              @click="f.mode = use.name"
            >
              <component :is="use.icon" />{{ use.name }}
            </UiButton>
          </div>
        </div>
        <div :class="{ fields: data.scene_presets.length }">
          <label class="field"
            >作品名称<UiInput data-focus v-model.trim="f.title" maxlength="120"
          /></label>
          <div v-if="data.scene_presets.length" class="field">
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
          </div>
        </div>
        <div class="scene-text">
          <label class="field">
            <span class="row between"
              >场景 <small>{{ f.scene.length }} / 3000</small></span
            >
            <UiTextarea
              aria-label="场景"
              v-model.trim="f.scene"
              maxlength="3000"
              rows="4"
              placeholder="想画什么？可以写下主角、动作、光线和环境。"
            />
          </label>
          <div class="row between">
            额外调用模型整理画面描述<Toggle
              v-model="f.brief"
              label="整理画面描述"
            />
          </div>
        </div>
        <div class="fields">
          <label class="field"
            >取景与构图<UiInput
              v-model="f.framing"
              placeholder="例如俯拍近景、横向留白"
              maxlength="120"
          /></label>
          <label class="field"
            >不希望出现<UiInput
              v-model="f.exclusions"
              placeholder="选填，如文字、水印"
              maxlength="600"
          /></label>
        </div>
        <div class="scene-references">
          <div class="row between">
            <h3 class="row">
              <Images /> 参考图 · {{ f.references.length
              }}<HelpTip
                text="添加参考图后会使用图片编辑接口。请先在作品详情允许用作绘图参考。涉及个人资料时，还需本人允许用于绘图。"
              />
            </h3>
            <UiButton
              class="link"
              @click="f.references.push('')"
              :disabled="f.references.length >= (data.settings.multi ? 4 : 1)"
            >
              <Plus />添加参考
            </UiButton>
          </div>
          <div
            class="row between"
            v-if="data.self_reference && !f.references.length"
          >
            涉及角色时使用自我参考图
            <Toggle v-model="f.use_self_reference" label="使用自我参考图" />
          </div>
          <div v-for="(_, i) in f.references" :key="i" class="row">
            <Thumb
              v-if="f.references[i] === seed.id && seed.revision"
              :id="seed.id"
              :revision="seed.revision"
              :alt="seed.title"
              class="reference-art"
            />
            <Picker
              class="grow"
              v-model="f.references[i]"
              op="works"
              :filter="(r) => chooseReference(r, Number(i))"
              placeholder="选择参考图"
              @change="
                (item) => {
                  if (item.id && item.id === f.mask) f.mask = '';
                }
              "
              ><template #option="{ item }"
                ><Thumb
                  :id="item.id"
                  :revision="item.revision"
                  :alt="item.title"
                  class="reference-art"
                /><span class="grow">{{ item.title }}</span></template
              ></Picker
            >
            <UiButton
              class="icon"
              aria-label="移除参考图"
              @click="
                f.references.splice(i, 1);
                if (!f.references.length) f.mask = '';
              "
            >
              <X />
            </UiButton>
          </div>
          <div class="field" v-if="f.references.length">
            局部编辑蒙版<Picker
              v-model="f.mask"
              op="works"
              nullable
              :filter="(r) => chooseReference(r, -1)"
              placeholder="无需蒙版"
              ><template #option="{ item }"
                ><Thumb
                  :id="item.id"
                  :revision="item.revision"
                  :alt="item.title"
                  class="reference-art"
                /><span class="grow">{{ item.title }}</span></template
              ></Picker
            >
          </div>
        </div>
        <div class="context">
          <h3 class="row"><CalendarHeart />关联资料</h3>
          <div class="fields">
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
          </div>
        </div>
      </div>
    </template>
    <template v-if="data?.complete && f.references" #footer>
      <UiButton
        class="secondary"
        :disabled="!!state.busy"
        @click="preview ? (preview = undefined) : emit('close')"
      >
        返回
      </UiButton>
      <UiButton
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
      </UiButton>
    </template>
  </Sheet>
</template>
<style scoped>
.scene-builder,
.scene-text,
.scene-references,
.context,
.unready {
  display: grid;
  gap: 14px;
  min-width: 0;
}
.scene-builder {
  gap: 19px;
  container: creator / inline-size;
}
.purpose-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 9px;
  min-width: 0;
}
.purpose-grid button {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  padding: 14px 5px;
  border-radius: 16px;
  border: 1px solid var(--line);
  color: var(--muted);
  font-weight: 550;
  font-size: 14px;
}
.purpose-grid button svg {
  width: 22px;
  height: 22px;
}
.purpose-grid button[aria-pressed="true"] {
  background: var(--soft);
  border-color: var(--berry);
  color: var(--brand);
}
.scene-text,
.scene-references {
  border-radius: 16px;
  background: var(--subtle);
  padding: 16px;
}
.scene-builder h3 {
  font-size: 15px;
}
.scene-builder h3 svg {
  height: 18px;
  width: 18px;
  color: var(--brand);
}
.scene-text > .row {
  font-size: 13px;
  color: var(--muted);
}
.scene-references .row {
  min-width: 0;
}
.scene-references .link {
  font-size: 14px;
}
.reference-art {
  width: 44px;
  aspect-ratio: 1;
  border-radius: 11px;
  flex: none;
}
.scene-builder .fields {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 15px;
}
.unready {
  justify-items: center;
  text-align: center;
  padding: 36px 16px;
  background: linear-gradient(135deg, var(--soft), var(--subtle));
  border-radius: 20px;
}
.unready > svg {
  height: 48px;
  width: 48px;
  color: var(--brand);
}
.unready p,
.drawing-review p {
  font-size: 14px;
  color: var(--muted);
  line-height: 1.75;
}
.drawing-review {
  border-radius: 18px;
  background: var(--subtle);
  padding: 19px;
}
.drawing-review .quote {
  color: var(--ink);
  font-size: 15px;
}
@container creator (max-width:500px) {
  .purpose-grid {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .purpose-grid button {
    flex: 1 0 29%;
    padding: 9px 5px;
    font-size: 13px;
    min-height: 62px;
  }
  .purpose-grid button svg {
    width: 18px;
    height: 18px;
  }
  .scene-builder .fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .scene-text,
  .scene-references {
    padding: 13px;
  }
}
</style>
