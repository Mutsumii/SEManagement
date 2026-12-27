# G02 仓库说明与 Agent 问题审查任务书

> 本文档用于向无法直接访问仓库的外部专家或外部模型介绍 `SEManagement` 项目，并请求其诊断当前 Agent 的核心问题、提出重构方向。  
> 本文档描述的是“当前状态和需要回答的问题”，不是已经完成的重构方案。

## 0. 给审查者的任务说明

请先阅读下面的项目背景、目录结构、模块职责、关键调用链和已知问题，再独立回答：

1. 当前 Agent 的架构和 Prompt 设计存在哪些根本问题，而不只是表面上的提示词措辞问题？
2. 怎样把这个 Agent 改造成真正适合 G02 项目的专业研究智能体，同时保持较高的理解、规划和工具使用能力？
3. 怎样避免用大量规则、固定流程和案例补丁“把模型拉低成规则引擎”？
4. 哪些判断应该交给模型，哪些约束必须由程序、工具或数据层保证？
5. Prompt、工具目录、领域知识、上下文、会话状态、结果综合和评测分别应该承担什么职责？
6. 应如何在不破坏现有 API、契约和证据安全性的前提下逐步迁移？

请不要只给“优化 Prompt”“减少硬编码”“使用 ReAct”或“使用多 Agent”这类空泛建议。请把方案明确映射到本仓库的 Agent、工具、路由、数据库和前端结构，并说明取舍、风险、迁移顺序和验证方法。

请重点保证以下目标同时成立：

- Agent 仍然是一个有理解力和判断力的智能体；
- Agent 的行为不能因为 Prompt 过长、禁令过多、固定调用顺序和关键词路由而变得僵硬；
- Agent 要真正专精于 AI 算力与大模型产业研究，而不是只会回答当前固定案例；
- 研究事实仍然只能来自已发布知识和可核实证据；
- 不允许编造实体、属性、来源、证据、数值或引用；
- 不允许把缺失值当作 0；
- 未发布知识不得进入正式研究结果；
- 已有 API、工具契约、证据链和本地演示流程应尽量保持兼容。

## 1. 项目概览

### 1.1 项目定位

项目名为 G02“AI 算力与大模型产业研究 Agent 系统”，是一个面向本地课程演示的研究型 Web 系统。

系统希望完成以下闭环：

1. 管理产业、产品和技术知识；
2. 对导入知识执行校验、审核、发布、修订和版本管理；
3. 允许用户用自然语言提出查询、实体解释、比较、需求推荐和一般研究问题；
4. Agent 通过受控只读工具查询已发布知识；
5. 对比较结果和关键事实核实 Evidence 与 Source；
6. 返回带证据、缺失项、限制和结构化表格的回答；
7. 支持会话题级推荐反馈和多轮追问；
8. 支持受控数据源同步、内容快照、知识候选和人工审核。

### 1.2 当前技术栈

- 后端：Python 3.11、FastAPI、Pydantic、SQLite、jsonschema；
- 前端：Vue 3、TypeScript、Vite、Vue Router、Playwright；
- 模型接入：OpenAI-compatible Chat Completions HTTP 接口；
- 契约：JSON Schema 和 OpenAPI；
- 测试：pytest、Playwright、自定义统计验收与发布门禁脚本；
- 运行方式：本地后端 `127.0.0.1:8000`、本地前端 `127.0.0.1:5173`。

### 1.3 当前代码基线

- 主仓库路径：`SEM/SEManagement`；
- 当前分支：`integration`；
- 当前提交：`7fb86f0 chore: checkpoint intelligent upgrade before UX fixes`；
- 工作树不干净，包含一批尚未提交的 Agent 与前端 UX 修复；
- 仓库根目录外还有一个 `SEManagement-test-worktrees`，其中主要是测试日志和 SQLite 文件，不是主要源码仓库；
- 当前未提交改动的大方向是：移除强制“智能推荐”开关，改为意图自动识别；增加推荐追问、单实体解释快速路径、并列排名、自然语言约束展示和更克制的信息缺口展示。

审查时必须以当前工作树为准，不能只根据较早的 README 或历史测试报告判断。

## 2. 仓库目录结构

下面是当前仓库的主要目录与文件。测试结果、日志、缓存和 `G02_核心项目包_*.zip` 不作为架构核心。

