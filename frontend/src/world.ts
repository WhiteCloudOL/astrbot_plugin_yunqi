import { computed, watch } from "vue";
import {
  action,
  api,
  sync,
  focus,
  state,
  useDraft,
  useLoad,
  type Row,
} from "./state";

export function useWorld() {
  const { data, error, loading, reload } = useLoad(() =>
    api("world", {}, true),
  );
  const draft = useDraft();
  const config = computed<Row>(() => draft.form.config);
  function reset(fresh = true) {
    if (!data.value) return;
    const { revision, config } = data.value;
    draft.open("world/" + state.page, { revision, config }, fresh);
    if (state.args.focus) focus(state.args.focus);
  }
  watch(data, (v) => {
    if (v) reset(false);
  });
  async function save() {
    return action(async () => {
      await api("world_save", { ...draft.form, profile_only: true });
      draft.discard();
      await sync();
      state.version++;
    }, "已保存角色资料");
  }
  return { data, error, loading, reload, draft, config, reset, save };
}
