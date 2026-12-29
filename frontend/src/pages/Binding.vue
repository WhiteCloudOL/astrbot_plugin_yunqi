<script setup lang="ts">
import AudiencePicker from "../components/AudiencePicker.vue";
import { computed, ref, watch } from "vue";
import {
  NotebookPen,
  UsersRound,
  History,
  DatabaseBackup,
  Plus,
  RefreshCw,
  ArrowRight,
  Link2,
  ShieldCheck,
  Check,
  ChevronRight,
  Undo2,
} from "@lucide/vue";
import {
  api,
  state,
  current,
  ready,
  action,
  sync,
  worldTitle,
  go,
  select,
  useLoad,
  when,
  clearDrafts,
  type Row,
} from "../state";
import { bindings } from "../labels";
import TargetFields from "../components/TargetFields.vue";
import DiscoveryStatus from "../components/DiscoveryStatus.vue";

import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
import Toggle from "../components/Toggle.vue";
import ScopePicker from "../components/ScopePicker.vue";
import PlatformSummary from "../components/PlatformSummary.vue";
import RoleAvatar from "../components/RoleAvatar.vue";
const manage = ref(!!state.args.advanced);
const create = computed(() => !!state.args.create);
const { data, loading, error, reload } = useLoad(
  async () => (create.value || !current.value ? {} : api("binding", {}, true)),
  () => create.value,
);
const migration = computed(() => data.value?.migration);
const target = ref(""),
  group = ref(""),
  impact = ref<Row>(),
  dialog = ref(""),
  src = ref(""),
  dest = ref("");
