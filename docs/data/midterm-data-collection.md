# 中期数据采集与扩充说明

## 数据范围

正式 Dataset 位于 `data/seed/poc/midterm-poc-dataset.json`，当前包含 60 个实体：
产业 3 条、产品 23 条、技术 34 条；共 58 个来源和 80 条证据。

## 来源优先级

1. 厂商产品页、产品规格页和官方新闻稿。
2. 官方项目文档、官方标准组织页面和公开论文。
3. 维护者维护的软件包元数据或项目文档。

不接受无法定位原文的二手摘要作为确定事实来源。来源类型只使用
`vendor_page`、`official_doc`、`paper`、`dataset`、`other`。

## 实体有效性

每个实体必须有稳定 `entity_id`、规范名称、类型、分类、简介和至少一条
实体级 Evidence。当前新增的 50 个实体均使用官方页面标题或简介作为短摘录，
并在 Evidence 中保存页面定位、访问时间和来源版本。

## 属性覆盖

只有 H100 SXM、H200 SXM 和 MI300X 已补充完整六项标准比较属性。其余产品
当前作为可检索的产业实体存在，不声称具备完整参数矩阵。后续补充属性时必须
增加属性级 Evidence，不能复用实体简介伪造数值。

## 重新生成与校验

```powershell
.\.venv311\Scripts\python.exe scripts\build_full_dataset.py
.\.venv311\Scripts\python.exe scripts\export_dataset_docs.py
.\.venv311\Scripts\python.exe -m pytest tests\knowledge\test_import_contracts.py -q
```

合成流程样例 `product-demo-a` 和 `product-demo-b` 不计入 60 条正式数据。
