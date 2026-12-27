<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Plus,
  IdCard,
  Heart,
  Leaf,
  MessagesSquare,
  CloudSun,
  CakeSlice,
  MapPin,
  Moon,
  CalendarRange,
  BookHeart,
  Drama,
  ChevronRight,
  CalendarDays,
  PencilLine,
  Clock3,
  Sparkles,
} from "@lucide/vue";
import { useWorld } from "../world";
import { current, state, go, worldTitle, clone, type Row } from "../state";
import DayBand from "../ui/DayBand.vue";
import RoleAvatar from "../components/RoleAvatar.vue";
import RegionPicker from "../components/RegionPicker.vue";
import HelpTip from "../components/HelpTip.vue";
import Feedback from "../components/Feedback.vue";
import DraftActions from "../components/DraftActions.vue";
import PersonaField from "../components/PersonaField.vue";
import PersonaDetails from "../components/PersonaDetails.vue";
import PersonaImport from "../components/PersonaImport.vue";
import ResetButton from "../components/ResetButton.vue";
import Sheet from "../components/Sheet.vue";
import { profileFields, profileSections } from "../personaProfile";
const {
  data,
  error,
  loading,
  reload,
  draft,
  config: c,
  reset,
  save,
} = useWorld();
const tab = ref(
  ["stages", "templates"].includes(state.args.focus)
    ? "stages"
    : [
          "anchors",
          "plan-settings",
          "hours",
          "persona-sleep",
          "persona-wake",
          "fixed-items",
        ].includes(state.args.focus)
      ? "anchors"
      : "profile",
);
const tabs = {
  profile: "基础档案",
  anchors: "作息与固定事项",
  stages: "关系与态度",
};
const groups = {
  profile: profileSections.profile.keys,
  traits: profileSections.traits.keys,
  living: profileSections.living.keys,
  weather: ["calendar_mode", "weather_city"],
  expression: profileSections.expression.keys,
  hours: ["sleep", "wake"],
  routine: [
    "travel_minutes",
    "constraints",
    "plan_visibility",
    "plan_preference",
    "plan_density",
  ],
  anchors: ["anchors"],
  stages: ["stages"],
  templates: ["templates"],
};
type Group = keyof typeof groups;
const sections = [
  { key: "profile", title: profileSections.profile.title, icon: IdCard },
  { key: "traits", title: profileSections.traits.title, icon: Heart },
  { key: "living", title: profileSections.living.title, icon: Leaf },
  {
    key: "expression",
    title: profileSections.expression.title,
    icon: MessagesSquare,
  },
  { key: "weather", title: "日历与天气", icon: CloudSun },
] as const;
const selected = ref<(typeof sections)[number]["key"]>(
  sections.find(
    ({ key }) =>
      key === state.args.focus ||
      groups[key].some((field) => "persona-" + field === state.args.focus),
  )?.key || "profile",
);
const changedGroups = computed(() => {
  const source = draft.original.config;
  if (!source || !c.value) return new Set<Group>();
  return new Set(
    (Object.keys(groups) as Group[]).filter((name) =>
      groups[name].some(
        (k) => JSON.stringify(c.value[k]) !== JSON.stringify(source[k]),
      ),
    ),
  );
});
const groupsByTab = {
  profile: sections.map((s) => s.key),
  anchors: ["hours", "routine", "anchors"],
  stages: ["stages", "templates"],
} as const;
const collections: Record<string, string> = {
  anchors: "固定事项",
  stages: "关系阶段",
  templates: "关系预设",
};
const confirm = ref<Group>();
const importing = ref(false);
const details = ref<InstanceType<typeof PersonaDetails>>();
const pendingWeather = ref(false);
const weatherKey = ref(0);
const base = computed<Row>(() => data.value?.persona_defaults);
const profile = computed(() => ({ target: c.value, base: base.value }));
const invalid = computed(() => {
  const cfg = c.value;
  if (!cfg) return "";
  if (pendingWeather.value) return "请选择城市，或关闭角色所在地天气。";
  if (!cfg.timezone) return "请填写角色时区。";
  if (!cfg.sleep || !cfg.wake) return "请填写完整的休息与起床时间。";
  if (
    !Number.isInteger(cfg.travel_minutes) ||
    cfg.travel_minutes < 0 ||
    cfg.travel_minutes > 240
  )
    return "路程时间应为 0 到 240 分钟。";
  if (
    cfg.constraints.length > 48 ||
    cfg.constraints.some((v: string) => v.length > 120)
  )
    return "最多设置 48 个避开事项，每项不超过 120 字。";
  return "";
});
function changed(group: Group) {
  return (
    (group === "weather" && pendingWeather.value) ||
    groups[group].some(
      (k) => JSON.stringify(c.value[k]) !== JSON.stringify(base.value[k]),
    )
  );
}
function restore(group: Group) {
  if (collections[group] && confirm.value !== group) {
    confirm.value = group;
    return;
  }
  for (const k of groups[group]) c.value[k] = clone(base.value[k]);
  if (group === "weather") weatherKey.value++;
  confirm.value = undefined;
}
function days(values: number[]) {
  const sorted = [...new Set(values)].sort((a, b) => a - b);
  const key = sorted.join("");
  return key === "1234567"
    ? "每天"
    : key === "12345"
      ? "周一至周五"
      : key === "67"
        ? "周末"
        : sorted.map((v) => "周" + "一二三四五六日"[v - 1]).join("、");
}
watch(c, () => {
  weatherKey.value++;
  pendingWeather.value = false;
  confirm.value = undefined;
});
</script>
<template>
  <Feedback
    v-if="!data || !c || !base"
    :loading="loading"
    :error="error"
    @retry="reload()"
  />
  <section v-else class="stack persona">
    <header class="card profile-head">
      <div class="row profile-title">
        <RoleAvatar
          :label="worldTitle(current)"
          :account="current?.avatar_key"
        />
        <div class="grow">
          <h2>{{ c.label || worldTitle(current) }}</h2>
          <div class="row wrap identity-tags">
            <span v-if="c.birthday"><CakeSlice />{{ c.birthday }}</span>
            <span v-if="c.home"><MapPin />{{ c.home }}</span>
            <span><Clock3 />{{ c.timezone }}</span>
          </div>
        </div>
      </div>
      <div class="row profile-actions">
        <UiButton
          class="secondary"
          :disabled="current?.state !== 'active' || !!state.busy"
          @click="importing = true"
        >
          <Sparkles />从人设生成
        </UiButton>
        <UiButton class="link" @click="go('binding')"
          >平台接入<ChevronRight
        /></UiButton>
      </div>
    </header>
    <div v-rail class="segmented sections" role="group" aria-label="角色档案">
      <UiButton
        v-for="(name, k) in tabs"
        :key="k"
        :class="{ active: tab === k }"
        :aria-pressed="tab === k"
        @click="tab = k"
      >
        {{ name
        }}<i
          v-if="groupsByTab[k].some((group) => changedGroups.has(group))"
          class="changed"
          aria-label="已改动"
        />
      </UiButton>
    </div>
    <div v-show="tab === 'profile'" class="profile-content">
      <nav class="card profile-groups" aria-label="基础档案分组">
        <div v-rail class="chapter-list">
          <UiButton
            v-for="s of sections"
            :key="s.key"
            :class="{ active: selected === s.key }"
            :aria-pressed="selected === s.key"
            @click="selected = s.key"
          >
            <component :is="s.icon" />
            {{ s.title }}
            <i
              class="changed"
              aria-label="已改动"
              v-if="changedGroups.has(s.key)"
            />
          </UiButton>
          <UiButton
            class="link context-jump"
            @click="go('privacy', { focus: 'feature-chat_life_context' })"
            ><Sparkles />对话与表达</UiButton
          >
        </div>
      </nav>
      <section
        v-for="(section, name) in profileSections"
        :key="name"
        :id="name"
        v-show="name === selected"
        tabindex="-1"
        class="stack card tight unit"
      >
        <div class="row between">
          <h3 class="row">
            <component :is="sections.find((s) => s.key === name)?.icon" />{{
              section.title
            }}
          </h3>
          <ResetButton
            group
            label="恢复默认"
            :title="section.title + ' · 恢复默认设置'"
            :disabled="!changed(name)"
            @reset="restore(name)"
          />
        </div>
        <div class="fields expanded">
          <PersonaField
            v-for="key in section.keys"
            :id="'persona-' + key"
            tabindex="-1"
            :key="key"
            v-bind="profile"
            v-bind:class="{ span: profileFields[key].span }"
            :name="key"
            :title="profileFields[key].title"
            :kind="profileFields[key].kind"
            :help="profileFields[key].help"
            :placeholder="
              key === 'label'
                ? current?.persona_name
                : profileFields[key].placeholder
            "
          />
        </div>
      </section>
      <section
        v-show="selected === 'weather'"
        class="card stack tight unit"
        id="weather"
        tabindex="-1"
      >
        <div class="row between">
          <h3 class="row"><CloudSun />日历与天气</h3>
          <ResetButton
            group
            label="恢复默认"
            title="日历与天气 · 恢复默认设置"
            :disabled="!changed('weather')"
            @reset="restore('weather')"
          />
        </div>
        <div class="fields expanded">
          <PersonaField
            :target="c"
            :base="data.config"
            name="timezone"
            title="角色时区"
            restore="还原到已保存的时区"
            :placeholder="data.config.timezone"
          />
          <PersonaField
            v-bind="profile"
            name="calendar_mode"
            title="日历"
            help="节日、节气和调休信息按角色时区计算。"
            :options="{
              cn: '节日、节气与中国大陆调休',
              festivals: '仅节日与节气',
              off: '不使用节假日信息',
            }"
          />
        </div>
        <RegionPicker
          :key="weatherKey"
          v-model="c.weather_city"
          :initial="base.weather_city"
          :weather="
            data.config.weather_city === c.weather_city ? data.local?.天气 : ''
          "
          @pending="pendingWeather = $event"
        />
      </section>
    </div>
    <div
      v-if="tab === 'anchors'"
      class="schedule-settings"
      id="anchors"
      tabindex="-1"
    >
      <section
        class="card stack tight unit sleep-hours"
        id="hours"
        tabindex="-1"
      >
        <div class="row between">
          <h3 class="row">
            <Moon />日常作息<HelpTip
              label="作息时区"
              :text="
                '按角色时区 ' + c.timezone + ' 规划，结束时间较早时按次日处理。'
              "
            />
          </h3>
          <ResetButton
            group
            label="恢复默认"
            title="恢复默认休息和起床时间"
            :disabled="!changed('hours')"
            @reset="restore('hours')"
          />
        </div>
        <DayBand
          title="休息"
          :labels="['休息时间', '起床时间']"
          v-model:start="c.sleep"
          v-model:end="c.wake"
        />
        <div class="fields">
          <PersonaField
            :id="'persona-sleep'"
            tabindex="-1"
            v-bind="profile"
            name="sleep"
            title="休息时间"
            kind="time"
          />
          <PersonaField
            :id="'persona-wake'"
            tabindex="-1"
            v-bind="profile"
            name="wake"
            title="起床时间"
            kind="time"
          />
        </div>
      </section>
      <section class="card stack tight unit" id="plan-settings" tabindex="-1">
        <div class="row between">
          <h3 class="row"><CalendarRange />自动规划</h3>
          <ResetButton
            group
            label="恢复默认"
            title="自动规划 · 恢复默认设置"
            :disabled="!changed('routine')"
            @reset="restore('routine')"
          />
        </div>
        <div class="fields expanded">
          <PersonaField
            v-bind="profile"
            name="travel_minutes"
            title="预留路程（分钟）"
            kind="number"
            :max="240"
          />
          <PersonaField
            v-bind="profile"
            name="plan_visibility"
            title="新活动的可见范围"
            help="仅对新活动生效，群聊主动分享需联系授权以及群聊兴趣或限定话题，动态发布需审批。"
            :options="{
              character: '角色可在私聊中提及',
              public: '可用于群聊和公开草稿',
            }"
          />
        </div>
        <PersonaField
          v-bind="profile"
          name="constraints"
          title="规划时避开"
          kind="tags"
        />
        <PersonaField
          v-bind="profile"
          name="plan_preference"
          title="日程生成倾向"
          help="自动规划与手动生成日程时，模型会结合人设、作息、当前进展和这里的倾向安排活动。"
          kind="long"
        />
        <PersonaField
          v-bind="profile"
          name="plan_density"
          title="日程安排密度"
          help="根据角色的清醒时段决定日常活动的疏密程度。"
          :options="{ relaxed: '舒缓', balanced: '均衡', full: '充实' }"
        />
        <UiButton
          class="link"
          @click="go('privacy', { focus: 'feature-planner' })"
        >
          管理自动规划与日记<ChevronRight />
        </UiButton>
      </section>
      <section class="card stack tight unit" id="fixed-items" tabindex="-1">
        <div class="row between wrap">
          <h3 class="row"><CalendarDays />固定事项 · {{ c.anchors.length }}</h3>
          <div class="row">
            <ResetButton
              group
              label="恢复默认"
              title="恢复默认固定事项"
              :disabled="!changed('anchors')"
              @reset="restore('anchors')"
            />
            <UiButton
              class="secondary"
              :disabled="c.anchors.length >= 36"
              @click="details?.open('anchors')"
            >
              <Plus />添加事项
            </UiButton>
          </div>
        </div>
        <p v-if="!c.anchors.length" class="empty-hours">
          在这里添加上课、通勤等每周重复的安排。
        </p>
        <UiButton
          v-for="(a, i) in c.anchors"
          :key="i"
          class="item"
          @click="details?.open('anchors', Number(i))"
        >
          <span class="glyph"><CalendarDays /></span>
          <span class="item-copy">
            <b>{{ a.title }}</b>
            <small
              >{{ days(a.days)
              }}{{ a.location ? " · " + a.location : "" }}</small
            >
          </span>
          <span class="date"
            ><Clock3 />{{ a.start }} – {{ a.start > a.end ? "次日 " : ""
            }}{{ a.end }}</span
          >
          <PencilLine />
        </UiButton>
      </section>
    </div>
    <div v-if="tab === 'stages'" class="stage-settings">
      <section id="stages" class="card stack tight unit" tabindex="-1">
        <div class="row between wrap">
          <h3 class="row">
            <BookHeart />关系阶段<HelpTip
              label="关系阶段说明"
              text="熟悉、信任和共同经历决定关系分值。调整阶段边界时会同步更新相邻范围。"
            />
          </h3>
          <ResetButton
            group
            label="恢复默认"
            title="恢复默认关系阶段"
            :disabled="!changed('stages')"
            @reset="restore('stages')"
          />
        </div>
        <div class="bands" aria-hidden="true">
          <span
            v-for="s in c.stages"
            :key="s.key"
            :style="{ flexGrow: s.end - s.start + 1 }"
          />
        </div>
        <UiButton
          v-for="(s, i) in c.stages"
          :key="s.key"
          class="item stage"
          @click="details?.open('stages', Number(i))"
        >
          <span class="score">{{ s.start }} – {{ s.end }}</span>
          <span class="item-copy">
            <b>{{ s.name }}</b>
            <small v-if="s.style || s.initiative" class="clamp">{{
              s.style || "主动性 · " + s.initiative
            }}</small>
          </span>
          <PencilLine />
        </UiButton>
        <UiButton
          class="secondary"
          @click="details?.open('stages')"
          :disabled="c.stages.length >= 20 || c.stages.at(-1).start >= 100"
        >
          <Plus />拆分最后一个阶段
        </UiButton>
      </section>
      <section id="templates" class="card stack tight unit" tabindex="-1">
        <div class="row between wrap">
          <h3 class="row">
            <Drama />关系预设<HelpTip
              label="关系预设说明"
              text="在用户与群聊的关系页选择预设，应用熟悉、信任和共同经历的初始值。"
            />
          </h3>
          <div class="row">
            <ResetButton
              group
              label="恢复默认"
              title="恢复默认关系预设"
              :disabled="!changed('templates')"
              @reset="restore('templates')"
            />
            <UiButton
              class="secondary"
              :disabled="Object.keys(c.templates).length >= 24"
              @click="details?.open('templates')"
            >
              <Plus />添加预设
            </UiButton>
          </div>
        </div>
        <UiButton
          class="item"
          v-for="(t, k) in c.templates"
          :key="k"
          @click="details?.open('templates', String(k))"
        >
          <span class="item-copy">
            <b>{{ k }}</b>
            <small
              >熟悉 {{ t.familiarity }} · 信任 {{ t.trust }} · 共同经历
              {{ t.shared }}{{ t.locked ? " · 已锁定" : "" }}</small
            >
          </span>
          <PencilLine />
        </UiButton>
      </section>
    </div>
    <p role="alert" class="danger-text" v-if="invalid">{{ invalid }}</p>
    <DraftActions
      :draft="draft"
      :revision="data.revision"
      :invalid="!!invalid"
      @save="save"
      @reset="reset()"
    />
    <PersonaDetails
      ref="details"
      :config="c"
      :defaults="base"
      :saved="data.config"
    />
    <PersonaImport
      v-if="importing"
      kind="profile"
      :profile="c"
      :defaults="base"
      :preference="c.profile_preference"
      @close="importing = false"
      @apply="Object.assign(c, $event)"
    />
    <Sheet
      v-if="confirm"
      center
      :title="'恢复默认' + collections[confirm]"
      @close="confirm = undefined"
    >
      <p>
        {{
          confirm === "stages"
            ? "将当前关系阶段替换为默认阶段。"
            : "将清空当前自定义的" + collections[confirm] + "。"
        }}保存角色档案后生效。
      </p>
      <template #footer>
        <UiButton class="secondary" @click="confirm = undefined">取消</UiButton>
        <UiButton class="destructive" @click="restore(confirm)">
          恢复到草稿
        </UiButton>
      </template>
    </Sheet>
  </section>
