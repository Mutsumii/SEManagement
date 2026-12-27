"""Offline S1/S2 evidence and tool-reachability review for the 17 knowledge tasks.

This probe reuses the TASK-014 isolated builders and calls only the real
published-knowledge tools.  It never reads the formal database, uses a remote
model, publishes knowledge or changes task fixtures.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for _path in (ROOT, BACKEND):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from tests.support.task014_validate import (
    DYNAMO_SNAPSHOT,
    _collector_jobs,
    _dynamo_metadata,
    _load_manifest,
    _publish_seed,
    _run_s1,
    _run_s2_jobs,
)


ENTITY_CASES: dict[str, dict[str, Any]] = {
    "A-01": {
        "entities": {
            "product-nvidia-h100-sxm": [
                "memory_capacity_gb",
                "memory_bandwidth_tb_s",
                "interconnect",
                "power_consumption_w",
            ]
        }
    },
    "A-02": {
        "entities": {"technology-nvlink": ["interconnect"]},
        "scope": "第六代 NVLink 的含义与使用范围；不迁移页首速率",
    },
    "A-03": {"entities": {"industry-ai-compute": []}},
    "A-04": {
        "entities": {
            "product-nvidia-h200-sxm": [
                "memory_capacity_gb",
                "memory_bandwidth_tb_s",
            ]
        }
    },
    "A-05": {
        "entities": {"technology-cuda": ["software_ecosystem"]},
        "scope": "仅 CUDA 自身的软件环境与语言支持",
    },
    "B-01": {
        "compare": {
            "entity_ids": [
                "product-nvidia-h100-sxm",
                "product-nvidia-h200-sxm",
            ],
            "dimensions": [
                "memory_capacity_gb",
                "memory_bandwidth_tb_s",
                "power_consumption_w",
            ],
        }
    },
    "B-02": {
        "compare": {
            "entity_ids": [
                "product-nvidia-h100-sxm",
                "product-nvidia-h200-sxm",
                "product-nvidia-b200",
            ],
            "dimensions": ["memory_capacity_gb", "interconnect"],
        },
        "scope": "B200 的 up to 180 GB 仅作上下文，不写成精确显存",
    },
    "B-03": {
        "compare": {
            "entity_ids": ["technology-cuda", "technology-cudnn"],
            "dimensions": ["compute_precision", "software_ecosystem"],
        }
    },
    "B-04": {
        "absent_entities": ["product-demo-a", "product-demo-b"],
        "scope": (
            "示例缺失值夹具不进入 S1/S2；公开工具不得把缺失写成 0"
        ),
    },
    "B-05": {
        "compare": {
            "entity_ids": [
                "product-nvidia-h100-sxm",
                "product-nvidia-a100-80gb-pcie",
                "product-nvidia-a100-80gb-sxm",
                "product-nvidia-l40s",
            ],
            "dimensions": ["memory_bandwidth_tb_s"],
        },
        "scope": "新增 GB/s 源值只在显式换算为 TB/s 后比较",
    },
    "C-01": {
        "profile": ["memory_capacity_gb", "interconnect"],
        "profile_name": "memory+interconnect",
    },
    "C-02": {
        "profile": ["memory_bandwidth_tb_s", "power_consumption_w"],
        "profile_name": "bandwidth+power",
    },
    "C-03": {
        "profile": ["memory_capacity_gb", "software_ecosystem"],
        "profile_name": "memory+software_ecosystem",
    },
    "C-06": {
        "profile": [
            "memory_capacity_gb",
            "memory_bandwidth_tb_s",
            "power_consumption_w",
            "interconnect",
        ],
        "profile_name": "four hardware dimensions",
    },
    "D-01": {
        "entities": {
            "product-nvidia-h100-sxm": ["power_consumption_w"],
            "product-nvidia-h200-sxm": ["power_consumption_w"],
            "product-amd-instinct-mi300x": [
                "memory_capacity_gb",
                "interconnect",
                "power_consumption_w",
            ],
        },
        "scope": "保留大模型推理部署前提",
    },
    "D-02": {
        "entities": {
            "product-nvidia-h100-sxm": ["power_consumption_w"],
            "product-nvidia-h200-sxm": ["power_consumption_w"],
            "product-amd-instinct-mi300x": [
                "memory_capacity_gb",
                "interconnect",
                "power_consumption_w",
            ],
        },
        "scope": "focus 变化不修改既存知识或部署条件",
    },
    "D-03": {
        "conflict_entities": [
            "product-nvidia-h100-sxm",
            "product-nvidia-h200-sxm",
            "product-amd-instinct-mi300x",
        ],
        "scope": "S1/S2 无同实体同属性多来源冲突",
    },
}


def _call(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    from app.agent.registry import build_default_registry

    result = build_default_registry(
        use_mock=False,
        max_calls=8,
    ).call(tool_name, arguments)
    return {
        "ok": result.ok,
        "data": result.data,
        "evidence_ids": list(result.evidence_ids),
        "missing_fields": list(result.missing_fields),
        "error": result.error.model_dump(mode="json") if result.error else None,
    }


def _resolve_evidence(evidence_ids: set[str]) -> list[str]:
    resolved: set[str] = set()
    ordered = sorted(evidence_ids)
    for offset in range(0, len(ordered), 20):
        result = _call(
            "get_evidence",
            {"evidence_ids": ordered[offset : offset + 20]},
        )
        if not result["ok"]:
            continue
        resolved.update(
            str(item["evidence_id"])
            for item in result["data"]["items"]
            if item.get("evidence_id")
        )
    return sorted(resolved)


def _entity_case(entities: dict[str, list[str]]) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    reachable_evidence: set[str] = set()
    for entity_id, required_keys in entities.items():
        result = _call("get_entity", {"entity_id": entity_id})
        if not result["ok"]:
            rows[entity_id] = {
                "reachable": False,
                "error": (result["error"] or {}).get("code"),
            }
            continue
        entity = result["data"]
        attributes = {
            str(item["key"]): list(item.get("evidence_ids") or [])
            for item in entity.get("attributes") or []
        }
        if required_keys:
            attribute_status = {
                key: key in attributes for key in required_keys
            }
            selected_evidence = {
                evidence_id
                for key in required_keys
                for evidence_id in attributes.get(key, [])
            }
            search_summary = None
        else:
            attribute_status = {}
            query = str(entity.get("name") or entity_id)
            search = _call(
                "search_knowledge",
                {
                    "query": query,
                    "entity_types": [entity.get("entity_type") or "product"],
                    "limit": 10,
                },
            )
            matched = (
                next(
                    (
                        item
                        for item in (search.get("data") or {}).get("items") or []
                        if item.get("entity_id") == entity_id
                    ),
                    None,
                )
                if search.get("ok")
                else None
            )
            search_summary = {
                "query": query,
                "ok": bool(search.get("ok")),
                "matched": matched is not None,
                "evidence_ids": (
                    list(matched.get("evidence_ids") or [])
                    if isinstance(matched, dict)
                    else []
                ),
            }
            selected_evidence = set(result["evidence_ids"]) | set(
                search_summary["evidence_ids"]
            )
        reachable_evidence.update(selected_evidence)
        rows[entity_id] = {
            "reachable": True,
            "version": entity.get("version"),
            "attribute_status": attribute_status,
            "evidence_by_required_key": {
                key: attributes.get(key, []) for key in required_keys
            },
            "entity_evidence_ids": (
                list(result["evidence_ids"]) if not required_keys else []
            ),
            "search_reachability": search_summary,
        }
    return {
        "kind": "entity",
        "entities": rows,
        "reachable_evidence_ids": _resolve_evidence(reachable_evidence),
    }


def _compare_case(
    entity_ids: list[str],
    dimensions: list[str],
) -> dict[str, Any]:
    result = _call(
        "compare_entities",
        {"entity_ids": entity_ids, "dimensions": dimensions},
    )
    if not result["ok"]:
        return {
            "kind": "compare",
            "ok": False,
            "error": (result["error"] or {}).get("code"),
            "reachable_evidence_ids": [],
        }
    rows = []
    evidence: set[str] = set()
    for row in result["data"].get("rows") or []:
        cells = []
        for cell in row.get("values") or []:
            ids = list(cell.get("evidence_ids") or [])
            evidence.update(ids)
            cells.append(
                {
                    "entity_id": cell.get("entity_id"),
                    "status": cell.get("status"),
                    "value": cell.get("value"),
                    "display_value": cell.get("display_value"),
                    "evidence_ids": ids,
                }
            )
        rows.append(
            {
                "dimension": row.get("dimension"),
                "cells": cells,
            }
        )
    return {
        "kind": "compare",
        "ok": True,
        "rows": rows,
        "reachable_evidence_ids": _resolve_evidence(evidence),
    }


def _absent_case(entity_ids: list[str]) -> dict[str, Any]:
    return {
        "kind": "absent",
        "entities": {
            entity_id: _call("get_entity", {"entity_id": entity_id})
            for entity_id in entity_ids
        },
        "reachable_evidence_ids": [],
    }


def _profile_case(required_keys: list[str]) -> dict[str, Any]:
    discovered: dict[str, dict[str, Any]] = {}
    search_status: list[dict[str, Any]] = []
    for query in ("GPU", "NVIDIA", "AMD", "AI accelerator"):
        search = _call(
            "search_knowledge",
            {"query": query, "entity_types": ["product"], "limit": 50},
        )
        search_status.append(
            {
                "query": query,
                "ok": bool(search.get("ok")),
                "count": len((search.get("data") or {}).get("items") or []),
            }
        )
        if not search["ok"]:
            continue
        for item in search["data"].get("items") or []:
            discovered[str(item["entity_id"])] = item
    if not discovered:
        return {
            "kind": "profile",
            "ok": False,
            "search_status": search_status,
            "error": "NO_SEARCH_RESULTS",
        }
    complete: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []
    reachable_evidence: set[str] = set()
    for entity_id in sorted(discovered):
        detail = _call("get_entity", {"entity_id": entity_id})
        if not detail["ok"]:
            continue
        attributes = {
            str(attribute["key"]): list(
                attribute.get("evidence_ids") or []
            )
            for attribute in detail["data"].get("attributes") or []
        }
        present = [key for key in required_keys if key in attributes]
        missing = [key for key in required_keys if key not in attributes]
        row = {
            "entity_id": entity_id,
            "present": present,
            "missing": missing,
        }
        if not missing:
            complete.append(row)
            reachable_evidence.update(
                evidence_id
                for key in required_keys
                for evidence_id in attributes.get(key, [])
            )
        elif present:
            partial.append(row)
            reachable_evidence.update(
                evidence_id
                for key in present
                for evidence_id in attributes.get(key, [])
            )
    return {
        "kind": "profile",
        "ok": True,
        "search_status": search_status,
        "discovered_entity_count": len(discovered),
        "complete_count": len(complete),
        "partial_count": len(partial),
        "complete": complete,
        "partial": partial,
        "reachable_evidence_ids": _resolve_evidence(reachable_evidence),
    }


def _conflict_case(entity_ids: list[str]) -> dict[str, Any]:
    conflicts: list[dict[str, Any]] = []
    evidence: set[str] = set()
    for entity_id in entity_ids:
        result = _call("get_entity", {"entity_id": entity_id})
        if not result["ok"]:
            continue
        by_key: dict[str, list[dict[str, Any]]] = {}
        for attribute in result["data"].get("attributes") or []:
            by_key.setdefault(str(attribute["key"]), []).append(attribute)
        for key, attributes in by_key.items():
            signatures = {
                (str(item.get("value")), str(item.get("unit") or ""))
                for item in attributes
            }
            if len(signatures) > 1:
                ids = {
                    evidence_id
                    for item in attributes
                    for evidence_id in item.get("evidence_ids") or []
                }
                evidence.update(ids)
                conflicts.append(
                    {
                        "entity_id": entity_id,
                        "key": key,
                        "values": sorted(signatures),
                        "evidence_ids": sorted(ids),
                    }
                )
    return {
        "kind": "conflict",
        "conflicts": conflicts,
        "reachable_evidence_ids": _resolve_evidence(evidence),
    }


def _profile(db_path: Path) -> dict[str, Any]:
    os.environ["G02_DB_PATH"] = str(db_path)
    from app.db.database import connect

    with connect() as connection:
        entity_count = connection.execute(
            "SELECT COUNT(*) FROM entities"
        ).fetchone()[0]
        product_count = connection.execute(
            "SELECT COUNT(*) FROM entities WHERE entity_type='product'"
        ).fetchone()[0]
        technology_count = connection.execute(
            "SELECT COUNT(*) FROM entities WHERE entity_type='technology'"
        ).fetchone()[0]

    cases: dict[str, Any] = {}
    for case_id, spec in ENTITY_CASES.items():
        if "compare" in spec:
            result = _compare_case(
                spec["compare"]["entity_ids"],
                spec["compare"]["dimensions"],
            )
        elif "entities" in spec:
            result = _entity_case(spec["entities"])
        elif "absent_entities" in spec:
            result = _absent_case(spec["absent_entities"])
        elif "profile" in spec:
            result = _profile_case(spec["profile"])
        elif "conflict_entities" in spec:
            result = _conflict_case(spec["conflict_entities"])
        else:
            raise RuntimeError(f"Unhandled case spec: {case_id}")
        if spec.get("scope"):
            result["scope"] = spec["scope"]
        if spec.get("profile_name"):
            result["profile_name"] = spec["profile_name"]
        cases[case_id] = result
    return {
        "published_entities": entity_count,
        "product_count": product_count,
        "technology_count": technology_count,
        "knowledge_cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output_path = Path(args.output).resolve()

    manifest = _load_manifest()
    dynamo_raw = DYNAMO_SNAPSHOT.read_bytes()
    dynamo_meta = _dynamo_metadata(dynamo_raw)
    with tempfile.TemporaryDirectory(
        prefix=".task015-reachability-",
        dir=ROOT,
    ) as temp:
        temp_root = Path(temp)
        s1_db = temp_root / "s1.db"
        s2_db = temp_root / "s2.db"
        _publish_seed(s1_db)
        _run_s1(s1_db, DYNAMO_SNAPSHOT, dynamo_meta)
        s1_profile = _profile(s1_db)
        shutil.copy2(s1_db, s2_db)
        _run_s2_jobs(s2_db, manifest, _collector_jobs())
        s2_profile = _profile(s2_db)

    payload = {
        "boundaries": {
            "knowledge_cases": 17,
            "formal_database_read": False,
            "network": False,
            "remote_model": False,
            "tool_mode": "real published-knowledge registry over isolated SQLite",
        },
        "s1": s1_profile,
        "s2": s2_profile,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(output_path),
                "cases": len(ENTITY_CASES),
                "s1_entities": s1_profile["published_entities"],
                "s2_entities": s2_profile["published_entities"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
