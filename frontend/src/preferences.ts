import { watch } from "vue";
import { action, api, state, sync, useDraft, useLoad, type Row } from "./state";
export function usePreferences(keys: string[]) {
  const source = useLoad(() => api("setup", {}, true));
  const draft = useDraft();
  function open(fresh = true) {
    if (!source.data.value) return;
    const { settings } = source.data.value;
    const fields: Row = { revision: settings.revision };
    for (const key of keys) fields[key] = settings[key];
    draft.open("prefs/" + keys.join("-"), fields, fresh);
  }
  watch(source.data, () => open(false));
  function save(extra: Row = {}) {
    return action(async () => {
      const body = { ...draft.form, ...extra };
      const updated = await api("preferences_save", body);
      draft.discard();
      state.host.preferences = updated;
      state.host.guide = updated.guide;
      await sync();
      state.version++;
    }, "已保存云栖设置");
  }
  return { ...source, draft, save, reset: () => open() };
}
