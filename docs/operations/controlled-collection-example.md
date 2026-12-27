# 受控采集本地样例

本目录样例只用于验证“研究端请求补证 → 宿主授权采集 → 待审候选”的调用边界。`sample-source.html` 是显式合成、可分发夹具，不是实际产品资料。

采集默认关闭。只有同时满足下列条件时，正常研究入口才会创建采集作用域：

1. `RESEARCH_COLLECTION_ENABLED=true`；
2. `RESEARCH_COLLECTION_CONFIG` 指向启用的配置文件；
3. 配置中的 `allowed_source_refs` 与数据库中已登记且启用的 `data_source_watches` 相交；
4. 离线样例文件存在且未超过大小限制。

配置样例中的 `../examples/task016/sample-source.html` 以 `SEManagement/backend/` 为后端工作目录解析。

## 默认关闭启动

清除采集相关环境变量，再从仓库根目录启动：

```powershell
Remove-Item Env:RESEARCH_COLLECTION_ENABLED -ErrorAction SilentlyContinue
Remove-Item Env:RESEARCH_COLLECTION_CONFIG -ErrorAction SilentlyContinue
.\.venv311\Scripts\python.exe scripts\run_local.py
```

此时 `request_material` 不进入工具目录，不出现在模型 Prompt，不创建采集候选。

## 使用隔离数据库启用样例

不要把样例配置指向正式库。为本地验证准备隔离数据库路径：

```powershell
$env:G02_DB_PATH = (Join-Path $PWD ".task016-example.db")
$env:RESEARCH_COLLECTION_ENABLED = "true"
$env:RESEARCH_COLLECTION_CONFIG = (Resolve-Path ".\examples\task016\collector.config.example.json")
```

启动后端前，应通过现有数据源管理入口在 `$env:G02_DB_PATH` 中登记并启用 `task016-local-sample`：

```powershell
$env:G02_DB_PATH = (Join-Path $PWD ".task016-example.db")
.\.venv311\Scripts\python.exe -m app.db.init_db
```

然后在知识管理页面或 `POST /api/v1/admin/data-sources` 登记：

```json
{
  "watch_id": "task016-local-sample",
  "name": "G02 Synthetic Collector Sample",
  "source_type": "manual_upload",
  "access_mode": "manual",
  "enabled": true,
  "candidate_entity_type": "product"
}
```

再启动后端和前端：

```powershell
.\.venv311\Scripts\python.exe scripts\run_local.py
```

或在已打开的环境中只启动后端：

```powershell
Push-Location backend
..\.venv311\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```

## 独立运行现有全链探针

以下探针替换了研究模型和采集模型，FastAPI、部署采集工厂、权限交集、隔离 SQLite、候选审核和发布路径均为真实工程代码：

```powershell
$env:TASK012_LIVE_MODE = "1"
.\.venv311\Scripts\python.exe tests\support\task011_live_app.py
```

另一个终端启动前端并运行浏览器探针：

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
cd frontend
.\node_modules\.bin\playwright.cmd test --config playwright.task012.config.ts
```

该探针属于：

- 离线传输作用域；
- 研究和采集模型均为本地脚本替身；
- 使用隔离临时数据库；
- 不代表真实模型自主发现公网来源。

启用配置时创建待审候选；候选正文不进入研究模型、公开响应或最终引用。审核端可以读取快照、locator 和候选原文；审核发布后，新研究才能看到新依据。默认启动和条件不满足时不产生采集写入。