```text
SEManagement/
├─ backend/
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ core/
│  │  │  ├─ config.py
│  │  │  └─ errors.py
│  │  ├─ db/
│  │  │  ├─ database.py
│  │  │  ├─ init_db.py
│  │  │  ├─ schema.sql
│  │  │  └─ repositories/
│  │  │     └─ knowledge.py
│  │  ├─ api/
│  │  │  └─ v1/
│  │  │     ├─ admin.py
│  │  │     ├─ data_sources.py
│  │  │     ├─ evidence.py
│  │  │     ├─ knowledge.py
│  │  │     ├─ recommendation.py
│  │  │     ├─ research.py
│  │  │     └─ upgrade_extras.py
│  │  ├─ services/
│  │  │  ├─ csv_converter.py
│  │  │  ├─ entity_explanation.py
│  │  │  ├─ ingestion.py
│  │  │  ├─ maintenance.py
│  │  │  ├─ recommendation.py
│  │  │  ├─ recommendation_followup.py
│  │  │  ├─ relations.py
│  │  │  ├─ research_intent.py
│  │  │  └─ retrieval.py
│  │  ├─ tools/
│  │  │  ├─ contracts.py
│  │  │  ├─ registry.py
│  │  │  ├─ search_knowledge.py
│  │  │  ├─ get_entity.py
│  │  │  ├─ get_evidence.py
│  │  │  ├─ compare_entities.py
│  │  │  └─ recommend_entities.py
│  │  └─ agent/
│  │     ├─ __init__.py
│  │     ├─ config.py
│  │     ├─ schemas.py
│  │     ├─ prompts.py
│  │     ├─ model_client.py
│  │     ├─ planner.py
│  │     ├─ executor.py
│  │     ├─ result_builder.py
│  │     ├─ registry.py
│  │     ├─ service.py
│  │     └─ mock_tools.py
│  ├─ tests/
│  │  ├─ test_env_loading.py
│  │  ├─ test_member4.py
│  │  ├─ test_upgrade_features.py
│  │  └─ agent/
│  │     ├─ conftest.py
│  │     ├─ test_agent_workflows.py
│  │     ├─ test_backend_tool_integration.py
│  │     ├─ test_model_client.py
│  │     ├─ test_registry.py
│  │     └─ test_schemas_contract.py
│  ├─ README.md
│  ├─ DELIVERY.md
│  └─ requirements.txt
├─ contracts/
│  ├─ agent-request.schema.json
│  ├─ agent-response.schema.json
│  ├─ knowledge.schema.json
│  ├─ tool-result.schema.json
│  ├─ openapi.json
│  ├─ examples/
│  │  ├─ agent-request.json
│  │  ├─ agent-response.json
│  │  ├─ tool-success.json
│  │  └─ tool-error.json
│  └─ tools/
│     ├─ search-knowledge.schema.json
│     ├─ search-knowledge.result.schema.json
│     ├─ get-entity.schema.json
│     ├─ get-entity.result.schema.json
│     ├─ get-evidence.schema.json
│     ├─ get-evidence.result.schema.json
│     ├─ compare-entities.schema.json
│     ├─ compare-entities.result.schema.json
│     ├─ recommend-entities.schema.json
│     └─ recommend-entities.result.schema.json
├─ frontend/
│  ├─ package.json
│  ├─ vite.config.ts
│  ├─ playwright.config.ts
│  ├─ src/
│  │  ├─ main.ts
│  │  ├─ App.vue
│  │  ├─ api/
│  │  │  ├─ client.ts
│  │  │  ├─ admin.ts
│  │  │  ├─ dataSources.ts
│  │  │  ├─ knowledge.ts
│  │  │  ├─ recommendation.ts
│  │  │  └─ research.ts
│  │  ├─ views/
│  │  │  ├─ ResearchView.vue
│  │  │  ├─ ComparisonView.vue
│  │  │  └─ KnowledgeView.vue
│  │  ├─ components/
│  │  │  ├─ ApiNotice.vue
│  │  │  ├─ ComparisonTable.vue
│  │  │  ├─ DataSourcePanel.vue
│  │  │  ├─ EntityDetails.vue
│  │  │  ├─ EvidenceDrawer.vue
│  │  │  ├─ EvidenceLinks.vue
│  │  │  ├─ KnowledgeImport.vue
│  │  │  ├─ KnowledgeReview.vue
│  │  │  ├─ RecommendationPanel.vue
│  │  │  ├─ ResearchNotes.vue
│  │  │  └─ ResearchReport.vue
│  │  ├─ researchSession.ts
│  │  ├─ knowledgeSession.ts
│  │  ├─ evidencePanel.ts
│  │  ├─ importData.ts
│  │  ├─ format.ts
│  │  ├─ types/contracts.ts
│  │  ├─ mocks/api.ts
│  │  └─ style.css
│  └─ tests/e2e/research-live.spec.ts
├─ data/
│  ├─ seed/poc/midterm-poc-dataset.json
│  └─ README.md
├─ evaluation/
│  ├─ tasks/agent_tasks.jsonl
│  ├─ scripts/
│  │  ├─ validate_tasks.py
│  │  ├─ run_agent_tasks.py
│  │  ├─ run_agent_samples.py
│  │  ├─ run_e2e_checks.py
│  │  ├─ run_statistical_evaluation.py
│  │  ├─ export_statistical_report.py
│  │  └─ probe_llm_unavailable.py
│  ├─ results/
│  └─ README.md
├─ scripts/
│  ├─ run_local.py
│  ├─ run_local.ps1
│  ├─ run_local.sh
│  ├─ redeploy_verify.py
│  ├─ validate_contracts.py
│  ├─ audit_parallel_contract.py
│  ├─ add_task_assertions.py
│  ├─ archive_synthetic_entities.py
│  ├─ build_full_dataset.py
│  ├─ export_dataset_docs.py
│  └─ update_upgrade_openapi.py
├─ tests/
│  ├─ agent/
│  ├─ contract/
│  ├─ deploy/
│  ├─ e2e/
│  ├─ knowledge/
│  ├─ performance/
│  ├─ regression/
│  ├─ support/
│  └─ tools/
├─ docs/
│  ├─ architecture/
│  ├─ api/
│  ├─ data/
│  ├─ operations/
│  ├─ testing/
│  ├─ process/
│  ├─ agent-tasks/
│  └─ G02_AI算力与大模型产业研究Agent系统_项目计划书_V2.0.pdf
└─ README.md
```

## 3. 后端文件职责与主要符号

### 3.1 应用入口、核心设施与数据库

| 文件 | 主要符号 | 作用 |
| --- | --- | --- |
| `backend/app/main.py` | FastAPI `app`、`lifespan`、`health` | 创建 FastAPI 应用，初始化数据库，注册 CORS、异常处理和全部 v1 路由；健康检查会返回数据库状态和 LLM 是否配置。 |
| `backend/app/core/config.py` | `load_project_env` | 读取仓库根目录 `.env`，但不覆盖进程环境变量。 |
| `backend/app/core/errors.py` | `envelope`、`api_error` | 生成统一成功与失败响应信封。 |
| `backend/app/db/database.py` | `db_path`、`connect`、`initialize` | 管理 SQLite 路径、连接和建表初始化。 |
| `backend/app/db/init_db.py` | 数据库初始化入口 | 通过模块命令创建运行数据库。 |
| `backend/app/db/schema.sql` | 全部 SQLite 表 | 定义实体、属性、来源、证据、审核历史、快照、导入预览、数据源、文档片段、候选、关系、推荐任务、会话偏好和反馈等数据结构。 |
| `backend/app/db/repositories/knowledge.py` | `KnowledgeError`、`validate_dataset`、`preview`、`commit_import`、`publish`、`revise`、`entity`、`evidence`、`search` | 承担知识 Dataset 校验、重复检测、事务导入、发布、修订、历史快照以及已发布实体和证据查询。 |

