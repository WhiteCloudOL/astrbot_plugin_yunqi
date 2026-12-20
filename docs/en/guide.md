# Yunqi for AstrBot

[中文](../../README.md) · [Version history](../../CHANGELOG.md) · [License](../../LICENSE)

Yunqi gives each AstrBot persona a continuing daily routine, including projects, appointments and interests. When something changes, it can decide whether a particular person or group would welcome an update.

![Yunqi dashboard with sample data](../zh/assets/today.webp)

## Getting started

Use AstrBot 4.30.5 or later with Python 3.12 or later. Upload `astrbot_plugin_yunqi-v1.1.16.zip` in AstrBot's plugin manager. The bundle includes the dashboard. If your AstrBot profile uses a plugin allowlist, include Yunqi in the profile used by your conversation.

1. Open 云栖 and complete the four-step setup guide. Choose a text model and fallback policies, a global interaction preset, daily planning and memory settings, and whether to apply the preset and enable proactive contact for the current role. Reopen the guide later from 设置 → 配置向导.
2. Select the persona using the top left menu. Current platform sessions attach to their AstrBot persona. Send a normal private message or mention the bot in a group to confirm a new route. WebChat is excluded.
3. Open 用户与群聊 to set names, notes, interests, relationship preferences and permissions. Lock a name under 称呼 to use it consistently in direct conversational replies. Private and group preferences are independent. Save settings using the lower-right toolbar. Individual resets follow the selected interaction preset. Press `Ctrl K` and enter a contact name followed by 亲密度 to adjust closeness, or 导入资料 to select missing relationship fields from a previous local private profile.
4. Under 设置 → 全部设置, choose 轻量, 自然 or 活跃 and confirm the global preset in the dialog. Open 角色能力 for the detailed defaults or current role overrides. Editing a recommendation creates a custom configuration. Reset individual values with their reset icon or restore the section and save.

The daily schedule is generated at midnight in the persona's time zone and can catch up during the day. All interaction presets enable daily planning by default. Under 角色 → 日程与兴趣, select a date to generate, regenerate or edit its activities. Choose a relaxed, balanced or full schedule in 生成设置. The planner checks coverage of available waking hours, conflicts and character continuity. Regeneration preserves fixed appointments, manually edited activities and activities that have already started. Customize planning preferences under 角色档案 → 作息与固定事项.

In 角色档案 → 对话与表达, configure automatic daily context, character preferences, and expression guidance independently. Casual replies can draw on the current schedule, state, interests and habits; group context uses public activities. Search the AstrBot logs for Yunqi segment to inspect each message plan and the submission status of its individual parts.

Saving settings refreshes the current view in place. In 模型与用量, the air assessment and group-response tasks inherit the text model unless explicitly configured. Image understanding has its own model choice. Debug logs show the provider model, selection source and image count.

## Relationships and group participation

Open 用户与群聊, select a user or group member and choose 关系. Drag the 0–100 slider or edit familiarity, trust and shared experience separately. The editor shows the change in interaction strength. Individual relationships are scoped to a private conversation or a group membership. An introduction usually warrants no unsolicited personal update. A shared project or an explicitly requested follow-up provides stronger evidence. The saved name is a suggestion unless you enable 锁定称呼 in 称呼.

User recognition uses the platform instance and stable user ID across ordinary replies, proactive contact, group assessment and profile learning. Display names can change or coincide; records without verified IDs are treated as ambiguous. Group participation and starting a new topic use separate permissions. Rule-based participation can respond to calls by persona name or aliases, relevant interests and public invitations. When proactive delivery is enabled, air-reading modes enable observation, replies and window assessment for capabilities without explicit settings. Explicit restrictions and member refusals are respected. Yunqi assesses eligible windows once, considering conversational pace, relationships and the latest open turn. A new turn supersedes an ongoing assessment.

## Proactive contact

New roles follow the global interaction preset and proactive-delivery setting. All three presets enable daily planning. Review quiet hours and limits; the natural and active presets enable proactive private and group contact, with models used for group assessment in the active preset. Primary users can receive ordinary proactive contact by default, and other private recipients can opt in with `/云栖 允许 日常` or `/云栖 允许 兴趣`. Yunqi periodically considers recent and upcoming activities, preparing genuine follow-up arrangements before noteworthy activities finish. Familiar conversations can also start an interest-based topic after a suitable interval. A recipient can pause for the day with `/云栖 暂停今天` or opt out with `/云栖 拒绝 主动`.

For groups, an administrator can send `/云栖 群接话 开启` to enable proactive replies, `/云栖 读空气 自然` to select model-based assessment, or `/云栖 读空气 关闭` to select rule-based assessment. The observation permission is required for proactive replies. The decision log under 主动消息 → 决定记录 explains why a contact was selected, delayed or skipped.

The light, natural and active installation presets set different initiative thresholds, idle intervals, capabilities and outreach settings. Natural enables rule-based group participation, and active enables model-based group assessment and autonomous creation where the service and account are configured. Each can be customized in contact policy. Yunqi decreases initiative and increases cooldowns after unanswered genuine deliveries in private conversations and groups. Unrelated group traffic does not count as a reply. A relevant response restores the corresponding feedback signal.

Proactive contact can read a limited recent tail of the current verified conversation, choosing an unfinished subject before starting a new one. Configure the number of messages or turn off history reference in contact policy. Yunqi uses dialogue transiently and respects group and persona boundaries. AstrBot logs show scheduled activity, outreach results, room-assessment reasons, attached context fields and sanitized model errors.

