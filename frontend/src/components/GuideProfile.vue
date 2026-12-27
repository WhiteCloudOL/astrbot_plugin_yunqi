<script setup lang="ts">
import { ref, computed, defineAsyncComponent } from "vue";
import {
  Sparkles,
  ChevronDown,
  PencilLine,
  Undo2,
  BookHeart,
  X,
} from "@lucide/vue";
import type { GuideProfile } from "../setupGuide";
import { state, current, worldTitle, clone, type Row } from "../state";
import { profileFields, profileSections } from "../personaProfile";
import DayBand from "../ui/DayBand.vue";
import PersonaField from "./PersonaField.vue";
import SearchSelect from "./SearchSelect.vue";
import RoleAvatar from "./RoleAvatar.vue";
const PersonaImport = defineAsyncComponent(() => import("./PersonaImport.vue"));
const props = defineProps<{
  draft: GuideProfile;
  catalog: Row;
  initialProvider?: string;
  bookProvider?: string;
}>();
const show = ref(false),
  manual = ref(false),
  books = ref(false);
const category = ref("profile");
const groups = Object.fromEntries(
  Object.entries(profileSections).map(([k, v]) => [k, v.title]),
);
const fields = computed(() =>
  profileSections[category.value as keyof typeof profileSections].keys.filter(
    (k) => !["label", "aliases"].includes(k),
  ),
);
const changed = computed(() =>
  Object.keys(props.draft.config).filter(
    (k) =>
      JSON.stringify(props.draft.original[k]) !==
      JSON.stringify(props.draft.config[k]),
  ),
);
function apply(patch: Row) {
  Object.assign(props.draft.config, patch);
}
function reset() {
  props.draft.config = clone(props.draft.original);
}
</script>
<template>
  <section class="editor">
    <div class="profile-heading">
      <RoleAvatar :label="worldTitle(current)" :account="current?.avatar_key" />
      <div class="description">
        <h2>{{ worldTitle(current) }}<small>角色档案</small></h2>
        <p>
          从 AstrBot 人设「{{
            current?.persona_name
          }}」提取资料和作息，逐项确认后加入草稿。
        </p>
      </div>
      <UiButton class="primary" :disabled="!!state.busy" @click="show = true"
        ><Sparkles />从人设生成</UiButton
      >
    </div>
    <div v-if="changed.length" class="approved">
      <span>已调整 {{ changed.length }} 项</span>
      <UiButton class="link" @click="reset"><Undo2 />还原档案</UiButton>
    </div>
    <div class="fields field-pairs">
      <PersonaField
        v-for="name in ['label', 'aliases']"
        :key="name"
        :name="name"
        :target="draft.config"
        :base="draft.original"
        v-bind="profileFields[name]"
        :placeholder="
          name === 'label'
            ? current?.persona_name
            : profileFields[name].placeholder
        "
        restore="还原本次更改"
      />
    </div>
    <UiButton class="expand" :aria-expanded="manual" @click="manual = !manual"
      ><PencilLine />编辑更多资料与作息<ChevronDown
    /></UiButton>
    <div class="disclosure" :class="{ expanded: manual }" :inert="!manual">
      <div>
        <div class="stack">
          <SearchSelect v-model="category" label="档案分组" :options="groups" />
          <div :key="category" class="fields field-pairs">
            <PersonaField
              v-for="key in fields"
              :key="key"
              v-bind="profileFields[key]"
              :name="key"
              :target="draft.config"
              :base="draft.original"
              :class="{ 'wide-field': profileFields[key].span }"
              restore="还原本次更改"
            />
          </div>
          <DayBand
            title="休息"
            :labels="['休息时间', '起床时间']"
            v-model:start="draft.config.sleep"
            v-model:end="draft.config.wake"
          />
          <div class="fields field-pairs">
            <PersonaField
              v-for="key in ['sleep', 'wake']"
              :key="key"
              kind="time"
              :name="key"
              :target="draft.config"
              :base="draft.original"
              :title="key === 'sleep' ? '休息时间' : '起床时间'"
              restore="还原本次更改"
            />
          </div>
          <p
            v-if="
              !draft.config.sleep ||
              !draft.config.wake ||
              (draft.config.sleep === draft.config.wake &&
                (draft.config.sleep !== draft.original.sleep ||
                  draft.config.wake !== draft.original.wake))
            "
            class="danger-text"
            role="alert"
          >
            请设置不同的休息时间和起床时间。
          </p>
          <div v-if="draft.config.anchors.length" class="stack tight">
            <strong>固定事项</strong>
            <span v-for="(item, i) in draft.config.anchors" :key="i"
              >{{ item.start }} – {{ item.end }}　{{ item.title }}</span
            >
          </div>
        </div>
      </div>
    </div>
    <div class="book-setup">
      <div class="row between wrap">
        <div class="grow">
          <strong>世界书</strong
          ><small>可选 · 整理人设里的地点、人物关系和世界观</small>
        </div>
        <UiButton
          class="secondary"
          :disabled="!!state.busy"
          @click="books = true"
          ><BookHeart />{{
            draft.books.length ? "重新生成世界书" : "从人设生成世界书"
          }}</UiButton
        >
      </div>
      <p v-if="draft.books.length">
        待导入
        {{ draft.books.length }} 条。重新选择会替换这批草稿，已有条目不变。
      </p>
      <div
        v-for="(book, i) in draft.books"
        :key="i"
        class="row between draft-book"
      >
        <details class="grow">
          <summary>{{ book.title }}</summary>
          <p>{{ book.body }}</p>
          <small>{{
            book.always ? "无需关键词" : book.keywords.join("、")
          }}</small>
        </details>
        <UiButton
          class="icon"
          :aria-label="'移除草稿 ' + book.title"
          @click="draft.books.splice(i, 1)"
          ><X
        /></UiButton>
      </div>
    </div>
    <PersonaImport
      v-if="books"
      kind="books"
      stage-books
      :preference="draft.config.book_preference"
      :initial-provider="bookProvider"
      :catalog="catalog"
      @close="books = false"
      @staged="draft.books = $event"
    />
    <PersonaImport
      v-if="show"
      kind="profile"
      :profile="draft.config"
      :defaults="draft.defaults"
      :preference="draft.config.profile_preference"
      :initial-provider="initialProvider"
      :catalog="catalog"
      @apply="apply"
      @close="show = false"
    />
  </section>
