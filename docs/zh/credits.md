# 设计参考与致谢

[云栖首页](../../README.md) · [联动插件](../../README.md#联动插件) · [第三方许可](../../NOTICE.md)

感谢 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 提供插件、人设、平台、会话与模型接口，感谢 SnowLuma 提供 [QQ 空间接入能力](space.md#接口要求)。

## 功能设计

| 主题 | 参考资料 |
| --- | --- |
| 角色日常与陪伴互动 | [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) · menglimi |
| 话题参与和表达学习 | [MaiBot](https://github.com/Mai-with-u/MaiBot) · [MaiBot 记忆管理](https://docs.maibot.chat/manual/webui/memory-management) |
| 群聊场景与发言时机 | [MaiBot 群聊回复与防抖文档](https://docs.maibot.chat/faq/chat-and-reply) · [MaiBot 聊天场景](https://docs.maibot.chat/manual/chat-scenes) |
| 身份与上下文 | [MaiBot 自身消息标注及会话上下文改进](https://github.com/Mai-with-u/MaiBot/blob/main/changelogs/changelog.md) |
| 消息分段与短句合并 | [对话分段Pro（糯米茨）](https://github.com/nuomicici/astrbot_plugin_splitter) |
| 主动联系与未回复退避 | [Proactive Chat](https://github.com/Pancakes-Labs/astrbot_plugin_proactive_chat) |
| 角色档案与世界书 | [MaiBot 人设设计](https://docs.maibot.chat/manual/personality) · [SillyTavern 角色设计](https://docs.sillytavern.app/usage/core-concepts/characterdesign/) · [World Info](https://docs.sillytavern.app/usage/core-concepts/worldinfo/) |

## 对话研究

- 人物画像　[Learning Implicit User Profiles](https://arxiv.org/abs/2108.07935)
- 多人对话　[MUCA](https://arxiv.org/abs/2401.04883) · [Multi-Party Conversational Agents](https://arxiv.org/abs/2505.18845)
- 等待与接话　[Speak or Stay Silent](https://arxiv.org/abs/2603.11409) · [PITCH](https://arxiv.org/abs/2610.25896)
- 黑话语义　[Semantically Informed Slang Interpretation](https://aclanthology.org/2022.naacl-main.383/)
- 表达风格　[Exploring Linguistic Style Matching in Online Communities](https://aclanthology.org/2023.sicon-1.7/)

## 界面与数据

- 界面　[Vue](https://vuejs.org/) · [Lucide](https://lucide.dev/)
- 日历与天气　[中国节假日](https://github.com/LKI/chinese-calendar) · [城市行政区划](https://github.com/modood/Administrative-divisions-of-China) · [城市坐标数据](https://github.com/zhuyf8899/China_City_Geolocation_List)
