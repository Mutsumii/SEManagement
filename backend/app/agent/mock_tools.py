"""Synthetic contract-compliant Mock Tool Handlers for parallel development & tests.

Per Section 21.10 rules 1, 6, and 7 of G02_开发接口与任务交接规范_v1.3.md:
- Built strictly against `contracts/tools/*.schema.json` and `contracts/tools/*.result.schema.json`.
- Isolated inside this dedicated mock module; NEVER enabled silently in production.
- Synthetic fixture data only — NEVER counted toward Member 2's 60 real knowledge entries.
"""
from __future__ import annotations

import copy
from typing import Any, Callable

from .config import STANDARD_COMPARISON_DIMENSIONS
from .schemas import (
    CompareEntitiesInput,
    ErrorDetail,
    GetEntityInput,
    GetEvidenceInput,
    SearchKnowledgeInput,
    ToolResult,
)

# Synthetic fixtures strictly for contract & Agent orchestration tests.
# Includes:
# - Published products/technologies/industry entries
# - An unpublished draft entry (must NEVER be returned by research tools)
# - A missing attribute case (product-demo-b missing memory_capacity_gb)
# - A unit/methodology mismatch case (power_consumption_w口径差异)
# - A multi-version source conflict case (interconnect on product-demo-c)
SYNTHETIC_SOURCES: dict[str, dict[str, Any]] = {
    "source-demo-001": {
        "source_id": "source-demo-001",
        "title": "Synthetic Compute Product Specification Sheet (v1)",
        "publisher": "G02 Synthetic Fixture",
        "url": "https://example.invalid/fixtures/compute-spec-v1",
        "source_type": "official_doc",
        "published_at": "2026-10-01T00:00:00Z",
        "accessed_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "source-demo-002": {
        "source_id": "source-demo-002",
        "title": "Synthetic Software Stack & Deployment Guide",
        "publisher": "G02 Synthetic Fixture",
        "url": "https://example.invalid/fixtures/software-stack-v1",
        "source_type": "official_doc",
        "published_at": "2026-10-15T00:00:00Z",
        "accessed_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "source-demo-003": {
        "source_id": "source-demo-003",
        "title": "Synthetic Vendor Technical Brief (v2 Revision)",
        "publisher": "G02 Synthetic Fixture Vendor B",
        "url": "https://example.invalid/fixtures/vendor-brief-v2",
        "source_type": "vendor_page",
        "published_at": "2026-11-01T00:00:00Z",
        "accessed_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v2",
    },
}

