# G02｜系统智能化升级与 Coding Agent 执行任务书

- 文档版本：v1.0
- 项目：G02｜AI 算力与大模型产业研究 Agent 系统
- 执行对象：项目负责人的个人 Coding Agent
- 执行模式：单个 Coding Agent 自主检查、自主制定方案、自主实施、自主测试
- 时间约束：明日需要进行项目展示；本任务以今晚可完成的真实、稳定、可展示成果为优先
- 依据文档：
  - 《G02｜开发接口与任务交接规范 v1.2（可执行公共契约版）》
  - 《G02｜AI 算力与大模型产业研究 Agent 系统｜项目计划书 V2.0》
- 文档性质：内部开发执行任务书，不是课程提交材料，不自动修改团队公共规范或项目计划基线

---

# 0. 给 Coding Agent 的最高优先级指令

你正在对 G02 现有系统进行一次**增量智能化升级**。你的任务不是重新设计或重写整个项目，而是在现有代码、数据结构、接口和运行方式的基础上，增加从专业知识检索走向需求理解、智能推荐和动态知识更新所必需的能力。

本任务书中的六项能力是功能目标，不代表必须创建六个独立代码目录或六个微服务。你必须先检查仓库，再将功能映射到现有模块。优先复用已有实现。

## 0.1 本次升级的产品目标

将现有系统从：

> 用户提出研究问题 → 单 Agent 规划 → 调用专业工具 → 检索知识和证据 → 比较与分析 → 输出可追溯结果

向以下方向推进：

> 系统持续获取并维护专业知识；理解用户显式和隐式需求；将需求转化为约束和偏好；从专业知识中检索候选方案；执行约束筛选、比较和排序；给出有证据、有权衡说明、可被用户修正的推荐；根据用户反馈调整当前会话中的需求和偏好。

本次升级重点解决两个相互关联的问题：

1. **理解用户：** 用户表达的初始问题不一定完整，系统需要识别缺失条件、进行必要澄清，并区分硬性约束和软性偏好。
2. **理解世界：** 专业产品、模型、软件版本、技术参数和服务信息会变化，系统需要从受控数据源发现变化、抽取知识、保留证据并更新知识索引。

本项目仍是面向 AI 算力与大模型产业的专业研究和决策支持系统，不是通用购物网站，不是通用搜索引擎，也不是自动采购、自动部署或自动投资系统。

## 0.2 本次执行范围

本次任务覆盖以下六项能力：

| 编号 | 能力模块 | 本次要求 |
|---|---|---|
| M1 | 数据源管理与动态更新 | 建立受控数据源登记、检查、采集、变化检测和更新运行记录；优先完成一条真实可运行的更新链路 |
| M2 | 文档解析与知识抽取 | 支持现有数据导入方式，并尽可能增加 PDF/HTML 等资料解析、实体/属性/关系候选抽取和证据定位 |
| M3 | 领域本体与知识关系 | 在现有 Entity/Attribute/Source/Evidence 基础上增加必要的实体关系表达，不要求引入独立图数据库 |
| M4 | 混合检索与 RAG 增强 | 在现有精确/关键词/结构化/向量检索基础上组织混合召回和可选重排序 |
| M5 | 用户需求建模与推荐决策 | 本次最重要的业务能力：需求结构化、需求澄清、候选筛选、偏好排序、推荐解释和证据返回 |
| M6 | 用户偏好与反馈 | 优先实现会话级偏好和反馈记录；长期用户画像不是本次必须完成的内容 |

## 0.3 明日展示的两个重点

本次展示重点为“两条最小真实闭环”，不是要求六个模块全部达到生产级完整度。

### 展示闭环 A：需求导向的专业推荐

至少尽可能跑通：

1. 用户提出一个不完整的算力/模型部署需求；
2. Agent 识别已知条件和缺失条件；
3. 对影响推荐结果的关键缺失条件进行澄清，或明确列出假设；
4. 将需求转为结构化硬约束和软性偏好；
5. 调用现有知识工具获取候选对象、属性和证据；
6. 使用确定性规则完成硬约束过滤；
7. 在数据和偏好足够时进行透明的排序；否则给出比较结果并说明无法可靠排序的原因；
8. 返回推荐理由、候选差异、信息缺口和证据；
9. 用户修改条件后，系统能够更新当前需求并重新评估。

### 展示闭环 B：受控的动态知识更新

至少尽可能跑通：

1. 登记一个有明确来源、允许访问的公开数据源；
2. 对该来源执行一次真实检查或同步；
3. 发现新增或变化的资料；
4. 获取并保存原始资料或可追溯快照；
5. 解析资料，形成结构化知识候选；
6. 为候选知识保留来源、原文定位和证据；
7. 进入待审核状态；
8. 经人工确认后，使用现有发布流程发布；
9. 同步更新检索索引；
10. 通过原有查询工具验证新知识可以被检索。

若时间或外部数据源条件不允许完整跑通，必须明确报告实际完成到哪一步。不得用静态假数据、硬编码运行结果或预设成功响应冒充自动更新。

## 0.4 必须保持的原项目边界

除本任务书明确提出的受控增量试验外，继续遵守 v1.2 和 V2.0 的既有边界：

1. **只使用单 Agent。** 不引入多 Agent 协作、Agent 群聊或多智能体框架。
2. **不重写现有系统。** 不因增加推荐或更新能力而替换 Vue 3 + Vite、Python + FastAPI、Pydantic、SQLite 等既有技术基线。
3. **Agent 不直接访问数据库。** Agent 只能调用注册的专业工具；工具通过 Service/Repository 访问数据库。
4. **Agent 研究工具默认只读。** 推荐工具可以读取和计算，但不得直接修改正式知识。
5. **AI 抽取不等于知识发布。** 自动采集和抽取形成的内容必须进入候选/待审核状态；正式发布仍由人工确认，沿用现有 publish/revise 规则。
6. **不做全网无边界爬取。** 仅处理登记的、允许访问的来源；尊重来源网站访问规则、速率限制和许可条件。
7. **不承诺所有数据秒级实时。** 根据来源类型采用定时检查、发布订阅、API 拉取或人工触发；准确标记发布时间、获取时间和更新时间。
8. **不编造事实。** 未找到可靠属性、价格或兼容信息时必须标记缺失；来源冲突时保留差异。
9. **不自动作出采购、投资、部署等高影响决策。** 系统提供分析和决策支持，最终由用户决定。
10. **不训练自有基础模型。** 继续使用可配置的 LLM/Embedding 服务。
11. **不引入不必要的基础设施。** 优先轻量单体和 SQLite；只有确有必要且能在今晚稳定运行时才增加依赖。
12. **不把 Mock 当真实功能。** 最终展示必须标明真实调用、预置数据、Mock 和未实现部分。

## 0.5 本任务书与旧规范的优先级

- 对于已有接口、字段、状态、错误结构、工具行为和证据规则，**《开发接口与任务交接规范 v1.2》是公共契约基线**。
- 对于项目目标、核心范围、交付边界和原有排除事项，**《项目计划书 V2.0》是原项目基线**。
- 本任务书只定义本次增量升级的新增能力和建议扩展契约。
- 新契约不得静默覆盖旧契约。若代码现状与 v1.2 不一致，先记录差异，以实际仓库为准进行兼容映射，不得盲目覆盖。
- 本任务书是项目负责人的个人开发任务，不代表其他成员已经同意将所有扩展纳入团队正式验收范围。不得擅自修改团队公共规范或宣称团队已经批准。

---

# 1. 开始执行前：仓库检查与基线确认

你没有预先获得仓库内容。必须自行检查当前工作区，不得假设仓库目录、代码实现或运行状态与文档完全一致。

