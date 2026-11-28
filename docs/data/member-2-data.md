# G02 系统设计报告：数据工程与知识治理模块

| 项目 | 内容 |
|---|---|
| 项目 / 组号 | G02 AI 算力与大模型产业研究 Agent 系统 / G02 |
| 模块负责人 | 成员 2 宁文洁 |
| 检查分支 | `feature/data-midterm-poc` |
| 检查版本 | `HEAD = 43f8b15`；同时检查当前工作区中尚未提交的数据文件 |
| 检查日期 | 2026-11-23 |
| 文档版本 | v1.0（可供张钊整合的成员模块材料） |

> 说明：本文件只描述成员 2 负责的数据工程与知识治理范围。导入落库、数据库、REST API、Agent 调用和前端展示分别由成员 4、成员 3、成员 5 负责；本文只说明这些边界上的输入输出和数据约束。

> 归档说明（2026-11-28）：本报告保留成员 2 在 2026-11-23 的检查时点。文中“后端入口为空”“文件尚未提交”等描述属于当时状态；当前 Dataset 已归档到 `data/seed/poc/midterm-poc-dataset.json` 并扩充到 60 个实体、58 个来源、80 条证据，四个功能分支已完成集成，最新联调结果见 `docs/testing/integration-report.md`。

## 1. 模块范围与职责

本模块负责把公开的产业、产品和技术资料整理为可校验、可追溯、可审核的知识数据，具体包括：

- 维护 `contracts/knowledge.schema.json` 的字段语义和数据约束；
- 定义冻结的六项产品比较属性及数据字典；
- 选择代表性实体，采集官方来源并形成短摘录证据；
- 对名称、型号、数值、单位、精度和指标口径进行规范化；
- 生成符合统一 Dataset JSON 格式的首批 PoC 样本；
- 规定缺失值、来源版本、重复词条和待审核数据的处理方式。

不负责：SQLite 表结构、Repository、导入预览/提交 API 的后端实现，Agent 工具编排，以及前端页面。因此，本文中的“已实现”指 Schema 和数据文件已经存在并完成静态校验；不表示数据已落库或已经发布。

当前交付范围是 10 条代表性实体，覆盖产业 3 条、产品 3 条、技术 4 条。产品选取 NVIDIA H100 SXM、NVIDIA H200 SXM 和 AMD Instinct MI300X，三者均包含相同的六个比较属性，可直接支撑容量、带宽、互联、功耗、精度和软件生态比较。

## 2. 实际代码与数据文件

| 路径 | 当前作用 | 状态 |
|---|---|---|
| `contracts/knowledge.schema.json` | Dataset JSON Schema Draft 2020-12，定义 Entity、Attribute、Source、Evidence | 已实现，已通过契约校验 |
| `data/seed/poc/midterm-poc-dataset.json` | 首批 10 条实体的正式导入样本 | 已实现，已通过 Schema 与引用校验；全部待审核 |
| `docs/data/midterm-data-collection.md` | 选题、来源、采集规则、GitHub 资源取舍和扩充方案 | 已实现 |
| `docs/data/attribute-dictionary.md` | 六项标准比较属性及通用字段口径 | 已实现 |
| `scripts/validate_contracts.py` | 校验公共契约、示例和跨记录语义 | 已实现；当前仅直接校验脚本内置 Dataset，实际 PoC 文件需单独校验 |

截至检查时，`data/seed/` 和 `docs/data/` 位于当前工作区但尚未提交；本报告中的检查版本因此同时包含 `43f8b15` 和上述未提交文件，不能把数据样本误认为已经进入远端主分支。

## 3. 核心组件与执行过程

### 3.1 组件划分

```mermaid
flowchart LR
    A[公开来源] --> B[来源登记 Source]
    B --> C[短摘录 Evidence]
    C --> D[实体 Entity]
    C --> E[属性 Attribute]
    D --> F[Dataset JSON]
    E --> F
    F --> G{Schema 与跨记录校验}
    G -->|不通过| H[修正字段/引用/口径]
    H --> F
    G -->|通过| I[待审核导入包]
    I -.交由成员4.-> J[导入预览/提交]
    J -.人工审核.-> K[发布后知识]
```

其中，成员 2 完成“公开来源 → Dataset JSON → 校验”这一段；`导入预览/提交`和`人工审核发布`是后端边界，当前只存在 OpenAPI 契约，尚不能声称已经通过实际服务执行。

