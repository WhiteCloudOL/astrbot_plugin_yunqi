# 云栖开发与运维说明

[使用指南](../../README.md) · [升级与恢复](upgrade.md) · [消息分段](messages.md) · [语音](speech.md)

云栖的程序入口是 `main.py`，管理页面通过 AstrBot 插件页的 Bridge 请求本插件。安装包内的 `views/dashboard/` 可直接加载。独立源码包还包含前端工程、构建脚本与测试。

## 页面与源码对应

| 功能 | 页面与组件 | 主要实现 |
| --- | --- | --- |
| 今天、生活、角色 | Today、Character、Life、Persona、Binding | `runtime.py`、`host/identity.py`、`services/bindings.py`、`services/life.py`、`services/planner.py` |
| 人设生成角色档案、世界书 | Persona、Library、PersonaImport | `web/persona_import.py`、`domain/outputs.py`、`services/book.py` |
| 主动消息、群聊 | Outreach、DecisionTrace、ActivityTimeline | `services/initiative.py`、`services/air.py`、`domain/decisions.py`、`jobs/dispatch.py` |
| 用户与群聊、主要用户 | People、Closeness、Primary | `services/people.py`、`services/primary.py`、`services/relay.py` |
| 表达与黑话 | Learning、LearningPreferences | `services/learning.py`、`services/lexicon.py` |
| 消息、语音 | OutputPage、VoiceSettings | `services/delivery.py`、`services/output_settings.py`、`domain/bubbles.py`、`jobs/sender.py` |
| 创作空间 | Works、SpaceFeed、CreativeSettings、DrawingStudio | `services/media.py`、`services/space.py`、`adapters/qzone.py`、`jobs/space_comments.py`、`jobs/background.py` |
| 模型、用量、提示词 | Models、Providers、Limits、Usage、Prompts、ModelRetry | `adapters/providers.py`、`services/retries.py`、`services/usage.py`、`services/prompts.py` |
| 备份、迁移、诊断 | Settings、Data、Memory | `web/control.py`、`web/operations.py`、`storage/` |

`SearchSelect` 在短列表直接列出选项，长列表提供搜索。`Sheet` 和 `DialogRow` 承载需要独立编辑的内容。`HelpTip` 支持悬停、点击和键盘焦点。`InheritedField`、`ResetButton`、`DraftActions` 统一显示继承、重置与未保存状态。新增设置时先复用 `frontend/src/components/` 下已有组件。

## 旧配置如何迁入

