import { computed, ref } from "vue";
import { api, state, clone, worldTitle, type World } from "./state";

export type Instance = {
  id: string;
  platform: string;
  account: string;
  configured: boolean;
  online: boolean;
};
export type Selection = {
  world: string;
  epoch: number;
  revision: number;
  enabled: string[];
  adapter: string;
};
export type PlatformCatalog = {
  roles: Selection[];
  platforms: Instance[];
};

export const platformNames: Record<string, string> = {
  aiocqhttp: "QQ · OneBot",
  qq_official: "QQ 官方机器人",
  qq_official_webhook: "QQ 官方机器人",
  qq_official_websocket: "QQ 官方机器人",
  telegram: "Telegram",
  weixin_oc: "微信",
  wecom: "企业微信",
  lark: "飞书",
  discord: "Discord",
  dingtalk: "钉钉",
  kook: "开黑啦",
};
export function roleName(w: World | undefined) {
  const name = worldTitle(w);
  return (
    (w?.group_key ? "独立群聊 · " : "") +
    name +
    (w?.persona_name && w.persona_name !== name ? " · " + w.persona_name : "") +
    (w?.state === "paused" ? " · 已暂停" : "")
  );
}

export function usePlatformDraft() {
  const catalog = ref<PlatformCatalog>();
  const choices = ref<Selection[]>([]);
  const original = computed(
    () =>
      new Map(catalog.value?.roles.map((role) => [role.world, role.enabled])),
  );
  const changes = computed(() =>
    choices.value.filter((row) => {
      const base = original.value.get(row.world);
      return (
        !base ||
        row.enabled.length !== base.length ||
        row.enabled.some((id) => !base.includes(id))
      );
    }),
  );
  const names = computed(
    () => new Map(state.worlds.map((w) => [w.id, roleName(w)])),
  );
  async function load() {
    const fresh = (await api("platforms", {}, true)) as PlatformCatalog;
    catalog.value = fresh;
    choices.value = clone(fresh.roles);
  }
  return { catalog, choices, changes, original, names, load };
}
