import { watch } from "vue";
import {
  action,
  api,
  go,
  state,
  sync,
  useDraft,
  useLoad,
  type Row,
} from "./state";
export function usePreferences(keys: string[], guide = false) {
  const source = useLoad(() => api("setup", {}, true));
  const draft = useDraft();
  function open(fresh = true) {
    if (!source.data.value) return;
    const { settings } = source.data.value;
    const fields: Row = { revision: settings.revision };
    for (const key of keys) fields[key] = settings[key];
    if (guide && settings.guide === "new") fields.auto_plan = true;
    draft.open(
      "prefs/" + keys.join("-") + (guide ? "/guide" : ""),
      fields,
      fresh,
    );
  }
  watch(source.data, () => open(false));
  function save(extra: Row = {}, skip = false) {
    return action(
      async () => {
        const body = skip
          ? { revision: state.host.preferences.revision, guide: "later" }
          : { ...draft.form, ...extra };
        const updated = await api("preferences_save", body);
        draft.discard();
        state.host.preferences = updated;
        state.host.guide = updated.guide;
        if (guide) go("today");
        await sync();
        state.version++;
      },
      skip ? "已稍后配置，可从模型与用量继续" : "已保存云栖设置",
    );
  }
  return { ...source, draft, save, reset: () => open() };
}