### 3.2 数据治理步骤

1. **选题与粒度控制**：一个实体对应一个具体产品型号或清晰技术/产业概念，H100 SXM、H200 SXM 和 MI300X 分别建词条，不把同系列型号合并。
2. **来源登记**：记录标题、发布者、来源类型、URL、访问时间、版本和备注；发布日期未知时写 `null`，不推定。
3. **证据摘录**：保存简短原文、定位信息和获取时间。实体级证据支撑定义，属性级证据通过 `attribute_id` 支撑具体数值。
4. **属性规范化**：标准数值写入 `value` 和可可靠换算时的 `normalized_value`，单位独立放在 `unit`；不能可靠统一的口径保留原始值并用 `notes` 说明。
5. **Dataset 组装**：使用顶层 `entities`、`sources`、`evidence` 三个数组；属性内嵌于实体仅是导入便利结构。
6. **发布前校验**：检查必填字段、类型、枚举、ID 引用、`comparison_key == key`、属性证据覆盖和实体/来源/证据 ID 唯一性。
7. **待审核交接**：整批样本保持 `pending_review`，交由成员 4 的导入与审核链路处理；数据模块不自动发布。

## 4. 输入、输出与接口

### 4.1 数据输入输出

- **输入**：厂商产品页、官方文档、论文、研究机构报告等公开资料；来源选择和取舍规则见 `docs/data/midterm-data-collection.md`。
- **输出**：一个 `dataset_version = "1.0"` 的 JSON 对象，包含 `entities[]`、`sources[]`、`evidence[]`。
- **消费方**：成员 4 的导入服务先校验并预览，确认后入库为待审核数据；成员 3 只能通过已实现且只读的专业工具访问已发布知识。
- **关键约束**：属性中的 `evidence_ids` 只能引用 Evidence ID，不能放 Source ID；Source 只能经 Evidence 与实体数据和来源信息建立关联。

### 4.2 与后端交界面的契约

| 接口 | 输入 | 输出 / 约束 | 当前状态 |
|---|---|---|---|
| `POST /api/v1/admin/import/preview` | `{"dataset": <knowledge.schema.json>}` | 返回 `preview_id`、有效标记、实体/来源/证据计数、错误、警告和重复候选；定义 `422`、`500` 错误 | OpenAPI 已定义；后端实现属成员 4，【待确认】实际运行结果 |
| `POST /api/v1/admin/import/commit` | `preview_id`、`confirmed_by` | 确认导入，数据进入待审核状态；定义 `404`、`422`、`500` 错误 | OpenAPI 已定义；【待确认】实际事务和状态迁移 |
| `POST /api/v1/admin/entities/{entity_id}/publish` | `reviewed_by`、`review_note` | 人工审核发布实体，返回实体信封；定义 `404`、`409`、`422` 错误 | OpenAPI 已定义；发布权限与状态校验属成员 4 |

以上路径来自 `contracts/openapi.json`，当前 `backend/app/main.py` 仍是空文件，故只能描述契约，不能描述成已实现的运行时接口。

## 5. 数据结构与数据设计

### 5.1 实体关系

```mermaid
erDiagram
    ENTITY ||--o{ ATTRIBUTE : contains
    ENTITY ||--o{ EVIDENCE : has
    SOURCE ||--o{ EVIDENCE : supports
    ATTRIBUTE ||--o{ EVIDENCE : evidenced_by

    ENTITY {
      string entity_id PK
      string entity_type
      string name
      string normalized_name
      string status
      int version
    }
    ATTRIBUTE {
      string attribute_id PK
      string entity_id FK
      string key
      string comparison_key
      string value_type
      string unit
      string evidence_ids
    }
    SOURCE {
      string source_id PK
      string source_type
      string url
      datetime accessed_at
    }
    EVIDENCE {
      string evidence_id PK
      string source_id FK
      string entity_id FK
      string attribute_id FK
      string locator
      string quote
    }
```

### 5.2 核心对象与字段

