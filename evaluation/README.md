# 评测任务

`tasks/agent_tasks.jsonl` 是 24 条固定任务的唯一清单。

```text
python evaluation/scripts/validate_tasks.py
python evaluation/scripts/run_agent_tasks.py
python evaluation/scripts/run_agent_tasks.py --live
```

不带 `--live` 的结果写到 `results/task-structure.json`，状态是 `NOT_RUN`。带 `--live` 的结果写到 `results/agent-live.json`。结构检查通过时状态是 `STRUCTURAL_PASS`，只有 D-06 在确实返回 `LLM_UNAVAILABLE` 时可以直接 PASS。`STRUCTURAL_PASS` 不能当成最终验收通过。

`expected/` 不存放编造的标准答案。真实证据要等已发布知识绑定后再补，不能提前写死产品参数。
