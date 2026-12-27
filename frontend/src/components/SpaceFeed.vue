<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { RefreshCw, MessageCircle, Search } from "@lucide/vue";
import { api, when, useLoad, type Row } from "../state";
import { publisherOption } from "../publication";
import PublisherAccountSelect from "./PublisherAccountSelect.vue";
import Avatar from "./Avatar.vue";
import Sheet from "./Sheet.vue";
import Feedback from "./Feedback.vue";
const props = defineProps<{
  scope: string;
  accounts: Row[];
  preferred?: string;
}>();
const options = computed(() => props.accounts.map(publisherOption));
const account = defineModel<string>("account", { required: true });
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
  input = ref(""),
  qq = ref(""),
  commentPage = ref(1),
  selected = ref<Row>();
const canRead = computed(
  () =>
    options.value.some((x) => x.value === account.value) &&
    (props.scope !== "qq" || !!qq.value),
);
const valid = computed(() => /^[1-9][0-9]{4,11}$/.test(input.value));
watch(account, () => {
  page.value = 1;
  selected.value = undefined;
});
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
          },
          true,
        )
      : Promise.resolve({}),
  () => [account.value, qq.value, page.value, canRead.value],
);
const detail = useLoad(
  () =>
    selected.value
      ? api(
          "space_read",
          {
            scope: props.scope,
            account: account.value,
            qq: selected.value.owner,
            tid: selected.value.tid,
            page: commentPage.value,
          },
          true,
        )
      : Promise.resolve({}),
  () => [
    account.value,
    selected.value?.tid,
    selected.value?.owner,
    commentPage.value,
  ],
);
function search() {
  if (!valid.value) return;
  if (page.value === 1 && input.value === qq.value) reload();
  page.value = 1;
  qq.value = input.value;
}
</script>
<template>
  <section class="card stack space-feed">
    <div v-if="!accounts.length" class="empty-feed">
      <MessageCircle />
      <h3>还没有可用的空间账号</h3>
      <p>
        这个角色尚未关联 AiocqHttp 账号。连接 SnowLuma
        后，先在对应账号完成一次对话。
      </p>
    </div>
    <template v-else>
      <div class="toolbar">
        <div class="selector">
          <PublisherAccountSelect
            v-model="account"
            label="空间浏览账号"
            :options="options"
          />
        </div>
        <form v-if="scope === 'qq'" class="row" @submit.prevent="search">
          <UiInput
            v-model.trim="input"
            aria-label="QQ 号"
            placeholder="输入 QQ 号"
            inputmode="numeric"
            maxlength="12"
          /><UiButton type="submit" class="primary" :disabled="!valid"
            ><Search />查看</UiButton
          >
        </form>
        <UiButton
          class="secondary"
          v-else
          :disabled="loading"
          @click="reload()"
        >
          <RefreshCw />刷新
        </UiButton>
      </div>
      <p class="muted" v-if="!canRead">
        输入要查看的 QQ 号，仅显示当前账号可访问的动态。
      </p>
      <template v-else>
        <small v-if="scope === 'qq'">正在查看 QQ {{ qq }} 的空间</small>
        <Feedback
          v-if="error || loading"
          :error="error"
          :loading="loading"
          @retry="reload()"
        />
        <template v-else>
          <div v-if="!data?.items?.length" class="empty-feed">
            <MessageCircle />
            <h3>这一页没有可查看的动态</h3>
            <p v-if="scope === 'qq'">可以换个 QQ 号，看看其他好友的近况。</p>
          </div>
          <article
            v-for="post in data?.items"
            :key="post.owner + ':' + post.tid"
            class="entry"
          >
            <div class="row">
              <Avatar :label="String(post.name || '友')" />
              <div class="author">
                <strong>{{ post.name || "未署名" }}</strong><small>{{
                  when(post.time)
                }}</small>
              </div>
            </div>
            <p>{{ post.text || "图片动态" }}</p>
            <div
              class="pics"
              :class="{ single: post.images.length === 1 }"
              v-if="post.images.length"
            >
              <img
                v-for="(src, index) in post.images"
                :key="index"
                :src="src"
                referrerpolicy="no-referrer"
                loading="lazy"
                :alt="'动态配图 ' + (Number(index) + 1)"
              />
            </div>
            <UiButton
              class="soft"
              @click="
                commentPage = 1;
                selected = post;
              "
            >
              <MessageCircle />查看评论{{
                post.comments === null ? "" : " · " + post.comments
              }}
            </UiButton>
          </article>
        </template>
        <div class="row between" v-if="page > 1 || data?.more">
          <UiButton
            class="secondary"
            :disabled="loading || page <= 1"
            @click="page--"
          >
            上一页</UiButton
          ><small>第 {{ page }} 页</small>
          <UiButton
            class="secondary"
            :disabled="loading || !data?.more || page >= 50"
            @click="page++"
          >
            下一页
          </UiButton>
        </div>
      </template>
    </template>
  </section>
  <Sheet
    v-if="selected"
    title="动态评论"
    :sub="selected.name"
    @close="selected = undefined"
  >
    <p class="callout">{{ detail.data.value?.text || selected.text }}</p>
    <Feedback
      v-if="detail.loading.value || detail.error.value"
      :loading="detail.loading.value"
      :error="detail.error.value"
      @retry="detail.reload()"
    />
    <template v-else>
      <p v-if="!detail.data.value?.items?.length" class="muted">
        暂无可见评论。
      </p>
      <article
        class="entry comment"
        v-for="item in detail.data.value?.items"
        :key="item.id"
      >
        <div class="row">
          <Avatar :label="String(item.name || item.author || '友')" />
          <div class="author">
            <strong>{{ item.name || item.author || "未署名" }}</strong><small>{{
              when(item.time)
            }}</small>
          </div>
        </div>
        <p>{{ item.text }}</p>
        <div class="reply" v-for="child in item.replies" :key="child.id">
          <b>{{ child.name || child.author }}</b> {{ child.text }}
        </div>
      </article>
      <div
        v-if="commentPage > 1 || detail.data.value?.more"
        class="row between"
      >
        <UiButton
          class="secondary"
          :disabled="commentPage <= 1"
          @click="commentPage--"
        >
          上一页
        </UiButton>
        <UiButton
          class="secondary"
          :disabled="!detail.data.value?.more || commentPage >= 50"
          @click="commentPage++"
        >
          下一页
        </UiButton>
      </div>
    </template>
  </Sheet>