## 1.1 开始前检查

至少检查：

- Git 当前分支、工作区状态、未提交修改；
- README 和启动说明；
- 前后端目录结构；
- Python、Node 版本及依赖锁定文件；
- FastAPI 应用入口和路由注册；
- Pydantic Schema；
- SQLite 初始化脚本、表结构和 Repository；
- Entity、Attribute、Source、Evidence 的实际实现；
- 现有四个专业工具及 ToolResult；
- AgentRequest、AgentResponse、Agent Service、Tool Registry；
- Embedding、关键词检索、结构化查询的实际实现；
- 前端 API client、研究工作台、比较/证据页面、知识管理页面；
- 现有测试、固定任务集、演示数据；
- `.env.example` 和模型服务配置。

先运行当前项目的启动检查和已有测试，记录基线结果。若已有测试失败，先记录，不要将原有失败归咎于本次修改。

## 1.2 形成现状映射表

在实施前形成 `docs/agent-tasks/upgrade-baseline.md`，至少包含：

| 模块 | v1.2 契约要求 | 仓库实际实现 | 缺口 | 本次处理 |
|---|---|---|---|---|
| M1 数据源更新 | 原有手动导入/审核/发布 | 检查后填写 | 检查后填写 | 新增/复用/暂缓 |
| M2 文档解析抽取 | 原有 JSON Dataset；CSV 转换可选 | 检查后填写 | 检查后填写 | 新增/复用/暂缓 |
| M3 领域关系 | Entity/Attribute/Source/Evidence | 检查后填写 | 检查后填写 | 新增/复用/暂缓 |
| M4 RAG 检索 | 原有 search_knowledge 等工具 | 检查后填写 | 检查后填写 | 新增/复用/暂缓 |
| M5 推荐决策 | 原有需求导向分析基础 | 检查后填写 | 检查后填写 | 新增/复用/暂缓 |
| M6 偏好反馈 | 原有多轮追问和约束保持 | 检查后填写 | 检查后填写 | 新增/复用/暂缓 |

不得只依据文件名判断功能存在。必须检查真实代码和实际运行结果。

## 1.3 Git 和修改保护

1. 先检查 `git status`，识别已有未提交修改。
2. 不得覆盖、清理或回滚他人/用户已有修改。
3. 若仓库已有分支和 PR 规范，遵循现有规范；如需新分支，使用清晰的 feature 分支名。
4. 不执行 `git reset --hard`、强制覆盖、批量删除或其他破坏性操作。
5. 未经明确要求，不强制推送、不改写提交历史。
6. 先保存基线测试结果，再实施增量修改。

## 1.4 自主执行方式

本任务授权你在检查后自主制定最小实施计划并连续执行，不需要每完成一个小步骤都等待确认。

但遇到以下情况必须暂停受影响的操作并报告：

- 需要破坏或重命名公共接口；
- 需要删除或重写现有数据；
- 需要改变已发布知识的语义或状态；
- 需要提交密钥、凭证或访问受限数据；
- 需要新增高成本、不可逆或无法在本地验证的外部服务；
- 发现原有接口文档与代码差异会导致明显兼容风险；
- 无法判断某个关键字段或业务指标的含义。

其他低风险、可逆的实现细节可以自主选择，并记录理由。

---

# 2. 原有系统基线：必须保留的技术、模块和契约

## 2.1 原有技术基线

| 层次 | 原有方案 | 本次约束 |
|---|---|---|
| 前端 | Vue 3 + Vite | 沿用；只增加必要展示与交互 |
| 后端 | Python + FastAPI | 沿用轻量单体；不拆微服务 |
| 数据校验 | Pydantic | 沿用；新增字段必须有 Schema 校验 |
| 数据库 | SQLite | 优先增量扩表和迁移 |
| 检索 | 关键词/结构化查询；可选 Embedding + NumPy | 在现有能力上增加混合检索 |
| Agent | 单 Agent + 受控工具调用 | 沿用一个 Agent 和工具白名单 |
| 模型服务 | 可配置 LLM API / 本地兼容服务 | 沿用统一适配层 |
| 测试 | pytest；必要时 Playwright | 扩充回归和新功能测试 |
| 后端端口 | 8000 | 沿用 |
| 前端端口 | 5173 | 沿用 |
| 数据库文件 | `data/g02.db` | 以仓库实际配置为准，不盲目覆盖 |

## 2.2 原有 REST API：保持兼容

以下为 v1.2 已定义的接口。先检查仓库实际路径和实现；存在时直接沿用，不得重复创建另一套功能相同的接口。

| 方法 | 路径 | 原有用途 | 本次处理 |
|---|---|---|---|
| GET | `/api/v1/health` | 健康检查 | 保留 |
| POST | `/api/v1/research/run` | 提交研究任务 | 保留；AgentRequest 仅增量增加可选字段 |
| GET | `/api/v1/knowledge/entities` | 搜索/分页查询已发布知识 | 保留；必要时增加可选过滤参数 |
| GET | `/api/v1/knowledge/entities/{entity_id}` | 查看实体及属性 | 保留；必要时增加关系摘要 |
| GET | `/api/v1/evidence/{evidence_id}` | 查看证据和来源 | 保留 |
| POST | `/api/v1/admin/import/preview` | 导入预览和字段校验 | 保留 |
| POST | `/api/v1/admin/import/commit` | 确认导入，进入待审核状态 | 保留 |
| POST | `/api/v1/admin/entities/{entity_id}/publish` | 人工审核后发布 | 保留 |
| POST | `/api/v1/admin/entities/{entity_id}/revise` | 修订并保留版本 | 保留 |

统一 API 约定：

- 前缀 `/api/v1`；
- JSON 字段使用 `snake_case`；
- 成功返回 `{ "ok": true, "data": ..., "request_id": "..." }`；
- 失败返回 `{ "ok": false, "error": { "code": "...", "message": "...", "details": [] }, "request_id": "..." }`；
- 时间使用带时区 ISO 8601；
- 新增字段优先为 optional；
- 不得静默删除、重命名或改变旧字段语义。

## 2.3 原有知识数据 Schema：保持核心字段

原有核心对象：

### Entity

- `entity_id`
- `entity_type`：`industry` / `product` / `technology`
- `name`
- `normalized_name`
- `aliases`
- `category`
- `description`
- `status`：`draft` / `pending_review` / `published` / `archived`
- `version`
- `created_at`
- `updated_at`

### Attribute

- `attribute_id`
- `entity_id`
- `key`
- `display_name`
- `value`
- `normalized_value`
- `unit`
- `comparison_key`
- `value_type`
- `evidence_ids`
- `notes`

冻结规则：`comparison_key` 一期必须与 `key` 相同。不同来源的指标定义或统计口径不一致时，不能因为键名相同就直接比较。

### Source

- `source_id`
- `title`
- `publisher`
- `url`
- `source_type`
- `published_at`
- `accessed_at`
- `source_version`
- `notes`

### Evidence

- `evidence_id`
- `source_id`
- `entity_id`
- `attribute_id`
- `locator`
- `quote`
- `captured_at`
- `source_version`
- `notes`

原有状态和发布规则必须保留：

- Agent 正式查询只返回 `published` 数据。
- `draft` 和 `pending_review` 不进入正式检索。
- 正式发布由人工触发。
- 修订保留版本，不能无痕覆盖。
- 每个关键事实必须能从 Evidence 追溯到 Source 和具体定位。
- 缺失属性不得填 0；未知值不得伪装为已验证事实。

## 2.4 原有 ToolResult：保持统一

所有专业工具继续返回：

