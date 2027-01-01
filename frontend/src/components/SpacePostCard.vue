<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  ThumbsUp,
  MessageCircle,
  Forward,
  Ellipsis,
  ChevronRight,
  ChevronLeft,
  LockKeyhole,
  Copy,
  UserRound,
} from "@lucide/vue";
import { action, api, notice, useLoad, when, state, type Row } from "../state";
import SpaceAvatar from "./SpaceAvatar.vue";
import SpaceDiscussion from "./SpaceDiscussion.vue";
import Sheet from "./Sheet.vue";
const props = defineProps<{
  login: Row;
  post: Row;
  blocked: boolean;
  scope: string;
  nickname: string;
}>();
const emit = defineEmits<{ visit: [id: string, name: string] }>();
const mine = computed(() => props.login.qq === props.post.owner);
const author = computed(
  () =>
    (mine.value ? props.login.nickname : props.nickname) ||
    props.post.name ||
    props.post.owner,
);
const shown = ref(false),
  more = ref(false),
  picture = ref(-1),
  share = ref(""),
  expanded = ref(false);
const discussion = ref<InstanceType<typeof SpaceDiscussion>>();
const pending = ref(""),
  page = ref(1),
  loaded = ref(false);
const liked = ref(!!props.post.liked),
  likes = ref<number | null>(props.post.likes);