const chosen = computed(() => state.options.find((t) => t.id === target.value));
const observed = computed(() =>
  state.options.some(
    (t) =>
      t.current &&
      t.id === data.value?.target &&
      (!data.value?.group || t.groups.includes(data.value.group)),
  ),
);
const selection = ref(["profile", "life", "interests", "book"]);
const parts: Record<string, string> = {
  profile: "角色档案",
  life: "生活和日程",
  interests: "兴趣项目",
  book: "通用世界书",
  works: "可公开作品",
  models: "模型及价格",
  prompts: "通用提示词",
  relations: "关系及资料",
  addresses: "称呼",
  groups: "群设置",
  learning: "手动表达",
};
const reasons: Record<string, string> = {
  manual: "重新绑定",
  initial: "首次绑定",
  rename: "人设改名",
  restore: "恢复绑定",
  import: "迁入角色",
};
const sensitive = ["groups", "relations", "addresses", "learning"];
const personal = computed(() =>
  migration.value?.selection?.some((x: string) => sensitive.includes(x)),
);
const conflict = computed(() =>
  state.worlds.find((w) => w.id === impact.value?.occupied),
);
const changed = computed(
  () => impact.value?.same && target.value !== data.value?.target,
);
const pending = computed(() =>
  migration.value?.pairs?.some((p: Row) => !p.applied),
);
const canActivate = computed(
  () =>
    ["review", "paused"].includes(current.value?.state || "") &&
    observed.value &&
    !pending.value,
);
const stageNames: Record<string, string> = {
  transfer: "迁移并保持暂停",
  bind: "确认绑定",
  activate: "启用角色",
  rollback: "恢复原绑定",
  follow_rename: "确认仅改名",
  mapping: "确认对象映射",
};
watch([target, group], () => (impact.value = undefined));
function refresh() {
  action(async () => {
    await sync(state.active, true);
    impact.value = undefined;
    state.version++;
  }, "已更新人设与会话");
}
function toggle() {
  action(async () => {
    await api("world_save", {
      revision: current.value!.revision,
      follow: !data.value!.follow,
    });
    await sync();
    state.version++;
  }, "跟随方式已更新");
}
function preview() {
  action(async () => {
    const scope = { target: target.value, group: group.value };
    const result = await api("impact", scope, true);
    if (scope.target === target.value && scope.group === group.value)
      impact.value = result;
  });
}
async function apply() {
  const op = dialog.value;
  await action(
    async () => {
      if (op === "mapping") {
        await api("mapping", { source: src.value, target: dest.value });
        src.value = dest.value = dialog.value = "";
        state.version++;
        return;
      }
      const body =
        op === "activate"
          ? { target: data.value!.target, group: data.value!.group }
          : op === "rollback"
            ? {}
            : {
                target: target.value,
                group: group.value,
                ...(op === "transfer"
                  ? { selection: selection.value, stamp: impact.value!.stamp }
                  : {}),
              };
      const next = await api(op, body);
      clearDrafts();
      await sync(next.id, true);
      dialog.value = "";
      select(next.id);
    },
    op === "mapping"
      ? "已保存资料关联"
      : op === "rollback"
        ? "原绑定已恢复"
        : op === "transfer"
          ? "角色已迁移，核实并启用后沿用目标平台设置"
          : "已更新绑定",
  );
}
function remove(p: Row) {
  action(async () => {
    await api("mapping_remove", { id: p.code, revision: p.revision });
    state.version++;
  }, "已移除未确认的映射");
}
</script>
<template>
  <Feedback v-if="!data" :loading="loading" :error="error" @retry="reload" />
  <div v-else-if="create" class="stack card narrow">
    <div>
      <h2>高级管理 · 建立独立范围</h2>
      <p>
        仅用于已有会话需要独立生活或恢复身份关联的情况。启用平台后，新会话可在正常聊天时识别。
      </p>
    </div>
    <div class="stack">
      <div class="row between">
        <h3>选择平台与人设</h3>
        <UiButton class="link" :disabled="!!state.busy" @click="refresh">
          <RefreshCw />刷新目标
        </UiButton>
      </div>
      <TargetFields
        v-if="state.options.some((t) => t.current && !t.profile)"
        v-model:target="target"
        v-model:group="group"
        live
      />
      <DiscoveryStatus v-else />
      <p class="fine">
        只展示实际观察到的目标。对应身份已在使用时，不能创建重复范围。
      </p>
      <div class="row wrap end">
        <UiButton class="link" @click="go('binding')">返回平台与人设</UiButton>
        <UiButton class="secondary" @click="go('data')">从迁移包导入</UiButton>
        <UiButton
          class="primary"
          :disabled="!!state.busy || !chosen?.current"
          @click="dialog = 'bind'"
        >
          <Link2 />绑定这个角色
        </UiButton>
      </div>
    </div>
  </div>
  <div v-else-if="!current" class="stack">
    <DiscoveryStatus /><UiButton class="secondary" @click="go('data')">
      从备份导入
    </UiButton>
  </div>
  <div v-else class="binding-layout">
    <div class="stack">
      <section class="card stack binding-profile">
        <header class="binding-hero">
          <RoleAvatar
            :label="worldTitle(current)"
            :account="current.avatar_key"
          />
          <div class="grow">
            <div class="row wrap">
              <h2>{{ worldTitle(current) }}</h2>
              <span :class="['badge', ready ? 'good' : 'warm']">{{
                ready ? "人设已绑定" : bindings[current.state]
              }}</span>
            </div>
            <p>
              {{ current.group_key ? "独立群聊 · " : ""
              }}{{ current.persona_name }} · {{ current.sessions || 0 }} 个会话
            </p>
          </div>
          <UiButton v-if="ready" class="secondary" @click="go('persona')"
            ><NotebookPen />角色档案</UiButton
          >
          <UiButton
            v-else-if="canActivate"
            class="primary"
            :disabled="!!state.busy"
            @click="dialog = 'activate'"
            ><ShieldCheck />启用角色</UiButton
          >
        </header>
        <PlatformSummary v-if="ready || current.state === 'paused'" compact />
        <p v-if="!ready" class="callout warn">
          {{
            canActivate
              ? "当前角色已暂停。核实人设后可恢复角色，平台开关将单独生效。"
              : "当前绑定需要核实。请打开「角色迁移与绑定」检查人设与关联对象。"
          }}
        </p>
        <div v-if="ready" class="row between follow-name">
          <div class="grow">
            <h3>跟随 AstrBot 人设改名</h3>
            <p>识别到同一人设改名时，继续沿用这个角色和已有资料。</p>
          </div>
          <Toggle
            label="自动跟随人设改名"
            :model-value="data.follow"
            :disabled="!!state.busy"
            @update:model-value="toggle"
          />
        </div>
        <div class="transfer-row">
          <UiButton class="link" @click="manage = true"
            ><Link2 />角色迁移与绑定<ChevronRight
          /></UiButton>
          <UiButton class="link" @click="go('data')"
            ><DatabaseBackup />备份与跨机迁移<ChevronRight
          /></UiButton>
        </div>
      </section>
      <Sheet
        v-if="manage"
        center
        wide
        title="角色迁移与绑定"
        @close="manage = false"
      >
        <div class="stack">
          <div class="callout warn" v-if="current.state === 'legacy'">
            请先选择对应人设，个人资料需另行关联。
          </div>
          <template v-else-if="!ready">
            <p class="callout warn">
              {{
                pending
                  ? "请先完成或移除待确认的对象关联。"
                  : observed
                    ? "已核实人设。请先检查接入平台和对应的主动消息设置，再启用角色。"
                    : data.profile
                      ? "暂未找到原人设。请刷新人设列表，或选择新的人设进行迁移。"
                      : "请在对应会话发送「/云栖 帮助」后刷新。若已换账号或重建人设，请重新绑定。"
              }}
            </p>
            <div class="row wrap">
              <UiButton
                class="primary"
                :disabled="!!state.busy || !canActivate"
                @click="dialog = 'activate'"
              >
                <ShieldCheck />启用角色
              </UiButton>
              <UiButton
                class="secondary"
                v-if="migration?.source"
                @click="dialog = 'rollback'"
              >
                <Undo2 />恢复原绑定
              </UiButton>
              <UiButton class="link" @click="refresh"
                ><RefreshCw />刷新</UiButton
              >
            </div>
          </template>
          <UiButton class="link" @click="go('binding', { create: true })">
            <Plus />建立独立范围
          </UiButton>
          <hr v-if="migration?.source" />
          <section class="stack" v-if="migration?.source">
            <h2>迁移内容</h2>
            <p>
              {{
                migration.selection.map((k: string) => parts[k]).join("、") ||
                "仅迁移绑定"
              }}。在启用新角色前可撤销迁移。
            </p>
            <template v-if="personal">
              <p>
                先为新角色启用目标平台，再到目标会话发送「/云栖
                登记」。先关联群，再关联成员。跨账号或群聊时，双方需在 24
                小时内确认，原会话可按编号确认已发起的关联。
              </p>
              <div class="fields wide">
                <div class="field">
                  原对象<AudiencePicker op="mapping_people" v-model="src" />
                </div>
                <div class="field">新对象<AudiencePicker v-model="dest" /></div>
              </div>
              <UiButton
                class="secondary"
                :disabled="!src || !dest || !!state.busy"
                @click="dialog = 'mapping'"
              >
                关联资料
              </UiButton>
              <div class="fact wrap" v-for="p in migration.pairs" :key="p.code">
                <div class="grow">
                  <strong
                    >{{ p.old_name || "原对象" }} →
                    {{ p.new_name || "目标对象" }}</strong
                  >
                  <p v-if="p.applied" class="good-text">已匹配</p>
                  <template v-else
                    ><p>
                      {{ !p.source_ok ? "待原会话确认 " : ""
                      }}{{ !p.dest_ok ? "待新会话确认" : "" }} ·
                      {{ when(p.created_at + 86400) }} 截止
                    </p>
                    <code>/云栖 确认映射 {{ p.code }}</code></template
                  >
                </div>
                <UiButton
                  class="tertiary danger-text"
                  v-if="!p.applied"
                  @click="remove(p)"
                >
                  移除
                </UiButton>
              </div>
            </template>
          </section>
          <section v-if="!migration?.source" class="stack">
            <div class="row between">
              <h2>
                {{
                  current.state === "legacy" ? "关联旧角色" : "更换平台或人设"
                }}
              </h2>
              <UiButton class="link" @click="refresh">
                <RefreshCw />刷新目标
              </UiButton>
            </div>
            <TargetFields
              v-model:group="group"
              v-model:target="target"
              profiles
            />
            <UiButton
              class="secondary"
              :disabled="!chosen?.current || !!state.busy"
              @click="preview"
            >
              检查占用与影响范围<ArrowRight />
            </UiButton>
            <template v-if="impact">
              <div class="callout" v-if="impact.same">
                {{
                  changed
                    ? "平台和人设标识一致，可尝试核实改名并保留原角色。"
                    : "已是当前绑定，无需迁移。"
                }}
              </div>
              <p class="callout warn" v-else-if="impact.occupied">
                目标被「{{ worldTitle(conflict) }}」占用，不能覆盖。<UiButton
                  v-if="
                    conflict &&
                    conflict.id !== state.active &&
                    conflict.state !== 'retired'
                  "
                  class="link"
                  @click="select(impact.occupied)"
                >
                  切换过去
                </UiButton>
              </p>
              <template v-else>
                <p v-if="impact.placeholder" class="callout">
                  将归档自动创建的空角色，用迁移资料接入目标人设。
                </p>
                <div class="callout warn">
                  {{
                    impact.cross
                      ? "涉及跨账号或数据源。"
                      : "切换后请重新关联资料。"
                  }}原角色有 {{ impact.counts.contacts }} 个对象、{{
                    impact.counts.pending
                  }}
                  条未决安排。未决投递、会话地址、密钥、许可都不会转入。
                </div>
                <h3>选择要迁移的范围</h3>
                <div class="fields">
                  <label v-for="(l, k) in parts" class="check" :key="k"
                    ><UiInput
                      type="checkbox"
                      v-model="selection"
                      :value="k"
                      :disabled="
                        current.state === 'legacy' && sensitive.includes(k)
                      "
                    />{{ l }}
                    <small v-if="k in impact.counts">{{
                      impact.counts[k]
                    }}</small></label
                  >
                </div>
                <p class="fine">
                  数量为来源角色记录总数。只迁移符合范围的资料，个人内容需逐人映射。群成员需先选群设置并确认对应群。
                </p>
                <UiButton
                  class="primary"
                  :disabled="!!state.busy"
                  @click="dialog = 'transfer'"
                >
                  继续迁移
                </UiButton>
              </template>
              <UiButton
                v-if="changed"
                class="primary"
                :disabled="!!state.busy || !chosen?.current"
                @click="dialog = 'follow_rename'"
              >
                核实并跟随改名
              </UiButton>
            </template>
          </section>
        </div>
      </Sheet>
      <DiscoveryStatus />
    </div>
    <aside class="stack">
      <section class="card stack binding-scopes">
        <h2 class="row">
          <span class="mini-icon"><UsersRound /></span>已识别的角色
        </h2>
        <ScopePicker
          :model-value="state.active"
          @update:model-value="select($event, 'binding')"
        />
      </section>
      <section class="card stack binding-changes">
        <h2 class="row">
          <span class="mini-icon"><History /></span>变化记录
        </h2>
        <p v-if="!data.changes.length">还没有绑定变更</p>
        <ol v-else class="binding-log">
          <li v-for="x in data.changes" :key="x.epoch">
            <span class="step-dot">{{ x.epoch }}</span>
            <div class="grow">
              <strong>{{ reasons[x.reason] || "绑定变动" }}</strong>
              <p>{{ x.persona_name }}</p>
              <time>{{ when(x.changed_at) }}</time>
            </div>
          </li>
        </ol>
      </section>
    </aside>
  </div>
  <Sheet v-if="dialog" center :title="stageNames[dialog]" @close="dialog = ''">
    <div
      class="softbox"
      v-if="chosen && ['bind', 'transfer', 'follow_rename'].includes(dialog)"
    >
      {{ chosen.adapter }} {{ chosen.account }} · {{ chosen.persona }} ·
      {{ group ? "仅群 " + group : chosen.profile ? "按人设接入" : "当前账号" }}
    </div>
    <p v-if="dialog === 'bind'">
      选定范围将拥有独立角色，原角色保留已有记录。新角色默认不接入平台。在「启用平台」勾选实例后，会沿用对应平台和会话的联系设置。
    </p>
    <p v-else-if="dialog === 'transfer'" class="callout warn">
      原角色停止调度并归档，未决安排和审批将作废。目标保持暂停，需再次核实才能启用。恢复绑定也不会重发旧安排。
    </p>
    <p v-else-if="dialog === 'mapping'">
      请确认两边为同一人或群聊。同一平台登录账号与身份完全相符时立即转入所选资料，其他情况需两侧分别确认。已应用的映射只能通过回退此次迁移来放弃。
    </p>
    <p v-else-if="dialog === 'follow_rename'">
      仅可靠的连续人设记录可以沿用原角色。云笺跟进须重新确认。
    </p>
    <p v-else-if="dialog === 'rollback'">
      将归档当前已暂停的角色，恢复原绑定。未决安排不会恢复。重新启用后，联系策略沿用目标平台和会话的设置。
    </p>
    <p v-else>
      将启用「{{
        worldTitle(current)
      }}」。仅接入为该角色开启的平台，旧安排不会补发。若平台或会话已开启主动消息，可能发起新联系。
      <template v-if="migration?.source">启用后不能直接回退本次迁移。</template>
    </p>
    <template #footer
      ><UiButton class="secondary" :disabled="!!state.busy" @click="dialog = ''"
        >返回</UiButton
      ><UiButton class="primary" @click="apply" :disabled="!!state.busy">
        <Check />{{ stageNames[dialog] }}
      </UiButton></template
    >
  </Sheet>
