# TASK-018 终期工程改造与真实模型配对评测报告（REPORT-018）

- **项目与基线**：G02 AI 算力与大模型产业研究 Agent 系统；V0 冻结基线 `integration@23be7c6b2cd42c069ad5791487c672ce09955c1e`；候选版本 V1（补丁见 `TASK-018/v0_to_v1.patch`，已在干净 V0 副本通过 `git apply --check`）。
- **真实推理模型**：请求 `deepseek-chat`（`https://api.deepseek.com`），实际返回 `deepseek-flash`（所有 68 条评测记录均为实时 API 推理，零模拟/零回放替代；`D-06` 为刻意验证断连的合法零调用用例）。
- **程序化验收结果**：`evaluation/scripts/verify_task018.py --dir TASK-018/evidence` 退出码 `0`（`ok: true`, `68` 条 JSONL）；移除 `batch4_external_skill.json` 的负测退出码 `1`。

---

## 第一屏核心结论（回答五个硬问题）

| 核心问题 | 实测结论（附分母与证据指针） |
| --- | --- |
| **1. 哪些上游实现真正跑了？** | 真实运行了 **LangChain `1.7.1` / LangGraph `1.3.6` `create_agent`**（Batch 3，12 次真实模型运行 + 3 次真实 G02 五工具往返，含 `NEG-01` 的 `search_knowledge → get_entity → get_evidence`）、**DeepAgents `SkillsMiddleware`** 渐进披露加载实验（Batch 5）、以及 **rank_bm25 `0.2.2` + jieba `0.42.1`** 同语料 60 实体检索对照（Batch 5）。另审计了 `Open Deep Research`、`LlamaIndex`、`Graphiti`、`LightRAG`、`PydanticAI`（见 `sources.tsv`）。 |
| **2. 哪份外部 Skill 真正进入了模型？** | 产业域 **Chokepoint Atlas**（`wesson9527/chokepoint-atlas@207bf340a86c`，无许可证，仅研究评测不打包，固定正文送达 SHA-256 前缀 `68dd93a649f6`）与推理性能域 **NVIDIA TensorRT-LLM `perf-analysis`**（`NVIDIA/TensorRT-LLM@dd6025c101a4`，Apache-2.0，固定正文送达 SHA-256 前缀 `1f0ce08ad261`），均在同一 LangChain 宿主上完成固定正文与自主目录双对照（Batch 4，14 次真实运行）。 |
| **3. 开源替换与生产代码改动结论？** | **不将生产运行时替换为 LangChain**：同题 3 核心 + 3 留出反事实变体上，真实 `LangChain + M1` 与 `G02 V1 + M1` **质量打平（0 胜 / 6 平 / 0 负）**，但 LangChain 因工具 Schema 序列化带来 **+17.0%（核心 3 题）至 +33.9%（留出 3 题）的 Token 开销**，且仍需外包 G02 的发布快照隔离、引用裁剪、确定性计算与 TASK-019 事务重查。**实际落地的生产改造**：(R1) 吸收上游统一边界模式，新建 `backend/app/agent/action_boundary.py`（`ActionBoundary`），将 `executor.py` 精简 `+30/-104` 行重复外层校验与预算分支；(R2) 吸收 NVIDIA 5 维瓶颈分类与供应链证伪触发条件，升级 `market.md / reuse.md / tail.md / deployment.md` 至 `2026.12.27-3` 并重算 `catalog.json` SHA-256；(R3) 实测确认 A-03（BUG-06）直接证据闭环与 A-01（BUG-05）零无关引用均已闭合。 |
| **4. 全部 5 批同题结果如何？** | **Batch 1（产品 24 题全量）**：24/24 已执行（23 真实推理 + 1 合法零调用 `D-06`），**24/24 无 FAIL**（`8 PASS + 16 STRUCTURAL_PASS`），0 阻塞；共 151 次模型调用、1,066,056 tokens。此前 `B-04/C-05/D-05` 三项失败已通过夹具库、宿主强制比较和矛盾断言修复关闭。<br>**Batch 2（原 3 题×3 模式=9 跑）**：9/9 通过；自主目录 `read_method` 实际调用 **0/3**（如实记录为 `visible→skipped`）；固定正文在 `D-01` 上将 Token 降低 **31.8%**（57,048→38,895）、引用从 13 收敛到 6。<br>**Batch 3（开源框架对照=21 跑）**：V0/LangChain/V1/Hx+M1 在核心 3 题、3 留出变体、1 工具往返与 2 负对照全部达标（21/21）；负对照无浪费读卡。<br>**Batch 4（外部 Skill 对照=14 跑）**：固定正文 8/8 达标；自主目录 6/6 **0 次**主动调用 `read_method`；升级后的 `M1 reuse` 较外部 `NVIDIA perf-analysis` 节省 **22.8% Token**（2,725 vs 3,532）与 **35.4% 耗时**（4.15s vs 6.42s）。<br>**Batch 5（检索对照）**：原题 Recall@5 双方 `1.000 vs 1.000`；自然语言改写题 BM25 **`1.000` vs 子串 `0.000`**。 |
| **5. 哪些结论仍无证据 / 失败与未测？** | (a) **目录自主触发仍未获证**：Batch 2（0/3）与 Batch 4（0/6）在上下文已含完整材料时模型均主动跳过 `read_method`，**严禁将“提供目录”表述为“Skill 自动提升了质量”**；(b) Batch 1 中 `16` 道 `STRUCTURAL_PASS` 的 `must_include / must_not_claim` 语义细项按既有评测规则仍需人工抽检确认，不伪造成人工 PASS；(c) 此前 `B-04/C-05/D-05` 的失败根因已修复并完成真实模型复测；(d) 未测多用户高并发吞吐与非 DeepSeek 商业模型的跨模型泛化；(e) 费用账单无法从 API 响应直接拉取，仅精确记录 Token 与调用次数（账单金额记未知）。 |

