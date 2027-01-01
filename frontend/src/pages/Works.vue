<script setup lang="ts">
import SearchSelect from "../components/SearchSelect.vue";
import {
  computed,
  ref,
  onBeforeUnmount,
  watch,
  defineAsyncComponent,
} from "vue";
import {
  Plus,
  ImagePlus,
  Brush,
  History,
  Heart,
  Images,
  Send,
  MessageCircleHeart,
  Sparkles,
  PencilLine,
  Settings2,
  ChevronRight,
  RefreshCw,
  ListChecks,
} from "@lucide/vue";
import {
  state,
  current,
  go,
  bridge,
  action,
  api,
  useLoad,
  useList,
  when,
  notice,
  snapshot,
  Passed,
  type Row,
} from "../state";
import { status, tint } from "../labels";
import { postLabel } from "../publication";
import Feedback from "../components/Feedback.vue";
import More from "../components/More.vue";
import Filter from "../components/Filter.vue";
import Thumb from "../components/Thumb.vue";
import RoleAvatar from "../components/RoleAvatar.vue";
import BatchRemove from "../components/BatchRemove.vue";
import { useBatchRemove } from "../batchRemove";
const EditWork = defineAsyncComponent(
  () => import("../components/EditWork.vue"),
);
const DrawingStudio = defineAsyncComponent(
  () => import("../components/DrawingStudio.vue"),
);
const WorkQueue = defineAsyncComponent(
  () => import("../components/WorkQueue.vue"),
);
const SpaceFeed = defineAsyncComponent(
  () => import("../components/SpaceFeed.vue"),
);
const feed = ref("local");
const browseAccount = ref("");
const visiting = ref({ qq: "", name: "" });
const sources = ref<HTMLElement>();
function visit(qq: string, name: string) {
  visiting.value = { qq, name: name === qq ? "" : name };
  feed.value = "qq";
  if (sources.value && sources.value.getBoundingClientRect().top < 64)
    sources.value.scrollIntoView({ block: "start" });
}
const scopes = {
  local: "本地动态",
  own: "我的空间",
  friends: "好友动态",
  qq: "指定 QQ",
};
const tab = ref<string>(state.args.tab || "works");
const incoming = ref<HTMLInputElement>(),
  favorite = ref(false),
  filter = ref("");
const wall = computed(() => tab.value === "moments");
const list = useList(
  () => tab.value,
  () => ({ favorite: favorite.value, status: filter.value, limit: 24 }),
);
const batch = useBatchRemove(
  list,
  () => tab.value,
  () => [favorite.value, filter.value, list.search],
  (item) => !wall.value || item.state !== "publishing",
  (item) => (wall.value ? item.body.slice(0, 80) : item.title),
);
const { data, error, reload } = useLoad(() => api("models", {}, true));
const editor = ref<Row>(),
  task = ref<Row>(),
  drawing = ref<Row | undefined>(state.args.draw ? {} : undefined);
const openId = ref<string>(state.args.id || "");
let interaction = 0;
watch([editor, drawing, task, tab, feed, () => batch.selecting], () => {
  interaction++;
  if (
    editor.value ||
    drawing.value ||
    task.value ||
    feed.value !== "local" ||
    batch.selecting
  )
    openId.value = "";
});
const pending = useLoad(
  async () => (openId.value ? api(tab.value, { id: openId.value }, true) : {}),
  () => openId.value,
);
watch(pending.data, (v) => {
  if (!openId.value || !v) return;
  if (v.items?.length) editor.value = { item: v.items[0], wall: wall.value };
  else notice("该作品已移除或不在当前可见范围内。");
  openId.value = "";
});
if (state.args.new)
  editor.value = {
    wall: true,
    seed: {
      event: state.args.event || "",
      visibility: state.args.event ? "public" : "private",
    },
  };