</template>
<style scoped>
.binding-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.8fr) minmax(306px, 1fr);
  align-items: start;
  gap: 20px;
}
.binding-profile {
  padding: 0;
  gap: 0;
  container: profile / inline-size;
  --pad: 24px;
}
.binding-hero,
.transfer-row,
.binding-log li {
  display: flex;
  align-items: center;
  gap: 15px;
}
.binding-hero {
  padding: var(--pad);
  padding-bottom: 21px;
  background:
    radial-gradient(ellipse at 90% -70%, var(--peach), transparent 75%),
    linear-gradient(180deg, var(--soft), transparent);
  border-radius: inherit;
}
.binding-hero h2 {
  font-size: 22px;
  line-height: 1.42;
  overflow-wrap: anywhere;
}
.binding-hero :deep(.avatar) {
  width: 64px;
  height: 64px;
  border: 3px solid var(--surface);
  border-radius: 23px;
  box-shadow: 0 4px 12px var(--halo);
}
.binding-hero .secondary {
  background: var(--surface);
  min-height: 38px;
  padding: 8px 14px;
  font-size: 14px;
}
.binding-profile p,
.binding-log p,
.binding-log time {
  font-size: 13px;
  line-height: 1.6;
  color: var(--muted);
  margin-top: 4px;
  overflow-wrap: anywhere;
}
.binding-profile .platform-summary {
  margin-inline: var(--pad);
  box-shadow: none;
  border-radius: 16px;
  background: var(--subtle);
  border-color: transparent;
}
.binding-profile .platform-summary.missing {
  background: var(--soft);
}
.binding-profile .callout {
  margin: 15px var(--pad);
}
.follow-name {
  margin: 20px var(--pad);
}
.follow-name h3 {
  line-height: 1.5;
  font-size: 15px;
}
.transfer-row {
  margin-inline: var(--pad);
  padding: 15px 0;
  border-top: 1px solid var(--line);
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 9px 15px;
}
.transfer-row .link {
  font-size: 14px;
  min-height: 32px;
}
.transfer-row .link:last-child {
  color: var(--muted);
}
.transfer-row .link:hover {
  color: var(--accent);
}
.transfer-row svg {
  width: 16px;
}
.binding-scopes .mini-icon {
  color: var(--lilac);
  background: var(--lilac-bg);
}
.binding-changes .mini-icon {
  color: var(--sky);
  background: var(--sky-bg);
}
.binding-log {
  list-style: none;
  padding: 0;
  margin: 0;
}
.binding-log li {
  align-items: flex-start;
  position: relative;
  gap: 14px;
  font-size: 14px;
}
.binding-log li:not(:last-child) {
  padding-bottom: 20px;
}
.binding-log li:not(:last-child):before {
  position: absolute;
  content: "";
  left: 15px;
  top: 32px;
  bottom: 0;
  pointer-events: none;
  border-left: 1px dashed var(--border);
}
.step-dot {
  width: 32px;
  height: 32px;
  flex: none;
  display: grid;
  place-items: center;
  background: var(--subtle);
  color: var(--muted);
  border-radius: 50%;
  font-size: 13px;
  font-weight: 620;
}
.binding-log li:first-child .step-dot {
  color: var(--accent);
  background: var(--tint);
}
.binding-log time {
  font-size: 12px;
}
@container profile (width<480px) {
  .binding-hero {
    flex-wrap: wrap;
    gap: 10px;
  }
  .binding-hero .grow {
    flex: 1 1 60%;
  }
  .binding-hero h2 {
    font-size: 19px;
  }
  .binding-hero :deep(.avatar) {
    width: 50px;
    height: 50px;
    border-radius: 18px;
  }
  .binding-hero .secondary,
  .binding-hero .primary {
    flex: 1 1 100%;
  }
  .transfer-row .link {
    font-size: 13px;
  }
  .binding-profile .platform-summary :deep(.launch) {
    padding: 12px 10px;
    gap: 8px;
  }
  .binding-profile .platform-summary :deep(.launch-action) {
    font-size: 0;
  }
  .binding-profile .platform-summary :deep(.mini-icon) {
    width: 30px;
    height: 30px;
  }
}
@media (max-width: 1060px) {
  .binding-layout {
    grid-template-columns: minmax(0, 1.4fr) minmax(269px, 1fr);
    gap: 15px;
  }
  .binding-profile {
    --pad: 17px;
  }
}
@media (max-width: 890px) {
  .binding-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
