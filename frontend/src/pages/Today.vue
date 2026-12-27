<script setup lang="ts">
import PlatformSummary from "../components/PlatformSummary.vue";
import { computed, onBeforeUnmount, watch } from "vue";
import {
  Users,
  Tag,
  ChevronRight,
  ArrowRight,
  Clock,
  Sparkles,
  CalendarDays,
  BookOpenText,
  MessagesSquare,
  ListChecks,
  MessageCircle,
  Heart,
  Leaf,
  Smile,
} from "@lucide/vue";
import {
  api,
  current,
  state,
  useLoad,
  go,
  day,
  time,
  when,
  paused,
  deliveryScope,
  deliveryStatus,
  snapshot,
  type Row,
} from "../state";
import AudienceLabel from "../components/AudienceLabel.vue";
import ActivityTimeline from "../components/ActivityTimeline.vue";
import Art from "../components/Art.vue";
import Avatar from "../components/Avatar.vue";
import Thumb from "../components/Thumb.vue";
import Feedback from "../components/Feedback.vue";
import DecisionTrace from "../components/DecisionTrace.vue";
const {
  data: d,
  loading,
  error,
  reload,
} = useLoad(() => api("today", {}, true));
watch(d, (v) => {
  if (!v) return;
  state.pending = v.pending;
  state.recentScope = snapshot();
  state.recentPeople = v.contacts;
});
const now = computed(() => d.value?.current);
const next = computed(() => d.value?.next);
const hero = computed(
  () =>
    now.value ||
    d.value?.activities.find(
      (i: Row) => i.start > state.clock && i.status === "planned",
    ) ||
    d.value?.activities.findLast((i: Row) => i.status === "finished"),
);
const hint = computed(() => {
  if (!hero.value)
    return (
      d.value?.project?.follow ||
      d.value?.project?.goal ||
      (d.value?.state.resting
        ? "预计起床 · " + d.value?.wake
        : "今日作息 " + d.value?.wake + " – " + d.value?.sleep)
    );
  const item = hero.value;
  if (item.status === "finished")
    return item.facts || time(item.start) + " – " + time(item.end);
  return (
    [now.value ? "" : item.location, item.topic, item.outfit]
      .filter(Boolean)
      .slice(0, 2)
      .join(" · ") ||
    time(item.start) + " – " + time(item.end) + "  ·  " + d.value?.state.mood
  );
});
const schedule = computed(() => {
  const all = (d.value?.activities as Row[]) || [];
  if (all.length < 6) return all;
  let i = all.findIndex((x) => x.end > state.clock);
  if (i === -1) i = all.length - 1;
  return all.slice(
    Math.max(0, Math.min(i - 2, all.length - 5)),
    Math.max(5, i + 3),
  );
});
const planning = computed(() => {
  const x = d.value!.planning;
  if (state.host.model_guard) return ["额外模型调用已暂停", "runtime"];
  if (!state.host.preferences.auto_plan)
    return ["开启自动生成日程", "defaults"];
  if (!x.explicit) return ["开启角色自动生成日程", "privacy"];
  if (x.latest?.state === "failed")
    return [x.latest.reason || "日程生成失败，查看模型设置", "models"];
  if (["running", "ready"].includes(x.latest?.state))
    return ["正在生成日程", "calendar"];
  if (x.next) return ["下次生成 · " + when(x.next), "calendar"];
  return ["按角色时区每日零点生成", "calendar"];
});
function eventLink(item: Row) {
  if (item?.fixed) go("persona", { focus: "anchors" });
  else
    go(
      "calendar",
      item ? { id: item.id, date: day(item.start) } : { new: true },
    );
}
function refresh() {
  if (!document.hidden) reload(true);
}
const timer = window.setInterval(refresh, 60000);
document.addEventListener("visibilitychange", refresh);
onBeforeUnmount(() => {
  clearInterval(timer);
  document.removeEventListener("visibilitychange", refresh);
});
</script>
<template>
  <Feedback v-if="!d" :loading="loading" :error="error" @retry="reload" />
  <div v-else class="home-columns">
    <div v-if="error" class="callout bad">
      {{ error }} <UiButton class="link" @click="reload(true)">重试</UiButton>
    </div>
    <PlatformSummary v-if="current?.enabled_platforms?.length === 0" compact />
    <section class="hero" :class="{ ongoing: !!now }">
      <div class="hero-body">
        <div class="hero-summary">
          <div class="eyebrow">
            <i class="dot brand" />{{
              now
                ? "进行中"
                : hero
                  ? hero.status === "finished"
                    ? "刚刚完成"
                    : "接下来"
                  : "今天 · " + d.state.mood
            }}<time v-if="now">{{ time(now.start) }} – {{ time(now.end) }}</time
            ><span v-if="now?.location"> · {{ now.location }}</span>
          </div>
          <h2>
            {{
              hero?.title ||
              d.project?.title ||
              (d.state.resting ? "到了休息时间" : "自由活动")
            }}
          </h2>
          <p :title="hint">{{ hint }}</p>
        </div>
        <div class="vitals">
          <span><Smile />{{ d.state.resting ? "休息中" : d.state.mood }}</span>
          <span><Leaf />精力 {{ d.state.energy }}%</span>
          <span><Heart />交流意愿 {{ d.state.social }}</span>
        </div>
        <UiButton
          class="hero-button primary"
          @click="
            d.art
              ? go('works', { id: d.art.id })
              : hero
                ? eventLink(hero)
                : go('calendar', { project: d.project?.id })
          "
        >
          {{
            d.art
              ? "查看作品"
              : hero
                ? "查看日程"
                : d.project
                  ? "查看项目"
                  : "查看日程与兴趣"
          }}<ArrowRight />
        </UiButton>
      </div>
      <Thumb v-if="d.art" class="hero-image" v-bind="d.art" /><Art v-else />
    </section>
    <section class="card schedule">
      <div class="section-head">
        <h2 class="row"><CalendarDays />今日日程</h2>
        <UiButton class="link" @click="go('calendar')"
          >全部日程<ChevronRight
        /></UiButton>
      </div>
      <ActivityTimeline
        v-if="schedule.length"
        compact
        :items="schedule"
        @select="eventLink"
      />
      <Feedback v-else empty="今天还没有安排">
        <UiButton class="secondary" @click="go('calendar', { new: true })"
          ><CalendarDays />新建日程</UiButton
        >
      </Feedback>
      <UiButton
        class="plan-link"
        @click="
          go(
            planning[1],
            planning[1] === 'defaults'
              ? { focus: 'auto-plan' }
              : planning[1] === 'privacy'
                ? { focus: 'feature-planner' }
                : {},
          )
        "
      >
        <Clock /><span class="grow">{{ planning[0] }}</span
        ><ChevronRight />
      </UiButton>
    </section>
    <aside class="home-tasks" aria-label="主动消息与待审内容">
      <section class="card home-outreach">
        <div class="section-head">
          <h2 class="row"><MessageCircle />主动消息</h2>
          <UiButton class="link" @click="go('outreach')"
            >查看安排<ChevronRight
          /></UiButton>
        </div>
        <UiButton
          v-if="next"
          class="next-note"
          @click="go('outreach', { id: next.id })"
          title="查看本次安排"
        >
          <Avatar :label="next.label" :group="next.kind.startsWith('group')" />
          <span class="next-content">
            <span class="row between wrap">
              <strong class="truncate">{{ next.label }}</strong>
              <small
                ><Clock />{{ when(next.starts_at, next.timezone) }} –
                {{
                  day(next.starts_at, next.timezone) ===
                  day(next.expires_at, next.timezone)
                    ? time(next.expires_at, next.timezone)
                    : when(next.expires_at, next.timezone)
                }}</small
              >
            </span>
            <span class="clamp">{{ next.topic }}</span>
            <small v-if="!next.decision.allowed" class="warm-text">{{
              next.decision.message
            }}</small>
          </span>
        </UiButton>
        <div v-else class="idle-note">
          <p>
            {{
              d.delivery
                ? "还没有待发送的安排"
                : "开启主动消息后，可以在这里查看下一条安排。"
            }}
          </p>
          <UiButton
            v-if="d.delivery && !state.host.guard"
            class="link"
            @click="state.newPlan = true"
            >新建安排<ArrowRight
          /></UiButton>
        </div>
        <div class="review-state row wrap between">
          <UiButton
            class="run-state"
            @click="
              state.host.guard || !state.host.enabled
                ? go('runtime')
                : deliveryStatus === '选择平台'
                  ? go('platforms')
                  : paused || deliveryStatus === '部分暂停'
                    ? (state.pause = true)
                    : go('policy', deliveryScope)
            "
          >
            <i
              class="dot"
              :class="
                deliveryStatus === '运行中' || deliveryStatus === '部分开启'
                  ? 'good'
                  : 'warm'
              "
            />
            {{
              state.host.guard || !state.host.enabled
                ? "查看运行设置"
                : deliveryStatus === "未启用"
                  ? "设置主动消息"
                  : deliveryStatus
            }}<ChevronRight />
          </UiButton>
          <small>{{ d.pending }} 条待处理 · {{ d.promises }} 个约定</small>
        </div>
      </section>
      <section v-if="d.study" class="card study-today">
        <div class="section-head">
          <h2 class="row"><BookOpenText />表达与黑话</h2>
          <UiButton
            class="link"
            @click="go('learn', d.study.pending ? { status: 'pending' } : {})"
          >
            {{ d.study.pending ? "去审核" : "学习管理" }}<ChevronRight />
          </UiButton>
        </div>
        <div class="language-overview">
          <UiButton
            @click="go('learn', { kind: 'expression', status: 'pending' })"
            ><MessagesSquare /><span>表达待审</span
            ><strong>{{ d.study.pending_expression }}</strong></UiButton
          >
          <UiButton @click="go('learn', { kind: 'jargon', status: 'pending' })"
            ><Tag /><span>黑话待审</span
            ><strong>{{ d.study.pending_jargon }}</strong></UiButton
          >
        </div>
        <div class="review-state row between wrap">
          <small
            ><i :class="['dot', d.study.enabled ? 'good' : 'warm']" />{{
              !d.study.enabled
                ? "学习关闭"
                : d.study.review === "model"
                  ? "模型审核"
                  : "人工审核"
            }}</small
          >
          <small
            >{{ d.study.active }} 条已通过 · 参考 {{ d.study.hits }} 次</small
          >
        </div>
      </section>
    </aside>
    <div
      class="day-note"
      v-if="
        d.project ||
        d.local?.角色生日 ||
        d.local?.节日 ||
        d.local?.日历 ||
        d.local?.天气
      "
    >
      <UiButton
        v-if="d.project"
        class="ongoing-project"
        @click="go('calendar', { project: d.project.id })"
      >
        <span class="row"
          ><Sparkles /><strong class="truncate">{{ d.project.title }}</strong
          ><small>{{ d.project.progress ?? 0 }}%</small></span
        >
        <progress
          :value="d.project.progress ?? 0"
          max="100"
          aria-label="项目进度"
        />
        <small v-if="d.project.follow || d.project.goal" class="clamp">{{
          d.project.follow || d.project.goal
        }}</small>
      </UiButton>

      <span v-if="d.local" class="season">{{
        [d.local.角色生日, d.local.节日, d.local.日历, d.local.天气]
          .filter(Boolean)
          .join(" · ")
      }}</span>
    </div>
    <section class="card home-contacts">
      <div class="section-head">
        <h2 class="row"><Users />用户与群聊</h2>
        <UiButton class="link" @click="go('people')"
          >查看全部<ChevronRight
        /></UiButton>
      </div>
      <small
        >{{ d.counts.users }} 位用户 · {{ d.counts.groups }} 个群聊 · 今天联系过
        {{ d.counts.today }} 个会话</small
      >
      <div class="short-list">
        <UiButton
          v-for="x in d.contacts"
          :key="x.id"
          class="row contact"
          @click="go('people', { id: x.id, adapter: x.adapter })"
        >
          <AudienceLabel :person="x" /><ChevronRight />
        </UiButton>
        <UiButton
          v-if="!d.contacts.length"
          class="secondary"
          @click="go('binding')"
          >查看平台接入</UiButton
        >
      </div>
    </section>
    <section v-if="d.decisions.length" class="card recent">
      <div class="section-head">
        <h2 class="row"><ListChecks />最近的决定</h2>
        <UiButton class="link" @click="go('decisions')">全部记录</UiButton>
      </div>
      <DecisionTrace
        v-if="d.decisions.length"
        :items="d.decisions.slice(0, schedule.length >= 5 && d.project ? 4 : 3)"
        short
      />
    </section>
  </div>
