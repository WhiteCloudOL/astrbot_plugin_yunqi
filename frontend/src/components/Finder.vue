<script setup lang="ts">
import { ref, watch, computed, nextTick } from "vue";
import {
  Search,
  Radio,
  Compass,
  NotebookPen,
  MessagesSquare,
  MoonStar,
  BookOpenText,
  Brain,
  UsersRound,
  ArrowUpRight,
  CornerDownLeft,
  ChevronRight,
} from "@lucide/vue";
import { state, ready, go, api, worldTitle, current, type Row } from "../state";
import {
  normalize,
  findSettings,
  shortcuts,
  contactFilter,
} from "../settingIndex";
import Sheet from "./Sheet.vue";
import Avatar from "./Avatar.vue";
const icons: Record<string, typeof ArrowUpRight> = {
  platforms: Radio,
  guide: Compass,
  persona: NotebookPen,
  messages: MessagesSquare,
  policy: MoonStar,
  books: BookOpenText,
  memory: Brain,
  people: UsersRound,
};
const query = ref("");
const people = ref<Row[]>([]),
  index = ref(0);
const q = computed(() => normalize(query.value).replace(/\s+/g, ""));
const searching = ref(false);
const target = computed(() => shortcuts.find((x) => x.pattern.test(q.value)));
let seq = 0;
watch(q, (s, _, clean) => {
  picked.value = "";
  searching.value = false;
  index.value = 0;
  people.value = [];
  const token = ++seq;
  if (!s || !ready.value) return;
  const route = target.value;
  const text = route ? s.replace(route.pattern, "").replace(/的$/, "") : s;
  if (!text) return;
  searching.value = true;
  const timer = window.setTimeout(async () => {
    try {
      const { tab } = route ?? {};
      const kind = contactFilter(route, s);
      const r = await api("people", { q: text, kind, limit: 8 }, true);
      if (token === seq)
        people.value = r.items.filter(
          (p: Row) =>
            p.kind !== "group" ||
            (!["address", "relation"].includes(tab || "") &&
              route?.focus !== "person-info"),
        );
    } catch {
    } finally {
      if (token === seq) searching.value = false;
    }
  }, 160);
  clean(() => clearTimeout(timer));
});
type Result = {
  title: string;
  sub: string;
  page: string;
  person?: Row;
  params: Row;
  score: number;
};
const indexKey = (x: Result) =>
  [x.page, x.params.id || x.params.contact || x.title, x.params.focus].join(
    "/",
  );
const items = computed<Result[]>(() => {
  const {
    page = "people",
    title: task = "查看资料",
    tab = "profile",
    focus,
  } = target.value ?? {};
  const match: Result[] = people.value.map((p: Row) => ({
    title: p.label,
    sub: [p.group, p.adapter, task].filter(Boolean).join(" · "),
    page,
    person: p,
    params: page === "outreach" ? { contact: p.id } : { id: p.id, tab, focus },
    score: target.value
      ? 108
      : normalize(p.label).replace(/\s/g, "") === q.value
        ? 97
        : 64,
  }));
  match.push(...findSettings(query.value));
  return match.sort((a, b) => b.score - a.score).slice(0, 14);
});
const picked = ref<string>("");
watch(items, (next) => {
  const position = picked.value
    ? next.findIndex((x) => indexKey(x) === picked.value)
    : -1;
  index.value = position < 0 ? 0 : position;
});
function move(step: number) {
  index.value =
    (index.value + step + items.value.length) % Math.max(1, items.value.length);
  picked.value = items.value[index.value]
    ? indexKey(items.value[index.value])
    : "";
  nextTick(() =>
    document
      .getElementById("option-" + index.value)
      ?.scrollIntoView({ block: "nearest" }),
  );
}
function enter(i = index.value) {
  const x = items.value[i];
  if (x) go(x.page, x.params);
}
function keys(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  if (!["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Enter") enter();
  else move(event.key === "ArrowDown" ? 1 : -1);
}
</script>
<template>
  <Sheet
    title="快速查找"
    :sub="worldTitle(current)"
    center
    @close="state.finder = false"
  >
    <div class="filter">
      <Search /><UiInput
        data-focus
        v-model="query"
        placeholder="搜索设置、用户、群聊，或输入「昵称 亲密度」"
        maxlength="120"
        aria-label="搜索关键词"
        role="combobox"
        aria-controls="results"
        aria-expanded="true"
        :aria-activedescendant="items[index] ? 'option-' + index : undefined"
        @keydown="keys"
      /><CornerDownLeft />
    </div>
    <div class="row between result-title">
      <span>{{
        q ? (searching ? "正在查找…" : "搜索结果") : "常用入口"
      }}</span><small>↑ ↓ 选择　回车打开　Esc 关闭</small>
    </div>
    <div class="matches">
      <div
        id="results"
        role="listbox"
        aria-label="快速查找结果"
        class="results"
      >
        <UiButton
          class="choice row"
          v-for="(x, i) in items"
          :key="indexKey(x)"
          :id="'option-' + i"
          :class="{ selected: i === index }"
          @click="enter(i)"
          role="option"
          :aria-selected="i === index"
        >
          <Avatar
            v-if="x.person"
            :label="x.title"
            :group="x.person.kind === 'group'"
          /><span v-else class="mini-icon"
            ><component :is="icons[x.page] || ArrowUpRight"
          /></span>
          <span class="grow"
            >{{ x.title }} <small>{{ x.sub }}</small></span
          ><ChevronRight />
        </UiButton>
      </div>
      <p class="empty" v-if="!items.length && !searching" role="status">
        没有匹配的入口，请试试名称、别名或功能关键词。
      </p>
    </div>
  </Sheet>
</template>
<style scoped>
.result-title {
  font-size: 12px;
  color: var(--muted);
  font-weight: 560;
  line-height: 1.55;
}
.result-title small {
  font-size: 12px;
  font-weight: 440;
}
.matches {
  display: grid;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
  height: clamp(110px, 90dvh - 249px, 446px);
}
.matches > * {
  grid-area: 1 / 1;
}
.matches .empty {
  min-height: 0;
  padding: 12px;
  text-align: center;
}
.results {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  gap: 4px;
  min-height: 0;
  overflow: auto;
  scrollbar-gutter: stable;
  overscroll-behavior: contain;
  padding: 2px;
}
.choice {
  padding: 11px 12px;
  border-radius: 14px;
  gap: 12px;
  line-height: 1.48;
  transition:
    background-color 0.15s,
    color 0.15s;
}
.choice .grow {
  min-width: 0;
  font-weight: 590;
  font-size: 14px;
  overflow-wrap: anywhere;
}
.choice .grow small {
  display: block;
  font-size: 12px;
  color: var(--muted);
  font-weight: 440;
}
.choice .mini-icon {
  background: var(--subtle);
  color: var(--muted);
  width: 35px;
  height: 35px;
  border-radius: 12px;
}
.choice.selected .mini-icon {
  background: var(--surface);
  color: var(--accent);
}
.choice .mini-icon svg {
  width: 17px;
  height: 17px;
}
.choice > svg {
  width: 15px;
  color: var(--muted);
}
@media (max-width: 560px) {
  .result-title small {
    display: none;
  }
  .matches {
    height: clamp(96px, 88dvh - 208px, 390px);
  }
  .choice {
    padding: 9px;
  }
}
</style>
