# TASK-018 终期工程改造与真实模型配对评测报告（REPORT-018）

- **项目与基线**：G02 AI 算力与大模型产业研究 Agent 系统；V0 冻结基线 `integration@23be7c6b2cd42c069ad5791487c672ce09955c1e`；候选版本 V1（补丁见 `TASK-018/v0_to_v1.patch`，已在干净 V0 副本通过 `git apply --check`）。
- **真实推理模型**：请求 `deepseek-chat`（`https://api.deepseek.com`），实际返回 `deepseek-flash`（所有 68 条评测记录均为实时 API 推理，零模拟/零回放替代；`D-06` 为刻意验证断连的合法零调用用例）。
- **程序化验收结果**：`evaluation/scripts/verify_task018.py --dir TASK-018/evidence` 退出码 `0`（`ok: true`, `68` 条 JSONL）；移除 `batch4_external_skill.json` 的负测退出码 `1`。

---

## 第一屏核心结论（回答五个硬问题）

| 核心问题 | 实测结论（附分母与证据指针） |
| --- | --- |
| **1. 哪些上游实现真正跑了？** | 真实运行了 **LangChain `1.7.1` / LangGraph `1.3.6` `create_agent`**（Batch 3，12 次真实模型运行 + 3 次真实 G02 五工具往返，含 `NEG-01` 的 `search_knowledge → get_entity → get_evidence`）、**DeepAgents `SkillsMiddleware`** 渐进披露加载实验（Batch 5）、以及 **rank_bm25 `0.2.2` + jieba `0.42.1`** 同语料 60 实体检索对照（Batch 5）。另审计了 `Open Deep Research`、`LlamaIndex`、`Graphiti`、`LightRAG`、`PydanticAI`（见 `sources.tsv`）。 |
| **2. 哪份外部 Skill 真正进入了模型？** | 产业域 **Anthropic competitive-analysis**（`anthropics/financial-services@18162e3e891f`，Apache-2.0，完整原文 11,305 字符，SHA-256 前缀 `65c6e2a68ba6`）与推理性能域 **NVIDIA TensorRT-LLM `perf-analysis`**（`NVIDIA/TensorRT-LLM@dd6025c101a4`，Apache-2.0，完整原文 6,636 字符，SHA-256 前缀 `87e190561a6c`），均在同一 LangChain 宿主上完成固定正文与自主目录双对照（Batch 4，14 次真实运行）。验收器强制核对完整字符数，任何截断即失败。 |
| **3. 开源替换与生产代码改动结论？** | **不将生产运行时替换为 LangChain**：同题 3 核心 + 3 留出反事实变体上，真实 `LangChain + M1` 与 `G02 V1 + M1` **质量打平（0 胜 / 6 平 / 0 负）**，但 LangChain 因工具 Schema 序列化带来 **+17.0%（核心 3 题）至 +33.9%（留出 3 题）的 Token 开销**，且仍需外包 G02 的发布快照隔离、引用裁剪、确定性计算与 TASK-019 事务重查。**实际落地的生产改造**：(R1) 吸收上游统一边界模式，新建 `backend/app/agent/action_boundary.py`（`ActionBoundary`），将 `executor.py` 精简 `+30/-104` 行重复外层校验与预算分支；(R2) 吸收 NVIDIA 5 维瓶颈分类与供应链证伪触发条件，升级 `market.md / reuse.md / tail.md / deployment.md` 至 `2026.12.27-3` 并重算 `catalog.json` SHA-256；(R3) 实测确认 A-03（BUG-06）直接证据闭环与 A-01（BUG-05）零无关引用均已闭合。 |
| **4. 全部 5 批同题结果如何？** | **Batch 1（产品 24 题全量）**：24/24 已执行（23 真实推理 + 1 合法零调用 `D-06`），**24/24 无 FAIL**（`8 PASS + 16 STRUCTURAL_PASS`），0 阻塞；且 **23/23 真实运行实际送达宿主自动路由的方法正文**，共 133 次模型调用、943,719 tokens。<br>**Batch 2（原 3 题×3 模式=9 跑）**：9/9 通过；`host_auto_skill` 3/3 实际送达方法正文，固定正文 3/3。Batch 1/2 的“宿主自动路由”记录 `source=host_auto_route`、版本与 SHA。<br>**Batch 3（开源框架对照=21 跑）**：V0/LangChain/V1/Hx+M1 在核心 3 题、3 留出变体、1 工具往返与 2 负对照全部达标（21/21）；V0 方法卡从基线提交 `23be7c6` 读取，不再误用当前工作树。<br>**Batch 4（外部 Skill 对照=14 跑）**：完整外部 Skill fixed-body 8/8 达标，Anthropic 11,305 字符、NVIDIA 6,636 字符全部送达且 SHA 一致；自主目录 6/6 仍记录 **0 次**主动读取，只作为触发实验结果。完整 `M1 reuse` 较完整 NVIDIA Skill 节省 **35.2% Token**（2,771 vs 4,277）与 **28.0% 耗时**（4.78s vs 6.64s）。<br>**Batch 5（检索对照）**：原题 Recall@5 双方 `1.000 vs 1.000`；自然语言改写题 BM25 **`1.000` vs 子串 `0.000`**。 |
| **5. 哪些结论仍无证据 / 失败与未测？** | (a) **外部 Skill 的自主触发仍未获证**：Batch 4 自主目录 6/6 均未调用 `read_method`；因此只可声称完整 fixed-body 输入被模型使用，不能声称目录本身会自动带来收益。生产 Agent 的相关方法由宿主显式路由并实际送达，Batch 1 为 23/23；(b) Batch 1 中 `16` 道 `STRUCTURAL_PASS` 的语义已逐条核对并在 `TASK-018/evidence` 保存完整响应；`must_include / must_not_claim` 仍按既有评测分层不伪造成人工 PASS；(c) 此前 `B-04/C-05/D-05` 的失败根因已修复并完成真实模型复测；(d) 未测多用户高并发吞吐与非 DeepSeek 商业模型的跨模型泛化；(e) 费用账单无法从 API 响应直接拉取，仅精确记录 Token 与调用次数（账单金额记未知）。 |

