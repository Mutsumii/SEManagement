# G02 智能化升级 API

## 兼容原则

原有 9 个 REST 路由和四个专业工具保持不变。新增字段均为 optional；推荐能力另注册为只读专业工具 `recommend_entities`。

## 推荐与反馈

### `POST /api/v1/recommendations/run`

请求：

```json
{
  "query": "为70B大模型推理选择显存至少80GB、优先低功耗的方案",
  "recommendation_context": {
    "session_id": "session-demo",
    "target_entity_type": "product",
    "hard_constraints": [
      {
        "attribute_key": "memory_capacity_gb",
        "operator": "gte",
        "value": 80,
        "unit": "GB"
      }
    ],
    "soft_preferences": [
      {
        "attribute_key": "power_consumption_w",
        "direction": "minimize",
        "importance": 5,
        "unit": "W"
      }
    ]
  }
}
```

返回旧 AgentResponse 字段，并增加 optional：

- `interaction`：`ready` 或 `awaiting_clarification`，可带澄清问题；
- `recommendation`：需求摘要、候选、排除项、排序规则和证据。

旧客户端仍可只读取 `summary/plan/steps/sections/comparison/citations/missing_information/warnings/error`。

### `POST /api/v1/research/run`

如果请求包含 `recommendation_context`，后端路由调用同一个确定性推荐服务；未包含时继续执行原 Agent 链路。Agent 的受控工具白名单同时增加 `recommend_entities`，用于正常自然语言研究任务中的需求筛选与排序。

### `recommend_entities` 专业工具

输入只包含用户目标、候选实体类型、硬约束、软偏好、澄清开关和候选上限。工具只读取 `published` 知识，复用确定性推荐服务，并返回标准 `ToolResult`：

- `data.status`：`ranked`、`needs_clarification`、`no_match` 或 `insufficient_data`；
- `data.candidates`：排名、通过约束、偏好值、理由和证据 ID；
- `data.excluded_candidates`：被硬约束排除或关键属性缺失的候选；
- `data.interaction`：是否需要用户补充条件；
- `missing_fields` 与 `warnings`：缺口和不可比较说明。

契约文件为 `contracts/tools/recommend-entities.schema.json` 和 `contracts/tools/recommend-entities.result.schema.json`。该工具不会写入或发布知识；澄清结论不会被猜成确定事实。

### `POST /api/v1/research/feedback`

保存会话级接受、拒绝和偏好调整。后续推荐会保留仍然有效的会话条件，同一属性以本轮新值为准，并排除用户明确拒绝的实体。反馈不会修改正式知识，也不会改变全局权重。

### `GET /api/v1/research/session-preferences/{session_id}`

读取当前已确认的会话偏好。

## 数据源与候选

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/admin/data-sources` | 数据源列表 |
| POST | `/api/v1/admin/data-sources` | 登记或更新数据源 |
| POST | `/api/v1/admin/data-sources/{watch_id}/sync` | 手动抓取、哈希、解析并生成候选 |
| GET | `/api/v1/admin/ingestion-runs` | 同步历史 |
| GET | `/api/v1/admin/ingestion-runs/{run_id}` | 单次同步详情 |
| GET | `/api/v1/admin/knowledge-candidates` | 候选列表 |
| GET | `/api/v1/admin/knowledge-candidates/{candidate_id}` | 候选和证据 |
| POST | `/api/v1/admin/knowledge-candidates/{candidate_id}/accept` | 接受为 pending_review |
| POST | `/api/v1/admin/knowledge-candidates/{candidate_id}/reject` | 拒绝候选 |

接受候选后仍需调用原发布接口：

`POST /api/v1/admin/entities/{entity_id}/publish`

当前真实抓取适配器只实现 `access_mode=html`。登记 `rss`、`api` 或 `manual` 来源时保留元数据，但手动同步会明确返回 `failed / UNSUPPORTED_ACCESS_MODE`，不会把非 HTML 内容静默当作网页解析。

## 关系与文档片段

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/knowledge/entities/{entity_id}/relations` | 已发布关系 |
| GET | `/api/v1/admin/relations` | 按状态查看关系 |
| POST | `/api/v1/admin/relations` | 创建待审核关系 |
| POST | `/api/v1/admin/relations/{relation_id}/publish` | 人工发布关系 |
| GET | `/api/v1/knowledge/chunks?query=...` | 查询已批准文档片段 |

## 未实现的兼容扩展

- `search_knowledge` 暂未增加真实向量模式；不能返回伪造的 semantic 分数。
- `search_document_chunks` 尚未注册为 Agent 工具；当前通过只读 REST `/api/v1/knowledge/chunks` 查询文档片段。
