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
  Image as Picture,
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
  editor.value = { wall: true };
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
  openId.value = "";
}
function save(id?: string) {
  editor.value = undefined;
  list.load();
  if (id) openId.value = id;
}
function addMoment(picture: Row) {
  switchTab("moments");
  editor.value = { wall: true, picture, seed: { asset: picture.id } };
}
function upload(e: Event) {
  const input = e.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  input.value = "";
  const key = snapshot();
  action(async () => {
    if (file.size > 12 * 1024 * 1024)
      throw new Error("请选择 12 MB 以内的静态图片。");
    const y = await bridge().upload(
      "media/" + current.value!.id + "/" + current.value!.epoch,
      file,
    );
    if (key !== snapshot()) throw new Passed();
    if (!y.id) throw new Error(y.message || "图片没有上传成功");
    const v = await api("works", { id: y.id }, true);
    if (!v.items[0]) throw new Error("图片暂不可用，请刷新。");
    editor.value = {
      wall: false,
      item: v.items[0],
      seed: {
        title: file.name.replace(/\.\w+$/, "").slice(0, 120) || "新作品",
      },
    };
    list.load();
  }, "已保存为私有作品");
}
const timer = window.setInterval(() => {
  if (
    !document.hidden &&
    wall.value &&
    !batch.selecting &&
    !editor.value &&
    !state.busy &&
    list.rows.length <= 24 &&
    list.rows.some((x) => ["publishing", "scheduled"].includes(x.state))
  )
    list.load(false, true);
}, 12000);
onBeforeUnmount(() => clearInterval(timer));
</script>
<template>
  <div class="stack">
    <div class="toolbar">
      <div class="segmented">
        <button :class="{ active: !wall }" @click="switchTab('works')">
          作品库</button
        ><button :class="{ active: wall }" @click="switchTab('moments')">
          空间动态
        </button>
      </div>
      <div class="row wrap">
        <button class="link" @click="queue({})"><History />任务</button>
        <template v-if="!wall">
          <button class="secondary" @click="go('drawing')">
            <Settings2 />绘图设置
          </button>
          <button
            class="secondary"
            @click="incoming?.click()"
            :disabled="!!state.busy"
          >
            <ImagePlus />上传作品
          </button>
          <input
            hidden
            type="file"
            accept="image/jpeg,image/png,image/webp"
            ref="incoming"
            @change="upload"
          />
          <button class="primary" @click="draw({})"><Brush />绘图与编辑</button>
        </template>
        <button class="primary" v-else @click="newer"><Plus />起草动态</button>
      </div>
    </div>
    <Feedback v-if="error" :error="error" @retry="reload()" />
    <div class="callout row between wrap" v-if="wall && data">
      <span class="grow"
        >{{ data.publisher.message
        }}<small
          v-if="data.publisher.available && data.publisher.enabled === false"
        >
          · 当前仅可起草</small
        ></span
      >
      <button class="link" @click="go('space')">
        发布设置<ChevronRight />
      </button>
    </div>
    <div v-if="pending.error.value" class="callout bad">
      {{ pending.error.value }}
      <button class="link" @click="pending.reload()">重试</button>
    </div>
    <div class="row wrap" v-if="wall">
      <button
        type="button"
        v-for="(label, key) in scopes"
        :key="key"
        :class="feed === key ? 'primary' : 'secondary'"
        :aria-pressed="feed === key"
        @click="feed = key"
      >
        {{ label }}
      </button>
    </div>
    <SpaceFeed
      v-if="wall && feed !== 'local' && data"
      :key="feed"
      :scope="feed"
      v-model:account="browseAccount"
      :preferred="data.space_status?.account"
      :accounts="data.publisher.accounts"
    />
    <section v-else-if="!wall || feed === 'local'" class="card stack">
      <div class="toolbar">
        <Filter
          v-model="list.search"
          :placeholder="wall ? '搜索动态正文' : '搜索作品名称'"
        />
        <div class="row wrap">
          <label class="select-quiet"
            ><SearchSelect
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
          /></label>
          <button
            class="tertiary"
            :class="{ 'danger-text': favorite }"
            :aria-pressed="favorite"
            @click="favorite = !favorite"
          >
            <Heart :fill="favorite ? 'currentColor' : 'none'" />只看收藏
          </button>
          <button
            class="secondary"
            :aria-pressed="batch.selecting"
            @click="batch.startOrStop"
          >
            <ListChecks />{{ batch.selecting ? "退出批量" : "批量管理" }}
          </button>
          <button
            class="icon"
            title="刷新"
            aria-label="刷新列表"
            @click="
              batch.stop();
              list.load();
              if (wall) reload(true);
            "
          >
            <RefreshCw />
          </button>
        </div>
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
      <div class="tiles" v-if="list.rows.length">
        <div v-for="x in list.rows" :key="x.id" class="work-tile">
          <label v-if="batch.selecting" class="tile-select">
            <input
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
          <button
            class="tile"
            :class="{ selected: batch.selecting && batch.checked(x) }"
            :disabled="batch.selecting && batch.disabled(x)"
            :aria-pressed="batch.selecting ? batch.checked(x) : undefined"
            @click="
              batch.selecting ? batch.toggle(x) : (editor = { item: x, wall })
            "
          >
            <Thumb
              v-if="!wall || x.asset_revision"
              :id="wall ? x.asset : x.id"
              :revision="wall ? x.asset_revision : x.revision"
              :alt="x.title || '动态配图'"
            />
            <div v-else class="blank-art"><Picture /></div>
            <span class="caption">
              <strong class="clamp">{{ wall ? x.body : x.title }}</strong>
              <span class="row wrap between">
                <small>{{ when(x.created_at) }}</small><Heart
                  v-if="x.favorite"
                  class="danger-text"
                  fill="currentColor"
                />
              </span>
              <span class="row wrap"
                ><span
                  :class="['badge', tint(wall ? x.state : x.visibility)]"
                  >{{
                    wall && x.state === "unknown"
                      ? "发布结果未知"
                      : status[wall ? x.state : x.visibility]
                  }}</span
                ><small v-if="wall"
                  >{{ postLabel(x)
                  }}<template v-if="x.image_items?.length">
                    · {{ x.image_items.length }} 图</template
                  ></small
                ><small v-else>{{ x.width }} × {{ x.height }}</small></span
              >
            </span>
          </button>
        </div>
      </div>
      <More
        :list="list"
        :empty="wall ? '没有符合条件的动态' : '没有符合条件的作品'"
        :description="
          wall
            ? '写一条动态，搭配作品库里的图片。'
            : '上传静态图片，或用绘图服务创作。'
        "
      />
    </section>
  </div>
  <EditWork
    v-if="editor"
    :key="editor.item?.id || editor.seed?.asset || 'new'"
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
.work-tile {
  position: relative;
  min-width: 0;
}
.work-tile:nth-child(n + 24) {
  content-visibility: auto;
  contain-intrinsic-block-size: auto 225px;
}
.work-tile .tile {
  width: 100%;
}
.tile.selected {
  border-color: var(--focus);
  outline: 2px solid var(--focus);
  outline-offset: -2px;
}
.tile-select {
  position: absolute;
  z-index: 1;
  top: 10px;
  left: 10px;
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px;
  cursor: pointer;
}
</style>