</template>
<style scoped>
.vitals {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 15px;
}
.vitals span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 999px;
  font-weight: 530;
  font-size: 13px;
  color: var(--ink);
  background: color-mix(in srgb, var(--surface) 78%, transparent);
  border: 1px solid color-mix(in srgb, var(--surface) 55%, transparent);
}
.vitals svg {
  width: 15px;
  height: 15px;
  color: var(--orange);
}
.vitals span:nth-child(2) svg {
  color: var(--ok);
}
.vitals span:nth-child(3) svg {
  color: var(--accent);
}
@media (max-width: 600px) {
  .vitals {
    gap: 5px;
    width: 100%;
    grid-column: 1/-1;
    max-width: 100%;
    margin-top: 14px;
  }
  .vitals span {
    font-size: 12px;
    padding: 4px 8px;
  }
  .vitals svg {
    width: 13px;
    height: 13px;
  }
}

.ongoing-project strong {
  color: var(--ink);
  flex: 1;
}
.ongoing-project progress {
  width: 100%;
  height: 5px;
  accent-color: var(--accent);
  background: var(--line);
  border-radius: 6px;
  overflow: hidden;
}
progress::-webkit-progress-bar {
  background: var(--line);
}
progress::-webkit-progress-value {
  background: var(--solid);
  border-radius: 5px;
}