```json
{
  "ok": true,
  "tool_name": "search_knowledge",
  "data": {},
  "evidence_ids": [],
  "missing_fields": [],
  "warnings": [],
  "error": null
}
```

失败时：

```json
{
  "ok": false,
  "tool_name": "get_entity",
  "data": null,
  "evidence_ids": [],
  "missing_fields": [],
  "warnings": [],
  "error": {
    "code": "ENTITY_NOT_FOUND",
    "message": "Entity was not found.",
    "retryable": false
  }
}
```

原有四个工具必须保留：

1. `search_knowledge`
2. `get_entity`
3. `get_evidence`
4. `compare_entities`

其原有必需参数和语义不得破坏。新增检索参数和新工具见后文。

## 2.5 原有 AgentRequest：保持旧请求可用

原有请求：

```json
{
  "query": "比较 H100、H200 和 B200 在大模型推理部署中的差异。",
  "conversation_history": [
    {"role": "user", "content": "我主要关注推理部署。"}
  ],
  "constraints": {
    "focus": ["memory", "bandwidth", "interconnect", "software_ecosystem"],
    "deployment_context": "large_model_inference",
    "must_include_evidence": true
  }
}
```

本次不得要求旧客户端必须提供新增字段。所有新增请求字段必须 optional，并提供默认行为。

## 2.6 原有 AgentResponse：保留旧字段

原有成功/部分成功结果至少包含：

- `task_id`
- `status`：`completed` / `partial` / `failed`
- `query`
- `summary`
- `plan`
- `steps`
- `sections`
- `comparison`
- `citations`
- `missing_information`
- `warnings`
- `error`

本次只允许增加可选扩展对象，不得删除旧字段或改变原有字段类型。前端必须能够继续展示旧 AgentResponse。

---

# 3. M1：数据源管理与动态更新

## 3.1 目标

建立受控的数据源监测和增量更新能力，减少人工每天搜索、下载、整理资料的工作。

本次不做全网爬取。先支持少量明确登记、允许访问、具有稳定访问方式的官方或可信来源。

## 3.2 建议的数据源类型

- `official_web_page`：厂商官方网页；
- `official_document`：官方 PDF/技术文档；
- `release_feed`：官方发布记录/RSS；
- `api`：公开 API；
- `manual_upload`：人工提供的本地文件。

每个数据源必须有：

- 来源名称；
- 来源 URL 或本地文件标识；
- 来源类型；
- 发布机构；
- 访问方式；
- 检查频率；
- 是否启用；
- 可信度/审核等级；
- 最近检查时间；
- 最近成功时间；
- 最近内容指纹或版本标识；
- 错误和访问限制记录。

不得将访问密钥明文存入 SQLite 或提交 Git。需要认证时使用环境变量或现有安全配置。

## 3.3 新增数据结构建议

### DataSourceWatch

用于描述“需要持续监测的数据源”，与原有 Source（已获取资料的来源记录）区分。

| 字段 | 类型 | 说明 |
|---|---|---|
| `watch_id` | string | 监测配置 ID |
| `name` | string | 来源名称 |
| `source_type` | enum | official_web_page/official_document/release_feed/api/manual_upload |
| `url` | string/null | 监测入口 |
| `access_mode` | enum | rss/api/html/manual |
| `poll_interval_minutes` | integer/null | 检查间隔；manual 可为空 |
| `enabled` | boolean | 是否启用 |
| `trust_level` | enum/string | 来源可信等级，定义必须有说明 |
| `last_checked_at` | datetime/null | 最近检查时间 |
| `last_success_at` | datetime/null | 最近成功时间 |
| `last_content_hash` | string/null | 最近内容指纹 |
| `etag` | string/null | HTTP ETag（如适用） |
| `last_modified` | string/null | HTTP Last-Modified（如适用） |
| `created_at` | datetime | 创建时间 |
| `updated_at` | datetime | 更新时间 |

### DocumentSnapshot

| 字段 | 类型 | 说明 |
|---|---|---|
| `document_id` | string | 文档快照 ID |
| `watch_id` | string/null | 对应监测配置 |
| `source_id` | string | 对应原有 Source |
| `title` | string | 文档标题 |
| `url` | string/null | 文档地址 |
| `published_at` | datetime/null | 原文发布时间 |
| `fetched_at` | datetime | 本次获取时间 |
| `content_hash` | string | 内容指纹 |
| `source_version` | string/null | 来源版本 |
| `raw_content_path` | string/null | 原始内容存储位置 |
| `parse_status` | enum | pending/succeeded/failed |
| `created_at` | datetime | 创建时间 |

### IngestionRun

| 字段 | 类型 | 说明 |
|---|---|---|
| `run_id` | string | 更新任务 ID |
| `watch_id` | string | 数据源 ID |
| `status` | enum | queued/running/completed/partial/failed |
| `discovered_count` | integer | 发现资料数 |
| `fetched_count` | integer | 获取资料数 |
| `changed_count` | integer | 发生变化的资料数 |
| `parsed_count` | integer | 解析成功数 |
| `candidate_count` | integer | 生成知识候选数 |
| `error_count` | integer | 错误数 |
| `started_at` | datetime | 开始时间 |
| `finished_at` | datetime/null | 结束时间 |
| `summary` | string/null | 执行摘要 |

## 3.4 更新流程

```text
DataSourceWatch
      │
      ▼
定时检查 / 手动触发
      │
      ▼
发现新资料或版本变化
      │
      ▼
下载/获取原始资料
      │
      ▼
保存 DocumentSnapshot + Source
      │
      ▼
交给 M2 文档解析与知识抽取
      │
      ▼
形成 KnowledgeCandidate
      │
      ▼
人工审核与确认
      │
      ▼
复用现有发布/修订接口
      │
      ▼
更新结构化查询和 RAG 索引
```

## 3.5 新增 REST API 建议

