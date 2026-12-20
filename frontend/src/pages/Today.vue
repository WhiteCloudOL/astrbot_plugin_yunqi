<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from "vue";
import {
  Users,
  ChevronRight,
  ArrowRight,
  Clock,
  Sparkles,
  CalendarDays,
  BookOpenText,
  MessagesSquare,
  ListChecks,
  Lightbulb,
  MessageCircle,
} from "@lucide/vue";
import {
  api,
  state,
  useLoad,
  go,
  day,
  time,
  when,
  paused,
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
  if (v) state.pending = v.pending;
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
    <div class="stack">
      <div v-if="error" class="callout bad">
        {{ error }} <button class="link" @click="reload(true)">重试</button>
      </div>
      <section class="hero">
        <div class="hero-body">
          <div class="eyebrow">
            <i class="dot brand" />{{
              now
                ? "进行中"
                : hero
                  ? hero.status === "finished"
                    ? "刚刚完成"
                    : "接下来"
                  : "今天 · " + d.state.mood
            }}<span v-if="now?.location"> / {{ now.location }}</span>
          </div>
          <h2>
            {{
              hero?.title ||
              d.project?.title ||
              (d.state.resting ? "到了休息时间" : "自由活动")
            }}
          </h2>
          <p>{{ hint }}</p>
          <p
            v-if="
              d.local?.角色生日 ||
              d.local?.节日 ||
              d.local?.日历 ||
              d.local?.天气
            "
            class="season"
          >
            {{
              [d.local.角色生日, d.local.节日, d.local.日历, d.local.天气]
                .filter(Boolean)
                .join(" · ")
            }}
          </p>
          <button
            class="hero-button"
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
          </button>
          <small class="vitals"
            >{{ d.state.resting ? "休息中" : d.state.mood }} · 精力
            {{ d.state.energy }} · 交流意愿 {{ d.state.social }}</small
          >
        </div>
        <Thumb v-if="d.art" class="hero-image" v-bind="d.art" /><Art
          v-else
          :title="hero?.title"
        />
      </section>
      <section v-if="d.study" class="card study-today">
        <div class="section-head">
          <h2 class="row"><BookOpenText />表达与黑话</h2>
          <button class="link" @click="go('learn')">
            学习管理<ChevronRight />
          </button>
        </div>
        <div class="language-overview">
          <button @click="go('learn', { kind: 'expression' })">
            <MessagesSquare /><span>表达</span
            ><strong>{{ d.study.expression }}</strong>
          </button>
          <button @click="go('learn', { kind: 'jargon' })">
            <Lightbulb /><span>黑话</span><strong>{{ d.study.jargon }}</strong>
          </button>
          <button
            :class="{ pending: d.study.pending }"
            @click="go('learn', { status: 'pending' })"
          >
            <ListChecks /><span>待审核</span
            ><strong>{{ d.study.pending }}</strong>
          </button>
        </div>
        <div class="row between wrap review-state">
          <small
            ><i :class="['dot', d.study.enabled ? 'good' : '']" />{{
              !d.study.enabled
                ? "自动学习已关闭"
                : d.study.review === "model"
                  ? "模型审核"
                  : "人工审核"
            }}</small
          >
          <button
            class="link"
            v-if="d.study.pending"
            @click="go('learn', { status: 'pending' })"
          >
            去审核<ArrowRight />
          </button>
          <small v-else
            >{{ d.study.active }} 条已通过 · 参考 {{ d.study.hits }} 次</small
          >
        </div>
      </section>
      <section class="card schedule">
        <div class="section-head">
          <h2>今日日程</h2>
          <button class="link" @click="go('calendar')">
            完整日程<ChevronRight />
          </button>
        </div>
        <button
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
        </button>
        <ActivityTimeline
          v-if="schedule.length"
          :items="schedule"
          @select="eventLink"
        />
        <Feedback v-else empty="今天还没有安排"
          ><button class="secondary" @click="go('calendar', { new: true })">
            <CalendarDays />新建日程
          </button></Feedback
        >
        <button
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
        </button>
      </section>
    </div>
    <aside class="stack">
      <section class="card stack home-outreach">
        <div class="section-head">
          <h2 class="row"><MessageCircle />主动消息</h2>
          <button class="link" @click="go('policy', { focus: 'delivery' })">
            {{
              state.host.guard || paused
                ? "已暂停"
                : d.delivery
                  ? "已开启"
                  : "未开启"
            }}
            <ChevronRight />
          </button>
        </div>
        <div v-if="next" class="softbox stack tight">
          <div class="row">
            <Avatar
              :label="next.label"
              :group="next.kind.startsWith('group')"
            />
            <div class="grow">
              <strong>{{ next.label }}</strong>
              <p class="clamp">{{ next.topic }}</p>
            </div>
          </div>
          <small
            >{{ when(next.starts_at, next.timezone) }} –
            {{
              day(next.starts_at, next.timezone) ===
              day(next.expires_at, next.timezone)
                ? time(next.expires_at, next.timezone)
                : when(next.expires_at, next.timezone)
            }}</small
          >
          <small v-if="!next.decision.allowed">{{
            next.decision.message
          }}</small>
        </div>
        <div class="metrics">
          <div>
            <b>{{ d.pending }}</b><small>待处理</small>
          </div>
          <div>
            <b>{{ d.promises }}</b><small>约定</small>
          </div>
          <div>
            <b>{{ d.counts.today }}</b><small>今日会话</small>
          </div>
        </div>
        <button
          v-if="state.host.guard"
          class="secondary full"
          @click="go('runtime')"
        >
          查看运行设置<ArrowRight />
        </button>
        <button
          v-else-if="!d.delivery"
          class="primary full"
          @click="go('policy', { focus: 'delivery' })"
        >
          设置主动消息<ArrowRight />
        </button>
        <button
          v-else
          class="secondary full"
          @click="go('outreach', next ? { id: next.id } : {})"
        >
          {{ next ? "查看本次安排" : "管理安排" }}<ArrowRight />
        </button>
      </section>
      <section class="card stack tight home-contacts">
        <div class="section-head">
          <h2 class="row"><Users />用户与群聊</h2>
          <button class="link" @click="go('people')">
            查看全部<ChevronRight />
          </button>
        </div>
        <small
          >{{ d.counts.users }} 位用户 · {{ d.counts.groups }} 个群聊</small
        >
        <button
          v-for="x in d.contacts"
          :key="x.id"
          class="row contact"
          @click="go('people', { id: x.id, adapter: x.adapter })"
        >
          <AudienceLabel :person="x" /><ChevronRight />
        </button>
        <button
          v-if="!d.contacts.length"
          class="secondary full"
          @click="go('binding')"
        >
          查看平台接入
        </button>
      </section>
      <section v-if="d.decisions.length" class="card recent">
        <div class="section-head">
          <h2>最近的决定</h2>
          <button class="link" @click="go('decisions')">全部记录</button>
        </div>
        <DecisionTrace
          v-if="d.decisions.length"
          :items="
            d.decisions.slice(0, schedule.length >= 5 && d.project ? 4 : 3)
          "
          short
        />
      </section>
    </aside>
  </div>
</template>
<style scoped>
.home-columns .schedule,
.home-columns .hero,
.home-columns .recent {
  margin: 0;
  min-width: 0;
  height: auto;
  width: 100%;
}
.home-columns {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(300px, 1fr);
  gap: var(--gap, 22px);
  align-items: start;
}
.home-columns > .stack {
  min-width: 0;
  gap: var(--gap, 22px);
}
.home-columns h2 > svg,
.contact > svg {
  color: var(--accent);
}
.metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  text-align: center;
  padding: 8px 0;
}
.metrics div + div {
  border-left: 1px solid var(--line);
}
.metrics b {
  font-size: 1.55rem;
  display: block;
  font-variant-numeric: tabular-nums;
}
.contact {
  padding: 9px 5px;
  text-align: left;
  width: 100%;
  border-radius: 12px;
}
.contact:hover {
  background: var(--soft);
}
.contact :deep(small) {
  display: block;
}
.hero p.season {
  font-size: 0.87rem;
  margin-top: 6px;
}
.language-overview {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-block: 18px 12px;
}
.language-overview button {
  display: flex;
  gap: 7px;
  justify-content: flex-start;
  background: var(--subtle);
  border: 1px solid transparent;
  border-radius: 14px;
  min-height: 58px;
  padding: 10px 14px;
  color: var(--muted);
  font-size: 0.93rem;
}
.language-overview svg {
  width: 17px;
  color: var(--accent);
}
.language-overview strong {
  margin-left: auto;
  color: var(--ink);
  font-size: 1.2rem;
  font-variant-numeric: tabular-nums;
}
.language-overview button:nth-child(2) svg {
  color: var(--ok);
}
.language-overview .pending,
.language-overview .pending :is(strong, svg) {
  color: var(--orange);
  background: var(--peach);
}
.language-overview button:hover {
  border-color: var(--focus);
  color: var(--accent);
}
.review-state small {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}
.study-today {
  container-type: inline-size;
}
@container (max-width:470px) {
  .language-overview {
    gap: 7px;
  }
  .language-overview button {
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 10px 0;
    gap: 4px;
  }
  .language-overview svg {
    display: none;
  }
  .language-overview strong {
    margin: 0;
  }
}
@media (max-width: 970px) {
  .home-columns {
    grid-template-columns: minmax(0, 1fr);
  }
  .home-columns > .stack {
    display: contents;
  }
  .home-outreach {
    order: 1;
  }
  .study-today {
    order: 2;
  }
  .schedule {
    order: 3;
  }
  .home-contacts {
    order: 4;
  }
  .recent {
    order: 5;
  }
}

.vitals {
  display: block;
  margin-top: 13px;
  font-size: 0.82rem;
  color: var(--art);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ongoing-project {
  width: 100%;
  margin-top: 17px;
  display: grid;
  text-align: left;
  justify-content: stretch;
  padding: 14px 17px;
  gap: 8px;
  border-radius: 13px;
  color: var(--accent);
  background: var(--selected);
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
.plan-link {
  width: 100%;
  margin: 19px 0 -7px;
  text-align: left;
  justify-content: flex-start;
  color: var(--muted);
  border-top: 1px solid var(--line);
  font-size: 0.88rem;
  padding-top: 10px;
  min-height: 44px;
  overflow-wrap: anywhere;
}
.plan-link:hover {
  color: var(--accent);
}
.plan-link svg {
  width: 16px;
}
</style>