</template>
<style scoped>
.space-feed .toolbar {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
  gap: 12px;
  flex-wrap: wrap;
}
.space-feed .toolbar form {
  min-width: min(260px, 100%);
  flex: 1;
  max-width: 400px;
}
.space-feed .toolbar form button {
  flex: none;
}
.empty-feed {
  display: grid;
  justify-items: center;
  gap: 11px;
  text-align: center;
  padding: 32px 15px;
}
.empty-feed svg {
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
.author {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.author small {
  font-size: 12px;
}
.entry p {
  font-size: 15px;
  line-height: 1.75;
}
.entry button.soft {
  font-size: 13px;
  min-height: 34px;
  border-radius: 999px;
}
.comment {
  gap: 9px;
}

.selector {
  width: min(100%, 350px);
}
.entry {
  display: grid;
  gap: 12px;
  padding: 7px 0;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}
.entry p,
.callout,
.reply {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.entry button {
  justify-self: start;
}
.entry + .entry {
  padding-top: 21px;
  border-top: 1px solid var(--line);
}
.reply {
  padding: 10px 14px;
  border-left: 3px solid var(--berry);
  border-radius: 4px 13px 13px 4px;
  background: var(--subtle);
  font-size: 14px;
  line-height: 1.65;
}
.reply b {
  margin-right: 6px;
  color: var(--brand);
}
.pics.single {
  grid-template-columns: minmax(0, 1fr);
}
.pics.single img {
  aspect-ratio: auto;
  max-height: 390px;
  max-width: 100%;
  width: auto;
  object-fit: contain;
}

.pics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  max-width: 490px;
}
.pics img {
  width: 100%;
  aspect-ratio: 1;
  object-fit: cover;
  border-radius: 12px;
}
</style>
