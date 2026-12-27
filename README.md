# G02 AI 算力与大模型产业研究 Agent 系统

G02 是面向 AI 算力与大模型产业的研究原型，采用 Vue 3 + Vite、FastAPI、SQLite 和受控的单 Agent 调用链路。研究工具只读取已发布知识，关键事实必须关联证据；模型不可用时返回明确失败状态。智能升级在保留原四个研究工具的基础上，增加只读推荐工具 `recommend_entities`、结构化推荐面板和受控数据源更新页。

首次从远端下载、安装依赖、初始化数据库和启动系统，见 [DOWNLOAD_AND_RUN.md](DOWNLOAD_AND_RUN.md)。

当前正式中期 Dataset 含 60 个实体、58 个来源和 80 条证据，详见 [数据汇总](docs/data/dataset-summary.md) 与 [来源登记](docs/data/source-register.md)。固定任务统计验收结果见 [统计报告](docs/testing/statistical-acceptance-report.md)。

## 运行环境

- Python 3.11.x
- Node.js 26.x LTS

后端和前端分别使用 `127.0.0.1:8000` 与 `127.0.0.1:5173`。根目录 `.env.example` 包含真实 API、模型和冻结超时配置；复制为 `.env` 后填写本地模型配置，禁止提交真实密钥。后端启动时会自动加载根目录 `.env`，进程环境变量优先于 `.env`。

API Key 只填写在仓库根目录的 `.env`：

```dotenv
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=你的本地密钥
LLM_MODEL=你的模型名称
# 终期 TASK-019：公网公开资料自动补查与受控自动发布闭环（默认可按环境开启/关闭）
RESEARCH_WEB_COLLECTION_ENABLED=true
RESEARCH_AUTO_PUBLISH_VERIFIED=true
```

如果使用其他 OpenAI 兼容服务（如 DeepSeek：`LLM_BASE_URL=https://api.deepseek.com`、`LLM_MODEL=deepseek-chat`），将对应项替换为真实值。修改 `.env` 后需要重启后端；前端不得使用 Key 环境变量。开启公网补查后，系统对未知/缺失/陈旧公开事实执行 SSRF 安全抓取、多源原文解析、受控自动核验与幂等发布，并在同轮事务重查后回答；人工锁定、已拒绝及争议冲突项不会被自动覆盖。

## 启动后端

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r tests\requirements.txt
Set-Location backend
..\.venv\Scripts\python.exe -m app.db.init_db
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

健康检查为 `GET http://127.0.0.1:8000/api/v1/health`。未配置 LLM 时，知识治理和确定性知识/推荐服务仍可使用；需要 LLM 的研究 Agent 会返回 `failed / LLM_UNAVAILABLE`，不会伪造研究结果。

## 运行前端

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

浏览器打开 [研究工作台](http://127.0.0.1:5173/)。前端默认调用真实 API，开发服务器将 `/api` 转发到 `http://127.0.0.1:8000`。生产环境可将 `frontend/dist/` 部署到静态服务，并通过同源反向代理转发 `/api`。

### Mock 演示

```sh
npm --prefix frontend run dev:mock
```

Mock 页面会持续标明演示模式。研究结果使用仓库的合成响应样例；输入“模拟部分完成”或“模拟失败”可验证相应状态。知识管理可下载合成 JSON 或 CSV 样例，执行校验、确认导入、人工发布、查看发布结果和提交修订。Mock 数据以及当前研究会话均在页面刷新时重置。

## 页面与接口

| 页面 | 功能 |
| --- | --- |
| 研究工作台 | 提交研究任务或智能推荐、查看需求结构、候选排序、证据、信息缺口和连续追问，并可记录会话级接受/拒绝/偏好反馈 |
| 对比与证据 | 按研究轮次查看对象和指标，核对缺失或不可比较的单元格，查看证据定位、摘录、来源链接和版本 |
| 知识管理 | 搜索和导入发布知识；登记真实数据源、手动同步、查看快照与候选、人工接受/拒绝并复用原发布流程 |

同步研究接口完成后返回执行记录。等待期间页面仅显示请求状态。正式知识查询只包含已发布版本。发布和修订均由后台 API 执行。

导入 API 接受规范 Dataset JSON。JSON 文件直接提交；前端额外支持一个 CSV 适配格式，表头为 `record_type,data`，每行是一条 `entity`、`source` 或 `evidence` 记录，`data` 为对应的 JSON 对象，按 CSV 规则转义。页面提供模板。CSV 在前端转成与 JSON 文件相同的 Dataset，后端负责校验和写入。

待审核列表、待审核详情和历史版本查询需要后续接口支持。人工审核页展示当前页面会话提交的导入和修订记录。确认导入返回汇总数量时，部分导入的记录会标成候选。也可以输入已核对的实体 ID 进行人工发布。已发布知识页展示服务端返回的当前发布版本。

完整启动、重新部署和发布门禁见 [部署说明](docs/operations/deployment.md)；接口以 [OpenAPI 契约](contracts/openapi.json) 为准，模块边界见 [开发接口与任务交接规范](docs/architecture/G02_开发接口与任务交接规范_v1.3.md)。

## 测试与构建

```sh
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend run build
$env:PYTHONPATH='backend'
python -m pytest backend/tests tests -q
python scripts/validate_contracts.py
python scripts/audit_parallel_contract.py
python evaluation/scripts/validate_tasks.py
npm --prefix frontend run test:e2e
```

系统测试方案、固定任务和测试报告在 [docs/testing/test-plan.md](docs/testing/test-plan.md)。当前能否发布以 [docs/testing/test-report.md](docs/testing/test-report.md) 的当次结果为准。部署检查没有通过时，不能把系统说成已经启动。

智能化升级的推荐/数据源接口见 [升级 API](docs/api/upgrade-api.md)，明日演示顺序见 [演示指南](docs/operations/demo-guide.md)。
