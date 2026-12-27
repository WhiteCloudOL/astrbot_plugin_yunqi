import { computed, onMounted, onBeforeUnmount, ref } from "vue";
import {
  action,
  api,
  clone,
  current,
  go,
  message,
  notice,
  ready,
  select,
  state,
  sync,
  type Row,
} from "./state";
import { usePlatformDraft } from "./platforms";
import type { BudgetDrafts } from "./dailyQuota";
import { applyPreset } from "./presets";

export type GuideProfile = {
  world: string;
  revision: number;
  epoch: number;
  config: Row;
  original: Row;
  defaults: Row;
  books: Row[];
};

const unchanged = (a: unknown, b: unknown) =>
  JSON.stringify(a) === JSON.stringify(b);
export function useSetupGuide() {
  const { catalog, choices, changes, original, names, load } =
    usePlatformDraft();
  const data = ref<Row>(),
    form = ref<Row>({}),
    defaults = ref<Row>({}),
    profiles = ref<GuideProfile[]>([]);
  const initialDefaults = ref<Row>({});
  const shared = ref<Row>({});
  const sharedChanges = computed(() =>
    Object.fromEntries(
      Object.entries(shared.value).filter(
        ([k, v]) => !unchanged(v, data.value?.[k]),
      ),
    ),
  );
  const budgets = ref<BudgetDrafts>({});
  const output = ref<{ data: Row; settings: Row }>();
  const outputChange = computed(() => {
    const o = output.value;
    if (!o || unchanged(o.settings, o.data.overrides)) return undefined;
    return {
      level: "global",
      channel: "all",
      revision: o.data.revision,
      overrides: o.settings,
      confirm: true,
    };
  });
  const loading = ref(false),
    error = ref(""),
    profileError = ref(""),
    pending = ref(false);
  const edited = ref(new Set<string>()),
    visited = ref(new Set<number>([0]));
  const step = ref(0),
    discard = ref<"exit" | "reset">();
  const first = state.host.guide === "new";
  const selected = computed({
    get: () => state.active,
    set: (world: string) => {
      if (world !== state.active) select(world, "guide");
    },
  });
  const profile = computed(() =>
    profiles.value.find(
      (x) => x.world === selected.value && x.epoch === current.value?.epoch,
    ),
  );
  const patches = computed(() =>
    profiles.value
      .map((p) => ({
        world: p.world,
        epoch: p.epoch,
        revision: p.revision,
        books: p.books.length ? { items: p.books, confirm: true } : undefined,
        fields: Object.fromEntries(
          Object.entries(p.config).filter(
            ([k, v]) => !unchanged(v, p.original[k]),
          ),
        ),
      }))
      .filter((p) => p.books || Object.keys(p.fields).length),
  );
  const using = computed(() =>
    choices.value.filter((r) => r.enabled.length > 0),
  );
  const closing = computed(() =>
    changes.value.reduce(
      (sum, r) =>
        sum +
        (original.value.get(r.world)?.filter((id) => !r.enabled.includes(id))
          .length || 0),
      0,
    ),
  );
  const changedDefaults = computed(
    () => !unchanged(defaults.value, data.value?.role_defaults),
  );
  const dirty = computed(
    () =>
      !!data.value &&
      (!!changes.value.length ||
        !!outputChange.value ||
        !!Object.keys(budgets.value).length ||
        !!patches.value.length ||
        !!Object.keys(sharedChanges.value).length ||
        !unchanged(defaults.value, initialDefaults.value) ||
        Object.entries(form.value).some(
          ([k, v]) => !unchanged(v, data.value!.settings[k]),
        )),
  );
  const valid = computed(
    () =>
      !profiles.value.some(
        (p) =>
          !p.config.sleep ||
          !p.config.wake ||
          (p.config.sleep === p.config.wake &&
            (p.config.sleep !== p.original.sleep ||
              p.config.wake !== p.original.wake)),
      ),
  );
  const disabled = computed(
    () => loading.value || pending.value || !!state.busy,
  );
  let modelScope = "";
  const globalRevision = ref(0);
  async function initialize(refresh = false) {
    if (disabled.value) return;
    loading.value = true;
    error.value = "";
    try {
      if (refresh) await sync(state.active, true);
      const [fresh] = await Promise.all([api("setup", {}, true), load()]);
      data.value = fresh;
      modelScope = state.active;
      globalRevision.value = fresh.global_revision;
      const {
        revision,
        models,
        model_policy,
        auto_plan,
        yunjian_enabled,
        memory_scope,
        role_life_memory,
      } = fresh.settings;
      form.value = clone({
        revision,
        models,
        model_policy,
        auto_plan,
        yunjian_enabled,
        memory_scope,
        role_life_memory,
      });
      output.value = undefined;
      shared.value = clone({
        primary_settings: fresh.primary_settings,
        interactions: fresh.interactions,
      });
      defaults.value = clone(fresh.role_defaults);
      if (first && defaults.value.preset === "custom") {
        const natural = fresh.presets.find((x: Row) => x.key === "balanced");
        if (natural)
          defaults.value = applyPreset(
            defaults.value,
            natural,
            "balanced",
            fresh,
          );
      }
      initialDefaults.value = clone(defaults.value);
      if (
        choices.value.length &&
        !choices.value.some((x) => x.world === selected.value)
      ) {
        selected.value =
          state.worlds.find(
            (w) =>
              choices.value.some((r) => r.world === w.id) &&
              w.state === "active",
          )?.id || choices.value[0].world;
      }
      profiles.value = [];
      budgets.value = {};
      step.value = 0;
    } catch (e) {
      error.value = message(e);
    } finally {
      loading.value = false;
    }
  }
  async function refreshModels() {
    const next = await api("setup", {}, true);
    if (
      next.settings.revision !== form.value.revision ||
      next.global_revision !== globalRevision.value
    )
      throw new Error("设置已变更，请重新载入配置向导。");
    data.value = next;
    modelScope = state.active;
  }
  async function openProfile() {
    if (disabled.value) return;
    pending.value = true;
    profileError.value = "";
    try {
      if (modelScope !== state.active) await refreshModels();
      if (!ready.value || !current.value || profile.value) return;
      const { id, epoch } = current.value;
      const result = await api("world", {}, true);
      profiles.value.push({
        world: id,
        epoch,
        revision: result.revision,
        config: clone(result.config),
        original: result.config,
        defaults: result.persona_defaults,
        books: [],
      });
    } catch (e) {
      profileError.value = message(e);
    } finally {
      pending.value = false;
    }
  }
  function changeStep(index: number, id?: string) {
    if (disabled.value) return;
    if (!valid.value && step.value === 1) {
      notice("请先检查角色的休息与起床时间。");
      return;
    }
    state.alert = "";
    state.toast = "";
    if (id) selected.value = id;
    step.value = index;
    if (index === 1 || index === 3) void openProfile();
    window.scrollTo({ top: 0, behavior: "instant" });
    document
      .querySelector<HTMLElement>("#main")
      ?.focus({ preventScroll: true });
  }
  async function leave() {
    if (disabled.value) return;
    const reset = discard.value === "reset";
    discard.value = undefined;
    if (reset) return initialize(true);
    if (!first) {
      go("settings");
      return;
    }
    await action(async () => {
      const res = await api("preferences_save", {
        revision: state.host.preferences.revision,
        guide: "later",
      });
      state.host.preferences = res;
      state.host.guide = res.guide;
      go("today");
    }, "可从设置首页继续配置");
  }
  function requestExit(reload = false) {
    if (dirty.value) discard.value = reload ? "reset" : "exit";
    else if (reload) void initialize(true);
    else void leave();
  }
  async function save() {
    if (!valid.value || disabled.value) return;
    await action(async () => {
      const updated = await api("setup_finish", {
        ...form.value,
        global_revision: globalRevision.value,
        role_defaults: changedDefaults.value ? defaults.value : undefined,
        platforms: changes.value,
        profiles: patches.value,
        ...sharedChanges.value,
        budgets: Object.values(budgets.value).map((b) => b.values),
        output: outputChange.value,
      });
      state.host.preferences = updated;
      state.host.guide = updated.guide;
      go("today");
      try {
        await sync();
        state.version++;
        notice("设置已保存，欢迎来到云栖");
      } catch {
        notice("设置已保存，请刷新查看最新状态。");
      }
    });
  }
  function guard(event: BeforeUnloadEvent) {
    if (dirty.value) {
      event.preventDefault();
      event.returnValue = true;
    }
  }
  onMounted(() => {
    void initialize();
    window.addEventListener("beforeunload", guard);
  });
  onBeforeUnmount(() => window.removeEventListener("beforeunload", guard));
  return {
    first,
    edited,
    visited,
    catalog,
    choices,
    changes,
    names,
    using,
    closing,
    selected,
    step,
    profile,
    output,
    outputChange,
    shared,
    sharedChanges,
    budgets,
    form,
    data,
    defaults,
    patches,
    dirty,
    valid,
    disabled,
    loading,
    error,
    pending,
    profileError,
    openProfile,
    discard,
    requestExit,
    leave,
    save,
    initialize,
    changeStep,
    refresh: () => action(refreshModels, "模型清单已刷新"),
  };
}
