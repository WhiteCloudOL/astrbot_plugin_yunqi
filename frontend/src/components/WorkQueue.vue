<script setup lang="ts">
import { ref, onBeforeUnmount, computed } from "vue";
import { RefreshCw, ChevronRight, Settings2 } from "@lucide/vue";
import {
  action,
  api,
  useList,
  state,
  go,
  day,
  when,
  pick,
  type Row,
} from "../state";
import { modules, reasons, tint, status } from "../labels";
import DateField from "./DateField.vue";
import More from "./More.vue";
import Sheet from "./Sheet.vue";
import HelpTip from "./HelpTip.vue";
const props = defineProps<{ task: Row }>();
const emit = defineEmits<{ close: [] }>();
const request = ref<Row>({ ...props.task });
const confirm = ref(!!request.value.kind);
const planning = request.value.kind === "plan";
const title = computed(() =>
  planning
    ? request.value.regenerate
      ? "重新生成日程"
      : "生成日程"
    : "开始" + modules[request.value.kind],
);
const validDate = computed(
  () => !planning || (request.value.date && day(request.value.date) >= day()),
);
const list = useList(
  "tasks",
  () => ({ limit: 15 }),
  60,
  () => !confirm.value,
);
const running = (r: Row) => ["running", "ready"].includes(r.state);
const info: Record<string, string> = {
  interrupted: "任务已中断，计费情况请查看服务商账单。",
  cancelled: "已取消",
  requested: "已提交生成",
  binding_changed: "角色绑定已更改，任务已取消",
  restart: "服务重启，任务已停止。",
};
function run() {
  action(async () => {
    await api("enqueue", request.value);
    confirm.value = false;
  }, "已加入队列");
}
function cancel(r: Row) {
  action(async () => {
    await api("task_cancel", pick(r, ["id", "revision"]));
    list.load(false, true);
  }, "已取消任务，已提交的请求仍可能计费");
}
const reload = () => list.load(false, true);
const timer = window.setInterval(() => {
  if (
    !document.hidden &&
    !confirm.value &&
    !state.busy &&
    list.rows.length <= 15 &&
    list.rows.some(running)
  )
    reload();
}, 5500);
onBeforeUnmount(() => clearInterval(timer));
function close() {
  if (!confirm.value) state.version++;
  emit("close");
}
function open(r: Row) {
  const page =
    (
      {
        moment: "works",
        images: "works",
        diary: "journal",
        project: "journal",
        feeling: "journal",
      } as Row
    )[r.kind] || "calendar";
  close();
  go(page, {
    id: r.kind === "plan" ? undefined : r.result.id || r.result.ids?.[0],
    tab: r.kind === "moment" ? "moments" : undefined,
    date: r.result.date,
  });
}
</script>
<template>
  <Sheet
    :title="confirm ? title : '后台任务'"
    :sub="
      confirm
        ? '将调用已配置的服务，可能会产生费用'
        : '当前角色的生活与创作任务'
    "
    @close="close"
  >
    <template v-if="confirm">
      <div v-if="!planning" class="callout warn">
        任务完成后将更新相关日程或保存生成结果。
      </div>
      <label v-if="planning || request.kind === 'reschedule'" class="field">
        <span>
          {{ planning ? "生成日期" : "计划日期"
          }}<HelpTip
            v-if="planning"
            :text="
              request.regenerate
                ? '只替换当天未开始、未经手动编辑且未锁定的自动活动。保留有效待发安排关联的活动及其前置步骤，也保留已批准或定时发布的动态草稿所引用的活动。'
                : '按当前角色人设与生成倾向规划该日期的可用时段，保留现有日程。'
            "
          />
        </span>
        <DateField date-only v-model="request.date" />
      </label>
      <UiButton
        v-if="planning"
        class="settings-link link"
        @click="go('persona', { focus: 'plan-settings' })"
      >
        <Settings2 />日程生成设置<ChevronRight />
      </UiButton>
      <label v-if="request.kind === 'diary'" class="check"
        ><UiInput type="checkbox" v-model="request.week" />回顾最近七天</label
      >
      <p v-if="state.host.model_guard">云栖已暂停额外模型调用。</p>
    </template>
    <template v-else>
      <div class="row between">
        <strong
          >最近任务<HelpTip
            text="已提交给服务商的请求可能产生费用。取消任务不会退还已使用的额度。"
        /></strong>
        <UiButton class="link" @click="reload"><RefreshCw />刷新</UiButton>
      </div>
      <ul class="collection">
        <li v-for="r in list.rows" :key="r.id">
          <div class="row between">
            <div>
              <h3>{{ modules[r.kind] }}</h3>
              <time>{{ when(r.created_at) }}</time>
            </div>
            <span v-if="r.result.skipped" class="badge warm">{{
              reasons.skipped
            }}</span>
            <span v-else :class="['badge', tint(r.state)]">{{
              status[r.state]
            }}</span>
          </div>
          <p v-if="r.reason">{{ info[r.reason] || r.reason }}</p>
          <p v-if="r.result.count != null && !r.result.skipped">
            已更新 {{ r.result.count }} 条
          </p>
          <UiButton
            v-if="running(r)"
            class="link danger-text"
            :disabled="!!state.busy"
            @click="cancel(r)"
          >
            取消任务
          </UiButton>
          <UiButton
            v-if="r.state === 'done' && !r.result.skipped"
            class="link"
            @click="open(r)"
          >
            查看结果<ChevronRight />
          </UiButton>
        </li>
      </ul>
      <More :list="list" empty="还没有后台任务" />
    </template>
    <template #footer
      ><UiButton class="secondary" @click="close">
        {{ confirm ? "返回" : "完成" }}</UiButton
      ><UiButton
        v-if="confirm"
        class="primary"
        v-check-dates
        @click="run"
        :disabled="!!state.busy || state.host.model_guard || !validDate"
      >
        {{
          planning
            ? request.regenerate
              ? "确认重新生成"
              : "确认生成"
            : "确认调用服务"
        }}
      </UiButton></template
    >
  </Sheet>
</template>