当前核心 SQLite 表包括：

- `entities`、`attributes`、`sources`、`evidence`、`attribute_evidence`；
- `entity_history`、`published_snapshots`、`review_log`、`import_previews`；
- `data_source_watches`、`document_snapshots`、`ingestion_runs`、`knowledge_candidates`；
- `entity_relations`、`document_chunks`；
- `recommendation_tasks`、`session_preferences`、`recommendation_feedback`。

实体状态为 `draft`、`pending_review`、`published`、`archived`。正式研究工具只读取 `published` 数据。

### 3.2 REST API

| 文件 | 主要路由 | 作用 |
| --- | --- | --- |
| `backend/app/api/v1/research.py` | `POST /research/run` | 研究请求入口。当前会依次检查推荐追问、意图分类、单实体解释快速路径、推荐服务和一般 Agent。 |
| `backend/app/api/v1/recommendation.py` | `/recommendations/run`、`/research/feedback`、`/research/session-preferences/{id}` | 显式推荐、提交推荐反馈和读取会话偏好。 |
| `backend/app/api/v1/knowledge.py` | `/knowledge/entities`、`/knowledge/entities/{id}` | 查询已发布实体列表与详情。 |
| `backend/app/api/v1/evidence.py` | `/evidence/{evidence_id}` | 查询已发布证据、原文位置和来源信息。 |
| `backend/app/api/v1/admin.py` | 导入预览、导入提交、实体发布、实体修订 | 管理员知识治理接口。 |
| `backend/app/api/v1/data_sources.py` | 数据源登记、同步、同步记录、候选查看、接受和拒绝 | 外部数据源和候选知识流程。 |
| `backend/app/api/v1/upgrade_extras.py` | 关系查询、关系创建、关系发布、文档片段查询 | 智能化升级中的关系和文档片段能力。 |

### 3.3 业务 Service

| 文件 | 主要符号 | 作用 |
| --- | --- | --- |
| `backend/app/services/research_intent.py` | `classify_research_intent`、`is_recommendation_intent` | 用关键词、正则和固定标记把查询分类为实体解释、推荐、比较或一般研究。 |
| `backend/app/services/entity_explanation.py` | `explain_entity`、`_find_one_entity`、`_fact_sentence`、`_citations` | 针对单个已发布实体尝试直接生成解释响应，是当前本地快速路径的一部分。 |
| `backend/app/services/recommendation.py` | `RecommendationService`、`_parse_requirements`、`_satisfies`、`_rank`、`_deduplicate_missing`、`store_feedback` | 从自然语言和上下文建立需求，执行硬约束过滤、软偏好排序、候选理由、澄清、会话偏好和反馈。 |
| `backend/app/services/recommendation_followup.py` | `is_recommendation_followup`、`answer_recommendation_followup` | 对“为什么 1 比 2 好”“结论是什么”等问题读取最近推荐结果并生成追问回答。 |
| `backend/app/services/ingestion.py` | `upsert_watch`、`sync_watch`、`accept_candidate`、`reject_candidate` | 抓取 HTML、计算内容指纹、保存原始快照、解析页面、创建知识候选并执行审核。 |
| `backend/app/services/relations.py` | `create_relation`、`publish_relation`、`list_published_relations` | 管理待审核/已发布实体关系，并确保公开查询只返回已发布关系。 |
| `backend/app/services/retrieval.py` | `search_document_chunks` | 按查询检索已批准文档片段。当前没有真实向量检索。 |
| `backend/app/services/csv_converter.py` | `parse_dataset_csv`、`convert_file` | 把 CSV 的 `record_type,data` 格式转换为 Dataset JSON。 |
| `backend/app/services/maintenance.py` | `find_synthetic_entity_ids`、`archive_entities` | 识别并归档测试实体，不删除证据和历史。 |

### 3.4 专业工具

Agent 只能通过白名单工具访问业务能力。当前共有五个只读工具。

| 文件 | 工具 | 作用 |
| --- | --- | --- |
| `backend/app/tools/search_knowledge.py` | `search_knowledge` | 按名称、别名或关键词搜索已发布实体。 |
| `backend/app/tools/get_entity.py` | `get_entity` | 按 `entity_id` 返回实体属性和关联证据 ID。 |
| `backend/app/tools/get_evidence.py` | `get_evidence` | 按 Evidence ID 批量读取原文摘录、locator 和 Source。 |
| `backend/app/tools/compare_entities.py` | `compare_entities` | 对 2 到 8 个已发布实体按统一维度执行结构化比较。 |
| `backend/app/tools/recommend_entities.py` | `recommend_entities` | 调用确定性推荐服务，返回候选、排序、缺失项和证据。 |
| `backend/app/tools/contracts.py` | 工具输入模型、`ToolResult`、`success`、`failure` | 对工具输入输出执行 Pydantic 与冻结 JSON Schema 双重校验。 |
| `backend/app/tools/registry.py` | `ToolRegistry`、`create_registry` | 执行工具白名单、输入校验、最多 8 次调用、异常封装和结果标准化。 |

### 3.5 Agent 核心