以下均为**新增候选接口**。实施前先检查仓库是否已有等价接口；若已有，沿用现有接口，不要重复创建。

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/v1/admin/data-sources` | 查询已登记的数据源 |
| `POST` | `/api/v1/admin/data-sources` | 登记或更新数据源 |
| `POST` | `/api/v1/admin/data-sources/{watch_id}/sync` | 对指定来源执行一次检查/同步 |
| `GET` | `/api/v1/admin/ingestion-runs/{run_id}` | 查询更新任务状态和结果 |
| `GET` | `/api/v1/admin/ingestion-runs` | 分页查看更新历史 |

登记请求建议：

```json
{
  "name": "Official GPU Product Documentation",
  "source_type": "official_web_page",
  "url": "https://example.com/official-page",
  "access_mode": "html",
  "poll_interval_minutes": 1440,
  "enabled": true,
  "trust_level": "official"
}
```

同步请求可以为空对象：

```json
{}
```

同步响应建议：

```json
{
  "ok": true,
  "data": {
    "run_id": "run_xxx",
    "status": "completed",
    "discovered_count": 3,
    "fetched_count": 2,
    "changed_count": 1,
    "parsed_count": 1,
    "candidate_count": 4,
    "error_count": 0
  },
  "request_id": "req_xxx"
}
```

运行状态查询至少返回：

- `run_id`
- `watch_id`
- `status`
- 各阶段计数
- `started_at`
- `finished_at`
- `summary`
- `errors`

约束：

- 如果无法访问外部来源，应返回明确失败/部分成功，不能伪造更新。
- 内容指纹未变化时，不应重复生成同一文档和知识候选。
- 需要记录获取时间与来源版本。
- 本次可以先采用手动触发同步；定时调度若无法稳定实现，作为后续增强。
- 定时任务不得在开发环境中无限重复运行或造成访问过载。

---

# 4. M2：文档解析与知识抽取

## 4.1 目标

把获取的原始资料转化为有结构、有来源、有证据定位的知识候选。

M1 负责发现和获取资料；M2 负责解析和抽取；M3 负责表达实体与关系；原有知识治理流程负责审核和发布。

## 4.2 支持范围

按优先级：

1. JSON Dataset：必须兼容原有正式导入契约。
2. CSV：如已有转换器则复用；统一转换成 JSON Dataset，不另建数据库写入路径。
3. HTML：优先解析标题、正文、表格和链接。
4. PDF：尽可能支持文本型 PDF；扫描件 OCR 不作为今晚的强制要求。
5. API/RSS：若 M1 已能获取结构化内容，直接进入统一抽取流程。

不要为了覆盖所有格式而引入复杂 OCR、浏览器自动化或大型解析服务。

## 4.3 DocumentChunk 建议

若现有 RAG 需要保存文档片段，增加：

| 字段 | 类型 | 说明 |
|---|---|---|
| `chunk_id` | string | 片段 ID |
| `document_id` | string | 所属文档 |
| `chunk_index` | integer | 文档内顺序 |
| `text` | string | 片段文本 |
| `locator` | string | 页码、章节、标题、表格或段落定位 |
| `token_count` | integer/null | 片段长度估计 |
| `content_hash` | string | 片段指纹 |
| `embedding_ref` | string/null | 向量索引引用；若沿用 NumPy，可为内部索引键 |
| `created_at` | datetime | 创建时间 |

片段必须保留 `document_id` 和 `locator`，以便返回证据。不能只保存孤立文本。

## 4.4 KnowledgeCandidate 建议

AI 抽取结果先保存为候选，不直接写入 published 数据。

| 字段 | 类型 | 说明 |
|---|---|---|
| `candidate_id` | string | 候选 ID |
| `document_id` | string | 来源文档 |
| `candidate_type` | enum | entity/attribute/relation/revision |
| `target_entity_id` | string/null | 关联现有实体（若能匹配） |
| `payload` | JSON | 候选字段内容 |
| `evidence_ids` | string[] | 支撑候选的证据 |
| `confidence` | number/null | 仅在实际有定义的模型/规则输出时记录；不能伪造 |
| `review_status` | enum | pending/accepted/rejected |
| `warnings` | string[] | 冲突、歧义、单位不明等 |
| `created_at` | datetime | 创建时间 |
| `reviewed_at` | datetime/null | 审核时间 |
| `reviewed_by` | string/null | 审核人 |

## 4.5 抽取要求

AI 抽取时必须：

- 识别实体名称、别名、类别；
- 识别属性、数值、单位和适用条件；
- 识别关系及关系方向；
- 为每个候选事实记录原文证据；
- 尽可能记录页码、章节、表格或网页定位；
- 保留原始表达，不用标准化值覆盖原始值；
- 无法判断实体是否相同，不得强行合并；
- 无法判断单位或指标口径，不得自动换算；
- 发现与现有知识冲突时，生成冲突警告，不覆盖旧值。

## 4.6 候选审核 API 建议

先检查是否能复用原有 import preview/commit 和 publish/revise。若确有必要，新增：

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/v1/admin/knowledge-candidates` | 查询待审核候选 |
| `GET` | `/api/v1/admin/knowledge-candidates/{candidate_id}` | 查看候选及原文证据 |
| `POST` | `/api/v1/admin/knowledge-candidates/{candidate_id}/accept` | 将候选转换为 draft/pending_review 知识 |
| `POST` | `/api/v1/admin/knowledge-candidates/{candidate_id}/reject` | 拒绝候选并记录原因 |

接受候选不等于发布。被接受的候选应进入原有 `pending_review` 或 `draft` 状态，最终仍通过现有人工发布流程。

---

# 5. M3：领域本体与知识关系

## 5.1 目标

让系统能够表达“对象有什么属性”以及“对象之间有什么关系”，为跨对象查询、兼容性判断和推荐提供基础。

不要把“建立知识图谱”理解为必须立即部署图数据库。优先在 SQLite 中增量实现关系表和受控谓词。

## 5.2 EntityRelation 建议

| 字段 | 类型 | 说明 |
|---|---|---|
| `relation_id` | string | 稳定关系 ID |
| `subject_entity_id` | string | 主体实体 |
| `predicate` | string | 受控关系类型 |
| `object_entity_id` | string | 客体实体 |
| `qualifiers` | JSON/null | 关系适用条件，如版本、场景 |
| `evidence_ids` | string[] | 支撑该关系的证据 |
| `status` | enum | draft/pending_review/published/archived |
| `version` | integer | 关系版本 |
| `created_at` | datetime | 创建时间 |
| `updated_at` | datetime | 更新时间 |

关系类型必须先由现有数据需求确定，不要一次性设计庞大本体。可从以下候选开始：

- `belongs_to`：属于某产品系列/类别；
- `supports`：支持某技术/框架；
- `compatible_with`：兼容某软件/硬件；
- `contains`：平台包含某组件；
- `requires`：某模型/工作负载需要某资源；
- `suitable_for`：适用于某工作负载；
- `produced_by`：由某机构生产或提供。

上述谓词仅为建议，必须根据真实知识样本核实其方向和语义。

## 5.3 关系规则

1. 每条关系必须能追溯到 Evidence。
2. 关系必须有明确方向，不能把 `supports` 和 `supported_by` 混用。
3. 有版本、驱动、框架或平台条件时，必须保留 qualifiers。
4. 不同版本的兼容关系不能无条件合并。
5. 只有 `published` 关系能进入 Agent 正式查询。
6. 暂时无法建模的复杂关系，保留为文档证据，不强行结构化。

## 5.4 关系查询

优先在现有 `get_entity` 或 `search_knowledge` 中增加可选的关系返回能力，例如：

- `include_relations=false`（默认保持旧行为）；
- `relation_types=[]`；
- `relation_depth=1`（仅在确有需要且有调用上限时使用）。

若增加关系工具，命名和 Schema 必须在 OpenAPI、Pydantic 和工具注册表中保持一致。不要为了演示建立无法验证的多跳推理。

---

# 6. M4：混合检索与 RAG 增强

## 6.1 目标

解决单一语义相似度无法可靠处理精确型号、数值约束、属性筛选和复杂技术文档的问题。

## 6.2 检索分工

| 检索方式 | 适用场景 | 示例 |
|---|---|---|
| 精确匹配 | 型号、产品名、版本、缩写 | H100 SXM |
| 关键词检索 | 技术术语和文档文本 | NVLink、CUDA Graph |
| 向量检索 | 自然语言语义相似 | “适合低成本推理的方案” |
| 结构化检索 | 属性过滤和比较 | 显存 ≥ 80GB |
| 关系检索 | 对象之间的已知关系 | 某 GPU 支持哪些框架 |

这些方式不是互相替代。应根据查询类型选择一种或多种方式，合并候选、去重并保留命中来源。

## 6.3 混合检索流程

```text
用户查询
   │
   ▼
识别查询类型与约束
   │
   ├── 型号/名称 ──► 精确匹配
   ├── 技术术语 ───► 关键词检索
   ├── 自然语言 ───► 向量检索
   ├── 数值条件 ───► 结构化过滤
   └── 关系问题 ───► 关系查询
                 │
                 ▼
             候选合并/去重
                 │
                 ▼
             可选重排序
                 │
                 ▼
          返回实体、片段和证据
```

## 6.4 对原 `search_knowledge` 的兼容扩展

原有参数必须继续有效：

```json
{
  "query": "H100",
  "entity_types": ["product", "technology"],
  "limit": 10
}
```

可增加以下 optional 参数：