.home-columns {
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1.06fr) minmax(0, 1fr);
}
.home-columns > *,
.home-tasks > * {
  min-width: 0;
}
.home-columns > :is(.hero, .day-note, .callout) {
  grid-column: 1/-1;
}
.home-columns :is(.hero, .schedule, .recent) {
  margin: 0;
  width: 100%;
}
.home-columns .card {
  padding: clamp(18px, 1.75vw, 26px);
}
.home-columns .section-head h2 {
  gap: 10px;
  font-size: 18px;
}
.home-columns .section-head .link {
  color: var(--muted);
  font-size: 13px;
  gap: 4px;
}
.home-columns .section-head .link:hover {
  color: var(--brand);
}
.home-columns h2 > svg {
  width: 34px;
  height: 34px;
  border-radius: 12px;
  padding: 8px;
  background: var(--tint);
  color: var(--brand);
}
.home-contacts h2 > svg {
  background: var(--mint);
  color: var(--ok);
}
.home-outreach h2 > svg {
  background: var(--sky-bg);
  color: var(--sky);
}
.study-today h2 > svg {
  background: var(--peach);
  color: var(--orange);
}
.recent h2 > svg {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.schedule {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.home-tasks {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--gap);
}
.home-outreach,
.study-today {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
}
.home-outreach {
  flex: 1;
}
.next-note {
  display: flex;
  align-items: flex-start;
  justify-content: flex-start;
  gap: 12px;
  border-radius: 16px;
  width: calc(100% + 14px);
  text-align: left;
  margin: -4px -7px;
  padding: 8px 7px;
  color: var(--ink);
}
.next-note:hover,
.contact:hover {
  background: var(--subtle);
}
.next-note .avatar {
  width: 39px;
  height: 39px;
}
.next-content {
  display: grid;
  gap: 6px;
  flex: 1;
  min-width: 0;
}
.next-content strong {
  font-size: 15px;
}
.next-content .row {
  gap: 4px;
}
.next-content small {
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.next-content small svg,
.run-state svg {
  width: 14px;
  height: 14px;
}
.next-content .clamp {
  font-size: 14px;
  color: var(--muted);
  line-height: 1.65;
}

.idle-note {
  display: flex;
  min-height: 50px;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: space-between;
}
.review-state {
  color: var(--muted);
  gap: 6px;
}
.review-state small,
.run-state {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  color: var(--muted);
}
.run-state {
  border-radius: 12px;
  min-height: 30px;
  margin: -5px 0;
}
.run-state:hover,
.plan-link:hover {
  color: var(--brand);
}
.language-overview {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.language-overview button {
  min-width: 0;
  background: var(--tint);
  color: var(--brand);
  padding: 14px 16px;
  gap: 8px;
  border-radius: 16px;
  font-weight: 550;
  font-size: 14px;
  min-height: 62px;
  justify-content: flex-start;
}
.language-overview strong {
  color: inherit;
  font-size: 23px;
  font-weight: 700;
  margin-left: auto;
}
.language-overview button:nth-child(2) {
  background: var(--lilac-bg);
  color: var(--lilac);
}
.language-overview button:hover {
  box-shadow: inset 0 0 0 1px currentColor;
}
.plan-link {
  width: 100%;
  display: flex;
  justify-content: flex-start;
  align-items: center;
  text-align: left;
  min-height: 33px;
  margin-top: 8px;
  font-size: 13px;
  color: var(--muted);
  border-radius: 9px;
}
.plan-link svg,
.contact > svg {
  width: 15px;
  height: 15px;
  color: var(--muted);
}
.day-note {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 2px 0;
  flex-wrap: wrap;
}
.season {
  color: var(--muted);
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 9px;
}
.ongoing-project {
  flex: 1;
  min-width: min(320px, 100%);
  display: flex;
  justify-content: flex-start;
  flex-wrap: wrap;
  gap: 8px 16px;
  text-align: left;
  color: var(--brand);
  border-radius: 16px;
  min-height: 48px;
  padding: 10px 17px;
  background: var(--surface);
  border: 1px solid var(--line);
}
.ongoing-project:hover {
  background: var(--subtle);
}
.ongoing-project .row {
  min-width: 0;
  max-width: 100%;
  gap: 8px;
}
.ongoing-project progress {
  width: clamp(70px, 12vw, 180px);
}
.home-contacts > small {
  display: block;
  margin: 10px 0;
}
.short-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(170px, 100%), 1fr));
  gap: 4px;
  min-width: 0;
}
.contact {
  min-width: 0;
  min-height: 54px;
  border-radius: 13px;
  justify-content: flex-start;
  padding: 9px;
  text-align: left;
}
.contact :deep(small) {
  display: block;
  font-size: 12px;
}
@media (max-width: 1200px) {
  .language-overview button {
    padding: 10px;
    gap: 6px;
    font-size: 13px;
  }
  .language-overview strong {
    font-size: 20px;
  }
  .home-columns .card {
    padding: 18px;
  }
}
@media (max-width: 960px) and (min-width: 761px) {
  .home-columns {
    grid-template-columns: minmax(0, 1.02fr) minmax(0, 1fr);
  }
  .home-columns .card {
    padding: 14px;
  }
  .home-columns .section-head h2 {
    font-size: 16px;
    gap: 7px;
  }
  .language-overview svg {
    display: none;
  }
  .review-state small {
    font-size: 11px;
  }
  .home-columns .section-head .link {
    font-size: 12px;
  }
}
@media (max-width: 760px) {
  .home-columns {
    grid-template-columns: minmax(0, 1fr);
  }
  .home-columns .section-head h2 {
    font-size: 17px;
  }
  .day-note {
    gap: 12px;
  }
  .home-outreach,
  .study-today {
    gap: 16px;
  }
  .language-overview button {
    min-height: 54px;
  }
  .review-state small,
  .run-state {
    font-size: 12px;
  }
}
@media (max-width: 600px) {
  .vitals {
    grid-row: 2;
    grid-column: 1/-1;
    margin: 4px 0 0;
    gap: 6px;
  }
  .vitals span {
    font-size: 12px;
    padding: 4px 8px;
  }
}
@media (max-width: 370px) {
  .language-overview svg {
    display: none;
  }
  .language-overview button {
    padding: 10px;
  }
  .vitals span {
    padding: 4px 6px;
  }
  .home-columns .card {
    padding: 15px;
  }
}
</style>
