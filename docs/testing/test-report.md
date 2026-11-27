# G02 系统测试报告

- 测试人：成员6 陈昊
- 生成时间：2026-11-22T13:32:24Z
- 被测提交：仓库不是 Git 工作区，没有 commit
- 结论：**不能进入最终验收**
- `release_ready`：false

本报告由 `scripts/redeploy_verify.py` 根据同一次门禁结果生成。状态只有 PASS、FAIL、BLOCKED。没有执行的端到端、性能和固定任务记为 BLOCKED，不记为通过。

## 环境

| 项 | 值 |
| --- | --- |
| 操作系统 | Windows-11-10.0.26200-SP0 |
| Python | 3.13.7 |
| Python 路径 | C:\Users\chenny\Desktop\SEManagement-main\.venv\Scripts\python.exe |
| Node.js | v22.19.0 |
| API | http://127.0.0.1:8000 |

冻结基线是 Python 3.11.x 和 Node.js 20。测试工具可以在其他版本上检查契约和任务文件；这不表示运行环境已经满足基线。

## 执行命令

- `.venv\Scripts\python.exe -m pytest --junitxml=evaluation\results\pytest-junit.xml`
- `.venv\Scripts\python.exe scripts\validate_contracts.py`
- `.venv\Scripts\python.exe evaluation\scripts\validate_tasks.py`
- `.venv\Scripts\python.exe scripts\run_local.py --check`
- `.venv\Scripts\python.exe scripts\redeploy_verify.py --junit evaluation\results\pytest-junit.xml`

## 门禁结果

