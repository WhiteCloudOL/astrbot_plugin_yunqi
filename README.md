<div align="center">
  <img src="README.webp" alt="云栖 · Yunqi — 让角色有自己的日常，也懂得何时来找你">
  <h1>云栖 · Yunqi</h1>
  <p>让 AstrBot 里的角色有自己的日常，也懂得何时来找你</p>
  <h3 align="center">🐧 QQ 交流群　<code>637174573</code></h3>
  <p>
    <a href="https://github.com/WhiteCloudOL/astrbot_plugin_yunqi/releases/latest">
      <img src="https://img.shields.io/github/v/release/WhiteCloudOL/astrbot_plugin_yunqi?label=Release&color=7c9885&style=flat-square" alt="Release">
    </a>
    <img src="https://img.shields.io/badge/AstrBot-4.30.5%2B-5c7c89?style=flat-square" alt="AstrBot 4.30.5+">
    <img src="https://img.shields.io/badge/Python-3.12%2B-4a6fa5?style=flat-square" alt="Python 3.12+">
    <a href="LICENSE">
      <img src="https://img.shields.io/badge/License-AGPL%203.0-8d7b68?style=flat-square" alt="License AGPL 3.0">
    </a>
  </p>
  <p>
    <a href="https://github.com/WhiteCloudOL/astrbot_plugin_yunqi/releases/latest">下载安装包</a> ·
    <a href="docs/zh/webui.md">控制台指南</a> ·
    <a href="docs/zh/upgrade.md">升级与恢复</a> ·
    <a href="docs/en/guide.md">English</a>
  </p>
</div>

> **你**　上次那只小碗，最后选了什么釉？\
> **小栖**　试了你说的海盐蓝，碗沿还烧出了星斑。\
> **你**　那只歪了的呢？\
> **小栖**　留给我自己，正好缺个放画笔的。

云栖让 AstrBot 里的角色拥有自己的作息、爱好和正在进行的事。你们聊过的那只小碗，可以从周一的速写、周三的试釉，一直聊到周末开窑。

- **有自己的日常**　从现有人设出发安排作息与日程，持续推进手头的小项目。
- **约好的事有下文**　到了约定时间主动回来分享；刚聊过天、你正在忙或话题已告一段落时，也懂得保持安静。
- **每段关系各有分寸**　可为好友单独设置称呼与联系偏好，也能为不同群聊定制接话方式、常用表达和群内黑话。

### 设计初衷

<img align="right" src="docs/zh/assets/xiaoqi-notes.webp" width="96" alt="小栖戴着圆眼镜写手账">

最初做云栖，是想替代自己一直在用的陪伴插件——它功能很丰富，但配置项有些繁杂，常用的选项不太好找。所以我决定重新做一个更聚焦 **角色日常生活** 的插件，让作息、爱好和互动习惯都能直观地调整。