| 对象 | 核心字段 | 设计说明 |
|---|---|---|
| Entity | `entity_id`、`entity_type`、`name`、`normalized_name`、`aliases`、`category`、`description`、`status`、`version`、时间戳 | 表达一个具体产业、产品型号或技术概念；状态限定为 `draft`、`pending_review`、`published`、`archived` |
| Attribute | `attribute_id`、`entity_id`、`key`、`display_name`、`value`、`normalized_value`、`unit`、`comparison_key`、`value_type`、`evidence_ids`、`notes` | 属性以稳定 ID 和标准键表达；一期强制 `comparison_key == key`，单位独立字段 |
| Source | `source_id`、`title`、`publisher`、`url`、`source_type`、`published_at`、`accessed_at`、`source_version`、`notes` | 记录来源身份和版本；`source_type` 为 `official_doc`、`vendor_page`、`paper`、`dataset`、`other` |
| Evidence | `evidence_id`、`source_id`、`entity_id`、`attribute_id`、`locator`、`quote`、`captured_at`、`source_version`、`notes` | 将实体或属性指回具体来源位置；只保存短摘录，不复制整页资料 |

Dataset 顶层只允许 `dataset_version`、`entities`、`sources`、`evidence`，并设置 `additionalProperties: false`。这使导入格式稳定，也避免同时存在顶层属性数组和第二套字段来源。

### 5.3 冻结点比较属性字典

| 属性键 | 展示名 | 类型 / 单位 | 比较规则 |
|---|---|---|---|
| `memory_capacity_gb` | 显存容量 | number / GB | 仅比较同口径显存容量 |
| `memory_bandwidth_tb_s` | 显存带宽 | number / TB/s | 保留厂商峰值带宽口径 |
| `interconnect` | 互联技术 | string | 保留链路类型、数量与带宽，不把 NVLink 与 Infinity Fabric 直接合并为数字 |
| `power_consumption_w` | 功耗 | number / W | 在 `notes` 区分最大可配置 TDP 与典型/峰值板卡功耗 |
| `compute_precision` | 计算精度支持 | string | 当前值为演示用代表性精度，不宣称穷举全部支持精度 |
| `software_ecosystem` | 软件生态 | string | 记录主要软件栈；附加产品需在备注中说明 |

### 5.4 首批样本与证据覆盖

| 类型 | 数量 | 实体 | 属性 / 证据情况 |
|---|---:|---|---|
| 产业 | 3 | AI 算力产业、AI 数据中心产业、大模型产业 | 无标准比较属性；各有 1 条实体级证据 |
| 产品 | 3 | H100 SXM、H200 SXM、MI300X | 每个产品 6 个属性、8/8/7 条证据，覆盖全部属性 |
| 技术 | 4 | CUDA、ROCm、PyTorch、Transformer | 无标准比较属性；各有 1 条实体级证据 |

整批数据共 10 个实体、18 个属性、8 个来源、30 条证据。8 个来源中，厂商页面 3 个、官方文档 3 个、论文 1 个、其他研究机构报告 1 个；所有属性均有至少一条 Evidence，20 条证据关联属性，10 条证据用于实体级定义。

### 5.5 持久化边界

Schema 明确要求：导入后将 Entity、Attribute、Source、Evidence 分别持久化，不能把整个知识库作为一个 JSON 字段保存。当前仓库没有实际数据库实现，因此表名、索引、外键和事务方式不能由成员 2 推断；这些应由成员 4 根据 Schema 和 `contracts/openapi.json` 落实并回填本报告。

## 6. 异常、边界与安全处理

| 风险 | 当前处理 | 边界 / 待确认 |
|---|---|---|
| 必填字段缺失、类型或枚举错误 | `knowledge.schema.json` 的 `required`、`type`、`enum`、`pattern`、`format` 约束 | 实际导入 API 是否调用同一 Schema，需成员 4 确认 |
| 悬空 ID 或属性与实体不一致 | 校验 Entity、Attribute、Source、Evidence 的交叉引用及 `attribute_id` 归属 | 脚本当前未自动读取 PoC 文件，建议增加 Dataset 文件参数 |
| 同义字段或重复属性来源 | 顶层禁止额外属性，属性只从 Entity 内嵌 `attributes` 导入，`comparison_key` 强制等于 `key` | 同一实体的重复 `key` 当前 Schema 无法强制，需后端或增强校验 |
| 不同指标口径被误比较 | `unit` 独立、`normalized_value` 仅在可靠换算时填写、`notes` 记录 TDP/TBP 等差异 | 比较工具如何展示“不可直接比较”，需成员 3/4 统一 |
| 缺失数据被推断或填 0 | 采集规则要求明确缺失，不根据同类产品推断 | 缺失属性如何在响应中表达，需成员 4 的结果 Schema 落实 |
| 未审核数据被检索 | 全批数据为 `pending_review`；正式流程要求人工发布 | “只返回 published”必须由成员 4 的 Repository/API 强制执行，不能只靠数据状态字段 |
| 来源变化或重复词条 | 记录 `source_version`、访问时间、原文定位和别名 | 重复候选检测算法和阈值【待确认】 |
| 敏感信息与非公开内容 | 只采集公开官方页面、论文和机构报告，不保存账号、密钥或个人隐私 | 若后续导入内部资料，需补充访问控制和脱敏规则 |
| 管理接口被未授权调用 | 管理接口写入操作限定给知识维护/审核人员 | `contracts/openapi.json` 当前未声明 `securitySchemes`，认证与授权方案【待确认】，需成员 1/4 明确 |

