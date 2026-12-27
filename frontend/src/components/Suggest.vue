<script setup lang="ts">
import { api, action, useList, state, type Row } from "../state";
import More from "./More.vue";
const props = defineProps<{ person: Row }>();
const emit = defineEmits<{
  plan: [topic: string];
  details: [tab: string];
  plans: [];
}>();
const list = useList("suggestions", () => ({
  contact: props.person.id,
  limit: 6,
}));
const kinds: Record<string, string> = {
  propose: "新约定",
  clarify: "待澄清",
  change: "变更",
  cancel: "取消意向",
  address_preference: "称呼偏好",
  shared_activity: "共同经历",
  preference: "喜好",
  boundary: "边界",
  correction: "纠正",
};
function dismiss(x: Row) {
  action(async () => {
    await api("remove", {
      collection: "suggestions",
      id: x.id,
      revision: x.revision,
      confirm: true,
    });
    list.load();
  });
}
</script>
<template>
  <section class="stack tight" v-if="list.rows.length || list.error">
    <h3>交流建议 · {{ list.rows.length }}{{ list.end ? "+" : "" }}</h3>
    <div v-for="x in list.rows" :key="x.id" class="fact">
      <div class="grow" v-if="x.kind === 'commitment'">
        <b>{{ kinds[x.body.action] }} · {{ x.body.topic }}</b>
        <p>{{ x.body.condition }}</p>
        <UiButton
          v-if="person.kind === 'private' && x.body.action === 'propose'"
          class="link"
          @click="emit('plan', x.body.topic)"
        >
          填写安排
        </UiButton>
        <UiButton
          v-if="
            person.kind === 'private' &&
            ['cancel', 'change'].includes(x.body.action)
          "
          class="link"
          @click="emit('plans')"
        >
          查看已有安排
        </UiButton>
      </div>
      <div class="grow" v-else>
        <div v-for="(e, i) in x.body.items" :key="i">
          <p>{{ kinds[e.kind] }} · {{ e.value }}</p>
          <UiButton
            class="link"
            @click="
              emit(
                'details',
                e.kind === 'address_preference' ? 'address' : 'relation',
              )
            "
          >
            {{ e.kind === "address_preference" ? "编辑称呼" : "编辑关系" }}
          </UiButton>
        </div>
      </div>
      <UiButton class="tertiary" @click="dismiss(x)" :disabled="!!state.busy">
        移除
      </UiButton>
    </div>
    <More :list="list" />
  </section>
</template>
