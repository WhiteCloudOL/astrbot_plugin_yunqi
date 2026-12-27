<script setup lang="ts">
import { computed } from "vue";
import {
  Check,
  UserRoundPlus,
  UserRoundMinus,
  Undo2,
  MonitorSmartphone,
} from "@lucide/vue";
import { state, type Row, type useList } from "../state";
import AudienceLabel from "./AudienceLabel.vue";
import Filter from "./Filter.vue";
import More from "./More.vue";

const props = defineProps<{
  list: ReturnType<typeof useList>;
  kind: "active" | "excluded" | "candidate";
  blocked: boolean;
}>();
const emit = defineEmits<{
  change: [row: Row, mode: "add" | "exclude" | "inherit"];
}>();
const names: Record<string, string> = {
  aiocqhttp: "QQ",
  qq_official: "QQ 官方",
  qq_official_webhook: "QQ 官方",
  lark: "飞书",
  telegram: "Telegram",
  discord: "Discord",
  wecom: "企业微信",
};
const grouped = computed(() => {
  const channels = new Map<string, { title: string; people: Row[] }>();
  for (const row of props.list.rows) {
    const key = JSON.stringify([row.platform, row.adapter, row.login]);
    if (!channels.has(key)) {
      const name = names[row.platform] || row.platform;
      const title = [name, row.adapter === name ? "" : row.adapter, row.login]
        .filter(Boolean)
        .join(" · ");
      channels.set(key, { title: title || "其他平台", people: [] });
    }
    channels.get(key)!.people.push(row);
  }
  return channels;
});
const disabled = computed(
  () => !!state.busy || props.blocked || props.list.loading,
);
const empty = computed(() =>
  props.list.search.trim()
    ? "没有匹配的用户"
    : {
        active: "还没有主要用户",
        excluded: "暂无排除的用户",
        candidate: "暂无可添加的用户",
      }[props.kind],
);
</script>
<template>
  <div
    :class="['primary-list stack tight', { candidate: kind === 'candidate' }]"
  >
    <div class="lookup row wrap">
      <slot />
      <small
        v-if="(kind === 'candidate' || list.search.trim()) && !list.error"
        role="status"
        >{{
          list.loading
            ? "查找中…"
            : (list.search.trim() ? "找到 " : "共 ") +
              list.summary.total +
              " 人"
        }}</small
      >
      <Filter v-model="list.search" placeholder="搜索备注、昵称或账号" />
    </div>
    <section v-for="[key, group] in grouped" :key="key" class="platform">
      <h3 class="platform-heading">
        <MonitorSmartphone aria-hidden="true" /><span>{{ group.title }}</span>
      </h3>
      <div v-for="p in group.people" :key="p.id" class="identity">
        <div class="row person"><AudienceLabel :person="p" grouped /></div>
        <div class="meta">
          <span v-if="p.source === 'admin'" class="badge brand"
            >管理员继承</span
          >
          <span v-else-if="p.source === 'custom'" class="badge good"
            >手动添加</span
          >
          <span v-else-if="p.source === 'excluded'" class="badge quiet"
            >已排除</span
          >
          <span v-else-if="p.admin" class="badge quiet">管理员</span>

          <small
            v-if="p.source === 'admin' && p.inherited_contexts < p.contexts"
            class="scope"
          >
            覆盖 {{ p.inherited_contexts }} / {{ p.contexts }} 个会话
          </small>
          <small v-else-if="p.contexts > 1" class="scope"
            >{{ p.contexts }} 个会话</small
          >
        </div>
        <div class="actions">
          <UiButton
            v-if="kind === 'candidate'"
            class="soft"
            :disabled="disabled"
            @click="emit('change', p, 'add')"
          >
            <UserRoundPlus />添加
          </UiButton>
          <template v-else>
            <UiButton
              v-if="p.source === 'admin' && p.inherited_contexts < p.contexts"
              class="soft"
              :disabled="disabled"
              :title="
                '手动设为主要用户，覆盖当前登录账号下全部 ' +
                p.contexts +
                ' 个会话'
              "
              @click="emit('change', p, 'add')"
            >
              <UserRoundPlus />全会话生效
            </UiButton>
            <UiButton
              v-if="p.source === 'excluded' || p.source === 'custom'"
              class="secondary"
              :disabled="disabled"
              @click="emit('change', p, 'inherit')"
            >
              <Undo2 v-if="p.inherited_contexts > 0" /><Check
                v-else-if="p.source === 'excluded'"
              /><UserRoundMinus v-else />
              {{
                p.inherited_contexts > 0
                  ? "恢复继承"
                  : p.source === "excluded"
                    ? "取消排除"
                    : "移除"
              }}
            </UiButton>
            <UiButton
              v-if="p.source === 'admin' || (p.source === 'custom' && p.admin)"
              class="secondary"
              :disabled="disabled"
              @click="emit('change', p, 'exclude')"
            >
              <UserRoundMinus />排除
            </UiButton>
          </template>
        </div>
      </div>
    </section>

    <More
      :list="list"
      :empty="empty"
      :description="
        list.search.trim()
          ? ''
          : kind === 'candidate'
            ? '这里只列出已与当前角色互动、尚未加入名单的用户。'
            : kind === 'excluded'
              ? '在主要用户名单中排除的用户会出现在这里。'
              : '可以手动添加互动过的用户，或开启管理员继承。'
      "
    >
      <UiButton v-if="list.search.trim()" class="link" @click="list.search = ''"
        >清空筛选</UiButton
      >
    </More>
  </div>