```json
{
  "query": "适合低成本推理部署的 GPU",
  "entity_types": ["product"],
  "limit": 10,
  "search_modes": ["exact", "keyword", "vector", "structured"],
  "filters": {
    "category": ["GPU"],
    "attributes": [
      {
        "key": "memory_capacity_gb",
        "operator": "gte",
        "value": 80,
        "unit": "GB"
      }
    ]
  },
  "include_document_chunks": true,
  "include_relations": false
}
```

约束：

- 旧请求不带新参数时，必须按旧行为正常工作。
- `search_modes` 中未实现的方式不得伪装成已执行。
- 结构化过滤必须使用已定义的属性键和单位。
- 向量相似度分数只有真实计算时才能返回。
- 多路召回结果必须保留 `matched_by` 或等价信息。
- 只检索 published 知识和已批准文档。
- 重排序可以作为可选阶段；不得为了重排序引入无法稳定运行的大模型或外部服务。

## 6.5 文档片段检索工具（可选新增）

如当前 `search_knowledge` 无法合理检索长文档片段，可新增：

`search_document_chunks`

输入建议：

```json
{
  "query": "CUDA Graph 对推理延迟有什么影响？",
  "entity_ids": [],
  "source_types": ["official_doc"],
  "limit": 10
}
```

返回必须沿用 ToolResult，并在 `data.items[]` 中提供：

- `chunk_id`
- `document_id`
- `text`
- `locator`
- `source_id`
- `source_title`
- `source_version`
- `evidence_ids`
- `matched_by`

若当前系统已有等价文档检索工具，直接复用，不得重复建设。

---

# 7. M5：用户需求建模与推荐决策

## 7.1 目标

本次产品智能化升级的核心。

系统不能仅凭 LLM 对候选产品写一段推荐文案。推荐必须建立在结构化需求、真实知识、明确约束和可解释比较之上。

## 7.2 需求模型

把用户需求分为：

### A. 目标 Goal

用户想完成什么任务，例如：

- 为某模型选择推理部署算力；
- 比较不同 GPU；
- 选择适合某工作负载的计算平台；
- 在预算约束下寻找可行方案。

### B. 硬性约束 Hard Constraints

不满足就不能进入合格候选集的条件，例如：

- 显存至少达到某值；
- 必须兼容指定框架；
- 采购预算不得超过指定范围；
- 必须支持某种部署环境。

### C. 软性偏好 Soft Preferences

可以权衡、但不一定必须满足的因素，例如：

- 尽量便宜；
- 更低功耗；
- 更高吞吐；
- 更低延迟；
- 更成熟的软件生态。

### D. 未知条件 Unknowns

目前缺少、且可能影响推荐结论的信息，例如：

- 预算未说明；
- 并发规模未知；
- 模型规模或量化方式未知；
- 现有硬件环境未知。

## 7.3 需求澄清规则

1. 识别哪些未知条件会改变候选集或排序。
2. 优先询问影响最大的缺失条件，不要一次性抛出大量问题。
3. 用户未回答时，不得擅自把未知条件当成确定值。
4. 可以提供不同条件下的候选分支，但必须明确假设。
5. 用户修改某一项约束时，保留其他仍然有效的约束。
6. 将需求模型以可读摘要展示给用户，允许用户纠正。

例如：

用户：“我想部署一个大模型，推荐一套便宜的算力方案。”

合理行为：

- 识别任务是推理部署还是训练尚未明确；
- 识别“便宜”是成本偏好，但预算边界未知；
- 询问模型规模/工作负载和预算范围中最关键的一项；
- 不直接推荐价格最高或最热门的 GPU；
- 若数据中没有可靠价格，不得假装算出了最低总成本。

## 7.4 需求结构 Schema

建议新增 `RecommendationContext`，作为 AgentRequest 的 optional 字段：

```json
{
  "target_entity_type": "product",
  "goal": "为指定模型选择推理部署算力",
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
      "attribute_key": "price_usd",
      "direction": "minimize",
      "importance": 5,
      "unit": "USD"
    },
    {
      "attribute_key": "performance",
      "direction": "maximize",
      "importance": 3,
      "unit": null
    }
  ],
  "ask_if_underspecified": true
}
```

字段约束：

- `target_entity_type` 使用已有实体类型或经过确认的扩展枚举。
- `goal` 是用户目标摘要。
- `hard_constraints` 使用明确属性键、操作符、值和单位。
- 操作符建议：`eq`、`ne`、`gt`、`gte`、`lt`、`lte`、`in`、`contains`。
- `soft_preferences.direction`：`minimize`、`maximize`、`target`、`prefer`。
- `importance` 可选，范围 1–5；只有实际获得用户输入或明确配置时才能使用。
- 未知信息单独保存，不得伪造为约束值。
- 所有新增字段均 optional；旧 AgentRequest 必须继续有效。

## 7.5 推荐决策流程

```text
自然语言需求
      │
      ▼
意图与目标识别
      │
      ▼
需求结构化
      │
      ├── 关键条件缺失 ──► 澄清问题 ──► 更新需求
      │
      ▼
调用知识检索工具
      │
      ▼
生成候选实体集合
      │
      ▼
硬性约束过滤
      │
      ├── 无合格候选 ──► 解释无匹配原因
      │
      ▼
软性偏好比较
      │
      ├── 权重/属性不足 ──► 展示权衡，不伪造分数
      │
      ▼
排序与推荐解释
      │
      ▼
证据、未知项和限制说明
      │
      ▼
用户反馈/修改条件
```

## 7.6 排序规则

必须先做硬约束过滤，再做软偏好排序。

### 硬约束

- 使用结构化属性和明确单位比较。
- 不满足硬约束的候选标记为 `excluded`，并说明违反的条件。
- 关键属性缺失的候选标记为 `uncertain`，不能假装满足。
- 不可直接比较的单位或口径必须 warning。

### 软偏好

- 用户明确给出重要性时，按透明规则排序。
- 如果使用加权评分，必须说明各维度权重、归一化方法和实际参与计算的属性。
- 如果没有可靠权重，不得编造一个看似精确的综合分数。
- 可以按用户明确的优先顺序排序，或展示多维权衡表。
- 缺失值不能当成 0；缺失数据应标记为 unknown，并影响推荐置信度或结论范围。
- 排名不是客观真理，必须能解释其依据。

### 推荐解释

每个候选至少应说明：

- 满足哪些硬约束；
- 哪些软偏好表现较好；
- 与其他候选相比的优势；
- 牺牲或不足之处；
- 哪些关键数据缺失；
- 证据 ID 和来源；
- 排序采用的实际规则。

## 7.7 新增推荐工具 `recommend_entities`

推荐逻辑应尽量独立于 LLM 自由文本生成。优先实现确定性、可测试的筛选和排序函数，再由 Agent 组织解释。

输入建议：

```json
{
  "target_entity_type": "product",
  "goal": "为大模型推理选择成本优先的算力方案",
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
      "attribute_key": "price_usd",
      "direction": "minimize",
      "importance": 5,
      "unit": "USD"
    }
  ],
  "candidate_limit": 10
}
```

返回沿用 ToolResult：

```json
{
  "ok": true,
  "tool_name": "recommend_entities",
  "data": {
    "candidate_count": 3,
    "ranking_method": "rule_based",
    "candidates": [
      {
        "rank": 1,
        "entity_id": "product-example-001",
        "name": "Example Product",
        "eligibility": "eligible",
        "matched_constraints": ["memory_capacity_gb >= 80 GB"],
        "violated_constraints": [],
        "unknown_constraints": [],
        "preference_summary": [
          {
            "attribute_key": "price_usd",
            "direction": "minimize",
            "value": null,
            "status": "missing"
          }
        ],
        "score": null,
        "evidence_ids": ["evidence-example-001"],
        "reason": "满足已验证的显存约束；价格信息缺失，暂不能判断成本优势。"
      }
    ],
    "excluded_candidates": [],
    "warnings": ["当前知识库缺少可靠价格数据，不能得出最低成本结论。"]
  },
  "evidence_ids": ["evidence-example-001"],
  "missing_fields": [],
  "warnings": ["当前知识库缺少可靠价格数据，不能得出最低成本结论。"],
  "error": null
}
```

