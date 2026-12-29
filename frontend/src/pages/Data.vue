<script setup lang="ts">
import HelpTip from "../components/HelpTip.vue";
import SettingsHeading from "../components/SettingsHeading.vue";
import DiscoveryStatus from "../components/DiscoveryStatus.vue";
import { ref, watch, computed } from "vue";
import {
  Archive,
  DatabaseBackup,
  Download,
  Upload,
  RefreshCw,
  ChevronRight,
  Undo2,
  Server,
  History,
  ArrowRight,
} from "@lucide/vue";
import {
  state,
  api,
  current,
  ready,
  snapshot,
  Passed,
  worldTitle,
  action,
  go,
  bridge,
  clearDrafts,
  sync,
  select,
  when,
  useLoad,
  exportFile,
  type Row,
} from "../state";
import { modules, permissions } from "../labels";
import TargetFields from "../components/TargetFields.vue";
import Feedback from "../components/Feedback.vue";
import Sheet from "../components/Sheet.vue";
const { data, error, loading, reload } = useLoad(() =>
  api("diagnostics", {}, true),
);
const dialog = ref(""),
  name = ref(""),
  target = ref(""),
  group = ref(""),
  token = ref(""),
  fileName = ref(""),
  preview = ref<Row>();
const parts: Record<string, string> = {
  events: "日程",
  projects: "项目",
  notes: "生活记录",
  works: "公开作品",
  books: "通用世界书",
  prompts: "通用模板",
};
const titles: Record<string, string> = {
  restore: "恢复本机备份",
  backup: "创建本机备份",
  portable: "导出迁移包",
  import: "导入迁移包",
  diagnostics: "导出脱敏诊断",
};
const actors: Record<string, string> = {
  admin: "管理员",
  system: "云栖",
  host: "AstrBot",
  yunjian: "云笺记忆",
  self: "本人",
  restore: "恢复工具",
  group_admin: "群管理员",
};
const historyOpen = ref(false);
const events: Record<string, string> = {
  "settings.change": "更新角色档案",
  "primary.add": "添加主要用户",
  "primary.settings": "更新主要用户设置",
  "primary.exclude": "排除主要用户",
  "primary.inherit": "恢复管理员继承",
  "relay.intent": "发起消息转述",
  "relay.submitted": "转述已提交至目标平台",
  "relay.failed": "目标平台未接受转述",
  "relay.unknown": "转述提交结果待确认",
  "profile.import": "历史关系资料导入",
  "global.change": "更新全局设置",
  "config.update": "更新插件设置",
  "config.import": "导入原有设置",
  "config.yunjian": "更新云笺记忆设置",
  "binding.initial": "接入人设",
  "binding.manual": "调整人设绑定",
  "binding.activate": "启用角色",
  "binding.restore": "恢复人设绑定",
  "binding.rename": "同步人设名称",
  "binding.replaced": "更换角色绑定",
  binding_changed: "人设绑定变更，暂停联系",
  review: "人设变更，等待确认",
  "backup.restore": "恢复本机备份",
  "portable.import": "导入迁移包",
  migration: "为迁移角色暂停联系",
  "export.portable": "导出迁移包",
  "export.diagnostics": "导出脱敏诊断",
  "export.moment": "导出动态",
  "export.usage": "导出用量记录",
  "transfer.staged": "准备迁移角色",
  "mapping.apply": "关联原有会话",
  "task.cancel": "取消后台任务",
  "contact.pause": "暂停联系",
  "contact.resume": "恢复联系",
  "contact.busy": "设置忙碌",
  "contact.free": "结束忙碌",
  "air.feedback": "反馈群聊接话效果",
  "profile.edit": "更新用户或群聊设置",
  "profile.erase": "删除会话资料",
  "consent.all": "更新联系设置",
  bulk: "批量更新联系设置",
  arrange: "新建联系安排",
  "job.cancel": "取消安排",
  "job.skip": "跳过本次联系",
  "job.reschedule": "调整联系时间",
  "job.asset": "调整附带作品",
  "images.settings": "更新绘图设置",
  "delivery.settings": "更新消息与语音设置",
  "delivery.audition": "试听语音",
  "quota.remove": "移除用量限制",
  "quota.save": "更新用量限制",
  "quota.reconcile": "校准用量记录",
  "template.save": "更新提示词模板",
  "phrase.edit": "修改学习词条",
  "phrase.create": "添加学习词条",
  "phrase.learn": "学习新词条",
  "phrase.accept": "接受学习词条",
  "phrase.reject": "拒绝学习词条",
  "phrase.understand": "将黑话设为仅理解",
  "phrase.review": "完成模型审核",
  "phrases.delete": "删除学习词条",
  "book.import": "导入世界书",
  "books.delete": "删除世界书条目",
  "notes.delete": "删除生活记录",
  "suggestions.delete": "删除建议",
  "event.planned": "安排活动",
  "event.ongoing": "开始活动",
  "event.blocked": "记录活动受阻",
  "event.finished": "完成活动",
  "event.cancelled": "取消活动",
  "step.advance": "推进项目",
  "step.setback": "记录项目受挫",
  "step.delay": "推迟项目进度",
  "step.complete": "完成项目",
  "asset.save": "更新作品",
  "asset.remove": "移除作品",
  "asset.download": "下载作品",
  "moment.draft": "保存动态草稿",
  "moment.approve": "通过动态审核",
  "moment.schedule": "安排发布时间",
  "moment.revoke": "撤销动态审批",
  "moment.favorite": "调整动态收藏",
  "wall.review": "动态等待审核",
  "wall.local": "发布到本地空间",
  "wall.published": "动态发布成功",
  "wall.failed": "动态发布失败",
  "wall.unknown": "动态发布结果待确认",
};
function eventName(code: string) {
  if (Object.hasOwn(events, code)) return events[code];
  const [topic, key] = code.split(".");
  if (topic === "queue" && Object.hasOwn(modules, key))
    return "安排" + modules[key];
  if (topic === "consent" && Object.hasOwn(permissions, key))
    return "更新授权 · " + permissions[key];
  return "其他操作";
}
watch([target, group], () => (preview.value = undefined));
function open(s: string, b = "") {
  if (s === "import") {
    token.value = fileName.value = target.value = group.value = "";
    preview.value = undefined;
  }
  name.value = b;
  dialog.value = s;
}
function refresh() {
  action(async () => {
    await sync(state.active, true);
    preview.value = undefined;
  });
}
function upload(e: Event) {
  const input = e.target as HTMLInputElement,
    file = input.files?.[0];
  input.value = "";
  if (!file) return;
  // A failed replacement must never leave a previously verified package active.
  token.value = fileName.value = "";
  preview.value = undefined;
  const key = snapshot();
  action(async () => {
    if (file.size > 48 * 1024 * 1024)
      throw new Error("当前仅支持 48 MB 以内的云栖迁移包。");
    const result = await bridge().upload("package/upload", file);
    if (key !== snapshot()) throw new Passed();
    if (!result.token) throw new Error(result.message || "上传失败");
    token.value = result.token;
    fileName.value = file.name;
  }, "文件已暂存，尚未导入");
}
const stage = computed(() =>
  !preview.value ? "检查导入范围" : "导入并保持暂停",
);
const blocked = computed(
  () =>
    dialog.value === "import" &&
    (!token.value ||
      !state.options.some(
        (t) =>
          t.id === target.value &&
          t.current &&
          (!group.value || t.groups.includes(group.value)),
      ) ||
      preview.value?.existing ||
      preview.value?.occupied),
);
const names: Record<string, string> = {
  restore: "确认恢复",
  backup: "创建备份",
  diagnostics: "生成诊断包",
  portable: "暂停角色并导出",
};
async function apply() {
  const op = dialog.value,
    check = op === "import" && !preview.value;
  await action(
    async () => {
      if (op === "import") {
        const result = await api(
          "import",
          {
            token: token.value,
            target: target.value,
            group: group.value,
            stamp: preview.value?.stamp || "",
          },
          check,
        );
        if (check) {
          preview.value = result;
          return;
        }
        await sync(result.id, true);
        select(result.id);
      } else if (op === "backup") {
        await api(op);
        reload(true);
      } else if (op === "restore") {
        await api(op, { name: name.value, confirm: true });
        clearDrafts();
        await sync("", true);
        select(state.active);
      } else if (op === "portable") {
        try {
          await exportFile(op);
        } finally {
          await sync();
          state.version++;
        }
      } else await exportFile(op);
      dialog.value = "";
    },
    check
      ? ""
      : op === "restore"
        ? "恢复完成，主动联系已暂停"
        : op === "backup"
          ? "本机数据库备份已完成"
          : op === "import"
            ? "导入完成，可在平台与人设中启用"
            : "已生成导出包",
  );
}
</script>
<template>
  <Feedback v-if="!data" :loading="loading" :error="error" @retry="reload" />
  <div v-else class="duo">
    <div class="stack">
      <DiscoveryStatus />
      <section class="card stack">
        <SettingsHeading :icon="DatabaseBackup" title="备份与迁移">
          <template #help
            ><HelpTip
              label="备份与迁移的区别"
              text="本机备份包含所有角色的数据库。迁移包只迁出当前角色可转移的资料。"
          /></template>
          <UiButton class="link" @click="go('binding')"
            >管理当前平台与人设<ArrowRight
          /></UiButton>
        </SettingsHeading>
        <div class="transfers">
          <UiButton class="settings-link" @click="open('backup')">
            <span class="mini-icon brand"><Archive /></span>
            <div class="grow">
              <strong>备份本机数据库</strong>
              <p>保留本机所有角色的数据库快照</p>
            </div>
            <ChevronRight />
          </UiButton>
          <UiButton
            class="settings-link"
            :disabled="!ready"
            @click="open('portable')"
          >
            <span class="mini-icon warm"><Download /></span>
            <div class="grow">
              <strong>迁出当前角色</strong>
              <p>
                {{
                  ready
                    ? worldTitle(current) + " · 将暂停当前角色"
                    : "请选择已启用的角色"
                }}
              </p>
            </div>
            <ChevronRight />
          </UiButton>
          <UiButton class="settings-link" @click="open('import')">
            <span class="mini-icon good"><Upload /></span>
            <div class="grow">
              <strong>导入迁移包</strong>
              <p>先查看迁移内容，再决定是否导入</p>
            </div>
            <ChevronRight />
          </UiButton>
        </div>
      </section>
      <section class="card stack">
        <SettingsHeading :icon="Archive" title="本机备份" tone="lilac">
          <template #help
            ><HelpTip
              label="本机备份内容"
              text="显示最近 20 份备份。图片保存在原素材目录，恢复前需保留该目录。"
          /></template>
          <UiButton class="link" @click="reload(true)"
            ><RefreshCw />刷新</UiButton
          >
        </SettingsHeading>
        <div v-if="data.backups.length" class="compact-list">
          <div v-for="x in data.backups" :key="x.name" class="row">
            <div class="grow">
              <strong
                >{{ when(x.at) }} ·
                {{ (x.size / 1048576).toFixed(2) }} MB</strong
              >
              <p class="fine">{{ x.name }}</p>
            </div>
            <UiButton class="secondary" @click="open('restore', x.name)">
              <Undo2 />恢复
            </UiButton>
          </div>
        </div>
        <p class="no-backups" v-else>
          还没有本机数据库备份。备份后可在这里查看和恢复最近 20 份记录。
        </p>
      </section>
    </div>
    <aside class="card stack diagnostics">
      <SettingsHeading :icon="Server" title="运行状态" tone="mint">
        <UiButton class="link" :disabled="loading" @click="reload(true)">
          <RefreshCw :class="{ spin: loading }" />刷新状态
        </UiButton>
      </SettingsHeading>
      <div class="row wrap flags">
        <span :class="['badge', data.enabled ? 'good' : 'quiet']">
          {{ data.enabled ? "云栖已启用" : "云栖已停用" }}
        </span>
        <span :class="['badge', data.personas ? 'good' : 'warm']">
          {{ data.personas ? "人设已加载" : "等待加载人设" }}
        </span>
        <span v-if="data.guard" class="badge warm">已暂停外发</span>
        <span v-if="data.models_blocked" class="badge warm"
          >已暂停模型调用</span
        >
      </div>
      <section class="intake stack tight" v-if="data.intake">
        <div class="row between wrap">
          <h3>
            会话接入<HelpTip
              label="会话接入统计"
              text="观察消息包含已启用的群聊观察。接入对话只统计成功进入普通聊天的消息。未接入包括未识别身份、人设未就绪、权限限制或队列已满。三项独立计数。"
            />
          </h3>
          <small>本次启动以来</small>
        </div>
        <dl class="counts">
          <div>
            <dt>观察消息</dt>
            <dd>{{ data.intake.observed }}</dd>
          </div>
          <div>
            <dt>接入对话</dt>
            <dd class="good-text">{{ data.intake.joined }}</dd>
          </div>
          <div>
            <dt>未接入</dt>
            <dd :class="{ 'warm-text': data.intake.rejected }">
              {{ data.intake.rejected }}
            </dd>
          </div>
        </dl>
        <div class="row between wrap">
          <small>最近接入</small>
          <time>{{
            data.intake.last_seen ? when(data.intake.last_seen) : "暂无记录"
          }}</time>
        </div>
      </section>
      <dl class="health">
        <div class="fact">
          <dt>待处理消息</dt>
          <dd>{{ data.pending }}</dd>
        </div>
        <div class="fact">
          <dt>发送结果待确认</dt>
          <dd :class="{ 'warm-text': data.unknown }">{{ data.unknown }}</dd>
        </div>
        <div class="fact">
          <dt>后台服务 / 排队任务</dt>
          <dd>{{ data.workers }} / {{ data.waiting }}</dd>
        </div>
        <div class="fact">
          <dt>处理异常 / 已跳过</dt>
          <dd :class="{ 'warm-text': data.errors || data.dropped }">
            {{ data.errors }} / {{ data.dropped }}
          </dd>
        </div>
      </dl>
      <small>云栖 v{{ data.plugin }} · AstrBot v{{ data.host }}</small>
      <div class="diagnostic-tools">
        <UiButton class="secondary" @click="historyOpen = true">
          <History />最近操作
        </UiButton>
        <UiButton
          class="secondary"
          @click="open('diagnostics')"
          :disabled="!ready"
        >
          <Download />导出脱敏诊断
        </UiButton>
      </div>
    </aside>
  </div>
  <Sheet
    v-if="historyOpen && data"
    center
    title="最近操作"
    sub="所有角色 · 最近 20 条"
    @close="historyOpen = false"
  >
    <ol class="audit-events" v-if="data.recent.length">
      <li v-for="(r, i) in data.recent" :key="i">
        <div>
          <b>{{ eventName(r.action) }}</b><small>{{
            actors[r.actor] || "系统"
          }}</small>
        </div>
        <time>{{ when(r.at) }}</time>
      </li>
    </ol>
    <Feedback v-else empty="暂无操作记录" />
  </Sheet>
  <Sheet
    v-if="dialog"
    center
    :title="titles[dialog]"
    :sub="dialog === 'portable' ? worldTitle(current) : ''"
    @close="dialog = ''"
  >
    <template v-if="dialog === 'restore'">
      <div class="callout warn">
        将先备份当前数据库，再用所选备份恢复全部角色。保留本机的全局、平台和会话偏好，以及后续撤回和拒绝记录。
      </div>
      <p>{{ name }}</p>
      <p>
        恢复后暂停主动联系，旧审批和待发消息失效。请在「平台与人设」重新启用角色，再按需授权和配置服务。
      </p>
    </template>
    <template v-else-if="dialog === 'portable'">
      <div class="callout warn">
        迁出会暂停当前角色，停止待发消息、旧审批和后台任务。迁入后请保持原角色停用。
      </div>
      <p>
        包括角色档案、通用世界书、项目、角色活动、部分生活记录、角色模板与公开素材。请确认手写内容不含私人信息。文件最大
        48 MB。
      </p>
    </template>
    <p v-else-if="dialog === 'backup'">
      备份将保存在本机，包含所有角色的私密资料。
    </p>
    <p v-else-if="dialog === 'diagnostics'">
      包含版本、待处理任务数量、连接状态和近期操作类别。不包含消息、档案、密钥或备份文件。
    </p>
    <template v-else-if="dialog === 'import'">
      <label class="field"
        >选择云栖迁移包<UiFile
          type="file"
          accept=".zip,application/zip"
          @change="upload"
          :disabled="!!state.busy"
        /><small v-if="fileName">已暂存 {{ fileName }}</small></label
      >
      <TargetFields
        v-model:target="target"
        v-model:group="group"
        live
        profiles
      />
      <UiButton class="link" :disabled="!!state.busy" @click="refresh">
        <RefreshCw />刷新目标
      </UiButton>
      <template v-if="preview">
        <div class="softbox">
          <h3>
            {{ preview.source.adapter }} {{ preview.source.account }} ·
            {{ preview.source.persona }}
          </h3>
          <p>
            {{ preview.source.timezone }} ·
            {{ when(preview.source.exported_at) }} 导出
          </p>
          <div class="fact" v-for="(v, k) in preview.source.counts" :key="k">
            {{ parts[k] || "其他资料" }}<b>{{ v }}</b>
          </div>
          <p>
            需重新选择模型 ·
            {{
              preview.source.model_slots
                .map((k: string) => modules[k] || "其他用途")
                .join("、") || "无"
            }}
          </p>
        </div>
        <div v-if="preview.existing || preview.occupied" class="callout bad">
          {{
            preview.existing
              ? "这个角色已在本机，无法重复导入。"
              : "该范围已有关联角色，请改选尚未使用的人设或独立群聊。"
          }}
        </div>
        <p v-else-if="preview.placeholder" class="callout warn">
          将归档自动创建的空角色，使用迁移包中的角色资料。启用前请核对平台选择和主动消息设置，确认后将沿用目标平台和会话的策略。
        </p>
        <p v-else class="callout">目标可用。导入前请确认原角色已暂停。</p>
      </template>
    </template>
    <template #footer
      ><UiButton class="secondary" :disabled="!!state.busy" @click="dialog = ''"
        >返回</UiButton
      ><UiButton
        :class="
          ['portable', 'restore'].includes(dialog) ? 'destructive' : 'primary'
        "
        :disabled="!!state.busy || blocked"
        @click="apply"
      >
        {{ dialog === "import" ? stage : names[dialog] }}
      </UiButton></template
    >
  </Sheet>