本机 4.30.5 的 `star_manager.py` 会在实例化前按存在的原生 schema 读取并校验配置。参考 [AstrBot 插件配置](https://docs.astrbot.app/dev/star/guides/plugin-config.html)和[独立插件页面](https://docs.astrbot.app/dev/star/guides/plugin-views/plugin-page.html)。本版不提供 `_conf_schema.json`，保留旧文件供一次迁入。先整目录替换程序，详见[升级操作](upgrade.md)。

| 1.0 来源 | 1.1 去向与语义 |
| --- | --- |
| 原生 `enabled` | 安装设置的运行开关。关闭后管理页面仍能打开。 |
| 原生 `timezone` | 安装设置的默认时区。已配置的角色和对象时区仍按原层级使用。 |
| 原生 `outbound_guard` | 安装设置的禁止外发。角色原本的 `world_settings.delivery` 单独保留，不能解除总限制。 |
| 原生 `background_guard` | 安装设置的暂停额外模型调用，覆盖规划、主动文案和自动语音等额外请求。 |
| 角色配置中的模型及模块覆盖 | 原地保留服务商引用。安装级 `models` 作为继承来源，未指定时跟随可确认的会话。宿主仍持有凭据。 |
| 对象、授权、关系与限额 | 原表按序迁移。拒绝与同意分开，保留空数组、继承、0 和 NULL 的差异。无法确认的授权不扩大。 |
| 绘图 | 原服务配置与受保护的密钥文件留在插件数据目录。页面仅返回是否已配置。 |
| 新的分段和朗读规则 | 采用 `delivery_settings` 的稀疏覆盖。全局、平台实例及登录、角色、群、成员或私聊逐层解析。消息仅使用每层通用值。语音先读取通用值，再读取场景覆盖，初始关闭。 |

`services/preferences.py` 在工作线程读取旧文件、核验摘要、单独备份。安装映射版本 1 在同一事务写入 `install_preferences` 和 `config_import`。后续只读已验证的新快照，按修订写入，旧文件不会再次覆盖。安装设置与业务配置独立于 DB 迁移级别。新安装先设置模型，识别到已有有效世界或已有模型选择则跳过首次引导。更换角色浏览范围不会影响实际选路。

## 事件路径与授权

- 运行时从宿主人设目录创建角色。消息进入后，以当前平台实例、实际登录账号和会话生效的人设定位角色，覆盖规则优先于默认配置。已有会话按最后活动时间排序，每次通过 AstrBot 接口读取最多 48 条元数据，后续刷新继续下一页。相同来源在一页内只查询一次当前会话 ID，登录身份或宿主数据源变化后从第一页重新开始。跳过 WebChat。身份不完整时不创建可投递路由。QQ 资料请求按登录账号和群组隔离，缓存成功与失败结果，同一目标的并发请求共用一次查询。
- 私聊与群成员分别保存关系，群内发言只使用当前成员的关系。默认按熟悉度、信任与共同经历的 45%、35%、20% 计算亲密度。自动更新需要足够证据，手动调整可设置上下限与锁。称呼锁与关系锁彼此独立。主要用户名单按会话的宿主管理员身份、手动添加和排除项解析。
- 主动联系先判断资格，再挑选对象和时机。每个角色定期扫描近期及未来的可分享活动，提前为有实际进展价值的候选安排联系窗口。一次进展最多产生一份主动提议，已有明确关系的用户也可围绕已知兴趣开启新话题。普通私聊使用本人订阅，已启用主动联系的主要用户可直接进入评估。初识阶段优先明确约定和已参与的进展。群内仅使用已公开且仍有效的经历或该群明确关注的话题。未获群话题复核权限时不向判断模型提交群聊片段。
- 主动接话独立授权。角色允许外发后，规则模式的观察权限默认跟随主动接话，读空气模式的观察、接话和模型语境权限默认随参与方式生效，明确的会话限制保持优先。实时观察索引通过相同的生效权限计算，历史会话元数据可在新消息到达时进入观察流程。读空气短时合并连续消息，最多保留 12 条，对当前窗口判断一次。识别定向回复、多人快速发言、争执、收尾与待续状态。新发言到达时保留短窗口内未回应的发言，等待同群在途判断完成并丢弃过期结果。群友回应角色提问时，可在短暂冷却后重新判断，超过时效或策略变更即失效。群聊主动消息在权限允许时合并同群观察记录和已提交的角色消息，按时间与输入预算裁剪。模型输出须通过枚举、引用、时效与发言权限检查。群聊判断不把消息内容写入决定记录。任务过期时即使还有剩余重试次数也会退出。
- `jobs/leases.py` 对候选领取、最后检查、预留与结果分开处理。模型与语音请求在事务外执行。身份变化、权限撤回、过期和用户新发言会使旧任务失效。已提交但结果未知时保留防重记录。语音单独提交，文本回退不会重放已发送的片段。普通聊天前缀尽量稳定，当前时间、日程、关系与话题只进入当轮上下文。已交给其他组件实时发出的片段无法事后替换。
- 转述仅接受当前会话中明确指定的正文。发送者、来源、目标与一次确认绑定，120 秒过期。同一角色、同一登录身份、双方权限、群管理授权、时段和频率在实际发送前再检查，任何人都不能借主要用户权限读取别的会话。
- 表达与黑话按会话采样。未经审核的条目不会用于回答。审核和停用同步变更词库版本。缓存按角色和会话隔离，按版本失效，最多保留 128 个会话或 8192 个条目。关闭学习、撤权、迁移与旧配置恢复时清理相关暂存。
- 世界书从人设生成时使用角色配置中的生成偏好，选取可核实的外部背景。确认后新增条目默认启用，重复项保持原状态。列表上的启停操作只更新当前条目的启用状态和版本，并使旧的派发权限快照失效。

## 版本、事务与扩展

1. 数据目录由 AstrBot 提供。SQLite 读写分离，写入通过串行工作线程。迁移文件位于 `yunqi/storage/migrations/`。016 整理人设归属与会话端点，017 记录动态发布账号和多图，018 记录语音请求，019 保存学习证据和版本，020 加入主要用户与转述，021 记录生成的日程及规划任务日期，022 加入主要用户主动联系配置，023 记录角色生活事实同步状态与版本。034 将每个角色、群聊及任务的提示词收敛至最新一条，空文本表示继承。保存使用并发写入校验，批量恢复按角色或指定群聊清空并使缓存失效。035 保存空间定时任务、读取状态和评论去重摘要。追加迁移时保留旧迁移文件和迁移记录。
2. 后台任务先解析模型引用、用途与额度，再预留用量。每个模型的尝试数包含首次请求。计费请求按次结算。明确不可重试的错误优先切换到已设置的备选，禁止把发送或发布当作推理重试。新任务需在模型用途、输入示例、输出校验、配额、诊断和界面中保持同一标识。
3. 扩展独立页面时，同步修改 `yunqi/web/forms.py`、对应的操作处理和前端调用。受保护写入须确认人设、会话范围与修订号。接入外部服务时，在管理页只显示配置状态与可恢复的错误，禁止返回密钥、原始上游响应和私人对话。
4. 可选的旧关系资料读取仅访问本机数据文件。按登录账号、原私聊与人设限定来源，仅补空缺字段，导入前生成备份。整个过程不加载旧插件，不迁入消息、权限、定时任务或评分。

## 开发、构建和检查

在插件源码目录使用已装好宿主与运行依赖的 Python 环境。构建脚本另需 PyYAML，测试需 pytest。前端使用支持 Vite 8 的 Node 和 `package.json` 锁定的 pnpm。

```powershell
Set-Location frontend
pnpm install --frozen-lockfile
pnpm format
pnpm build
Set-Location ..
python -m ruff format --check .
python -m ruff check .
python -m pytest -q tests
python scripts/package.py
```

构建将覆盖插件自有的 `views/dashboard`。开发服务器只用于构建调试，正式 Bridge 交互需要宿主插件页。打包器写入源码目录同级的 `dist/`，输出安装 ZIP、源码 ZIP、本地模拟 Git 归档和 SHA-256 清单。打包前检查每个静态分块、资源路径及迁移，归档后逐项验 CRC 和源字节。每个包都要求严格小于 16,000,000 字节。市场归档采用隔离索引与 `.gitattributes` 模拟，参阅[插件发布说明](https://docs.astrbot.app/dev/star/plugin-publish.html)。发布前对独立临时目录做一次安装与卸载，使用本地接收器确认同一任务不会重复提交。请勿用真实收件人或计费请求作为默认测试。
