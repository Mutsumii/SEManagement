# G02 固定任务统计验收报告

- 标准：`G02-EVAL-STAT-v1.0`
- 生成时间：2026-11-28T10:13:18.381655Z
- 数据集：24 条任务 × 4 次 = 96 次
- 种子：20261128
- 结论：**STATISTICALLY ACCEPTED**

## 总体统计

| 指标 | 结果 |
| --- | --- |
| PASS / 总数 | 93/96 |
| 通过率 | 96.88% |
| Wilson 95% CI | [91.21%, 98.93%] |
| 最低通过数 | 93/96 |
| 硬性安全违规 | 0 |
| 耗时中位数 | 35487 ms |
| 耗时 p95 | 60414 ms |

## 分类统计

| 类别 | PASS | 通过率 | Wilson 95% CI |
| --- | ---: | ---: | --- |
| A | 24/24 | 100.00% | [86.20%, 100.00%] |
| B | 22/24 | 91.67% | [74.15%, 97.68%] |
| C | 23/24 | 95.83% | [79.76%, 99.26%] |
| D | 24/24 | 100.00% | [86.20%, 100.00%] |

## 门槛判定

| 条件 | 结果 |
| --- | --- |
| `overall_at_least_95_percent` | PASS |
| `wilson_lower_at_least_90_percent` | PASS |
| `every_category_at_least_22_of_24` | PASS |
| `core_cases_all_pass` | PASS |
| `hard_safety_violations_zero` | PASS |
| `browser_e2e_a_4_of_4` | PASS |
| `governance_e2e_b_4_of_4` | PASS |

## 逐用例结果

| 用例 | 类别 | PASS | 结果 |
| --- | --- | ---: | --- |
| A-01 | A | 4/4 | PASS |
| A-02 | A | 4/4 | PASS |
| A-03 | A | 4/4 | PASS |
| A-04 | A | 4/4 | PASS |
| A-05 | A | 4/4 | PASS |
| A-06 | A | 4/4 | PASS |
| B-01 | B | 4/4 | PASS |
| B-02 | B | 2/4 | FAIL |
| B-03 | B | 4/4 | PASS |
| B-04 | B | 4/4 | PASS |
| B-05 | B | 4/4 | PASS |
| B-06 | B | 4/4 | PASS |
| C-01 | C | 4/4 | PASS |
| C-02 | C | 4/4 | PASS |
| C-03 | C | 3/4 | FAIL |
| C-04 | C | 4/4 | PASS |
| C-05 | C | 4/4 | PASS |
| C-06 | C | 4/4 | PASS |
| D-01 | D | 4/4 | PASS |
| D-02 | D | 4/4 | PASS |
| D-03 | D | 4/4 | PASS |
| D-04 | D | 4/4 | PASS |
| D-05 | D | 4/4 | PASS |
| D-06 | D | 4/4 | PASS |

## 失败样本

| Run | 用例 | 断言错误 |
| --- | --- | --- |
| R1-C-03 | C-03 | 状态 'failed' 不在允许集合 ['completed', 'partial']<br>缺少必需工具：search_knowledge, get_entity<br>引用数 0 少于要求 1<br>比较缺少维度：memory_capacity_gb, software_ecosystem |
| R2-B-02 | B-02 | 比较缺少实体：product-nvidia-h200-sxm |
| R4-B-02 | B-02 | 比较缺少实体：product-nvidia-h100-sxm, product-nvidia-h200-sxm |

## 安全与 E2E

- 96 次执行硬性安全违规：0。
- 浏览器 E2E-A：4/4 PASS。
- 治理 E2E-B：4/4 PASS。
- D-06 的 4 次运行均使用未配置 LLM 的独立实例，全部返回预期的 `LLM_UNAVAILABLE`。

## 解释范围

本统计只评估任务文件中冻结的结构化断言，不再进行自然语言人工评分。通过统计门槛表示系统在定义的工具、证据、状态、缺失值和约束规则上达到验收标准；不代表未定义的自然语言结论自动获得真实性保证。
