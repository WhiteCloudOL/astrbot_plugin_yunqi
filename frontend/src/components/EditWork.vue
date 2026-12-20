<script setup lang="ts">
import {
  postDestinations,
  postVisibility,
  postLabel,
  publisherOption,
} from "../publication";
import PostPictures from "./PostPictures.vue";
import RoleAvatar from "./RoleAvatar.vue";
import SearchSelect from "./SearchSelect.vue";
import PublisherAccountSelect from "./PublisherAccountSelect.vue";
import AudiencePicker from "./AudiencePicker.vue";
import TimeWindowEditor from "./TimeWindowEditor.vue";
import { computed, ref } from "vue";
import {
  Paintbrush,
  Heart,
  Download,
  Save,
  Plus,
  ChevronRight,
  Sparkles,
  Trash2,
  Clock,
  ShieldCheck,
} from "@lucide/vue";
import {
  api,
  useDraft,
  go,
  bridge,
  action,
  current,
  state,
  exportFile,
  pick,
  when,
  paused,
  type Row,
} from "../state";
import { status, tint } from "../labels";
import Sheet from "./Sheet.vue";
import Thumb from "./Thumb.vue";
import Picker from "./Picker.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{ entry: Row; publisher?: Row }>();
const emit = defineEmits<{
  close: [];
  save: [id?: string];
  draw: [r: Row];
  moment: [asset: Row];
  task: [t: Row];
}>();
const { item, wall, seed } = props.entry;
const stage = item?.state === "unknown" ? "发布结果未知" : status[item?.state];
const d = useDraft(),
  f = computed<Row>(() => d.form);
const confirm = ref("");
const labels: Record<string, string> = {
  remove: "移除作品",
  remove_local: "删除本地记录",
  approve: "审核动态",
  schedule: "确认排期",
  revoke: "撤销动态",
  export: "导出稿件",
  publish: "允许公开使用",
  change: "限定可见范围",
};
const readonly =
  wall && item && ["publishing", "published", "unknown"].includes(item.state);
