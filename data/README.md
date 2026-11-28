# 数据目录

正式中期 Dataset 位于 `data/seed/poc/midterm-poc-dataset.json`。

- 60 个实体：产业 3、产品 23、技术 34
- 58 个 Source
- 80 条 Evidence
- 全部实体初始状态为 `pending_review`

运行中的 SQLite 数据库 `data/g02.db` 不提交 Git。测试中的
`product-demo-a`、`product-demo-b` 是合成流程样例，不计入 60 条正式知识。

数据来源清单见 `docs/data/source-register.md`，属性规则见
`docs/data/attribute-dictionary.md`。
