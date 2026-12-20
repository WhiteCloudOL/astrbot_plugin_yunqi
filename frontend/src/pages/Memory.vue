<script setup lang="ts">
import DialogRow from "../components/DialogRow.vue";
import { computed, watch } from "vue";
import { ChevronRight, NotebookText, RefreshCw } from "@lucide/vue";
import { go, ready, state } from "../state";
import { usePreferences } from "../preferences";
import DraftActions from "../components/DraftActions.vue";
import Feedback from "../components/Feedback.vue";
import ResetButton from "../components/ResetButton.vue";
import HelpTip from "../components/HelpTip.vue";
import Toggle from "../components/Toggle.vue";
import SearchSelect from "../components/SearchSelect.vue";

const { data, draft, loading, error, reset, reload, save } = usePreferences([
  "yunjian_enabled",
  "memory_scope",
  "role_life_memory",
]);
const defaultsChanged = computed(
  () =>
    !draft.form.yunjian_enabled ||
    draft.form.memory_scope !== "persona" ||
    !draft.form.role_life_memory,
);
function restoreDefaults() {
  draft.form.yunjian_enabled = true;
  draft.form.memory_scope = "persona";
  draft.form.role_life_memory = true;
}
const memory = computed(() => data.value?.memory);
watch(memory, (v) => {
  if (v) state.memory = v.status;
});
const labels: Record<string, string> = {
  disabled: "已关闭",
  missing: "未安装",
  unavailable: "暂不可用",
  unauthorized: "待授权",
  incompatible: "版本不兼容",
  connected: "已连接",
};
const commands = [
  ["允许 记忆", "授权使用记忆"],
  ["查找 关键词", "查询摘要"],
  ["待办 [关键词]", "查看本人的待办"],
  ["跟进 年-月-日 时:分 关键词", "申请一次跟进"],
  ["指定跟进 年-月-日 时:分 关键词", "明确联系时间"],
  ["取消跟进 八位编号", "编号见「/云栖 我的约定」"],
] as const;
</script>

