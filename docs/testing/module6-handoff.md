# 模块交接单

- 模块：测试评测与部署
- 提供方：成员 6 陈昊
- 接收方：全体成员
- 版本/commit：以 `docs/testing/test-report.md` 记录的提交为准
- 交接日期：2026-11-22

## 1. 本次交付

- 24 条 Agent 固定任务，四类各 6 条。
- 契约、工具、导入规则、响应规则、端到端目录、回归和基本性能的自动化测试。
- 启动脚本、重新部署验证和发布门禁。
- 测试方案、验收用例索引、演示清单、测试报告和已知问题。报告中的 PASS / FAIL / BLOCKED 以最近一次 `redeploy_verify.py` 为准。

## 2. 文件路径

- `evaluation/tasks/agent_tasks.jsonl`
- `evaluation/scripts/validate_tasks.py`
- `evaluation/scripts/run_agent_tasks.py`
- `tests/`
- `scripts/run_local.py`
- `scripts/run_local.ps1`
- `scripts/run_local.sh`
- `scripts/redeploy_verify.py`
- `docs/testing/`
- `docs/operations/deployment.md`
- `.env.example`

`.env.example` 只放冻结的变量名和超时值，供部署说明使用。真实密钥仍只留在本地 `.env`。

## 3. 输入接口

固定任务读取冻结的 AgentRequest。工具和导入测试读取 `contracts/`。发布门禁读取仓库入口、版本文件、健康检查和可选的 `evaluation/results/agent-live.json`。

## 4. 输出接口

没有新增公共 API。测试结果写到：

- `evaluation/results/release-gate.json`
- `evaluation/results/task-structure.json`
- `docs/testing/test-report.md`
- `docs/testing/known-issues.md`

实跑研究任务后才会产生 `evaluation/results/agent-live.json`。

## 5. 启动方式

见 `docs/operations/deployment.md`。当前入口不完整时，`python scripts/run_local.py --check` 以退出码 2 结束，并打印 `DEPLOY FAIL`。

## 6. 自测命令

```text
python -m pytest --junitxml=evaluation/results/pytest-junit.xml
python evaluation/scripts/run_agent_tasks.py
python scripts/run_local.py --check
python scripts/redeploy_verify.py --junit evaluation/results/pytest-junit.xml
```

## 7. 自测结果

以测试报告里的命令输出为准。结构测试通过不等于系统验收通过。`RELEASE NOT READY` 表示发布门禁没有通过。

## 8. 示例输入与输出

契约样例仍是 `contracts/examples/`。固定任务的输入是每条记录里的 `user_query` 和 `initial_context`。B-04 是唯一预写合成证据 ID 的任务。

## 9. 已知限制

- 后端、前端、依赖清单和知识样本尚未交付，端到端与性能测试不能执行。
- 本机若不是 Python 3.11 和 Node.js 20，门禁会失败。测试工具可以在当前解释器上检查契约，这不替代运行基线。
- `.python-version` 和 `.nvmrc` 需要成员 1 写入团队实际验证过的版本。这里没有猜测补丁号。
- 自动判定不把 `must_not_claim` 的自然语言核对当成已经完成。

## 10. 下游需要完成的动作

- 成员 1：确认 `.env.example` 和 README 链接，补上经过验证的 `.python-version` 与 `.nvmrc`。
- 成员 2：提供可导入的真实 JSON/CSV，并达到或如实记录 60 条有效词条。
- 成员 3：Agent 只能走四个白名单工具，实跑时不要改固定任务来掩盖失败。
- 成员 4：交付 FastAPI 入口、`backend/requirements.txt`、数据库和九个 API。
- 成员 5：交付带 `scripts.dev` 的前端，默认真实 API。
- 成员 6：入口可用后执行 `--live`、端到端和重新部署，再更新报告。

## 11. 是否存在未冻结的接口

没有。测试消费 v1.3 已冻结的契约，没有新的公共字段。
