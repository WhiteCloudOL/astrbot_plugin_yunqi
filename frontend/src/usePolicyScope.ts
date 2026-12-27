import { computed, ref } from "vue";
import { api, ready, state, useLoad, type Row } from "./state";

// Only equal-valued overrides need a separate reset signal. Edits with a
// different value already have a normal value diff in the form.
export function hasPin(pins: string[] | undefined, form: Row, path: string) {
  return !!pins?.some(
    (key) =>
      (key === path || key.startsWith(path + ".")) &&
      !form.inherit?.includes(key),
  );
}

export function resetPins(pins: string[] | undefined, form: Row, path: string) {
  for (const key of pins || []) {
    if (key === path || key.startsWith(path + ".")) {
      const inherit: string[] = (form.inherit ??= []);
      if (!inherit.includes(key)) inherit.push(key);
    }
  }
}

export function policyPins(s?: Row): string[] {
  const paths: string[] = [];
  if (!s?.overrides) return paths;
  function visit(overrides: Row, current: Row, parent: Row, stem = "") {
    for (const [key, value] of Object.entries(overrides)) {
      const path = stem + key;
      if (key === "features") {
        for (const flag of Object.keys(value as Row)) {
          if (
            current.features.includes(flag) === parent.features.includes(flag)
          )
            paths.push(path + "." + flag);
        }
      } else if (!(key in current) && !(key in parent)) {
        if (value === null) paths.push(path);
      } else if (
        value &&
        typeof value === "object" &&
        !Array.isArray(value) &&
        key !== "custom"
      ) {
        visit(value, current[key] || {}, parent[key] || {}, path + ".");
      } else if (JSON.stringify(current[key]) === JSON.stringify(parent[key])) {
        paths.push(path);
      }
    }
  }
  visit(s.overrides, s.config, s.parent);
  return paths;
}

export type PolicyLevel = "global" | "adapter" | "contact";
export function usePolicyScope(
  options: {
    person?: boolean;
    start?: PolicyLevel;
    ignoreRoute?: boolean;
  } = {},
) {
  const args = options.ignoreRoute ? {} : state.args;
  const initial =
    args.level ||
    (args.contact ? "contact" : args.endpoint ? "adapter" : options.start);
  const level = ref<PolicyLevel>(
    initial === "contact" && ready.value
      ? "contact"
      : initial === "adapter"
        ? "adapter"
        : "global",
  );
  const endpoint = ref<string>(String(args.endpoint || ""));
  const contact = ref<string>(String(args.contact || ""));
  const global = computed(() => level.value === "global");
  const pending = ref(false);
  const target = computed<Row>(() =>
    level.value === "contact"
      ? { contact: contact.value }
      : level.value === "adapter"
        ? { endpoint: endpoint.value }
        : {},
  );
  const selected = computed(
    () =>
      global.value ||
      !!(level.value === "contact" ? contact.value : endpoint.value),
  );
  const id = computed(() =>
    [level.value, target.value.endpoint, target.value.contact].join("/"),
  );
  const { data, loading, error, reload } = useLoad(
    async () => {
      if (!selected.value) return {};
      const [values, detail] = await Promise.all([
        api("platform_policy", target.value, true),
        options.person && target.value.contact
          ? api("person", { id: contact.value }, true)
          : undefined,
      ]);
      return { ...values, detail };
    },
    () => id.value,
  );
  const pins = computed(() => (global.value ? [] : policyPins(data.value)));
  const label = computed(() =>
    global.value ? "全局" : level.value === "adapter" ? "平台" : "会话",
  );
  const inherited = computed(() =>
    global.value ? "默认值" : level.value === "adapter" ? "全局" : "平台",
  );
  const empty = computed(() =>
    pending.value
      ? "正在读取平台…"
      : level.value === "adapter"
        ? "选择平台实例后，可调整这个平台上的所有会话。"
        : "选择私聊或群聊后，可单独调整这个会话。",
  );
  return {
    level,
    endpoint,
    contact,
    global,
    pending,
    target,
    selected,
    id,
    data,
    loading,
    error,
    reload,
    label,
    inherited,
    pins,
    empty,
  };
}
