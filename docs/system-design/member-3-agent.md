# 模块设计说明：Research Agent（成员 3）

| 项目 | 内容 |
|---|---|
| **负责人** | 林哈利（成员 3，GitHub: `Harry-Linner`） |
| **检查版本** | 分支 `feature/m3-research-agent`，代码基线 Commit `07c8430`（`07c8430bab8640c8fb39ab493a3f718d9665dc55`） |
| **检查范围** | `backend/app/agent/`（11 个模块文件）、`backend/tests/agent/`（5 个测试文件）、`docs/api/agent-contracts.md`、`evaluation/scripts/run_agent_samples.py`、`contracts/` 下 Agent 与工具 JSON Schema |
| **对应课程评分点** | 总体架构（模块边界与技术选型）、关键流程与模块（单 Agent 编排与交接）、接口设计（输入输出/异常/依赖）、关键设计取舍（AI 模型/结果校验/约束守卫）、AI 使用说明 |
| **实现状态总览** | 核心编排层、白名单工具注册表、契约校验与合成 Mock 自测**【已实现】**；真实后端工具联调与真实 LLM Key 下的 24 条固定任务评测**【已实现，未验证】**（本分支尚未合入成员 4 真实工具与成员 2 真实数据） |

---

## 1. 模块范围与职责

Research Agent 模块位于 `backend/app/agent/`，承担 G02「AI 算力与大模型产业研究 Agent 系统」中的**任务理解、研究规划、受控工具编排、证据核实与结构化报告综合**职责。

**模块边界（代码级隔离）：**
- **负责内容**：接收 `AgentRequest`，合并多轮对话约束，通过受控单 Agent 循环调用白名单内的 4 个只读专业工具，核实 `evidence_id` 与来源信息，检测单位/口径冲突与缺失字段，最终输出严格符合 `contracts/agent-response.schema.json` 的 `AgentResponse`。
- **不负责内容**：不直接连接或查询 SQLite 数据库，不编写 SQL，不执行任何知识写入/审核/发布操作，不负责前端渲染，不直接暴露 FastAPI HTTP 路由（由成员 4 的 `POST /api/v1/research/run` 封装调用 `AgentService.run()`）。

---

## 2. 实际代码结构

`backend/app/agent/` 目录下共 11 个 Python 文件，职责划分如下：

| 文件路径 | 核心类 / 函数 | 职责说明 |
|---|---|---|
| `backend/app/agent/__init__.py` | `__all__` 统一导出 | 对外暴露 `AgentService`、`ToolRegistry`、`build_default_registry`、`AgentConfig` 及全部 Pydantic 契约模型 |
| `backend/app/agent/config.py` | `AgentConfig`、`ALLOWED_TOOL_NAMES`、`STANDARD_COMPARISON_DIMENSIONS` | 冻结运行上限常量（8 次工具调用 / 2 轮补充 / 10s 工具 / 60s LLM / 180s 总超时 / 1 次重试）与环境变量加载 |
| `backend/app/agent/schemas.py` | `AgentRequest`、`AgentResponse`、`ToolResult` 及 4 个工具输入/结果模型 | 严格对齐 `contracts/*.schema.json` 的 Pydantic v2 强类型契约模型（含引用完整性与错误互斥校验器） |
| `backend/app/agent/registry.py` | `ToolRegistry`、`RegisteredTool`、`ToolCallLog`、`build_default_registry` | 4 工具白名单强制校验、同步执行检查、参数与结果 Schema 校验、单次超时保护、任务级预算隔离与脱敏日志 |
| `backend/app/agent/model_client.py` | `ModelClient`、`OpenAICompatibleModelClient`、`LLMUnavailableError` | 基于 Python 标准库 `urllib` 的同步 OpenAI 兼容 `/chat/completions` 客户端，超时/重试受控，失败不伪造报告 |
| `backend/app/agent/prompts.py` | `PROMPT_VERSION`、`PROMPT_CHANGELOG`、3 组 System/User Prompt | 版本化提示词模板（当前 `v1.0.0`）与 `TOOL_SPECIFICATIONS` |
| `backend/app/agent/planner.py` | `ResearchPlanner`、`ResearchPlanContext`、`normalize_dimension` | 结合历史对话、显式 `constraints` 与 LLM 规划生成 2–5 步计划，确定性合并保留多轮约束 |
| `backend/app/agent/executor.py` | `ResearchExecutor`、`ExecutionState` | 受控工具决策循环、自动补充核实未解析 `evidence_id`、单位/来源冲突检测、缺失字段收集 |
| `backend/app/agent/result_builder.py` | `ResultBuilder`、`_sanitize_comparison_table`、`_build_fallback_comparison_from_entities` | 基于已核实证据的报告综合、未核实引用过滤与降级、确定性回退比较表构建与 `completed`/`partial`/`failed` 状态判定 |
| `backend/app/agent/service.py` | `AgentService` | 同步门面入口（`run()`、`from_env()`、`is_llm_configured()`、`last_task_record` 与 JSONL 审计日志落盘） |
| `backend/app/agent/mock_tools.py` | `build_mock_tool_handlers()` | 仅用于并行开发与离线单测/冒烟的合成 Mock 工具（默认关闭 `AGENT_USE_MOCK_TOOLS=false`） |