function newer() {
  editor.value = {
    wall: true,
    seed:
      feed.value !== "local" && browseAccount.value
        ? {
            target: "qzone",
            publisher_key: browseAccount.value,
            visibility: "private",
          }
        : undefined,
  };
}
function queue(t: Row) {
  editor.value = undefined;
  drawing.value = undefined;
  task.value = t;
}
function draw(r: Row) {
  editor.value = undefined;
  drawing.value = r;
}
function switchTab(t: string) {
  if (tab.value === t) return;
  feed.value = "local";
  tab.value = t;
  list.search = "";
  filter.value = "";
  favorite.value = false;
  openId.value = "";
}
function save(id?: string) {
  if (editor.value?.wall && !wall.value) switchTab("moments");
  else if (editor.value?.wall && feed.value !== "local") {
    feed.value = "local";
    list.load();
  } else list.load();
  editor.value = undefined;
  if (id) openId.value = id;
}
function addMoment(picture: Row) {
  editor.value = { wall: true, picture, seed: { asset: picture.id } };
}
function upload(e: Event) {
  const input = e.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  input.value = "";
  const key = snapshot();
  const start = interaction;
  const visit = state.visit;
  action(async () => {
    if (file.size > 12 * 1024 * 1024)
      throw new Error("请选择 12 MB 以内的静态图片。");
    const y = await bridge().upload(
      "media/" + current.value!.id + "/" + current.value!.epoch,
      file,
    );
    if (key !== snapshot()) throw new Passed();
    if (!y.id) throw new Error(y.message || "图片没有上传成功");
    if (visit !== state.visit) return;
    list.load();
    if (start !== interaction) return;
    const v = await api("works", { id: y.id }, true);
    if (start !== interaction) return;
    if (!v.items[0]) throw new Error("图片暂不可用，请刷新。");
    editor.value = {
      wall: false,
      item: v.items[0],
      seed: {
        title: file.name.replace(/\.\w+$/, "").slice(0, 120) || "新作品",
      },
    };
  }, "已保存为私有作品");
}
const timer = window.setInterval(() => {
  if (
    !document.hidden &&
    wall.value &&
    feed.value === "local" &&
    !batch.selecting &&
    !editor.value &&
    !state.busy &&
    list.rows.length <= 24 &&
    list.rows.some((x) => ["publishing", "scheduled"].includes(x.state))
  )
    list.load(false, true);
}, 12000);
onBeforeUnmount(() => {
  interaction++;
  clearInterval(timer);
});
</script>
<template>
  <div class="stack studio-home">
    <header class="studio-tools">
      <div v-rail class="segmented library" role="group" aria-label="创作内容">
        <UiButton
          type="button"
          :class="{ active: !wall }"
          :aria-pressed="!wall"
          @click="switchTab('works')"
          ><Images />作品库</UiButton
        >
        <UiButton
          type="button"
          :class="{ active: wall }"
          :aria-pressed="wall"
          @click="switchTab('moments')"
          ><MessageCircleHeart />空间动态</UiButton
        >
      </div>
      <div class="studio-actions">
        <UiButton class="soft history-btn" @click="queue({})"
          ><History />任务</UiButton
        >
        <template v-if="!wall">
          <UiButton class="secondary config-btn" @click="go('drawing')">
            <Settings2 />绘图设置
          </UiButton>
          <UiButton
            class="secondary"
            @click="incoming?.click()"
            :disabled="!!state.busy"
          >
            <ImagePlus />上传作品
          </UiButton>
          <UiInput
            hidden
            type="file"
            accept="image/jpeg,image/png,image/webp"
            ref="incoming"
            @change="upload"
          />
          <UiButton class="primary" @click="draw({})"
            ><Brush />绘图与编辑</UiButton
          >
        </template>
        <UiButton class="primary" v-else @click="newer"
          ><Plus />起草动态</UiButton
        >
      </div>
    </header>
    <Feedback v-if="error" :error="error" @retry="reload()" />
    <div v-if="pending.error.value" class="callout bad">
      {{ pending.error.value }}
      <UiButton class="link" @click="pending.reload()">重试</UiButton>
    </div>
    <div
      class="feeds segmented"
      ref="sources"
      v-if="wall"
      v-rail
      role="group"
      aria-label="空间来源"
    >
      <UiButton
        type="button"
        v-for="(label, key) in scopes"
        :key="key"
        :class="{ active: feed === key }"
        :aria-pressed="feed === key"
        @click="
          batch.stop();
          feed = key;
        "
      >
        {{ label }}
      </UiButton>
    </div>
    <div
      class="availability row between wrap"
      v-if="wall && data && feed === 'local'"
    >
      <span class="grow"
        >{{ data.publisher.message
        }}<small
          v-if="data.publisher.available && data.publisher.enabled === false"
        >
          · 当前仅可起草</small
        ></span
      >
      <UiButton class="link" @click="go('space')">
        空间与互动设置<ChevronRight />
      </UiButton>
    </div>
    <SpaceFeed
      v-if="wall && feed !== 'local' && data"
      :key="feed"
      :scope="feed"
      v-model:account="browseAccount"
      :preferred="data.space_status?.account"
      :accounts="data.publisher.accounts"
      :visiting="visiting"
      @visit="visit"
      @compose="newer"
    />
    <section v-else-if="!wall || feed === 'local'" class="stack library-main">
      <div class="card library-tools">
        <Filter
          v-model="list.search"
          :placeholder="wall ? '搜索动态正文' : '搜索作品名称'"
        />
        <div class="state-select">
          <SearchSelect
            v-model="filter"
            label="状态筛选"
            :options="[
              { value: '', title: '全部状态' },
              ...(wall
                ? [
                    'draft',
                    'approved',
                    'scheduled',
                    'publishing',
                    'local',
                    'published',
                    'revoked',
                    'failed',
                    'unknown',
                  ]
                : ['public', 'character', 'contact', 'private']
              ).map((value) => ({
                value,
                title: value === 'unknown' ? '发布结果未知' : status[value],
              })),
            ]"
          />
        </div>
        <UiButton
          class="favorite-filter"
          :class="{ active: favorite }"
          :aria-pressed="favorite"
          @click="favorite = !favorite"
        >
          <Heart :fill="favorite ? 'currentColor' : 'none'" />只看收藏
        </UiButton>
        <UiButton
          class="batch-filter"
          :aria-pressed="batch.selecting"
          @click="batch.startOrStop"
        >
          <ListChecks />{{ batch.selecting ? "退出批量" : "批量管理" }}
        </UiButton>
        <UiButton
          class="icon refresh"
          title="刷新"
          aria-label="刷新列表"
          @click="
            batch.stop();
            list.load();
            if (wall) reload(true);
          "
        >
          <RefreshCw />
        </UiButton>
      </div>
      <BatchRemove
        :batch="batch"
        :noun="wall ? '动态' : '作品'"
        :warning="
          wall
            ? '删除云栖本地记录。已提交平台的动态需到平台管理，发布中的动态暂不可删除。'
            : '移除作品后，关联动态需重新审核，待发消息会重新检查配图。'
        "
      />
      <div class="gallery" :class="{ moments: wall }" v-if="list.rows.length">
        <article
          v-for="x in list.rows"
          :key="x.id"
          class="card artwork"
          :class="{ selected: batch.selecting && batch.checked(x) }"
        >
          <label v-if="batch.selecting" class="tile-select">
            <UiInput
              type="checkbox"
              :checked="batch.checked(x)"
              :disabled="batch.disabled(x)"
              :aria-label="
                batch.eligible(x)
                  ? '选择 ' + batch.caption(x)
                  : '发布中，暂不可删除'
              "
              @change="batch.toggle(x)"
            />
          </label>
          <UiButton
            type="button"
            class="work-open"
            :class="{ post: wall }"
            :aria-pressed="batch.selecting ? batch.checked(x) : undefined"
            :disabled="batch.selecting && batch.disabled(x)"
            @click="
              batch.selecting ? batch.toggle(x) : (editor = { item: x, wall })
            "
          >
            <template v-if="!wall">
              <span class="paper">
                <Thumb
                  :id="x.id"
                  :revision="x.revision"
                  :alt="x.title || '作品'"
                />
                <span v-if="x.favorite" class="favorite-mark" title="已收藏"
                  ><Heart aria-label="已收藏" fill="currentColor"
                /></span>
              </span>
              <span class="artwork-caption">
                <strong class="clamp">{{ x.title || "未命名作品" }}</strong>
                <span class="specs"
                  ><time>{{ when(x.created_at) }}</time
                  ><span>{{ x.width }} × {{ x.height }}</span></span
                >
                <span class="row wrap"
                  ><span :class="['badge', tint(x.visibility)]">{{
                    status[x.visibility]
                  }}</span>
                  <span v-if="x.reference" class="reference"
                    ><Sparkles />可作参考</span
                  ></span
                >
              </span>
            </template>
            <template v-else>
              <span class="post-head">
                <RoleAvatar
                  :account="
                    data?.publisher.accounts.find(
                      (a: Row) => a.key === x.publisher_key,
                    )?.avatar_key
                  "
                  :label="current?.persona_name || '我'"
                />
                <b class="post-author">{{
                  data?.publisher.accounts.find(
                    (a: Row) => a.key === x.publisher_key,
                  )?.nickname ||
                  current?.persona_name ||
                  "我"
                }}</b>
                <span :class="['badge', tint(x.state)]">{{
                  x.state === "unknown" ? "发布结果未知" : status[x.state]
                }}</span>
                <Heart
                  v-if="x.favorite"
                  aria-label="已收藏"
                  class="danger-text"
                  fill="currentColor"
                />
              </span>
              <strong class="post-body">{{ x.body || "图片动态" }}</strong>
              <span v-if="x.image_items?.length" class="post-pictures">
                <template
                  v-for="pic in x.image_items.slice(0, 4)"
                  :key="pic.id"
                >
                  <Thumb
                    v-if="pic.revision"
                    :id="pic.id"
                    :revision="pic.revision"
                    :alt="pic.title || '动态配图'"
                  />
                  <span v-else class="missing"><Images />图片已移除</span>
                </template>
                <small v-if="x.image_items.length > 4"
                  >+{{ x.image_items.length - 4 }}</small
                >
              </span>
              <span class="post-meta"
                ><time>{{ when(x.created_at) }}</time
                ><span
                  >{{ postLabel(x)
                  }}<template v-if="x.image_items?.length">
                    · {{ x.image_items.length }} 图</template
                  ></span
                ><ChevronRight
              /></span>
            </template>
          </UiButton>
          <footer v-if="!wall && !batch.selecting">
            <UiButton
              type="button"
              class="open-detail"
              :title="'查看并编辑' + x.title"
              @click="editor = { item: x, wall: false }"
              ><PencilLine />详情</UiButton
            >
            <UiButton
              type="button"
              v-if="x.reference"
              class="paint"
              @click="draw(x)"
              ><Brush />绘图</UiButton
            >
            <UiButton
              type="button"
              v-if="!x.contact"
              class="write"
              @click="addMoment(x)"
              ><Send />写动态</UiButton
            >
          </footer>
        </article>
      </div>
      <More
        :list="list"
        :empty="
          filter || favorite || list.search
            ? '没有符合条件的' + (wall ? '动态' : '作品')
            : wall
              ? '还没有动态'
              : '作品库还是空的'
        "
        :description="
          filter || favorite || list.search
            ? '换个筛选条件，或查看全部。'
            : wall
              ? '起草一条动态，可以搭配作品库里的图片。'
              : '上传已有图片，或从一段画面描述开始。'
        "
      >
        <UiButton
          type="button"
          v-if="filter || favorite || list.search"
          class="soft"
          @click="
            filter = list.search = '';
            favorite = false;
          "
          >清空筛选</UiButton
        >
        <UiButton type="button" v-else-if="wall" class="soft" @click="newer"
          ><Plus />起草动态</UiButton
        >
        <UiButton
          type="button"
          v-else
          class="soft"
          :disabled="!!state.busy"
          @click="incoming?.click()"
          ><ImagePlus />上传第一件作品</UiButton
        >
      </More>
    </section>
  </div>
  <EditWork
    v-if="editor"
    :key="
      (editor.wall ? 'moment/' : 'asset/') +
      (editor.item?.id || editor.seed?.asset || editor.seed?.event || 'new')
    "
    :entry="editor"
    :publisher="data?.publisher"
    @close="editor = undefined"
    @save="save"
    @draw="draw"
    @moment="addMoment"
    @task="queue"
  />
  <DrawingStudio
    v-if="drawing"
    :seed="drawing"
    @close="drawing = undefined"
    @tasks="queue({})"
  />
  <WorkQueue v-if="task" :task="task" @close="task = undefined" />