</template>
<style scoped>
.transfers {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 234px), 1fr));
  gap: 12px;
  min-width: 0;
}
.transfers .settings-link {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 9px;
  border-radius: 16px;
  padding: 14px 12px;
  min-width: 0;
  border: 1px solid var(--line);
  text-align: left;
}
.transfers .settings-link:first-child {
  grid-column: 1/-1;
  background: linear-gradient(110deg, var(--tint), var(--subtle));
}
.transfers .settings-link:hover {
  border-color: var(--berry);
}
.transfers .settings-link p {
  font-size: 13px;
  color: var(--muted);
  overflow-wrap: anywhere;
  white-space: normal;
  line-height: 1.5;
  margin-top: 3px;
}
.transfers .settings-link strong {
  font-size: 15px;
}
.transfers .settings-link:first-child .mini-icon {
  background: var(--surface);
}
.no-backups {
  padding: 15px 17px;
  font-size: 14px;
  color: var(--muted);
  line-height: 1.7;
  border-radius: 16px;
  background: var(--subtle);
}
.diagnostics .flags {
  gap: 6px;
}
.diagnostics .intake {
  border-radius: 15px;
  background: var(--subtle);
  padding: 16px;
}
.counts,
.health,
.diagnostics dd,
.audit-events {
  margin: 0;
  padding: 0;
}
.counts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}
.counts dt,
.audit-events time,
.intake time {
  font-size: 13px;
  color: var(--muted);
}
.counts dd {
  font-size: clamp(19px, 2vw, 25px);
  line-height: 1.6;
  font-weight: 640;
  overflow-wrap: anywhere;
}
.health dd {
  font-weight: 580;
}
.counts dd,
.health dd,
.intake time,
.audit-events time {
  font-variant-numeric: tabular-nums;
}
.diagnostic-tools {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(144px, 100%), 1fr));
  gap: 8px;
}
.diagnostic-tools button {
  padding-inline: 8px;
}
.audit-events {
  list-style: none;
}
.audit-events li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 13px 0;
  border-bottom: 1px solid var(--line);
}
.audit-events li:first-child {
  padding-top: 0;
}
.audit-events li:last-child {
  border: none;
  padding-bottom: 0;
}
.audit-events li > div {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.audit-events b {
  font-size: 14px;
  font-weight: 570;
}
.audit-events time {
  flex: none;
}
</style>