---

## 3. 核心组件与执行过程

### 3.1 同步执行主流程

```mermaid
flowchart TD
    A["调用方: AgentService.run(request)"] --> B{"model_client.is_configured()?"}
    B -- "否" --> F1["返回 failed (LLM_UNAVAILABLE)\n不伪造预设回答"]
    B -- "是" --> C{"registry.list_tools() 非空?"}
    C -- "否" --> F2["返回 failed (TOOL_NOT_REGISTERED)"]
    C -- "是" --> D["Stage 1: ResearchPlanner.create_plan()\n提取历史约束 + 合并显式 constraints + LLM 规划"]
    D --> E["Stage 2: ResearchExecutor.execute()\n创建 scoped ToolRegistry (预算<=8)"]
    E --> G{"剩余预算>0 且 距总截止时间>2s?"}
    G -- "是" --> H["LLM 决策下一步: call_tool 或 finish"]
    H -- "call_tool" --> I["ToolRegistry.call()\n白名单+Schema校验+10s超时+记录ToolCallLog"]
    I --> J["更新 ExecutionState\n实体/比较表/evidence_ids/missing_fields/warnings"]
    J --> G
    H -- "finish" --> K["后置证据覆盖检查\n对未核实 evidence_id 自动调用 get_evidence"]
    G -- "否" --> K
    K --> L["Stage 3: ResultBuilder.build()\n校验/过滤 citation_ids + 构建或清洗 comparison + LLM 综合"]
    L --> M["返回契约校验通过的 AgentResponse\n记录 last_task_record / JSONL"]
```

### 3.2 关键执行细节

1. **任务理解与多轮约束保留（`planner.py`）**：
   - 先通过 `_extract_history_hints()` 从 `conversation_history` 确定性恢复历史关注维度（经 `_DIMENSION_ALIAS_MAP` 归一化为 6 个冻结标准键）和部署场景（`large_model_inference` / `large_model_training`）。
   - 再结合 LLM 规划输出与当前 `request.constraints` 进行合并：新约束覆盖同名旧字段，历史有效维度自动并入 `effective_constraints["focus"]`，防止多轮追问丢失前序条件；若发生变更，自动生成 `constraint_change_notes` 写入 `warnings`。