上述 JSON 仅为字段结构示例，`Example Product` 和示例证据 ID 不是真实知识，不能用于正式推荐或演示。

工具约束：

- 只查询 published 知识。
- 参数先经过 Pydantic 校验。
- 过滤和排序必须可重复测试。
- 不允许模型自行编造候选属性。
- 工具不得写入或发布知识。
- 不得把没有证据的属性作为确定事实。
- 工具执行失败时返回标准 ToolResult error。

## 7.8 AgentResponse 的增量扩展

保留原 AgentResponse 全部字段，增加 optional 的 `interaction` 和 `recommendation`：

```json
{
  "task_id": "task_xxx",
  "status": "partial",
  "query": "为大模型推理选择成本优先的算力方案",
  "summary": "当前需求仍缺少预算边界，以下为初步候选。",
  "plan": [],
  "steps": [],
  "sections": [],
  "comparison": {
    "columns": [],
    "rows": []
  },
  "citations": [],
  "missing_information": [],
  "warnings": [],
  "error": null,
  "interaction": {
    "state": "awaiting_clarification",
    "questions": [
      {
        "question_id": "q_budget",
        "question": "你希望控制在什么预算范围？",
        "reason": "预算会显著改变候选方案和成本排序。"
      }
    ]
  },
  "recommendation": {
    "status": "needs_clarification",
    "target_entity_type": "product",
    "normalized_requirements": {
      "goal": "大模型推理部署",
      "hard_constraints": [],
      "soft_preferences": [
        {
          "attribute_key": "price_usd",
          "direction": "minimize",
          "importance": null
        }
      ],
      "unknowns": ["budget_range"]
    },
    "ranking_method": "none",
    "candidates": [],
    "excluded_candidates": [],
    "explanation": "预算尚未明确，暂不生成确定排名。",
    "evidence_ids": []
  }
}
```

`interaction.state` 建议值：

- `ready`
- `awaiting_clarification`

`recommendation.status` 建议值：

- `needs_clarification`
- `ranked`
- `no_match`
- `insufficient_data`
- `partial`

注意：

- 外层 `status` 仍使用旧枚举 `completed/partial/failed`，不增加会破坏旧客户端的新状态。
- `interaction`、`recommendation` 为 optional；普通研究任务可不返回。
- 需要澄清时，外层可以返回 `partial`，同时明确尚未形成最终推荐。
- 前端未升级时仍能读取旧字段；升级后才展示新对象。
- `score` 仅在真实计算时返回；没有可解释的计算依据时为 null。
- 不能把 LLM 的自由文本解释当作实际排序算法。

---

# 8. M6：用户偏好与反馈

## 8.1 本次优先实现会话级偏好

当前项目没有明确的用户身份、账号和权限系统。不要为了长期用户画像临时开发复杂用户体系。

本次先实现：

- 当前会话中已明确的偏好；
- 用户本轮修改的约束；
- 用户接受/拒绝推荐的反馈；
- 用户明确说明的偏好变化；
- 将反馈应用到当前会话后续推荐。

长期偏好可以作为后续扩展，不能把一次选择永久推断成用户画像。

## 8.2 可选 SessionPreference 结构

| 字段 | 类型 | 说明 |
|---|---|---|
| `session_id` | string | 会话 ID |
| `preferences` | JSON | 当前会话偏好 |
| `updated_at` | datetime | 更新时间 |
| `source` | enum | explicit_user_input/inferred_pending_confirmation |
| `confirmed` | boolean | 是否经过用户确认 |

未经用户确认的推断偏好必须标记为 inferred，不得与用户明确表达混淆。

## 8.3 RecommendationFeedback 结构

| 字段 | 类型 | 说明 |
|---|---|---|
| `feedback_id` | string | 反馈 ID |
| `task_id` | string | 对应推荐任务 |
| `session_id` | string/null | 会话 ID |
| `feedback_type` | enum | accept/reject/modify_constraints/other |
| `selected_entity_ids` | string[] | 用户接受的候选 |
| `rejected_entity_ids` | string[] | 用户拒绝的候选 |
| `preference_updates` | JSON/null | 用户明确修改的偏好 |
| `comment` | string/null | 用户说明 |
| `created_at` | datetime | 时间 |

## 8.4 新增反馈 API 建议

`POST /api/v1/research/feedback`

请求：

```json
{
  "task_id": "task_xxx",
  "session_id": "session_xxx",
  "feedback_type": "modify_constraints",
  "selected_entity_ids": [],
  "rejected_entity_ids": ["product-example-002"],
  "preference_updates": {
    "price_priority": "high",
    "performance_priority": "moderate"
  },
  "comment": "我更重视价格，性能够用即可。"
}
```

响应：

```json
{
  "ok": true,
  "data": {
    "feedback_id": "feedback_xxx",
    "stored": true,
    "preference_scope": "session"
  },
  "request_id": "req_xxx"
}
```

约束：

- 不存在用户身份系统时，只实现会话级记录。
- 反馈必须对应真实 task_id。
- 用户明确表达和系统推断分开保存。
- 反馈不能自动改变全局推荐规则。
- 反馈不能自动修改正式知识。
- 若持久化会话状态会造成明显架构改动，可先在当前会话上下文中实现最小反馈闭环，并如实标记。

---

# 9. 六项能力之间的依赖关系

不要将六个模块当作六项互不相关的功能。它们构成一条知识生产和使用链路。

```text
M1 数据源管理与动态更新
          │
          ▼
M2 文档解析与知识抽取
          │
          ▼
M3 领域实体、属性与关系
          │
          ▼
知识治理：审核、发布、版本管理
          │
          ▼
M4 混合检索与 RAG
          │
          ▼
M5 用户需求建模与推荐决策
          │
          ▼
M6 用户反馈与偏好调整
          │
          └──────────► 影响下一轮需求理解与推荐
```

其中：

- M1/M2 解决知识如何持续进入系统；
- M3 解决知识如何结构化表达；
- M4 解决知识如何被准确找到；
- M5 解决知识如何结合用户需求用于决策；
- M6 解决系统如何根据用户反馈调整当前会话中的需求和偏好。

Agent 是贯穿这些能力的编排入口，但不应将所有逻辑都塞进 Agent Prompt。数据校验、约束过滤、单位比较、候选排序和版本检查应尽可能由确定性服务实现。

---

# 10. 前端、后端和公共接口修改边界

## 10.1 前端：沿用现有页面

不重写 Vue 应用。优先在现有研究工作台和比较/证据页面增加：

1. 需求摘要卡片；
2. 硬约束/软偏好展示；
3. Agent 澄清问题及用户回答；
4. 候选方案比较和排序；
5. 推荐理由、未知项和证据；
6. 用户接受/拒绝/修改条件的反馈入口；
7. 数据更新时间和知识来源状态的展示。

知识管理页面可以增加：

- 数据源列表；
- 最近同步时间；
- 手动同步按钮；
- 更新运行记录；
- 待审核知识候选列表；
- 候选接受/拒绝；
- 复用现有发布操作。

如果明天来不及做完整页面，可以先在现有页面中用最少的组件展示核心字段；不能为了界面完整而硬编码结果。

## 10.2 后端：沿用 FastAPI 轻量单体

