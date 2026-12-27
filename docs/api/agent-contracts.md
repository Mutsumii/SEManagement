# G02 研究 Agent 接口与模块交接说明（Member 3：林哈利）

- **维护责任人**：成员 3 林哈利（接口协调：成员 1 张钊）
- **模块目录**：`backend/app/agent/`
- **遵循规范**：`docs/architecture/G02_开发接口与任务交接规范_v1.3.md` 与 `contracts/` 下的冻结 JSON Schema
- **当前提示词/编排策略版本**：`v1.3.0`（维护于 `backend/app/agent/prompts.py`）

---

## 1. 模块边界与目录结构

成员 3 仅维护研究 Agent 编排层，**不直接访问 SQLite、不写 SQL、不修改知识数据、不越权调用写操作**：

```text
backend/app/agent/
├── __init__.py          # 对外统一导出 AgentService / ToolRegistry / Pydantic 契约模型
├── config.py            # 冻结执行上限（8 次调用 / 2 轮补充 / 10s 工具 / 60s LLM / 180s 总超时 / 1 次重试）
├── schemas.py           # 严格对齐 contracts/*.schema.json 的 Pydantic v2 模型
├── registry.py          # 冻结接口 ToolRegistry（4 工具白名单、参数校验、超时保护、预算隔离、日志）
├── model_client.py      # 统一同步 LLM 适配层（OpenAI 兼容接口；不可用时抛 LLMUnavailableError，禁止伪造报告）
├── prompts.py           # 版本化提示词模板与 PROMPT_CHANGELOG
├── planner.py           # 任务理解、多轮约束合并/保持（防 R7 丢失）、研究计划生成
├── executor.py          # 受控工具执行循环、自动证据核实、未解析证据降级、来源冲突检测
├── result_builder.py    # 证据化报告综合与确定性契约守卫（禁编造引用、禁将缺失值填为 0）
├── service.py           # 同步 AgentService 入口与结构化任务审计日志
└── mock_tools.py        # 仅用于并行开发与自测的合成 Mock 工具（默认关闭，不计入 60 条真实知识）
```

---

## 2. 上下游接口对接方式

### 2.1 与成员 4（后端 / FastAPI / 专业工具）的对接

#### 方式一：显式注入成员 4 的四个真实同步工具（推荐）

成员 4 在 `POST /api/v1/research/run` 中按如下方式直接集成：

```python
from app.agent import AgentService, build_default_registry
from app.tools.search_knowledge import search_knowledge
from app.tools.get_entity import get_entity
from app.tools.get_evidence import get_evidence
from app.tools.compare_entities import compare_entities

registry = build_default_registry(
    handlers={
        "search_knowledge": search_knowledge,
        "get_entity": get_entity,
        "get_evidence": get_evidence,
        "compare_entities": compare_entities,
    }
)
agent_service = AgentService(registry=registry)


@router.post("/api/v1/research/run")
def run_research(payload: AgentRequest) -> AgentResponse:
    # 同步执行，返回严格符合 contracts/agent-response.schema.json 的 AgentResponse
    return agent_service.run(payload)
```

> **跨模块 Pydantic 模型兼容说明**：
> - `ToolRegistry.call()` 先用冻结契约校验参数，再自动适配成员 4 函数类型注解中的输入模型（或在 `register()` 中显式传入 `input_model`）；
> - 成员 4 返回的 `ToolResult` 可以是成员 4 自己的 Pydantic 模型或 `dict`，`ToolRegistry` 会自动归一化并按 `contracts/tool-result.schema.json` 及 `contracts/tools/*.result.schema.json` 校验；
> - `AgentService.run()` 同样兼容 `dict`、`app.agent.AgentRequest` 或成员 4 的同构 Pydantic 请求对象；
> - `GET /api/v1/health` 可调用 `agent_service.is_llm_configured()` 检查 `llm_configured`（不产生网络调用）。

#### 方式二：自动发现 `app.tools.*`

若成员 4 按规范第 2 章路径实现 `app.tools.{search_knowledge,get_entity,get_evidence,compare_entities}` 四个同名函数，可直接调用：

```python
agent_service = AgentService.from_env()  # 默认 use_mock_tools=False，自动加载真实工具
```

---

### 2.2 与成员 5（前端）的对接

- 接口路径：`POST /api/v1/research/run`（同步 HTTP 200 返回 `AgentResponse`，请求体非法返回 422）。
- 状态渲染：
  - `completed`：流程正常完成，`error` 必为 `null`（可能含 `missing_information` 和 `warnings`，前端必须展示）；
  - `partial`：部分工具失败、达到 8 次预算或部分证据未核实，但已有可追溯部分结果，`error` 为 `null`；
  - `failed`：模型不可用（`LLM_UNAVAILABLE`）、所有工具失败或超时无可用结果，`error` 必为 `{code, message, retryable}`，前端不得渲染为成功报告。
- 比较表：`comparison` 固定 `{columns, rows}`，前端直接渲染，禁止从 `sections` 自然语言解析表格。
- 证据追溯：`sections[].citation_ids`、`steps[].evidence_ids`、`comparison.rows[].values[].evidence_ids` 均为 `Evidence ID`（非 `Source ID`），且均可在 `citations[]` 中解析；前端亦可调用 `GET /api/v1/evidence/{evidence_id}` 获取权威详情。

---

### 2.3 与成员 6（测试评测与部署）的对接

