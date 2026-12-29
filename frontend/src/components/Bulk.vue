<script setup lang="ts">
import SearchSelect from "./SearchSelect.vue";
import { ref, computed } from "vue";
import {
  api,
  action,
  state,
  pick,
  clone,
  FOREVER,
  local,
  zoneName,
  type Row,
} from "../state";
import { permissions, places } from "../labels";
import Sheet from "./Sheet.vue";
const props = defineProps<{ items: Row[] }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const effects: Record<string, string> = {
  allow: "允许",
  deny: "禁止",
  inherit: "继承",
};
const labels: Record<string, string> = {
  ...permissions,
  daily_cap: "每天最多",
  quiet_start: "勿扰开始",
  quiet_end: "勿扰结束",
};
const step = ref<Row>(),
  what = ref("mention"),
  mode = ref("deny"),
  cap = ref(1),
  quiet = ref(["22:30", "08:30"]);
const changed = computed(
  () => step.value?.items.filter((r: Row) => r.changes.length).length || 0,
);
const invalidCap = computed(
  () =>
    what.value === "cap" &&
    (!Number.isInteger(cap.value) || cap.value < 0 || cap.value > 100),
);
function display(change: Row, side: "before" | "after") {
  const value = change[side];
  if (value == null || value === "inherit") return "继承";
  const label = effects[value] || value;
  const expiry = change[side + "_expires_at"];
  if (expiry === undefined) return label;
  return (
    label +
    " · " +
    (expiry && expiry < FOREVER
      ? "至 " + local(expiry).replace("T", " ")
      : "长期")
  );
}
const values = computed(() => ({
  targets: props.items.map((r) => pick(r, ["id", "revision"])),
  ...(what.value === "cap"
    ? { rules: { daily_cap: cap.value } }
    : what.value === "quiet"
      ? { rules: { quiet_start: quiet.value[0], quiet_end: quiet.value[1] } }
      : { permissions: { [what.value]: { effect: mode.value } } }),
}));
const submit = () =>
  action(
    async () => {
      const preview = step.value;
      const request = preview?.request ?? clone(values.value);
      const data = await api("bulk", {
        ...request,
        stamp: preview?.stamp || "",
      });
      if (preview) emit("saved");
      else step.value = { ...data, request };
    },
    step.value ? "已按预览应用变更" : "",
  );
</script>
<template>
  <Sheet
    :title="step ? '批量修改明细' : '批量调整'"
    :sub="'已选择 ' + items.length + ' 项'"
    @close="emit('close')"
  >
    <template v-if="!step">
      <label class="field"
        >修改项目<SearchSelect
          v-model="what"
          label="修改项目"
          :options="{ cap: '每日联系上限', quiet: '勿扰时段', ...permissions }"
      /></label>
      <label v-if="what === 'cap'" class="field"
        >每天最多<UiInput
          v-model.number="cap"
          type="number"
          min="0"
          max="100"
          :aria-invalid="invalidCap"
        />
        <small v-if="invalidCap" class="warm-text"
          >请输入 0 到 100 的整数。</small
        >
      </label>
      <div v-else-if="what === 'quiet'" class="fields">
        <label class="field">从<UiDate v-model="quiet[0]" type="time" /></label
        ><label class="field"
          >到<UiDate v-model="quiet[1]" type="time"
        /></label>
      </div>
      <label v-else class="field"
        >统一设置<SearchSelect
          v-model="mode"
          label="统一设置"
          :options="effects"
      /></label>
      <p v-if="what === 'cap' || what === 'quiet'" class="warm-text">
        沿用各自的有效策略期限。原策略已过期时，只有本次修改的项目长期生效。
      </p>
      <p v-else class="warm-text">
        {{
          mode === "inherit"
            ? "将移除这项权限的单独设置和期限。"
            : "这项权限将长期生效，替换原有期限。"
        }}
      </p>
      <ul>
        <li class="fact" v-for="i in items" :key="i.id">
          {{ i.label }}
          <small>{{ places[i.kind] }} {{ i.group }} {{ i.adapter }}</small>
        </li>
      </ul>
    </template>
    <template v-else>
      <p class="callout">将修改 {{ changed }} 项 · {{ zoneName() }}</p>
      <article v-for="(x, i) in step.items" :key="x.contact">
        <h3>
          {{ x.label }}
          <small
            >{{ places[items[Number(i)].kind] }} {{ items[Number(i)].group }}
            {{ items[Number(i)].adapter }}</small
          >
        </h3>
        <p v-if="!x.changes.length">没有变化</p>
        <p v-for="c in x.changes" :key="c.key">
          {{ labels[c.key] }} · {{ display(c, "before") }} →
          {{ display(c, "after") }}
          <span v-if="c.restriction" class="warm-text"
            >受{{ c.restriction }}约束</span
          >
        </p>
      </article>
    </template>
    <template #footer
      ><UiButton
        class="secondary"
        :disabled="!!state.busy"
        @click="step ? (step = undefined) : emit('close')"
      >
        {{ step ? "返回修改" : "取消" }}</UiButton
      ><UiButton
        class="primary"
        :disabled="!!state.busy || (step ? !changed : invalidCap)"
        v-check-dates
        @click="submit"
      >
        {{ step ? "确认应用" : "预览变更" }}
      </UiButton></template
    >
  </Sheet>
</template>
