# G02 分支集成与联调报告

- 日期：2026-11-27
- 集成分支：`integration`
- 集成基线：`a67e4b3`
- 环境：Windows，Python 3.11.18，Node.js 20.19.5
- 结论：四个远程功能分支可合并，自动化测试全部通过，现有代码链路可启动并连通；真实知识数据与 LLM 未交付，系统不能进入最终验收。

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

- Python 3.11.18：`python -m pytest backend/tests tests -q`，结果为 `85 passed`。
- Node.js 20.19.5：`npm ci` 与 `npm run build` 通过。
- 契约校验：12 个 JSON Schema、4 个公共样例、8 个工具输入/结果 fixture、引用闭合和 OpenAPI 路径/引用面全部通过。
- 固定任务集：24 条，A/B/C/D 四类各 6 条。
- 启动预检：`python scripts/run_local.py --check` 输出 `PREFLIGHT PASS`。
- 性能门禁：健康检查 20 次 p95 24.5 ms，实体列表 10 次 p95 26.0 ms。

新增 `backend/tests/agent/test_backend_tool_integration.py`，使用真实 SQLite、真实 `published` 数据和真实四个专业工具执行 Agent 编排；一次研究按 `search_knowledge -> get_entity -> get_evidence` 完成，并返回可解析的 Evidence、Source 和 locator。

## 4. 真实进程联调

同时启动 FastAPI `127.0.0.1:8000` 和 Vite `127.0.0.1:5173` 后确认：

- 后端健康检查返回 `ok`，数据库返回 `ok`。
- Vite 页面返回 HTTP 200，`/api` 代理可访问后端健康检查。
- 前端代理提交研究请求能到达后端；未配置 LLM 时返回 HTTP 200、`status=failed`、`error.code=LLM_UNAVAILABLE`，没有生成假报告。
- 使用 `tests/fixtures/datasets/valid_pending.json` 完成预览和确认导入，创建 1 个待审核实体。
- 发布前研究查询总数为 0，Evidence 查询返回 404，证明未发布数据被隔离。
- 人工发布后查询总数为 1，实体为 `published`，Evidence 能返回 Source 标题和 `fixture#memory` locator。

该导入/发布验证使用合成 fixture，不计入 60 条有效知识数据。页面通过 HTTP 代理验证，未执行真实浏览器 DOM 自动化。

## 5. 未完成与阻塞

1. 远程没有成员 2 数据分支；仓库 `data/` 没有可导入的 JSON/CSV/JSONL 知识样本，60 条有效词条未交付。
2. 当前环境没有 LLM 配置。24 条固定任务实跑中，D-06 的模型不可用行为通过，其余 23 条只能完成结构校验，不能证明真实研究与综合能力。
3. 发布门禁当前为 `RELEASE NOT READY`：15 个环境/契约门禁中 14 个通过，`knowledge-seed` 失败；12 个验收阻塞项中 BKR-10、BKR-12 通过。
4. 完整浏览器交互、真实模型调用、60 条数据上的任务评测和最终验收仍需在数据和模型交付后重新执行。

以上未完成项不得通过修改测试预期、使用 Mock 结果或伪造知识数据来消除。