2. **受控工具循环与后置证据核实（`executor.py`）**：
   - 每次任务通过 `self.registry.scoped(...)` 创建独立计数的预算视图（`max_calls <= 8`），避免并发或跨请求污染。
   - 在初始 `get_entity` / `compare_entities` 完成后，后续再次发起 `search_knowledge` 或 `get_entity` 会计入 `supplement_round`，超过 `max_supplement_rounds`（上限 2 轮）即停止补充查询。
   - 决策循环结束后，若存在尚未核实的 `referenced_evidence_ids` 且仍有剩余预算与时间，**代码自动分批（每次最多 20 个）调用 `get_evidence`** 进行二次核实，无法解析的 ID 记入 `unresolved_evidence_ids` 与 `missing_information`。
3. **结果综合与状态判定（`result_builder.py`）**：
   - 若工具全部失败且无可用实体/证据/比较行，直接返回 `status="failed"`。
   - 若加载了 2 个以上实体但未调用 `compare_entities`，`_build_fallback_comparison_from_entities()` 会按维度确定性生成对比表，并检测多单位不一致（如 `W` 与 `kW`），标记为 `not_comparable` 并附带警告。
   - 最终综合后，严格过滤 `sections[].citation_ids` 与 `comparison` 中不在 `verified_citation_ids` 内的引用 ID；若发生部分工具失败、预算耗尽、超时截断或存在未核实引用且已有部分可用数据，状态降级为 `partial`；全部核实且无部分失败则为 `completed`。

### 3.3 提示词约束 vs 代码强制保证的明确区分

| 约束目标 | 提示词层要求（`prompts.py`） | 代码层强制保证（`config.py` / `registry.py` / `executor.py` / `result_builder.py` / `schemas.py`） |
|---|---|---|
| 只读 4 工具白名单 | 告知 LLM 仅可选用 4 个工具 | `ToolRegistry.register()` 与 `call()` 校验 `ALLOWED_TOOL_NAMES`，非白名单直接抛 `ToolNotAllowedError`；`Executor` 对 LLM 返回的非法工具名直接拦截并记入 `warnings` |
| 调用次数与补充轮次上限 | 要求预算不足时主动返回 `finish` | `AgentConfig.__post_init__` 锁定 `max_tool_calls <= 8`、`max_supplement_rounds <= 2`；`ToolRegistry` 与 `ResearchExecutor` 硬性计数并在达到上限后强制终止循环 |
| 超时与重试上限 | 不适用（非提示词控制） | `AgentConfig` 强制 `tool <= 10s`、`llm <= 60s`、`research <= 180s`、`retries <= 1`；`ToolRegistry.call()` 使用 `ThreadPoolExecutor` 强制单次工具超时返回 `TOOL_TIMEOUT` |
| 禁止编造引用 ID | 要求 `citation_ids` 只能填已核实 `evidence_id` | `ResultBuilder.build()` 与 `_sanitize_comparison_table()` 对照 `verified_citation_ids` 过滤所有非法/未核实 ID 并降级标注；`AgentResponse` 模型校验器强制所有引用 ID 必须存在于 `citations[]` |
| LLM 不可用不伪造报告 | 不适用（模型未运行） | `AgentService.run()` 前置检查 `model_client.is_configured()`，未配置或调用抛 `LLMUnavailableError` 时直接返回 `status="failed", error.code="LLM_UNAVAILABLE"` |
| 缺失值不填为 0 | 要求缺失属性说明“未覆盖”，禁填 0 | `ComparisonCell` 校验器强制 `status="missing"` 时 `value` 必须为 `None`（否则抛 `ValidationError`）；`_build_fallback_comparison_from_entities` 对缺失维度固定填 `value=None, display_value="缺失"` |
| 多轮约束保留 | 要求保留历史有效约束 | `_extract_history_hints()` 与 `ResearchPlanner.create_plan()` 在代码层确定性合并历史维度与显式 `constraints` |
| 事实陈述不偏离工具数据 | 要求仅基于输入上下文综合 | **仅依赖提示词约束与引用过滤**；若 LLM 在自然语言正文中编造未标注引用 ID 的文字描述，代码层无法做语义级事实核查（已通过禁止无依据数值与强制引用可追溯降低风险） |