| 文件 | 主要符号 | 作用 |
| --- | --- | --- |
| `backend/app/agent/config.py` | `AgentConfig`、上限常量 | 从环境读取模型配置，冻结最多 8 次工具调用、最多 2 次补充轮次、工具超时 10 秒、模型超时 60 秒、总研究超时 180 秒等边界。 |
| `backend/app/agent/schemas.py` | `AgentRequest`、`AgentResponse`、`ToolResult`、`PlanStep`、`ExecutionStep`、比较和引用模型 | 定义 Agent 公共输入输出和内部工具结果的严格契约。 |
| `backend/app/agent/service.py` | `AgentService.run`、`from_env`、`_failed_response`、`_persist_record` | 组装 Planner、Executor、ResultBuilder 和模型客户端，执行一次同步研究，并处理超时、模型不可用、契约错误和审计记录。 |
| `backend/app/agent/planner.py` | `ResearchPlanner.create_plan`、`ResearchPlanContext`、`normalize_dimension`、`_merge_constraints` | 调用 LLM 理解任务类型、搜索目标、实体类型、研究维度、有效约束和用户可见研究计划；包含基于关键字的历史约束抽取和归一化规则。 |
| `backend/app/agent/executor.py` | `ResearchExecutor.execute`、`ExecutionState`、`_ensure_single_entity_detail`、`_ensure_required_comparison`、`_invoke_and_record`、`_ingest_tool_data` | 当前 Agent 最复杂的部分。包含实体和型号正则、显式实体预加载、解释/比较专项流程、工具调度循环、预算保留、重复检索限制、特殊安全拦截、证据自动核实、冲突检测和状态汇总。 |
| `backend/app/agent/registry.py` | `ToolRegistry`、`ToolRegistry.call`、`RegisteredTool`、`ToolCallLog`、`build_default_registry` | Agent 内部工具注册与执行层，处理白名单、Pydantic 校验、同步执行、单工具超时、调用预算、结果规范化和脱敏日志。 |
| `backend/app/agent/model_client.py` | `OpenAICompatibleModelClient.complete_json`、`extract_json_object`、`LLMUnavailableError` | 调用任意 OpenAI-compatible `/chat/completions` 接口，要求 JSON 输出，承担超时、有限重试、HTTP 错误、断连和 JSON 修复。 |
| `backend/app/agent/prompts.py` | `PROMPT_VERSION`、`PLANNER_SYSTEM_PROMPT`、`TOOL_STEP_SYSTEM_PROMPT`、`SYNTHESIS_SYSTEM_PROMPT`、各 `build_*_user_prompt` | 保存三个 LLM 角色的系统 Prompt、完整工具规格和运行时 Prompt 构造逻辑。 |
| `backend/app/agent/result_builder.py` | `ResultBuilder.build`、`_sanitize_comparison_table`、`_build_fallback_comparison_from_entities` | 清理比较表和引用，组织综合 Prompt，生成摘要、章节、缺口和警告；推荐结果会绕过综合模型并直接使用推荐服务的解释。 |
| `backend/app/agent/mock_tools.py` | `MockKnowledgeBackend`、`create_mock_tool_handlers` | 在显式 Mock 模式下提供合成工具结果，供测试和演示使用；真实模式不会自动回退到 Mock。 |

### 3.6 实际的一版 Agent 执行流程

当前 `POST /api/v1/research/run` 的主路径大致如下：

```text
HTTP /research/run
  ├─ 校验 AgentRequest JSON Schema
  ├─ 检查是否为推荐追问
  │    └─ 是：读取推荐会话，调用 recommendation_followup 直接返回
  ├─ 用关键词判断意图
  │    ├─ 实体解释：尝试 entity_explanation 本地快速路径
  │    └─ 推荐：直接调用 RecommendationService
  └─ 其他情况进入 AgentService
       ├─ ResearchPlanner 调用 LLM 生成结构化计划
       ├─ ResearchExecutor
       │    ├─ 先按显式 entity_id、型号、比较和任务类型执行程序化预加载
       │    ├─ 循环调用 LLM 决定下一次工具调用或结束
       │    ├─ 程序根据关键词和任务状态插队、拦截或强制补调用
       │    ├─ 自动批量调用 get_evidence 核实引用
       │    └─ 汇总为 ExecutionState
       └─ ResultBuilder
            ├─ 清洗比较表和引用
            ├─ 调用 LLM 综合一般研究结果
            ├─ 推荐结果则不调用综合 LLM
            └─ 返回 AgentResponse
```

这不是普通的“模型自主使用工具直到完成”循环，而是由模型决策、关键词判定、程序化预加载、程序化强制步骤、安全拦截和结果后处理共同驱动的混合流程。

## 4. 前端文件职责

### 4.1 应用与页面

| 文件 | 主要职责/函数 | 作用 |
| --- | --- | --- |
| `frontend/src/main.ts` | 路由配置 | 创建 Vue 应用和三个页面路由：研究工作台、对比与证据、知识管理。 |
| `frontend/src/App.vue` | `checkService`、导航和状态栏 | 检查后端健康状态，显示模型/数据库/连接状态和全局布局。 |
| `frontend/src/views/ResearchView.vue` | `submit`、`useExample` | 输入研究问题、携带会话历史和推荐上下文、提交研究、显示结果与追问。 |
| `frontend/src/views/ComparisonView.vue` | `changeTurn` | 查看不同研究轮次的比较表和证据。 |
| `frontend/src/views/KnowledgeView.vue` | `loadList`、`viewDetail`、`submitRevision` | 已发布知识列表、详情、搜索、修订，以及导入、审核和数据源更新页签。 |

### 4.2 状态与 API

