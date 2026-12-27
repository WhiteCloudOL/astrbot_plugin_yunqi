<script setup lang="ts">
import { computed, ref } from "vue";
import {
  History,
  Search,
  Clock,
  ThumbsDown,
  ThumbsUp,
  ChevronRight,
} from "@lucide/vue";
import {
  action,
  api,
  current,
  day,
  go,
  state,
  useList,
  when,
  worldTitle,
  type Row,
} from "../state";
import { reasons } from "../labels";
import AudienceLabel from "./AudienceLabel.vue";
import RoleAvatar from "./RoleAvatar.vue";
import Feedback from "./Feedback.vue";
import Filter from "./Filter.vue";
import HelpTip from "./HelpTip.vue";
import PlanContact from "./PlanContact.vue";

const categories = [
  { id: "", title: "主动决定", empty: "暂无联系记录" },
  { id: "intent", title: "生活分享", empty: "暂时没有分享决定" },
  { id: "air", title: "群内观察", empty: "暂无群内观察记录" },
];
const selected = ref<string>(
  categories.some((c) => c.id === state.args.kind) ? state.args.kind : "all",
);
const query = ref("");
const searching = ref(false);
const contact = ref<Row>();
const sharing: Record<string, string> = {
  consider: "正在考虑",
  wait: "等待时机",
  offer: "值得分享",
  next_chat: "留到下次聊天",
  drop: "这次不打扰",
};
const streams = categories.map((category) => ({
  ...category,
  feed: useList(
    "decisions",
    () => ({
      kind: category.id,
      q: query.value.trim(),
      limit: selected.value === "all" ? 12 : 24,
    }),
    150,
    () => selected.value === "all" || selected.value === category.id,
  ),
}));
const active = computed(() =>
  streams.filter((s) => selected.value === "all" || s.id === selected.value),
);
const loading = computed(() => active.value.some((s) => s.feed.loading));
const failed = computed(() => active.value.filter((s) => s.feed.error));
// Merge only the time range covered by every cursor, then page the stream
// closest to the present. This keeps the next page below the rows already seen.
const boundary = (s: (typeof streams)[number]) =>
  s.feed.end ? (s.feed.rows.at(-1)?.at ?? 0) : 0;
