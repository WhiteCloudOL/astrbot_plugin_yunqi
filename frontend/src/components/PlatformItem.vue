<script setup lang="ts">
import { computed } from "vue";
import { ChevronRight, MessageCircle, MessagesSquare } from "@lucide/vue";
import { platformNames } from "../platforms";
import { usePlatformAvatar } from "../directory";
import { current, go, type Row } from "../state";
import Avatar from "./Avatar.vue";
import HelpTip from "./HelpTip.vue";
const props = defineProps<{ item: Row }>();
const platform = usePlatformAvatar(() => props.item.avatar_key);
const title = computed(() => platform.value.nickname || props.item.label);
const channel = computed(() =>
  current.value?.channels?.find(
    (c) => c.adapter === props.item.label && c.online,
  ),
);
const enabled = computed(() =>
  current.value?.enabled_platforms?.includes(props.item.label),
);
const errors: Record<string, string> = {
  identity: "消息未匹配当前登录账号",
  persona: "当前会话未指定有效人设",
  policy: "角色已暂停或未允许记录",
  overload: "消息较多，请稍后刷新",
};
</script>
<template>
  <div class="platform-item">
    <Avatar v-if="platform.avatar" :image="platform.avatar" :label="title" />
    <span v-else class="mini-icon brand"
      ><MessagesSquare v-if="item.name === 'aiocqhttp'" /><MessageCircle v-else
    /></span>
    <div class="platform-details">
      <strong class="truncate">{{ title }}</strong>
      <small class="truncate"
        >{{ platformNames[item.name] || item.name
        }}{{ platform.nickname ? " · " + item.label : "" }}</small
      >
    </div>
    <div class="role-connection">
      <div class="connection">
        <span :class="['signal', { online: item.account }]">{{
          item.account ? "已连接" : "未连接"
        }}</span><HelpTip
          v-if="item.last && errors[item.last]"
          :text="errors[item.last]"
        />
      </div>
      <small
        v-if="current?.bound_adapter && current.bound_adapter !== item.label"
        >其他实例</small
      >
      <UiButton
        class="instance-state"
        v-else-if="current && ['active', 'paused'].includes(current.state)"
        :class="{ enabled }"
        @click="go('platforms')"
        :aria-label="
          (enabled ? '角色已开启' : '角色未开启') + ' · 管理平台 ' + item.label
        "
      >
        {{ enabled ? "角色已开启" : "角色未开启" }}
      </UiButton>
    </div>
    <UiButton
      v-if="channel"
      class="link"
      @click="go('people', { adapter: item.label })"
    >
      {{ channel.sessions }} 个会话<ChevronRight />
    </UiButton>
    <small v-else>无会话</small>
  </div>
</template>
<style scoped>
.platform-item {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto minmax(88px, auto);
  align-items: center;
  gap: 14px;
  padding: 16px 0;
}
.platform-item + .platform-item {
  border-top: 1px solid var(--line);
}
.platform-item:last-child {
  padding-bottom: 0;
}
.platform-item :is(.avatar, .mini-icon) {
  width: 40px;
  height: 40px;
  border-radius: 14px;
}
.platform-item > small,
.platform-item > button {
  justify-self: end;
}
.platform-details > * {
  display: block;
}
.platform-details {
  min-width: 0;
}
.platform-item .link {
  font-size: 0.9rem;
}
.role-connection {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
}
.instance-state {
  font-size: 12px;
  padding: 4px 9px;
  border-radius: 99px;
  background: var(--subtle);
  color: var(--muted);
  white-space: nowrap;
}
.instance-state.enabled {
  background: var(--mint);
  color: var(--ok);
}
.instance-state:hover {
  background: var(--soft);
  color: var(--accent);
}
.signal,
.connection {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.87rem;
  white-space: nowrap;
  color: var(--muted);
}
.signal:before {
  content: "";
  width: 7px;
  height: 7px;
  border-radius: 100%;
  background: currentColor;
}
.signal.online {
  color: var(--ok);
}
@container platform (max-width:574px) {
  .platform-item {
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: 6px 10px;
  }
  .role-connection {
    flex-direction: column;
    justify-self: end;
    grid-column: 3;
    grid-row: 1;
  }
  .platform-item > small,
  .platform-item > button {
    grid-column: 2/-1;
    justify-self: start;
  }
}
</style>
