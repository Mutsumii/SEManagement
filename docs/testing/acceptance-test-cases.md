# 验收用例索引

可执行用例如下。本文件说明字段和覆盖关系，不另写一套容易漂移的预期。

| 用例 | 位置 | 作用 |
| --- | --- | --- |
| 24 条 Agent 固定任务 | `evaluation/tasks/agent_tasks.jsonl` | A/B/C/D 各 6 条 |
| 工具与导入契约 | `tests/tools/`、`tests/knowledge/` | 直接读取 `contracts/` |
| 端到端三条主流程 | `tests/fixtures/e2e_cases.json` | 流程 A/B/C 的操作步骤 |
| 十二条阻塞项 | `tests/fixtures/blockers.json` | 与发布门禁使用同一条文 |
| 响应判定 | `tests/support/response_rules.py` | 白名单、8 次上限、引用闭合、缺失值不为 0 |

固定任务每条都有 `case_id`、`category`、`user_query`、`initial_context`、`expected_entities`、`expected_tools`、`allowed_tools`、`expected_evidence_ids`、`evidence_rule`、`must_include`、`must_not_claim`、`expected_missing_information` 和 `notes`。

`expected_evidence_ids` 只允许合同里的合成证据 `evidence-demo-001` 和 `evidence-demo-002`。目前只有 B-04 预写了 `evidence-demo-001`。真实产品的证据 ID 等成员 2 的已发布数据冻结后再绑定，不能提前编造。

`expected_missing_information` 和 `must_not_claim` 是验收标准，不是要求模型逐字输出的句子。自动检查覆盖结构、工具白名单、调用次数、引用闭合和缺失值。语义禁止项在实跑时还要人工核对。

单次执行记录使用下面的格式，当次结果写在 `docs/testing/test-report.md`。

| 字段 | 说明 |
| --- | --- |
| Test ID | 用例或门禁项 ID |
| Build/Commit | 被测提交 |
| Environment | 操作系统、Python、Node |
| Input | 实际输入或检查入口 |
| Expected | 预期 |
| Actual | 实际结果 |
| Evidence | 日志、JSON 或文件 |
| Status | PASS / FAIL / BLOCKED |
| Defect ID | 未通过时的缺陷编号 |
| Tester | 成员6 陈昊 |
| Time | UTC 时间 |