const unknown = ref(!!props.post.like_unknown);
watch(
  () => props.post,
  (post) => {
    if (!pending.value) {
      liked.value = !!post.liked;
      likes.value = post.likes;
      unknown.value = !!post.like_unknown;
    }
  },
);
const route = computed(() => ({
  account: props.login.key,
  qq: props.post.owner,
  tid: props.post.tid,
}));
const {
  data: detail,
  loading,
  error,
  reload,
} = useLoad(
  () =>
    loaded.value
      ? api(
          "space_read",
          { ...route.value, scope: props.scope, page: page.value },
          true,
        )
      : Promise.resolve({}),
  () => [loaded.value, page.value, route.value],
);
const comments = computed(() => detail.value?.total ?? props.post.comments);
const text = computed(() => detail.value?.text || props.post.text);
const canExpand = computed(
  () =>
    (!props.post.complete && !detail.value?.text && !detail.value?.items) ||
    text.value.length > 220 ||
    text.value.split("\n").length > 6,
);
function showComments() {
  shown.value = !shown.value;
  if (shown.value) loaded.value = true;
}
function expand() {
  expanded.value = !expanded.value;
  if (expanded.value && !props.post.complete) loaded.value = true;
}
async function submit(payload: Row) {
  if (pending.value || props.blocked || state.busy) return;
  pending.value = payload.action;
  const isLike = payload.action === "like" || payload.action === "unlike";
  try {
    await action(
      async () => {
        const result = await api("space_interact", {
          ...route.value,
          ...payload,
        });
        if (!result.confirmed)
          throw new Error("空间未确认操作，请先核对动态。");
        if (isLike) {
          if (likes.value != null && result.liked !== liked.value)
            likes.value = Math.max(0, likes.value + (result.liked ? 1 : -1));
          liked.value = result.liked;
          unknown.value = false;
        } else {
          discussion.value?.clear();
          shown.value = true;
          if (loaded.value && (payload.action === "reply" || page.value === 1))
            reload();
          else {
            page.value = 1;
            loaded.value = true;
          }
        }
      },
      isLike
        ? payload.action === "like"
          ? "已点赞"
          : "已取消点赞"
        : payload.action === "reply"
          ? "回复已发送"
          : "评论已发送",
    );
  } finally {
    pending.value = "";
  }
}
async function copy(content: string) {
  more.value = false;
  try {
    await navigator.clipboard.writeText(content);
    notice("已复制");
  } catch {
    share.value = content;
  }
}
</script>
<template>
  <article
    class="card q-post"
    :aria-label="author + ' 的动态'"
    @keydown.esc="more = false"
  >
    <header>
      <UiButton
        class="author"
        :title="'查看 ' + post.owner + ' 的空间'"
        @click="emit('visit', post.owner, author)"
      >
        <SpaceAvatar :qq="post.owner" :label="author" />
        <span
          ><strong>{{ author }}</strong
          ><small
            >{{
              mine ? "我的空间" : scope === "friends" ? "好友动态" : "QQ 空间"
            }}
            <template v-if="author !== post.owner">
              · {{ post.owner }}</template
            ></small
          ></span
        >
      </UiButton>
      <span v-if="post.private" class="badge"><LockKeyhole />仅自己</span>
      <UiButton
        class="dots"
        aria-label="更多操作"
        :aria-expanded="more"
        @click="more = !more"
        ><Ellipsis
      /></UiButton>
    </header>
    <div v-if="more" class="options">
      <UiButton @click="emit('visit', post.owner, author)"
        ><UserRound />查看空间</UiButton
      >
      <UiButton @click="copy(post.owner)"><Copy />复制 QQ 号</UiButton>
      <UiButton v-if="text" @click="copy(text)"><Copy />复制正文</UiButton>
    </div>
    <div v-if="text || !post.images.length || canExpand" class="content">
      <p v-if="text" :class="{ clipped: canExpand && !expanded }">{{ text }}</p>
      <small v-else-if="!post.images.length">暂未读取到正文</small>
      <UiButton
        v-if="canExpand"
        class="link"
        :disabled="loading"
        @click="expand"
        >{{ expanded ? "收起" : text ? "展开全文" : "查看正文" }}</UiButton
      >
      <small v-if="expanded && error && !shown"
        >{{ error }}
        <UiButton class="link" @click="reload()">重试</UiButton></small
      >
    </div>
    <div
      v-if="post.images.length"
      class="pictures"
      :class="{
        single: post.images.length === 1,
        pairs: [2, 4].includes(post.images.length),
      }"
    >
      <UiButton
        v-for="(src, i) in post.images"
        :key="i"
        :aria-label="'查看第 ' + (Number(i) + 1) + ' 张图片'"
        @click="picture = Number(i)"
      >
        <img
          :src="src"
          referrerpolicy="no-referrer"
          loading="lazy"
          decoding="async"
          alt="动态配图"
        />
      </UiButton>
    </div>
    <footer>
      <time>{{ post.time ? when(post.time) : "时间未知" }}</time>
      <div class="tools">
        <UiButton
          :class="{ liked }"
          :aria-label="liked ? '取消点赞' : '点赞'"
          :aria-pressed="liked"
          :title="liked ? '取消点赞' : '点赞'"
          :busy="pending.endsWith('like')"
          :disabled="blocked || !!pending"
          @click="submit({ action: liked ? 'unlike' : 'like', at: post.time })"
        >
          <ThumbsUp
            v-if="!pending.endsWith('like')"
            :fill="liked ? 'currentColor' : 'none'"
          /><span v-if="likes != null && likes > 0">{{ likes }}</span>
        </UiButton>
        <UiButton
          :class="{ selected: shown }"
          :aria-expanded="shown"
          :aria-label="shown ? '收起评论' : '查看评论'"
          :title="shown ? '收起评论' : '查看评论'"
          @click="showComments"
        >
          <MessageCircle /><span v-if="comments">{{ comments }}</span>
        </UiButton>
        <UiButton
          aria-label="复制动态链接"
          title="复制动态链接"
          @click="
            copy(
              'https://user.qzone.qq.com/' + post.owner + '/mood/' + post.tid,
            )
          "
          ><Forward
        /></UiButton>
      </div>
    </footer>
    <small v-if="unknown">上次点赞操作尚未确认，请在 QQ 空间核对。</small>
    <SpaceDiscussion
      ref="discussion"
      :login="login"
      :items="detail"
      :loading="loading"
      :error="error"
      :page="page"
      :open="shown"
      :blocked="blocked"
      :busy="!!pending"
      @reload="reload()"
      @send="submit"
      @page="page = $event"
      @visit="(id, name) => emit('visit', id, name)"
    />
  </article>
  <Sheet
    v-if="picture >= 0"
    center
    wide
    title="动态配图"
    :sub="author"
    @close="picture = -1"
  >
    <img
      :src="post.images[picture]"
      class="full-size"
      alt="动态配图"
      referrerpolicy="no-referrer"
    />
    <div class="row between" v-if="post.images.length > 1">
      <UiButton class="secondary" :disabled="!picture" @click="picture--"
        ><ChevronLeft />上一张</UiButton
      >
      <small>{{ picture + 1 }} / {{ post.images.length }}</small>
      <UiButton
        class="secondary"
        :disabled="picture === post.images.length - 1"
        @click="picture++"
        >下一张<ChevronRight
      /></UiButton>
    </div>
  </Sheet>
  <Sheet
    v-if="share"
    center
    title="复制内容"
    sub="请选中下方内容复制"
    @close="share = ''"
  >
    <UiTextarea
      aria-label="待复制内容"
      rows="4"
      data-focus
      readonly
      :value="share"
      @focus="($event.target as HTMLTextAreaElement).select()"
    />
  </Sheet>
