<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { RefreshCw, Send, X } from "@lucide/vue";
import { when, type Row } from "../state";
import Feedback from "./Feedback.vue";
import RoleAvatar from "./RoleAvatar.vue";

const props = defineProps<{
  login: Row;
  open: boolean;
  blocked: boolean;
  busy: boolean;
  items?: Row;
  loading: boolean;
  error: string;
  page: number;
}>();
const emit = defineEmits<{
  reload: [];
  page: [page: number];
  send: [payload: Row];
  visit: [id: string, name: string];
}>();
const draft = ref(""),
  edit = ref(false),
  target = ref<Row>(),
  field = ref<HTMLElement>();
const name = (a: Row) => a.name || (a.author === "0" ? "空间用户" : a.author);
const addressing = computed(() => target.value?.reply || target.value?.root);
function clear() {
  draft.value = "";
  edit.value = false;
  target.value = undefined;
}
defineExpose({ clear });
function reply(root: Row, child?: Row) {
  target.value = { root, reply: child, page: props.page };
  edit.value = true;
  nextTick(() => field.value?.querySelector("textarea")?.focus());
}
function send() {
  const text = draft.value.trim();
  if (!text || props.busy || props.blocked) return;
  const t = target.value;
  emit(
    "send",
    t
      ? {
          action: "reply",
          text,
          page: t.page,
          parent_id: t.root.id,
          parent_author: t.root.author,
          reply_id: t.reply?.id || "",
          reply_author: t.reply?.author || "",
        }
      : { action: "comment", text },
  );
}
function canReply(a: Row) {
  return a.id && /^[1-9][0-9]{4,11}$/.test(a.author);
}
watch(
  () => props.open,
  (open) => {
    if (!open && !draft.value) clear();
  },
);
</script>
<template>
  <div v-if="open" class="discussion">
    <header>
      <b>评论</b>
      <UiButton
        aria-label="刷新评论"
        title="刷新评论"
        :disabled="loading || busy"
        @click="emit('reload')"
        ><RefreshCw
      /></UiButton>
    </header>
    <Feedback
      v-if="error || (loading && !items)"
      :loading="loading"
      :error="error"
      @retry="emit('reload')"
    />
    <small v-else-if="!items?.items?.length">暂时还没有可见评论</small>
    <div
      v-for="(root, i) in items?.items"
      :key="root.author + '/' + root.id + '/' + i"
      class="thread"
    >
      <div
        v-for="(entry, j) in [root, ...root.replies]"
        :key="j"
        class="line"
        :class="{ nested: j > 0 }"
      >
        <p>
          <UiButton
            class="person"
            :disabled="entry.author === '0'"
            @click="emit('visit', entry.author, entry.name)"
            >{{ name(entry) }}</UiButton><template v-if="j > 0">
            回复 <b>{{ entry.reply_name || name(root) }}</b></template
          >：{{ entry.text || "（非文字评论）" }}
        </p>
        <div class="footnote">
          <time v-if="entry.time">{{ when(entry.time) }}</time>
          <UiButton
            v-if="
              !blocked &&
              canReply(root) &&
              (!j || (canReply(entry) && entry.name))
            "
            :disabled="busy"
            :aria-label="'回复 ' + name(entry)"
            @click="reply(root, j ? entry : undefined)"
            >回复</UiButton
          >
        </div>
      </div>
    </div>
    <div v-if="page > 1 || items?.more" class="row between paging">
      <UiButton
        class="link"
        :disabled="page <= 1 || loading || busy"
        @click="emit('page', page - 1)"
        >上一页</UiButton
      >
      <small>第 {{ page }} 页</small>
      <UiButton
        class="link"
        :disabled="!items?.more || page >= 50 || loading || busy"
        @click="emit('page', page + 1)"
        >下一页</UiButton
      >
    </div>
  </div>
  <div v-if="!blocked" ref="field" class="respond">
    <RoleAvatar :account="login.avatar_key" :label="login.nickname || '我'" />
    <div class="editor">
      <div v-if="addressing" class="reply-target">
        <span>回复 {{ name(addressing) }} · {{ addressing.text }}</span>
        <UiButton
          aria-label="取消回复对象"
          :disabled="busy"
          @click="target = undefined"
          ><X
        /></UiButton>
      </div>
      <UiTextarea
        v-model="draft"
        :rows="edit ? 2 : 1"
        :class="{ editing: edit }"
        :disabled="busy"
        aria-label="评论内容"
        maxlength="500"
        placeholder="说点什么吧…"
        @focus="edit = true"
        @keydown.esc.stop="!draft && clear()"
        @keydown.ctrl.enter.prevent="send"
      />
      <div class="send-bar" v-if="edit">
        <small>{{ draft.length }} / 500</small>
        <UiButton :disabled="busy" @click="clear">取消</UiButton>
        <UiButton
          class="primary"
          :disabled="!draft.trim() || busy"
          @click="send"
          ><Send />{{ addressing ? "发送回复" : "发表评论" }}</UiButton
        >
      </div>
    </div>
  </div>