</template>
<style scoped>
.book-setup {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 9px;
  border-top: 1px solid var(--line);
  padding-top: 15px;
}
.book-setup .grow {
  flex-basis: 205px;
}
.book-setup .secondary {
  font-size: 13px;
}
.book-setup p,
.book-setup small {
  display: block;
  margin-top: 4px;
  line-height: 1.6;
  color: var(--muted);
  font-size: 13px;
}
.draft-book {
  background: var(--subtle);
  padding: 7px 12px;
  border-radius: 13px;
  overflow-wrap: anywhere;
}
.draft-book summary {
  cursor: pointer;
  font-weight: 600;
}
.editor {
  min-width: 0;
  container: profile/inline-size;
  display: grid;
  gap: 14px;
  grid-template-columns: minmax(0, 1fr);
}
.profile-heading,
.approved,
.expand,
.profile-heading h2 {
  display: flex;
  align-items: center;
  gap: 12px;
}
.profile-heading {
  background: linear-gradient(110deg, var(--soft), var(--subtle));
  border-radius: 18px;
  padding: 18px;
}
.profile-heading .avatar {
  width: 52px;
  height: 52px;
  flex-shrink: 0;
}
.description {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.description h2 {
  font-size: 17px;
  gap: 8px;
  flex-wrap: wrap;
}
.description small {
  font-size: 12px;
  font-weight: 550;
  color: var(--brand);
}
.description p {
  font-size: 13px;
  margin-top: 5px;
  line-height: 1.65;
  color: var(--muted);
}
.approved {
  color: var(--ok);
  font-weight: 600;
  font-size: 13px;
  justify-content: space-between;
}
.expand {
  gap: 8px;
  color: var(--accent);
  font-size: 14px;
  font-weight: 570;
  padding-block: 6px;
}
.expand svg {
  width: 16px;
  height: 16px;
}
.expand svg:last-child {
  margin-left: auto;
  transition: transform 0.25s var(--ease-smooth);
}
.expand[aria-expanded="true"] svg:last-child {
  transform: rotate(180deg);
}
.disclosure {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.32s var(--ease-smooth);
}
.disclosure.expanded {
  grid-template-rows: 1fr;
}
.disclosure > div {
  overflow: hidden;
  min-height: 0;
}
.disclosure .stack {
  padding: 4px;
}
.fields .wide-field {
  grid-column: 1/-1;
}
@container profile (max-width:560px) {
  .profile-heading {
    flex-wrap: wrap;
    padding: 16px;
  }
  .profile-heading .primary {
    width: 100%;
  }
  .fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
