<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  CloudOff,
  MessagesSquare,
  CheckCheck,
  Search,
  X,
  PlugZap,
} from "@lucide/vue";
import { state } from "../state";
import {
  platformNames,
  roleName,
  type Selection,
  type Instance,
} from "../platforms";
import SearchSelect from "./SearchSelect.vue";
import RoleAvatar from "./RoleAvatar.vue";
import Toggle from "./Toggle.vue";

const props = defineProps<{
  roles: Selection[];
  platforms: Instance[];
  changed: Selection[];
  disabled?: boolean;
}>();
const active = defineModel<string>({ required: true });
const query = ref("");
const available = computed(() => new Map(props.roles.map((r) => [r.world, r])));
const role = computed(() => available.value.get(active.value));
const enabled = computed(() => new Set(role.value?.enabled));
const changedRoles = computed(() => new Set(props.changed.map((r) => r.world)));
const search = computed(() => query.value.trim().toLowerCase());
const options = computed(() =>
  state.worlds
    .filter((w) => available.value.has(w.id))
    .map((w) => ({
      title: roleName(w),
      value: w.id,
      avatarKey: w.avatar_key,
      description:
        (available.value.get(w.id)?.enabled.length || 0) +
        " 个平台已选" +
        (changedRoles.value.has(w.id) ? " · 待保存" : ""),
      keywords: [w.persona_name, w.group_key, w.adapter].join(" "),
    })),
);
const selected = computed(() =>
  state.worlds.find((w) => w.id === active.value),
);
const instances = computed(() =>
  props.platforms.filter(
    (p) =>
      (p.configured && (!role.value?.adapter || p.id === role.value.adapter)) ||
      enabled.value.has(p.id),
  ),
);
const shown = computed(() =>
  instances.value.filter((p) =>
    [p.id, p.platform, platformNames[p.platform], p.account]
      .join(" ")
      .toLowerCase()
      .includes(search.value),
  ),
);
const selectable = computed(() =>
  shown.value.filter((item) => item.configured),
);
const selectedAll = computed(() =>
  selectable.value.every((p) => enabled.value.has(p.id)),
);
const checked = computed(() =>
  shown.value.filter((p) => enabled.value.has(p.id)),
);
watch(active, () => {
  query.value = "";
});
function pick(id: string, on: boolean) {
  if (!role.value || (on && !selectable.value.some((p) => p.id === id))) return;
  const pending = new Set(role.value.enabled);
  if (on) pending.add(id);
  else pending.delete(id);
  role.value.enabled = [...pending];
  if (instances.value.length <= 6) query.value = "";
}
function chooseAll(on: boolean) {
  if (!role.value) return;
  const pending = new Set(enabled.value);
  if (on) for (const p of selectable.value) pending.add(p.id);
  else for (const p of checked.value) pending.delete(p.id);
  role.value.enabled = [...pending];
  if (instances.value.length <= 6) query.value = "";
}
</script>
<template>
  <div class="instance-picker">
    <template v-if="role && options.length">
      <header>
        <RoleAvatar
          :label="roleName(selected)"
          :account="selected?.avatar_key"
        />
        <div class="who">
          <span>当前角色</span>
          <SearchSelect
            label="选择云栖角色"
            :disabled="disabled"
            v-model="active"
            :options="options"
            search="搜索角色或人设"
          />
        </div>
      </header>
      <div class="platform-tools" v-if="instances.length">
        <strong
          >启用平台
          <span class="badge brand"
            >{{ role.enabled.length }} / {{ instances.length }}</span
          ></strong
        >
        <div class="row tight">
          <UiButton
            v-if="search || selectable.length > 1"
            class="link"
            :disabled="disabled || selectedAll"
            @click="chooseAll(true)"
            ><CheckCheck />{{ search ? "全选结果" : "全选" }}</UiButton
          >
          <UiButton
            class="link"
            :disabled="disabled || !checked.length"
            @click="chooseAll(false)"
            >{{ search ? "关闭结果" : "全部关闭" }}</UiButton
          >
        </div>
      </div>
      <div class="find-platform" v-if="instances.length > 6">
        <Search />
        <UiInput
          v-model="query"
          type="search"
          placeholder="搜索平台、实例名称或账号"
          aria-label="搜索平台"
        />
        <UiButton
          v-if="query"
          class="icon"
          aria-label="清空搜索"
          @click="query = ''"
          ><X
        /></UiButton>
      </div>
      <div class="instances" v-if="instances.length">
        <div
          v-for="p in shown"
          :key="p.id"
          :class="['instance', { checked: enabled.has(p.id) }]"
        >
          <span class="platform-icon"
            ><MessagesSquare v-if="p.configured" /><CloudOff v-else
          /></span>
          <div class="id-info">
            <strong :title="p.id">{{ p.id }}</strong>
            <small
              >{{ platformNames[p.platform] || p.platform || "原平台"
              }}{{ p.account ? " · " + p.account : "" }}</small
            >
          </div>
          <span class="connection" :class="{ online: p.online }"
            ><i />{{
              !p.configured ? "已移除" : p.online ? "在线" : "离线"
            }}</span
          >
          <Toggle
            :label="'启用平台 ' + p.id"
            :model-value="enabled.has(p.id)"
            :disabled="disabled || (!p.configured && !enabled.has(p.id))"
            @update:model-value="pick(p.id, $event)"
          />
        </div>
        <p v-if="!shown.length" class="empty-line">
          没有匹配的平台，试试其他名称。
        </p>
      </div>
      <p v-else-if="role.adapter" class="empty-line">
        <PlugZap />未找到绑定的实例「{{ role.adapter }}」。请在 AstrBot
        确认配置后刷新。
      </p>
      <p v-else class="empty-line">
        <PlugZap />尚未找到可用平台。请在 AstrBot
        接入机器人后刷新，这里可以稍后再配。
      </p>
      <small class="hint-text"
        >{{
          role.adapter
            ? "独立角色仅可启用绑定的机器人实例。"
            : "只在选中的平台使用这个角色，新平台默认关闭。"
        }}关闭不会删除已有资料。</small
      >
    </template>
    <p v-else class="empty-line">
      <PlugZap />还没有可用的角色。请在 AstrBot
      添加人设后刷新，也可以先完成全局设置。
    </p>
  </div>
