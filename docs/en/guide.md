# Yunqi for AstrBot

[中文](../../README.md) · [Setup](#five-step-setup) · [Dashboard](#dashboard-shortcuts) · [Contacts](#relationships-and-group-participation) · [Outreach](#proactive-contact) · [Troubleshooting](#why-did-the-role-stay-quiet) · [Upgrades](#upgrading)

Each AstrBot persona can keep a routine, remember interests, follow up on promises and decide when to join a group conversation.

## Getting started

Install the [Yunqi ZIP](https://github.com/WhiteCloudOL/astrbot_plugin_yunqi/releases/latest) in AstrBot 4.30.5+ with Python 3.12+. Include Yunqi in any active plugin allowlist.

**All bot instances start off.** For a quiet first chat, enable one bot for one role, select **轻量** (Light), leave outreach off and save. Then message the bot.

### Five-step setup

Open **云栖**. Select **稍后配置** to postpone. Reopen **设置 → 配置向导** at the top of Settings next to **启用平台**. From a subpage, return to **全部设置** first. You can also press `Ctrl+K` and search **配置向导**.

1. **角色与平台** · Choose a role and its bot instances. Switch roles to configure several before saving.
2. **模型与档案** · Set default and task models, retries and fallbacks. Edit a profile or generate one from the AstrBot persona.
3. **互动与生活** · Choose Light, Natural, Active or Custom. Review planning, outreach, learning and YunJian. Use **跳过选配** to skip step 4.
4. **按需选配** · Select the options you need. Click **加入草稿** for each change, then **查看确认**.
5. **确认设置** · Review all roles and click **保存并完成**. If another window saved conflicting changes, reload and review again.

#### Which preset fits?

All three presets enable daily planning. These starting limits apply to each conversation. Group replies have a separate limit.

| Preset | Outreach and group behavior | Daily cap | Minimum gap | Quiet hours |
| --- | --- | --- | --- | --- |
| **轻量** · Light | Outreach off, explicit calls favored | 1 | 10 hours | 22:00–09:00 |
| **自然** · Natural | Private and group outreach, rule-based replies | 2 | 4 hours | 22:30–08:30 |
| **活跃** · Active | Model-based replies, autonomous creation | 4 | 2 hours | 23:00–08:00 |

Light’s limits matter only if you enable outreach. Active still needs a drawing service and a verified account for QQ Space. Presets leave bot selections untouched.

#### Profile and world book

- Choose **从人设生成** for a profile or **从人设生成世界书** for lore. Automatic selection uses task fallbacks. A manual choice applies only to this request and its retries.
- Click **开始生成** to see elapsed seconds. **停止生成** cancels this request without saving. Generation and speech previews may incur charges even if cancelled.
- Review suggestions, then choose **加入档案草稿** or **加入世界书草稿**. The AstrBot persona stays intact. New lore entries start enabled. Duplicates keep their settings.

For example, if a persona wakes at 08:00 and sketches at a harbor market every Saturday, put the time and recurring activity in the profile. Keep facts about the harbor in the world book. Check the source text before importing.

### Ten optional settings

Existing overrides stay in effect.

| Scope | Option | Controls |
| --- | --- | --- |
| Global | 主动联系与群聊 | Outreach, frequency, quiet hours and group replies |
| Global | 消息分段与打字 | Message count, speed, pauses and bubble preview |
| Global | 语音回复 | Speech service, probability and audition |
| Global | 记忆与学习 | YunJian recall, life events, expression learning and review |
| Global | 生活与创作 | Plans, journals, mood, projects, drawing and QQ Space |
| Global | 对话与世界书 | Daily context, interests, expression, context budget and related entries |
| Global | 主要用户 | Administrator inheritance, initial closeness and preferences |
| Profile | 作息与环境 | Time zone, calendar, weather and routine |
| Profile | 世界书生成 | Preferences for extracting entries from the persona |
| Global, platform or chat | 每日用量 | Daily token budget and behavior at the limit. Review multiple scopes together in the last step |

### Which bot receives a message?

Open **设置 → 启用平台 → 选择平台 / 管理**, select bots, then click **保存平台**. The top role menu and **角色 → 平台与人设** also provide shortcuts.

When searching, **全选结果** and **关闭结果** affect only matching bots. Clear the search to review the full list.

- Each adapter instance has a separate ID. Regular personas can use several. A group or account role can use only its bound instance.
- The conversation’s AstrBot persona determines routing. The dashboard selector changes only the management view. New roles and bots start off.
- Select offline bots in advance. Sign in before chatting. WebChat is excluded.
- Disabling a route stops interaction and learning. History stays, pending plans end without replay. For a temporary pause use **主动消息**.
- With all bots off, planning pauses. Editing, manual generation and independent YunJian operation remain available.

## Dashboard shortcuts

On a phone, the first four pages are in the bottom bar. Open **更多** for the remaining four. The settings tabs remain visible. Other sections with many subpages use a compact selector.

Toggle the theme in the top bar. **设置 → 全部设置 → 外观主题** lets you follow AstrBot or select **草莓奶霜** (light) or **黑巧莓果** (dark).

| Dashboard | What you can do |
| --- | --- |
| **今天** · Today | Check activities, plans and pending reviews |
| **主动消息** · Proactive messages | Review the queue, policies and decision log |
| **用户与群聊** · Contacts | Edit personal, group and member profiles |
| **设置** · Settings | Select bots, change presets, configure services and back up data |
| **角色** · Role | Manage schedules, interests, journals, items, profile, bindings and lore |
| **创作空间** · Studio | Upload or draw artwork and manage posts |
| **表达与黑话** · Expressions | Review learned terms. **仅理解** allows understanding without imitation |
| **模型与用量** · Models and usage | Pick providers, inspect usage, set limits and edit prompts |

Type a setting name at the top of **设置 → 全部设置**, or press `Ctrl+K` (`⌘K` on macOS) from any page. Try **打字速度** for typing speed, **勿扰** for quiet hours or a name plus **发送状态** for a conversation’s queue. Selecting a result highlights the control. **全部设置索引** lists the destinations by task.

The settings search also finds contact options such as **备注** (local label), **生日** (birthday) and **群定位** (group purpose). Use `Ctrl+K` with **阿澈 备注** or **周末手作社 群定位** to open the matching profile directly. The profile shows the local label and language side by side on wide screens. Reply style, topics to avoid, and contact preferences or group rules are directly editable below them. Change **称呼** to control how the character addresses someone.

### Choose the right scope

| Scope | Applies to |
| --- | --- |
| **全局** | The default for every bot |
| **平台** | A specific adapter instance, across its personas |
| **会话** | A private chat or group under a particular bot login |

Switching profiles preserves a chat’s settings. Profiles still own routines, journals, artwork and account bindings. **已单独修改** indicates an explicit override, even if a later edit made the parent value identical. Global service controls and backups apply to the entire installation.

To restore inheritance, reset an option and save. On the floating save bar, choose **预览差异** to review changes, then **确认保存**.

### Adjust the day’s plan

Go to **角色 → 日程与兴趣**, choose a date and select **生成日程** or **重新生成**. Under **生成设置**, choose **舒缓** (relaxed), **均衡** (balanced) or **充实** (full).

When enabled, planning runs at midnight in the role’s time zone. A late start covers the remaining waking hours.

Regeneration only replaces unedited, unlocked automatic plans that have yet to start. It keeps activities referenced by approved or scheduled drafts. It also keeps activities linked to pending contact plans and their prerequisites until the contact plans expire or are cancelled.

Open **任务** to check the outcome. An automatic diary entry shows **已跳过** (skipped) with a reason if there is nothing to record or an entry already exists. If available intervals cannot meet the required coverage or model attempts end in invalid output, automatic planning preserves the existing schedule and stops for that day. You can adjust the density, fixed activities or model and run it manually.

## Relationships and group participation

Filter **用户与群聊** by platform or type. Each private chat and group membership has its own relationship. Groups have profiles and shared activities.

| Type | Profile | Interaction | Permissions |
| --- | --- | --- | --- |
| Private chat | 关系与资料 | 联系策略 | 快捷权限 |
| Group | 群聊资料 | 接话与读空气 | 群权限 |
| Group member | 成员资料 | 参与方式 | 成员权限 |

- **Private chat** · Adjust closeness directly or change familiarity, trust and shared experience. Relationship locks and forms of address are independent.
- **Group** · Select **关闭** (off), **仅观察** (observe), **规则接话** (rules) or **模型读空气** (model). Model levels are **克制**, **自然** and **活跃**.
- **Starting a topic** · Use **群聊主动消息** separately. Starting conversations and replying have separate daily limits.
- **Messages and speech** · Open **会话操作 → 消息设置 / 语音设置** for a single conversation. Global settings are under **设置 → 消息 / 语音**.

Select several contacts and choose **批量调整 → 预览变更** to compare each value and its expiry. A temporary denial becoming permanent appears as a change. Editing the daily limit or quiet hours preserves the expiry of an active contact policy. If it has already expired, only the edited fields take effect.

The model considers quotes, mentions and speakers. Each group runs one decision at a time. New turns supersede stale results.

### Let the role join a group without starting topics

1. Enable the bot and verify the group’s AstrBot persona. If using Light, select the bot in **主动消息 → 主动互动设置 → 平台** and turn on **平台主动消息** first.
2. Search for **周末手作社 读空气**. Choose **规则接话** for invitations and relevant interests. Turn **群聊主动消息** off to prevent new topics.
3. To distinguish a question addressed to a particular member from an open invitation, try **模型读空气 → 克制**.
4. Inspect **主动消息 → 决定记录 → 群内观察** for recent decisions. If a mode is unavailable, check parent settings and group permissions.

### Primary users and relays

**设置 → 主要用户** inherits AstrBot administrators per conversation. Add or exclude a person locally. New primary users start at 50% closeness by default. Existing scores stay intact.

The starting interaction weight is 135% for primary users and 100% for others. Zero pauses unsolicited suggestions and replies, while explicit promises can still be considered.

[Daily routines, relationships and commands](../zh/life.md) · Chinese

For a relay, send `/云栖 转述 Alice Bring your sketchbook` and `/云栖 确认转述 CODE` in the same chat within two minutes. Both chats must allow relays and share the role and bot login. Cancel with `/云栖 取消转述`.

## Proactive contact

New profiles have no enabled bots. After enabling a bot, review its contact settings. Natural and Active can initiate private and group contact. Check quiet hours before enabling either.

Under **主动消息 → 主动互动设置**, choose **全局**, **平台** or **会话**. **时机与语音** leads to model timing, voice, tone and emoji controls. Select **勿扰时段** to drag the 24-hour bar, use the arrow keys in 15-minute steps or type a time. Quiet hours limit contact. The profile’s sleep schedule guides planning.

You can pause all outbound contact, a platform or a conversation. When a parent is paused, resuming the conversation leaves that wider pause in effect.

### Schedule and review a message

1. Click **新建安排** on a private chat or group profile, or select a recipient under **主动消息**. Enter a topic and time window. Groups can reference only public activities.
2. Click **下一步 → 保存安排**. Use the pending notice on the profile to edit the plan in place.
3. Open **待发队列与历史**. Filter by **待发送** (pending), **已发送** (sent) or **已结束** (closed). Check **处理轨迹** for progress and **决定记录** for the reason.
4. Edit the window and click **保存修改**. Administrator-created plans also allow changes to wording. Submitted and closed plans cannot be rewritten.

Close the new plan drawer or press `Esc` to resume later from the same shortcut. Choose **取消** to discard it. The open dashboard also retains pending edits to queued plans, primary user preferences and daily limits across tabs. Save before refreshing or closing the dashboard.

**Example.** To show 阿澈 a finished bowl tonight, check the bot and private chat allow outreach. Choose **约定兑现** with a 19:40–20:30 window. Contact limits and quiet hours still apply.

Leave **固定文案** blank for the role to compose the message. Expand **关联日程、图片与共同经历** to attach the activity or artwork.

Use **定期仪式 → 每周** for weekly contact instead. A recurring plan cannot link to a one-time activity. Without an end date it continues until cancelled.

**提前排入队列** advances this occurrence but keeps its deadline and delivery checks. **跳过一次** skips just one occurrence. Cancellation ends the series. Pausing all roles also affects external posts.

### Message timing and speech

- **设置 → 消息** · Preview typing, random pauses or fixed intervals under **实时预览** (**预览** on phones). The preview never messages a contact.
- **Defaults** · Up to four bubbles per ordinary reply, 22 characters per second and a 4.5-second maximum pause.
- **设置 → 语音** · Speech can vary by scenario. Audition AstrBot TTS or BreezeTTS with **单独试听**.

**If speech never plays**, check **设置 → 功能开关**, chat permission, chance, quiet hours and cooldown. A 30% chance is checked once per reply, regardless of how many bubbles it contains.

Changing one chat leaves the platform default untouched. A 0% override stays in effect until reset. [Message preview](../zh/messages.md) and [voice settings](../zh/speech.md) include detailed steps in Chinese.

## Role, models and memory

| Task | Where to start |
| --- | --- |
| Personalize daily life | Set recurring plans in **角色档案 → 作息与固定事项**. Choose a city for [weather](https://open-meteo.com/en/terms) in **基础档案 → 日历与天气** |
| Set chat context | **角色 → 角色档案 → 基础档案 → 对话与表达**. Group replies use public activities |
| Import lore | **角色 → 世界书 → 导入 JSON**. Up to 150 entries and 950 KB per file. See [JSON examples](../zh/world-book.md) |
| Review learned terms | **表达与黑话**. New installations default to manual review. Model review can add costs |
| Edit prompts | **模型与用量 → 提示词**. Choose a scope and task, then compare the saved and inherited text |
| Check costs | **模型与用量 → 限额**. Budgets default to unlimited. Zero blocks calls in **预估拦截** (estimated) or **硬上限** (strict) mode. **仅提示** only reports excess use |
| Connect memory | **设置 → 云笺记忆**. Recall from the current conversation or the same person and persona across chats |

### Models, limits and prompts

In **模型与用量**, set a default text provider and a background provider under **全局模型**. AstrBot still handles ordinary chat. Click an attempt count to set retries and a fallback. The count includes the first request.

Check **用量统计** for failed tasks. Yunqi validates fields and references locally and gives the model a correction specific to the error if another attempt is allowed. Repeating the same invalid answer ends that model’s attempts early. A configured fallback can still run. Each actual request counts toward usage.

**请求记录** includes pending and released reservations. Cache and latency statistics exclude both. A zero cache hit requires evidence from the provider.

For custom group decision prompts, ask the model to copy one ID from `rules.reply_refs` into `ref`. Names, accounts and message text are unreliable identifiers. When people are talking to each other, the topic is closed or the audience is unclear, the role can stay quiet.

Use **平台与会话模型 → 会话** to change one conversation. For example, choose a group and open **主动消息** to select separate models for deciding whether to speak and composing the reply. Models and prompts use the conversation override first, then the bot instance, then installation defaults. An individual group member can also inherit the group's settings. Background tasks without a destination use the only enabled bot instance or, when ambiguous, installation defaults.

An upgrade moves former role settings to their known bot instances. If roles shared an instance, enabled and recently used settings take priority. Distinct overrides are retained for existing conversations where possible. Settings without a verified destination wait for the first platform selection.

**模型价格** sets per-model prices in one currency. Under **限额**, switch on the daily budget for the selected scope, or click **添加限额** for a different period, task or model. All applicable restrictions remain in effect. Adjusting a cap preserves spent and reserved amounts.

Under **提示词**, use **恢复继承** or **恢复默认** and save the task. A bulk reset clears custom prompts and drafts only for the selected scope.

**Before a trial**, check the selected scope. Leaving the chat empty uses global or platform models and limits. When testing a platform, you can choose one of its chats to apply that chat’s settings. Open **测试** next to the model or **测试模型** in the prompt editor. **仅检查选择** checks the provider locally. **真实试跑 → 确认调用服务** sends a test request. For speech, use **试听** to edit the sample and **确认试听** to play it here. Live trials and synthesis may incur charges.

### Memory integration

**YunJian Memory** is optional. Add `astrbot_plugin_yunqi` to any active YunJian allowlist. Groups only receive shareable context.

Supported versions can sync activities, works and facts linked to journals. Private materials and journal text stay in Yunqi. One-time follow-ups need confirmation in the original private chat.

### Why did the role stay quiet?

| Symptom | Check |
| --- | --- |
| Scheduled contact never happened | **禁止所有外发**, platform and chat switches, active pauses, quiet hours, daily limits and **处理轨迹** |
| Profile generation unavailable | **暂停额外模型调用**, the selected text provider and token limits |
| A public chat misses a private fact | Group replies only use shareable context. Private chats and group memberships keep distinct profiles |

A verified OneBot withdrawal stops affected pending learning and removes traceable automatic suggestions. Reviewed terms remain. Sent messages and requests already submitted to a provider cannot be recalled.

Yunqi keeps one withdrawal timestamp per conversation and group, plus fingerprints of the last 2,048 withdrawn messages. This record contains no message text. After a restart, quote checks still apply. When filling in host history after a withdrawal, Yunqi only uses entries verified to be newer.

## Artwork and QQ Space

Open **设置 → 绘图服务**. The search field jumps directly to settings across all three tabs.

| Tab | Controls |
| --- | --- |
| 服务与出图 | Shared endpoint, API key, image models, output size and images per request. **检查配置** runs a local check. |
| 绘图与形象 | Set autonomous drawing and its daily cap globally or per platform. For one chat, select **会话 → 按要求绘图**. Reference images and scene presets belong to the current profile across all platforms. |
| 额度与用量 | Monitor usage and set installation limits. Select **平台** for a per-chat default or **会话** to adjust a private chat or group. Members share the group quota. Clear a value to inherit, set `0` to disable or `-1` to remove the local cap. Global limits still apply. |

For an independent activity without a chat, a role with one enabled platform uses that platform's policy. With several platforms it uses the global policy. Manual references take precedence. QQ Space illustrations use the same presets and drawing quotas. Manage artwork in **创作空间**.

QQ Space requires AiocqHttp (OneBot v11) and SnowLuma 2.x with the matching extensions, version 2.4.2 or later.

1. Enable the bot for the role and chat once. Choose the verified account under **设置 → 空间发布**. The account belongs to the profile. Switch **设置范围** to that account's platform to configure posting, visibility, illustrations and polling. A chat override only controls requests from that chat.
2. Open **创作空间 → 空间动态** to browse local drafts, your posts, friends’ posts or a specific QQ number. Browsing needs no publishing access.
3. Select **起草动态** and set **发布位置** to QQ Space. Choose up to nine shareable images, at most 12 MiB after PNG conversion. The first is the cover.
4. Choose **保存草稿 → 审核 → 排期发布**. Editing text or artwork requires a new review. Uncertain submissions are never replayed automatically.

Timed posts and polling start off. Each enabled day reserves one slot in the role’s time zone. Friday 23:00 to Saturday 01:00 counts toward Friday. Polling defaults to 30 minutes and reads the first five eligible posts per source.

Timed posts retry confirmed failures within the scheduled window. An activity post created while the publishing account is offline stays in **创作空间** for manual scheduling. If a submission has no receipt, check the platform before sending it again.

Select **好友动态** for the friends feed or **指定 QQ** to visit a specific account. Click the author to visit their Space, a picture to enlarge it, the thumb to like or undo, or the speech bubble to read and reply to comments. The arrow copies a link. The highlighted thumb reflects confirmations received by Yunqi in the last 30 days. Changes in other clients may differ.

Browsing works with publishing off. Enable publishing on the selected platform for manual actions. Manual interactions use no model calls. If confirmation is missing, check QQ Space before trying again.

Automatic interactions are off by default. Under **互动设置 → 互动方式**, select comments and replies, likes only, or either a like or a comment. Each automatic decision uses the relevant text and discussion. Automatic actions share a default cap of five per role per day. See [QQ Space details](../zh/space.md).

Yunqi comments directly on new posts from friends or selected accounts. When someone comments on your post or replies to your comment, Yunqi addresses that person in the original thread. A stale reply is skipped without creating a new top-level comment.

## Upgrading

**From v1.2.7 to v1.2.8** · The database stays at schema 37. Check the active account in **创作空间 → 空间动态** before interacting. Browsing works with publishing off. Periodic polling starts off and defaults to read-only when enabled. If you already use automatic interactions, review the sources and actions in **设置 → 空间发布**. Comments and replies remain the default actions. Automatic likes require selecting **只点赞** or **点赞或评论**.

**From v1.2.6 to v1.2.7** · Schema 37, platform selections, prompts and model settings stay in place. Review any YunJian follow-ups awaiting confirmation after a reload. If several accounts share a OneBot connection and the outbound API cannot select a sender, use separate platform instances for proactive messages. Replies to incoming events with a verified account still work.

**From v1.2.5 to v1.2.6** · No database migration is needed. Built-in learning prompts update automatically. Saved overrides remain in effect. Expression learning optimizations leave group participation and chat reasoning settings unchanged.

**From v1.2.4 to v1.2.5** · The database stays at schema 37. Built-in prompts update automatically. Saved overrides remain in effect. If you customized **读空气**, tell the model to copy its target ID from `rules.reply_refs`. To use a built-in prompt, keep a copy of your edits, open **模型与用量 → 提示词**, restore the default or inherited prompt for that task and save.

1. Back up the plugin, data and legacy configuration together. Stop the old instance, upload the replacement ZIP and keep the data folder in place.
2. Updating from v1.2.3 to v1.2.4 or later runs migrations **036** and **037**. Yunqi retains active bot connections with message history and moves role preferences to known platforms and conversations. A profile with no known platform keeps its preferences until the first platform selection.
3. Verify **设置 → 启用平台** and **角色 → 平台与人设**. Disabled routes retire pending plans. Affected posts return to drafts and one-time follow-ups need fresh confirmation.
4. Check contact settings, model choices, prompts and budgets, especially when several roles share one bot.

- **Restore** · A restore pauses outbound activity and keeps local bot selections, interaction settings, models, prompts, output rules and limits. Usage comes from the snapshot. Restoring a snapshot cannot reactivate a disabled bot.
- **Roll back** · Restore the plugin, configuration and data from the same backup.
- **Load failure** · For **独立任务清单不完整**, try **重载** and check that code and resources match.
- **Move accounts** · Enable the target bot before `/云栖 登记`, even for a paused role. Keep it enabled. The archived source can confirm once with `/云栖 确认映射 CODE` while its bot stays off.

[Release history](../../CHANGELOG.md) · [Migration guide](../zh/upgrade.md) · [Bridge API](../zh/development.md) · [Third-party notices](../../NOTICE.md) · [AGPL-3.0-only](../../LICENSE)
