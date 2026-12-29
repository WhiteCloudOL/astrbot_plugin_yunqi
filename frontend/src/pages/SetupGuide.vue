<script setup lang="ts">
import { computed, defineAsyncComponent } from "vue";
import {
  Radio,
  NotebookPen,
  Heart,
  ListChecks,
  SlidersHorizontal,
  Sun,
  Moon,
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  RefreshCw,
  X,
  Sparkles,
  WandSparkles,
  CalendarHeart,
  Send,
  BookHeart,
  MessagesSquare,
  LoaderCircle,
  PencilLine,
} from "@lucide/vue";
import { state, dark, current, ready, type Row } from "../state";
import { useSetupGuide } from "../setupGuide";
import { profileFields } from "../personaProfile";
import GuideRoleSwitch from "../components/GuideRoleSwitch.vue";
import PlatformSelector from "../components/PlatformSelector.vue";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import NoticeToast from "../components/NoticeToast.vue";
import Toggle from "../components/Toggle.vue";
import RolePresets from "../components/RolePresets.vue";
import ModelDefaults from "../components/ModelDefaults.vue";
const GuideExtras = defineAsyncComponent(
  () => import("../components/GuideExtras.vue"),
);
const GuideProfile = defineAsyncComponent(
  () => import("../components/GuideProfile.vue"),
);
const steps = [
  {
    title: "角色与平台",
    mobile: "平台",
    caption: "选择要接入的机器人",
    icon: Radio,
    heading: "在哪些平台启用云栖？",
    intro:
      "先选角色，再打开对应平台。可以切换角色分别设置，也可以保持全部关闭。",
  },
  {
    title: "模型与档案",
    mobile: "档案",
    caption: "从人设生成角色资料",
    icon: NotebookPen,
    heading: "给角色一份生活档案",
    intro: "可以从已有的人设生成，也可以自己填写。这里只会修改云栖的角色资料。",
  },
  {
    title: "互动与生活",
    mobile: "互动",
    caption: "调整相处方式和日常",
    icon: Heart,
    heading: "选择相处的节奏",
    intro:
      "这里设置全局默认值。平台和会话已单独调整的选项会保留，之后可随时微调。",
  },
  {
    title: "按需选配",
    mobile: "选配",
    caption: "消息、语音与其他设置",
    icon: SlidersHorizontal,
    heading: "还有哪些想调整？",
    intro:
      "只打开需要的选项。这里可以直接跳过，未调整的选项会继续使用上一步的设置。",
  },
  {
    title: "确认设置",
    mobile: "确认",
    caption: "检查本次设置",
    icon: ListChecks,
    heading: "最后，确认一下设置",
    intro: "点击任意一项返回调整。保存后，可在设置首页随时更改启用平台。",
  },
] as const;
const {
  first,
  edited,
  visited,
  catalog,
  choices,
  changes,
  names,
  using,
  closing,
  selected,
  step,
  profile,
  output,
  outputChange,
  shared,
  sharedChanges,
  budgets,
  form,
  data,
  defaults,
  patches,
  dirty,
  valid,
  disabled,
  loading,
  error,
  pending,
  profileError,
  openProfile,
  discard,
  requestExit,
  leave,
  save,
  initialize,
  changeStep,
  refresh,
} = useSetupGuide();
const preset = computed(
  () =>
    data.value?.presets?.find((p: Row) => p.key === defaults.value.preset)
      ?.title || "自定义",
);
const roleChoices = computed(() =>
  choices.value
    .map((r) => ({
      world: r.world,
      enabled: r.enabled,
      dirty: changes.value.includes(r),
    }))
    .filter((r) => r.enabled.length || r.dirty),
);
function generationProvider(kind: string) {
  const order = data.value?.rules?.[kind]?.order || [
    kind,
    "background",
    "text",
  ];
  return (
    order
      .map((k: string) =>
        form.value.models?.[k] !== data.value?.settings.models?.[k]
          ? form.value.models?.[k]
          : "",
      )
      .find(Boolean) || ""
  );
}
const provider = computed(
  () =>
    data.value?.items.find((x: Row) => x.id === form.value.models?.text)
      ?.title ||
    form.value.models?.text ||
    "跟随 AstrBot 当前会话",
);
const fields: Record<string, string> = {
  anchors: "固定事项",
  sleep: "休息时间",
  wake: "起床时间",
  profile_preference: "档案生成偏好",
  timezone: "时区",
  calendar_mode: "日历",
  weather_city: "天气",
  plan_density: "日程密度",
  plan_preference: "规划偏好",
  plan_visibility: "可见范围",
  chat_life_context: "日程注入",
  chat_preference_context: "兴趣注入",
  persona_hint: "角色表达",
  book_preference: "世界书偏好",
  book_tokens: "世界书上限",
  one_hop: "关联触发",
};
const options = computed(() => [
  {
    key: "auto_plan",
    title: "自动生成日程",
    detail: "按角色所在时区规划每天的活动，会调用后台模型。",
    icon: CalendarHeart,
    value: form.value.auto_plan,
  },
  {
    key: "proactive_delivery",
    title: "主动消息",
    detail: "在已开启的平台，按联系策略和勿扰时间发送。",
    icon: Send,
    value: defaults.value.proactive_delivery,
  },
  {
    key: "learning",
    title: "表达与黑话学习",
    detail: "从自然对话中提取常用表达，审核后再用。",
    icon: MessagesSquare,
    value: defaults.value.features?.includes("learning"),
  },
  {
    key: "yunjian_enabled",
    title: "云笺记忆联动",
    detail:
      state.memory === "connected"
        ? "已连接云笺，可结合记忆延续话题。"
        : state.memory === "disabled"
          ? "联动当前已关闭，保存后检查云笺连接。"
          : "云笺未连接时自动跳过，不影响独立使用。",
    icon: BookHeart,
    value: form.value.yunjian_enabled,
  },
]);
const activities = computed(() =>
  [
    defaults.value.proactive_delivery ? "主动联系" : "",
    defaults.value.creative?.auto_draw ? "自主绘图" : "",
    defaults.value.creative?.auto_space ? "自主发布空间动态" : "",
  ].filter(Boolean),
);
const outputPreview = computed(() => {
  const draft = output.value;
  if (!draft) return "";
  const o = { ...draft.data.inherited, ...draft.settings };
  return [
    o.mode === "off"
      ? "保留原文"
      : o.mode === "host"
        ? "跟随 AstrBot"
        : "每轮最多 " + o.limit + " 条",
    o.voice ? "自动语音开启 · " + o.chance + "%" : "自动语音关闭",
  ].join(" · ");
});
const summary = computed(() => {
  const rules = defaults.value.rules;
  if (!rules) return "";
  return [
    rules.quiet_start === rules.quiet_end
      ? "未设置勿扰"
      : rules.quiet_start + "–" + rules.quiet_end + " 勿扰",
    rules.daily_cap === 0
      ? "每日上限 0 条"
      : "每天最多 " + rules.daily_cap + " 条",
    form.value.yunjian_enabled
      ? form.value.memory_scope === "persona"
        ? "记忆按角色"
        : "记忆按会话"
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
});
function applyOption(key: string, on: boolean) {
  if (key === "auto_plan" || key === "yunjian_enabled") form.value[key] = on;
  if (key === "learning") {
    defaults.value.features = defaults.value.features.filter(
      (x: string) => x !== key,
    );
    if (on) defaults.value.features.push(key);
  }
  if (key === "proactive_delivery") defaults.value.proactive_delivery = on;
  if (key !== "yunjian_enabled") defaults.value.preset = "custom";
}
function applyDefaults(next: Row, plan?: boolean) {
  defaults.value = next;
  if (plan != null) form.value.auto_plan = plan;
}
</script>
<template>
  <div class="setup-screen" :inert="state.saving" :aria-busy="state.saving">
    <header class="guide-bar">
      <div class="wordmark">
        <img src="../../../logo.png" alt="" />云栖<span>Yunqi</span>
      </div>
      <div class="row">
        <UiButton
          class="icon"
          aria-label="切换主题"
          @click="state.theme = dark ? 'light' : 'dark'"
          ><Sun v-if="dark" /><Moon v-else
        /></UiButton>
        <UiButton class="defer" :disabled="disabled" @click="requestExit()"
          ><X v-if="!first" />{{ first ? "稍后配置" : "退出向导" }}</UiButton
        >
      </div>
    </header>
    <div class="guide-wrap">
      <aside class="steps-rail">
        <div class="welcome">
          <strong>{{ first ? "欢迎来到云栖" : "云栖配置向导" }}</strong>
          <img
            src="../assets/characters/hero-catgirl.webp"
            class="cat-art"
            alt=""
          />
          <Sparkles class="star a" aria-hidden="true" /><Sparkles
            class="star b"
            aria-hidden="true"
          />
        </div>
        <nav class="steps" aria-label="配置进度">
          <UiButton
            v-for="(s, i) in steps"
            :key="s.title"
            :class="{ selected: i === step, done: i < step && visited.has(i) }"
            :aria-current="i === step ? 'step' : undefined"
            :disabled="disabled || !!error || !data"
            @click="changeStep(i)"
          >
            <span class="marker"
              ><Check v-if="i < step && visited.has(i)" /><component
                v-else
                :is="s.icon"
            /></span>
            <span class="step-name"
              ><strong>{{ s.title }}</strong
              ><small>{{
                i < step && !visited.has(i) ? "已跳过 · 可返回调整" : s.caption
              }}</small></span
            >
            <span class="short-name">{{ s.mobile }}</span>
            <ChevronRight v-if="i === step" class="here" />
          </UiButton>
        </nav>
      </aside>
      <main id="main" class="guide-panel card" tabindex="-1">
        <Feedback
          v-if="error || loading || !data || !catalog"
          :loading="loading"
          :error="error"
          @retry="initialize(true)"
        />
        <template v-else>
          <div class="flow">
            <div class="counter">
              <span>配置向导 · {{ step + 1 }} / {{ steps.length }}</span>
              <div class="setup-progress">
                <i
                  :style="{
                    transform: 'scaleX(' + (step + 1) / steps.length + ')',
                  }"
                />
              </div>
              <UiButton
                v-if="step === 0 || step === 4"
                class="link"
                :disabled="disabled"
                @click="requestExit(true)"
                :aria-label="dirty ? '重新载入设置' : '刷新列表'"
                ><RefreshCw />{{ dirty ? "重新载入" : "刷新" }}</UiButton
              >
            </div>
            <div :key="step" class="step-pane">
              <div class="guide-title">
                <h1>{{ steps[step].heading }}</h1>
                <p>{{ steps[step].intro }}</p>
              </div>
              <template v-if="step === 0">
                <PlatformSelector
                  v-model="selected"
                  :roles="choices"
                  :platforms="catalog.platforms"
                  :changed="changes"
                  :disabled="disabled"
                />
                <div class="note" v-if="choices.length > 1">
                  <Radio />{{
                    using.length
                      ? "已为 " + using.length + " 个角色选择平台"
                      : "暂无角色启用平台"
                  }}<span v-if="changes.length">
                    · {{ changes.length }} 个角色待保存</span
                  >
                </div>
              </template>
              <template v-else-if="step === 1">
                <div class="role-tools" v-if="choices.length > 1">
                  <span>正在编辑</span>
                  <GuideRoleSwitch
                    :roles="choices"
                    :disabled="disabled"
                    :model-value="selected"
                    @update:model-value="changeStep(1, $event)"
                  />
                </div>
                <Feedback
                  v-if="pending || profileError"
                  :loading="pending"
                  :error="profileError"
                  @retry="openProfile"
                />
                <GuideProfile
                  v-else-if="profile && ready"
                  :draft="profile"
                  :key="selected"
                  :catalog="data"
                  :initial-provider="generationProvider('persona_profile')"
                  :book-provider="generationProvider('persona_books')"
                />
                <div v-else class="callout">
                  {{
                    current?.state === "paused"
                      ? "这个角色已暂停。可以先选择平台，恢复角色后再调整档案。"
                      : "暂时没有启用的人设。可以先配置全局模型，绑定角色后再从「角色档案」生成。"
                  }}
                </div>
                <div class="model-section stack">
                  <div>
                    <h2><WandSparkles />后台模型</h2>
                    <p>
                      供日程与其他后台任务使用。生成档案时可另外指定模型，普通聊天仍使用
                      AstrBot 的会话模型。
                    </p>
                  </div>
                  <ModelDefaults
                    :data="data"
                    :form="form"
                    :dirty="dirty"
                    compact
                    @refresh="refresh"
                  />
                </div>
              </template>
              <template v-else-if="step === 2">
                <RolePresets
                  :config="defaults"
                  :source="data.role_defaults"
                  :defaults="data.factory_defaults"
                  :data="data"
                  global
                  :auto-plan="form.auto_plan"
                  @apply="applyDefaults"
                />
                <p
                  class="callout warn"
                  v-if="
                    defaults.creative.auto_space || defaults.creative.auto_draw
                  "
                >
                  当前组合包含{{
                    activities.join("、")
                  }}。在已接入的平台满足条件时可能对外发送或消耗额度，下一步可单独调整。
                </p>
                <div class="option-list">
                  <div
                    class="option-line"
                    v-for="item in options"
                    :key="item.key"
                  >
                    <span :class="['mini-icon', item.key]"
                      ><component :is="item.icon"
                    /></span>
                    <div class="grow">
                      <strong>{{ item.title }}</strong><small>{{
                        item.detail
                      }}</small>
                    </div>
                    <Toggle
                      :label="item.title"
                      :model-value="item.value"
                      @update:model-value="applyOption(item.key, $event)"
                    />
                  </div>
                </div>
              </template>
              <GuideExtras
                v-else-if="step === 3"
                v-model:output="output"
                :shared="shared"
                :data="data"
                :form="form"
                :defaults="defaults"
                :profile="profile"
                :pending="pending"
                :profile-error="profileError"
                @retry="openProfile"
                :edited="edited"
                v-model:budgets="budgets"
              >
                <template #role v-if="choices.length > 1"
                  ><GuideRoleSwitch
                    :roles="choices"
                    :disabled="disabled"
                    :model-value="selected"
                    @update:model-value="changeStep(3, $event)"
                /></template>
              </GuideExtras>
              <template v-else>
                <div class="review-list">
                  <UiButton class="review-card" @click="changeStep(0)">
                    <span class="mini-icon"><Radio /></span>
                    <span class="grow"
                      ><strong>启用平台</strong>
                      <small v-if="!roleChoices.length"
                        >全部关闭 · 保存后只保留配置</small
                      >
                      <small v-for="r in roleChoices" :key="r.world"
                        >{{ names.get(r.world) }} ·
                        {{
                          r.enabled.length ? r.enabled.join("、") : "全部关闭"
                        }}</small
                      > </span
                    ><PencilLine />
                  </UiButton>
                  <UiButton class="review-card" @click="changeStep(1)">
                    <span class="mini-icon model"><NotebookPen /></span>
                    <span class="grow"
                      ><strong>模型与档案</strong><small>{{ provider }}</small>
                      <small v-if="!patches.length"
                        >保留当前角色档案</small
                      > </span
                    ><PencilLine />
                  </UiButton>
                  <UiButton
                    v-for="p in patches"
                    :key="p.world"
                    class="review-card"
                    @click="
                      changeStep(
                        Object.keys(p.fields).some(
                          (k) =>
                            k in fields &&
                            ![
                              'anchors',
                              'sleep',
                              'wake',
                              'profile_preference',
                            ].includes(k),
                        )
                          ? 3
                          : 1,
                        p.world,
                      )
                    "
                  >
                    <span class="mini-icon"><Sparkles /></span>
                    <span class="grow"
                      ><strong>{{ names.get(p.world) }} · 角色档案</strong>
                      <small v-if="p.books"
                        >新增并启用 {{ p.books.items.length }} 条世界书</small
                      >

                      <small v-if="Object.keys(p.fields).length">{{
                        Object.keys(p.fields)
                          .map((k) => profileFields[k]?.title || fields[k] || k)
                          .join("、")
                      }}</small> </span
                    ><PencilLine />
                  </UiButton>
                  <UiButton
                    v-if="
                      sharedChanges.primary_settings ||
                      sharedChanges.interactions
                    "
                    class="review-card"
                    @click="changeStep(3)"
                  >
                    <span class="mini-icon"><ListChecks /></span
                    ><span class="grow"
                      ><strong>全局互动偏好</strong>
                      <small v-if="sharedChanges.primary_settings"
                        >主要用户 ·
                        {{
                          shared.primary_settings.inherit_admin
                            ? "继承管理员"
                            : "不继承管理员"
                        }}
                        · 互动强度 {{ shared.primary_settings.weight }}%</small
                      >
                      <small v-if="sharedChanges.interactions"
                        >对话与世界书 ·
                        {{
                          shared.interactions.book_tokens == null
                            ? "自动分配上下文"
                            : "注入上限 " +
                              shared.interactions.book_tokens +
                              " Token"
                        }}
                        ·
                        {{
                          shared.interactions.one_hop
                            ? "允许关联触发"
                            : "仅直接触发"
                        }}</small
                      ></span
                    ><PencilLine
                  /></UiButton>
                  <UiButton
                    v-for="(draft, id) in budgets"
                    :key="id"
                    class="review-card"
                    @click="changeStep(3, draft.values.world || selected)"
                  >
                    <span class="mini-icon"><ListChecks /></span>
                    <span class="grow"
                      ><strong>{{ draft.label }} · 每日用量</strong>
                      <small>{{
                        draft.values.cap == null
                          ? "已取消单独上限"
                          : draft.values.cap.toLocaleString() + " Token"
                      }}</small> </span
                    ><PencilLine />
                  </UiButton>
                  <UiButton
                    v-if="outputChange"
                    class="review-card"
                    @click="changeStep(3)"
                  >
                    <span class="mini-icon"><MessagesSquare /></span>
                    <span class="grow"
                      ><strong>消息与语音</strong
                      ><small>{{ outputPreview }}</small></span
                    ><PencilLine />
                  </UiButton>
                  <UiButton class="review-card" @click="changeStep(2)">
                    <span class="mini-icon interaction"><Heart /></span>
                    <span class="grow"
                      ><strong>{{ preset }} · 全局默认</strong>
                      <small>{{ summary }}</small>
                      <span class="effects"
                        ><span
                          v-for="item in options"
                          :key="item.key"
                          :class="['badge', item.value ? 'good' : '']"
                          >{{ item.title }} ·
                          {{ item.value ? "开" : "关" }}</span
                        ></span
                      > </span
                    ><PencilLine />
                  </UiButton>
                </div>
                <p
                  class="callout warn"
                  v-if="
                    outputChange &&
                    outputChange.overrides.voice &&
                    !output?.data.overrides.voice
                  "
                >
                  自动合成语音可能产生服务费用，保存后按所选语音设置处理。
                </p>
                <p class="note" v-if="activities.length">
                  全局开启{{
                    activities.join("、")
                  }}。各平台和会话的单独设置继续生效。
                </p>
                <p class="callout warn" v-if="closing">
                  将关闭
                  {{ closing }} 处连接，受影响的待发安排不会在恢复后补发。
                </p>
                <p class="callout warn" v-if="!state.host.enabled">
                  云栖全局运行已暂停。保存不会自动恢复运行。
                </p>
                <p class="note" v-else-if="!using.length">
                  <Radio />目前没有启用平台，云栖不会接入聊天。
                </p>
                <p class="note" v-else>
                  只有选中的平台在会话使用对应人设时才会接入云栖。平台和主动消息可独立开关。
                </p>
              </template>
            </div>
          </div>
          <footer class="finish">
            <UiButton
              class="secondary"
              v-if="step > 0"
              :disabled="disabled"
              @click="changeStep(step - 1)"
              ><ArrowLeft />上一步</UiButton
            >
            <span v-else class="save-note">最后一步统一保存</span>
            <UiButton
              class="link skip-options"
              v-if="step === 2"
              :disabled="disabled || !valid"
              @click="changeStep(4)"
              >跳过选配</UiButton
            >
            <UiButton
              class="primary"
              v-if="step < steps.length - 1"
              :disabled="disabled || !valid"
              @click="changeStep(step + 1)"
              >{{ step === 3 ? "查看确认" : "下一步" }}<ArrowRight
            /></UiButton>
            <UiButton
              class="primary"
              v-else
              :disabled="disabled || !valid"
              @click="save"
              ><LoaderCircle v-if="state.busy" class="spin" /><Check
                v-else
              />保存并完成</UiButton
            >
          </footer>
        </template>
      </main>
    </div>
    <Sheet
      v-if="discard"
      center
      :title="discard === 'reset' ? '重新载入设置？' : '离开配置向导？'"
      @close="discard = undefined"
    >
      <p>尚未保存的角色资料、平台选择和互动设置将被放弃。</p>
      <template #footer>
        <UiButton class="secondary" @click="discard = undefined"
          >继续编辑</UiButton
        >
        <UiButton class="primary" @click="leave">{{
          discard === "reset" ? "放弃并载入" : "放弃更改"
        }}</UiButton>
      </template>
    </Sheet>
    <NoticeToast />
  </div>
</template>
<style scoped src="./setup.css"></style>
