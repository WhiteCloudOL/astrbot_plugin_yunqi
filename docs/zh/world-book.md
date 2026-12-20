# 世界书 JSON 导入与导出

在「角色 → 世界书」点击「导入 JSON」，选择 UTF-8 编码的 `.json` 文件或粘贴 JSON。检查条目后确认导入。

「导出 JSON」下载当前角色中符合标题搜索和会话筛选条件的条目。在批量管理模式下，点击「导出所选」可仅下载选中的条目。每份文件最多 150 条，大小不超过 950 KB。

## 云栖完整格式

使用此格式可以保留完整触发条件、优先级和启用状态。以下示例可直接导入。

```json
{
  "format": "yunqi-world-book",
  "version": 1,
  "entries": [
    {
      "title": "海盐港",
      "body": "海盐港是位于北方海岸的港口城市，每周六有集市。",
      "keywords": ["海盐港", "港口集市"],
      "exclude": ["其他港口"],
      "always": false,
      "match_all": false,
      "semantic": false,
      "domain": "any",
      "priority": 80,
      "enabled": true
    },
    {
      "title": "世界纪年",
      "body": "本世界采用海历，元年为航路开辟之年。",
      "always": true,
      "priority": 100
    }
  ]
}
```

字段除 `title`、`body` 外可省略。

| 字段 | 类型与默认值 | 作用 |
| --- | --- | --- |
| `title` | 字符串，必填 | 条目标题，1–120 字符 |
| `body` | 字符串，必填 | 注入内容，1–5000 字符 |
| `keywords` | 字符串数组，`[]` | 触发关键词，最多 48 项 |
| `exclude` | 字符串数组，`[]` | 命中任一排除词时跳过 |
| `always` | 布尔值，`false` | 始终生效，仍遵循范围和有效期 |
| `match_all` | 布尔值，`false` | 为 true 时要求命中所有关键词 |
| `semantic` | 布尔值，`false` | 允许语义检索，需启用对应能力 |
| `domain` | `any`、`private`、`group`，默认 `any` | 所有会话、私聊、群聊 |
| `audience` | 字符串，`""` | 指定会话的云栖内部标识，空值表示适用所选会话类型 |
| `location` | 字符串，`""` | 匹配日程活动地点 |
| `life_stage` | 字符串，`""` | 匹配日程活动状态，如 `ongoing` |
| `relation` | 字符串，`""` | 匹配角色的关系阶段标识 |
| `group` | 字符串，`""` | 排斥组，同一组优先选取高优先级条目 |
| `priority` | 整数，`50` | 范围 -1000 至 1000，越大越优先 |
| `enabled` | 布尔值，`true` | 条目开关 |
| `start` / `expires` | Unix 秒级时间戳或 `null` | 起始时间与到期时间 |
| `from_time` / `to_time` | `HH:mm`，默认 `00:00` | 按角色时区生效，每日时间窗口相同表示全天 |

每条至少设置关键词、始终生效、语义检索、地点、活动状态或关系阶段中的一种触发条件。限定会话的条目导入时，该会话需存在于目标角色中。跨角色使用时，可先在原角色调整适用范围或修改导入文件中的 `audience`。

## 通用世界书格式

云栖也支持常见的条目数组和 `entries` 包裹的数组或编号对象。例如：

```json
{
  "entries": {
    "0": {
      "comment": "海盐港",
      "content": "海盐港每周六有集市。",
      "key": ["海盐港", "集市"],
      "order": 80,
      "constant": false
    },
    "1": {
      "comment": "世界纪年",
      "content": "本世界采用海历。",
      "constant": true
    }
  }
}
```

通用条目接受标题 `title`、`name` 或 `comment`，正文 `content` 或 `body`，关键词 `key`、`keys` 或 `keywords`，优先级 `order` 或 `priority`，以及常驻标记 `constant` 或 `always`。关键词可使用字符串数组或英文逗号分隔的字符串。省略关键词的条目默认常驻，导入的通用条目默认启用。其他格式的附加字段会在确认前列出。

每次导入新增独立条目。需要替换已有世界书时，可在批量管理中选中旧条目删除。