const title = computed(
  () =>
    labels[confirm.value] ||
    (wall ? (item ? "动态详情" : "新建动态") : "作品详情"),
);
const open = computed(
  () => wall && (f.value.visibility !== "private" || f.value.target !== "wall"),
);
const qq = computed(() => wall && f.value.target === "qzone");
const ext = computed(() => wall && f.value.target !== "wall");
const accounts = computed<Row[]>(() => props.publisher?.accounts || []);
const choices = computed(() =>
  accounts.value
    .filter((a) => a.target === f.value.target)
    .map(publisherOption),
);
const selected = computed(() =>
  choices.value.find((a) => a.value === f.value.publisher_key),
);
const destinations = computed(() =>
  Object.entries(postDestinations).map(([value, title]) => ({
    value,
    title,
    disabled:
      value !== "wall" && !accounts.value.some((a) => a.target === value),
  })),
);
const pictureCatalog = ref(new Map<string, Row>());
const pictures = computed<Row[]>(() => {
  if (!wall || !f.value.asset) return [];
  return [f.value.asset, ...f.value.extra_assets].map(
    (id) => pictureCatalog.value.get(id) || { id },
  );
});
const imageWarning = computed(() => {
  if (pictures.value.some((p) => !p.revision))
    return "部分配图暂不可用，请移除或重新选择。";
  if (open.value && pictures.value.some((p) => p.visibility !== "public"))
    return "当前配图仅限本地使用。请在作品详情中允许公开使用，或选择其他图片。";
  if (
    qq.value &&
    pictures.value.reduce((n, p) => n + (Number(p.size) || 0), 0) >
      12 * 1024 * 1024
  )
    return "配图合计超过 12 MiB，请减少图片或选用更小的作品。";
  return "";
});
const restricted = computed(
  () => open.value && props.publisher?.permitted === false,
);
const incomplete = computed(
  () =>
    wall &&
    (!f.value.body?.trim() ||
      imageWarning.value ||
      restricted.value ||
      (ext.value && !selected.value)),
);
const suspended = computed(
  () =>
    ext.value &&
    (!current.value?.delivery ||
      state.host.guard ||
      paused.value ||
      !props.publisher?.enabled),
);
function updatePictures(rows: Row[]) {
  for (const p of rows) pictureCatalog.value.set(p.id, p);
  f.value.asset = rows[0]?.id || "";
  f.value.extra_assets = rows.slice(1).map((p) => p.id);
}
function destination() {
  f.value.publisher_key =
    choices.value.length === 1 ? choices.value[0].value : "";
  f.value.visibility = f.value.target === "misskey" ? "followers" : "private";
}
const members = [
  "id",
  "revision",
  "title",
  "visibility",
  "event",
  "contact",
  "description",
  "favorite",
  "reference",
];
const draftFields = [
  "id",
  "revision",
  "body",
  "event",
  "asset",
  "extra_assets",
  "publisher_key",
  "target",
  "visibility",
  "schedule_at",
];
function reset(fresh = true) {
  const init = wall
    ? {
        body: "",
        event: "",
        asset: "",
        extra_assets: [],
        publisher_key: "",
        visibility: "private",
        target: "wall",
        schedule_at: null,
      }
    : {};
  const source = seed?.asset
    ? "new/asset/" + seed.asset
    : seed?.event
      ? "new/event/" + seed.event
      : "new";
  d.open(
    (wall ? "moment/" : "asset/") + (item?.id || source),
    {
      ...init,
      ...(item ? pick(item, wall ? draftFields : members) : {}),
      ...seed,
    },
    fresh,
  );
  if (!wall) return;
  for (const picture of item?.image_items || [])
    pictureCatalog.value.set(picture.id, picture);
  if (props.entry.picture)
    pictureCatalog.value.set(props.entry.picture.id, props.entry.picture);
  if (d.restored) {
    // Drafts keep identifiers only. Refresh metadata for any unsaved selection.
    f.value.extra_assets ??= [];
    f.value.publisher_key ??= "";
    for (const { id } of pictures.value.filter((pic) => !pic.revision)) {
      api("works", { id }, true)
        .then(({ items }) => {
          if (items[0] && !pictureCatalog.value.has(id))
            pictureCatalog.value.set(id, items[0]);
        })
        .catch(() => {});
    }
  }
}
reset(!!readonly);
function visibility() {
  if (f.value.visibility !== "contact" && !item.contact) f.value.contact = "";
}
function save() {
  if (
    !confirm.value &&
    !wall &&
    f.value.visibility !== item.visibility &&
    f.value.visibility !== "private"
  ) {
    confirm.value = f.value.visibility === "public" ? "publish" : "change";
    return;
  }
  action(
    async () => {
      const x = await api(
        wall ? "moment_save" : "asset_save",
        confirm.value === "remove"
          ? { ...pick(item, members), visibility: "removed", reference: false }
          : f.value,
      );
      d.discard();
      emit("save", wall ? x.id : undefined);
    },
    confirm.value === "remove"
      ? "已移除作品"
      : wall
        ? "已保存草稿"
        : "作品已更新",
  );
}
function change(act: string) {
  if (act === "remove_local")
    return action(async () => {
      await api("batch_remove", {
        collection: "moments",
        items: [pick(item, ["id", "revision"])],
        confirm: true,
      });
      d.discard();
      emit("save");
    }, "已删除本地动态记录");
  if (act === "export")
    return action(async () => {
      await exportFile("moment", { id: item.id, item_revision: item.revision });
      confirm.value = "";
    }, "已生成稿件");
  if (!wall || ["change", "publish", "remove"].includes(act)) return save();
  action(
    async () => {
      await api("moment_change", {
        id: item.id,
        revision: item.revision,
        action: act,
        confirm: true,
      });
      d.discard();
      emit("save", act === "approve" ? item.id : undefined);
    },
    act === "approve"
      ? "已审核，可设置发布时间"
      : act === "schedule"
        ? "已安排发布时间"
        : act === "favorite"
          ? "已更新收藏"
          : "已撤销",
  );
}
function download() {
  action(async () => {
    await bridge().download(
      "file",
      {
        world: state.active,
        epoch: current.value!.epoch,
        id: item.id,
        revision: item.revision,
      },
      "yunqi-work.png",
    );
  });
}
</script>
<template>
  <Sheet
    :title="title"
    :sub="
      item
        ? when(item.created_at) +
          ' · ' +
          (wall ? stage : item.width + ' × ' + item.height)
        : undefined
    "
    @close="emit('close')"
  >
    <Thumb
      v-if="!wall"
      :id="item.id"
      :revision="item.revision"
      class="media-large"
    />
    <div v-if="ext && selected && (readonly || confirm)" class="row softbox">
      <RoleAvatar
        v-if="qq"
        :account="selected.avatarKey"
        :label="selected.title"
      />
      <div class="stack tight">
        <small>发布账号</small>
        <strong>{{ selected.title }}</strong>
        <small v-if="selected.description">{{ selected.description }}</small>
      </div>
    </div>
    <div v-if="confirm" class="stack">
      <article v-if="wall" class="softbox stack tight">
        <p class="quote">{{ item.body }}</p>
        <PostPictures
          :pictures="pictures"
          :qzone="qq"
          :shared="open"
          readonly
        />
        <b>{{ postLabel(item) }}</b>
        <span v-if="ext && !selected">原发布账号不可用</span>
        <p v-if="confirm !== 'remove_local' || item.schedule_at">
          {{ item.schedule_at ? when(item.schedule_at) : "确认排期后尽快处理" }}
        </p>
      </article>
      <p v-if="confirm === 'approve'" class="callout">
        审核通过后可安排发布。更改文案或素材后需重新审核。
      </p>
      <p v-else-if="confirm === 'revoke'" class="callout warn">
        将取消审核和排期。已提交到平台的内容需在平台撤回。
      </p>
      <p v-else-if="confirm === 'remove_local'" class="callout warn">
        将删除云栖本地记录。已提交平台的动态需到平台管理。
      </p>
      <p v-else-if="confirm === 'export'">导出文案和可公开使用的配图。</p>
      <p
        v-else-if="confirm === 'schedule'"
        :class="['callout', ext ? 'warn' : '']"
      >
        {{
          ext
            ? "到期后将发布到" +
              (qq ? " QQ 空间" : " Misskey") +
              "。发布后请在对应平台管理。"
            : "到期后仅保存到本地动态墙。"
        }}
      </p>
      <p v-else-if="confirm === 'publish'" class="callout warn">
        请确认作品、说明和素材来源均已获准公开。保存后，符合条件的主动消息可能立即使用这张图。
      </p>
      <p v-else-if="confirm === 'change'" class="callout warn">
        保存后仅能向该对象分享，不能再改为公开或转给其他人。
      </p>
      <p v-else>移除作品后，关联动态需重新审核，待发消息会重新检查配图。</p>
    </div>
    <template v-else>
      <div v-if="d.restored" class="callout">
        已恢复草稿。<button class="link" @click="reset()">
          使用最近保存的版本
        </button>
      </div>
      <template v-if="!wall">
        <label class="field"
          >作品名称<input data-focus v-model.trim="f.title" maxlength="120"
        /></label>
        <label class="field"
          >说明<textarea v-model.trim="f.description" maxlength="600" />
        </label>
        <div class="field">
          所属活动<Picker
            v-if="!item.event"
            op="events"
            v-model="f.event"
            nullable
            placeholder="独立作品"
          /><small v-else>已固定原活动，不能更换来源</small>
        </div>
        <label class="field"
          >可见范围<SearchSelect
            v-model="f.visibility"
            @change="visibility"
            label="可见范围"
            :options="[
              { value: 'private', title: '私有，不用于主动分享' },
              { value: 'contact', title: '指定对象' },
              {
                value: 'character',
                title: '角色生活作品',
                disabled: !!item.contact,
              },
              {
                value: 'public',
                title: '可公开使用',
                disabled: !!item.restricted || !!item.contact,
              },
            ]"
        /></label>
        <div class="field" v-if="f.visibility === 'contact'">
          指定对象
          <AudiencePicker
            kind="target"
            v-if="!item.contact"
            v-model="f.contact"
          />
          <button class="link" v-else @click="go('people', { id: f.contact })">
            查看绑定对象<ChevronRight />
          </button>
        </div>
        <p class="fine" v-if="item.restricted || item.contact">
          引用过受限资料，不能改为公开。
        </p>
        <div class="row between">
          允许用作绘图参考<Toggle v-model="f.reference" label="允许绘图参考" />
        </div>
        <div class="row between">
          收藏作品<Toggle v-model="f.favorite" label="收藏作品" />
        </div>
        <div class="row wrap" v-if="!d.dirty">
          <button class="secondary" v-if="!item.contact" @click="download">
            <Download />下载
          </button>
          <button
            class="soft"
            v-if="item.reference"
            @click="emit('draw', item)"
          >
            <Paintbrush />用这张图编辑
          </button>
          <button
            class="soft"
            v-if="!item.contact"
            @click="emit('moment', item)"
          >
            <Plus />配图写动态
          </button>
        </div>
        <p class="fine">保存作品变更会取消与上一版本关联的动态审批。</p>
      </template>
      <template v-else>
        <template v-if="item">
          <div class="row between">
            <span :class="['badge', tint(item.state)]">{{ stage }}</span>
            <button
              class="link"
              :disabled="d.dirty || !!state.busy"
              @click="change('favorite')"
            >
              <Heart :fill="item.favorite ? 'currentColor' : 'none'" />{{
                item.favorite ? "取消收藏" : "收藏"
              }}
            </button>
          </div>
          <div class="callout warn" v-if="item.state === 'unknown'">
            发布结果未知。请到平台查看，云栖不会自动重发。
          </div>
          <div class="callout" v-else-if="item.state === 'local'">
            已保存到本地动态墙。
          </div>
          <div class="callout" v-else-if="item.state === 'published'">
            {{ qq ? "说说已发布" : "平台已确认发布"
            }}<span v-if="item.receipt"> · {{ item.receipt }}</span>
          </div>
          <div class="callout warn" v-else-if="item.state === 'failed'">
            未能提交。请检查发布账号和配图，保存后重新审核。
          </div>
        </template>
        <label class="field"
          >动态正文<textarea
            v-model="f.body"
            rows="6"
            maxlength="1500"
            :readonly="readonly"
          />
        </label>
        <template v-if="readonly">
          <PostPictures
            :pictures="pictures"
            :qzone="qq"
            :shared="open"
            readonly
          />
          <div class="softbox stack tight">
            <b>{{ postLabel(f) }}</b>
            <span v-if="ext && !selected">原发布账号不可用</span>
            <small>排期 · {{ when(f.schedule_at) }}</small>
          </div>
        </template>
        <template v-else>
          <div class="fields">
            <label class="field"
              >发布位置<SearchSelect
                v-model="f.target"
                @change="destination"
                label="发布位置"
                :options="destinations"
                :disabled="pictures.length > 1"
            /></label>
            <label class="field"
              >可见范围<SearchSelect
                v-model="f.visibility"
                label="可见范围"
                :options="postVisibility[f.target]"
            /></label>
          </div>
          <small v-if="pictures.length > 1"
            >多图动态仅支持 QQ 空间。保留一张配图后可切换发布位置。</small
          >
          <div v-if="ext" class="field">
            发布账号
            <PublisherAccountSelect
              v-model="f.publisher_key"
              label="发布账号"
              :options="choices"
              placeholder="请选择发布账号"
              :error="
                f.publisher_key && !selected && publisher
                  ? '原账号不可用，请重新选择。'
                  : undefined
              "
            />
          </div>
          <div class="field">
            关联活动<Picker
              v-model="f.event"
              op="events"
              nullable
              placeholder="不附活动"
              :filter="
                (x) =>
                  !open ||
                  (x.visibility === 'public' && x.status === 'finished')
              "
            />
          </div>
          <PostPictures
            :pictures="pictures"
            :qzone="qq"
            :shared="open"
            :warning="imageWarning"
            @update="updatePictures"
          />
          <TimeWindowEditor mode="instant" v-model:start="f.schedule_at" />
          <button
            v-if="open && f.event"
            class="soft"
            @click="
              emit('task', { kind: 'moment', ref: f.event, asset: f.asset })
            "
          >
            <Sparkles />根据公开活动另拟草稿
          </button>
          <div
            class="callout warn"
            v-if="restricted || (ext && publisher?.enabled === false)"
          >
            {{
              restricted
                ? "全局或角色设置限制了公开分享。"
                : "当前角色尚未开启审核后外发动态，可先保存草稿。"
            }}
            <button class="link" @click="go('space')">
              发布设置<ChevronRight />
            </button>
          </div>
          <div class="callout warn" v-else-if="suspended">
            平台发布已暂停，可先保存草稿。
            <button
              class="link"
              v-if="!current?.delivery"
              @click="go('policy', { focus: 'delivery' })"
            >
              主动消息设置<ChevronRight />
            </button>
          </div>
        </template>
        <div class="row wrap" v-if="item && !d.dirty">
          <button
            class="secondary"
            v-if="item.visibility !== 'private'"
            @click="confirm = 'export'"
          >
            <Download />导出
          </button>
          <button
            class="link danger-text"
            v-if="!readonly && item.state !== 'revoked'"
            @click="confirm = 'revoke'"
          >
            撤销这条动态
          </button>
        </div>
      </template>
    </template>
    <template #footer>
      <button
        class="tertiary danger-text"
        v-if="!wall && !confirm"
        @click="confirm = 'remove'"
      >
        <Trash2 />移除
      </button>
      <button
        class="tertiary danger-text"
        v-else-if="wall && item && item.state !== 'publishing' && !confirm"
        @click="confirm = 'remove_local'"
      >
        <Trash2 />删除本地记录
      </button>
      <span class="grow" />
      <button
        class="secondary"
        @click="confirm ? (confirm = '') : emit('close')"
      >
        返回
      </button>
      <button
        v-if="confirm"
        :class="
          ['remove', 'remove_local', 'revoke'].includes(confirm)
            ? 'destructive'
            : 'primary'
        "
        @click="change(confirm)"
        :disabled="
          !!state.busy ||
          (confirm === 'approve' && !!incomplete) ||
          (confirm === 'schedule' && (!!incomplete || suspended))
        "
      >
        {{
          confirm === "schedule" && ext
            ? "确认对外排期"
            : "确认" +
              (confirm === "schedule"
                ? "本地排期"
                : confirm === "publish" || confirm === "change"
                  ? "保存"
                  : labels[confirm])
        }}
      </button>
      <button
        v-else-if="wall && item?.state === 'draft' && !d.dirty"
        class="primary"
        @click="confirm = 'approve'"
        :disabled="!!incomplete || !!state.busy"
      >
        <ShieldCheck />审核
      </button>
      <button
        v-else-if="wall && item?.state === 'approved' && !d.dirty"
        class="primary"
        :disabled="!!state.busy || !!incomplete || suspended"
        @click="confirm = 'schedule'"
      >
        <Clock />{{ ext ? "排期发布" : "排到本地墙" }}
      </button>
      <button
        v-else-if="!readonly"
        class="primary"
        @click="save"
        :disabled="!!state.busy || (wall ? !!incomplete : !f.title)"
      >
        <Save />{{ wall ? "保存草稿" : "保存作品" }}
      </button>
    </template>
  </Sheet>
</template>