- 每次 `agent_service.run(...)` 结束后，可通过 `agent_service.last_task_record` 读取包含 `task_id`、`prompt_version`、`duration_ms`、`plan`、`tool_calls`（含耗时、参数摘要、状态、证据 ID）、`citation_ids`、`error` 的结构化审计记录。
- 设置环境变量 `AGENT_EXECUTION_LOG_PATH=<path.jsonl>` 可自动将每次任务审计记录按 JSONL 追加落盘，便于评测归档与缺陷复现。
- 本地未接入真实数据库时可显式传入 `AGENT_USE_MOCK_TOOLS=true`（仅限联调与单元测试；最终集成与验收默认 `false`）。

---

## 3. 环境变量配置（冻结）

与规范第 7.8 节完全一致（真实密钥仅放本地 `.env`，严禁提交 Git）：

```dotenv
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=your-api-key-here
LLM_MODEL=gpt-4o-mini
LLM_TIMEOUT_SECONDS=60
LLM_MAX_RETRIES=1
TOOL_TIMEOUT_SECONDS=10
RESEARCH_TIMEOUT_SECONDS=180
```

> `AgentConfig` 会强制将超时与重试参数限制在冻结上限以内（`LLM<=60s`, `RETRIES<=1`, `TOOL<=10s`, `RESEARCH<=180s`, `MAX_TOOL_CALLS<=8`, `MAX_SUPPLEMENT_ROUNDS<=2`）。

---

## 4. 提示词与策略版本记录

| 版本 | 日期 | 修改人 | 变更说明 | 回归要求 |
|---|---|---|---|---|
| `v1.0.0` | 2026-11-22 | 林哈利 | 初版冻结契约提示词与单 Agent 编排策略：任务理解与多轮约束合并、白名单 4 工具受控调度、证据自动核实与冲突/口径检测、禁止幻觉与禁止 0 填缺失值守卫 | 已通过 `backend/tests/agent/` 全部 23 项单测及 4 类离线冒烟样例契约校验 |
| `v1.1.0` | 2026-11-28 | G02 系统集成 | 显式 entity_id 先经 `get_entity` 核查；比较前预加载详情；为比较/证据保留预算；无证据单元格降级 | 真实模型 24 条任务无 FAIL；23 条结构通过，D-06 因模型可用按规则 BLOCKED |
| `v1.2.0` | 2026-11-29 | G02 系统集成 | 增加只读 `recommend_entities` 工具和推荐证据核验 | 升级功能与契约测试 |
| `v1.3.0` | 2026-12-23 | G02 Engineering | 将服务端核实的前序结果投影传入 Planner、工具决策与综合 Prompt，并与未受信对话历史分离 | TASK-003 集成测试与前端请求测试 |
| `v1.10.0` | 2026-12-27 | G02 Engineering | 工具决策示例与共享 `call_tool` 动作定义对齐；错误外层动作不执行、不自动 finish，可在累计上限内纠正一次并回传短错误 | TASK-015 协议恢复、方法事件、引用绑定与既有回归 |
| `v1.11.0` | 2026-12-27 | G02 Engineering | 内部动作改为显式扁平字段，去掉 `parameters` 包装歧义；真实模型误套 `call_tool` 外壳时回传明确纠错 | TASK-018 方法发现真实模型探针与 TASK-015 协议回归 |
| `v1.12.0` | 2026-12-27 | G02 Engineering | 搜索候选与用户目标实体分离；可恢复协议纠错只进审计；非目标候选和 incidental 覆盖说明不再污染比较表/缺失项 | TASK-018 H100 真实问题复测、目标范围与协议回归 |

> 后续每次修改 `prompts.py`、工具描述或编排策略，必须同步递增 `PROMPT_VERSION`、更新上表并通知成员 6 执行回归测试。

---

## 5. 自测命令与交付样例

```bash
# 1. 验证公共机器契约
.venv/bin/python scripts/validate_contracts.py

# 2. 运行成员 3 全部单元测试与契约校验（23 项）
.venv/bin/pytest -v backend/tests/agent/

# 3. 运行 4 类核心场景离线冒烟样例（单对象、多对象比较、需求分析、多轮追问）
.venv/bin/python evaluation/scripts/run_agent_samples.py --mode smoke
```

### 工具调用日志样例（`last_task_record.tool_calls`）

```json
{
  "tool_name": "compare_entities",
  "arguments_summary": "entity_ids=['product-demo-a', 'product-demo-b'], dimensions=['memory_capacity_gb', 'interconnect', 'power_consumption_w']",
  "ok": true,
  "latency_ms": 2,
  "evidence_ids": [
    "evidence-demo-001",
    "evidence-demo-002",
    "evidence-demo-004",
    "evidence-demo-006",
    "evidence-demo-007"
  ],
  "missing_fields": [
    "product-demo-b:memory_capacity_gb"
  ],
  "warnings": [
    "维度 'power_consumption_w' 存在不一致单位 (W, kW)，不可直接数值比较。"
  ],
  "error_code": null,
  "error_message": null
}
```

---

## 6. 已知限制与后续联调项

1. 当前仓库中成员 4 的真实工具（`backend/app/tools/*`）与成员 2 的真实知识数据尚未合入，因此本分支自测基于 `backend/app/agent/mock_tools.py` 合成样例与确定性 `ScriptedModelClient` 完成；
2. 成员 4 交付真实工具并合入集成分支后，只需调用 `build_default_registry(handlers=...)` 或 `AgentService.from_env()` 即可零改动切至真实工具链，再由成员 3 与成员 6 使用真实 LLM Key 执行 24 条固定任务集评测；
3. 当前 `OpenAICompatibleModelClient` 默认对接 OpenAI 兼容 `/chat/completions` 接口（覆盖 OpenAI、DeepSeek、通义千问、硅基流动、vLLM、Ollama 等）；若全组最终确认使用非 OpenAI 兼容协议（如原生 Anthropic Messages API），可在 `model_client.py` 中增加对应适配子类，不影响上层 Agent 接口。