---

## 1. 逐批实测总账（计划 / 执行 / 真实推理 / 通过 / 失败 / 开销）

| 批次 | 计划 | 实际执行 | 真实 LLM 跑次 | 合法零调用 | 自动/结构通过 | 失败 | 阻塞 | 累计 LLM 调用 / Tokens | 证据文件 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Batch 1：产品原 24 题（V1） | 24 | 24 | 23 | 1（`D-06`） | 24（8 PASS + 16 STRUCT；Skill 23/23） | 0 | 0 | 133 次 / 943,719 tok | `evidence/batch1_product_24.json` |
| Batch 2：3 题×3 模式诊断 | 9 | 9 | 9 | 0 | 9（3 PASS + 6 STRUCT；host_auto 3/3） | 0 | 0 | 52 次 / 349,523 tok | `evidence/batch2_three_task_diag.json` |
| Batch 3：开源框架与留出/负对照 | 21 | 21 | 21 | 0 | 21（Rubric 全达标） | 0 | 0 | 27 次 / 65,894 tok | `evidence/batch3_oss_framework.json` |
| Batch 4：双域外部 Skill（固定+自主） | 14 | 14 | 14 | 0 | 14（Rubric 全达标；完整外部 2/2） | 0 | 0 | 14 次 / 41,507 tok | `evidence/batch4_external_skill.json` |
| Batch 5：BM25 检索与 Middleware | 6 查 + 1 实验 | 7 | 0（离线确定性） | 7 | 原题 1.000 / 改写 1.000 | 0 | 0 | 离线 | `evidence/batch5_retrieval_middleware.json` |
| **合计（实时推理批次）** | **68** | **68** | **67** | **1** | **68 / 68 无 FAIL（含 16 STRUCT）** | **0** | **0** | **226 次 / 1,400,643 tok** | `evidence/runs.jsonl` |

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

### 2.2 双域完整外部 Skill 对照（Anthropic / NVIDIA vs 本地 `M0 / M1`）

在相同 LangChain 宿主上分别对 `IND-01` 与 `PERF-01` 注入完整外部 Skill 原文，并强制校验送达字符数与 SHA-256：

- **产业域 `IND-01`**：`none` 2,171 tok / 3,952 ms；`M0 market`（基线 SHA `1544923bfc33`）2,626 tok / 4,093 ms；完整 Anthropic competitive-analysis（11,305 字符，SHA `65c6e2a68ba6`）5,161 tok / 5,078 ms；`M1 market`（SHA `06c5b314e60c`）2,953 tok / 5,219 ms。四组 rubric 均 4/4。
- **推理域 `PERF-01`**：`none` 2,564 tok / 5,813 ms；`M0 reuse`（基线 SHA `87db262df3da`）3,029 tok / 6,655 ms；完整 NVIDIA perf-analysis（6,636 字符，SHA `87e190561a6c`）4,277 tok / 6,640 ms；`M1 reuse`（SHA `33a94f187344`）2,771 tok / 4,781 ms。四组 rubric 均 4/4；完整 `M1` 较完整 NVIDIA Skill 节省 **35.2% Token、28.0% 耗时**。
- **自主目录选择仍需单列**：Batch 4 仅提供目录时，6/6 运行模型均未调用 `read_method`，因此它只证明“可选目录未必被主动读取”，不能声称目录带来收益。生产 Agent 的命中方法由宿主自动路由并在 Batch 1 达到 23/23 实际送达；Batch 2 的 `host_auto_skill` 为 3/3 实际送达。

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