---

## 4. 输入、输出与接口

### 4.1 对外服务接口（供成员 4 后端路由调用）

- **入口类**：`AgentService`（`backend/app/agent/service.py`）
  - `AgentService.from_env(tool_handlers=..., use_mock_tools=..., model_client=...) -> AgentService`
  - `agent_service.run(request: AgentRequest | dict[str, Any]) -> AgentResponse`（同步执行，兼容成员 4 同构 Pydantic 模型通过 `model_dump()` 适配）
  - `agent_service.is_llm_configured() -> bool`（供 `GET /api/v1/health` 检测配置是否存在，不发起网络请求）
  - `agent_service.last_task_record -> dict[str, Any] | None`（供成员 6 评测与审计读取）

### 4.2 请求与响应核心契约（`backend/app/agent/schemas.py`）

- **`AgentRequest`**：
  - `query: str`（1–2000 字符，非空）
  - `conversation_history: list[ConversationMessage]`（每条含 `role: "user" | "assistant"`、`content`）
  - `constraints: ResearchConstraints`（`extra="forbid"`，含 `entity_types`、`focus`、`deployment_context`、`must_include_evidence`）
- **`AgentResponse`**：
  - `task_id: str`、`status: "completed" | "partial" | "failed"`、`query: str`、`summary: str`
  - `plan: list[PlanStep]`（`step_id`, `description`, `status`）
  - `steps: list[ExecutionStep]`（`step_id`, `tool_name`, `input_summary`, `output_summary`, `status`, `latency_ms`, `evidence_ids`, `error`）
  - `sections: list[ReportSection]`（`title`, `content`, `citation_ids`）
  - `comparison: ComparisonTable`（`columns`, `rows`）
  - `citations: list[CitationItem]`（`evidence_id`, `source_id`, `source_title`, `url`, `published_at`, `excerpt`, `locator`）
  - `missing_information: list[MissingInfoItem]`、`warnings: list[str]`、`error: ErrorDetail | None`

### 4.3 白名单专业工具契约（`ToolRegistry` 调用成员 4）

| 工具名 | 输入模型 | 核心输出与校验 |
|---|---|---|
| `search_knowledge` | `SearchKnowledgeInput(query, entity_types?, limit=10)` | `SearchKnowledgeResultData(items, total)` + `evidence_ids` + `missing_fields` |
| `get_entity` | `GetEntityInput(entity_id)` | `GetEntityResultData(entity_id, entity_type, name, aliases, summary, attributes, related_entities)` |
| `get_evidence` | `GetEvidenceInput(evidence_ids[1..20])` | `GetEvidenceResultData(items: [EvidenceItem])` + `missing_fields`（未解析 ID） |
| `compare_entities` | `CompareEntitiesInput(entity_ids[2..8], dimensions[1..20])` | `CompareEntitiesResultData(entities, rows)` + `warnings`（口径/单位冲突） |

`ToolRegistry.call()` 先按冻结契约校验入参，再通过 `_adapt_handler_input()` 自动适配成员 4 函数的类型注解（支持同构 Pydantic 模型或 `dict`），返回后经 `_normalize_tool_result()` 按 `contracts/tool-result.schema.json` 再次校验。

---

## 5. 数据结构与持久化

本模块为**无状态计算与编排层**，不直接拥有数据库表，也不做业务知识持久化（知识实体与证据持久化由成员 4 负责）。

本模块仅维护运行态审计数据结构：
- **内存态**：`ExecutionState`（单次请求生命周期内聚合实体、比较表、已核实/未核实证据、步骤日志与警告）及 `AgentService._last_task_record`（保存最近一次任务的 `task_id`、`prompt_version`、`status`、`duration_ms`、`plan`、`tool_calls`、`citation_ids`、`missing_information`、`warnings`、`error`）。
- **可选文件态**：当环境变量 `AGENT_EXECUTION_LOG_PATH` 非空时，`AgentService._persist_record()` 将脱敏后的任务审计记录以 UTF-8 JSONL 格式追加写入指定路径，便于成员 6 评测归档与复现。