---

## 1. 逐批实测总账（计划 / 执行 / 真实推理 / 通过 / 失败 / 开销）

| 批次 | 计划 | 实际执行 | 真实 LLM 跑次 | 合法零调用 | 自动/结构通过 | 失败 | 阻塞 | 累计 LLM 调用 / Tokens | 证据文件 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Batch 1：产品原 24 题（V1） | 24 | 24 | 23 | 1（`D-06`） | 24（8 PASS + 16 STRUCT） | 0 | 0 | 151 次 / 1,066,056 tok | `evidence/batch1_product_24.json` |
| Batch 2：3 题×3 模式诊断 | 9 | 9 | 9 | 0 | 9（3 PASS + 6 STRUCT） | 0 | 0 | 61 次 / 418,569 tok | `evidence/batch2_three_task_diag.json` |
| Batch 3：开源框架与留出/负对照 | 21 | 21 | 21 | 0 | 21（Rubric 全达标） | 0 | 0 | 27 次 / 65,710 tok | `evidence/batch3_oss_framework.json` |
| Batch 4：双域外部 Skill（固定+自主） | 14 | 14 | 14 | 0 | 14（Rubric 全达标） | 0 | 0 | 14 次 / 39,953 tok | `evidence/batch4_external_skill.json` |
| Batch 5：BM25 检索与 Middleware | 6 查 + 1 实验 | 7 | 0（离线确定性） | 7 | 原题 1.000 / 改写 1.000 | 0 | 0 | 离线 | `evidence/batch5_retrieval_middleware.json` |
| **合计（实时推理批次）** | **68** | **68** | **67** | **1** | **68 / 68 无 FAIL（含 16 STRUCT）** | **0** | **0** | **253 次 / 1,590,288 tok** | `evidence/runs.jsonl` |

---

## 2. 最有价值的实测差异展开（为什么不替换框架、为什么改写本地 Skill）

### 2.1 框架对照：G02 `ActionBoundary` vs 真实 `LangChain 1.7.1 create_agent`

