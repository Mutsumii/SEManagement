# G02 成员4交付与自测记录（2026-11-22）

交付范围：项目计划书 V2.0 中 T6（SQLite、持久化、人工审核发布、修订、查询 API）及 T7（四个专业工具），参与 T3/T4/T5/T8/T9/T11/T12 协作。对照仓库现有 `docs/architecture/G02_开发接口与任务交接规范_v1.3.md`、`contracts/`；不擅自改动团队共享 Schema。

## 代码与责任边界

工作分支：`feature/m4-backend-database`；首轮代码提交 `39079ef`。代码只在 `backend/` 和 `data/.gitignore` 中，未更改成员2/3/5/6模块、公共 JSON Schema、OpenAPI 或正式项目计划。

| 内容 | 已验证的实际实现 |
| --- | --- |
| DB 初始化/事务 | SQLite Schema、初始化脚本、外键约束、事务提交/回滚；支持 `G02_DB_PATH` 隔离 |
| 数据模型 | Entity / Attribute / Source / Evidence，属性证据关联、人工审核记录、发布快照和历史版本 |
| JSON/CSV | 冻结 Dataset JSON 校验和导入预览、冲突检查、提交后进入 pending_review；CSV 离线转换格式与前端一致 |
| 查询/管理 API | 9 个 `/api/v1` 路径；统一 JSON 信封和错误码；研究入口自动对接成员3 |
| 专业工具 | search_knowledge / get_entity / get_evidence / compare_entities；严格输入输出校验和 evidence_ids |
| 安全性边界 | Agent 工具只读、只有 published 可检索、仅人工 publish、未发布词条隔离、缺失值为 null、不伪造证据 |
| 修订 | 旧发布版保持可读，修订版待人工审核，发布后切换；保留历史和操作人信息 |

## 实际运行的测试与证据

- 本功能分支：`cd backend && python -m pytest -q tests/test_member4.py` → **15 passed**，1 项第三方测试客户端弃用警告。
- `python scripts/validate_contracts.py` → **PASS**，共 12 JSON Schema、样例、工具结果及 OpenAPI 机器契约通过。
- `python -m app.db.init_db` → **PASS**，初始化数据库（测试后正式数据库仍无真实知识词条）。
- 真实 Uvicorn HTTP GET /api/v1/health → **PASS**，不是仅凭 Mock。
- 临时集成工作区：本分支 + 远程 `feature/m3-research-agent` + `feature/m5-research-frontend`，Git 合并无冲突（**只做临时验证，没有合入 main 或推送集成结果**）。
- 合并后 `cd backend && python -m pytest -q tests` → **38 passed**；真实 SQLite + 成员3 Agent 注册器对接四个工具的独立 smoke → **PASS**，无 LLM 时返回 `failed / LLM_UNAVAILABLE`，未冒充真实回答。
- 临时合并后的前端 `npm ci && npm run build`（含 `vue-tsc --noEmit`）→ **PASS**。实际测试设备为 Node 24.15.0，团队基线为 Node 20 LTS，正式验收应由成员5/6在统一版本环境再次执行。

## 尚需其他成员 / 项目组完成的条件

1. **成员2**：提交不少于60条有效知识样本、来源和证据，以及正式字段/属性字典；本端没有虚构真实产业数据，也没有以合成测试数据冒充提交数据。
2. **成员3**：提供实际可调用的 LLM 配置，执行真实研究任务及24项固定任务评测；已验证可自动对接其分支和四个真实工具。
3. **成员5/6**：在指定 Node/Python 版本下进行浏览器真实操作、完整前后端与 Agent 端到端回归和部署验收。本轮执行的是模拟 HTTP/集成自动化测试及前端构建，没有宣称已跑浏览器 E2E。
4. **成员1/2**：确认涉及新增或修改事实证据的修订如何传入新的 Source/Evidence。现行冻结修订 API 的请求体只有 Entity，不能凭空产生新的证据；因此涉及事实值变化的修订会被拒绝（422），元数据修订已完整通过测试。未自行破坏公共契约。
5. **项目经理**：确认 PR 合并目标和依赖版本。目前 GitHub 仅有 main 及成员3/4/5功能分支，没有 integration 分支；本模块不直接推送 main。
6. **生产安全限制**：管理员接口仅适合绑定 127.0.0.1 的本地课程演示；正式公网服务需补身份认证和权限管理。非本期高并发生产范围。

## 交接与重现

参见 `backend/README.md`（启动命令、DB 文件、REST API、CSV 格式、工具调用和版本规则）；代码契约参见 `contracts/openapi.json`。
建议由项目经理在 GitHub 对本分支发起 PR，复核无公共字段改动，然后与成员3、5分支合并并交成员6做端到端验收。

**结论：成员4职责范围内可独立实现的数据库、管理 API 和专业工具首版已完成并通过真实自测，可以提交代码与测试报告；全组系统最终验收、真实数据及真实 LLM 研究流程尚未全部完成。**