---

## 6. 异常、边界与安全处理

1. **环境变量与上限钳制（`config.py`）**：`_bounded_int_env()` 与 `AgentConfig.__post_init__` 强制所有超时与重试配置不得突破冻结上限；`OpenAICompatibleModelClient` 对云端 Provider 要求 `LLM_API_KEY` 非空，仅对 `ollama` / `local` / `vllm` / `lmstudio` 允许无 Key 访问。
2. **LLM 异常与重试（`model_client.py`）**：仅对瞬态网络错误或 HTTP 429 / 500 / 502 / 503 / 504 重试最多 1 次（`llm_max_retries <= 1`）；HTTP 400/401/403/404 或重试耗尽均抛出 `LLMUnavailableError`，由 `AgentService.run()` 转为 `status="failed", error.code="LLM_UNAVAILABLE"`。
3. **工具超时、异常与契约损坏防护（`registry.py`）**：
   - 使用 `ThreadPoolExecutor(max_workers=1)` 包装同步工具调用，`future.result(timeout=...)` 超时立即返回 `ToolResult(ok=False, error.code="TOOL_TIMEOUT")`；
   - 捕获参数校验失败（`TOOL_INVALID_INPUT`）、未注册工具（`TOOL_NOT_REGISTERED`）、执行异常（`TOOL_EXECUTION_ERROR`）和返回格式非法（`TOOL_INVALID_OUTPUT`），均以结构化 `ToolResult(ok=False)` 返回给 `Executor` 处理，不崩溃主流程。
4. **脱敏与只读安全**：`_summarize_arguments()` 自动将键名含 `key`/`token`/`secret`/`password` 的参数替换为 `<redacted>`；`ToolRegistry` 仅允许 4 个只读工具，杜绝写操作越权。

---

## 7. 关键设计选择与取舍

1. **单 Agent 同步状态机编排 vs 多 Agent 异步框架**：
   - **选择**：采用轻量的单 Agent 同步三阶段管线（Planner → Bounded Executor → ResultBuilder），不引入 LangGraph/CrewAI 等重型框架。
   - **依据**：符合规范第 6.6 节同步调用要求，调试链路短、状态确定性强、无额外外部依赖冲突，便于成员 4 的 FastAPI 同步路由直接集成。
2. **标准库 `urllib` 实现 `OpenAICompatibleModelClient` vs 绑定特定厂商 SDK**：
   - **选择**：基于 Python 标准库 `urllib.request` 实现 OpenAI 兼容 `/chat/completions` 客户端。
   - **依据**：不向全组强制引入 `openai` 或特定厂商 SDK 依赖，同时兼容 OpenAI、DeepSeek、通义千问、硅基流动、Ollama、vLLM 等服务；缺点是若后续需原生 Anthropic Messages 协议，需在 `model_client.py` 增加适配子类。
3. **提示词约束 + 代码确定性守卫双层防护**：
   - **选择**：在 LLM 规划、工具循环与报告综合之后，均增加确定性校验/清洗层（约束合并、后置 `get_evidence` 核实、`citation_ids` 过滤、回退比较表单位冲突检测、`AgentResponse` 模型校验）。
   - **依据**：仅靠提示词无法杜绝 LLM 漏传多轮条件、编造 `evidence_id` 或将缺失值填为 0，双层防护可确保输出 100% 满足 `contracts/` 机器契约。
4. **跨模块 Pydantic 模型解耦适配**：
   - **选择**：`AgentService.run()` 与 `ToolRegistry._adapt_handler_input()` 通过 `model_dump()` 与类型注解反射适配成员 4 的 Pydantic 模型。
   - **依据**：成员 3 与成员 4 并行开发时各自维护模块内模型，无需跨模块互相 import 对方内部 Schema 类即可零改动对接。