SYNTHETIC_EVIDENCE: dict[str, dict[str, Any]] = {
    "evidence-demo-001": {
        "evidence_id": "evidence-demo-001",
        "source_id": "source-demo-001",
        "entity_id": "product-demo-a",
        "attribute_id": "attr-demo-a-mem",
        "locator": "fixture#product-a-memory",
        "quote": "Synthetic fixture: Demo GPU A provides 80 GB HBM memory.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-002": {
        "evidence_id": "evidence-demo-002",
        "source_id": "source-demo-001",
        "entity_id": "product-demo-a",
        "attribute_id": "attr-demo-a-interconnect",
        "locator": "fixture#product-a-interconnect",
        "quote": "Synthetic fixture: Demo GPU A uses high-speed NVLink-class fabric.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-003": {
        "evidence_id": "evidence-demo-003",
        "source_id": "source-demo-001",
        "entity_id": "product-demo-a",
        "attribute_id": "attr-demo-a-bw",
        "locator": "fixture#product-a-bandwidth",
        "quote": "Synthetic fixture: Demo GPU A memory bandwidth is 3.35 TB/s.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-004": {
        "evidence_id": "evidence-demo-004",
        "source_id": "source-demo-001",
        "entity_id": "product-demo-a",
        "attribute_id": "attr-demo-a-power",
        "locator": "fixture#product-a-power",
        "quote": "Synthetic fixture: Demo GPU A peak TDP is 700 W (SXM module).",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-005": {
        "evidence_id": "evidence-demo-005",
        "source_id": "source-demo-002",
        "entity_id": "product-demo-a",
        "attribute_id": "attr-demo-a-eco",
        "locator": "fixture#product-a-software",
        "quote": "Synthetic fixture: Demo GPU A supports CUDA, PyTorch, and Transformers.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-006": {
        "evidence_id": "evidence-demo-006",
        "source_id": "source-demo-001",
        "entity_id": "product-demo-b",
        "attribute_id": "attr-demo-b-interconnect",
        "locator": "fixture#product-b-interconnect",
        "quote": "Synthetic fixture: Demo GPU B supports PCIe Gen5 and multi-card interconnect.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-007": {
        "evidence_id": "evidence-demo-007",
        "source_id": "source-demo-003",
        "entity_id": "product-demo-b",
        "attribute_id": "attr-demo-b-power",
        "locator": "fixture#product-b-power",
        "quote": "Synthetic fixture: Demo GPU B typical board power is 0.45 kW (typical workload).",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v2",
    },
    "evidence-demo-008": {
        "evidence_id": "evidence-demo-008",
        "source_id": "source-demo-001",
        "entity_id": "product-demo-c",
        "attribute_id": "attr-demo-c-mem-v1",
        "locator": "fixture#product-c-memory-v1",
        "quote": "Synthetic fixture (v1): Demo GPU C listed with 141 GB HBM3e.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-009": {
        "evidence_id": "evidence-demo-009",
        "source_id": "source-demo-003",
        "entity_id": "product-demo-c",
        "attribute_id": "attr-demo-c-mem-v2",
        "locator": "fixture#product-c-memory-v2",
        "quote": "Synthetic fixture (v2): Demo GPU C alternate SKU listed with 192 GB HBM3e.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v2",
    },
    "evidence-demo-010": {
        "evidence_id": "evidence-demo-010",
        "source_id": "source-demo-002",
        "entity_id": "tech-demo-tensorrt",
        "attribute_id": "attr-tech-precision",
        "locator": "fixture#tech-precision",
        "quote": "Synthetic fixture: Demo Inference Engine supports FP16, BF16, and FP8 quantization.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
    "evidence-demo-011": {
        "evidence_id": "evidence-demo-011",
        "source_id": "source-demo-002",
        "entity_id": "industry-demo-ai-compute",
        "attribute_id": None,
        "locator": "fixture#industry-overview",
        "quote": "Synthetic fixture: LLM inference workloads are typically constrained by memory capacity and memory bandwidth.",
        "captured_at": "2026-11-18T00:00:00Z",
        "source_version": "fixture-v1",
    },
}

SYNTHETIC_ENTITIES: dict[str, dict[str, Any]] = {
    "product-demo-a": {
        "entity_id": "product-demo-a",
        "entity_type": "product",
        "name": "示例产品 A (Demo GPU A)",
        "normalized_name": "demo gpu a",
        "aliases": ["Demo A", "H100-Demo", "示例产品 A"],
        "category": "GPU",
        "description": "用于接口联调与测试的合成数据中心 GPU 样例 A。",
        "status": "published",
        "version": 1,
        "attributes": [
            {
                "attribute_id": "attr-demo-a-mem",
                "entity_id": "product-demo-a",
                "key": "memory_capacity_gb",
                "display_name": "显存容量",
                "value": 80,
                "normalized_value": 80,
                "unit": "GB",
                "comparison_key": "memory_capacity_gb",
                "value_type": "number",
                "evidence_ids": ["evidence-demo-001"],
                "notes": "合成测试样例",
            },
            {
                "attribute_id": "attr-demo-a-bw",
                "entity_id": "product-demo-a",
                "key": "memory_bandwidth_tb_s",
                "display_name": "显存带宽",
                "value": 3.35,
                "normalized_value": 3.35,
                "unit": "TB/s",
                "comparison_key": "memory_bandwidth_tb_s",
                "value_type": "number",
                "evidence_ids": ["evidence-demo-003"],
                "notes": "合成测试样例",
            },
            {
                "attribute_id": "attr-demo-a-interconnect",
                "entity_id": "product-demo-a",
                "key": "interconnect",
                "display_name": "互联技术",
                "value": "NVLink-class 900 GB/s (synthetic)",
                "normalized_value": None,
                "unit": None,
                "comparison_key": "interconnect",
                "value_type": "string",
                "evidence_ids": ["evidence-demo-002"],
                "notes": "合成测试样例",
            },
            {
                "attribute_id": "attr-demo-a-power",
                "entity_id": "product-demo-a",
                "key": "power_consumption_w",
                "display_name": "功耗",
                "value": 700,
                "normalized_value": 700,
                "unit": "W",
                "comparison_key": "power_consumption_w",
                "value_type": "number",
                "evidence_ids": ["evidence-demo-004"],
                "notes": "SXM 峰值 TDP 口径",
            },
            {
                "attribute_id": "attr-demo-a-eco",
                "entity_id": "product-demo-a",
                "key": "software_ecosystem",
                "display_name": "软件生态",
                "value": "CUDA / PyTorch / Hugging Face Transformers",
                "normalized_value": None,
                "unit": None,
                "comparison_key": "software_ecosystem",
                "value_type": "string",
                "evidence_ids": ["evidence-demo-005"],
                "notes": None,
            },
        ],
    },
    "product-demo-b": {
        "entity_id": "product-demo-b",
        "entity_type": "product",
        "name": "示例产品 B (Demo GPU B)",
        "normalized_name": "demo gpu b",
        "aliases": ["Demo B", "示例产品 B"],
        "category": "GPU",
        "description": "用于接口联调与缺失/口径差异测试的合成 GPU 样例 B。",
        "status": "published",
        "version": 1,
        "attributes": [
            # Intentionally missing memory_capacity_gb and memory_bandwidth_tb_s
            {
                "attribute_id": "attr-demo-b-interconnect",
                "entity_id": "product-demo-b",
                "key": "interconnect",
                "display_name": "互联技术",
                "value": "PCIe Gen5 (synthetic)",
                "normalized_value": None,
                "unit": None,
                "comparison_key": "interconnect",
                "value_type": "string",
                "evidence_ids": ["evidence-demo-006"],
                "notes": None,
            },
            {
                "attribute_id": "attr-demo-b-power",
                "entity_id": "product-demo-b",
                "key": "power_consumption_w",
                "display_name": "功耗",
                "value": 0.45,
                "normalized_value": None,
                "unit": "kW",
                "comparison_key": "power_consumption_w",
                "value_type": "number",
                "evidence_ids": ["evidence-demo-007"],
                "notes": "典型负载板卡功耗口径，与峰值 TDP 不可直接数值比较",
            },
        ],
    },
    "product-demo-c": {
        "entity_id": "product-demo-c",
        "entity_type": "product",
        "name": "示例产品 C (Demo GPU C)",
        "normalized_name": "demo gpu c",
        "aliases": ["Demo C", "H200-Demo", "示例产品 C"],
        "category": "GPU",
        "description": "用于来源冲突测试的合成 GPU 样例 C。",
        "status": "published",
        "version": 2,
        "attributes": [
            {
                "attribute_id": "attr-demo-c-mem-v1",
                "entity_id": "product-demo-c",
                "key": "memory_capacity_gb",
                "display_name": "显存容量",
                "value": 141,
                "normalized_value": 141,
                "unit": "GB",
                "comparison_key": "memory_capacity_gb",
                "value_type": "number",
                "evidence_ids": ["evidence-demo-008"],
                "notes": "来源 fixture-v1 口径",
            },
            {
                "attribute_id": "attr-demo-c-mem-v2",
                "entity_id": "product-demo-c",
                "key": "memory_capacity_gb",
                "display_name": "显存容量",
                "value": 192,
                "normalized_value": 192,
                "unit": "GB",
                "comparison_key": "memory_capacity_gb",
                "value_type": "number",
                "evidence_ids": ["evidence-demo-009"],
                "notes": "来源 fixture-v2 另一 SKU 口径，与 v1 存在差异",
            },
        ],
    },
    "tech-demo-tensorrt": {
        "entity_id": "tech-demo-tensorrt",
        "entity_type": "technology",
        "name": "示例推理优化框架 (Demo Inference Engine)",
        "normalized_name": "demo inference engine",
        "aliases": ["Demo TensorRT", "推理引擎样例"],
        "category": "Inference Framework",
        "description": "面向大模型低延迟推理的合成技术词条样例。",
        "status": "published",
        "version": 1,
        "attributes": [
            {
                "attribute_id": "attr-tech-precision",
                "entity_id": "tech-demo-tensorrt",
                "key": "compute_precision",
                "display_name": "计算精度支持",
                "value": "FP16 / BF16 / FP8",
                "normalized_value": None,
                "unit": None,
                "comparison_key": "compute_precision",
                "value_type": "string",
                "evidence_ids": ["evidence-demo-010"],
                "notes": None,
            }
        ],
    },
    "industry-demo-ai-compute": {
        "entity_id": "industry-demo-ai-compute",
        "entity_type": "industry",
        "name": "AI 算力与大模型推理部署",
        "normalized_name": "ai compute llm inference",
        "aliases": ["大模型推理", "AI算力"],
        "category": "AI Infrastructure",
        "description": "面向大模型推理部署的合成产业词条样例。",
        "status": "published",
        "version": 1,
        "attributes": [],
    },
    # Unpublished draft entity — MUST NEVER be exposed by research tools
    "product-demo-draft": {
        "entity_id": "product-demo-draft",
        "entity_type": "product",
        "name": "未发布草稿产品 (Draft GPU)",
        "normalized_name": "draft gpu",
        "aliases": ["Draft GPU"],
        "category": "GPU",
        "description": "未审核草稿，不得进入 Agent 正式查询。",
        "status": "draft",
        "version": 1,
        "attributes": [],
    },
}


class MockKnowledgeBackend:
    """In-memory synthetic implementation of the 4 frozen professional tools."""

    def __init__(
        self,
        entities: dict[str, dict[str, Any]] | None = None,
        sources: dict[str, dict[str, Any]] | None = None,
        evidence: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.entities = copy.deepcopy(entities if entities is not None else SYNTHETIC_ENTITIES)
        self.sources = copy.deepcopy(sources if sources is not None else SYNTHETIC_SOURCES)
        self.evidence = copy.deepcopy(evidence if evidence is not None else SYNTHETIC_EVIDENCE)

    def _entity_evidence_ids(self, entity: dict[str, Any]) -> list[str]:
        eids: list[str] = []
        for attr in entity.get("attributes", []):
            for eid in attr.get("evidence_ids", []):
                if eid not in eids:
                    eids.append(eid)
        for eid, ev in self.evidence.items():
            if ev.get("entity_id") == entity["entity_id"] and eid not in eids:
                eids.append(eid)
        return eids

    def search_knowledge(self, args: SearchKnowledgeInput) -> ToolResult:
        q = args.query.strip().lower()
        tokens = [t for t in q.replace("、", " ").replace(",", " ").split() if t]
        allowed_types = set(args.entity_types) if args.entity_types else None

        items: list[dict[str, Any]] = []
        collected_eids: list[str] = []

        for entity in self.entities.values():
            # Enforce published-only isolation
            if entity.get("status") != "published":
                continue
            if allowed_types and entity["entity_type"] not in allowed_types:
                continue

            name_l = entity["name"].lower()
            norm_l = entity["normalized_name"].lower()
            aliases_l = [a.lower() for a in entity.get("aliases", [])]
            desc_l = (entity.get("description") or "").lower()
            cat_l = (entity.get("category") or "").lower()

            matched_by: str | None = None
            score: float | None = None
            if q in name_l or q in norm_l:
                matched_by = "name"
                score = 1.0
            elif any(q in a or a in q for a in aliases_l):
                matched_by = "alias"
                score = 0.9
            elif any(
                tok in name_l
                or tok in norm_l
                or any(tok in a for a in aliases_l)
                or tok in desc_l
                or tok in cat_l
                for tok in tokens
            ):
                matched_by = "keyword"
                score = 0.7

            if matched_by is None:
                continue

            eids = self._entity_evidence_ids(entity)
            for eid in eids:
                if eid not in collected_eids:
                    collected_eids.append(eid)

            items.append(
                {
                    "entity_id": entity["entity_id"],
                    "entity_type": entity["entity_type"],
                    "name": entity["name"],
                    "aliases": list(entity.get("aliases", [])),
                    "category": entity.get("category"),
                    "description": entity.get("description"),
                    "matched_by": matched_by,
                    "score": score,
                    "version": entity["version"],
                    "evidence_ids": eids,
                }
            )

        items.sort(key=lambda item: (-(item["score"] or 0.0), item["entity_id"]))
        items = items[: args.limit]

        missing_fields = [] if items else [f"query:{args.query}"]
        return ToolResult(
            ok=True,
            tool_name="search_knowledge",
            data={"items": items},
            evidence_ids=collected_eids,
            missing_fields=missing_fields,
            warnings=["[MOCK] 当前返回来自合成测试数据，仅用于接口开发与自测。"],
            error=None,
        )

    def get_entity(self, args: GetEntityInput) -> ToolResult:
        entity = self.entities.get(args.entity_id)
        if entity is None or entity.get("status") != "published":
            return ToolResult(
                ok=False,
                tool_name="get_entity",
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="ENTITY_NOT_FOUND",
                    message=f"Published entity '{args.entity_id}' was not found.",
                    retryable=False,
                ),
            )

        eids = self._entity_evidence_ids(entity)
        return ToolResult(
            ok=True,
            tool_name="get_entity",
            data=copy.deepcopy(entity),
            evidence_ids=eids,
            missing_fields=[],
            warnings=["[MOCK] 当前返回来自合成测试数据，仅用于接口开发与自测。"],
            error=None,
        )

    def get_evidence(self, args: GetEvidenceInput) -> ToolResult:
        items: list[dict[str, Any]] = []
        found_ids: list[str] = []
        missing: list[str] = []
        warnings: list[str] = ["[MOCK] 当前返回来自合成测试数据，仅用于接口开发与自测。"]

        versions_by_entity: dict[str, set[str]] = {}

        for eid in args.evidence_ids:
            ev = self.evidence.get(eid)
            if ev is None:
                missing.append(eid)
                continue
            source = self.sources.get(ev["source_id"])
            if source is None:
                missing.append(eid)
                continue
            record = copy.deepcopy(ev)
            record["source"] = copy.deepcopy(source)
            items.append(record)
            found_ids.append(eid)
            if ev.get("source_version"):
                versions_by_entity.setdefault(ev["entity_id"], set()).add(
                    ev["source_version"]
                )

        for entity_id, versions in versions_by_entity.items():
            if len(versions) > 1:
                warnings.append(
                    f"实体 {entity_id} 的证据来自多个来源版本 ({', '.join(sorted(versions))})，请核对版本与口径差异。"
                )

        return ToolResult(
            ok=True,
            tool_name="get_evidence",
            data={"items": items},
            evidence_ids=found_ids,
            missing_fields=missing,
            warnings=warnings,
            error=None,
        )

    def compare_entities(self, args: CompareEntitiesInput) -> ToolResult:
        resolved_entities: list[dict[str, Any]] = []
        for entity_id in args.entity_ids:
            ent = self.entities.get(entity_id)
            if ent is None or ent.get("status") != "published":
                return ToolResult(
                    ok=False,
                    tool_name="compare_entities",
                    data=None,
                    evidence_ids=[],
                    missing_fields=[],
                    warnings=[],
                    error=ErrorDetail(
                        code="ENTITY_NOT_FOUND",
                        message=f"Published entity '{entity_id}' was not found.",
                        retryable=False,
                    ),
                )
            resolved_entities.append(ent)

        rows: list[dict[str, Any]] = []
        all_eids: list[str] = []
        missing_fields: list[str] = []
        warnings: list[str] = ["[MOCK] 当前返回来自合成测试数据，仅用于接口开发与自测。"]

        for dim in args.dimensions:
            std = STANDARD_COMPARISON_DIMENSIONS.get(dim, {})
            display_name = str(std.get("display_name") or dim)
            row_unit = std.get("unit")

            # Inspect units across entities for comparability checks
            observed_units: set[str] = set()
            attrs_by_entity: dict[str, list[dict[str, Any]]] = {}
            for ent in resolved_entities:
                matching = [
                    a for a in ent.get("attributes", []) if a["comparison_key"] == dim
                ]
                attrs_by_entity[ent["entity_id"]] = matching
                for a in matching:
                    if a.get("unit"):
                        observed_units.add(a["unit"])

            unit_mismatch = len(observed_units) > 1
            if unit_mismatch:
                warnings.append(
                    f"维度 '{dim}' 存在不一致单位 ({', '.join(sorted(observed_units))})，不可直接数值比较。"
                )

            values: list[dict[str, Any]] = []
            for ent in resolved_entities:
                eid = ent["entity_id"]
                matching = attrs_by_entity[eid]
                if not matching:
                    missing_fields.append(f"{eid}:{dim}")
                    values.append(
                        {
                            "entity_id": eid,
                            "value": None,
                            "display_value": "未找到可靠数据",
                            "status": "missing",
                            "evidence_ids": [],
                        }
                    )
                    continue

                if len(matching) > 1:
                    # Conflicting attributes for same entity & dimension
                    combined_eids: list[str] = []
                    parts: list[str] = []
                    for m in matching:
                        for ev_id in m.get("evidence_ids", []):
                            if ev_id not in combined_eids:
                                combined_eids.append(ev_id)
                            if ev_id not in all_eids:
                                all_eids.append(ev_id)
                        u = f" {m['unit']}" if m.get("unit") else ""
                        parts.append(f"{m['value']}{u}")
                    warnings.append(
                        f"实体 '{eid}' 在维度 '{dim}' 存在多来源冲突值 ({' vs '.join(parts)})，未进行静默合并。"
                    )
                    values.append(
                        {
                            "entity_id": eid,
                            "value": None,
                            "display_value": f"来源冲突: {' / '.join(parts)}",
                            "status": "not_comparable",
                            "evidence_ids": combined_eids,
                        }
                    )
                    continue

                attr = matching[0]
                if row_unit is None and attr.get("unit") and not unit_mismatch:
                    row_unit = attr.get("unit")
                if attr.get("display_name"):
                    display_name = attr["display_name"]

                attr_eids = list(attr.get("evidence_ids", []))
                for ev_id in attr_eids:
                    if ev_id not in all_eids:
                        all_eids.append(ev_id)

                u_suffix = f" {attr['unit']}" if attr.get("unit") else ""
                cell_status = "not_comparable" if unit_mismatch else "available"
                if attr.get("normalized_value") is None and attr.get("value_type") == "number":
                    cell_status = "not_comparable"
                    warnings.append(
                        f"实体 '{eid}' 的 '{dim}' 缺少标准化值，请核对口径备注（{attr.get('notes') or '无'}）。"
                    )

                values.append(
                    {
                        "entity_id": eid,
                        "value": attr["value"],
                        "display_value": f"{attr['value']}{u_suffix}",
                        "status": cell_status,
                        "evidence_ids": attr_eids,
                    }
                )

            rows.append(
                {
                    "dimension": dim,
                    "display_name": display_name,
                    "unit": None if unit_mismatch else row_unit,
                    "values": values,
                }
            )

        return ToolResult(
            ok=True,
            tool_name="compare_entities",
            data={
                "entities": [
                    {"entity_id": ent["entity_id"], "name": ent["name"]}
                    for ent in resolved_entities
                ],
                "rows": rows,
            },
            evidence_ids=all_eids,
            missing_fields=missing_fields,
            warnings=warnings,
            error=None,
        )


def create_mock_tool_handlers(
    backend: MockKnowledgeBackend | None = None,
) -> dict[str, Callable[[Any], ToolResult]]:
    """Return the 4 contract-compliant synthetic mock tool handlers."""
    store = backend or MockKnowledgeBackend()
    return {
        "search_knowledge": store.search_knowledge,
        "get_entity": store.get_entity,
        "get_evidence": store.get_evidence,
        "compare_entities": store.compare_entities,
    }
