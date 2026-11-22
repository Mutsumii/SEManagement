# 系统测试方案

测试负责人：成员 6 陈昊。本方案只验证 G02 是否满足已经冻结的契约和验收边界，不替其他模块实现业务功能，也不为了让结果变绿而放宽用例。

## 范围

纳入本次测试：

- `contracts/` 机器契约、四个专业工具的成功和失败形状、导入样本的字段与语义规则。
- `evaluation/tasks/agent_tasks.jsonl` 中的 24 条固定任务，A/B/C/D 四类各 6 条。
- 端到端流程 A 研究比较、流程 B 导入发布、流程 C 异常边界。
- 规范第 9.3 节的 12 条验收阻塞项。
- 单用户基本性能：健康检查和实体列表的顺序延迟。
- 按冻结端口做启动前检查和重新部署验证。

不纳入：

- 多 Agent、全网爬取、自动发布、生产级并发和自研模型。
- 用合成样例凑满 60 条有效知识。`product-demo-*` 只用于契约和导入流程。

## 判定

| 状态 | 含义 |
| --- | --- |
| PASS | 实际执行，结果符合预期 |
| FAIL | 实际执行，结果不符合预期 |
| BLOCKED | 前置系统或数据不可用，用例没有执行 |

没有启动的接口不能记成性能通过或端到端通过。结构检查通过的固定任务记为 `NOT_RUN` 或 `STRUCTURAL_PASS`，在人工核对 `must_not_claim` 之前不能记为最终 PASS。

## 命令

在仓库根目录执行：

```text
python -m venv .venv
.venv\Scripts\python -m pip install -r tests\requirements.txt
.venv\Scripts\python scripts\validate_contracts.py
.venv\Scripts\python evaluation\scripts\validate_tasks.py
.venv\Scripts\python -m pytest --junitxml=evaluation\results\pytest-junit.xml
.venv\Scripts\python evaluation\scripts\run_agent_tasks.py
.venv\Scripts\python scripts\run_local.py --check
.venv\Scripts\python scripts\redeploy_verify.py --junit evaluation\results\pytest-junit.xml
```

后端和前端入口可用之后，再执行：

```text
.venv\Scripts\python scripts\run_local.py
.venv\Scripts\python evaluation\scripts\run_agent_tasks.py --live
.venv\Scripts\python scripts\redeploy_verify.py --junit evaluation\results\pytest-junit.xml
```

模型不可用用例 D-06 只在健康检查里 `llm_configured` 为 false，或显式设置 `G02_EXPECT_LLM_DOWN=1` 时判定。可用模型上的真实成功不能拿来宣布 D-06 通过。

## 基本性能

只做单用户顺序请求，不做并发压测。

- 20 次 `GET /api/v1/health`：p95 小于 1000ms，单次小于 3000ms。
- 10 次 `GET /api/v1/knowledge/entities?limit=20&offset=0`：p95 小于 2000ms。

这是本地冒烟线。API 没有响应时，结果是 BLOCKED。

## 重新部署

1. 停止上一次 `run_local.py` 留下的后端和前端进程。
2. 确认没有把 `.env`、`data/g02.db` 或虚拟环境提交进 Git。
3. 运行 `python scripts/run_local.py --check`。有 `DEPLOY FAIL` 时停止，不把进程拉起来。
4. 检查通过后运行 `python scripts/run_local.py`。
5. 运行 `python scripts/redeploy_verify.py`。只有输出 `RELEASE READY` 才表示可以验收。

## 缺陷规则

失败和阻塞写入 `docs/testing/known-issues.md`。修复由对应模块负责人完成。复测使用原来的用例。发现产品不符合预期时，修改产品，不修改任务文件里的 `must_not_claim` 或预期证据。
