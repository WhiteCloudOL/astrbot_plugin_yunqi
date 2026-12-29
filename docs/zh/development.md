# 云栖开发与运维

[控制台](webui.md) · [Bridge 接口](#平台与向导接口) · [事件](#事件路径与授权) · [构建](#构建与检查) · [升级](upgrade.md)

插件入口为 `main.py`。安装包自带 `views/dashboard/`。源码包另含前端工程、构建脚本和测试。

## 页面与源码对应

导航、页名和通用控件分别见 `frontend/src/` 下的 `App.vue`、`state.ts` 和 `ui/index.ts`。后端路径相对 `yunqi/`。

| 功能 | 前端入口 | 后端入口 |
| --- | --- | --- |
| 配置向导与平台 | SetupGuide、PlatformManager | `web/control.py`、`web/operations.py`、`services/platforms.py` |
| 生活与角色 | Today、Character | `services/planner.py`、`services/bindings.py` |
| 人设与世界书 | PersonaImport、Library | `web/persona_import.py`、`services/book.py` |
| 主动消息与群聊 | Outreach、People | `services/initiative.py`、`services/air.py`、`services/people.py` |
| 表达与黑话 | Learning | `services/learning.py`、`services/lexicon.py` |
| 消息与语音 | OutputPage | `services/output_settings.py`、`jobs/sender.py` |
| 创作空间 | Works、CreativeSettings | `services/media.py`、`services/space.py` |
| 模型与用量 | Models、Prompts | `adapters/providers.py`、`services/usage.py`、`services/prompts.py` |
| 备份与诊断 | Data | `web/control.py`、`storage/` |

## 平台与向导接口

通过 AstrBot 插件页 Bridge 发送 `POST /astrbot_plugin_yunqi/<operation>`。请求体为 `{world, epoch, params}`，全局操作可省略外层角色和绑定版本。

注册见 `web/dashboard.py`，表单见 `web/forms.py`。下文返回值已由前端 `api()` 解包。

### 设置范围

`platform_policy` 返回同一快照中的 `config`、直接上级 `parent`、稀疏差异 `overrides` 和 `revision`。读写对象用下面三种参数之一表示。

| 范围 | `params` | 用途 |
| --- | --- | --- |
| 全局 | `{}` | 安装默认值 |
| 平台 | `{"endpoint":"QQ 01"}` | 指定机器人实例，不依赖是否已产生会话 |
| 会话 | `{"contact":"…"}` | 由服务端核对当前档案和实际平台、登录账号、会话，不接受浏览器拼接的路由 |

`platform_policy_save` 使用同一范围和修订号，提交已修改的 `config` 或 `primary_settings`。上级变化会使旧草稿失效。值相同但需要解除显式覆盖时，传 `inherit`，例如 `["rules.use_timing","features.learning"]`。空间发布起止时间成对保存。角色档案用 `world_save` 并设置 `profile_only=true`。

### 按角色选择实例

`platforms` 传空参数，返回 `platforms` 和 `roles`。实例来自宿主配置、运行实例及尚未移除的旧选择，无需会话。

| 字段 | 含义 |
| --- | --- |
| `platforms[].id`、`platform` | 适配器实例 ID 及平台类型。按实例 ID 区分同平台机器人 |
| `account`、`online`、`configured` | 脱敏账号、在线状态、是否仍在配置中 |
| `roles[].world`、`epoch`、`revision` | 角色、绑定版本、该角色的平台选择修订号 |
| `adapter` | 空串可多选，非空只能选择绑定实例。服务端按库内绑定校验。启动快照对应 `worlds[].bound_adapter` |
| `enabled` | 该角色启用的全部实例 ID。空数组关闭全部，省略整个角色则维持原状 |

`platforms_save` 只传改过的角色，返回新快照。下例给甲启用两个实例，给乙全部关闭。请使用最新读取的标识和版本。

```json
{
  "params": {
    "roles": [
      { "world": "role-a", "epoch": 1, "revision": 0, "enabled": ["QQ 01", "QQ 02"] },
      { "world": "role-b", "epoch": 3, "revision": 4, "enabled": [] }
    ]
  }
}
```

角色和每行实例 ID 不可重复。已移除的实例只能取消。

`services/platforms.py` 用 `snapshot` 读取，`save` 在调用方事务内写入。提交后统一调用一次 `applied` 刷新路由与缓存。

### 生成与停止

| 操作 | `params` | 结果 |
| --- | --- | --- |
| `persona_generate` | `kind` 为 `profile` 或 `books`。可选 `preference`、`provider`、`request_id` | 调用模型，返回可编辑草稿，不写入档案或世界书 |
| `persona_cancel` | `{"id":"draft-01"}`，值取本次 `request_id` | 返回 `cancelled`。已结束、已请求停止或未匹配时为 `false` |

两个请求须使用相同的 `world`、`epoch`。如需取消，生成时传唯一的非空 `request_id`（最多 120 字符）。

以整理角色档案为例。向 `persona_generate` 提交下面的请求，角色和绑定版本使用实测值。

```json
{
  "world": "role-a",
  "epoch": 1,
  "params": { "kind": "profile", "request_id": "draft-01" }
}
```

生成期间需要中止时，向 `persona_cancel` 发送对应的编号。

```json
{
  "world": "role-a",
  "epoch": 1,
  "params": { "id": "draft-01" }
}
```

前端显示已用秒数。点 **停止生成** 只取消匹配请求。原生成请求被取消后返回 `{"cancelled":true}`，不保存本次结果。已提交的服务请求仍可能计费。

`provider` 留空沿用任务模型与备选，指定后只重试该模型。独立导入用 `persona_book_import`，传 `confirm: true` 和 1–12 个 `items`。按规范化标题或正文去重。

切换管理页角色后，取消时仍传原任务的角色和绑定版本。若发生迁移，发起新请求前请重新获取当前 `epoch`。

### 向导一次保存

`setup` 返回安装设置、全局修订号、预设、模型选择和记忆状态。通过 `world`、`platform_policy`、`quotas`、`output`、`platforms` 补齐详情。最后用 `setup_finish` 提交 `FinishSetup`。

| 字段 | 约定 |
| --- | --- |
| `revision`、`global_revision` | 必填。分别核对安装设置和全局设置 |
| `models`、`model_policy`、`auto_plan`、`yunjian_enabled` | 必填。模型映射、尝试策略、自动规划和云笺开关 |
| `memory_scope`、`role_life_memory` | 可选。`conversation` 或 `persona`，以及角色生活事实同步 |
| `platforms` | 与 `platforms_save` 的角色行相同。只传改动过的角色 |
| `profiles` | 每行传 `world`、`epoch`、`revision`、`fields`。只送已改动的档案字段，可附 `books` |
| `role_defaults` | 全局互动预设沿用原字段名 |
| `primary_settings`、`interactions` | 全局主要用户偏好、聊天参考和世界书规则 |
| `budgets` | 按全局、平台或会话提交每日总额 |
| `output` | 仅全局通用消息及语音。`level=global`、`channel=all`，不指定 `contact` 或 `endpoint` |

版本冲突会回滚整批更改。请重读后核对再提交。生成或试听请求无法回滚。提交后用 `applied(..., global_update=True)` 刷新全局设置。

## 事件路径与授权

`runtime.py` 核对实例、登录账号、人设和角色绑定。排除 WebChat，身份不全时不建投递路由。实例关闭时停止该路由的互动与投递，保留管理功能和[必要的迁移确认](upgrade.md#跨账号映射)。

| 钩子 | 处理 |
| --- | --- |
| `on_waiting_llm_request` | 按设置等待并合并连续私聊短句，每句保留撤回依据 |
| `on_llm_request` | 按身份和话题补充当轮资料，跳过有插件来源标记的独立请求。群聊只引用公开活动 |
| `on_llm_response`、`on_decorating_result` | 清理控制标记，处理附件、分段和语音 |
| `on_agent_done` | 标记最终答复，排除工具调用前的过渡语 |
| `after_message_sent` | 核对发送证据。提问、暂缓和未确认完整发送都不算约定兑现 |

### 实现约束

| 模块 | 检查点 |
| --- | --- |
| 路由 | 每批读 48 条会话元数据，登录或数据源变化时从头读取。QQ 资料按登录和群隔离，同目标查询合并 |
| 关系 | 私聊和群成员独立。熟悉度、信任、共同经历默认权重 45%、35%、20%。称呼与关系分别锁定 |
| 主动联系 | 先核对资格。每次进展最多一份提议。群内只用公开经历或本群关注的话题。无复核许可不传片段 |
| 群聊接话 | 短时合并最多 12 条，同群串行判断。丢弃过期结果，避免重复主回复。决定记录不存群消息正文 |
| 投递 | `jobs/leases.py` 分开领取、复核、预留和结算。模型与语音在事务外调用。失效任务停止，已提交且结果不明时保留防重记录 |
| 转述 | 来源、发送者、目标和指定正文绑定 120 秒。发送前复核同角色、同登录、双方许可、时段和频率 |
| 学习 | 按角色和会话隔离，审核后使用。缓存按词库版本失效，最多 128 个会话或 8192 条。撤回后清理可追溯自动候选，保留人工决定 |

## 旧配置如何迁入

换包时不带回旧 `_conf_schema.json`。`services/preferences.py` 校验并备份旧配置。

映射版本 1 在同一事务写入 `install_preferences` 和 `config_import`，此后按修订号保存，旧文件不会再次覆盖。

| 旧配置 | 新位置和含义 |
| --- | --- |
| `enabled`、`timezone` | 安装级运行开关与默认时区。关闭仍可管理，已有时区覆盖保留 |
| `outbound_guard` | 禁止所有外发，角色 `world_settings.delivery` 无法解除总限制 |
| `background_guard` | 暂停规划、主动文案、自动语音等额外模型调用 |
| 模型与绘图 | `model_choice` 和 `template_revision` 按范围保存模型引用与任务提示词。凭据由宿主管理，绘图密钥留在插件数据目录 |
| 对象、关系、限额与许可 | 区分继承、空列表、`0` 和 `NULL`。同意与拒绝分开保存 |
| `delivery_settings` | 全局、平台、会话逐层覆盖。消息取各层通用值，语音再按场景覆盖，初始关闭 |

可选旧关系导入只读本机文件。按登录、私聊和人设匹配，先备份再补空字段。排除旧消息、任务、权限和评分。

### 数据与扩展

SQLite 读写分离，写入由单工作线程串行处理。`storage/migrations/` 只追加迁移，保留旧文件和记录。

| 迁移 | 关键行为 |
| --- | --- |
| 034 | 每个角色、群聊及任务只留最后一版提示词，空文本表示继承 |
| 035 | 保存空间定时任务、读取状态和评论去重摘要 |
| 036 | `platform_scope` 保留修订号，`platform_enabled` 按角色和实例记录启用项。仅首次迁移按有效路由与真实收发延续。仅有 `seen_at` 不算。全部关闭仍保留修订号 |
| 037 | `policy_layer` 存全局、平台和会话差异。按已启用、最后使用时间确定迁移顺序。未确认的配置暂存到首次绑定，暂停中的转移档案单独复核 |

- **模型**　同步示例、输出校验、配额、诊断和前端。先预留再按次结算。尝试数包含首次，永久错误切换备选。推理重试不可重放发送或发布。
- **页面**　同步表单、处理逻辑、调用及中英文导航。写入时核对人设、范围和版本。页面不返回密钥、原始服务响应和私人对话。

## 构建与检查

使用已安装宿主依赖、PyYAML 和 pytest 的 Python 环境。前端使用支持 Vite 8 的 Node 和 `package.json` 指定的 pnpm。

```powershell
Set-Location frontend
pnpm install --frozen-lockfile
pnpm format
pnpm build
pnpm exec playwright install chromium
pnpm test
Set-Location ..
python -m ruff format --check .
python -m ruff check .
python -m pytest -q tests
python scripts/package.py
```

- `pnpm build` 覆盖插件的 `views/dashboard/`。浏览器测试读取该构建目录，用模拟数据检查草稿和保存失败场景。已安装对应版本 Chromium 时可跳过安装步骤。Bridge 联调需要宿主插件页。
- 打包器向插件同级的 `dist/` 输出安装包、源码包、本地模拟 Git 归档和 SHA-256 清单。每个包严格小于 **16,000,000 字节**。
- 打包前检查分块、资源和迁移，归档后校验 CRC 和源字节。市场归档使用隔离索引及 `.gitattributes` 模拟。
- 发布前在临时目录验证安装与卸载，用本地接收器检查防重。默认测试避免真实收件人和计费请求。

[AstrBot 插件配置](https://docs.astrbot.app/dev/star/guides/plugin-config.html) · [独立插件页面](https://docs.astrbot.app/dev/star/guides/plugin-views/plugin-page.html) · [发布说明](https://docs.astrbot.app/dev/star/plugin-publish.html)