</template>

<style scoped>
.studio-home {
  container: studio / inline-size;
  min-width: 0;
  gap: 17px;
}
.studio-tools,
.studio-actions,
.artwork footer,
.specs,
.post-head,
.post-meta,
.reference {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  flex-wrap: wrap;
}
.studio-tools,
.specs {
  justify-content: space-between;
}
.studio-actions .ui-button {
  font-size: 14px;
  min-height: 42px;
  padding-inline: 15px;
}
.studio-actions .history-btn {
  padding-inline: 12px;
}
.library,
.feeds {
  display: flex;
  outline: 1px solid var(--line);
  outline-offset: -1px;
  background: var(--surface);
  border-radius: 999px;
}
.library button,
.feeds button {
  flex: 1 0 auto;
  min-height: 38px;
  padding-inline: 18px;
  gap: 7px;
  white-space: nowrap;
  font-size: 14px;
}
.library svg,
.studio-tools svg {
  width: 17px;
  height: 17px;
}
.feeds {
  scroll-margin-top: 88px;
  width: fit-content;
  max-width: 100%;
  overflow-x: auto;
}
.library-tools {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(128px, 18%) auto auto 40px;
  align-items: center;
  gap: 13px;
  padding: 16px 20px;
}
.state-select {
  min-width: 0;
}
.state-select :deep(.selectlike),
.library-tools :deep(.filter) {
  background: var(--subtle);
  border: 1px solid var(--line);
  border-radius: 13px;
  min-height: 42px;
}
.library-tools :deep(.filter:focus-within) {
  border-color: var(--berry);
}
.library-tools :deep(.filter input:focus) {
  box-shadow: none;
}
.library-tools button {
  gap: 6px;
  font-size: 14px;
  min-height: 39px;
  color: var(--muted);
  font-weight: 550;
  white-space: nowrap;
  border-radius: 13px;
}
.library-tools button svg {
  width: 17px;
  height: 17px;
}
.library-tools .favorite-filter,
.library-tools .batch-filter {
  padding-inline: 12px;
}
.library-tools button[aria-pressed="true"],
.library-tools button:hover {
  background: var(--soft);
  color: var(--brand);
}
.library-tools button.favorite-filter.active {
  background: var(--pink);
  color: var(--red);
}
.gallery {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px;
  min-width: 0;
}
.artwork {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 10px;
  transition:
    border-color var(--motion),
    box-shadow var(--motion);
}
.artwork:nth-child(n + 24) {
  content-visibility: auto;
  contain-intrinsic-block-size: auto 370px;
}
.artwork.selected {
  outline: 2px solid var(--berry);
  background: var(--soft);
}
.tile-select {
  position: absolute;
  z-index: 1;
  top: 21px;
  left: 21px;
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  background: var(--surface);
  border-radius: 12px;
  cursor: pointer;
  border: 1px solid var(--line);
}
.work-open {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  justify-content: flex-start;
  width: 100%;
  min-width: 0;
  flex: 1;
  gap: 0;
  border-radius: 16px;
  white-space: normal;
  text-align: left;
  padding: 0;
  color: var(--ink);
  font-weight: 500;
}
.paper {
  display: grid;
  position: relative;
  aspect-ratio: 1.38;
  overflow: hidden;
  border-radius: 16px;
  min-width: 0;
  background: linear-gradient(
    130deg,
    var(--soft),
    var(--subtle),
    var(--lilac-bg)
  );
}
.paper :deep(.thumb) {
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  position: absolute;
  inset: 0;
}
.paper :deep(img) {
  object-fit: contain;
  transition: transform 0.32s var(--ease-smooth);
}
.favorite-mark {
  position: absolute;
  right: 10px;
  top: 10px;
  background: var(--surface);
  width: 32px;
  height: 32px;
  border-radius: 50%;
  box-shadow: var(--shadow);
  color: var(--red);
  display: grid;
  place-items: center;
}
.favorite-mark svg,
.post-head svg {
  width: 17px;
  height: 17px;
}
.artwork-caption {
  display: grid;
  gap: 7px;
  padding: 14px 8px;
  min-width: 0;
}
.artwork-caption strong {
  font-size: 17px;
  font-weight: 650;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.specs,
.reference,
.post-head time,
.post-meta {
  font-size: 12px;
  color: var(--muted);
  font-weight: 450;
  line-height: 1.55;
  font-variant-numeric: tabular-nums;
}
.reference {
  gap: 4px;
}
.reference svg {
  width: 14px;
  height: 14px;
}
.artwork footer {
  margin-inline: 5px;
  padding: 9px 0 1px;
  border-top: 1px solid var(--line);
  gap: 5px;
  justify-content: space-between;
}
.artwork footer button {
  font-size: 13px;
  font-weight: 550;
  flex: 1 1 auto;
  gap: 6px;
  color: var(--muted);
  min-height: 36px;
  padding: 4px 8px;
  border-radius: 12px;
  white-space: nowrap;
}
.artwork footer svg {
  width: 15px;
  height: 15px;
}
.artwork footer .write {
  background: var(--soft);
  color: var(--brand);
}
.artwork footer .paint {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.availability {
  padding: 12px 18px;
  background: var(--mint);
  color: var(--ok);
  border-radius: 16px;
  font-size: 14px;
}
.availability .link {
  color: inherit;
  font-weight: 600;
}
.gallery.moments {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.gallery.moments .artwork {
  padding: 20px;
}
.moments .tile-select {
  left: auto;
  right: 14px;
  top: 14px;
}
.work-open.post {
  gap: 14px;
}
.post-head {
  gap: 10px;
}
.post-author {
  flex: 1;
  min-width: 0;
  font-size: 15px;
  color: var(--sky);
  text-overflow: ellipsis;
  overflow: hidden;
  white-space: nowrap;
}
.post-meta time {
  margin-right: auto;
}
.tile-select + .post .post-head {
  padding-right: 40px;
}
.post-body {
  display: -webkit-box;
  line-height: 1.8;
  font-size: 16px;
  font-weight: 550;
  white-space: pre-wrap;
  overflow: hidden;
  overflow-wrap: anywhere;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
}
.post-pictures {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
  position: relative;
}
.post-pictures :deep(.thumb),
.missing {
  background: var(--subtle);
  border-radius: 13px;
  aspect-ratio: 1;
}
.post-pictures :deep(.thumb:only-child) {
  grid-column: span 2;
  aspect-ratio: 1.45;
}
.missing {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  color: var(--muted);
  font-size: 12px;
}
.post-pictures small {
  position: absolute;
  bottom: 5px;
  right: 5px;
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--surface);
  color: var(--ink);
}
.post-meta {
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}
.post-meta svg {
  margin-left: auto;
  width: 16px;
  height: 16px;
}
@media (hover: hover) {
  .artwork:hover,
  .artwork:focus-within {
    border-color: color-mix(in srgb, var(--berry) 64%, var(--line));
  }
  .work-open:hover strong {
    color: var(--brand);
  }
  .work-open:hover .paper :deep(img) {
    transform: scale(1.025);
  }
  .artwork footer button:hover {
    color: var(--brand);
    background: var(--tint);
  }
}
@container studio (max-width:930px) {
  .gallery {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 15px;
  }
  .studio-actions .ui-button {
    font-size: 13px;
    padding-inline: 11px;
  }
  .library-tools {
    grid-template-columns: minmax(0, 1fr) 133px auto auto 38px;
    gap: 7px;
    padding: 14px;
  }
  .library-tools .favorite-filter,
  .library-tools .batch-filter {
    padding-inline: 8px;
    font-size: 13px;
  }
}
@container studio (max-width:735px) {
  .studio-actions {
    width: 100%;
    gap: 7px;
  }
  .studio-actions .ui-button {
    flex: 1 1 auto;
  }
  .library-tools {
    grid-template-columns: minmax(0, 1fr) minmax(0, 0.85fr) 44px;
    padding: 13px 15px;
  }
  .library-tools :deep(.filter) {
    grid-column: 1/3;
    grid-row: 1;
  }
  .library-tools .refresh {
    grid-column: 3;
    grid-row: 1;
  }
  .library-tools .batch-filter {
    grid-column: 2/-1;
  }
  .state-select {
    grid-column: 1/-1;
    grid-row: 2;
  }
  .library-tools .favorite-filter,
  .library-tools .batch-filter {
    background: var(--subtle);
  }
  .library-tools button[aria-pressed="true"] {
    background: var(--soft);
  }
  .library,
  .feeds {
    width: 100%;
  }
  .gallery.moments {
    grid-template-columns: minmax(0, 1fr);
  }
}
@container studio (max-width:590px) {
  .studio-actions {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .studio-actions .ui-button {
    padding-inline: 7px;
    font-size: 14px;
  }
  .studio-actions input[hidden] {
    display: none;
  }
  .studio-home {
    gap: 13px;
  }
  .gallery {
    gap: 11px;
  }
  .artwork {
    padding: 7px;
    border-radius: 18px;
  }
  .paper {
    border-radius: 13px;
    aspect-ratio: 1;
  }
  .artwork-caption {
    padding: 10px 4px;
    gap: 7px;
  }
  .artwork-caption strong {
    font-size: 15px;
  }
  .artwork-caption .row {
    gap: 5px;
  }
  .artwork-caption .badge,
  .reference {
    font-size: 11px;
  }
  .artwork-caption .specs {
    gap: 1px;
  }
  .artwork footer {
    margin-inline: 2px;
    padding-top: 7px;
  }
  .artwork footer button {
    padding: 6px;
    margin: 0;
    min-width: 32px;
    min-height: 35px;
    font-size: 12px;
    gap: 4px;
  }
  .artwork footer button svg {
    display: none;
  }
  .favorite-mark {
    width: 25px;
    height: 25px;
    top: 6px;
    right: 6px;
  }
  .favorite-mark svg {
    width: 14px;
    height: 14px;
  }
  .availability {
    padding: 11px 13px;
    font-size: 13px;
  }
  .feeds button {
    font-size: 13px;
    padding-inline: 9px;
  }
  .gallery.moments .artwork {
    padding: 17px;
  }
}
@container studio (max-width:315px) {
  .gallery {
    grid-template-columns: 1fr;
  }
  .feeds button {
    font-size: 12px;
    padding-inline: 7px;
  }
}
</style>