</template>
<style scoped>
.primary-list {
  container: roster / inline-size;
  min-width: 0;
}
.lookup .filter {
  flex: 1 1 220px;
  min-width: 0;
  max-width: 365px;
  margin-left: auto;
}
.candidate .lookup small {
  order: 3;
}
.candidate .lookup .filter {
  max-width: none;
}
.lookup small {
  flex: none;
  min-width: 60px;
}
.platform-heading,
.actions,
.meta {
  display: flex;
  align-items: center;
  gap: 8px;
}
.platform {
  min-width: 0;
  padding-top: 5px;
}
.platform-heading {
  color: var(--muted);
  font-size: 13px;
  font-weight: 550;
  gap: 7px;
  overflow-wrap: anywhere;
  padding-block: 4px;
}
.platform-heading:after {
  content: "";
  height: 1px;
  flex: 1;
  background: var(--line);
  margin-left: 5px;
}
.platform-heading svg {
  width: 15px;
  height: 15px;
  flex: none;
}
.identity {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(175px, 1fr) minmax(230px, 1fr);
  align-items: center;
  min-width: 0;
  gap: 16px;
  padding: 14px 2px;
}
.identity + .identity {
  border-top: 1px solid var(--line);
}
.identity:last-child {
  padding-bottom: 4px;
}
.person {
  min-width: 0;
  gap: 11px;
}
.person :deep(.avatar) {
  width: 41px;
  height: 41px;
}
.person :deep(strong) {
  font-size: 15px;
}
.person :deep(small) {
  font-size: 13px;
  margin-top: 3px;
}
.meta {
  min-width: 0;
  flex-wrap: wrap;
}
.meta .badge {
  font-size: 12px;
  font-weight: 550;
  white-space: nowrap;
}
.scope {
  font-size: 13px;
  overflow-wrap: anywhere;
}
.actions {
  min-width: 0;
  justify-content: flex-end;
}
.actions button {
  font-size: 13px;
  gap: 5px;
  padding: 7px 12px;
  white-space: nowrap;
  min-height: 37px;
}
.actions svg {
  width: 16px;
  height: 16px;
}
.primary-list :deep(.empty) {
  min-height: 130px;
  padding: 18px 6px;
}
.primary-list :deep(.empty p) {
  font-size: 13px;
}
@container roster (max-width:755px) {
  .identity {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 4px 8px;
  }
  .meta {
    padding-left: 52px;
    gap: 5px 7px;
    grid-row: 2;
  }
  .meta:empty {
    display: none;
  }
  .meta .badge {
    min-height: 22px;
    font-size: 12px;
    padding: 3px 8px;
  }
  .actions {
    grid-column: 2;
    grid-row: 1/3;
  }
  .scope {
    font-size: 12px;
  }
}
@container roster (max-width:530px) {
  .lookup {
    gap: 9px;
  }
  .lookup .filter {
    max-width: 100%;
    flex-basis: 100%;
  }
  .lookup small {
    order: 3;
  }
  .actions {
    flex-direction: column;
    align-items: stretch;
    gap: 5px;
  }
  .actions button {
    min-height: 38px;
    padding-inline: 9px;
  }
}
@container roster (max-width:365px) {
  .actions:has(button + button) {
    grid-column: 1/-1;
    grid-row: 3;
    flex-direction: row;
    justify-content: flex-start;
    flex-wrap: wrap;
    padding-left: 52px;
    margin-top: 4px;
  }
  .actions svg {
    display: none;
  }
  .person {
    gap: 9px;
  }
  .person :deep(.avatar) {
    width: 37px;
    height: 37px;
  }
  .actions:has(button + button),
  .meta {
    padding-left: 46px;
  }
}
@container roster (max-width:270px) {
  .actions:has(button + button) {
    padding-left: 0;
  }
  .actions:has(button + button) button {
    flex: auto;
  }
}
</style>