</template>
<style scoped>
.instance-picker {
  display: grid;
  gap: 15px;
  grid-template-columns: minmax(0, 1fr);
  container: instances/inline-size;
}
header,
.platform-tools,
.platform-tools strong,
.instance,
.connection,
.find-platform,
.empty-line {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
header {
  padding: 15px 18px;
  background: var(--subtle);
  border-radius: 18px;
  gap: 14px;
}
header :deep(.avatar),
header > img,
header > span {
  width: 52px;
  height: 52px;
  flex: none;
}
.who,
.id-info {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: 4px;
  flex: 1;
}
.who > span {
  font-size: 12px;
  color: var(--muted);
  font-weight: 560;
}
.who :deep(.selectlike) {
  background: var(--surface);
}
.platform-tools {
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 2px 8px;
}
.platform-tools strong {
  font-size: 15px;
}
.platform-tools .link {
  font-size: 13px;
  min-height: 32px;
  padding: 0 3px;
}
.instances {
  display: grid;
  gap: 9px;
  max-height: min(42vh, 450px);
  overflow: auto;
  overscroll-behavior: contain;
  padding: 3px;
  margin: -3px;
}
.instance {
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 13px 16px;
  gap: 14px;
  transition:
    background 0.2s,
    border-color 0.2s;
}
.checked {
  background: color-mix(in srgb, var(--soft) 48%, var(--surface));
  border-color: color-mix(in srgb, var(--berry) 46%, var(--line));
}
.platform-icon {
  display: grid;
  place-items: center;
  flex: none;
  background: var(--subtle);
  color: var(--muted);
  width: 40px;
  height: 40px;
  border-radius: 14px;
}
.platform-icon svg {
  width: 19px;
  height: 19px;
}
.checked .platform-icon {
  background: var(--surface);
  color: var(--brand);
}
.id-info strong,
.id-info small {
  font-size: 14px;
  overflow-wrap: anywhere;
}
.id-info small,
.connection,
.hint-text,
.empty-line {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.65;
}
.connection {
  gap: 6px;
  flex: none;
}
.connection i {
  width: 6px;
  height: 6px;
  background: currentColor;
  border-radius: 50%;
}
.online {
  color: var(--ok);
}
.find-platform {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 13px;
  padding: 0 10px;
  color: var(--muted);
}
.find-platform input.ui-input {
  border: 0;
  box-shadow: none;
  padding-inline: 0;
  background: none;
}
.find-platform:focus-within {
  outline: 2px solid var(--focus);
}
.empty-line {
  background: var(--subtle);
  padding: 20px;
  border-radius: 16px;
  font-size: 14px;
}
@container instances (max-width:420px) {
  header {
    padding: 10px 12px;
    gap: 9px;
  }
  .instance {
    padding: 12px;
    gap: 10px;
  }
  .platform-icon {
    display: none;
  }
  .connection {
    font-size: 11px;
  }
  header > img,
  header > span {
    width: 37px;
    height: 37px;
  }
  .instances {
    max-height: min(45vh, 360px);
  }
}
@container instances (max-width:295px) {
  .instance {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 5px 8px;
  }
  .instance .toggle {
    grid-area: 1/2/3/3;
  }
  .connection {
    grid-row: 2;
  }
  header > img,
  header > span {
    display: none;
  }
}
</style>
