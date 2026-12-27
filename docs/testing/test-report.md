# G02 系统测试报告

> 历史快照：本报告生成于 2026-11-29，其中 Node.js 20 期望已被 2026-12-27 的 Node 26 基线取代。当前门禁以 `.nvmrc`、`scripts/run_local.py --check` 和 `REPORT-004/010/011` 为准。

- 测试人：成员6 陈昊
- 生成时间：2026-11-29T13:24:53Z
- 被测提交：4a245a8f2745eaed01357b30159f8a458dab8153
- 结论：**不能进入最终验收**
- `release_ready`：false

本报告由 `scripts/redeploy_verify.py` 根据同一次门禁结果生成。状态只有 PASS、FAIL、BLOCKED。没有执行的端到端、性能和固定任务记为 BLOCKED，不记为通过。

## 环境

| 项 | 值 |
| --- | --- |
| 操作系统 | Windows-10-10.0.26200-SP0 |
| Python | 3.11.18 |
| Python 路径 | D:\0x00zju资料合集\SEM\SEManagement\.venv311\Scripts\python.exe |
| Node.js | v26.13.1 |
| API | http://127.0.0.1:8000 |

冻结基线是 Python 3.11.x 和 Node.js 20。测试工具可以在其他版本上检查契约和任务文件；这不表示运行环境已经满足基线。

## 执行命令

- `.venv311\Scripts\python.exe -m pytest backend\tests tests -q --junitxml=evaluation\results\pytest-junit.xml`
- `npm run build`
- `npm run test:e2e`
- `python scripts/validate_contracts.py`
- `python scripts/audit_parallel_contract.py`

## 门禁结果

