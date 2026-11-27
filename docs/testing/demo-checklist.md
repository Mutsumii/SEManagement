# 验收演示检查清单

演示前先看 `docs/testing/test-report.md`。发布门禁不是 `RELEASE READY` 时，下面各项都不能勾成已通过。

## 流程 A：研究与比较

- [ ] 研究工作台可打开，提交的是真实 API。
- [ ] 能看到 plan、steps、summary 和 comparison。
- [ ] steps 只出现四个白名单工具。
- [ ] 证据能看到来源标题、locator 和 quote。
- [ ] 缺失单元格不是 0。
- [ ] 连续追问后，未修改的部署约束仍在。

## 流程 B：知识治理

- [ ] 可以导入 `tests/fixtures/datasets/valid_pending.json` 并看到校验结果。
- [ ] 确认导入后状态不是 published。
- [ ] 未发布实体不会被研究接口返回。
- [ ] 人工发布后可以检索到，且证据 ID 能定位。

## 流程 C：异常

- [ ] 缺失属性被标成未知，没有编造数字。
- [ ] 或来源冲突被并列展示。
- [ ] 或工具失败被记录为失败。
- [ ] 或模型不可用时明确失败，没有预写成功报告。

## 发布

- [ ] 另一台干净环境按 `docs/operations/deployment.md` 启动。
- [ ] 24 条固定任务有实跑结果，失败项没有靠改预期消除。
- [ ] `python scripts/redeploy_verify.py` 输出 `RELEASE READY`。