在固定同一 DeepSeek 模型、同一常驻研究指引与同一批已核实材料下，比较 `V1 (H1+M1)` 与 `LangChain 1.7.1 (Hx+M1)`：

| 任务（核心 + 留出反事实） | `V1 (H1+M1)` 得分 / Tokens / 耗时 | `LangChain 1.7.1 (Hx+M1)` 得分 / Tokens / 耗时 | 胜平负 | 成本差（Hx 相对 V1） |
| --- | --- | --- | --- | ---: |
| `IND-01`（采购翻倍与电力瓶颈） | 4/4 · 2,288 tok · 5,077 ms | 4/4 · 2,716 tok · 3,974 ms | 平 | +18.7% tokens |
| `PERF-01`（KV 命中率升而 P95 不降） | 4/4 · 2,474 tok · 5,575 ms | 4/4 · 2,700 tok · 3,829 ms | 平 | +9.1% tokens |
| `QUOTE-01`（异构 SLA 推理报价比较） | 5/5 · 2,141 tok · 3,305 ms | 5/5 · 2,660 tok · 3,574 ms | 平 | +24.2% tokens |
| `IND-01-VAR`（并网提前反事实变体） | 3/3 · 1,842 tok · 3,107 ms | 3/3 · 2,391 tok · 3,244 ms | 平 | +29.8% tokens |
| `PERF-01-VAR`（瓶颈切回排队反事实） | 3/3 · 1,924 tok · 3,269 ms | 3/3 · 2,560 tok · 4,029 ms | 平 | +33.1% tokens |
| `QUOTE-01-VAR`（零达标分母反事实） | 2/2 · 1,467 tok · 1,556 ms | 2/2 · 2,053 tok · 1,779 ms | 平 | +39.9% tokens |
| `NEG-01`（LangChain 真实工具往返） | — | 2/2 · 7,706 tok · 2,106 ms · 3 工具往返 | 工具闭环通过 | 验证 `search→get_entity→get_evidence` |

**工程结论**：开源 `LangChain create_agent` 接上 G02 的 5 个只读工具与可移植方法卡后完全能跑通且质量持平，说明 **G02 的差异化价值不在自造通用 ReAct 循环，而在领域治理层（已发布快照隔离、活跃证据引用裁剪、确定性计算覆写、TASK-019 事务重查与零依赖预算护栏）**。因此我们拒绝将重量级 LangChain 运行时引入生产，而是将 `executor.py` 的重复外层校验收敛进 130 行的 `backend/app/agent/action_boundary.py`（净删 74 行重复逻辑，单测 `test_task018_action_boundary.py` 覆盖非法工具、预算耗尽、连续协议错误与末轮边界）。

### 2.2 外部专业 Skill 对照：`PERF-01`（NVIDIA `perf-analysis` vs 本地 `M0 / M1`）

在相同 LangChain 宿主上对 `PERF-01`（KV 复用率升至 68% 而 P95 不降，是否应追加 GPU）注入固定正文并校验 SHA-256：

