<script setup lang="ts">
import DialogRow from "../components/DialogRow.vue";
import { computed, watch } from "vue";
import SettingsHeading from "../components/SettingsHeading.vue";
import {
  ChevronRight,
  NotebookText,
  RefreshCw,
  Layers3,
  MessagesSquare,
  CircleCheck,
  Radio,
  ArrowRight,
  Sparkles,
} from "@lucide/vue";
import { go, ready, state } from "../state";
import { usePreferences } from "../preferences";
import DraftActions from "../components/DraftActions.vue";
import Feedback from "../components/Feedback.vue";
import ResetButton from "../components/ResetButton.vue";
import HelpTip from "../components/HelpTip.vue";
import Toggle from "../components/Toggle.vue";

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
  <Feedback
    v-if="!data || error"
    :loading="loading"
    :error="error"
    @retry="reload()"
  />
  <div class="stack bridge" v-else>
    <div class="bridge-layout">
      <section class="card stack main">
        <SettingsHeading :icon="NotebookText" title="云笺记忆" tone="lilac">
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
        </SettingsHeading>
        <div class="pair" id="memory-switch" tabindex="-1">
          <div class="grow">
            <div class="row">
              <strong>启用云笺联动</strong>
              <HelpTip
                text="这是联动总开关。召回还取决于平台与会话的功能开关、联系权限和云笺的可见范围。关闭会取消待跟进事项。"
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
            v-if="!draft.form.yunjian_enabled"
            @reset="draft.form.yunjian_enabled = true"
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

        <div class="field">
          <div class="row between">
            <strong
              >全局召回范围
              <HelpTip
                text="默认按同人设、同一用户跨会话召回。支持新能力的云笺也可在群聊中查找该用户获准向本群使用的记忆。跨用户、跨群和明确拒绝仍遵循云笺设置，旧版本群聊使用本群范围。"
            /></strong>
            <ResetButton
              label="召回范围"
              :disabled="draft.form.memory_scope === 'persona'"
              @reset="draft.form.memory_scope = 'persona'"
            />
          </div>

          <div
            id="memory-range"
            tabindex="-1"
            class="scope"
            role="group"
            aria-label="全局召回范围"
          >
            <UiButton
              v-for="item in [
                {
                  key: 'persona',
                  icon: Layers3,
                  label: '同人设跨会话',
                  hint: '记得同一个人在其他会话中分享过的事',
                },
                {
                  key: 'conversation',
                  icon: MessagesSquare,
                  label: '当前私聊或群聊',
                  hint: '仅参考当前聊天中可以使用的记忆',
                },
              ]"
              :key="item.key"
              :aria-pressed="draft.form.memory_scope === item.key"
              @click="draft.form.memory_scope = item.key"
            >
              <component :is="item.icon" />
              <b>{{ item.label }}</b>
              <small>{{ item.hint }}</small>
              <CircleCheck
                v-if="draft.form.memory_scope === item.key"
                class="chosen"
              />
            </UiButton>
          </div>
        </div>
        <div v-if="memory?.role_life_memory === 'available'" class="pair">
          <div class="grow">
            <strong>同步角色生活事实</strong>
            <HelpTip
              text="实际完成的可提及日程、公开生成作品及日记中已确认的活动事实会作为角色记忆保存，私人或指定对象素材保留在云栖。关闭后暂停同步；已同步的记录仍由云笺管理。"
            />
            <p>将角色已完成的公开活动写入云笺。</p>
          </div>
          <Toggle
            v-model="draft.form.role_life_memory"
            label="同步角色生活事实"
            :disabled="!draft.form.yunjian_enabled || !!state.busy"
          />
          <ResetButton
            label="同步角色生活事实"
            v-if="!draft.form.role_life_memory"
            @reset="draft.form.role_life_memory = true"
          />
        </div>

        <div class="recall">
          <div class="row tight">
            <Sparkles /><strong>对话中会怎样用？</strong>
          </div>
          <p v-if="!draft.form.yunjian_enabled">
            云栖仍可独立运行，暂停使用云笺的记忆与待办。
          </p>
          <template v-else>
            <div class="flow">
              <span>收到消息</span><ArrowRight /><span>{{
                draft.form.memory_scope === "persona"
                  ? "查找本人的记忆"
                  : "查找本会话的记忆"
              }}</span
              ><ArrowRight /><span>参考相关内容</span>
            </div>
            <p>
              {{
                draft.form.memory_scope === "persona"
                  ? "例如，对方在另一个私聊里说过喜欢无糖乌龙茶，和同一人设再聊到饮品时就可以参考。"
                  : "例如，在另一个私聊里提到的饮品偏好，不会带到这个会话中。"
              }}
              群聊只会使用可在本群提及的内容。
            </p>
          </template>
        </div>
      </section>
      <aside class="card stack status">
        <SettingsHeading
          id="memory-status"
          tabindex="-1"
          :icon="Radio"
          title="连接状态"
          tone="mint"
        />
        <template v-if="memory && data.settings.yunjian_enabled">
          <div class="stack checks">
            <div class="row wrap between">
              <strong>接口版本 {{ memory.version || "待检查" }}</strong>
              <UiButton
                class="link"
                :disabled="loading || !!state.busy"
                @click="reload(true)"
              >
                <RefreshCw :class="{ spin: loading }" />重新检查
              </UiButton>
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
                :class="
                  memory.role_life_memory === 'available' ? 'good' : 'warm'
                "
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
            云笺暂未开放角色事实写入。可在「记忆范围与联动」检查插件联动设置。
          </p>
          <div v-if="ready" class="compact-list">
            <div class="row between wrap">
              <strong>平台与会话</strong>
              <UiButton
                class="link"
                @click="go('privacy', { focus: 'feature-memory' })"
              >
                记忆功能开关<ChevronRight />
              </UiButton>
            </div>
            <div class="row between wrap">
              <div class="row">
                <strong>个人许可</strong>
                <HelpTip
                  text="单次跟进还需在该会话开启主动消息，允许私聊联系和关心。由本人在原私聊确认每次申请。"
                />
              </div>
              <UiButton
                class="link"
                @click="
                  go('people', {
                    tab: 'access',
                    focus: 'permission-memory',
                  })
                "
              >
                查看许可<ChevronRight />
              </UiButton>
            </div>
          </div>
        </template>

        <p v-else>开启联动并保存后，就能在这里查看可用的能力。</p>
        <div class="links stack tight">
          <DialogRow title="连接与授权">
            <div class="stack tight">
              <p>
                在同一个 AstrBot
                中启用云栖和云笺记忆，再打开这里的「启用云笺联动」并保存。默认设置下，两个插件会自动连接。
              </p>
              <p>
                若仍未连接，请在云笺的「设置 →
                记忆范围与联动」检查「启用插件联动」。若已设置联动插件白名单，将
                <code>astrbot_plugin_yunqi</code> 加入现有名单。
              </p>
              <p class="fine">
                使用云笺 v1.7.0 时，在「受信任的同进程插件」中勾选云栖并保存。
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
              在原私聊中按提示于
              {{ memory.confirmation }} 秒内确认。联系窗口最迟在
              {{ memory.window / 3600 }} 小时内结束。
            </p>
          </DialogRow>
        </div>
      </aside>
    </div>
    <DraftActions
      :draft="draft"
      :revision="data.settings.revision"
      :defaults-changed="defaultsChanged"
      @defaults="restoreDefaults"
      @save="save()"
      @reset="reset()"
    />
  </div>