</template>
<style scoped>
.q-post {
  --q-name: color-mix(in srgb, var(--sky) 66%, var(--ink));
  --q-fill: color-mix(in srgb, var(--ink) 4%, var(--surface));
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  min-width: 0;
  padding: 21px 24px 20px;
  container: post / inline-size;
}
header,
footer,
.tools,
.options {
  display: flex;
  align-items: center;
  gap: 8px;
}
header,
footer {
  justify-content: space-between;
}
.author {
  justify-content: flex-start;
  gap: 12px;
  min-width: 0;
  text-align: left;
}
.author span {
  display: grid;
  min-width: 0;
  gap: 2px;
}
.author strong,
.author small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.author strong {
  font-size: 16px;
  color: var(--q-name);
  font-weight: 660;
}
.author:hover strong,
.tools .selected,
.tools .liked {
  color: var(--brand);
}
.author small,
time {
  color: var(--muted);
  font-size: 13px;
}
.dots {
  margin-left: auto;
  flex: none;
}
.dots,
.tools button {
  min-height: 36px;
  min-width: 36px;
  padding: 0 6px;
  border-radius: 12px;
  gap: 6px;
  font-size: 14px;
  font-weight: 550;
}
.tools {
  gap: 13px;
}
.tools svg,
.dots svg {
  height: 21px;
  width: 21px;
  stroke-width: 1.7;
}
.dots:hover,
.tools button:enabled:hover,
.options button:hover {
  background: var(--soft);
  color: var(--brand);
}
.liked svg {
  animation: pop 0.33s var(--ease-spring);
}
@keyframes pop {
  0% {
    scale: 0.7;
  }
  55% {
    scale: 1.2;
  }
  100% {
    scale: 1;
  }
}
.options {
  flex-wrap: wrap;
  justify-content: flex-end;
  font-size: 13px;
  background: var(--q-fill);
  border-radius: 13px;
  padding: 5px;
}
.options button {
  padding: 7px 9px;
  border-radius: 10px;
}
.options svg,
.badge svg {
  width: 15px;
  height: 15px;
}
.content p {
  color: var(--ink);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 16px;
  line-height: 1.76;
}
.content .link {
  margin-top: 4px;
  font-size: 14px;
}
.clipped {
  display: -webkit-box;
  -webkit-line-clamp: 6;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.pictures {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 5px;
  width: min(100%, 456px);
}
.pictures.pairs {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  max-width: 385px;
}
.pictures button {
  overflow: hidden;
  border-radius: 10px;
  aspect-ratio: 1;
  background: var(--q-fill);
}
.pictures img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.24s var(--ease-smooth);
}
.pictures button:hover img {
  transform: scale(1.025);
}
.pictures.single {
  display: flex;
  width: fit-content;
  max-width: min(100%, 440px);
}
.pictures.single button {
  display: block;
  aspect-ratio: auto;
  min-height: 60px;
  max-width: 100%;
}
.pictures.single img {
  max-height: 384px;
  max-width: 100%;
  width: auto;
  height: auto;
  object-fit: contain;
}
.full-size {
  width: 100%;
  max-height: 68dvh;
  object-fit: contain;
  border-radius: 16px;
}
footer {
  margin: 0 0 -6px;
  flex-wrap: wrap;
}
@container studio (max-width:560px) {
  .q-post {
    padding: 16px;
    gap: 10px;
    --portrait: 38px;
  }
}
@container post (max-width:390px) {
  .tools {
    gap: 3px;
  }
  .tools button {
    gap: 4px;
    padding: 0 5px;
    font-size: 13px;
  }
  .content p {
    color: var(--ink);
    font-size: 15px;
  }
  time {
    font-size: 12px;
  }
  .author strong {
    font-size: 15px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .liked svg {
    animation: none;
  }
  .pictures button:hover img {
    transform: none;
  }
}
</style>