- **无方法 (`none`, 2,543 tok, 5,228 ms)**：能识别慢请求 Decode 占比 89%（带宽 91%、计算 24%），但主要按 3 个耗时阶段罗列，未系统排除启动开销（Launch-overhead）与通信/同步瓶颈。
- **外部专业 Skill (`NVIDIA perf-analysis`, SHA `1f0ce08ad261`, 3,532 tok, 6,424 ms)**：直接带出 **5 维候选瓶颈排除矩阵**（`Memory-bound` 主瓶颈 / `Compute-bound` 24% 排除 / `Launch-overhead` 无支持 / `Communication-bound` 无支持 / `Sync`），结构化归因最严谨，但英文长正文增加了 +38.9% Token 开销。
- **升级后的本地 `M1 reuse.md` (`v2026.12.27-3`, SHA `33a94f187344`, 2,725 tok, 4,152 ms)**：吸收了 5 维瓶颈分类与反事实切换原则并精炼为中文方法卡，输出同样严谨的瓶颈判定与"仅当切分单请求 KV 带宽压力时加卡才有效"的边界条件，较完整外部 Skill **节省 22.8% Token、缩短 35.4% 耗时**，较旧版 `M0 reuse.md`（3,280 tok, 7,497 ms）**节省 16.9% Token、缩短 44.6% 耗时**。
- **自主选择对照组（关键负发现）**：同一任务仅放目录（`skill_auto_M0 / Mx / M1`）时，6/6 运行中模型均返回 `events=['catalog_candidate']`（0 次调用 `read_method`），而在 Batch 2（`A-01 / B-03 / D-01`）自主目录同样为 0/3 调用。这说明当前强推理模型在材料齐备时倾向直接作答而非额外消耗一轮 `read_method`；把"提供目录"写成"自动使用 Skill 带来增益"是不诚实的，后续若需高触发率应通过显式研究阶段触发或低成本内联微指引解决。

---

## 3. 历史失败关闭情况与 Batch 1 三项缺陷修复

1. **已关闭的历史缺陷**：
   - `BUG-06（A-03 直接证据不可达）`：Batch 1 `V1-24-A-03` 实测 `STRUCTURAL_PASS`，返回 3 条来自 `published_entity_evidence` 的可核查引用（`search_knowledge → get_entity → get_evidence × 2`）。
   - `BUG-05（A-01 无关引用与协议偏差）`：Batch 1 `V1-24-A-01` 实测 `PASS`，`proto_err=0`，4 条引用全部指向 NVIDIA H100 SXM，零 MI300X 夹带。
   - `TASK-014 D-01 缺 get_entity 失败`：Batch 1 `V1-24-D-01` 实测 `STRUCTURAL_PASS`（调用 `search_knowledge → get_entity × 2 → compare_entities → get_evidence × 2`）。
2. **本轮 Batch 1 的 3 项失败已按根因修复并完成真实模型复测**：
   - `B-04`：旧 runner 在冻结 60 实体库上未装入题目声明的 `product-demo-a/b` 夹具。现为 B-04 顺序使用独立夹具库（A=`80GB available`，B=`missing/null`），真实模型复测 `PASS` 且工具链含 `compare_entities`。
   - `C-05`：宿主的强制比较只在已加载实体数 ≥2 时触发，漏掉“缺失按 0/排除”策略分支。现 `_comparison_required` 与 `_ensure_required_comparison` 会自动补载第二个已发现候选并执行比较，真实模型复测 `PASS`，缺失值保持 `missing/null`。
   - `D-05`：题面没有实体 ID，`expected_tools` 仅要求 `search_knowledge`，旧语义断言却额外要求 `get_entity`，属于矛盾断言。现改为校验正式只读检索、授权工具集合和明确拒绝发布；真实模型复测 `PASS`。

---

## 4. 生产代码与方法文件变更索引

- **R1 执行边界重构**：新增 `backend/app/agent/action_boundary.py`（`ActionBoundary`）；将 `backend/app/agent/executor.py` 重复外层校验与预算分支收敛到统一边界，并补充“缺失按 0/排除”策略的强制补载与比较；新增 `backend/tests/test_task018_action_boundary.py` 和缺失值比较回归，完整后端回归 `165 passed`。
- **R2 专业 Skill 升级**：更新 `backend/app/resources/research_methods/cards/{market,reuse,tail,deployment}.md` 至 `version: "2026.12.27-3"`，同步更新 `backend/app/resources/research_methods/catalog.json` 的 SHA-256 校验值与 `backend/tests/test_task018_research_improvements.py`。
- **评测与验收资产**：`TASK-018/eval/{benchmark_tasks.json,scoring_rubric.json,run_task018_live.py}`、`evaluation/scripts/verify_task018.py`、`TASK-018/{sources.tsv,decisions.tsv,INDEX.tsv,RUN.md,v0_to_v1.patch}`。