新增能力优先放在现有服务分层中：

- `api`：REST 路由；
- `schemas`：Pydantic 请求/响应模型；
- `services`：数据源、解析、需求、推荐、反馈等业务逻辑；
- `repositories`：SQLite 读写；
- `tools`：Agent 可调用的受控工具；
- `agent`：单 Agent 的任务编排。

不要将数据采集、推荐排序、知识抽取等所有逻辑堆进一个 Agent Service 文件。

## 10.3 API 兼容规则

1. 原有路径、必需字段、返回字段和错误语义保持不变。
2. 新增请求字段优先 optional。
3. 新增响应对象优先 optional。
4. 不得把原有 `completed/partial/failed` 改成另一套外层状态。
5. 新工具通过注册表增加，不删除原四个工具。
6. 新增接口必须同步更新 OpenAPI 和 API 文档。
7. 前端必须兼容旧响应和新增响应。
8. 若发现无法兼容，先采用适配层，不直接破坏原接口。

---

# 11. 建议的代码模块映射

以下只是建议映射，不是要求创建完全相同的文件。先检查仓库已有目录，复用已有实现。

```text
backend/app/
├── api/v1/
│   ├── research.py                 # 保留原研究接口
│   ├── knowledge.py                # 保留原知识接口
│   ├── evidence.py                 # 保留原证据接口
│   ├── admin.py                    # 保留原导入/审核/发布接口
│   ├── data_sources.py              # M1：数据源和同步记录（必要时新增）
│   └── feedback.py                  # M6：反馈接口（必要时新增）
├── schemas/
│   ├── knowledge.py                 # 原知识 Schema 增量扩展
│   ├── agent.py                     # AgentRequest/Response 增量扩展
│   ├── recommendation.py             # M5：需求与推荐 Schema（必要时新增）
│   ├── ingestion.py                  # M1/M2：更新任务和候选 Schema
│   └── feedback.py                   # M6：反馈 Schema
├── db/
│   ├── models.py                     # 增量增加关系、文档、候选、反馈表
│   └── repositories/
├── services/
│   ├── knowledge_service.py          # 原知识服务
│   ├── import_service.py             # 原导入服务
│   ├── ingestion_service.py          # M1/M2
│   ├── document_parser.py             # M2
│   ├── extraction_service.py          # M2
│   ├── relation_service.py            # M3
│   ├── retrieval_service.py           # M4
│   ├── recommendation_service.py      # M5
│   └── preference_service.py          # M6
├── tools/
│   ├── search_knowledge.py            # 原工具，增量增强
│   ├── get_entity.py                  # 原工具，必要时增加关系返回
│   ├── get_evidence.py                # 原工具，保留
│   ├── compare_entities.py            # 原工具，保留
│   ├── search_document_chunks.py      # M4，必要时新增
│   └── recommend_entities.py          # M5，新增推荐工具
└── agent/
    ├── service.py                     # 原单 Agent 入口
    ├── planner.py                     # 需求理解和研究规划
    ├── executor.py                    # 受控工具调用
    └── result_builder.py              # 原结果构造，增加推荐结果
```

若现有代码采用其他目录结构，以现有结构为准，不要为了匹配本示例大规模移动文件。

---

# 12. 实施优先级与今晚的执行顺序

用户已明确选择：

- 六项能力均纳入任务范围；
- 明天展示同时关注智能推荐和动态更新；
- 接口保持向后兼容；
- Coding Agent 检查后自主执行。

因此按以下顺序推进。

## P0-A：推荐闭环（第一展示主线）

必须优先保证：

1. 需求模型可表达目标、硬约束、软偏好和未知条件；
2. Agent 能识别关键缺失条件；
3. 必要时能够提出澄清问题；
4. 现有知识检索能召回真实候选；
5. 硬约束过滤可独立测试；
6. 候选比较和排序有明确规则；
7. 推荐解释带有证据和信息缺口；
8. 用户修改条件后能重新评估。

最低验收：选择现有知识库中确实有数据的场景，使用真实前端/API/Agent/专业工具，跑通一次需求导向推荐。若价格等关键属性缺失，必须展示“未知”，不得编造低价或性价比结论。

## P0-B：动态更新闭环（第二展示主线）

尽可能完成：

1. 登记至少一个可访问的真实来源；
2. 执行一次真实同步；
3. 识别新内容或变化；
4. 解析并生成至少一个知识候选；
5. 保存来源与证据定位；
6. 进入待审核状态；
7. 人工确认后复用现有发布接口；
8. 更新索引并验证可检索。

最低验收：能展示一次真实同步结果，或明确展示实际失败原因和已完成阶段。不得用伪造的“自动更新成功”记录演示。

## P0-C：旧功能回归

不得因新功能导致以下旧功能失效：

- `/api/v1/health`
- `/api/v1/research/run`
- 知识实体列表和详情
- Evidence 查询
- 原四个专业工具
- 原 AgentResponse 的旧字段
- 原导入预览/确认导入/人工发布/修订流程
- 原前端研究和证据展示

## P1：知识层增强

在 P0 稳定后推进：

- M3 实体关系；
- M4 混合检索；
- 文档片段检索；
- 解析更多文件格式；
- 数据源定时调度；
- 更新历史和差异展示。

## P2：偏好与反馈完善

- M6 会话级反馈记录；
- 用户明确偏好状态展示；
- 接受/拒绝推荐后的下一轮调整；
- 长期用户画像、跨会话学习留作后续，不强行加入本次。

## 12.1 时间管理

每完成一个可运行纵向切片就立即测试，不要先完成全部数据层、再完成全部后端、最后才接前端。

建议顺序：

1. 基线测试；
2. 推荐需求 Schema 和最小推荐工具；
3. 前端接入推荐结果；
4. 完成推荐演示；
5. 数据源登记和一次真实同步；
6. 文档解析和候选生成；
7. 人工审核、发布和索引更新；
8. 完成动态更新演示；
9. 关系、混合检索和反馈补强；
10. 全量回归和演示演练。

若剩余时间不足，优先保留已经稳定通过的功能，不要在演示前进行高风险重构。

---

# 13. 测试与验收标准

## 13.1 旧功能回归

至少测试：

- 原 AgentRequest 不带新增字段仍能执行；
- 原 AgentResponse 旧字段完整；
- 原四个专业工具输入输出不变；
- 原知识查询只返回 published；
- Evidence ID 仍能定位 Source 和原文；
- 原导入和发布流程正常；
- 前端旧研究结果展示正常。

## 13.2 M1/M2 动态更新测试

- 新登记来源可以保存和查询；
- 手动同步能够执行；
- 无变化时不重复生成候选；
- 新版本/新资料能被发现；
- 原始文档有快照或可追溯记录；
- 解析失败有明确错误；
- 候选事实能定位到原文；
- 重复实体会提示；
- 冲突事实不覆盖旧知识；
- 候选不会自动进入 published；
- 人工发布后索引能够更新；
- 新知识可以通过原工具检索。

## 13.3 M3 关系测试

- 关系主体和客体必须存在；
- 关系谓词必须在允许范围内；
- 关系有证据 ID；
- 关系状态遵守 draft/pending_review/published/archived；
- Agent 不会检索未发布关系；
- 关系版本变更可追溯。

## 13.4 M4 检索测试

- 型号精确查询能够命中；
- 技术关键词查询能够命中；
- 自然语言语义查询能够召回相关内容（仅在向量能力真实可用时测试）；
- 数值过滤使用结构化属性而不是 LLM 猜测；
- 多路结果去重；
- 返回 matched_by 或等价命中方式；
- 结果能追溯 Evidence；
- 不把未发布知识放入正式结果。

