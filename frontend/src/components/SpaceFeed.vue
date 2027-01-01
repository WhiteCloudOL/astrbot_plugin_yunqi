<script setup lang="ts">
import { ref, computed, watch, nextTick } from "vue";
import {
  RefreshCw,
  MessageCircle,
  Search,
  Images,
  Settings2,
  ChevronRight,
  UsersRound,
  ChevronLeft,
} from "@lucide/vue";
import { api, go, state, useLoad, type Row } from "../state";
import { publisherOption } from "../publication";
import PublisherAccountSelect from "./PublisherAccountSelect.vue";
import SpacePostCard from "./SpacePostCard.vue";
import SpaceAvatar from "./SpaceAvatar.vue";
import RoleAvatar from "./RoleAvatar.vue";
import Feedback from "./Feedback.vue";

const props = defineProps<{
  scope: string;
  accounts: Row[];
  preferred?: string;
  visiting: { qq: string; name: string };
}>();
const emit = defineEmits<{ visit: [qq: string, name: string]; compose: [] }>();
const options = computed(() =>
  props.accounts.map((account) => ({
    ...publisherOption(account),
    description: account.nickname ? account.title : "",
  })),
);
const account = defineModel<string>("account", { required: true });
const login = computed(() =>
  props.accounts.find((x) => x.key === account.value),
);
const blocked = computed(() => {
  const a = login.value;
  if (!a) return "";
  if (!a.enabled || !a.permitted)
    return "当前仅可浏览，启用空间发布后可点赞和评论";
  if (
    state.host.guard ||
    Math.max(a.pause_until || 0, state.host.global_pause || 0) > state.clock
  )
    return "对外互动已暂停，仍可浏览动态";
  return "";
});
watch(
  options,
  (list) => {
    if (!list.some((x) => x.value === account.value))
      account.value =
        list.find((x) => x.value === props.preferred)?.value ||
        list[0]?.value ||
        "";
  },
  { immediate: true },
);
const page = ref(1),
  cursors = ref<string[]>([""]);
const input = ref(""),
  qq = ref(""),
  start = ref<HTMLElement>();