| id | defect_id | severity | status | name | actual |
| --- | --- | --- | --- | --- | --- |
| contract-validator | DEF-001 | blocker | PASS | 机器契约校验 | 退出码 0；Validated 12 JSON Schemas, 4 public examples, 4 tool input fixtures, 4 tool result fixtures, ToolResult variants, Dataset cross-record references, AgentResponse citation references, and the exact OpenAPI path/ref surface. |
| fixed-tasks | DEF-002 | blocker | PASS | 24 条 Agent 固定任务 | 24 条，分布 {'A': 6, 'B': 6, 'C': 6, 'D': 6} |
| python-version | DEF-003 | blocker | FAIL | Python 运行时 | 3.13.7 |
| node-version | DEF-004 | blocker | FAIL | Node.js 运行时 | v22.19.0 |
| backend-entry | DEF-005 | blocker | FAIL | 后端启动入口 | backend/app/main.py 没有 FastAPI( 应用 |
| frontend-entry | DEF-006 | blocker | FAIL | 前端启动入口 | frontend/package.json 为空或不存在 |
| backend-requirements | DEF-007 | blocker | FAIL | 后端依赖清单 | backend/requirements.txt 缺失或为空 |
| env-example | DEF-008 | blocker | PASS | 环境变量模板 | .env.example 含冻结的模型与超时配置 |
| python-version-file | DEF-009 | major | FAIL | Python 版本文件 | .python-version 缺失 |
| nvmrc | DEF-010 | major | FAIL | Node 版本文件 | .nvmrc 缺失 |
| readme-runbook | DEF-011 | major | PASS | README 运行说明入口 | README.md 指向部署说明 |
| knowledge-seed | DEF-012 | blocker | FAIL | 可导入知识样本 | data/ 下没有 JSON、CSV 或 JSONL 知识样本 |
| health-endpoint | DEF-013 | blocker | FAIL | 健康检查 | http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out> |
| basic-performance | DEF-014 | major | BLOCKED | 基本性能测试 | 未测量。健康检查没有通过，不能把未执行写成性能通过 |
| deployment-scripts | DEF-015 | blocker | PASS | 部署脚本 | 四个部署入口都存在且 Python 脚本可编译 |

## 十二条验收阻塞项

| id | defect_id | status | rule | actual |
| --- | --- | --- | --- | --- |
| BKR-01 | DEF-101 | BLOCKED | 未发布数据进入 Agent 正式查询 | API 未启动，产品侧用例没有执行 |
| BKR-02 | DEF-102 | BLOCKED | Agent 直接访问数据库或绕过工具白名单 | API 未启动，产品侧用例没有执行 |
| BKR-03 | DEF-103 | BLOCKED | 关键事实没有来源证据却被表达为确定事实 | API 未启动，产品侧用例没有执行 |
| BKR-04 | DEF-104 | BLOCKED | Evidence ID 无法定位到 Source 和原文位置 | API 未启动，产品侧用例没有执行 |
| BKR-05 | DEF-105 | BLOCKED | 缺失值被错误填成 0 或被模型编造 | API 未启动，产品侧用例没有执行 |
| BKR-06 | DEF-106 | BLOCKED | 比较不同单位或口径却没有任何提示 | API 未启动，产品侧用例没有执行 |
| BKR-07 | DEF-107 | BLOCKED | 工具失败后 Agent 仍声称调用成功 | API 未启动，产品侧用例没有执行 |
| BKR-08 | DEF-108 | BLOCKED | Agent 可以无限调用工具 | API 未启动，产品侧用例没有执行 |
| BKR-09 | DEF-109 | BLOCKED | Agent 自动发布、覆盖或删除正式知识 | API 未启动，产品侧用例没有执行 |
| BKR-10 | DEF-110 | BLOCKED | LLM 不可用时用固定文本冒充真实 Agent 结果 | API 未启动，产品侧用例没有执行 |
| BKR-11 | DEF-111 | BLOCKED | 前端显示的结果与后端真实返回不一致 | API 未启动，产品侧用例没有执行 |
| BKR-12 | DEF-112 | FAIL | 其他成员无法按照说明在自己的环境启动系统 | 启动前检查未通过，系统不能按冻结端口启动 |

判定规则本身由回归测试固定。规则测试通过，只说明检查器工作正常；产品侧用例没有执行时，上表保持 BLOCKED 或 FAIL。

## 自动化测试

- 收集用例：46
- PASS：43
- FAIL：0
- BLOCKED：3
- 其他跳过：0

阻塞用例：

- `tests.e2e.test_live_flows::test_live_research_example_matches_response_rules`：BLOCKED: http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>
- `tests.e2e.test_live_flows::test_live_import_preview_rejects_unknown_entity_type`：BLOCKED: http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>
- `tests.performance.test_basic_performance::test_health_and_entity_list_latency`：BLOCKED: http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>

## 记录

### DEF-001 机器契约校验

- Test ID：contract-validator
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：耗时 0.60s；scripts/validate_contracts.py
- Expected：python scripts/validate_contracts.py 退出码 0
- Actual：退出码 0；Validated 12 JSON Schemas, 4 public examples, 4 tool input fixtures, 4 tool result fixtures, ToolResult variants, Dataset cross-record references, AgentResponse citation references, and the exact OpenAPI path/ref surface.
- Evidence：耗时 0.60s；scripts/validate_contracts.py
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-002 24 条 Agent 固定任务

- Test ID：fixed-tasks
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：evaluation/tasks/agent_tasks.jsonl
- Expected：四类各不少于 6 条，且每条都能组成合法 AgentRequest
- Actual：24 条，分布 {'A': 6, 'B': 6, 'C': 6, 'D': 6}
- Evidence：evaluation/tasks/agent_tasks.jsonl
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-003 Python 运行时

- Test ID：python-version
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：C:\Users\chenny\Desktop\SEManagement-main\.venv\Scripts\python.exe
- Expected：Python 3.11.x
- Actual：3.13.7
- Evidence：C:\Users\chenny\Desktop\SEManagement-main\.venv\Scripts\python.exe
- Status：FAIL
- Defect ID：DEF-003
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-004 Node.js 运行时

- Test ID：node-version
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：node --version
- Expected：Node.js 20
- Actual：v22.19.0
- Evidence：node --version
- Status：FAIL
- Defect ID：DEF-004
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-005 后端启动入口

- Test ID：backend-entry
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：backend/app/main.py
- Expected：backend/app/main.py 定义 FastAPI 应用
- Actual：backend/app/main.py 没有 FastAPI( 应用
- Evidence：backend/app/main.py
- Status：FAIL
- Defect ID：DEF-005
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-006 前端启动入口

- Test ID：frontend-entry
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：frontend/package.json
- Expected：frontend/package.json 含 scripts.dev
- Actual：frontend/package.json 为空或不存在
- Evidence：frontend/package.json
- Status：FAIL
- Defect ID：DEF-006
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-007 后端依赖清单

- Test ID：backend-requirements
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：backend/requirements.txt
- Expected：backend/requirements.txt 是唯一后端依赖入口且非空
- Actual：backend/requirements.txt 缺失或为空
- Evidence：backend/requirements.txt
- Status：FAIL
- Defect ID：DEF-007
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-008 环境变量模板

- Test ID：env-example
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：.env.example
- Expected：.env.example 只含占位符，超时等于冻结值
- Actual：.env.example 含冻结的模型与超时配置
- Evidence：.env.example
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-009 Python 版本文件

- Test ID：python-version-file
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：.python-version
- Expected：仓库提交经团队验证的 .python-version，内容为 3.11.x
- Actual：.python-version 缺失
- Evidence：.python-version
- Status：FAIL
- Defect ID：DEF-009
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-010 Node 版本文件

- Test ID：nvmrc
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：.nvmrc
- Expected：.nvmrc 固定主版本 20
- Actual：.nvmrc 缺失
- Evidence：.nvmrc
- Status：FAIL
- Defect ID：DEF-010
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-011 README 运行说明入口

- Test ID：readme-runbook
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：README.md
- Expected：README 指向 docs/operations/deployment.md
- Actual：README.md 指向部署说明
- Evidence：README.md
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-012 可导入知识样本

- Test ID：knowledge-seed
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：data/
- Expected：data/ 中至少有可供导入的 JSON 或 CSV 样本；有效词条目标不少于 60
- Actual：data/ 下没有 JSON、CSV 或 JSONL 知识样本
- Evidence：data/
- Status：FAIL
- Defect ID：DEF-012
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-013 健康检查

- Test ID：health-endpoint
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：http://127.0.0.1:8000/api/v1/health
- Expected：GET /api/v1/health 返回 ok/data.status/database/llm_configured/request_id
- Actual：http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>
- Evidence：http://127.0.0.1:8000/api/v1/health
- Status：FAIL
- Defect ID：DEF-013
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-014 基本性能测试

- Test ID：basic-performance
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>
- Expected：顺序 20 次 GET /api/v1/health，p95 < 1000ms，单次 < 3000ms；顺序 10 次实体列表，p95 < 2000ms
- Actual：未测量。健康检查没有通过，不能把未执行写成性能通过
- Evidence：http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>
- Status：BLOCKED
- Defect ID：DEF-014
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z

### DEF-015 部署脚本

- Test ID：deployment-scripts
- Build/Commit：仓库不是 Git 工作区，没有 commit
- Environment：Windows-11-10.0.26200-SP0；Python 3.13.7；Node v22.19.0
- Input：scripts/
- Expected：run_local.py/.ps1/.sh 与 redeploy_verify.py 存在
- Actual：四个部署入口都存在且 Python 脚本可编译
- Evidence：scripts/
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-22T13:32:24Z


## 发布判断

最终发布版需要门禁和十二条验收阻塞项全部为 PASS。当前结论是不能进入最终验收。成员 6 不通过改写预期、预写成功回答或替其他模块补业务实现来改变这个结论。