## 13.5 M5 推荐测试

至少准备以下对照任务：

### 测试 A：需求不完整

输入：“帮我选一套便宜的推理算力方案。”

预期：

- 识别“便宜”是成本偏好；
- 识别预算、模型/工作负载等可能缺失；
- 对影响结论的关键条件提问；
- 不直接给出无依据的唯一推荐。

### 测试 B：硬约束过滤

输入包含明确显存下限或兼容要求。

预期：

- 不满足硬约束的候选被排除；
- 缺失属性标记 uncertain；
- 缺失值不能当成 0；
- 每个关键属性能找到证据。

### 测试 C：偏好变化

同一候选集合，分别输入成本优先和性能优先的需求。

预期：

- 需求模型发生变化；
- 候选排序或解释应合理变化；
- 如果数据不足以区分，不得强行改变排序；
- 必须说明排序依据。

### 测试 D：数据不足

候选没有可靠价格或性能信息。

预期：

- 不编造价格；
- 不生成虚假性价比分数；
- 返回信息缺口；
- 说明哪些结论暂时无法成立。

### 测试 E：多轮修改

用户先提出成本优先，随后修改为性能优先。

预期：

- 更新被修改的偏好；
- 保留仍然有效的其他约束；
- 重新检索/比较；
- 新结果说明与旧结果的差异。

## 13.6 M6 反馈测试

- 反馈对应有效 task_id；
- 用户明确偏好与系统推断分开；
- 接受/拒绝反馈能保存；
- 修改偏好后影响当前会话下一轮推荐；
- 不会自动修改全局权重或正式知识；
- 无账号系统时不虚构长期用户身份。

## 13.7 测试记录

每个测试至少记录：

| 字段 | 内容 |
|---|---|
| Test ID | 测试编号 |
| Build/Commit | 被测版本 |
| Input | 实际输入 |
| Expected | 预期行为 |
| Actual | 实际行为 |
| Evidence | 日志、截图、JSON 或文件 |
| Status | PASS/FAIL/BLOCKED |
| Defect | 缺陷描述 |
| Time | 执行时间 |

不得把未运行的测试标记为 PASS。

---

# 14. 明日演示准备

必须准备两个演示场景，且都使用真实运行链路。

## 14.1 演示 A：需求导向推荐

选择知识库中数据覆盖相对完整的真实对象和场景。

演示顺序：

1. 输入一个不完整需求；
2. 展示 Agent 识别目标、硬约束、软偏好和未知项；
3. 展示 Agent 澄清问题，或说明在明确假设下继续；
4. 展示候选对象和结构化属性；
5. 展示硬约束过滤；
6. 展示比较、排序和推荐理由；
7. 展示 Evidence 和来源；
8. 修改一个条件；
9. 展示推荐结果如何变化。

演示前必须确认：

- 候选对象真实存在于已发布知识；
- 关键属性有证据；
- 价格等缺失属性没有被编造；
- 模型服务可用；
- API 超时和工具异常有处理；
- 演示输入可以重复执行。

## 14.2 演示 B：动态知识更新

选择一个允许访问、内容稳定且可核验的官方来源。

演示顺序：

1. 展示登记的数据源；
2. 手动触发一次同步；
3. 展示发现/未发现变化的真实结果；
4. 如有变化，展示文档快照和解析状态；
5. 展示 AI 生成的知识候选；
6. 展示原文证据定位；
7. 人工接受候选；
8. 通过现有发布接口发布；
9. 展示索引更新；
10. 重新查询并找到新知识。

如果本次没有发现真实变化，可以用一个明确标注的本地测试文档验证“新文档进入候选—审核—发布—检索”的处理链路，但必须说明这是受控测试输入，不是系统自动发现了外部新资料。

## 14.3 演示材料

交付：

- 系统启动命令；
- 模型配置检查；
- 演示账号/权限说明（若现有系统需要）；
- 演示数据来源；
- 演示输入文本；
- 操作顺序；
- 预期输出；
- 真实输出截图；
- 失败时的备用演示方案；
- 已知限制。

不得准备一个预设答案来冒充现场 Agent 推理。可以预先准备真实数据和固定测试任务，但必须标明数据预置，不得把数据预置说成实时采集。

---

# 15. 最终交付物

完成后至少交付以下文件或记录：

| 编号 | 交付物 | 内容 |
|---|---|---|
| D1 | `docs/agent-tasks/upgrade-baseline.md` | 仓库现状、旧契约映射、基线测试 |
| D2 | 实际代码修改 | 六项能力中真实完成的增量实现 |
| D3 | 数据与迁移 | 新增表结构、迁移脚本、必要样本 |
| D4 | `docs/api/upgrade-api.md` | 新增/扩展 API、请求响应和兼容说明 |
| D5 | `docs/data/upgrade-data-model.md` | 新增数据结构、关系、版本和证据规则 |
| D6 | 测试报告 | 旧功能回归、新功能测试和实际结果 |
| D7 | `docs/operations/demo-guide.md` | 明日演示指南 |
| D8 | `docs/agent-tasks/upgrade-execution-report.md` | 完成状态、修改文件、遗留问题和风险 |

若仓库已有相同用途的文档，应更新原文件或在其中增加章节，不要制造重复文档。

## 15.1 最终执行报告格式

最终报告必须包含：

1. **总体结论：** 今晚实际完成了什么。
2. **仓库基线：** 原有项目是否能运行，原有测试结果。
3. **六项模块状态：** 每项已完成/部分完成/未验证/未完成/计划中。
4. **修改文件清单：** 文件路径和修改目的。
5. **接口变化：** 哪些旧接口保持不变，哪些新增字段、路由或工具。
6. **数据库变化：** 新增表、字段、索引和迁移方式。
7. **测试记录：** 实际命令、通过/失败数量和关键日志。
8. **演示结果：** 推荐闭环和动态更新闭环分别跑到哪一步。
9. **已知问题：** 不隐瞒失败、数据不足和环境限制。
10. **下一步建议：** 明天展示后最值得继续完善的内容。

## 15.2 完成状态定义

- `已完成`：代码已实现，必要测试已实际运行并通过。
- `部分完成`：主要路径已实现，但存在明确缺口。
- `未验证`：有实现，但缺少足够测试证据。
- `未完成`：尚未实现或实现失败。
- `计划中`：只有设计，没有代码实现。

禁止把“代码已生成”“页面能打开”“接口返回 200”直接等同于功能完成。

---

# 16. 最终执行原则

请始终遵守以下原则：

1. **先理解现有系统，再决定怎么改。**
2. **优先复用现有接口和模块，不推倒重做。**
3. **先完成推荐和动态更新两条最小真实闭环。**
4. **六项能力都要检查，但不要求今晚全部完成。**
5. **Agent 负责语言理解和编排，确定性服务负责校验、过滤、比较和可复现计算。**
6. **数据采集可以自动化，知识正式发布仍由人工确认。**
7. **RAG 返回事实和证据，推荐引擎结合用户需求进行筛选和权衡。**
8. **缺失数据必须显式呈现，不能编造分数和结论。**
9. **新字段、新工具和新路由必须向后兼容，并更新契约文档。**
10. **任何展示都必须对应真实运行结果，清楚区分预置数据、自动采集、人工审核和模型生成。**

本次任务的成功标准不是“六个模块都写了代码”，而是：

> 在不破坏原有系统和公共接口的前提下，让 G02 至少向前迈出两步：一是能够根据用户需求进行有依据、可解释的专业推荐；二是能够从受控来源发现和处理知识变化，使专业知识不再只能依赖人工一次性导入。

允许今晚只完成其中一部分，但必须让每一项已完成的能力真实、可运行、可复测、可展示。
