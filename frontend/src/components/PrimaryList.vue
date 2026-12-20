<script setup lang="ts">
import { computed } from "vue";
import { Check, UserRoundPlus, UserRoundMinus, Undo2 } from "@lucide/vue";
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
  <div class="primary-list stack tight">
    <div class="lookup row wrap">
      <slot />
      <Filter v-model="list.search" placeholder="搜索备注、昵称或账号" />
      <small
        v-if="list.search.trim() && !list.loading && !list.error"
        role="status"
        >找到 {{ list.summary.total }} 人</small
      >
    </div>
    <section v-for="[key, group] in grouped" :key="key">
      <h3 class="platform-heading">{{ group.title }}</h3>
      <div v-for="p in group.people" :key="p.id" class="identity">
        <div class="row person"><AudienceLabel :person="p" grouped /></div>
        <div class="meta">
          <small v-if="p.source === 'admin' && p.admin_contexts < p.contexts"
            >覆盖 {{ p.admin_contexts }}/{{ p.contexts }} 个会话</small
          >
          <small v-else-if="p.contexts > 1">{{ p.contexts }} 个会话</small>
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
        </div>
        <div class="actions">
          <button
            v-if="kind === 'candidate'"
            class="soft"
            :disabled="disabled"
            @click="emit('change', p, 'add')"
          >
            <UserRoundPlus />添加
          </button>
          <template v-else>
            <button
              v-if="p.source === 'admin' && p.admin_contexts < p.contexts"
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
            </button>
            <button
              v-if="p.source === 'excluded' || p.source === 'custom'"
              class="secondary"
              :disabled="disabled"
              @click="emit('change', p, 'inherit')"
            >
              <Undo2 v-if="p.admin" /><Check
                v-else-if="p.source === 'excluded'"
              /><UserRoundMinus v-else />
              {{
                p.admin
                  ? "恢复继承"
                  : p.source === "excluded"
                    ? "取消排除"
                    : "移除"
              }}
            </button>
            <button
              v-if="p.source === 'admin' || (p.source === 'custom' && p.admin)"
              class="secondary"
              :disabled="disabled"
              @click="emit('change', p, 'exclude')"
            >
              <UserRoundMinus />排除
            </button>
          </template>
        </div>
      </div>
    </section>
    <More :list="list" :empty="empty" />
  </div>
</template>
<style scoped>
.primary-list {
  container-type: inline-size;
}
.lookup .filter {
  flex: 1 1 min(100%, 230px);
  max-width: 100%;
}
.lookup small {
  flex: none;
}
@container (min-width:700px) {
  .lookup .filter {
    max-width: 420px;
    margin-left: auto;
  }
}
.platform-heading {
  color: var(--muted);
  background: var(--subtle);
  border-radius: 10px;
  overflow-wrap: anywhere;
  margin-top: 4px;
  padding: 7px 12px;
  font-size: 13px;
  font-weight: 550;
}
.identity {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 16px;
  padding: 13px 8px;
}
.identity + .identity {
  border-top: 1px solid var(--line);
}
.person {
  text-align: left;
  gap: 12px;
}
.person :deep(.avatar) {
  width: 38px;
  height: 38px;
}
.person :deep(small) {
  margin-top: 3px;
}
.meta,
.actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.meta:empty {
  display: none;
}
.actions {
  grid-column: 3;
}
.actions button {
  min-height: 36px;
  font-size: 13px;
  padding: 6px 11px;
  gap: 6px;
}
.actions svg {
  width: 16px;
}
@container (max-width: 640px) {
  .identity {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 10px;
    padding: 12px 2px;
  }
  .actions {
    grid-column: 2;
    grid-row: 1/3;
    flex-direction: column;
    align-items: stretch;
  }
  .meta {
    grid-row: 2;
    justify-content: flex-start;
    padding-left: 50px;
    flex-wrap: wrap;
  }
  .meta:empty + .actions {
    grid-row: 1;
  }
  .badge {
    font-size: 12px;
    padding: 3px 8px;
    min-height: 22px;
  }
  .actions button {
    min-height: 38px;
  }
}
@container (max-width: 325px) {
  .actions:has(button + button) {
    grid-column: 1 / -1;
    grid-row: 3;
    flex-direction: row;
    justify-content: flex-start;
    padding-left: 50px;
    flex-wrap: wrap;
  }
  .actions button {
    padding-inline: 9px;
  }
  .actions svg {
    display: none;
  }
  .meta {
    gap: 4px;
  }
  .lookup {
    gap: 8px;
  }
}
</style>
