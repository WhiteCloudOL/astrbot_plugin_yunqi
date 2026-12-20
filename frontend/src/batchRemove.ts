import { computed, reactive, ref, watch } from "vue";
import { action, api, snapshot, state, type Row } from "./state";

export function useBatchRemove(
  list: Row,
  collection: () => string,
  filters: () => unknown[],
  eligible: (row: Row) => boolean = () => true,
  caption: (row: Row) => string = (row) => row.title,
) {
  const selecting = ref(false);
  const confirming = ref(false);
  const selected = reactive(new Map<string, Row>());
  const items = computed(() => [...selected.values()]);
  const count = computed(() => selected.size);
  const available = computed<Row[]>(() => list.rows.filter(eligible));
  const max = 100;
  const allSelected = computed(
    () =>
      available.value.length > 0 &&
      available.value.every((row) => selected.has(row.id)),
  );
  function checked(row: Row) {
    return selected.has(row.id);
  }
  function disabled(row: Row) {
    return !checked(row) && (!eligible(row) || count.value === max);
  }
  function toggle(row: Row) {
    if (checked(row)) selected.delete(row.id);
    else if (!disabled(row))
      selected.set(row.id, {
        id: row.id,
        revision: row.revision,
        title: caption(row),
      });
  }
  function clear() {
    selected.clear();
  }
  function selectAll() {
    if (allSelected.value) clear();
    else
      for (const row of available.value)
        if (!checked(row) && !disabled(row)) toggle(row);
  }
  function stop() {
    selecting.value = false;
    confirming.value = false;
    clear();
  }
  function startOrStop() {
    if (selecting.value) stop();
    else selecting.value = true;
  }
  watch(() => [snapshot(), collection(), state.version, ...filters()], stop);
  function remove() {
    const name = collection();
    return action(async () => {
      await api("batch_remove", {
        collection: name,
        items: items.value.map(({ id, revision }) => ({ id, revision })),
        confirm: true,
      });
      stop();
      list.load();
    }, "已删除所选记录");
  }
  return reactive({
    selecting,
    confirming,
    items,
    count,
    max,
    allSelected,
    checked,
    disabled,
    eligible,
    caption,
    toggle,
    clear,
    selectAll,
    stop,
    startOrStop,
    remove,
    canSelectAll: computed(
      () =>
        available.value.length > 0 &&
        !state.busy &&
        (allSelected.value || count.value < max),
    ),
  });
}

export type BatchRemoval = ReturnType<typeof useBatchRemove>;
