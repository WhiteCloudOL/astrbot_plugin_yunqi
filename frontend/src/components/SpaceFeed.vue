<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { RefreshCw, MessageCircle, Search } from "@lucide/vue";
import { api, when, useLoad, type Row } from "../state";
import { publisherOption } from "../publication";
import PublisherAccountSelect from "./PublisherAccountSelect.vue";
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
  <section class="card stack">
    <div v-if="!accounts.length" class="callout">
      当前角色没有可用的 AiocqHttp 账号。连接 SnowLuma
      后，请先在该账号完成一次对话。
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
          <input
            v-model.trim="input"
            aria-label="QQ 号"
            placeholder="输入 QQ 号"
            inputmode="numeric"
            maxlength="12"
          /><button class="primary" :disabled="!valid"><Search />查看</button>
        </form>
        <button class="secondary" v-else :disabled="loading" @click="reload()">
          <RefreshCw />刷新
        </button>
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
          <p v-if="!data?.items?.length" class="muted">
            本页没有可查看的说说。
          </p>
          <article
            v-for="post in data?.items"
            :key="post.owner + ':' + post.tid"
            class="entry"
          >
            <div class="row between wrap">
              <strong>{{ post.name }}</strong><small>{{
                when(post.time)
              }}</small>
            </div>
            <p>{{ post.text || "图片动态" }}</p>
            <div class="pics" v-if="post.images.length">
              <img
                v-for="(src, index) in post.images"
                :key="index"
                :src="src"
                referrerpolicy="no-referrer"
                loading="lazy"
                alt="动态配图"
              />
            </div>
            <button
              class="link"
              @click="
                commentPage = 1;
                selected = post;
              "
            >
              <MessageCircle />查看评论{{
                post.comments === null ? "" : " · " + post.comments
              }}
            </button>
          </article>
        </template>
        <div class="row between" v-if="page > 1 || data?.more">
          <button
            class="secondary"
            :disabled="loading || page <= 1"
            @click="page--"
          >
            上一页</button
          ><small>第 {{ page }} 页</small>
          <button
            class="secondary"
            :disabled="loading || !data?.more || page >= 50"
            @click="page++"
          >
            下一页
          </button>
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
        class="entry"
        v-for="item in detail.data.value?.items"
        :key="item.id"
      >
        <div class="row between wrap">
          <strong>{{ item.name || item.author }}</strong><small>{{
            when(item.time)
          }}</small>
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
        <button
          class="secondary"
          :disabled="commentPage <= 1"
          @click="commentPage--"
        >
          上一页
        </button>
        <button
          class="secondary"
          :disabled="!detail.data.value?.more || commentPage >= 50"
          @click="commentPage++"
        >
          下一页
        </button>
      </div>
    </template>
  </Sheet>
</template>
<style scoped>
.selector {
  width: min(100%, 350px);
}
.entry {
  display: grid;
  gap: 12px;
  padding: 18px 0;
  border-top: 1px solid var(--line);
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
.reply {
  padding: 6px 12px;
  border-left: 3px solid var(--line);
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
