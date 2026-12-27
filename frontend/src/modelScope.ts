import { computed, ref } from "vue";
import { ready, state } from "./state";

/** Keep picker values while submitting only the active level to the service. */
export function useModelScope(initial = "global", fromPage = true) {
  const args = fromPage ? state.args : {};
  const levels = computed(() =>
    ready.value ? ["global", "adapter", "contact"] : ["global", "adapter"],
  );
  const level = ref<string>(
    levels.value.includes(args.level) ? args.level : initial,
  );
  const endpoint = ref<string>(args.endpoint || "");
  const contact = ref<string>(args.contact || "");
  const params = computed(() => ({
    level: level.value,
    endpoint: level.value === "adapter" ? endpoint.value : "",
    contact: level.value === "contact" ? contact.value : "",
  }));
  const selected = computed(
    () =>
      !!(
        params.value.contact ||
        params.value.endpoint ||
        params.value.level === "global"
      ),
  );
  const prompt = computed(() =>
    level.value === "adapter"
      ? "请先选择一个平台实例"
      : "请先选择一个会话或群成员",
  );
  const scopeId = computed(() =>
    [
      params.value.level,
      encodeURIComponent(params.value.endpoint || params.value.contact),
    ].join(":"),
  );
  const scopeName = computed(() =>
    level.value === "adapter"
      ? "平台"
      : level.value === "contact"
        ? "会话"
        : "全局",
  );
  return {
    level,
    levels,
    endpoint,
    contact,
    selected,
    params,
    scopeId,
    prompt,
    scopeName,
  };
}