## 7. 关键设计选择与需求对应

### 7.1 设计取舍

1. **实体与属性分离存储，导入时嵌套传输。** 这样 Dataset 便于人工审阅和一次性导入，同时为后端按属性比较、加索引和独立修订保留空间。代价是后端必须展开 `attributes`，不能原样把 JSON 当最终存储。
2. **证据采用“来源 + 定位 + 原文摘录”。** 相比只保存 URL，可支持事实核验和 Agent 引用；代价是证据记录数量增加，且来源更新后需要保留旧版本。
3. **使用标准比较键而不是自由字段名。** 六个键让三个产品可执行同维度比较；代价是新增指标必须走公共 Schema 变更，不适合在个人分支直接加字段。
4. **保留原始口径，不追求所有数值都可直接相减。** 显存容量和带宽能标准化，互联、精度和功耗口径差异较大；因此允许 `normalized_value = null` 并用 `notes` 解释，避免生成看似精确但不可比的结论。
5. **首批不使用 MLPerf 性能数字。** MLPerf 结果受系统、模型、场景和软件栈共同影响，不能与单卡规格混在同一比较字段；该资源列入后续扩充，而不是中期首批知识。
6. **AI 辅助整理但由人工确认来源和数值。** AI 可用于抽取候选词条、发现字段缺失和生成校验提示，不能自动发布；所有关键事实必须回到官方原文。

### 7.2 需求—数据模块对应

| 需求 | 数据设计响应 | 当前证据 |
|---|---|---|
| 产业、产品、技术三类知识 | `Entity.entity_type` 三种枚举，首批 3/3/4 覆盖 | `midterm-poc-dataset.json` |
| 产品多维度比较 | 六项冻结比较属性，三个产品键集合一致 | `knowledge.schema.json`、样本 |
| 结论可追溯 | Source、Evidence、`locator`、`quote`、`captured_at` | 30 条证据 |
| 口径与缺失可解释 | `unit`、`normalized_value`、`notes` 及采集规则 | `midterm-data-collection.md` |
| 人工审核后再使用 | Entity 状态机和 `pending_review` 起始状态 | Schema、OpenAPI 契约 |
| 后续扩充到 60 条 | 统一 Dataset 格式和来源/采集规则 | 扩充方向表 |

与早期计划相比，数据模块的实际范围聚焦于可核验的官方数据和静态样例，没有实现“全网实时爬取”。这是有意的范围收敛：本系统先通过可追溯的人工整理数据证明研究、工具和证据链，再扩充数据规模。

## 8. 与其他模块的依赖关系

| 对象 | 依赖内容 | 责任人 |
|---|---|---|
| 公共 Schema 版本 | 六项比较键和 Dataset 变更需统一审核 | 张钊 |
| 数据库与导入 | 将 Entity/Attribute/Source/Evidence 分表持久化，执行预览、提交、状态迁移和事务 | 潘阔 |
| 专业工具 | 仅查询已发布知识，返回证据 ID、来源、缺失字段和口径警告 | 潘阔、林哈利 |
| 前端 | 按真实字段展示实体、属性、来源、证据和待审核/缺失状态 | 王健宇 |
| 测试与部署 | 验证 Schema、悬空引用、未发布隔离、重复导入和缺失属性 | 陈昊 |

需要跨模块确认的事项：