const cutoff = computed(() => Math.max(...active.value.map(boundary)));
const entries = computed(() =>
  active.value
    .flatMap((s) =>
      s.feed.rows
        .filter((item) => item.at >= cutoff.value)
        .map((item) => ({ category: s.id, title: s.title, item })),
    )
    .sort((a, b) => b.item.at - a.item.at),
);
function next() {
  const threshold = cutoff.value;
  for (const s of active.value)
    if (s.feed.end && boundary(s) === threshold) s.feed.load(true);
}
function open(item: Row) {
  if (item.job_id) go("outreach", { id: item.job_id });
  else if (item.decision)
    go("calendar", { id: item.id, date: day(item.event_start || item.at) });
  else if (item.contact_id) contact.value = item;
}
async function feedback(item: Row, choice: string) {
  await action(async () => {
    const response = await api("observation_feedback", {
      id: item.id,
      previous: item.feedback,
      feedback: item.feedback === choice ? null : choice,
    });
    item.feedback = response.feedback;
  }, "已更新本群的接话反馈");
}
</script>
<template>
  <section class="card history">
    <header>
      <h2 class="row"><History />最近的决定与安排</h2>
      <div class="filters">
        <div v-rail class="segmented" role="group" aria-label="决定类型">
          <UiButton
            v-for="c in [{ id: 'all', title: '全部' }, ...categories]"
            :key="c.id"
            :aria-pressed="selected === c.id"
            :class="{ active: selected === c.id }"
            @click="selected = c.id"
            >{{ c.title }}</UiButton
          >
        </div>
        <UiButton
          class="icon search"
          :class="{ active: query }"
          aria-label="搜索决定记录"
          title="搜索决定记录"
          :aria-expanded="searching"
          @click="searching = !searching"
          ><Search
        /></UiButton>
      </div>
    </header>
    <Filter
      v-if="searching || query"
      v-model="query"
      placeholder="搜索用户或群聊"
    />
    <div v-if="selected === 'air'" class="explain">
      <span>群聊与判断</span
      ><span class="row tight"
        >接话反馈
        <HelpTip
          label="接话反馈如何生效"
          text="可标记近七天的判断，再点一次撤销。最近五次反馈会把本群等待时间调快或调慢，最多两秒。"
        />
      </span>
    </div>
    <ul v-if="entries.length" class="entries">
      <li
        v-for="{ category, title, item } in entries"
        :key="category + ':' + item.id"
      >
        <UiButton class="entry" @click="open(item)">
          <template v-if="item.contact_id">
            <AudienceLabel
              :person="{
                id: item.contact_id,
                label: item.label,
                kind: item.group ? 'group' : 'private',
              }"
              v-slot="{ info }"
            >
              <b class="truncate">{{ info.title }}</b><span
                class="kind"
                :class="category"
                >{{ title }}</span
              >
            </AudienceLabel>
          </template>
          <template v-else>
            <RoleAvatar
              :label="worldTitle(current)"
              :account="current?.avatar_key"
            />
            <span class="grow"
              ><b class="truncate">{{ item.label || worldTitle(current) }}</b
              ><span class="kind intent">{{ title }}</span></span
            >
          </template>
          <time><Clock />{{ when(item.at) }}</time>
          <strong>{{
            sharing[item.decision] || reasons[item.reason] || "已记录"
          }}</strong>
          <span class="detail">{{ item.message }}</span>
          <span v-if="item.topic && category !== 'air'" class="excerpt">{{
            item.topic
          }}</span>
          <ChevronRight class="more-icon" />
        </UiButton>
        <div
          v-if="
            category === 'air' &&
            item.feedback !== undefined &&
            item.at >= state.clock - 604800
          "
          class="feedback"
          role="group"
          aria-label="接话反馈"
        >
          <UiButton
            v-for="(label, choice) in { reply: '可以接话', skip: '不该插话' }"
            :key="choice"
            class="reaction"
            :class="choice"
            :aria-pressed="item.feedback === choice"
            :title="item.feedback === choice ? '点击撤销反馈' : label"
            :disabled="!!state.busy"
            @click="feedback(item, choice)"
          >
            <ThumbsUp v-if="choice === 'reply'" /><ThumbsDown v-else />{{
              label
            }}
          </UiButton>
        </div>
      </li>
    </ul>
    <template v-if="failed.length"
      ><Feedback
        v-for="source in failed"
        :key="source.id"
        :error="source.title + ' · ' + source.feed.error"
        @retry="source.feed.load(!!source.feed.end)"
    /></template>
    <Feedback
      v-else-if="!entries.length"
      :loading="loading"
      :empty="
        query
          ? '没有匹配的记录'
          : selected === 'all'
            ? '还没有决定记录'
            : active[0].empty
      "
      :description="
        selected === 'air'
          ? '可以在群聊的接话与读空气中选择参与方式。'
          : '产生联系安排或分享决定后，会在这里按时间记录。'
      "
    />
    <UiButton
      v-else-if="cutoff"
      class="soft full"
      :disabled="loading"
      @click="next"
      >{{ loading ? "正在读取…" : "加载更多" }}</UiButton
    >
    <PlanContact
      v-if="contact"
      :contact="contact.contact_id"
      :label="contact.label"
      @close="contact = undefined"
    />
  </section>