const valid = computed(() => /^[1-9][0-9]{4,11}$/.test(input.value.trim()));
const canRead = computed(
  () => !!login.value && (props.scope !== "qq" || !!qq.value),
);
function reset() {
  page.value = 1;
  cursors.value = [""];
}
watch(account, reset);
watch(
  () => props.visiting,
  (target) => {
    if (props.scope === "qq") {
      input.value = qq.value = target.qq;
      reset();
    }
  },
  { immediate: true },
);
const { data, loading, error, reload } = useLoad(
  () =>
    canRead.value
      ? api(
          "space_read",
          {
            scope: props.scope,
            account: account.value,
            qq: qq.value,
            page: page.value,
            cursor: cursors.value[page.value - 1] || "",
          },
          true,
        )
      : Promise.resolve({}),
  () => [account.value, qq.value, page.value, canRead.value],
);
const quick = computed(() => {
  const entries = new Map<string, string>();
  for (const id of login.value?.watch || [])
    if (id !== login.value?.qq) entries.set(id, id);
  for (const post of data.value?.items || [])
    if (props.scope === "friends" || entries.has(post.owner))
      entries.set(post.owner, post.name);
  return Array.from(entries, ([id, name]) => ({ id, name }));
});
function search() {
  if (!valid.value) return;
  const id = input.value.trim();
  if (page.value === 1 && id === qq.value) reload();
  reset();
  qq.value = id;
  emit("visit", id, props.visiting.qq === id ? props.visiting.name : "");
}
function navigate(to: number) {
  if (to > page.value && props.scope === "friends")
    cursors.value[page.value] = data.value?.cursor;
  page.value = to;
  nextTick(() => start.value?.scrollIntoView({ block: "start" }));
}
function visit(id: string, name: string) {
  emit("visit", id, name);
}
</script>
<template>
  <div v-if="!accounts.length" class="card empty-feed">
    <MessageCircle />
    <h3>还没有可用的空间账号</h3>
    <p>
      连接 SnowLuma 后，用当前角色在对应的 AiocqHttp
      账号完成一次对话，再刷新这里。
    </p>
    <UiButton class="soft" @click="go('space')"><Settings2 />空间设置</UiButton>
  </div>
  <section v-else ref="start" class="space-feed">
    <aside class="stack">
      <div class="card account-card">
        <div class="account-top">
          <b>空间账号</b>
          <UiButton class="link" @click="go('space')"
            ><Settings2 />互动设置</UiButton
          >
        </div>
        <PublisherAccountSelect
          v-model="account"
          label="空间浏览账号"
          :options="options"
        />
        <small v-if="blocked" class="muted">{{ blocked }}</small>
      </div>
      <div v-if="quick.length" class="card visitors">
        <h3><UsersRound />快速访问</h3>
        <div class="people">
          <UiButton
            v-for="user in quick"
            :key="user.id"
            :class="{ chosen: user.id === qq }"
            :title="'查看 ' + user.id + ' 的空间'"
            @click="visit(user.id, user.name)"
          >
            <SpaceAvatar :qq="user.id" :label="user.name" />
            <span>{{ user.name }}</span><ChevronRight />
          </UiButton>
        </div>
      </div>
    </aside>
    <div class="stream stack">
      <div class="card feed-tools">
        <form
          v-if="scope === 'qq'"
          class="search-person"
          @submit.prevent="search"
        >
          <UiInput
            v-model.trim="input"
            aria-label="QQ 号"
            placeholder="输入要访问的 QQ 号"
            inputmode="numeric"
            maxlength="12"
          />
          <UiButton type="submit" class="primary" :disabled="!valid || loading"
            ><Search />查看</UiButton
          >
        </form>
        <UiButton v-else class="composer" @click="emit('compose')">
          <RoleAvatar
            :account="login?.avatar_key"
            :label="login?.nickname || '我'"
          />
          <span class="hint">分享新鲜事…<Images /></span>
        </UiButton>
        <UiButton
          class="refresh"
          title="刷新动态"
          aria-label="刷新动态"
          :disabled="!canRead || loading"
          @click="page === 1 ? reload() : reset()"
          ><RefreshCw
        /></UiButton>
      </div>
      <div v-if="!canRead" class="card empty-feed">
        <Search />
        <h3>去好友的空间看看</h3>
        <p>输入 5 至 12 位 QQ 号，只会展示当前账号有权查看的动态。</p>
      </div>
      <template v-else>
        <Feedback
          v-if="error || (loading && !data)"
          :error="error"
          :loading="loading"
          @retry="reload()"
        />
        <div v-else-if="!data?.items?.length" class="card empty-feed">
          <MessageCircle />
          <h3>这一页没有可查看的动态</h3>
          <p v-if="scope === 'qq'">
            QQ {{ qq }} 暂无可见的说说，可以换个好友看看。
          </p>
        </div>
        <SpacePostCard
          v-for="post in data?.items"
          :key="[account, post.owner, post.tid].join('/')"
          :post="post"
          :login="login!"
          :scope="scope"
          :blocked="!!blocked"
          :nickname="visiting.qq === post.owner ? visiting.name : ''"
          @visit="visit"
        />
        <div v-if="page > 1 || data?.more" class="row between pager">
          <UiButton
            class="secondary"
            :disabled="loading || page <= 1"
            @click="navigate(page - 1)"
            ><ChevronLeft />上一页</UiButton
          >
          <small>第 {{ page }} 页</small>
          <UiButton
            class="secondary"
            :disabled="loading || !data?.more || page >= 50"
            @click="navigate(page + 1)"
            >下一页<ChevronRight
          /></UiButton>
        </div>
      </template>
    </div>
  </section>