</template>
<style scoped>
.bridge {
  container: bridge/inline-size;
}
.bridge-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(320px, 1fr);
  gap: var(--gap);
  align-items: start;
}
.pair {
  display: flex;
  align-items: center;
  gap: 8px;
}
.pair .grow {
  min-width: 0;
}
.pair p,
.recall p {
  margin: 4px 0 0;
  line-height: 1.65;
  font-size: 13px;
  color: var(--muted);
}
.pair strong,
.field strong {
  font-size: 15px;
}
.scope {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 195px), 1fr));
  gap: 12px;
}
.scope button {
  border-radius: 16px;
  border: 1px solid var(--line);
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-content: start;
  align-items: center;
  gap: 6px;
  position: relative;
  text-align: left;
  padding: 15px 13px;
  min-width: 0;
}
.scope button small {
  grid-column: 1/-1;
  color: var(--muted);
  line-height: 1.6;
  font-size: 13px;
}
.scope button svg {
  color: var(--brand);
  width: 18px;
  height: 18px;
}
.scope button b {
  font-size: 15px;
  padding-right: 14px;
}
.scope button[aria-pressed="true"],
.scope button:hover {
  border-color: var(--berry);
  background: color-mix(in srgb, var(--tint) 45%, var(--surface));
}
.scope button[aria-pressed="true"] b {
  color: var(--brand);
}
.scope button svg.chosen {
  position: absolute;
  inset: 8px 9px auto auto;
  width: 16px;
  height: 16px;
}
.recall {
  padding: 16px;
  border-radius: 16px;
  background: linear-gradient(
    105deg,
    color-mix(in srgb, var(--lilac-bg) 65%, var(--surface)),
    var(--subtle)
  );
  font-size: 14px;
}
.recall .row {
  color: var(--lilac);
}
.flow {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  margin: 12px 0 8px;
}
.flow span {
  background: var(--surface);
  color: var(--lilac);
  border-radius: 11px;
  padding: 6px 10px;
  font-size: 13px;
  font-weight: 600;
}
.flow svg {
  color: var(--lilac);
  width: 16px;
}
.checks strong {
  font-size: 14px;
}
.checks .row.wrap {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 125px), 1fr));
  gap: 8px;
}
.checks .badge {
  padding: 7px 9px;
  border-radius: 12px;
  justify-content: center;
  text-align: center;
}
.checks .badge:last-child {
  grid-column: 1/-1;
}
@container bridge (max-width:798px) {
  .bridge-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 520px) {
  .scope {
    gap: 8px;
  }
  .scope button {
    padding: 10px 13px;
    gap: 4px;
  }
  .flow {
    gap: 2px;
  }
  .flow span {
    padding: 5px;
    font-size: 12px;
  }
  .flow svg {
    width: 12px;
  }
  .recall {
    padding: 12px;
  }
}
</style>
