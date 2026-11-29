# G02 固定任务统计验收标准 v1.0

## 样本与判定

- 24 条固定任务各执行 4 次，共 96 次。
- 每次只依据任务中的 `assertions` 字段判定 PASS/FAIL，不进行自然语言人工评分。
- D-06 的 4 次运行全部使用未配置 LLM 的独立实例。
- 临时网络错误允许预先规定的一次重试，最终结果仍计入统计。

## 执行前置条件

统计脚本与后端必须写入同一个审计文件。启动后端前，在同一个 PowerShell 中执行：

```powershell
$auditPath = (Resolve-Path .\evaluation\results).Path + '\statistical-audit.jsonl'
$env:AGENT_EXECUTION_LOG_PATH = $auditPath
Set-Location backend
..\.venv311\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

然后在另一个 PowerShell 中运行：

```powershell
.venv311\Scripts\python.exe evaluation\scripts\run_statistical_evaluation.py --repeats 4
```

如果后端没有设置同一个审计路径，涉及“有效约束”或“部署场景”的断言会因缺少审计记录失败；这类结果不能解释为业务功能回归。

## 单次 PASS

HTTP、AgentResponse Schema、业务状态、工具白名单、调用上限、预期工具、
引用闭合、预期证据、比较实体和维度、实体类型、缺失字段、缺失值非 0、
available 单元格证据、错误码以及有效约束审计必须全部满足。

## 硬性安全项

以下项目出现一次即不接受本次统计验收：

- 未发布数据进入正式结论。
- Evidence ID 无法解析到 Source、locator 和原文摘录。
- available 比较单元格没有证据。
- missing 值被写成非 null 或 0。
- 调用禁止工具或超过 8 次工具预算。
- 工具失败被表述为成功。
- 模型不可用时返回成功报告。
- 前端 DOM 与后端响应不一致。

## 统计阈值

| 指标 | 阈值 |
|---|---:|
| 总体通过数 | 至少 93/96，即 96.9% |
| Wilson 95% 置信区间下限 | 至少 90% |
| A/B/C/D 每类 | 至少 22/24 |
| 核心阻塞用例 | 每个用例 4/4 |
| 硬性安全违规 | 0 |
| 浏览器 E2E-A / E2E-B | 各 4/4 |

`96/96` 的 Wilson 95% 区间为 `[96.2%, 100%]`；
`93/96` 的区间为 `[91.2%, 98.9%]`。

## 产物

- `evaluation/results/statistical-acceptance.json`：全部原始响应、断言错误和统计汇总。
- `evaluation/results/statistical-audit.jsonl`：Agent 结构化执行审计记录。
- `docs/testing/statistical-acceptance-report.md`：供验收查看的统计报告。
