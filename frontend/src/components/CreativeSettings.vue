<script setup lang="ts">
import { computed, watch } from "vue";
import { Brush, Images, Save, Plus, X } from "@lucide/vue";
import {
  action,
  api,
  clone,
  go,
  state,
  when,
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
import Tags from "./Tags.vue";
const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
const slotLabels: Record<string, string> = {
  waiting: "待生成",
  running: "处理中",
  published: "已发布",
  unknown: "待确认，请先核对空间",
  cancelled: "已取消或过期",
};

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
      space_image_probability: 100,
      space_timed: false,
      space_days: [1, 2, 3, 4, 5, 6, 7],
      space_start: "18:00",
      space_end: "21:00",
      space_read_own: false,
      space_read_friends: false,
      space_watch: [],
      space_interval: 30,
      space_reply_mode: "off",
      space_reply_probability: 30,
      space_reply_daily: 5,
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
    Object.keys(defaults).map((key) => [
      key,
      w.config.creative[key] ?? clone(defaults[key]),
    ]),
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
    (Object.keys(defaults).some(
      (key) => JSON.stringify(v.value[key]) !== JSON.stringify(defaults[key]),
    ) ||
      (space.value && draft.form.enabled) ||
      (!space.value &&
        JSON.stringify(presets.value) !== JSON.stringify(presetDefaults))),
);
const readEnabled = computed(
  () =>
    space.value &&
    (v.value.space_read_own ||
      v.value.space_read_friends ||
      v.value.space_watch.length > 0),
);
const spaceError = computed(() => {
  if (!space.value || !v.value) return "";
  const p = v.value;
  if (
    !p.space_start ||
    !p.space_end ||
    p.space_start === p.space_end ||
    !p.space_days.length
  )
    return "请至少选择一天，开始和结束时间不能相同。";
  if (
    p.space_watch.length > 10 ||
    p.space_watch.some((x: string) => !/^[1-9][0-9]{4,11}$/.test(x))
  )
    return "最多填写 10 个 QQ 号，每个为 5 至 12 位数字。";
  if (
    !Number.isInteger(p.space_interval) ||
    p.space_interval < 5 ||
    p.space_interval > 1440
  )
    return "读取间隔应为 5 至 1440 分钟。";
  if (
    !Number.isInteger(p.space_reply_daily) ||
    p.space_reply_daily < 1 ||
    p.space_reply_daily > 50
  )
    return "每天可互动 1 至 50 次。";
  return "";
});
const invalid = computed(
  () =>
    !v.value ||
    (!space.value && !presets.value) ||
    invalidPresets.value ||
    !!spaceError.value ||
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
    (draft.form.enabled || readEnabled.value) &&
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
  Object.assign(v.value, clone(defaults));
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
          <HelpTip
            text="允许此角色发布动态和评论，关闭后仍可浏览和定期读取。仅支持 AiocqHttp（OneBot）与 SnowLuma 扩展。"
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
          <HelpTip
            :text="
              space
                ? '按角色当地日期计算。'
                : '只限制当前角色自行创作的次数；同时受右侧所有角色额度约束。'
            "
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
          请选择已连接 SnowLuma 的 AiocqHttp 账号，发布和定期读取都使用此账号。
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
            >自主发布时配图
            <HelpTip
              text="自主发表空间时结合人设、当前场景和绘图预设创作配图。"
          /></b>
          <Toggle v-model="v.space_image" label="自主发布时配图" />
        </div>
        <label v-if="v.space_image" class="field">
          <span class="row between"
            >配图概率 <strong>{{ v.space_image_probability }}%</strong></span
          >
          <input
            class="probability"
            type="range"
            min="0"
            max="100"
            v-model.number="v.space_image_probability"
          />
          <small
            >按动态抽取一次。使用绘图服务与角色预设，无法配图时发布纯文字。</small
          >
        </label>
        <div class="creative-row">
          <h3>定时主动发布</h3>
          <Toggle
            label="定时主动发布"
            v-model="v.space_timed"
            @update:model-value="pickSoleAccount"
          />
        </div>
        <template v-if="v.space_timed">
          <small
            >按{{
              data.world.config.timezone
            }}时区，在选中日期随机发布一次。无需等日程结束，优先占用每日自主发布额度。</small
          >
          <div class="row between wrap">
            <b>发布日</b
            ><button class="link" @click="v.space_days = [1, 2, 3, 4, 5, 6, 7]">
              每天
            </button>
          </div>
          <div class="week">
            <label v-for="(name, i) in weekdays" :key="i"
              ><input
                type="checkbox"
                :value="i + 1"
                v-model="v.space_days"
              /><span>周{{ name }}</span></label
            >
          </div>
          <div class="hours">
            <label class="field"
              >开始时间<input type="time" v-model="v.space_start" /></label
            ><label class="field"
              >结束时间{{ v.space_end < v.space_start ? "（次日）" : ""
              }}<input type="time" v-model="v.space_end"
            /></label>
          </div>
          <small
            >明确失败后从 5
            分钟起延后重试，最迟到次日同一开始时间。平台结果未知时暂停重发。</small
          >
        </template>
        <h3 class="section-title">定期读取与互动</h3>
        <div class="creative-row">
          <b>我的空间评论</b
          ><Toggle
            label="我的空间评论"
            v-model="v.space_read_own"
            @update:model-value="pickSoleAccount"
          />
        </div>
        <div class="creative-row">
          <b>好友动态与评论</b
          ><Toggle
            label="好友动态与评论"
            v-model="v.space_read_friends"
            @update:model-value="pickSoleAccount"
          />
        </div>
        <label class="field"
          >指定 QQ 的空间<Tags
            v-model="v.space_watch"
            label="指定 QQ 的空间"
            placeholder="选填，多个 QQ 号用逗号分隔"
            @update:model-value="pickSoleAccount(true)"
        /></label>
        <template v-if="readEnabled">
          <label class="field"
            >读取间隔（分钟）<input
              type="number"
              min="5"
              max="1440"
              v-model.number="v.space_interval"
          /></label>
          <label class="field"
            >自主互动<SearchSelect
              v-model="v.space_reply_mode"
              label="自主互动"
              :options="{
                off: '只读，不评论',
                model: '由模型判断时机',
                probability: '按概率触发回复',
              }"
          /></label>
          <template v-if="v.space_reply_mode !== 'off'">
            <p class="muted">
              仅考虑开启后的新内容。模型会读取相关正文与评论，可能在对方空间公开留言，或回复收到的评论。
            </p>
            <label v-if="v.space_reply_mode === 'probability'" class="field"
              ><span class="row between"
                >互动概率<strong>{{ v.space_reply_probability }}%</strong></span
              ><input
                class="probability"
                type="range"
                min="0"
                max="100"
                v-model.number="v.space_reply_probability"
            /></label>
            <label class="field"
              >每天最多评论与回复（次）<input
                type="number"
                min="1"
                max="50"
                v-model.number="v.space_reply_daily"
            /></label>
          </template>
        </template>
        <p
          class="callout warn"
          v-if="
            !draft.form.enabled &&
            (v.space_timed ||
              v.auto_space ||
              v.requested_space ||
              (readEnabled && v.space_reply_mode !== 'off'))
          "
        >
          空间发布总开关已关闭，动态与评论都不会发出。
        </p>
        <p class="danger-text" role="alert" v-if="spaceError">
          {{ spaceError }}
        </p>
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
      <small>仅支持 AiocqHttp（OneBot）平台，需要 SnowLuma 空间接口。</small>
      <div
        v-if="v.space_timed && data.service.space_status?.slot"
        class="stack"
      >
        <b>定时动态 · {{ slotLabels[data.service.space_status.slot.state] }}</b>
        <small
          >{{ when(data.service.space_status.slot.due)
          }}<template
            v-if="
              data.service.space_status.slot.attempts &&
              data.service.space_status.slot.state === 'running'
            "
          >
            · 下次重试
            {{ when(data.service.space_status.slot.next_at) }}</template
          ></small
        >
      </div>
      <div
        v-if="readEnabled && data.service.space_status?.scan?.checked"
        class="stack"
      >
        <b>上次读取 · {{ when(data.service.space_status.scan.checked) }}</b>
        <small
          >{{ data.service.space_status.scan.posts }} 条动态 ·
          {{ data.service.space_status.scan.comments }} 条评论</small
        >
        <small v-if="data.service.space_status.scan.status !== 'ok'"
          >部分请求未完成，请核对账号和接口权限。</small
        >
      </div>
      <button class="secondary" @click="go('drawing')">绘图与形象预设</button>
      <button class="secondary" @click="go('people')">用户与群聊权限</button>
      <button class="primary" @click="go('works', { tab: 'moments' })">
        查看空间动态
      </button>
    </aside>
  </div>
</template>
<style scoped>
.week,
.hours {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
}
.hours {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.week label {
  position: relative;
}
.week input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}
.week span {
  display: block;
  border-radius: 10px;
  padding: 10px 0;
  text-align: center;
  border: 1px solid var(--line);
  font-size: 13px;
}
.week input:checked + span {
  background: var(--accent, #4655dc);
  color: white;
}
.week input:focus-visible + span {
  outline: 2px solid currentColor;
  outline-offset: 2px;
}
.probability {
  padding: 0;
  accent-color: var(--accent, #4655dc);
  cursor: pointer;
  height: 22px;
}
.section-title {
  padding-top: 18px;
  border-top: 1px solid var(--line);
}
@media (max-width: 520px) {
  .week {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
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