</template>
<style scoped>
.discussion {
  border-radius: 15px;
  background: var(--q-fill);
  padding: 10px 16px 14px;
  display: grid;
  gap: 8px;
  grid-template-columns: minmax(0, 1fr);
  font-size: 14px;
  animation: reveal 0.2s var(--ease-smooth);
}
.discussion header,
.footnote,
.send-bar,
.reply-target,
.respond {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.discussion header {
  justify-content: space-between;
}
.discussion header button,
.reply-target button {
  color: var(--muted);
  min-width: 30px;
  min-height: 30px;
}
.discussion svg,
.respond svg {
  width: 15px;
  height: 15px;
}
.line p {
  color: var(--ink);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.65;
}
.person,
.line b {
  color: var(--q-name);
  font-weight: 650;
}
.person {
  display: inline;
  overflow-wrap: anywhere;
  text-align: left;
}
.person:hover,
.footnote button:hover,
.discussion header button:hover {
  color: var(--brand);
}
.footnote {
  font-size: 12px;
  color: var(--muted);
  gap: 14px;
}
.footnote button {
  font-size: 13px;
  color: var(--q-name);
  min-height: 28px;
}
.nested {
  margin: 3px 0 0 12px;
  padding-left: 12px;
  border-left: 2px solid var(--line);
}
.respond {
  align-items: flex-start;
  scroll-margin-block: 100px;
  gap: 10px;
}
.respond :deep(.avatar) {
  width: 30px;
  height: 30px;
  flex: none;
  margin-top: 4px;
  border-radius: 50%;
}
.editor {
  min-width: 0;
  flex: 1;
}
.editor textarea {
  display: block;
  box-shadow: none;
  background: var(--q-fill);
  border: 1px solid transparent;
  padding: 8px 13px;
  font-size: 14px;
  line-height: 20px;
  min-height: 38px;
  height: 38px;
  resize: none;
  overflow: hidden;
  border-radius: 11px;
  transition:
    height 0.18s var(--ease-smooth),
    border-color 0.2s;
}
.editor textarea.editing {
  height: 76px;
  overflow: auto;
  border-color: var(--border);
  background: var(--surface);
}
.editor textarea:focus {
  border-color: var(--berry);
}
.send-bar {
  justify-content: flex-end;
  gap: 12px;
  margin-top: 10px;
  flex-wrap: wrap;
  font-size: 13px;
}
.send-bar small {
  margin-right: auto;
  font-size: 12px;
  white-space: nowrap;
}
.send-bar .primary {
  font-size: 13px;
  min-height: 34px;
  padding: 5px 13px;
  gap: 5px;
}
.reply-target {
  color: var(--brand);
  font-size: 13px;
  justify-content: space-between;
  margin-bottom: 4px;
}
.reply-target span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@keyframes reveal {
  from {
    opacity: 0;
    transform: translateY(-3px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .discussion {
    animation: none;
  }
  .editor textarea {
    transition: none;
  }
}
</style>