| 文件 | 主要职责/函数 | 作用 |
| --- | --- | --- |
| `frontend/src/api/client.ts` | `apiRequest`、`apiData`、`ApiError` | 统一 fetch、超时、JSON 解析和后端错误信封处理。 |
| `frontend/src/api/research.ts` | `runResearch` | 调用 `/research/run`，允许较长研究超时。 |
| `frontend/src/api/recommendation.ts` | `submitRecommendationFeedback`、`runRecommendationRequest` | 提交推荐反馈和显式推荐请求。 |
| `frontend/src/api/knowledge.ts` | `getHealth`、`listEntities`、`getEntity`、`getEvidence` | 查询健康、实体和证据。 |
| `frontend/src/api/admin.ts` | 导入、发布和修订函数 | 调用知识管理接口。 |
| `frontend/src/api/dataSources.ts` | 数据源、同步和候选操作函数 | 调用数据源更新接口。 |
| `frontend/src/researchSession.ts` | `recentConversation`、`resetResearch`、会话 refs | 保存当前前端研究轮次、输入、约束、忙碌状态和推荐会话 ID。 |
| `frontend/src/knowledgeSession.ts` | `rememberImport` | 保存当前浏览器会话中的导入审核记录。 |
| `frontend/src/evidencePanel.ts` | `openEvidence` | 全局控制证据抽屉。 |
| `frontend/src/importData.ts` | `parseImport`、`parseEntity` | 解析上传的 JSON/CSV Dataset。 |
| `frontend/src/format.ts` | 格式化函数和中文映射 | 状态、实体类型、工具名、日期和值的显示转换。 |
| `frontend/src/mocks/api.ts` | Mock API 函数 | 在 Mock 模式下演示研究、知识和审核流程，不调用真实后端。 |
| `frontend/src/types/contracts.ts` | TypeScript 类型 | 镜像公共 API、Agent、证据、比较和推荐数据结构。 |

### 4.3 组件

| 文件 | 作用 |
| --- | --- |
| `ResearchReport.vue` | 展示摘要、错误、研究计划、回答章节、比较表和推荐面板。当前刻意隐藏普通研究的工具执行记录。 |
| `RecommendationPanel.vue` | 展示硬约束、软偏好、未知项、候选卡片、并列、反馈按钮、证据和推荐解释。 |
| `ResearchNotes.vue` | 对普通研究折叠展示数据缺口，不把缺失列表作为主回答。 |
| `ComparisonTable.vue` | 展示标准化比较并提示不可比较单元格。 |
| `EvidenceDrawer.vue`、`EvidenceLinks.vue` | 打开和展示 Evidence、Source 与原文定位。 |
| `KnowledgeImport.vue` | 上传 Dataset、预览、确认导入、下载 CSV/JSON 模板。 |
| `KnowledgeReview.vue` | 人工发布实体。 |
| `DataSourcePanel.vue` | 登记数据源、手动同步、查看运行、接受/拒绝候选和发布实体。 |
| `EntityDetails.vue` | 显示实体属性、状态和来源。 |
| `ApiNotice.vue` | 统一展示接口错误和操作提示。 |

## 5. 契约、数据、测试和脚本

### 5.1 公共契约

- `contracts/agent-request.schema.json`：研究请求结构；
- `contracts/agent-response.schema.json`：研究响应结构；
- `contracts/tool-result.schema.json`：统一工具结果；
- `contracts/knowledge.schema.json`：知识 Dataset；
- `contracts/openapi.json`：REST API 机器契约；
- `contracts/tools/*.schema.json` 与 `*.result.schema.json`：五个工具的输入输出；
- `contracts/examples/*.json`：成功、失败和 Agent 请求响应示例。

### 5.2 正式知识与数据

- 正式数据位于 `data/seed/poc/midterm-poc-dataset.json`；
- 当前有 60 个实体：产品 23 个、技术 34 个、产业 3 个；
- 有 58 个 Source 和 80 条 Evidence；
- 种子实体初始状态全部为 `pending_review`，需人工发布后才可供 Agent 查询；
- 只有 H100、H200、MI300X 等少量产品具备比较完整的标准结构化属性，大部分扩展词条以实体级知识为主。

### 5.3 测试、评测与脚本

| 目录/文件 | 作用 |
| --- | --- |
| `backend/tests/test_member4.py` | 数据库、导入、发布、修订、工具和契约基础测试。 |
| `backend/tests/test_upgrade_features.py` | 推荐、反馈、数据源同步、关系、意图路由、解释快速路径、推荐追问等升级测试。 |
| `backend/tests/agent/*` | Agent 工作流、模型客户端、工具注册、契约和后端工具集成测试。 |
| `tests/contract/*` | OpenAPI、Schema 和公共示例契约。 |
| `tests/agent/*` | 24 条固定任务的结构与判定规则。 |
| `tests/regression/*` | 缺失值不补 0、未知引用、工具预算等响应规则。 |
| `tests/knowledge/*` | 导入和 Dataset 校验。 |
| `tests/e2e/*` | 实时 API 流程。 |
| `tests/deploy/*` | 启动脚本和发布门禁一致性。 |
| `frontend/tests/e2e/research-live.spec.ts` | 浏览器中的真实研究、推荐、追问和数据源流程。 |
| `evaluation/tasks/agent_tasks.jsonl` | 24 条固定 Agent 任务。 |
| `evaluation/scripts/run_statistical_evaluation.py` | 多次执行固定任务并计算通过率、Wilson 区间和硬性违规。 |
| `scripts/validate_contracts.py` | 校验 Schema、示例、交叉引用和 OpenAPI 路径。 |
| `scripts/audit_parallel_contract.py` | 检查并行模块公共契约。 |
| `scripts/redeploy_verify.py` | 启动、测试、浏览器和发布门禁验证。 |
| `scripts/run_local.py` | 本地环境预检和启动辅助。 |
| `scripts/archive_synthetic_entities.py` | 归档历史 `demo/e2e` 合成实体。 |

### 5.4 当前验证状态中的注意点