</template>
<style scoped>
.space-feed {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(235px, 27%);
  align-items: start;
  gap: 20px;
  scroll-margin-top: 110px;
}
aside {
  grid-column: 2;
  grid-row: 1;
  position: sticky;
  top: 92px;
}
.stream {
  grid-column: 1;
  grid-row: 1;
  gap: 16px;
}
.feed-tools,
.composer,
.composer .hint,
.account-top,
.visitors h3,
.search-person {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.feed-tools {
  padding: 14px 20px;
  gap: 10px;
}
.composer,
.search-person {
  flex: 1;
}
.composer :deep(.avatar) {
  flex: none;
  width: 38px;
  height: 38px;
  border-radius: 50%;
}
.composer .hint {
  flex: 1;
  justify-content: space-between;
  border: 1px solid var(--line);
  color: var(--muted);
  border-radius: 14px;
  padding: 0 15px;
  min-height: 44px;
  font-size: 14px;
  transition: border-color var(--motion);
}
.composer:hover .hint {
  border-color: var(--berry);
}
.composer svg {
  color: var(--brand);
  width: 19px;
}
.search-person button {
  flex: none;
}
.refresh {
  border-radius: 50%;
  width: 38px;
  height: 38px;
  color: var(--muted);
  flex: none;
}
.refresh:hover,
.people button:hover,
.people .chosen {
  background: var(--soft);
  color: var(--brand);
}
.refresh svg {
  width: 18px;
}
.account-card,
.visitors {
  display: grid;
  gap: 14px;
  padding: 18px;
  grid-template-columns: minmax(0, 1fr);
}
.account-top {
  justify-content: space-between;
  font-size: 15px;
}
.account-top button {
  font-size: 13px;
  gap: 5px;
}
.account-top button svg {
  width: 15px;
}
.visitors h3 {
  gap: 7px;
  font-size: 15px;
}
.visitors h3 svg {
  width: 18px;
  color: var(--brand);
}
.people {
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  max-height: min(48dvh, 550px);
  scrollbar-width: thin;
  gap: 4px;
  min-width: 0;
}
.people button {
  justify-content: start;
  padding: 7px;
  border-radius: 14px;
  --portrait: 32px;
  font-size: 14px;
}
.people span:not(.portrait) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: left;
}
.people svg {
  margin-left: auto;
  width: 15px;
  color: var(--muted);
}
.empty-feed {
  display: grid;
  justify-items: center;
  gap: 11px;
  text-align: center;
  padding: 36px 15px;
}
.empty-feed > svg {
  width: 54px;
  height: 54px;
  padding: 14px;
  border-radius: 19px;
  color: var(--brand);
  background: var(--soft);
}
.empty-feed h3 {
  font-size: 17px;
}
.empty-feed p {
  font-size: 14px;
  color: var(--muted);
  line-height: 1.75;
  max-width: 32em;
}
@container studio (max-width:820px) {
  .space-feed {
    display: flex;
    flex-direction: column;
    gap: 12px;
    align-items: stretch;
  }
  .account-card {
    padding: 9px 12px;
    gap: 8px;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    border-radius: 18px;
  }
  .account-top {
    grid-column: 2;
    grid-row: 1;
  }
  .account-top b {
    display: none;
  }
  .account-card > small {
    grid-column: 1/-1;
  }
  .account-card :deep(.selectlike) {
    padding: 4px 9px;
    min-height: 43px;
    gap: 7px;
  }
  .account-card :deep(.selectlike .avatar) {
    width: 30px;
    height: 30px;
    flex: none;
  }
  .account-card :deep(.selectlike small) {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: 11px;
  }
  .feed-tools {
    padding: 12px;
    gap: 5px;
  }
  .space-feed aside {
    gap: 10px;
    position: static;
  }
  .visitors {
    padding: 0;
    border: 0;
    background: transparent;
    box-shadow: none;
  }
  .visitors h3,
  .people svg {
    display: none;
  }
  .people {
    flex-direction: row;
    overflow-x: auto;
    scrollbar-width: thin;
    gap: 8px;
  }
  .people button {
    padding: 5px 10px 5px 6px;
    border: 1px solid var(--line);
    background: var(--surface);
    flex: none;
    max-width: 145px;
    --portrait: 26px;
  }
  .stream {
    gap: 12px;
  }
}
</style>
