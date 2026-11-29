# G02 系统智能化升级执行报告

## 1. 总体结论

在不破坏旧功能和公共接口的前提下，已完成两条可用于明日展示的真实纵向闭环：

- 需求导向专业推荐：自然语言需求结构化、硬约束过滤、透明排序、证据与澄清；
- 受控动态知识更新：真实官方来源抓取、快照、内容指纹、候选审核、发布和原工具检索。

## 2. 仓库基线

- 分支：`integration`
- 当前全量：106 项 Python 自动化测试通过；
- 旧统计验收：96/96 PASS；
- 旧发布门禁：RELEASE READY；
- 原 9 个 REST 路由和四个专业工具保持可用。

## 3. 六项模块状态

| 模块 | 状态 | 实际完成 |
| --- | --- | --- |
| M1 数据源管理与动态更新 | 已完成 P0 | 来源登记、真实 HTML 抓取、全正文内容指纹、快照、去重、运行记录、失败状态；定时调度未启用 |
| M2 文档解析与知识抽取 | 部分完成 | HTML 标题/简介/段落解析、DocumentChunk、待审核候选；PDF 和复杂属性抽取未完成 |
| M3 领域本体与关系 | 部分完成 | 关系表、受控谓词、Evidence、审核发布、端点为 published 才公开；未做多跳图查询和前端编辑 |
| M4 混合检索与 RAG | 部分完成 | 原名称/关键词检索、结构化推荐过滤、文档片段检索；真实向量检索未实现 |
| M5 用户需求建模与推荐 | 已完成 P0 | 结构化需求、硬约束、软偏好、未知项、澄清、确定性筛选/按 importance 排序、第五个只读工具、依据和证据 |
| M6 用户偏好与反馈 | 已完成最小闭环 | 会话级接受/拒绝、偏好修改、同键本轮覆盖、其他条件保留、拒绝候选后续排除、task_id 校验和会话查询 |

## 4. 修改范围

新增：

- `backend/app/services/recommendation.py`
- `backend/app/services/ingestion.py`
- `backend/app/services/relations.py`
- `backend/app/services/retrieval.py`
- `backend/app/api/v1/recommendation.py`
- `backend/app/api/v1/data_sources.py`
- `backend/app/api/v1/upgrade_extras.py`
- `backend/app/tools/recommend_entities.py`
- `contracts/tools/recommend-entities*.schema.json`
- 前端推荐面板、数据源面板及 API 客户端
- `backend/tests/test_upgrade_features.py`

扩展：

- AgentRequest/AgentResponse optional 字段；
- SQLite 增量表；
- OpenAPI 24 个路径；
- 知识管理前端页签；
- 研究工作台智能推荐模式。

## 5. 接口与数据库

详细接口见 `docs/api/upgrade-api.md`，数据模型见 `docs/data/upgrade-data-model.md`。

原 URL、必需字段和返回结构未删除、未改名。新增路由与 optional 字段向后兼容。

## 6. 实际测试

- 推荐硬约束过滤与证据：PASS
- 需求不完整时澄清：PASS
- 会话反馈和偏好读取：PASS
- HTML 同步候选生成：PASS
- 内容未变化不重复生成候选：PASS
- 候选接受、人工发布、原检索工具命中：PASS
- 关系审核发布与公开查询：PASS
- 未发布关系端点不会经公开查询泄漏：PASS
- 文档片段检索和 Evidence：PASS
- 推荐工具契约、Agent 工具注册与推荐结果承接：PASS
- 软偏好 importance 排序和会话拒绝生效：PASS
- HTML 正文变化触发新快照和候选：PASS
- 缺失值按 0 的违规推荐指令被 Agent/服务双重拦截并回退比较流程：PASS
- 前端 typecheck/build：PASS
- 浏览器推荐结果、反馈调用与数据源页签：3/3 PASS

## 7. 演示完成度

### 推荐闭环

已完成从自然语言到结构化需求、候选筛选、排序、证据、澄清和反馈的完整链路。当前展示使用知识库中的真实 H100/H200/MI300 属性。

### 动态更新闭环

已真实同步 NVIDIA Dynamo 官方文档：

1. 抓取页面；
2. 生成内容哈希和原始快照；
3. 抽取标题/官方简介；
4. 生成待审核候选；
5. 人工接受；
6. 发布 `technology-nvidia-dynamo`；
7. 原 `search_knowledge` 检索命中；
8. 再次同步 changed_count=0。

## 8. 已知问题

1. 向量检索未实现，未返回 semantic 分数。
2. PDF 解析、复杂表格抽取和 AI 深度实体/关系抽取尚未完成。
3. 数据源调度目前为手动触发，定时任务未启用；真实同步适配器目前只实现 HTML，RSS/API/manual_upload 未实现。
4. 文档片段目前通过只读 REST 查询，尚未注册为 Agent 工具。
5. 管理接口仅适合本地演示，没有生产级认证。
6. 推荐依赖知识中已有数值属性；大多数扩展词条仍只有实体级证据，无法参与数值排序。

## 9. 明日演示建议

按 `docs/operations/demo-guide.md` 执行。先展示推荐闭环，再展示动态更新，最后打开 Dynamo 已发布词条和 H100→CUDA 关系。