- 仓库文档中存在不同时间点的报告，结论并不完全一致；
- `docs/testing/integration-report.md` 曾记录 `RELEASE READY` 和统计通过；
- `docs/testing/test-report.md` 较新记录却为 `release_ready=false`，原因是当时使用了 Node.js 26（基线要求 Node.js 20）且启动预检失败；
- 当前未提交 UX 修复文档声称已完成定向测试、前端类型检查和浏览器自然语言路由测试，但这些结果尚未提交；
- 因此外部审查者不应把历史数字直接当作当前结论，应把重点放在架构和代码机制上。

## 6. 当前 Agent 已知问题

下面列出的是当前代码中已经可以观察到的问题。它们可能相互关联，不应被简单理解为“Prompt 写得不够好”。

### 6.1 意图路由依赖关键词和固定模式

`research_intent.py` 使用“推荐、选型、比较、为什么选择”等固定标记进行确定性分类。随后 `/research/run` 会分别进入推荐服务、实体解释快速路径或一般 Agent。

现象与影响：

- 换一种自然表达就可能被分到不同实现；
- Agent 的通用理解能力没有真正参与路径选择；
- 新规则不断增加后，路由会越来越难维护；
- 推荐追问、实体解释和普通研究使用不同的上下文与输出逻辑；
- 用户面对的不是一个统一的 Agent，而是多个拼接的业务分支。

### 6.2 Executor 中存在大量案例专用逻辑

`backend/app/agent/executor.py` 约 1290 行，其中存在大量基于当前任务的硬编码，例如：

- 用正则从问题中抽取 `H100`、`MI300` 一类型号；
- 看到“为什么、解释、介绍、优势、劣势、适用场景、适合”等词时自动执行单产品搜索和详情读取；
- 看到“在已发布技术、技术中选择、相关的技术”时强制把实体类型改为 `technology`；
- 对显式型号比较提前逐个搜索和预加载实体；
- 模型准备结束时，如果没有搜索过则强制搜索；
- 遇到特定“直接发布”相关词时把补充搜索词改成 `GPU`；
- 强制把最后两次预算保留给比较或证据核实；
- 对相同检索语义设置最多三次调用限制；
- 对“缺失按 0”进行专门正则拦截并自动执行另一套比较流程；
- 单实体模型未命中时，程序直接构造缺失项和警告；
- 比较任务结束时，程序可绕过模型直接补调 `compare_entities`。

这些逻辑可能是为修复具体测试失败而增加的。其风险是：

- Agent 的研究策略被程序预先决定；
- 新问法和新任务类型容易落入错误特例；
- 模型不能根据真实证据中途改变计划；
- “高水平智能体”的表面能力依赖规则覆盖，而不是通用判断；
- Executor 同时承担编排、校验、策略、修复和业务规则，职责过重。

### 6.3 规划、执行和综合被拆成三个固定模型阶段

当前分别定义了：

- `PLANNER_SYSTEM_PROMPT`：理解任务并生成计划；
- `TOOL_STEP_SYSTEM_PROMPT`：每一步决定调用什么工具；
- `SYNTHESIS_SYSTEM_PROMPT`：最后综合研究结果。

三个 Prompt 之间没有保留连续的模型对话，而是由程序不断把压缩后的 JSON 状态重新放入新请求。潜在问题包括：

- 规划阶段的重要理解在后续阶段丢失；
- 执行器使用程序规则改写模型计划；
- 综合模型只能看到二次整理的数据，不一定能看到原问题所需上下文；
- 阶段职责与实际控制权不一致；
- 多次模型调用增加延迟、成本和上下文重组误差；
- 固定阶段并不必然等于高级推理，可能只是流水线。

### 6.4 Prompt 重复、冗长并混合了多种职责

当前 Prompt 同时包含：

- Agent 角色定位；
- 工具白名单；
- 完整工具参数说明；
- 当前项目标准字段；
- 任务分类枚举；
- 输出 JSON 模板；
- 大量“必须、禁止、不得”；
- 针对推荐、单实体、技术比较和缺失值等具体案例的处理命令；
- 证据和引用规则；
- 历史 bug 对应的修复指令。

重复来源包括：

- `contracts/` 中的工具 Schema；
- `registry.py` 中的工具描述；
- `prompts.py` 中的 `TOOL_SPECIFICATIONS`；
- 三个系统 Prompt 中再次复述的工具名和禁令；
- `executor.py` 中再次执行的校验和特例。

风险包括：

- Prompt 注意力被规则清单稀释；
- 规则之间可能出现冲突；
- 修改工具契约时容易遗漏 Prompt 副本；
- 模型更像在遵守案件式操作手册，而不是研究；
- 新增一个缺陷很容易继续追加一条规则，形成 Prompt 债务；
- 当前工作树已修改综合 Prompt，但 `PROMPT_VERSION` 仍是 `v1.2.0`，说明版本治理也未同步。

### 6.5 缺少统一、连续的研究会话状态

当前不同功能分别使用：

- `ExecutionState`：单次 Agent 调用内部状态；
- `conversation_history`：前端传入的历史消息；
- `_extract_history_hints`：正则扫描历史中的维度和部署场景；
- `recommendation_tasks`：推荐结果持久化；
- `session_preferences`：推荐偏好；
- `recommendation_followup.py`：从上一轮推荐结果构造追问回答。

问题包括：

- 没有统一表示“当前实体、约束、证据、未决问题、用户修正和回答状态”；
- 普通研究、比较、推荐和追问使用不同记忆方式；
- 历史意图通过关键词恢复，可能误识别或遗漏；
- 用户在多轮中修改一个条件时，系统难以稳定保留其他仍然有效的条件；
- 一般 Agent 没有与推荐追问同等级的连续对话能力。

### 6.6 推荐能力与 Agent 存在两套理解和回答逻辑

`recommendation.py` 内部包含自然语言规则解析、硬约束过滤、软偏好排序、候选理由和缺失信息聚合；`RecommendationService` 又可以被 `/research/run` 直接调用，也可以被 `recommend_entities` 工具调用。

潜在问题：

