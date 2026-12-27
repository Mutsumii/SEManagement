#!/usr/bin/env python3
"""G02 v1.3 machine-contract validator.

This validator is intentionally strict. It validates the exact public contract
files, examples, tool input/output payloads, cross-record references and the
OpenAPI path/ref surface.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
C = ROOT / "contracts"
ERRORS: list[str] = []

EXPECTED_FILES = {
    "knowledge.schema.json",
    "tool-result.schema.json",
    "agent-request.schema.json",
    "agent-response.schema.json",
    "openapi.json",
    "tools/search-knowledge.schema.json",
    "tools/get-entity.schema.json",
    "tools/get-evidence.schema.json",
    "tools/compare-entities.schema.json",
    "tools/recommend-entities.schema.json",
    "tools/search-knowledge.result.schema.json",
    "tools/get-entity.result.schema.json",
    "tools/get-evidence.result.schema.json",
    "tools/compare-entities.result.schema.json",
    "tools/recommend-entities.result.schema.json",
    "examples/agent-request.json",
    "examples/agent-response.json",
    "examples/tool-success.json",
    "examples/tool-error.json",
}

def load(rel: str, root: Path = C):
    p = root / rel
    if not p.exists():
        ERRORS.append(f"MISSING: {p.relative_to(ROOT)}")
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        ERRORS.append(f"INVALID JSON: {p.relative_to(ROOT)}: {exc}")
        return None

def validate_instance(instance, schema, label):
    if schema is None or instance is None:
        return
    try:
        if schema is schemas.get("tool-result.schema.json"):
            Draft202012Validator(schema, registry=CONTRACT_REGISTRY, format_checker=FormatChecker()).validate(instance)
        else:
            Draft202012Validator(schema, format_checker=FormatChecker()).validate(instance)
    except Exception as exc:
        ERRORS.append(f"SCHEMA FAIL: {label}: {getattr(exc, 'message', exc)}")

def check_schema(rel: str):
    schema = load(rel)
    if schema is None:
        return None
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:
        ERRORS.append(f"INVALID SCHEMA: {rel}: {exc}")
        return None
    return schema

actual_files = {
    str(p.relative_to(C)).replace("\\", "/")
    for p in C.rglob("*") if p.is_file()
}
extra = actual_files - EXPECTED_FILES
missing = EXPECTED_FILES - actual_files
for x in sorted(extra):
    ERRORS.append(f"UNEXPECTED CONTRACT FILE: contracts/{x}")
for x in sorted(missing):
    ERRORS.append(f"MISSING CONTRACT FILE: contracts/{x}")

schema_files = [
    "knowledge.schema.json",
    "tool-result.schema.json",
    "agent-request.schema.json",
    "agent-response.schema.json",
    "tools/search-knowledge.schema.json",
    "tools/get-entity.schema.json",
    "tools/get-evidence.schema.json",
    "tools/compare-entities.schema.json",
    "tools/recommend-entities.schema.json",
    "tools/search-knowledge.result.schema.json",
    "tools/get-entity.result.schema.json",
    "tools/get-evidence.result.schema.json",
    "tools/compare-entities.result.schema.json",
    "tools/recommend-entities.result.schema.json",
]
schemas = {p: check_schema(p) for p in schema_files}
CONTRACT_REGISTRY = Registry()
for rel, sc in schemas.items():
    if sc is not None and sc.get("$id"):
        CONTRACT_REGISTRY = CONTRACT_REGISTRY.with_resource(sc["$id"], Resource.from_contents(sc))

# Required public examples.
fixtures = [
    ("examples/agent-request.json", "agent-request.schema.json"),
    ("examples/agent-response.json", "agent-response.schema.json"),
    ("examples/tool-success.json", "tool-result.schema.json"),
    ("examples/tool-error.json", "tool-result.schema.json"),
]
for fixture, schema_rel in fixtures:
    validate_instance(load(fixture), schemas.get(schema_rel), fixture)

# Four tool input fixtures and four tool result fixtures.
tool_inputs = {
    "tools/search-knowledge.schema.json": {"query": "demo", "entity_types": ["product"], "limit": 10},
    "tools/get-entity.schema.json": {"entity_id": "product-demo-a"},
    "tools/get-evidence.schema.json": {"evidence_ids": ["evidence-demo-001"]},
    "tools/compare-entities.schema.json": {
        "entity_ids": ["product-demo-a", "product-demo-b"],
        "dimensions": ["memory_capacity_gb"],
    },
    "tools/recommend-entities.schema.json": {
        "query": "为70B大模型推理选择显存至少80GB的方案",
        "target_entity_type": "product",
        "hard_constraints": [{
            "attribute_key": "memory_capacity_gb",
            "operator": "gte",
            "value": 80,
            "unit": "GB",
        }],
        "soft_preferences": [{
            "attribute_key": "power_consumption_w",
            "direction": "minimize",
            "importance": 5,
            "unit": "W",
        }],
        "candidate_limit": 10,
    },
}
for rel, fixture in tool_inputs.items():
    validate_instance(fixture, schemas.get(rel), f"valid input {rel}")

tool_result_fixtures = {
    "tools/search-knowledge.result.schema.json": {
        "items": [{
            "entity_id": "product-demo-a",
            "entity_type": "product",
            "name": "示例产品 A",
            "aliases": ["Demo A"],
            "category": "GPU",
            "description": "Synthetic fixture",
            "matched_by": "name",
            "score": 1.0,
            "version": 1,
            "evidence_ids": ["evidence-demo-001"],
        }]
    },
    "tools/get-entity.result.schema.json": {
        "entity_id": "product-demo-a",
        "entity_type": "product",
        "name": "示例产品 A",
        "normalized_name": "示例产品 a",
        "aliases": ["Demo A"],
        "category": "GPU",
        "description": "Synthetic fixture",
        "status": "published",
        "version": 1,
        "attributes": [{
            "attribute_id": "attribute-demo-001",
            "entity_id": "product-demo-a",
            "key": "memory_capacity_gb",
            "display_name": "显存容量",
            "value": 80,
            "normalized_value": 80,
            "unit": "GB",
            "comparison_key": "memory_capacity_gb",
            "value_type": "number",
            "evidence_ids": ["evidence-demo-001"],
            "notes": None,
        }],
    },
    "tools/get-evidence.result.schema.json": {
        "items": [{
            "evidence_id": "evidence-demo-001",
            "source_id": "source-demo-001",
            "entity_id": "product-demo-a",
            "attribute_id": "attribute-demo-001",
            "locator": "fixture#memory",
            "quote": "Synthetic evidence.",
            "captured_at": "2026-11-18T00:00:00Z",
            "source_version": "fixture-v1",
            "source": {
                "source_id": "source-demo-001",
                "title": "Synthetic Contract Fixture",
                "publisher": "G02 Test",
                "url": "https://example.invalid/fixture",
                "source_type": "other",
                "published_at": None,
                "accessed_at": "2026-11-18T00:00:00Z",
                "source_version": "fixture-v1",
            },
        }]
    },
    "tools/compare-entities.result.schema.json": {
        "entities": [
            {"entity_id": "product-demo-a", "name": "示例产品 A"},
            {"entity_id": "product-demo-b", "name": "示例产品 B"},
        ],
        "rows": [{
            "dimension": "memory_capacity_gb",
            "display_name": "显存容量",
            "unit": "GB",
            "values": [
                {"entity_id": "product-demo-a", "value": 80, "display_value": "80 GB", "status": "available", "evidence_ids": ["evidence-demo-001"]},
                {"entity_id": "product-demo-b", "value": None, "display_value": "未找到可靠数据", "status": "missing", "evidence_ids": []},
            ],
        }],
    },
    "tools/recommend-entities.result.schema.json": {
        "status": "ranked",
        "target_entity_type": "product",
        "normalized_requirements": {
            "goal": "为70B模型推理选择显存至少80GB的方案",
            "hard_constraints": [{
                "attribute_key": "memory_capacity_gb",
                "operator": "gte",
                "value": 80,
                "unit": "GB",
            }],
            "soft_preferences": [{
                "attribute_key": "power_consumption_w",
                "direction": "minimize",
                "importance": 5,
                "unit": "W",
            }],
            "unknowns": [],
        },
        "ranking_method": "rule_based",
        "candidate_count": 1,
        "candidates": [{
            "rank": 1,
            "entity_id": "product-demo-a",
            "name": "示例产品 A",
            "eligibility": "eligible",
            "matched_constraints": ["memory_capacity_gb gte 80 GB"],
            "violated_constraints": [],
            "unknown_constraints": [],
            "preference_summary": [{
                "attribute_key": "power_consumption_w",
                "direction": "minimize",
                "value": 700,
                "status": "available",
            }],
            "score": None,
            "evidence_ids": ["evidence-demo-001"],
            "reason": "满足已验证硬约束，按低功耗排序。",
        }],
        "excluded_candidates": [],
        "missing_information": [],
        "interaction": {"state": "ready", "questions": []},
        "explanation": "已完成结构化需求筛选和透明排序。",
        "evidence_ids": ["evidence-demo-001"],
    },
}
for rel, fixture in tool_result_fixtures.items():
    validate_instance(fixture, schemas.get(rel), f"valid result data {rel}")

# Validate the shared ToolResult wrapper for every tool using the corresponding data.
for tool_name, rel in [
    ("search_knowledge", "tools/search-knowledge.result.schema.json"),
    ("get_entity", "tools/get-entity.result.schema.json"),
    ("get_evidence", "tools/get-evidence.result.schema.json"),
    ("compare_entities", "tools/compare-entities.result.schema.json"),
    ("recommend_entities", "tools/recommend-entities.result.schema.json"),
]:
    wrapper = {
        "ok": True,
        "tool_name": tool_name,
        "data": tool_result_fixtures[rel],
        "evidence_ids": ["evidence-demo-001"],
        "missing_fields": [],
        "warnings": [],
        "error": None,
    }
    validate_instance(wrapper, schemas["tool-result.schema.json"], f"ToolResult/{tool_name}")

# Negative cases must be rejected.
negative_cases = {
    "knowledge.schema.json": {"dataset_version": "2.0", "entities": [], "sources": [], "evidence": []},
    "tool-result.schema.json": {
        "ok": False, "tool_name": "get_entity", "data": {"entity_id": "wrong"},
        "evidence_ids": [], "missing_fields": [], "warnings": [],
        "error": {"code": "X", "message": "x", "retryable": False},
    },
    "agent-request.schema.json": {"query": "", "constraints": {"unknown": 1}},
    "agent-response.schema.json": {
        "task_id": "task-x", "status": "failed", "query": "q", "summary": "",
        "plan": [], "steps": [], "sections": [], "comparison": {"columns": [], "rows": []},
        "citations": [], "missing_information": [], "warnings": [], "error": None,
    },
    "tools/search-knowledge.schema.json": {"query": ""},
    "tools/get-entity.schema.json": {},
    "tools/get-evidence.schema.json": {"evidence_ids": []},
    "tools/compare-entities.schema.json": {"entity_ids": ["only-one"], "dimensions": ["memory_capacity_gb"]},
    "tools/recommend-entities.schema.json": {"query": "", "candidate_limit": 0},
}
for rel, invalid in negative_cases.items():
    schema = schemas.get(rel)
    if schema is not None and Draft202012Validator(schema, format_checker=FormatChecker()).is_valid(invalid):
        ERRORS.append(f"NEGATIVE TEST FAIL: {rel} accepted an intentionally invalid instance")

# Dataset semantic checks.
dataset = {
    "dataset_version": "1.0",
    "entities": [{
        "entity_id": "product-demo-a",
        "entity_type": "product",
        "name": "示例产品 A",
        "normalized_name": "示例产品 a",
        "aliases": [],
        "category": "GPU",
        "description": "合成样例",
        "attributes": [{
            "attribute_id": "attribute-demo-001",
            "entity_id": "product-demo-a",
            "key": "memory_capacity_gb",
            "display_name": "显存容量",
            "value": 80,
            "normalized_value": 80,
            "unit": "GB",
            "comparison_key": "memory_capacity_gb",
            "value_type": "number",
            "evidence_ids": ["evidence-demo-001"],
            "notes": None,
        }],
        "status": "pending_review",
        "version": 1,
        "created_at": "2026-11-18T00:00:00Z",
        "updated_at": "2026-11-18T00:00:00Z",
    }],
    "sources": [{
        "source_id": "source-demo-001",
        "title": "Synthetic Contract Fixture",
        "publisher": "G02 Test",
        "url": "https://example.invalid/fixture",
        "source_type": "other",
        "published_at": None,
        "accessed_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
        "notes": None,
    }],
    "evidence": [{
        "evidence_id": "evidence-demo-001",
        "source_id": "source-demo-001",
        "entity_id": "product-demo-a",
        "attribute_id": "attribute-demo-001",
        "locator": "fixture#memory",
        "quote": "Synthetic evidence text for schema validation only.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
        "notes": None,
    }],
}
validate_instance(dataset, schemas["knowledge.schema.json"], "Dataset fixture")

entity_ids = [e["entity_id"] for e in dataset["entities"]]
source_ids = [s["source_id"] for s in dataset["sources"]]
evidence_ids = [e["evidence_id"] for e in dataset["evidence"]]
attribute_ids = [a["attribute_id"] for e in dataset["entities"] for a in e["attributes"]]
all_ids = entity_ids + source_ids + evidence_ids + attribute_ids
if len(all_ids) != len(set(all_ids)):
    ERRORS.append("SEMANTIC FAIL: all Entity/Attribute/Source/Evidence IDs must be unique")
if len(entity_ids) != len(set(entity_ids)):
    ERRORS.append("SEMANTIC FAIL: duplicate entity_id")
if len(source_ids) != len(set(source_ids)):
    ERRORS.append("SEMANTIC FAIL: duplicate source_id")
if len(evidence_ids) != len(set(evidence_ids)):
    ERRORS.append("SEMANTIC FAIL: duplicate evidence_id")
if len(attribute_ids) != len(set(attribute_ids)):
    ERRORS.append("SEMANTIC FAIL: duplicate attribute_id")

entities = {e["entity_id"]: e for e in dataset["entities"]}
attrs = {}
for ent in dataset["entities"]:
    for attr in ent["attributes"]:
        if attr["entity_id"] != ent["entity_id"]:
            ERRORS.append(f"SEMANTIC FAIL: attribute {attr['attribute_id']} entity_id differs from parent")
        if attr["comparison_key"] != attr["key"]:
            ERRORS.append(f"SEMANTIC FAIL: attribute {attr['attribute_id']} comparison_key != key")
        if attr["attribute_id"] in attrs:
            ERRORS.append(f"SEMANTIC FAIL: duplicate attribute_id {attr['attribute_id']}")
        attrs[attr["attribute_id"]] = attr
sources = {s["source_id"] for s in dataset["sources"]}
evidence_map = {e["evidence_id"]: e for e in dataset["evidence"]}
for ev in dataset["evidence"]:
    if ev["source_id"] not in sources:
        ERRORS.append(f"SEMANTIC FAIL: evidence {ev['evidence_id']} references missing source")
    if ev["entity_id"] not in entities:
        ERRORS.append(f"SEMANTIC FAIL: evidence {ev['evidence_id']} references missing entity")
    if ev["attribute_id"] is not None and ev["attribute_id"] not in attrs:
        ERRORS.append(f"SEMANTIC FAIL: evidence {ev['evidence_id']} references missing attribute")
for attr in attrs.values():
    for eid in attr["evidence_ids"]:
        if eid not in evidence_map:
            ERRORS.append(f"SEMANTIC FAIL: attribute {attr['attribute_id']} references missing evidence {eid}")

# AgentResponse cross references.
resp = load("examples/agent-response.json")
if resp:
    citation_ids = [c["evidence_id"] for c in resp["citations"]]
    citation_set = set(citation_ids)
    if len(citation_ids) != len(citation_set):
        ERRORS.append("SEMANTIC FAIL: duplicate evidence_id in AgentResponse.citations")
    for section in resp["sections"]:
        for eid in section["citation_ids"]:
            if eid not in citation_set:
                ERRORS.append(f"SEMANTIC FAIL: section citation {eid} missing from citations[]")
    column_ids = {c["entity_id"] for c in resp["comparison"]["columns"]}
    for row in resp["comparison"]["rows"]:
        for value in row["values"]:
            if value["entity_id"] not in column_ids:
                ERRORS.append(f"SEMANTIC FAIL: comparison value entity {value['entity_id']} missing from columns")
            for eid in value["evidence_ids"]:
                if eid not in citation_set:
                    ERRORS.append(f"SEMANTIC FAIL: comparison evidence {eid} missing from citations[]")

# OpenAPI exact path surface and local refs.
openapi = load("openapi.json")
REQUIRED_PATHS = {
    "/api/v1/health",
    "/api/v1/research/run",
    "/api/v1/research/session/reset",
    "/api/v1/knowledge/entities",
    "/api/v1/knowledge/entities/{entity_id}",
    "/api/v1/evidence/{evidence_id}",
    "/api/v1/admin/import/preview",
    "/api/v1/admin/import/commit",
    "/api/v1/admin/entities/{entity_id}/publish",
    "/api/v1/admin/entities/{entity_id}/revise",
    "/api/v1/recommendations/run",
    "/api/v1/research/feedback",
    "/api/v1/research/session-preferences/{session_id}",
    "/api/v1/admin/data-sources",
    "/api/v1/admin/data-sources/{watch_id}/sync",
    "/api/v1/admin/ingestion-runs",
    "/api/v1/admin/ingestion-runs/{run_id}",
    "/api/v1/admin/knowledge-candidates",
    "/api/v1/admin/knowledge-candidates/{candidate_id}",
    "/api/v1/admin/knowledge-candidates/{candidate_id}/accept",
    "/api/v1/admin/knowledge-candidates/{candidate_id}/reject",
    "/api/v1/knowledge/entities/{entity_id}/relations",
    "/api/v1/admin/relations",
    "/api/v1/admin/relations/{relation_id}/publish",
    "/api/v1/knowledge/chunks",
}
if openapi:
    if openapi.get("openapi") != "3.1.0":
        ERRORS.append("OPENAPI FAIL: version must be 3.1.0")
    actual_paths = set(openapi.get("paths", {}))
    if actual_paths != REQUIRED_PATHS:
        ERRORS.append(f"OPENAPI PATH SET FAIL: expected={sorted(REQUIRED_PATHS)}, actual={sorted(actual_paths)}")
    def walk(obj, where="$"):
        if isinstance(obj, dict):
            ref = obj.get("$ref")
            if isinstance(ref, str) and not ref.startswith("#/"):
                file_part, _, fragment = ref.partition("#")
                target = (C / file_part).resolve()
                if not target.exists():
                    ERRORS.append(f"OPENAPI REF FAIL: {where}: missing {file_part}")
                elif fragment:
                    try:
                        data = json.loads(target.read_text(encoding="utf-8"))
                        pointer = fragment.lstrip("/").split("/")
                        for token in pointer:
                            token = token.replace("~1", "/").replace("~0", "~")
                            data = data[int(token)] if isinstance(data, list) else data[token]
                    except Exception as exc:
                        ERRORS.append(f"OPENAPI REF FAIL: {where}: invalid {ref}: {exc}")
            for k, v in obj.items():
                walk(v, f"{where}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{where}[{i}]")
    walk(openapi)

if ERRORS:
    print("G02 CONTRACT VALIDATION: FAIL")
    for e in ERRORS:
        print(" -", e)
    sys.exit(1)

print("G02 CONTRACT VALIDATION: PASS")
print("Validated 14 JSON Schemas, 4 public examples, 5 tool input fixtures, 5 tool result fixtures, ToolResult variants, Dataset cross-record references, AgentResponse citation references, and the exact OpenAPI path/ref surface.")