When the outreach queue is empty, the proactive-contact page shows the eligible conversation shortlist, the next automatic assessment, the number of conversations affected by response cooldowns, and recent sharing decisions. It also links to the current role's contact policy and primary-user settings.

## Primary users and relays

设置 → 主要用户 inherits AstrBot administrator membership per conversation. Add a person manually or exclude one administrator without changing AstrBot's configuration. Manual assignments apply to that person across the current role and platform login. The default starting intimacy for newly recognized primary users is 50%, configurable in primary-user settings. Existing relationships retain their established values. The default interaction weight is 135% for primary users and 100% for others. Local relationships can increase this preference up to 200%. Setting the primary weight to zero pauses spontaneous contact and unsolicited replies for those users.

Primary users can initiate and privately receive relays by default. Voice replies and image recognition remain subject to the corresponding service settings. A recipient or group administrator may enable receipt with `/云栖 允许 接收转述`. Use `/云栖 转述 Alice Bring your sketchbook` followed by `/云栖 确认转述 CODE` in the same chat within two minutes. Both endpoints must belong to the same role and bot login. Each confirmation covers only the named destination and supplied text. Cancel with `/云栖 取消转述`.

## Learning and services

- 今天 shows the review queue. 表达与黑话 lists expressions and context-specific meanings. Both learning modes are on for new installations. New entries require manual approval by default. Accept or reject individually or in batches. 仅理解 permits understanding a term without imitating it. Optional model review adds model calls. Send `/云栖 拒绝 学习` to opt out.
- 设置 separates message segmentation and pacing from speech. Select an AstrBot TTS provider or BreezeTTS and use 单独试听 to generate a real audio sample. It can incur charges and plays only in the dashboard.
- 模型与用量 includes model selection, usage, limits and prompts. The default maximum is three attempts per model, including the first. A permanent response such as HTTP 404 skips to an available fallback. Token budgets default to unlimited. A zero budget blocks the corresponding extra calls.
- 角色 contains schedules, journals, a 25-field persona profile, bindings and lore. Profile fields cover identity, background, personality, lifestyle, preferences, goals, appearance and expression, and are used selectively in conversation and planning. In 角色档案 or 世界书, choose 从人设生成 to generate drafts from the current AstrBot persona using the configured background model and individually editable generation preferences. The world book extracts external setting facts such as geography, organizations, other characters, and world rules, with evidence from the source. New world-book entries are enabled on import, existing duplicates are skipped, and you can toggle each entry directly in the list. Choose a province and city to enable optional [Open-Meteo weather](https://open-meteo.com/en/terms).
- World-book entries can be imported from common JSON arrays or an `entries` object, and exported in Yunqi's native format with their trigger conditions and enabled state. Export the filtered list or selected entries. See the [JSON format guide](../zh/world-book.md) for examples and field definitions.
- Journals, world-book entries, works and local space-post records support selection and batch removal. Published external posts are managed on the platform.
- 设置 → 绘图服务 groups the drawing capabilities, provider settings, quotas, and role appearance/scene presets in one page. The role's default autonomous drawing limit is three per day. Sizes and quality may use common choices or a custom service-supported value. Select an optional authorized role-owned artwork as a self reference and add a visual prompt. Named scene presets support text, images, or both. Applicable presets are passed to the description-refinement model and image provider; text-only scenes use text-to-image. Space artwork uses the same configured self and scene references, including private role-owned reference artwork.
- 创作空间 manages images and posts. Its 绘图设置 button opens the drawing service configuration directly. A compatible SnowLuma connection supports QQ Zone posts with text and up to nine pictures. Choose a verified account (shown with its full account ID, name and avatar) and audience, save, approve, and schedule. A submission with an unknown result is never automatically repeated.
- YunJian Memory is optional. The integration switch defaults to enabled, and missing installations are skipped automatically. Recall supports private chats, groups, and the current requester’s authorized cross-conversation records under the same persona. In YunJian v1.7.0, trust the installed Yunqi plugin under privacy settings. In v1.7.2 and v1.7.3, enable plugin integration and add `astrbot_plugin_yunqi` if you use an allowlist. Enable the connection in 云栖 → 设置 → 云笺记忆 and allow the role and private participant to use it. A one-time follow-up needs its own confirmation.

## Upgrading

Back up the complete plugin directory, its data folder and any legacy configuration before upgrading. Stop the old instance and use AstrBot’s local ZIP installer to replace the plugin. Keep plugin data in place. AstrBot 4.30.5 can retain previously loaded modules after a manual folder replacement. If you see 独立任务清单不完整, select 重载 on the Yunqi row in the failed plugins list. If it persists, check that the code and resources belong to the same release. Loading version 1.1.16 migrates the database through revision 30. Review inherited administrators, learning preferences, active roles and the global outbound guard. To roll back, restore the matching code and data snapshot together.

See the [migration guide](../zh/upgrade.md) and [development notes](../zh/development.md) for more details.

Maintained by 清蒸云鸭 under [AGPL-3.0-only](../../LICENSE). See [third-party notices](../../NOTICE.md).

### Contact profiles and creative settings

Edit personal and group preferences in Users and Groups. Learned values respect field locks and conversation permissions. Message segmentation uses one common policy; speech overrides remain per scenario. Drawing and QQ Space settings independently enable autonomous creation and explicit requests. Role-life fact synchronization requires the corresponding YunJian v1.8.0 capability to be enabled and authorized.

Persona generation includes editable verified sleep/wake times and recurring activities when explicitly present. Drawing limits support installation-wide daily caps and per-conversation overrides. Real token trends and provider/model summaries show reported input, output and cache values. World-book entries support batch selection and deletion.