---

## 8. 与其他模块的依赖关系

| 关联方 | 依赖方向与接口关系 | 当前对齐与待确认点 |
|---|---|---|
| **成员 1（张钊）** | 遵循 `docs/architecture/G02_开发接口与任务交接规范_v1.3.md` 与 `contracts/` 冻结 Schema | 无冲突；需由成员 1 协调合并各功能分支并统一系统集成入口 |
| **成员 2（宁文洁）** | 间接依赖其提供并经审核发布的标准属性键与产业知识样本（含 `Evidence` 与 `Source`） | 6 个标准比较键已在 `config.py` 冻结对齐；**【待确认】** 真实 60+ 条知识数据入库后的检索召回与单位/口径覆盖情况 |
| **成员 4（潘阔）** | 被成员 4 的 `POST /api/v1/research/run` 调用；`ToolRegistry` 调用成员 4 的 4 个同步只读工具 | 已通过 `test_registry_interoperates_with_external_member4_pydantic_models` 验证跨模型适配；**【待确认】** 在集成分支合入后验证真实 SQLite 工具链端到端返回 |
| **成员 5（王健宇）** | 前端消费 `AgentResponse` 的 `status`、`plan`、`steps`、`sections`、`comparison`、`citations`、`missing_information`、`warnings`、`error` | 字段结构与 `contracts/agent-response.schema.json` 一致 |
| **成员 6（陈昊）** | 提供 `last_task_record`、`AGENT_EXECUTION_LOG_PATH` 及 `evaluation/scripts/run_agent_samples.py` 评测脚本 | **【待确认】** 真实 LLM Key 配置后共同完成 24 条固定任务集评测与部署回归 |

---

## 9. 实现状态与验证依据

### 9.1 功能实现状态

| 能力项 | 状态 | 说明与代码依据 |
|---|---|---|
| 冻结配置与运行上限 | **【已实现】** | `backend/app/agent/config.py`（`AgentConfig`） |
| Pydantic 强类型契约模型 | **【已实现】** | `backend/app/agent/schemas.py`（对齐 `contracts/*.schema.json`） |
| 4 工具白名单注册表与超时/预算控制 | **【已实现】** | `backend/app/agent/registry.py`（`ToolRegistry`） |
| 同步 OpenAI 兼容 LLM 客户端 | **【已实现】** | `backend/app/agent/model_client.py`（`OpenAICompatibleModelClient`） |
| 多轮约束合并与研究规划 | **【已实现】** | `backend/app/agent/planner.py`（`ResearchPlanner`） |
| 受控工具执行与自动证据核实 | **【已实现】** | `backend/app/agent/executor.py`（`ResearchExecutor`） |
| 证据化综合与确定性守卫 | **【已实现】** | `backend/app/agent/result_builder.py`（`ResultBuilder`） |
| 真实 LLM + 真实后端 24 条固定任务评测 | **【已实现，未验证】** | 代码与 `evaluation/scripts/run_agent_samples.py` 就绪，待集成分支合入真实数据与配置真实 LLM Key 后执行 |

### 9.2 实际验证记录（2026-11-30 在 `feature/m3-research-agent` 分支实测）

