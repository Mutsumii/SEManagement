# G02 AI 算力与大模型产业研究 Agent 系统

## 运行前端

使用 Node.js 20.19 及以上的 20.x 版本。以下命令都在仓库根目录执行。

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

浏览器打开 [研究工作台](http://127.0.0.1:5173/)。前端默认调用真实 API，开发服务器将 `/api` 转发到 `http://127.0.0.1:8000`。可在仓库根目录从 [.env.example](.env.example) 复制 `.env` 并修改 `G02_API_PROXY_TARGET`。生产环境可将 `frontend/dist/` 部署到静态服务，并通过同源反向代理转发 `/api`。若使用独立 API 域名，在构建前设置 `VITE_API_BASE_URL`，并由后端允许对应的前端来源。

当前仓库的 FastAPI 入口为空。需要使用实现了 [OpenAPI 契约](contracts/openapi.json) 的后端，才能验证真实模型、数据库和索引流程。前端处理后端、模型不可用及接口错误。演示数据仅在显式启动 Mock 时启用。

### Mock 演示

```sh
npm --prefix frontend run dev:mock
```

Mock 页面会持续标明演示模式。研究结果使用仓库的合成响应样例；输入“模拟部分完成”或“模拟失败”可验证相应状态。知识管理可下载合成 JSON 或 CSV 样例，执行校验、确认导入、人工发布、查看发布结果和提交修订。Mock 数据以及当前研究会话均在页面刷新时重置。

## 页面与接口

| 页面 | 功能 |
| --- | --- |
| 研究工作台 | 提交任务和可选约束、查看研究计划和工具执行记录、摘要、报告、信息缺口、警告，以及携带最近对话的连续追问 |
| 对比与证据 | 按研究轮次查看对象和指标，核对缺失或不可比较的单元格，查看证据定位、摘录、来源链接和版本 |
| 知识管理 | 搜索、筛选与分页查看发布词条和实体属性，预览 CSV/JSON，确认导入，人工发布与提交版本修订 |

同步研究接口完成后返回执行记录。等待期间页面仅显示请求状态。正式知识查询只包含已发布版本。发布和修订均由后台 API 执行。

导入 API 接受规范 Dataset JSON。JSON 文件直接提交；前端额外支持一个 CSV 适配格式，表头为 `record_type,data`，每行是一条 `entity`、`source` 或 `evidence` 记录，`data` 为对应的 JSON 对象，按 CSV 规则转义。页面提供模板。CSV 在前端转成与 JSON 文件相同的 Dataset，后端负责校验和写入。

待审核列表、待审核详情和历史版本查询需要后续接口支持。人工审核页展示当前页面会话提交的导入和修订记录。确认导入返回汇总数量时，部分导入的记录会标成候选。也可以输入已核对的实体 ID 进行人工发布。已发布知识页展示服务端返回的当前发布版本。

## 检查与构建

```sh
npm --prefix frontend run typecheck
npm --prefix frontend run build
python scripts/validate_contracts.py
```

契约检查的 Python 依赖见 [requirements-contract-validation.txt](scripts/requirements-contract-validation.txt)。
