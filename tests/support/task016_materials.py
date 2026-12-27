"""Build an isolated review-ready increment manifest for TASK-016."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for _path in (ROOT, BACKEND):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.services.calculation import (
    CalculationEngine,
    CalculationError,
    ObservationBinding,
)
from app.services.ontology import get_ontology_registry
from tests.support.task014_validate import (
    DYNAMO_SNAPSHOT,
    _collector_jobs,
    _dynamo_metadata,
    _load_manifest,
    _public_profile,
    _publish_seed,
    _run_s1,
    _run_s2_jobs,
)


TARGETS = {
    "product-nvidia-b200": "B200 仅新增第五代 NVLink；容量上限保留为上下文",
    "product-nvidia-a100-80gb-pcie": "新增精确 PCIe 变体及显存/带宽/TDP/互联",
    "product-nvidia-a100-80gb-sxm": "新增精确 SXM 变体并保留 400W/500W 脚注",
    "product-nvidia-l40s": "更新既有无属性实体；Max Power 350W 不映射为 TDP",
    "technology-cuda": "更新既有实体，新增 CUDA 自身 software_ecosystem",
    "technology-nvlink": "更新既有实体，新增第六代限定 interconnect",
}


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _formal_state(path: Path) -> dict[str, Any]:
    connection = sqlite3.connect(
        f"file:{path.as_posix()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    entities: dict[str, Any] = {}
    for entity_id in TARGETS:
        row = connection.execute(
            "SELECT status,version,payload FROM entities WHERE entity_id=?",
            (entity_id,),
        ).fetchone()
        if row is None:
            entities[entity_id] = None
            continue
        payload = json.loads(row["payload"])
        entities[entity_id] = {
            "status": row["status"],
            "version": row["version"],
            "attribute_keys": [
                item["key"] for item in payload.get("attributes") or []
            ],
        }
    counts = {
        "entities": connection.execute(
            "SELECT COUNT(*) FROM entities"
        ).fetchone()[0],
        "published": connection.execute(
            "SELECT COUNT(*) FROM entities WHERE status='published'"
        ).fetchone()[0],
    }
    connection.close()
    return {
        "path": "SEManagement/data/g02.db",
        "sha256": _sha(path),
        "counts": counts,
        "targets": entities,
    }


def _evidence_row(
    evidence_id: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "source_id": evidence.get("source_id"),
        "source_title": (evidence.get("source") or {}).get("title"),
        "locator": evidence.get("locator"),
        "quote": evidence.get("quote"),
        "source_version": evidence.get("source_version"),
    }


def _material_changes(
    formal: dict[str, Any],
    s2_profile: dict[str, Any],
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    evidence_index = s2_profile["evidence"]
    records_by_entity: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        records_by_entity.setdefault(record["entity_id"], []).append(record)
    for entity_id, note in TARGETS.items():
        entity = s2_profile["entities"][entity_id]["data"]
        old = formal["targets"][entity_id]
        old_keys = set(old["attribute_keys"]) if old else set()
        attribute_changes = []
        for attribute in entity.get("attributes") or []:
            if attribute["key"] in old_keys:
                change_type = "replace_existing_attribute"
            else:
                change_type = "add_attribute"
            attribute_changes.append(
                {
                    "change_type": change_type,
                    "attribute_id": attribute["attribute_id"],
                    "key": attribute["key"],
                    "display_name": attribute["display_name"],
                    "value": attribute["value"],
                    "unit": attribute.get("unit"),
                    "scope": attribute.get("scope"),
                    "notes": attribute.get("notes"),
                    "evidence": [
                        _evidence_row(evidence_id, evidence_index[evidence_id])
                        for evidence_id in attribute.get("evidence_ids") or []
                    ],
                }
            )
        changes[entity_id] = {
            "entity_name": entity["name"],
            "entity_type": entity["entity_type"],
            "formal_state": old,
            "s2_version": entity["version"],
            "operation": "update_existing" if old else "create_new",
            "review_note": note,
            "attribute_changes": attribute_changes,
            "review_provenance": [
                {
                    "job_id": record["job_id"],
                    "candidate_id": record["candidate_id"],
                    "reviewed_by": "task014-local-reviewer",
                    "accept_status": record["accept_status"],
                    "publish_status": record["publish_status"],
                    "context_accept_reads": record["context_accept_reads"],
                }
                for record in records_by_entity.get(entity_id, [])
            ],
        }
    return changes


def _qwen_status() -> dict[str, Any]:
    dataset = json.loads(
        (
            ROOT / "tests" / "fixtures" / "task004" / "qwen_governance_dataset.json"
        ).read_text(encoding="utf-8")
    )
    mapping = json.loads(
        (
            ROOT / "tests" / "fixtures" / "task004" / "qwen_statement_mapping.json"
        ).read_text(encoding="utf-8")
    )
    failure = json.loads(
        (
            ROOT
            / "tests"
            / "fixtures"
            / "task004"
            / "qwen_entity_expansion_failure.json"
        ).read_text(encoding="utf-8")
    )
    return {
        "formal_state": "absent",
        "candidate_state": "held_not_ready_for_single_formal_increment",
        "reason": (
            "现有实体级修订契约不能无损追加 qcard.context；"
            "隔离演练将两条陈述拆成两个实体，不能冒充同一模型的正式陈述模型。"
        ),
        "entities": [
            {
                "entity_id": entity["entity_id"],
                "name": entity["name"],
                "attribute_keys": [
                    item["key"] for item in entity.get("attributes") or []
                ],
            }
            for entity in dataset["entities"]
        ],
        "evidence_ids": [
            item["evidence_id"] for item in dataset["evidence"]
        ],
        "review_adaptation": mapping.get("adaptation"),
        "contract_failure": failure.get("observed_error"),
    }


def _real_source_calculation(profile: dict[str, Any]) -> dict[str, Any]:
    ontology = get_ontology_registry()
    engine = CalculationEngine(ontology)
    bindings: dict[str, ObservationBinding] = {}
    for entity_id, alias in (
        ("product-nvidia-a100-80gb-pcie", "pcie"),
        ("product-nvidia-a100-80gb-sxm", "sxm"),
    ):
        entity = profile["entities"][entity_id]["data"]
        attribute = next(
            item
            for item in entity["attributes"]
            if item["key"] == "memory_bandwidth_tb_s"
        )
        metric_id = ontology.metric_for_attribute(attribute)
        evaluation = ontology.evaluate_attributes(
            metric_id,
            [attribute],
            entity=entity,
        )
        ref = f"obs:{alias}:memory_bandwidth_tb_s"
        bindings[ref] = ObservationBinding(
            ref=ref,
            entity_id=entity_id,
            entity_name=entity["name"],
            attribute_id=attribute["attribute_id"],
            attribute_key=attribute["key"],
            metric_id=metric_id,
            value=str(evaluation.original_value),
            unit=evaluation.unit,
            scope=evaluation.scope,
            definition=evaluation.definition,
            evidence_ids=tuple(attribute["evidence_ids"]),
            version=entity["version"],
            context=ontology.attribute_context(attribute),
        )
    difference = engine.calculate(
        {
            "operation": "difference",
            "operands": {
                "left": "obs:sxm:memory_bandwidth_tb_s",
                "right": "obs:pcie:memory_bandwidth_tb_s",
            },
        },
        bindings,
    )
    try:
        engine.calculate(
            {
                "operation": "goodput_v1",
                "operands": {
                    "joint_successes": "obs:missing:joint",
                    "duration_seconds": "obs:missing:duration",
                },
            },
            bindings,
        )
        goodput: dict[str, Any] = {"unexpected_success": True}
    except CalculationError as exc:
        goodput = {
            "refused": True,
            "error_code": exc.code,
            "message": str(exc),
        }
    return {
        "source_derived_difference": {
            "operation": difference["operation"],
            "display_value": difference["display_value"],
            "dependencies": difference["dependencies"],
            "scope": bindings[
                "obs:sxm:memory_bandwidth_tb_s"
            ].scope,
            "evidence_ids": list(
                bindings["obs:sxm:memory_bandwidth_tb_s"].evidence_ids
            )
            + list(
                bindings["obs:pcie:memory_bandwidth_tb_s"].evidence_ids
            ),
        },
        "missing_goodput_observation": goodput,
        "synthetic_goodput_reference": (
            "backend/tests/test_task011_integration.py; labeled synthetic"
        ),
    }


def build_payload() -> dict[str, Any]:
    manifest = _load_manifest()
    dynamo_raw = DYNAMO_SNAPSHOT.read_bytes()
    dynamo_meta = _dynamo_metadata(dynamo_raw)
    formal = _formal_state(ROOT / "data" / "g02.db")
    with tempfile.TemporaryDirectory(
        prefix=".task016-materials-",
        dir=ROOT,
    ) as temp:
        temp_root = Path(temp)
        s1_db = temp_root / "s1.db"
        s2_db = temp_root / "s2.db"
        _publish_seed(s1_db)
        _run_s1(s1_db, DYNAMO_SNAPSHOT, dynamo_meta)
        shutil.copy2(s1_db, s2_db)
        records = _run_s2_jobs(s2_db, manifest, _collector_jobs())
        profile = _public_profile(s2_db)
        calculation = _real_source_calculation(profile)
    return {
        "boundary": {
            "formal_database_read_only": True,
            "formal_database_written": False,
            "s2_isolated_temporary": True,
            "s2_entities": profile["published_entities"],
            "auto_publish": False,
            "reviewer": "task014-local-reviewer (scripted, isolated)",
            "raw_sources_not_in_package": True,
        },
        "formal_snapshot": formal,
        "increment_candidates": _material_changes(
            formal,
            profile,
            records,
        ),
        "qwen_material": _qwen_status(),
        "real_source_calculation": calculation,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = build_payload()
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(output),
                "targets": len(payload["increment_candidates"]),
                "s2_entities": payload["boundary"]["s2_entities"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