- 自然语言需求理解由规则解析器承担，而不一定由模型承担；
- 不同入口可能对同一问题采用不同理解路径；
- 推荐结果有独立的解释逻辑；
- ResultBuilder 遇到推荐时绕过综合模型；
- 推荐追问使用另一套本地文本生成；
- 可复现的筛选排序与需要灵活理解的需求抽取被混在同一大服务中；
- 推荐面板的术语映射又在 Vue 中复制一套。

确定性排名本身是合理要求，但不代表需求理解和自然语言解释也必须全部规则化。

### 6.7 工具结果和上下文进入模型的方式可能过重

`executor.py` 会将完整工具返回数据不断追加到 `observations`，下一次调度模型会收到此前工具观察的大段 JSON，同时再次收到完整 `plan_context`、工具规格和实体列表。

潜在影响：

- 上下文随工具调用快速增长；
- 模型需要从大量原始 JSON 中再次辨认关键事实；
- 缺失项、重复字段和内部结构占用注意力；
- 工具结果越多，越可能出现无关内容挤占核心问题；
- 每次模型调用都在支付重复的工具目录和计划成本。

### 6.8 安全约束与智能决策边界不够清晰

项目中有不少合理的安全底线，例如：

- 只读工具；
- 白名单；
- 最多 8 次工具调用；
- 单工具和总任务超时；
- 不访问未发布数据；
- 事实需要 Evidence；
- 引用必须可解析；
- 缺失值不能补 0；
- 不编造模型不可用时的结果；
- 确定性推荐排序和审计日志。

但当前很多规则既写在 Prompt，又写在 Executor，部分又以特定案例补丁形式实现。需要审查者判断：

- 哪些是不可突破的安全和契约边界；
- 哪些应该由工具或验证器自动保证；
- 哪些不应该以 Prompt 禁令形式交给模型记忆；
- 哪些程序化流程实际上剥夺了模型正常的判断空间；
- 怎样让 Agent 在安全边界内自主选择路径，而不是逐条服从案例规则。

### 6.9 Agent 缺少自然澄清和动态停止能力

推荐服务有 `awaiting_clarification`，但一般 Agent 更像是“继续检索、强制补足、最后报告缺失”。当前没有系统分析：

- 什么时候证据已经足够，应立即回答；
- 什么时候缺少的是非关键条件，可以条件化回答；
- 什么时候缺少关键条件，应该向用户询问一个高价值问题；
- 什么时候因为工具能力不足，应明确说明无法完成；
- 什么时候继续调用工具只增加噪声，而不会改善结论；
- 重复调用或多次失败后，如何由模型自主决定停止。

### 6.10 结果综合可能模板化并省略模型判断

`ResultBuilder.build` 会：

- 过滤不可核实的引用；
- 把无证据的比较单元格降级；
- 根据实体详情生成 fallback 比较表；
- 构造综合 Prompt；
- 生成固定结构的摘要和章节；
- 在推荐路径中绕过模型，直接使用推荐服务的 `explanation`；
- 在没有章节时自动补一个“研究结论与来源事实”章节；
- 让综合模型看到执行步骤等内部过程信息。

潜在问题：

- 所有问题都可能被整理成相似报告；
- 简单问题可能过度展开；
- 摘要和章节可能重复；
- 内部执行信息可能污染面向用户的回答；
- 推荐问题没有真正的自适应综合；
- 通用 fallback 摘要无法体现当前问题的具体结论；
- 证据清洗逻辑本身重要，但它与表达组织耦合在同一 ResultBuilder 中。

### 6.11 计划状态和执行状态可能不代表真实语义

当前 `_finalize_plan_steps` 的逻辑是：只要至少有一次工具成功，就可以把计划步骤标记为完成；失败、超时或预算消耗会影响响应状态，但计划完成度与用户是否真正获得所需证据并不总是一致。

潜在问题：

- 计划的展示状态不等于研究目标完成；
- 工具跳过或没有用到的步骤可能被统一标成完成；
- 一次无关成功调用可能让整体计划看起来已完成；
- 响应 `partial` 的判断可能受到未被最终采用的失败调用影响；
- Agent 自身没有显式维护“问题是否被回答”的目标状态。

### 6.12 当前评测更偏向固定结构和固定案例

现有测试覆盖广泛，包括契约、工具、证据、缺失值、预算、安全规则、固定任务和浏览器流程，这些都很重要。

但需要外部审查者判断，当前评测是否足以证明 Agent 的研究能力：

- 固定任务是否过度绑定特定工具顺序和固定断言；
- 同义改写、开放式问题、错误前提和模糊需求覆盖是否充分；
- 是否评估了过程质量，例如无效调用、澄清是否恰当、何时停止、证据是否真正相关；
- 是否能把“针对坏案例追加一条规则”的方案和“提高通用研究能力”的方案区分开；
- 96/96 之类的统计通过率能够证明哪些方面，不能证明哪些方面；
- 浏览器测试是否主要验证渲染，而不验证 Agent 的自然语言质量。

### 6.13 Agent 内部存在明显的复杂度和维护问题

- `executor.py` 约 1290 行，承载过多策略和特例；
- `recommendation.py` 约 926 行，混合需求解析、过滤、排序、解释和持久化；
- 工具规格、领域属性和中文映射在多处重复；
- 路由、快速路径、推荐追问和一般 Agent 分裂；
- 多个“为保证固定测试通过”的分支让正常流程难以阅读；
- 当前未提交 Prompt 与版本记录不完全同步；
- 新规则之间没有显式的优先级模型，主要靠 `if/elif` 和出现位置。

## 7. 当前代码中值得保留的部分

请审查者在提出重构方案时不要忽略以下现有机制，并明确哪些应保留、迁移或强化：

