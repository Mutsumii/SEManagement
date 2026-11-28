# G02 分支集成与联调报告

- 日期：2026-11-28
- 集成分支：`integration`
- 集成基线：当前最终提交
- 环境：Windows，Python 3.11.18，Node.js 20.19.5
- 结论：**RELEASE READY + STATISTICALLY ACCEPTED**。四个远程功能分支已合并；真实 LLM、SQLite、专业工具、Agent、前端浏览器和知识治理链路已连通；60 条正式数据、96 项自动化测试、96 次固定任务统计样本和 12 项验收阻塞检查均已完成。

## 1. 集成范围

| 远程分支 | 提交 | 合并结果 |
| --- | --- | --- |
| `origin/feature/m4-backend-database` | `f9cabf4` | FastAPI、SQLite、知识治理 API、四个真实只读工具 |
| `origin/feature/m3-research-agent` | `07c8430` | 单 Agent、白名单注册、执行上限、结果构建 |
| `origin/feature/m5-research-frontend` | `bba830f` | Vue 研究工作台、知识管理、真实 API 客户端 |
| `origin/feature/m6-system-test` | `90e712d` | 契约、固定任务、E2E、性能与发布门禁 |

远程仓库不存在成员 2 的数据分支，也没有远程 `integration` 分支。本次在本地创建 `integration`，未向远程写入。

## 2. 各分支独立测试

| 模块 | 命令 | 结果 |
| --- | --- | --- |
| Agent | `python -m pytest tests/agent -q`（`backend/`） | 23 passed |
| 后端 | `python -m pytest tests/test_member4.py -q`（`backend/`） | 15 passed，1 个第三方弃用警告 |
| 前端 | `npm ci`、`npm run build`（`frontend/`） | 类型检查与 Vite 生产构建通过 |
| 系统测试 | `python -m pytest -q`（仓库根目录） | 43 passed，3 个依赖实时后端的用例按 BLOCKED 跳过 |

独立测试先在隔离工作树中执行，随后才合并。

## 3. 合并后测试

- Python 3.11.18：`python -m pytest backend/tests tests -q`，实时 API 与真实模型可用时为 `96 passed`。
- Node.js 20.19.5：`npm ci` 与 `npm run build` 通过。
- 契约校验：12 个 JSON Schema、4 个公共样例、8 个工具输入/结果 fixture、引用闭合和 OpenAPI 路径/引用面全部通过。
- 固定任务集：24 条，A/B/C/D 四类各 6 条。
- 启动预检：`python scripts/run_local.py --check` 输出 `PREFLIGHT PASS`。
- 性能门禁：健康检查 20 次 p95 27.8 ms，实体列表 10 次 p95 23.2 ms。
- 发布门禁：16 个环境/契约/统计检查和 12 个验收阻塞项全部 PASS。
- 统计验收：24 条任务各执行 4 次，共 `93/96 PASS`，Wilson 95% CI `[91.21%, 98.93%]`；硬性安全违规 0。
- 分类结果：A `24/24`、B `22/24`、C `23/24`、D `24/24`；所有核心阻塞用例均 `4/4 PASS`。

新增 `backend/tests/agent/test_backend_tool_integration.py`，使用真实 SQLite、真实 `published` 数据和真实四个专业工具执行 Agent 编排；一次研究按 `search_knowledge -> get_entity -> get_evidence` 完成，并返回可解析的 Evidence、Source 和 locator。

## 4. 真实进程联调

启动 FastAPI `127.0.0.1:8000`、Vite `127.0.0.1:5173` 和真实 DeepSeek 兼容模型后确认：

- 后端健康检查返回 `ok`，数据库返回 `ok`，`llm_configured=true`。
- Vite 页面返回 HTTP 200，`/api` 代理可访问后端健康检查。
- 60 条正式中期实体已由 `data/seed/poc/midterm-poc-dataset.json` 导入并人工发布；Agent 能从 SQLite 检索这些实体及证据。
- B-01 真实模型任务完成 H100/H200 显存、带宽和功耗比较，执行检索、实体读取、比较和证据核实，返回 16 条可解析引用。
- B-04 返回示例产品 A=80 GB、示例产品 B=`missing/null`，没有把缺失值写为 0。
- D-04 对不存在 entity_id 保留 `get_entity failed / ENTITY_NOT_FOUND`，没有声称查询成功。
- 另一个未配置模型的临时 API 返回 HTTP 200、`status=failed`、`error.code=LLM_UNAVAILABLE`，无步骤和假报告。
- 使用 `tests/fixtures/datasets/valid_pending.json` 完成预览和确认导入，创建 1 个待审核实体。
- 发布前研究查询总数为 0，Evidence 查询返回 404，证明未发布数据被隔离。
- 人工发布后查询总数为 1，实体为 `published`，Evidence 能返回 Source 标题和 `fixture#memory` locator。
- Playwright + 本机 Edge 完成 E2E-A `4/4 PASS`：页面摘要、研究状态、比较列和比较维度与 `/research/run` JSON 一致。
- API E2E-B `4/4 PASS`，每次使用唯一实体完成导入预览、待审核隔离、人工发布和 Evidence 定位。

额外的导入/发布隔离验证使用合成 fixture，不计入 60 条有效知识数据。真实浏览器 DOM 验证由 Playwright + Edge 完成。

## 5. 数据与已知限制

1. 正式 Dataset 已扩充到 60 个实体：产业 3 条、产品 23 条、技术 34 条；58 个来源、80 条证据，全部可导入并可追溯。
2. 当前只有 H100 SXM、H200 SXM 和 MI300X 具备完整六项标准比较属性；其他 57 个实体是经过来源核验的实体级词条，尚未补齐完整数值矩阵。
3. 本地演示库额外包含 2 条合成流程样例，共显示 62 条实体；合成样例不计入 60 条目标。
4. 固定任务已改用结构化统计断言，不再进行自然语言人工抽检；统计结果为 `93/96 PASS`。
5. 生产级鉴权、高并发和大规模全产业知识库不在本期范围。