</template>
<style scoped>
.history {
  min-width: 0;
  container-type: inline-size;
}
header,
.filters,
.explain,
.feedback,
.reaction,
time {
  display: flex;
  align-items: center;
  gap: 10px;
}
header,
.explain {
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}
header h2 {
  font-size: 18px;
}
header h2 svg {
  width: 20px;
  color: var(--accent);
}
.filters {
  max-width: 100%;
  gap: 8px;
}
.filters .segmented {
  min-width: 0;
  flex: 1;
  align-self: center;
}
.filters .segmented button {
  padding-inline: 16px;
  font-size: 14px;
  flex: auto;
}
.search {
  color: var(--muted);
  background: var(--subtle);
  min-width: 36px;
  flex: none;
}
.search.active {
  color: var(--brand);
  background: var(--tint);
}
.history :deep(.filter) {
  margin-top: 16px;
}
.explain {
  font-size: 13px;
  color: var(--muted);
  margin-top: 15px;
}
.entries {
  list-style: none;
  padding: 0;
  margin: 10px 0 0;
}
.entries li {
  padding: 17px 0;
  min-width: 0;
}
.entries li + li {
  border-top: 1px solid var(--line);
}
.entries li:last-child {
  padding-bottom: 3px;
}
.entry {
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr) auto;
  align-items: center;
  width: 100%;
  min-width: 0;
  white-space: normal;
  text-align: left;
  padding: 2px 0;
  gap: 4px 13px;
  border-radius: 13px;
  position: relative;
}
.entry :deep(.avatar) {
  width: 42px;
  height: 42px;
  border-radius: 50%;
  align-self: start;
  grid-row: 1/4;
}
.entry :deep(.grow) {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}
.entry b {
  font-weight: 650;
  font-size: 15px;
}
.entry strong,
.detail,
.excerpt {
  grid-column: 2/4;
  overflow-wrap: anywhere;
}
.entry strong {
  font-size: 14px;
  font-weight: 600;
}
.detail,
.excerpt {
  font-weight: 400;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.6;
  padding-right: 26px;
}
.excerpt {
  font-size: 13px;
  color: var(--muted);
}
.kind {
  display: inline-flex;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 550;
  align-items: center;
  padding: 3px 9px;
  flex: none;
  color: var(--sky);
  background: var(--sky-bg);
}
.intent {
  color: var(--ok);
  background: var(--mint);
}
.air {
  color: var(--lilac);
  background: var(--lilac-bg);
}
time {
  color: var(--muted);
  font-size: 13px;
  white-space: nowrap;
  gap: 6px;
}
time svg {
  width: 14px;
  height: 14px;
}
.more-icon {
  width: 16px;
  color: var(--muted);
  position: absolute;
  top: 50%;
  right: 0;
  opacity: 0;
  transform: translateY(-50%);
}
.entry:hover .more-icon,
.entry:focus-visible .more-icon {
  opacity: 1;
}
.entry:hover strong {
  color: var(--brand);
}
.feedback {
  margin: 10px 0 0 55px;
  flex-wrap: wrap;
}
.reaction {
  gap: 6px;
  justify-content: center;
  padding: 7px 10px;
  border-radius: 12px;
  background: var(--subtle);
  color: var(--muted);
  font-size: 13px;
}
.reaction svg {
  width: 15px;
  height: 15px;
}
.reply[aria-pressed="true"] {
  color: var(--ok);
  background: var(--mint);
}
.skip[aria-pressed="true"] {
  color: var(--orange);
  background: var(--peach);
}
@container (max-width:660px) {
  header {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
  }
  .search {
    grid-column: 2;
    grid-row: 1;
  }
  .filters {
    display: contents;
  }
  .filters .segmented {
    grid-row: 2;
    grid-column: 1/3;
  }
  .filters .segmented button {
    font-size: 13px;
    padding-inline: 5px;
  }
}
@container (max-width:400px) {
  .entry {
    grid-template-columns: 36px minmax(0, 1fr);
    gap: 5px 9px;
  }
  .entry :deep(.avatar) {
    width: 36px;
    height: 36px;
  }
  .entry strong,
  .detail,
  .excerpt {
    grid-column: 2;
    padding-right: 0;
  }
  .entry time {
    grid-column: 2;
    grid-row: 2;
    font-size: 12px;
  }
  .entry .more-icon {
    display: none;
  }
  .feedback {
    margin-left: 45px;
    gap: 5px;
  }
  .reaction {
    font-size: 12px;
    padding-inline: 8px;
  }
  .filters .segmented button {
    font-size: 12px;
    padding-inline: 3px;
  }
}
</style>
