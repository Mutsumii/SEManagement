# 智能化升级数据模型

本升级使用 SQLite 增量表，不替换原 Entity/Attribute/Source/Evidence 表。

## DataSourceWatch

`data_source_watches` 保存受控来源、访问方式、可信级别、检查时间、内容指纹和 HTTP 版本信息。访问令牌不得写入数据库。

## DocumentSnapshot

`document_snapshots` 保存来源文档标题、URL、抓取时间、内容哈希、原始 HTML 路径和解析状态。原始快照位于 `data/imports/snapshots/`，不提交 Git。

## IngestionRun

`ingestion_runs` 记录发现、获取、变化、解析、候选和错误计数。外部访问失败会写入 failed 状态和错误摘要。

## KnowledgeCandidate

`knowledge_candidates` 保存候选实体、来源和证据的完整 payload。候选只允许：

- `pending`；
- `accepted`；
- `rejected`。

接受后进入原 `pending_review` 实体流程，不会自动发布。

## EntityRelation

`entity_relations` 保存有方向的受控关系、qualifiers、Evidence、版本和状态。公开查询只返回 published 关系。

## DocumentChunk

`document_chunks` 保留 `document_id`、locator、文本和内容哈希。文档片段查询只返回其 Source 已关联 published Entity 的片段。

## RecommendationTask / SessionPreference / Feedback

- `recommendation_tasks` 用于校验反馈对应的真实 task_id；
- `session_preferences` 只保存会话内明确确认的偏好和用户拒绝的候选 ID；
- `recommendation_feedback` 保存接受、拒绝和约束修改。

后续推荐会合并同一会话中仍然有效的约束/偏好，本轮同键条件覆盖旧值；被明确拒绝的实体不会再次进入候选。系统不根据一次选择自动推断长期用户画像。