<template>
  <section class="card stack narrow">
    <div class="row between wrap">
      <h2 class="row"><NotebookText />云笺记忆</h2>
      <span
        v-if="memory"
        role="status"
        :class="[
          'badge',
          memory.status === 'connected'
            ? 'good'
            : memory.status === 'disabled'
              ? ''
              : 'warm',
        ]"
      >
        {{ labels[memory.status] || "待检查" }}
      </span>
    </div>
    <Feedback
      v-if="!data || error"
      :loading="loading"
      :error="error"
      @retry="reload()"
    />
    <template v-else>
      <div class="perm" id="memory-switch" tabindex="-1">
        <div class="grow">
          <div class="row">
            <strong>启用云笺联动</strong>
            <HelpTip
              text="适用于所有角色。召回同时遵循角色能力、私聊或群聊权限和云笺的可见范围。关闭会取消待跟进事项。"
            />
          </div>
          <p>在私聊和群聊中使用相关记忆，支持待办跟进。</p>
        </div>
        <Toggle
          v-model="draft.form.yunjian_enabled"
          label="启用云笺联动"
          :disabled="!!state.busy"
        /><ResetButton
          label="云笺记忆"
          :disabled="draft.form.yunjian_enabled"
          @reset="draft.form.yunjian_enabled = true"
        />
      </div>
      <div class="field">
        <div class="row between">
          <label
            >全局召回范围
            <HelpTip
              text="默认按同人设、同一用户跨会话召回。支持新能力的云笺也可在群聊中查找该用户获准向本群使用的记忆。跨用户、跨群和明确拒绝仍遵循云笺设置，旧版本群聊使用本群范围。"
          /></label>
          <ResetButton
            label="召回范围"
            :disabled="draft.form.memory_scope === 'persona'"
            @reset="draft.form.memory_scope = 'persona'"
          />
        </div>
        <SearchSelect
          v-model="draft.form.memory_scope"
          label="全局召回范围"
          :options="{
            persona: '同人设跨会话（本人记忆）',
            conversation: '当前私聊或群聊',
          }"
        />
      </div>
      <div v-if="memory?.role_life_memory === 'available'" class="perm">
        <div class="grow">
          <strong>同步角色生活事实</strong>
          <HelpTip
            text="实际完成的可提及日程、公开生成作品及日记中已确认的活动事实会作为角色记忆保存，私人或指定对象素材保留在云栖。关闭后暂停同步；已同步的记录仍由云笺管理。"
          />
        </div>
        <Toggle
          v-model="draft.form.role_life_memory"
          label="同步角色生活事实"
          :disabled="!draft.form.yunjian_enabled || !!state.busy"
        />
        <ResetButton
          label="同步角色生活事实"
          :disabled="draft.form.role_life_memory"
          @reset="draft.form.role_life_memory = true"
        />
      </div>
      <p
        class="callout warn"
        v-if="data.settings.yunjian_enabled && !draft.form.yunjian_enabled"
      >
        保存后将取消所有角色待处理的云笺跟进。再次开启时需重新申请。
      </p>
      <p v-else-if="!data.settings.yunjian_enabled">
        {{
          draft.form.yunjian_enabled
            ? "保存后会检查云笺记忆的连接状态。"
            : "如需联动，可在 AstrBot 插件市场安装云笺记忆。"
        }}
      </p>
      <template v-else-if="memory">
        <div class="softbox stack tight">
          <div class="row wrap between">
            <strong>连接状态 {{ memory.version || "" }}</strong>
            <button
              class="link"
              :disabled="loading || !!state.busy"
              @click="reload(true)"
            >
              <RefreshCw :class="{ spin: loading }" />重新检查
            </button>
          </div>
          <p v-if="memory.status !== 'connected'">{{ memory.message }}</p>
          <div v-else class="row wrap">
            <span
              v-for="(title, key) in {
                group: '群聊召回',
                persona: '同人设召回',
                timing: '时间信息',
                participation: '参与身份',
                pending: '待办筛选',
              }"
              :key="key"
              :class="['badge', memory[key] ? 'good' : 'warm']"
            >
              {{ title }} · {{ memory[key] ? "可用" : "未提供" }}
            </span>
            <span
              class="badge"
              :class="memory.role_life_memory === 'available' ? 'good' : 'warm'"
            >
              角色事实写入接口 ·
              {{
                memory.role_life_memory === "available"
                  ? "已提供"
                  : memory.role_life_memory === "disabled"
                    ? "未授权"
                    : "未提供"
              }}
            </span>
          </div>
        </div>
        <p v-if="memory.role_life_memory === 'disabled'" class="muted">
          请在云笺记忆中开启角色生活事实联动，并授权云栖写入插件接口。
        </p>
        <div v-if="ready" class="compact-list">
          <div class="row between wrap">
            <strong>当前角色</strong>
            <button
              class="link"
              @click="go('privacy', { focus: 'feature-memory' })"
            >
              {{ data.memory_feature ? "已开启记忆" : "开启记忆"
              }}<ChevronRight />
            </button>
          </div>
          <div class="row between wrap">
            <div class="row">
              <strong>个人许可</strong>
              <HelpTip
                text="单次跟进还需为当前角色开启主动消息，允许私聊联系和关心。由本人在原私聊确认每次申请。"
              />
            </div>
            <button
              class="link"
              @click="
                go('people', {
                  tab: 'access',
                  focus: 'permission-memory',
                })
              "
            >
              查看许可<ChevronRight />
            </button>
          </div>
        </div>
      </template>
      <DialogRow title="连接与授权">
        <div class="stack tight">
          <p>
            在同一个 AstrBot 中启用两个插件。打开云笺的「设置 →
            记忆范围与隐私」。
          </p>
          <p>
            <strong>v1.7.0</strong>　在「受信任的同进程插件」中勾选云栖并保存。
          </p>
          <p>
            <strong>v1.7.2 / v1.7.3</strong
            >　开启「启用插件联动」。如设置了联动插件白名单，将
            <code>astrbot_plugin_yunqi</code> 加入现有名单。
          </p>
        </div>
      </DialogRow>
      <DialogRow
        v-if="draft.form.yunjian_enabled"
        title="记忆指令"
        :summary="commands.length + ' 条'"
      >
        <div class="compact-list">
          <div
            class="fact wrap"
            v-for="[command, hint] in commands"
            :key="command"
          >
            <code>/云栖 {{ command }}</code
            ><small>{{ hint }}</small>
          </div>
        </div>
        <p v-if="memory?.confirmation && memory?.window">
          在原私聊中按提示于 {{ memory.confirmation }} 秒内确认。联系窗口最迟在
          {{ memory.window / 3600 }} 小时内结束。
        </p>
      </DialogRow>
      <DraftActions
        :draft="draft"
        :revision="data.settings.revision"
        :defaults-changed="defaultsChanged"
        @defaults="restoreDefaults"
        @save="save()"
        @reset="reset()"
      />
    </template>
  </section>
</template>