1. 工具全部只读，并有明确白名单；
2. 单任务工具调用有硬上限；
3. 工具输入输出有 JSON Schema 和 Pydantic 双重校验；
4. 未发布实体和证据不会进入正式研究工具；
5. 事实引用必须能回查到 Evidence、Source 和 locator；
6. 比较表区分 available、missing 和 not_comparable；
7. 缺失值禁止补 0；
8. 模型不可用时明确返回失败，不伪造研究结果；
9. 推荐排序有确定性规则，便于复现和审计；
10. 工具调用有预算、超时、错误码和执行记录；
11. API 和公共响应契约能够保持向后兼容；
12. 现有测试覆盖了大量安全边界，不能为了“更智能”而丢掉这些保障。

关键问题不是简单地撤销这些规则，而是重新划分：

- 模型负责理解、规划和判断；
- 程序、工具和验证层负责不可协商的安全与正确性；
- 领域数据负责提供项目专精知识；
- 状态层负责连续研究上下文；
- 评测负责验证能力，而不是诱导案例补丁。

## 8. 请审查者重点回答的问题

### 8.1 对当前 Agent 的诊断

1. 当前混合流程是否仍然可以称为高水平 Agent？为什么？
2. 三个模型阶段、程序化预加载、强制补调用和关键词路由各自带来了什么收益与代价？
3. 哪些现有规则是必要保障，哪些只是案例补丁？
4. 为什么当前 Agent 容易显得呆板、模板化或无法处理新的自然表达？
5. Prompt、控制流、工具返回、会话状态和结果综合中，最根本的瓶颈分别在哪里？

### 8.2 目标架构

1. 应该采用什么 Agent 架构才能兼顾自主判断、安全性、可验证性和工程可维护性？
2. 应保留规划—执行—综合的多个阶段，还是采用连续研究循环，还是其他结构？请比较取舍。
3. Agent 与工具、业务 Service、确定性推荐、数据库和验证器之间的职责边界是什么？
4. 哪些现有文件应删除、拆分、合并或重构？不需要给出完整代码，但要说明模块边界。
5. 如何兼容现有 `AgentRequest`、`AgentResponse`、五个工具和 REST API？

### 8.3 Prompt 设计

1. 当前 Prompt 中哪些内容应该删除、缩短、移入代码或移入工具 Schema？
2. 高水平且专精项目的 Agent Prompt 应该由哪些层组成？
3. 如何让模型理解项目原则和证据标准，但不被大量固定顺序和案例指令束缚？
4. 项目领域知识应以什么形式提供给模型：Prompt、资源文件、动态上下文、工具描述还是其他方式？
5. 请给出建议的 Prompt 分层、核心 Prompt 示例和动态上下文字段，并解释为什么这样写不会让 Agent 变呆板。

### 8.4 工具与领域专精

1. 五个工具是否真正适合高能力 Agent，还是迫使模型做本应由工具完成的推理？
2. 工具结果是否应区分完整原始数据、可供决策的摘要和证据引用？
3. 推荐能力应如何拆分自然语言理解、需求结构化、确定性筛选排序和结果解释？
4. AI 算力产业的领域专精应通过什么结构实现，而不是散落在关键词和中文映射表中？
5. 如何让模型知道实体类别、属性语义、单位、口径、版本和可比性，而不把项目变成死规则？

### 8.5 会话与上下文

1. 是否需要统一的研究会话状态对象？需要保存什么？
2. 如何支持多轮修改条件、实体比较、推荐追问、澄清和重新研究？
3. 完整工具结果如何保存，模型每轮应该看到什么粒度的摘要？
4. 如何避免上下文爆炸、重复内容、无关证据和跨轮信息丢失？

### 8.6 回答质量

1. 怎样既保持证据严格，又让回答自然、直接、不过度模板化？
2. 固定章节是否仍有必要？
3. 推荐结果是否应经过统一的综合过程？
4. 计划、工具执行记录、内部状态和最终用户回答应如何分离？
5. 如何处理简单问题、复杂研究、比较、推荐、澄清和证据不足等不同回答形态？

### 8.7 安全与自主性的平衡

1. 哪些安全底线只能在代码中保证，绝不能依赖模型自觉遵守？
2. 8 次调用、最后两次预算保留、最多三次搜索等策略是否合理？哪些应改为预算约束，哪些应改为模型自主决策？
3. 如何在保留证据、防注入、防编造和可审计性的同时，允许 Agent 动态调整研究路径？
4. 如何避免模型提出无效澄清、过度追问或在不必要时拒绝回答？

### 8.8 迁移、测试与评估

1. 应从哪个最小改动开始，避免一次性重写产生大量回归？
2. 哪些现有测试必须原样保留，哪些测试需要重写为能力测试？
3. 怎样逐项识别并移除 Executor 和路由中的案例补丁？
4. 应增加哪些同义表达、开放问题、错误前提、工具失败、证据冲突、多轮修改和澄清案例？
5. 除最终答案外，还应评价哪些 Agent 过程指标？
6. 如何比较旧方案和新方案，证明新 Agent 不是“更自由但不可靠”，也不是“更稳定但更僵硬”？

## 9. 希望的交付物

请基于以上材料交付一份结构化审查报告，至少包括：

1. 对当前仓库和 Agent 的准确复述，指出理解有歧义的地方；
2. 当前 Agent 问题的优先级排序；
3. 对现有机制的保留、迁移和删除建议；
4. 目标 Agent 架构及与其他备选架构的取舍；
5. 模型、程序、工具、领域知识、状态、综合和评测的职责边界；
6. 新的 Prompt 分层方案和具体写法示例；
7. 工具和领域知识的设计建议；
8. 推荐、解释、比较、一般研究和追问如何统一；
9. 分阶段重构路线；
10. 新评测方案和验收标准；
11. 主要风险、失败模式和需要谨慎验证的假设。

请优先给出可执行、能映射到现有模块的判断，避免只复述通用 Agent 理论。