1. **公共机器契约校验**：执行 `python scripts/validate_contracts.py` → **`G02 CONTRACT VALIDATION: PASS`**（覆盖 12 份 JSON Schema、4 份公开样例、4 组工具输入/结果样例、`AgentResponse` 引用关联与 OpenAPI 路径校验）。
2. **模块单元测试与契约测试**：执行 `python -m pytest backend/tests/agent -v` → **`23 passed in 2.26s`**，覆盖：
   - `test_agent_workflows.py`（8 项）：单对象研究、多对象比较与单位不一致、多轮追问约束保留、来源冲突不静默合并、未解析/伪造引用降级过滤、部分失败 vs 全部失败、8 次调用预算上限、LLM 未配置/不可用不伪造成功；
   - `test_model_client.py`（4 项）：本地/远端配置检查、未配置抛 `LLMUnavailableError`、JSON/Markdown 围栏解析、503 瞬态错误重试 1 次；
   - `test_registry.py`（6 项）：白名单与同步强制、参数校验与日志、工具超时返回 `TOOL_TIMEOUT`、预算隔离、跨模块 Pydantic 模型互操作、非法输出拦截；
   - `test_schemas_contract.py`（5 项）：公开样例往返校验、非法约束拦截、错误与引用不变式、冻结上限强制校验。
3. **离线冒烟样例脚本**：执行 `python evaluation/scripts/run_agent_samples.py --mode smoke`（基于 `ScriptedModelClient` 与 `mock_tools.py`）→ **4 类场景全部 PASS**（`single_entity`、`multi_entity_comparison`、`requirement_analysis`、`multiturn_followup`）。

---

## 10. 待确认事项

1. **【待确认】真实后端工具与真实知识库联调**：需在集成分支中将成员 4 的 `backend/app/tools/*` 与成员 2 的 60+ 条真实知识数据接入 `AgentService`，验证真实数据库检索、实体详情与跨实体比较返回。
2. **【待确认】真实 LLM 评测与提示词调优**：当前分支测试使用确定性 `ScriptedModelClient` 与合成 Mock 数据；需配置真实 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` 后，由成员 3 与成员 6 共同运行 24 条固定任务评测并记录真实通过率与延迟。
3. **【待确认】模型协议兼容性**：若项目最终选用的大模型服务不提供 OpenAI 兼容 `/chat/completions` 接口，需在 `model_client.py` 中补充对应协议适配器。

---

## 11. 代码依据索引

- 模块导出与配置：`backend/app/agent/__init__.py`、`backend/app/agent/config.py`
- 契约模型：`backend/app/agent/schemas.py`、`contracts/agent-request.schema.json`、`contracts/agent-response.schema.json`、`contracts/tool-result.schema.json`、`contracts/tools/*.schema.json`
- 工具注册与隔离：`backend/app/agent/registry.py`（`ToolRegistry`、`build_default_registry`）
- 模型适配与提示词：`backend/app/agent/model_client.py`（`OpenAICompatibleModelClient`）、`backend/app/agent/prompts.py`（`PROMPT_VERSION = "v1.0.0"`）
- 编排与综合：`backend/app/agent/planner.py`、`backend/app/agent/executor.py`、`backend/app/agent/result_builder.py`、`backend/app/agent/service.py`
- 测试与评测：`backend/tests/agent/test_agent_workflows.py`、`test_model_client.py`、`test_registry.py`、`test_schemas_contract.py`、`evaluation/scripts/run_agent_samples.py`、`docs/api/agent-contracts.md`

---

## 附：AI 使用说明

本模块设计说明由成员 3（林哈利）借助 AI Coding Agent 生成并经人工核验：
1. **AI 参与环节**：基于 `G02_系统设计报告分工与AI编写规范.md` 要求，读取 `feature/m3-research-agent` 分支下的全部 `backend/app/agent/` 源码、`backend/tests/agent/` 测试、`docs/api/agent-contracts.md` 及 `contracts/` 契约文件，梳理模块结构、执行时序、代码与提示词约束边界，并撰写本设计说明。
2. **人工/实测核验**：已逐项核对文中所涉文件名、类名、函数名、环境变量名与错误码均与 `07c8430` 提交源码一致；并在本地实际运行 `scripts/validate_contracts.py`、`pytest backend/tests/agent -v`（23 passed）及 `evaluation/scripts/run_agent_samples.py --mode smoke`（4 scenarios passed），明确区分已通过的离线/契约验证与尚待真实 LLM/真实后端联调验证的事项。
