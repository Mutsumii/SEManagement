# G02 成员 4 — 后端、数据库与专业工具

本目录实现 V2.0 计划书中 T6/T7 的后端职责。公共机器契约由仓库根目录 `contracts/` 定义，禁止在后端另建不兼容的字段或 API。

## 技术与启动

Python 3.11.x、FastAPI、Pydantic、SQLite。依赖见 `requirements.txt`，目前为本地自测的固定版本；整合时团队应确认其与成员 3 依赖一致。

在仓库根目录：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd backend
..\.venv\Scripts\python.exe -m app.db.init_db
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

如使用项目根目录下的虚拟环境，请根据实际环境调整解释器路径。默认数据库位于仓库根目录 `data/g02.db`，通过 `G02_DB_PATH` 可切换。运行时数据库与密钥不提交 Git。首次启动自动初始化，不会自动插入伪造产业数据。

测试：

```powershell
cd backend
python -m pytest tests/test_member4.py -q
cd ..
python scripts/validate_contracts.py
```

## 对外契约

九个 API 按 `contracts/openapi.json` 定义：

- `GET /api/v1/health`
- `POST /api/v1/research/run`（由成员 3 实现 Agent；本端仅接入）
- `GET /api/v1/knowledge/entities`
- `GET /api/v1/knowledge/entities/{entity_id}`
- `GET /api/v1/evidence/{evidence_id}`
- `POST /api/v1/admin/import/preview`
- `POST /api/v1/admin/import/commit`
- `POST /api/v1/admin/entities/{entity_id}/publish`
- `POST /api/v1/admin/entities/{entity_id}/revise`

完整的实际 JSON 入参和响应，以 `contracts/openapi.json` 和 `contracts/knowledge.schema.json` 为准；成功响应统一为 `{ok:true,data,request_id}`，失败响应为 `{ok:false,error,request_id}`（研究 Agent 的同步响应直接为 AgentResponse）。

研究工具 `search_knowledge`、`get_entity`、`get_evidence`、`compare_entities` 都是同步只读函数，位于 `app/tools/`，其输入输出严格使用冻结 Schema。独立调用：`from app.tools.registry import create_registry`，再 `registry.call(tool_name, arguments)`。每个研究任务重新创建注册表，单任务最多 8 次调用。也可由成员 3 的注册表自动发现这四个函数。

`POST /research/run` 在成员 3 Agent 分支合并后自动加载 `AgentService.from_env(use_mock_tools=False)`，不会将 Mock 当作真实回答。LLM 未配置时 Agent 返回 `failed/LLM_UNAVAILABLE`，而数据库、检索、审核仍可用。

## 知识导入和版本管理

知识来源：成员 2 提交的真实 Dataset JSON 或 CSV；CSV 互通格式与成员 5 前端 `src/importData.ts` 一致，表头为 `record_type,data`，每行的 `data` 是 JSON 对象，`record_type` 是 `entity`、`source` 或 `evidence`。Entity 中的 `attributes` 为嵌套数组。

无需运行数据库即可离线转换：

```powershell
cd backend
python -m app.services.csv_converter sample.csv dataset.json
```

转换不会直接写入数据库，仍须通过 `/admin/import/preview` 校验，然后由维护者提交 `/admin/import/commit`。提交的词条统一为 `pending_review`，只有明确审核发布后才能被研究查询或 Agent 调用。重复 ID、冲突来源、无效证据引用在预览阶段明确报错。所有数据变更在事务中完成。

修订 API 接收原有 Entity JSON 或显式下一版本 Entity；后端自行递增版本号，新版本状态为 `pending_review`，在审核前旧 `published` 版本继续可查，发布后原子切换。旧版本快照保存在 `entity_history` 与 `published_snapshots` 中。

**数据边界：** 现行公开修订请求不接受新的 Source/Evidence 对象。涉及修改事实值、证据或单位的修订因无法提供新证据而会被拒绝（422），不能借旧证据伪造新事实。此类改动要由成员 1/2 冻结扩展契约后实现。修改标题、描述、别名等不改变事实证据的元数据修订已可用。

## 本机自测与团队交接

- `app/db/`：SQLite 初始化、Entity/Attribute/Source/Evidence、审核记录、历史快照与事务。
- `app/api/v1/`：REST 路由，统一异常。
- `app/tools/`：四个真实同步工具、JSON Schema 与 Pydantic 交叉校验。
- `app/services/csv_converter.py`：与前端一致的 CSV 转 Dataset 工具。
- `tests/test_member4.py`：全部使用临时独立 SQLite 测试库，不污染演示库。

系统仅面向本地课程演示，未实现生产鉴权、高并发服务及全网爬取。审核接口需要人工操作及审核人信息；演示时统一绑定本机地址，正式联网部署前须补充身份认证。真实知识样本、LLM 配置及 Agent/前端端到端演示需要成员 2/3/5/6 完成联调。

不得提交 `data/g02.db`、`.env`、`.venv`、测试缓存或其他成员的代码。