- 【待确认】成员 4 是否直接复用 `contracts/knowledge.schema.json` 做运行时校验，以及重复实体/重复属性的判定规则。
- 【待确认】成员 4 的数据库表是否完整保留 `aliases`、`notes`、`source_version` 和双向 Evidence 关联。
- 【待确认】成员 3/4 如何在比较结果中表达单位不可换算、口径不一致和数据缺失，不得用 0 代替。
- 【待确认】成员 6 是否将实际 `midterm-poc-dataset.json` 纳入自动契约测试。

## 9. 实现状态与验证依据

| 项目 | 状态 | 依据 |
|---|---|---|
| Knowledge Schema v1.0 | 已实现并验证 | `scripts/validate_contracts.py`：12 个 Schema、示例、工具输入输出和跨记录语义通过 |
| 首批 Dataset | 已实现并验证，全部待审核 | 实际文件通过 `knowledge.schema.json` 校验；10 实体、18 属性、8 来源、30 证据 |
| 数据采集规则 | 已实现 | `docs/data/midterm-data-collection.md` |
| 数据字典 | 已实现 | `docs/data/attribute-dictionary.md` |
| 实际导入落库 | 【计划实现】 | `backend/app/main.py` 为空；需成员 4 实现 |
| 审核发布与未发布隔离 | 【计划实现】 | OpenAPI 已有路径，无运行时实现和测试记录 |
| 数据文件提交 | 【待处理】 | 当前 `data/seed/`、`docs/data/` 和本报告尚未提交 Git |

### 9.1 已执行的验证

1. `python3 scripts/validate_contracts.py`：在临时安装 `jsonschema` 与 `referencing` 的环境中执行，结果为 `G02 CONTRACT VALIDATION: PASS`。
2. 对 `data/seed/poc/midterm-poc-dataset.json` 单独执行 Draft 2020-12 Schema 与 Format 校验：通过。
3. 检查 ID 唯一性、Entity/Attribute/Source/Evidence 引用、`comparison_key == key`、属性证据覆盖和全量 `pending_review`：通过。
4. 上述结果只能证明静态数据与契约一致，不能证明导入、数据库、审核、发布或查询已经可运行。

### 9.2 AI 使用说明

本模块使用 AI Coding Agent 辅助完成资料来源梳理、Schema 字段核对、样本结构组织和数据一致性检查。人工核验重点是：产品型号是否保持具体、原始指标是否来自官方页面、单位和口径是否被误合并、Evidence ID 是否可解析、状态是否仍为 `pending_review`。AI 生成内容不替代来源核验，也不能把计划中的后端导入流程描述成已实现。

## 10. 待确认事项

1. 数据样本尚在本地工作区，提交前需确认是否删除无关的 `.DS_Store`，并确认 `.gitignore` 是否已覆盖编辑器/系统文件。
2. 建议让 `scripts/validate_contracts.py` 接受实际 Dataset 路径或将 PoC 文件加入固定校验列表，避免只校验脚本内置样例。
3. Schema 目前不阻止同一 Entity 内重复 `key`，也不校验 Evidence 的 `attribute_id` 必须属于同一 Entity；这些语义需由后端导入服务补充，并由成员 6 建立负例测试。
4. 三个产品的 `interconnect` 和 `power_consumption_w` 口径不完全相同，查询与比较界面必须传递 `notes`，不能只返回数字。
5. 第二批扩充到 60 条时，需先确认比较字段是否仍维持六项，以及是否新增性能、价格、地区和统计年份等维度。

## 11. 代码与证据索引

| 依据 | 用途 |
|---|---|
| `contracts/knowledge.schema.json` | Entity、Attribute、Source、Evidence 的 JSON Schema、枚举、必填字段和附加属性约束 |
| `data/seed/poc/midterm-poc-dataset.json` | 10 条实体、18 个属性、8 个来源、30 条证据的实际样本 |
| `docs/data/midterm-data-collection.md` | 来源清单、采集规则、口径规则和 60 条扩充方向 |
| `docs/data/attribute-dictionary.md` | 六项比较属性字典和通用字段规则 |
| `contracts/openapi.json` | 导入预览、导入提交、人工发布接口契约 |
| `scripts/validate_contracts.py` | 公共契约、跨记录引用和 OpenAPI 表面校验 |
| `docs/architecture/G02_开发接口与任务交接规范_v1.3.md` | 需求背景、模块职责边界和数据结构唯一解释 |