我也希望云栖能和 [云笺记忆](https://github.com/WhiteCloudOL/astrbot_plugin_yunjian_memory) 默契配合，让 **主动聊天** 更自然。比如小碗刚出窑，小栖就想起你们之前聊过的釉色，忍不住来报喜——「你推荐的海盐蓝真好看，碗沿上还烧出了星斑！」

![今天的工作台，展示小栖的日程、消息安排和待审表达](docs/zh/assets/today.webp)

[安装](#安装与上手) · [预设](#怎么选互动预设) · [主动联系](#安排一次主动联系) · [群聊](#让角色自然参与群聊) · [联动插件](#联动插件) · [命令](#常用命令) · [排障](#常见问题) · [参考与致谢](#参考与致谢) · [许可协议](#许可协议)

## 安装与上手

运行环境要求 **AstrBot 4.30.5+** 与 **Python 3.12+**。插件内置控制台，支持 QQ、Telegram、Discord 等[常用平台](metadata.yaml)（暂不支持 WebChat）。

在 AstrBot 的 **插件 → 本地安装** 上传 [ZIP 安装包](https://github.com/WhiteCloudOL/astrbot_plugin_yunqi/releases/latest)，安装完成后打开 **扩展功能 → 云栖**。如果会话配置中启用了插件白名单，记得一并勾选云栖。

### 跟着小栖完成第一次配置

假设你已在 AstrBot 创建了人设「小栖」，准备用 QQ 机器人和她聊天：

1. **角色与平台**　选择小栖，并勾选要启用的机器人。同一平台有多个机器人时，可按实例 ID 区分。
2. **模型与档案**　点击 **从人设生成** 并选择一个已配置的文字模型，核对生日、作息与兴趣后加入草稿（也可以直接手填）。
3. **互动与生活**　先选一档合适的互动预设。如果想先体验基础对话，推荐从 **轻量** 开始。
4. **按需选配**　可在这里调整勿扰时间、消息分段、语音、时区和每日用量；暂时用不到也可以直接点 **跳过选配**。
5. **确认设置**　核对无误后点击 **保存并完成**。回到对应的机器人发一句话，就能在 **用户与群聊** 中看到这个会话了。

为避免打扰已有对话，新添加的角色和平台默认处于关闭状态。同一人设在多平台间共用日程和作品，联系人资料与群聊习惯则彼此独立。之后随时可以在 **设置 → 启用平台** 中调整，或点击旁边的 **配置向导** 重新配置。

<details>
<summary>查看平台选择界面与升级说明</summary>

![为不同角色选择启用平台](docs/zh/assets/first-run.webp)

升级版本时，云栖会自动保留原有的有效连接。关闭某个平台实例不会丢失历史资料，重新开启后也不会补发过期安排。

[平台选择规则](docs/zh/webui.md#选择启用平台) · [更换人设、账号或机器](docs/zh/upgrade.md)

</details>

## 怎么选互动预设

| 预设 | 互动风格 | 适合场景 |
| --- | --- | --- |
| 轻量 | 每天规划日程，优先回应明确呼唤 | 刚上手，希望少些主动打扰 |
| 自然 | 适时私聊或在群里发起话题，按规则接话 | 希望角色偶尔来分享近况 |
| 活跃 | 结合上下文判断接话时机，更积极地参与日常与创作 | 模型已配好，喜欢更高频的互动 |
| 自定义 | 自由组合各项开关 | 例如只主动私聊，不在群里开新话题 |

### 灵活控制生效范围

打开 **设置**，在顶部搜索「打字速度」「勿扰」或「群聊接话」，点击结果即可直达对应选项。

如果想快速定位某位好友或某个群，直接按 `Ctrl+K` 搜索，比如「阿澈 勿扰」「周末手作社 群定位」或「阿澈 备注」。

| 范围 | 示例 |
| --- | --- |
| **全局** | 所有平台默认 22:30 进入勿扰 |
| **平台** | QQ 01 提前到 21:30，QQ 02 保持全局时间 |
| **会话** | 仅让「周末手作社」观察群聊，其他群不受影响 |

点击选项旁的恢复按钮并保存，即可重新继承上级设置。更换角色时会切换对应的档案、日程和作品，而会话本身的偏好设置保持不变。

<details>
<summary>查看设置首页与深色模式下的勿扰时段</summary>

![设置首页里的平台、设置范围和互动预设](docs/zh/assets/settings.webp)
![黑巧莓果主题下的勿扰与可联系时段](docs/zh/assets/quiet-dark.webp)

</details>

**初次体验建议从一个私聊开始。** 前往 **主动消息 → 主动互动设置**，确认对应平台的私聊开关、每日上限和勿扰时段。

- **发送时机与表达**：按需微调触发时机、语音、语气与表情。
- 如果想减少对某位好友的打扰，可以在对方的 **联系策略** 中调低每日上限。

## 安排一次主动联系

小栖答应今晚给阿澈看试烧的结果，你可以把这件事放进联系队列：

1. 在 **用户与群聊** 中选中阿澈，点击 **新建安排**。
2. 类型选择 **约定兑现**，填写主题「告诉阿澈这次试烧的结果」，将联系时段设为今晚 19:40 – 20:30。
3. 确认保存。如需修改时间，点击档案上方的待发提示；要统一查看所有安排，可前往 **主动消息 → 待发队列与历史**。

如果到点没有发出，点开这条安排查看 **处理轨迹**，通常是因为处在勿扰时段、超出频率上限或已过有效期；想了解为什么没有生成新安排，可以查看 **决定记录**。

<details>
<summary>查看调度队列、好友关系与主要用户设置</summary>

![不同会话的消息安排与处理轨迹](docs/zh/assets/outreach.webp)
![好友关系与称呼](docs/zh/assets/closeness.webp)
![主要用户设置](docs/zh/assets/primary.webp)

</details>

## 让角色自然参与群聊

如果希望小栖能接住手作群里的邀请，又不至于主动另开新话题，可以这样配置：

- 打开 **用户与群聊 → 周末手作社 → 接话与读空气**，选择 **规则接话**，关闭 **群聊主动消息**。
- 如果群里经常多人同时聊天，可以尝试 **模型读空气 → 克制**。角色会结合点名、引用和上下文，分清哪些话是在问自己、哪些是在闲聊。
- 在 **群聊资料** 中补充群氛围和常见活动，帮助角色更快融入。群成员的关系各自独立记录。

**表达与黑话** 会按会话学习，新学到的词条默认进入待审列表。在 **今天** 页面点击待审数量即可处理；遇到只需要听懂、不适合角色模仿的词，选 **仅理解** 就好。

<details>
<summary>查看群聊资料与表达审核</summary>

![群聊资料和群成员](docs/zh/assets/discovery.webp)
![表达与黑话审核](docs/zh/assets/learning.webp)

</details>

## 把角色调成你喜欢的样子

随时按 `Ctrl+K` 搜索「阿澈 亲密度」「手作社 读空气」或「打字速度」，快速跳转至对应设置。

| 想做的事 | 设置入口 |
| --- | --- |
| 安排固定作息，跟进跨天小项目 | **角色 → 日程与兴趣**，参见[日常习惯与建议](docs/zh/life.md) |
| 完善身份、背景与世界观 | **角色 → 角色档案**，也支持[从人设生成世界书](docs/zh/world-book.md) |
| 锁定称呼、调整关系或请角色帮忙转告 | **用户与群聊 → 关系与资料**，参见[主要用户与转述](docs/zh/life.md#转告一件事) |
| 调整消息分段、打字速度与停顿节奏 | **设置 → 消息**，可实时查看[气泡预览](docs/zh/messages.md) |
| 选择语音服务、试听并调节语音概率 | [语音设置](docs/zh/speech.md)，支持按会话单独配置 |
| 绘制作品、配图发动态 | **创作空间**，使用前请先[连接 QQ 空间](docs/zh/space.md) |
| 浏览好友动态、点赞或留言 | **创作空间 → 空间动态**，自动互动可在[空间发布](docs/zh/space.md)中开启 |
| 分配任务模型、微调提示词、查看用量 | **模型与用量**，参见[提示词与试跑方法](docs/zh/webui.md#模型限额与提示词) |

<details>
<summary>查看消息分段、语音设置与手机深色界面</summary>

![实时气泡预览](docs/zh/assets/messages.webp)
![语音设置和试听](docs/zh/assets/speech.webp)
<img src="docs/zh/assets/mobile-dark.webp" alt="手机上的黑巧莓果主题" width="320">

</details>

## 联动插件

云栖本身即可独立运作。如果你还想增强记忆或语音体验，可以在同一个 AstrBot 中按需搭配以下插件：

| 插件 | 联动效果 | 配置指南 |
| --- | --- | --- |
| [云笺记忆](https://github.com/WhiteCloudOL/astrbot_plugin_yunjian_memory) | 找回过往经历、跟进约定，并同步角色完成的日常活动 | [记忆范围与同步](docs/zh/webui.md#云笺记忆联动) |
| [BreezeTTS](https://github.com/WhiteCloudOL/astrbot_plugin_breezetts) | 使用自定义音色与语调合成语音，按场景控制开口频率 | [语音合成与试听](docs/zh/speech.md) |

### 搭配云笺记忆

1. 在同一个 AstrBot 中启用两个插件，打开云栖 **设置 → 云笺记忆** 即可查看连接状态（默认自动联动）。
2. 如需角色回忆自己做过的事，开启 **同步角色生活事实**，已完成的活动、作品和关联日记都会同步过去。
3. 回到聊天窗口，试试 `/云栖 查找 试烧`，或用 `/云栖 待办` 查看约定。

日记原文、私聊建议和短期心情会安全地留在云栖本地；在群聊中，角色只会引用适合公开提及的内容。

### 搭配 BreezeTTS 试听语音

1. 先在 BreezeTTS 配好音色，再进入云栖 **设置 → 语音** 选择 **BreezeTTS**，点击 **单独试听**。
2. 确认效果满意后，开启语音与自动语音，并分别调整私聊、群聊和主动联系的触发概率。你也可以直接选用 [AstrBot 已配置的语音服务](docs/zh/speech.md#选服务)。

## 常用命令

| 在当前会话发送 | 作用 |
| --- | --- |
| `/云栖 帮助` | 查看可用命令列表 |
| `/云栖 忙 60` | 接下来 60 分钟暂不打扰 |
| `/云栖 暂停今天` / `/云栖 恢复联系` | 暂停或恢复主动联系 |
| `/云栖 称呼 阿澈` | 设置角色对你的称呼 |
| `/云栖 我的资料` | 查看与自己相关的档案 |

更多命令与转述用法请参阅 [日常与命令](docs/zh/life.md#常用命令)。

## 常见问题

<details>
<summary>选好了机器人，但列表里没有出现联系人？</summary>

请先确认平台已正常登录、会话绑定了对应人设，且该会话的配置允许使用云栖。之后在私聊发一句话或在群里唤醒一次机器人，再刷新 **用户与群聊** 即可。

</details>

<details>
<summary>哪些功能会消耗模型额度？</summary>

档案生成、日程规划、表达学习、模型读空气和主动消息等后台任务会调用模型；语音和绘图服务则按各自的配置计费。

你可以在 **模型与用量 → 限额** 中设定每日上限。建议为“读空气”选择响应更快的轻量模型，把表现力更好的模型留给正式回复。普通对话仍沿用 AstrBot 原有的会话模型。

</details>

<details>
<summary>只想临时静默，需要关闭整个平台吗？</summary>

不需要。单个会话直接发送 `/云栖 忙 60` 或 `/云栖 暂停今天` 即可；想暂停主动联系，可以在 **主动消息** 页面操作；如果要一键停止所有外发，打开 **设置 → 运行设置 → 禁止所有外发**。

</details>

## 参考与致谢

感谢 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 提供完善的人设、会话、平台与模型接口，也感谢 SnowLuma 提供 [QQ 空间接入能力](docs/zh/space.md#接口要求)。

以下项目为云栖的设计提供了不少启发：

| 项目 | 启发方向 |
| --- | --- |
| [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) · menglimi | 角色日常、陪伴互动与主动联系 |
| [MaiBot](https://github.com/Mai-with-u/MaiBot) | 群聊接话时机、表达学习与上下文理解 |
| [对话分段 Pro](https://github.com/nuomicici/astrbot_plugin_splitter) · 糯米茨 | 消息分段与短句合并 |
| [Proactive Chat](https://github.com/Pancakes-Labs/astrbot_plugin_proactive_chat) | 主动联系与未回复时的等待策略 |
| [SillyTavern](https://docs.sillytavern.app/usage/core-concepts/characterdesign/) | 角色档案与[世界书](https://docs.sillytavern.app/usage/core-concepts/worldinfo/) |

[完整参考资料](docs/zh/credits.md) · [对话研究](docs/zh/credits.md#对话研究) · [界面与数据来源](docs/zh/credits.md#界面与数据)

## 许可协议

云栖采用 **AGPL 3.0**（GNU Affero General Public License v3.0）开源。

[协议全文](LICENSE) · [项目源码](https://github.com/WhiteCloudOL/astrbot_plugin_yunqi) · [第三方许可](NOTICE.md)

---

[控制台手册](docs/zh/webui.md) · [升级与恢复](docs/zh/upgrade.md) · [开发说明](docs/zh/development.md) · [更新日志](CHANGELOG.md)