| id | defect_id | severity | status | name | actual |
| --- | --- | --- | --- | --- | --- |
| contract-validator | DEF-001 | blocker | PASS | 机器契约校验 | 退出码 0；Validated 14 JSON Schemas, 4 public examples, 5 tool input fixtures, 5 tool result fixtures, ToolResult variants, Dataset cross-record references, AgentResponse citation references, and the exact OpenAPI path/ref surface. |
| fixed-tasks | DEF-002 | blocker | PASS | 24 条 Agent 固定任务 | 24 条，分布 {'A': 6, 'B': 6, 'C': 6, 'D': 6} |
| statistical-acceptance | DEF-016 | blocker | PASS | 固定任务统计验收 | 96/96 PASS；Wilson95=[0.9615244121423243, 1.0]；hard_violations=0；E2E-A=4/4；E2E-B=4/4 |
| python-version | DEF-003 | blocker | PASS | Python 运行时 | 3.11.18 |
| node-version | DEF-004 | blocker | FAIL | Node.js 运行时 | v26.13.1 |
| backend-entry | DEF-005 | blocker | PASS | 后端启动入口 | 已发现 FastAPI( 应用 |
| frontend-entry | DEF-006 | blocker | PASS | 前端启动入口 | frontend/package.json 含 scripts.dev |
| backend-requirements | DEF-007 | blocker | PASS | 后端依赖清单 | backend/requirements.txt 存在 |
| env-example | DEF-008 | blocker | PASS | 环境变量模板 | .env.example 含冻结的模型与超时配置 |
| python-version-file | DEF-009 | major | PASS | Python 版本文件 | 3.11.18 |
| nvmrc | DEF-010 | major | PASS | Node 版本文件 | 20 |
| readme-runbook | DEF-011 | major | PASS | README 运行说明入口 | README.md 指向部署说明 |
| knowledge-seed | DEF-012 | blocker | PASS | 可导入知识样本 | data/seed/poc/midterm-poc-dataset.json 含 60 个实体；另发现 0 个数据文件 |
| health-endpoint | DEF-013 | blocker | PASS | 健康检查 | {"ok": true, "data": {"status": "ok", "database": "ok", "llm_configured": true}, "request_id": "req_0e6c08c0ff5544c0931a130d86b3fe0b"} |
| basic-performance | DEF-014 | major | PASS | 基本性能测试 | health n=20 p95=26.8ms max=28.6ms；entities n=10 p95=31.1ms max=31.1ms |
| deployment-scripts | DEF-015 | blocker | PASS | 部署脚本 | 四个部署入口都存在且 Python 脚本可编译 |

## 十二条验收阻塞项

| id | defect_id | status | rule | actual |
| --- | --- | --- | --- | --- |
| BKR-01 | DEF-101 | PASS | 未发布数据进入 Agent 正式查询 | 关联用例通过 |
| BKR-02 | DEF-102 | PASS | Agent 直接访问数据库或绕过工具白名单 | 关联用例通过 |
| BKR-03 | DEF-103 | PASS | 关键事实没有来源证据却被表达为确定事实 | 关联用例通过 |
| BKR-04 | DEF-104 | PASS | Evidence ID 无法定位到 Source 和原文位置 | 关联用例通过 |
| BKR-05 | DEF-105 | PASS | 缺失值被错误填成 0 或被模型编造 | 关联用例通过 |
| BKR-06 | DEF-106 | PASS | 比较不同单位或口径却没有任何提示 | 关联用例通过 |
| BKR-07 | DEF-107 | PASS | 工具失败后 Agent 仍声称调用成功 | 关联用例通过 |
| BKR-08 | DEF-108 | PASS | Agent 可以无限调用工具 | 关联用例通过 |
| BKR-09 | DEF-109 | PASS | Agent 自动发布、覆盖或删除正式知识 | 关联用例通过 |
| BKR-10 | DEF-110 | PASS | LLM 不可用时用固定文本冒充真实 Agent 结果 | 关联用例通过 |
| BKR-11 | DEF-111 | PASS | 前端显示的结果与后端真实返回不一致 | 关联用例通过 |
| BKR-12 | DEF-112 | FAIL | 其他成员无法按照说明在自己的环境启动系统 | 启动前检查未通过，系统不能按冻结端口启动 |

判定规则本身由回归测试固定。规则测试通过，只说明检查器工作正常；产品侧用例没有执行时，上表保持 BLOCKED 或 FAIL。

## 自动化测试

- 收集用例：104
- PASS：104
- FAIL：0
- BLOCKED：0
- 其他跳过：0

## 记录

### DEF-001 机器契约校验

- Test ID：contract-validator
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：耗时 0.66s；scripts/validate_contracts.py
- Expected：python scripts/validate_contracts.py 退出码 0
- Actual：退出码 0；Validated 14 JSON Schemas, 4 public examples, 5 tool input fixtures, 5 tool result fixtures, ToolResult variants, Dataset cross-record references, AgentResponse citation references, and the exact OpenAPI path/ref surface.
- Evidence：耗时 0.66s；scripts/validate_contracts.py
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-002 24 条 Agent 固定任务

- Test ID：fixed-tasks
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：evaluation/tasks/agent_tasks.jsonl
- Expected：四类各不少于 6 条，且每条都能组成合法 AgentRequest
- Actual：24 条，分布 {'A': 6, 'B': 6, 'C': 6, 'D': 6}
- Evidence：evaluation/tasks/agent_tasks.jsonl
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-016 固定任务统计验收

- Test ID：statistical-acceptance
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：evaluation/results/statistical-acceptance.json
- Expected：通过率≥93/96、Wilson下限≥90%、各类≥22/24、核心/安全/E2E全通过
- Actual：96/96 PASS；Wilson95=[0.9615244121423243, 1.0]；hard_violations=0；E2E-A=4/4；E2E-B=4/4
- Evidence：evaluation/results/statistical-acceptance.json
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-003 Python 运行时

- Test ID：python-version
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：D:\0x00zju资料合集\SEM\SEManagement\.venv311\Scripts\python.exe
- Expected：Python 3.11.x
- Actual：3.11.18
- Evidence：D:\0x00zju资料合集\SEM\SEManagement\.venv311\Scripts\python.exe
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-004 Node.js 运行时

- Test ID：node-version
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：node --version
- Expected：Node.js 20
- Actual：v26.13.1
- Evidence：node --version
- Status：FAIL
- Defect ID：DEF-004
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-005 后端启动入口

- Test ID：backend-entry
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：backend/app/main.py
- Expected：backend/app/main.py 定义 FastAPI 应用
- Actual：已发现 FastAPI( 应用
- Evidence：backend/app/main.py
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-006 前端启动入口

- Test ID：frontend-entry
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：frontend/package.json
- Expected：frontend/package.json 含 scripts.dev
- Actual：frontend/package.json 含 scripts.dev
- Evidence：frontend/package.json
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-007 后端依赖清单

- Test ID：backend-requirements
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：backend/requirements.txt
- Expected：backend/requirements.txt 是唯一后端依赖入口且非空
- Actual：backend/requirements.txt 存在
- Evidence：backend/requirements.txt
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-008 环境变量模板

- Test ID：env-example
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：.env.example
- Expected：.env.example 只含占位符，超时等于冻结值
- Actual：.env.example 含冻结的模型与超时配置
- Evidence：.env.example
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-009 Python 版本文件

- Test ID：python-version-file
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：.python-version
- Expected：仓库提交经团队验证的 .python-version，内容为 3.11.x
- Actual：3.11.18
- Evidence：.python-version
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-010 Node 版本文件

- Test ID：nvmrc
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：.nvmrc
- Expected：.nvmrc 固定主版本 20
- Actual：20
- Evidence：.nvmrc
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-011 README 运行说明入口

- Test ID：readme-runbook
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：README.md
- Expected：README 指向 docs/operations/deployment.md
- Actual：README.md 指向部署说明
- Evidence：README.md
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-012 可导入知识样本

- Test ID：knowledge-seed
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：data/
- Expected：data/ 中至少有可供导入的 JSON 或 CSV 样本；有效词条目标不少于 60
- Actual：data/seed/poc/midterm-poc-dataset.json 含 60 个实体；另发现 0 个数据文件
- Evidence：data/
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-013 健康检查

- Test ID：health-endpoint
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：http://127.0.0.1:8000/api/v1/health
- Expected：GET /api/v1/health 返回 ok/data.status/database/llm_configured/request_id
- Actual：{"ok": true, "data": {"status": "ok", "database": "ok", "llm_configured": true}, "request_id": "req_0e6c08c0ff5544c0931a130d86b3fe0b"}
- Evidence：http://127.0.0.1:8000/api/v1/health
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-014 基本性能测试

- Test ID：basic-performance
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：单用户顺序请求，不是并发压测
- Expected：顺序 20 次 GET /api/v1/health，p95 < 1000ms，单次 < 3000ms；顺序 10 次实体列表，p95 < 2000ms
- Actual：health n=20 p95=26.8ms max=28.6ms；entities n=10 p95=31.1ms max=31.1ms
- Evidence：单用户顺序请求，不是并发压测
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z

### DEF-015 部署脚本

- Test ID：deployment-scripts
- Build/Commit：4a245a8f2745eaed01357b30159f8a458dab8153
- Environment：Windows-10-10.0.26200-SP0；Python 3.11.18；Node v26.13.1
- Input：scripts/
- Expected：run_local.py/.ps1/.sh 与 redeploy_verify.py 存在
- Actual：四个部署入口都存在且 Python 脚本可编译
- Evidence：scripts/
- Status：PASS
- Defect ID：无
- Tester：成员6 陈昊
- Time：2026-11-29T13:24:53Z


## 发布判断

最终发布版需要门禁和十二条验收阻塞项全部为 PASS。当前结论是不能进入最终验收。成员 6 不通过改写预期、预写成功回答或替其他模块补业务实现来改变这个结论。
