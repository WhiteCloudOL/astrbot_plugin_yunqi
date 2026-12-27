import { computed, reactive, watch, type ComputedRef } from "vue";
import { api, pick, state, useDraft, useLoad, type Row } from "../state";
import { draftChanges } from "../draftChanges";
import { hasPin, policyPins, resetPins } from "../usePolicyScope";

const windowFields = ["quiet_start", "quiet_end"];

// The settings overview shares the actual policy with the outreach editor.
// Keep only fields editable here in its draft, and preserve the parent revision.
export function useInteractionDraft(scope: ComputedRef<Row>) {
  const draft = useDraft();
  const { data, loading, error, reload } = useLoad(
    async () => {
      const { level, endpoint, contact } = scope.value;
      if (level === "adapter")
        return endpoint ? api("platform_policy", { endpoint }, true) : {};
      if (level === "contact" && !contact) return {};
      return api(
        "platform_policy",
        level === "contact" ? { contact } : {},
        true,
      );
    },
    () => scope.value,
  );
  const global = computed(() => scope.value.level === "global");
  const individual = computed(() => scope.value.level === "contact");
  const source = computed(() =>
    global.value ? data.value?.role_defaults : data.value?.config,
  );
  const parent = computed(() =>
    global.value ? data.value?.factory_defaults : data.value?.parent,
  );
  const base = computed(() => parent.value?.rules);
  const pins = computed(() => (global.value ? [] : policyPins(data.value)));
  const active = computed(() => !!(base.value && source.value));
  const revision = computed(() =>
    global.value ? data.value?.global_revision : data.value?.revision,
  );
  const stale = computed(
    () => active.value && draft.dirty && draft.form.revision !== revision.value,
  );
  const config = computed(() => draft.form.config);
  const rules = computed(() => config.value?.rules);
  function reset(fresh = true) {
    const s = source.value;
    if (!active.value) return;
    const body: Row = {
      inherit: [],
      config: {
        ...pick(s, [
          "preset",
          "base_preset",
          "features",
          "account_cap",
          "proactive_delivery",
        ]),
        creative: pick(s.creative, ["auto_draw", "auto_space"]),
        rules: pick(s.rules, [...data.value!.preset_fields, "contacts"]),
      },
      ...(global.value
        ? { auto_plan: state.host.preferences?.auto_plan ?? true }
        : {}),
    };
    draft.open(
      "studio/" + JSON.stringify(scope.value),
      { revision: revision.value, ...body },
      fresh,
    );
  }
  watch(data, () => reset(false));
  function setPreset(next: Row, autoPlan?: boolean) {
    draft.form.config = next;
    if (global.value && autoPlan != null) draft.form.auto_plan = autoPlan;
  }
  function own(key: string) {
    return (
      rules.value[key] !== base.value[key] ||
      hasPin(pins.value, draft.form, "rules." + key)
    );
  }
  function setHour(key: string, value: string) {
    config.value.rules[key] = value;
  }
  function restoreHour(key: string) {
    setHour(key, base.value[key]);
    resetPins(pins.value, draft.form, "rules." + key);
  }
  const changes = computed(() => {
    if (!active.value || !draft.dirty) return [];
    const labels: Record<string, string> = {
      "config.preset": "互动预设",
      "config.account_cap": "账号每日上限",
      "config.proactive_delivery": "主动消息",
      "config.creative.auto_draw": "自主绘图",
      "config.creative.auto_space": "自主发表空间",
      "config.rules.contacts.group_open": "群聊主动消息",
    };
    const preset = data.value?.presets?.find(
      (item: Row) => item.key === config.value?.preset,
    );
    const adjusted =
      preset &&
      windowFields.some((k) => preset.rules[k] !== config.value.rules[k]);
    return draftChanges(draft.original, draft.form)
      .filter((c) => c.path !== "config.base_preset")
      .map((c) => {
        return {
          ...c,
          label: labels[c.path] || c.label,

          after:
            adjusted && c.path === "config.preset"
              ? c.after + "（已调整勿扰，保存为自定义）"
              : c.after,
        };
      });
  });
  const presetChanged = computed(() =>
    changes.value.some(
      (c) => !windowFields.includes(c.path.split(".").at(-1)!),
    ),
  );
  function save() {
    const revision = draft.form.revision;
    const previous = source.value;
    const next = config.value;
    const merged = {
      ...previous,
      ...next,
      rules: { ...previous.rules, ...next.rules },
      creative: { ...previous.creative, ...next.creative },
    };
    if (global.value)
      return api("global_save", {
        revision,
        role_defaults: merged,
        ...(draft.form.auto_plan !== draft.original.auto_plan
          ? { auto_plan: draft.form.auto_plan }
          : {}),
      });
    return api("platform_policy_save", {
      ...(individual.value
        ? { contact: scope.value.contact }
        : { endpoint: scope.value.endpoint }),
      config: merged,
      revision,
      ...(draft.form.inherit.length ? { inherit: draft.form.inherit } : {}),
      ...(next.proactive_delivery && !previous.proactive_delivery
        ? { confirm: true }
        : {}),
    });
  }
  return reactive({
    data,
    loading,
    error,
    reload,
    draft,
    active,
    global,
    individual,
    source,
    parent,
    config,
    rules,
    base,
    pins,
    changes,
    stale,
    presetChanged,
    own,
    setHour,
    restoreHour,
    setPreset,
    save,
    reset,
  });
}