</template>
<style scoped>
.persona {
  gap: var(--gap);
  container: persona / inline-size;
}
.profile-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
  padding: 19px var(--pad);
  background: linear-gradient(
    102deg,
    color-mix(in srgb, var(--tint) 76%, var(--surface)),
    var(--surface) 68%,
    color-mix(in srgb, var(--cream) 36%, var(--surface))
  );
}
.profile-head .profile-title {
  flex: 1;
  gap: 15px;
  min-width: min(270px, 100%);
}
.profile-title .avatar {
  width: 62px;
  height: 62px;
  border: 3px solid var(--surface);
  box-shadow: 0 3px 9px #95134c10;
}
.profile-title h2 {
  font-size: 21px;
  line-height: 1.35;
}
.identity-tags {
  gap: 4px 12px;
  margin-top: 5px;
  color: var(--muted);
}
.identity-tags span {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.identity-tags svg {
  width: 15px;
  height: 15px;
  color: var(--brand);
}
.sections {
  align-self: center;
  display: flex;
  width: min(100%, 615px);
  border: 1px solid var(--line);
  background: color-mix(in srgb, var(--surface) 58%, var(--subtle));
  gap: 4px;
  padding: 5px;
  --paint: var(--tint);
}
.sections button {
  flex: 1;
  padding-block: 9px;
  white-space: nowrap;
  gap: 6px;
}
.sections.ui-rail[data-marked]::before {
  box-shadow: none;
}
.changed {
  background: var(--brand);
  border-radius: 50%;
  width: 6px;
  height: 6px;
  flex: none;
}
.profile-content {
  display: grid;
  grid-template-columns: clamp(208px, 23%, 255px) minmax(0, 1fr);
  align-items: start;
  gap: var(--gap);
}
.profile-groups {
  position: sticky;
  top: calc(var(--mast-height) + 14px);
  padding: 14px;
}
.chapter-list {
  display: grid;
  gap: 6px;
  --paint: var(--tint);
  --rail-shadow: none;
}
.chapter-list button {
  color: var(--muted);
  padding: 12px 15px;
  border-radius: 999px;
  gap: 11px;
  justify-content: flex-start;
  min-height: 45px;
  text-align: left;
}
.chapter-list button:hover {
  background: var(--subtle);
  color: var(--brand);
}
.chapter-list button.active {
  color: var(--brand);
  font-weight: 650;
}
.chapter-list .changed {
  margin-left: auto;
}
.schedule-settings,
.stage-settings {
  display: grid;
  gap: var(--gap);
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: start;
}
#plan-settings {
  grid-column: 2;
  grid-row: 1 / span 2;
}
#fixed-items {
  grid-row: 2;
  grid-column: 1;
}
.empty-hours {
  font-size: 13px;
  text-align: center;
  padding: 22px 16px;
  background: var(--subtle);
  border-radius: 16px;
  color: var(--muted);
}
.unit.tight.stack {
  gap: 17px;
  animation: ui-arrive 0.29s var(--ease-smooth);
}
.unit h3 {
  font-size: 17px;
  gap: 8px;
}
.unit h3 > .lucide {
  color: var(--brand);
  width: 19px;
  height: 19px;
}
.unit > .row:first-child {
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}
.unit .fields {
  gap: 18px;
}
.unit > .link {
  margin-left: auto;
}
.unit .persona-field {
  border-radius: 12px;
}
.unit:focus {
  outline: none;
}
.chapter-list .context-jump {
  color: var(--brand);
}
.profile-head .profile-actions {
  gap: 14px;
}
.unit:focus-visible,
.persona-field:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: 4px;
}
@container persona (width < 900px) {
  .schedule-settings,
  .stage-settings {
    grid-template-columns: minmax(0, 1fr);
  }
  #plan-settings,
  #fixed-items {
    grid-column: 1;
    grid-row: auto;
  }
  .profile-content {
    grid-template-columns: 190px minmax(0, 1fr);
  }
  .profile-groups {
    padding: 12px;
  }
  .chapter-list button {
    padding-inline: 11px;
  }
}
@container persona (width < 740px) {
  .profile-content {
    grid-template-columns: 1fr;
  }
  .chapter-list {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 4px;
  }
  .profile-groups {
    padding: 7px;
    position: static;
  }
  .chapter-list button {
    justify-content: center;
    min-height: 36px;
    font-size: 13px;
    padding: 6px 3px;
    gap: 5px;
    white-space: nowrap;
  }
  .chapter-list button svg {
    width: 15px;
    height: 15px;
  }
  .chapter-list .changed {
    margin: 0;
  }
}
@container persona (width < 565px) {
  .profile-head {
    padding: 16px;
    gap: 12px;
  }
  .profile-title .avatar {
    width: 53px;
    height: 53px;
  }
  .profile-head .profile-actions {
    width: 100%;
    justify-content: space-between;
  }
  .profile-head .profile-actions button {
    font-size: 13px;
    min-height: 36px;
    padding: 6px 13px;
  }
  .unit.tight.stack {
    gap: 15px;
  }
  .unit .fields {
    gap: 14px;
  }
  .unit h3 {
    font-size: 16px;
  }
  .unit > .row:first-child {
    padding-bottom: 11px;
  }
  .profile-title h2 {
    font-size: 19px;
  }
}
@container persona (width < 413px) {
  .chapter-list button {
    font-size: 12px;
    gap: 4px;
  }
  .chapter-list button svg {
    display: none;
  }
  .sections button {
    min-height: 35px;
  }
  .sections {
    padding: 3px;
    gap: 1px;
  }
  .profile-title .avatar {
    width: 47px;
    height: 47px;
  }
}
.span {
  grid-column: 1/-1;
}
.item {
  display: flex;
  gap: 12px;
  align-items: center;
  text-align: left;
  padding: 14px;
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: 14px;
}
.item:hover,
.item:focus-visible {
  background: var(--hover);
  border-color: var(--focus);
}
.item > svg,
.date svg {
  width: 16px;
  height: 16px;
  color: var(--muted);
  flex: none;
}
.glyph,
.score {
  display: grid;
  place-items: center;
  background: var(--soft);
  color: var(--accent);
  border-radius: 10px;
  flex: none;
  height: 38px;
  min-width: 38px;
}
.glyph svg {
  width: 18px;
}
.score {
  min-width: 82px;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}
