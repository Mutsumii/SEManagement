#!/usr/bin/env python3
"""Static consistency audit for G02 v1.3 parallel-development contract."""
from __future__ import annotations
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "G02_开发接口与任务交接规范_v1.3.md"
ERRORS: list[str] = []

def require(condition: bool, msg: str):
    if not condition:
        ERRORS.append(msg)

text = DOC.read_text(encoding="utf-8")

# 1. Top-level heading uniqueness / version structure.
h1 = re.findall(r"^# (.+)$", text, re.M)
require(h1.count("20. 给所有成员的最终执行要求") == 1, "DOCUMENT: duplicate/missing section 20")
require(sum(x.startswith("21. v1.3 公共接口与机器契约决议") for x in h1) == 1, "DOCUMENT: duplicate/missing section 21")
require(sum(x.startswith("22. 并行开发启动前的两轮一致性审计") for x in h1) == 1, "DOCUMENT: duplicate/missing section 22")
require(sum(x.startswith("23. 版本变更记录") for x in h1) == 1, "DOCUMENT: duplicate/missing section 23")
require(not re.search(r"^# 20\. v1\.", text, re.M), "DOCUMENT: obsolete duplicate section #20 v1.x remains")
require(not re.search(r"^## 20\.\d+", text, re.M), "DOCUMENT: obsolete ##20.x sections remain")

# 2. Forbidden alternate definitions / stale paths.
for forbidden in [
    "knowledge-dataset.schema.json",
    "tools/*.schema.json",
    "vite.config.js",
    "main.js",
    "client.js",
    "research.js",
    "knowledge.js",
    "admin.js",
    "async def search_knowledge",
    "async def get_entity",
    "async def get_evidence",
    "async def compare_entities",
    "ToolRegistry.call(self, name: str, arguments: dict) -> ToolResult",
]:
    require(forbidden not in text, f"DOCUMENT: forbidden/stale definition found: {forbidden}")

# 3. Required public files and result schemas must be named explicitly.
required_paths = [
    "contracts/knowledge.schema.json",
    "contracts/tool-result.schema.json",
    "contracts/agent-request.schema.json",
    "contracts/agent-response.schema.json",
    "contracts/tools/search-knowledge.schema.json",
    "contracts/tools/get-entity.schema.json",
    "contracts/tools/get-evidence.schema.json",
    "contracts/tools/compare-entities.schema.json",
    "contracts/tools/search-knowledge.result.schema.json",
    "contracts/tools/get-entity.result.schema.json",
    "contracts/tools/get-evidence.result.schema.json",
    "contracts/tools/compare-entities.result.schema.json",
    "contracts/examples/agent-request.json",
    "contracts/examples/agent-response.json",
    "contracts/examples/tool-success.json",
    "contracts/examples/tool-error.json",
    "contracts/openapi.json",
]
for p in required_paths:
    require(p in text, f"DOCUMENT: missing explicit public path: {p}")

# 4. P0 REST surface must be exactly the 9 required endpoints.
api_paths = [
    "/api/v1/health",
    "/api/v1/research/run",
    "/api/v1/knowledge/entities",
    "/api/v1/knowledge/entities/{entity_id}",
    "/api/v1/evidence/{evidence_id}",
    "/api/v1/admin/import/preview",
    "/api/v1/admin/import/commit",
    "/api/v1/admin/entities/{entity_id}/publish",
    "/api/v1/admin/entities/{entity_id}/revise",
]
for p in api_paths:
    # The API table and OpenAPI both mention the path; at least two occurrences are expected.
    require(text.count(p) >= 2, f"DOCUMENT: endpoint not consistently referenced: {p}")
# Every API row should be P0; find the table lines.
api_lines = [line for line in text.splitlines() if "/api/v1/" in line and line.startswith("| `")]
for line in api_lines:
    require("| P0 |" in line, f"DOCUMENT: API row is not P0: {line}")

# 5. Frozen execution limits.
limits = [
    "最多 **8 次**专业工具调用",
    "最多 **2 轮**补充查询",
    "单次专业工具调用超时：**10 秒**",
    "单次 LLM 请求超时：**60 秒**",
    "单个研究任务总超时：**180 秒**",
    "LLM 最大自动重试次数：**1 次**",
]
for item in limits:
    require(text.count(item) >= 1, f"DOCUMENT: missing frozen limit: {item}")

# 6. Frontend TypeScript consistency.
for item in ["Vue 3 + Vite + TypeScript", "tsconfig.json", "vite.config.ts", "main.ts", "client.ts", "vue-tsc --noEmit"]:
    require(item in text, f"DOCUMENT: missing TypeScript baseline item: {item}")

# 7. Sync tool baseline.
require("一期工具层统一采用**同步函数**" in text, "DOCUMENT: sync tool decision missing")
require("def search_knowledge(args: SearchKnowledgeInput) -> ToolResult" in text, "DOCUMENT: search_knowledge sync signature missing")
require("def get_entity(args: GetEntityInput) -> ToolResult" in text, "DOCUMENT: get_entity sync signature missing")
require("def get_evidence(args: GetEvidenceInput) -> ToolResult" in text, "DOCUMENT: get_evidence sync signature missing")
require("def compare_entities(args: CompareEntitiesInput) -> ToolResult" in text, "DOCUMENT: compare_entities sync signature missing")

# 8. CSV/JSON single import path.
require("CSV 必须先由成员 2/4 的转换器转换成同一 Dataset JSON" in text, "DOCUMENT: CSV->JSON rule missing")
require("禁止为 CSV 另建第二套数据库写入逻辑" in text, "DOCUMENT: single import path rule missing")

# 9. Day1 vs Day2 boundary.
require("运行时 Pydantic/FastAPI/TypeScript 一致性属于 Day 2" in text, "DOCUMENT: Day1/Day2 runtime consistency boundary missing")
require("Pydantic、FastAPI OpenAPI 和 TypeScript 类型已与 `contracts/` 完成一致性检查" in text, "DOCUMENT: Day2 runtime consistency target missing")

# 10. Public contract version.
require("- 文档版本：v1.3" in text, "DOCUMENT: version header is not v1.3")
require("v1.3 公共接口与机器契约决议" in text, "DOCUMENT: v1.3 contract decision missing")

if ERRORS:
    print("G02 DOCUMENT AUDIT: FAIL")
    for e in ERRORS:
        print(" -", e)
    sys.exit(1)

print("G02 DOCUMENT AUDIT: PASS")
print("Checked section numbering, stale definitions, public contract paths, P0 REST surface, execution limits, TypeScript baseline, sync tool baseline, CSV->JSON import rule, and Day1/Day2 integration boundary.")