.item-copy {
  display: grid;
  gap: 4px;
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
}
.item-copy b {
  font-size: 15px;
  font-weight: 570;
}
.item-copy small {
  font-size: 13px;
  line-height: 1.5;
}
.date {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.bands {
  display: flex;
  gap: 3px;
  padding-block: 5px;
}
.bands span {
  display: block;
  height: 9px;
  border-radius: 8px;
  background: var(--accent);
  opacity: 0.7;
}
.bands span:nth-child(2n) {
  background: var(--ok);
}
.bands span:nth-child(3n) {
  background: var(--orange);
}
@container persona (max-width:490px) {
  .fields.expanded {
    grid-template-columns: minmax(0, 1fr);
  }
  .sections button {
    font-size: 13px;
    padding-inline: 5px;
  }
  .sections button:nth-child(2) {
    flex: 1.6;
  }
  .sections button:last-child {
    flex: 1.25;
  }
  .item {
    padding: 12px;
    gap: 9px;
  }
  .item:has(.date) {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
  }
  .item .glyph {
    grid-row: 1/3;
  }
  .item:has(.date) > svg {
    grid-column: 3;
    grid-row: 1/3;
  }
  .date {
    grid-column: 2;
  }
}
@container persona (max-width:325px) {
  .sections {
    gap: 0;
  }
  .sections button {
    padding-inline: 2px;
    font-size: 12px;
    white-space: normal;
  }
}
</style>
