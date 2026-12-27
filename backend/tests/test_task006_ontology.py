"""TASK-006 ontology mapping, shared comparability and on-demand guidance."""
from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_TESTS_ROOT = Path(__file__).resolve().parent
for _path in (_BACKEND_ROOT, _TESTS_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from agent.conftest import ScriptedModelClient
from app.agent import AgentConfig, AgentService, build_default_registry
from app.db.database import connect, initialize
from app.db.repositories import knowledge as repo
from app.services import ingestion
from app.services.ontology import (
    OntologyError,
    OntologyRegistry,
    get_ontology_registry,
    preserve_unknown_term,
)
from app.services.recommendation import RecommendationService
from app.tools.compare_entities import compare_entities
from app.agent.schemas import CompareEntitiesInput


TIMESTAMP = "2026-12-27T00:00:00Z"


def _attribute(
    entity_id: str,
    suffix: str,
    value: Any,
    unit: str | None,
    *,
    key: str = "memory_capacity_gb",
    notes: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    attribute_id = f"attr-{suffix}-{key}"
    evidence_id = f"ev-{suffix}-{key}"
    attribute = {
        "attribute_id": attribute_id,
        "entity_id": entity_id,
        "key": key,
        "display_name": key,
        "value": value,
        "normalized_value": value if isinstance(value, (int, float)) else None,
        "unit": unit,
        "comparison_key": key,
        "value_type": "number" if isinstance(value, (int, float)) else "string",
        "evidence_ids": [evidence_id],
        "notes": notes,
    }
    evidence = {
        "evidence_id": evidence_id,
        "source_id": "source-ontology",
        "entity_id": entity_id,
        "attribute_id": attribute_id,
        "locator": f"fixture#{suffix}/{key}",
        "quote": f"{key}={value} {unit or ''}".strip(),
        "captured_at": TIMESTAMP,
        "source_version": "ontology-v1",
        "notes": None,
    }
    return attribute, evidence


def _dataset(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "dataset_version": "1.0",
        "entities": [],
        "sources": [
            {
                "source_id": "source-ontology",
                "title": "Ontology fixture",
                "publisher": "test",
                "url": "https://example.invalid/ontology",
                "source_type": "other",
                "published_at": None,
                "accessed_at": TIMESTAMP,
                "source_version": "ontology-v1",
                "notes": None,
            }
        ],
        "evidence": [],
    }
    for row in rows:
        suffix = row["suffix"]
        entity_id = f"product-ontology-{suffix}"
        attributes: list[dict[str, Any]] = []
        for value, unit, key, notes in row.get("attributes", []):
            attribute, evidence = _attribute(
                entity_id,
                suffix,
                value,
                unit,
                key=key,
                notes=notes,
            )
            attributes.append(attribute)
            data["evidence"].append(evidence)
        data["entities"].append(
            {
                "entity_id": entity_id,
                "entity_type": row.get("entity_type", "product"),
                "name": row["name"],
                "normalized_name": row["name"].casefold(),
                "aliases": [],
                "category": row.get("category", "GPU"),
                "description": row.get("description", "GPU device fixture"),
                "attributes": attributes,
                "status": "pending_review",
                "version": 1,
                "created_at": TIMESTAMP,
                "updated_at": TIMESTAMP,
            }
        )
    return data


@pytest.fixture
def db(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "ontology.db"))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    initialize()
    return tmp_path


def _publish_dataset(data: dict[str, Any]) -> None:
    preview = repo.preview(data)
    assert preview["valid"] is True, preview
    repo.commit_import(preview["preview_id"], "task006")
    for entity in data["entities"]:
        repo.publish(entity["entity_id"], "task006", "ontology fixture")


def test_ontology_resources_validate_integrity_and_bounded_guidance(
    tmp_path: Path,
) -> None:
    registry = get_ontology_registry()
    assert (registry.namespace, registry.version) == ("g02", "3.0")
    assert len(registry.types) == 21
    assert len(registry.relations) == 24
    assert len(registry.metrics) == 22
    guidance = registry.guidance("比较显存、位置参数与报告速度")
    assert 1 <= len(guidance["terms"]) <= 3
    assert all("boundary" in item for item in guidance["terms"])

    copied = tmp_path / "ontology-v3"
    shutil.copytree(registry.root, copied)
    (copied / "metrics.tsv").write_text(
        (copied / "metrics.tsv").read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )
    with pytest.raises(OntologyError) as changed:
        OntologyRegistry(copied)
    assert changed.value.code == "ONTOLOGY_INTEGRITY_ERROR"


def test_core_entity_and_metric_mapping() -> None:
    registry = get_ontology_registry()
    device = {
        "name": "Fixture Accelerator",
        "category": "GPU",
        "description": "PCIe accelerator card",
        "entity_type": "product",
        "attributes": [{"key": "memory_capacity_gb"}],
    }
    model = {
        "name": "Fixture-7B-Instruct",
        "category": "大语言模型",
        "description": "model checkpoint",
        "entity_type": "product",
        "attributes": [{"key": "default_config_context_statement"}],
    }
    run = {
        "name": "Fixture benchmark",
        "category": "评测",
        "description": "benchmark run",
        "entity_type": "technology",
        "attributes": [{"key": "reported_speed"}],
    }
    assert registry.entity_type(device) == "Device"
    assert registry.entity_type(model) == "ModelRelease"
    assert registry.entity_type(run) == "Run"
    assert registry.metric_for_attribute({"key": "memory_capacity_gb"}) == "device_memory"
    assert registry.metric_for_attribute(
        {"key": "default_config_context_statement"}
    ) == "position_setting"
    assert registry.metric_for_attribute({"key": "reported_speed"}) == "reported_speed"


def test_shared_comparability_units_scope_position_and_value_states() -> None:
    registry = get_ontology_registry()
    a = {
        "entity_id": "a",
        "name": "A",
        "entity_type": "product",
        "category": "GPU",
        "description": "GPU accelerator",
    }
    b = copy.deepcopy(a)
    b["entity_id"] = "b"
    attr_a, _ = _attribute(
        "a", "a", 80, "GB", notes="scope=single_device; definition=decimal"
    )
    attr_gib, _ = _attribute(
        "b", "b", 80, "GiB", notes="scope=single_device; definition=binary"
    )
    compared = registry.compare_attributes(
        "device_memory",
        [(a, [attr_a]), (b, [attr_gib])],
    )
    assert [cell["status"] for cell in compared["cells"]] == [
        "available",
        "available",
    ]
    assert compared["unit"] == "GiB"
    assert "80 GB" in compared["cells"][0]["display_value"]
    assert compared["cells"][1]["display_value"].startswith("80 GiB")

    attr_multi, _ = _attribute(
        "b",
        "multi",
        141,
        "GB",
        notes="scope=multi_device_total",
    )
    multi = registry.compare_attributes(
        "device_memory",
        [(a, [attr_a]), ({**b, "name": "Two-device system"}, [attr_multi])],
    )
    assert [cell["status"] for cell in multi["cells"]] == [
        "available",
        "not_comparable",
    ]
    assert any(item.endswith(":multi_device_scope") for item in multi["warnings"])

    family = {
        "entity_id": "family",
        "name": "Fixture GPU Family",
        "category": "产品系列",
        "description": "product family",
        "entity_type": "product",
    }
    family_eval = registry.evaluate_attributes(
        "device_memory", [attr_a], entity=family
    )
    assert family_eval.status == "not_comparable"
    assert family_eval.reason == "subject_mismatch"

    position, _ = _attribute(
        "a",
        "position",
        32768,
        "position",
        key="configuration_position",
    )
    position_eval = registry.evaluate_attributes(
        "position_setting",
        [position],
        entity={**a, "name": "Fixture-7B", "category": "大语言模型"},
    )
    assert position_eval.status == "not_comparable"
    assert "不代表可用输入长度" in position_eval.display_value

    speed, _ = _attribute(
        "a", "speed", 60, "token/s", key="reported_speed"
    )
    speed_eval = registry.evaluate_attributes(
        "reported_speed",
        [speed],
        entity={**a, "name": "Fixture benchmark run"},
    )
    assert speed_eval.status == "not_comparable"
    assert "不升级为生产吞吐" in speed_eval.display_value

    zero, _ = _attribute("a", "zero", 0, "GB", notes="scope=single_device")
    zero_eval = registry.evaluate_attributes("device_memory", [zero], entity=a)
    assert zero_eval.status == "available"
    assert zero_eval.value == 0
    assert zero_eval.value_state == "known_zero"
    missing_eval = registry.evaluate_attributes("device_memory", [], entity=a)
    assert missing_eval.status == "missing"
    unsupported = registry.evaluate_attributes("not-registered", [attr_a], entity=a)
    assert unsupported.status == "unsupported"


def test_compare_and_recommend_share_ontology_boundaries(db: Path) -> None:
    data = _dataset(
        [
            {
                "suffix": "a",
                "name": "GPU Alpha",
                "attributes": [
                    (
                        80,
                        "GB",
                        "memory_capacity_gb",
                        "scope=single_device; definition=decimal",
                    )
                ],
            },
            {
                "suffix": "b",
                "name": "GPU Beta",
                "attributes": [
                    (
                        96,
                        "GiB",
                        "memory_capacity_gb",
                        "scope=single_device; definition=binary",
                    )
                ],
            },
            {
                "suffix": "z",
                "name": "GPU Zero",
                "attributes": [
                    (
                        0,
                        "GB",
                        "memory_capacity_gb",
                        "scope=single_device; definition=decimal",
                    )
                ],
            },
            {
                "suffix": "m",
                "name": "GPU Missing",
                "attributes": [],
            },
        ]
    )
    _publish_dataset(data)
    result = compare_entities(
        CompareEntitiesInput(
            entity_ids=[
                "product-ontology-a",
                "product-ontology-b",
            ],
            dimensions=["memory_capacity_gb"],
        )
    )
    assert result.ok is True
    assert [cell["status"] for cell in result.data["rows"][0]["values"]] == [
        "available",
        "available",
    ]
    assert result.data["rows"][0]["unit"] == "GiB"
    assert "原值" in result.data["rows"][0]["values"][0]["display_value"]

    recommendation = RecommendationService().recommend(
        "为推理选择显存至少 80GB 的 GPU",
        {
            "target_entity_type": "product",
            "ask_if_underspecified": False,
            "hard_constraints": [
                {
                    "attribute_key": "memory_capacity_gb",
                    "operator": "gte",
                    "value": 80,
                    "unit": "GB",
                }
            ],
            "soft_preferences": [],
            "candidate_limit": 10,
        },
    )
    assert [
        item["entity_id"]
        for item in recommendation["recommendation"]["candidates"]
    ] == ["product-ontology-a", "product-ontology-b"]
    excluded = {
        item["entity_id"]: item["eligibility"]
        for item in recommendation["recommendation"]["excluded_candidates"]
    }
    assert excluded["product-ontology-z"] == "excluded"
    assert excluded["product-ontology-m"] == "uncertain"


def test_existing_review_material_preserves_unregistered_wording(
    db: Path, monkeypatch
) -> None:
    monkeypatch.setattr(ingestion, "ROOT", db)
    html = (
        "<html><head><title>Novel Metric</title></head><body>"
        "<p>来源把‘有效算力小时’定义为一种尚未登记的计量表述。</p>"
        "</body></html>"
    ).encode("utf-8")

    def fake_fetch(_url: str):
        return html, "text/html; charset=utf-8", None, None

    monkeypatch.setattr(ingestion, "_fetch", fake_fetch)
    watch = ingestion.upsert_watch(
        {
            "watch_id": "watch-unknown-term",
            "name": "Novel source",
            "source_type": "manual_upload",
            "url": "https://example.invalid/novel",
            "access_mode": "html",
            "candidate_entity_type": "technology",
            "entity_name_override": "Novel Metric Source",
        }
    )
    run = ingestion.sync_watch(watch["watch_id"])
    assert run["status"] == "completed"
    candidate = ingestion.list_candidates()[0]
    annotation = candidate["payload"]["ontology"]
    assert annotation["auto_mapped"] is False
    assert "有效算力小时" in annotation["original_text"]
    assert "terminology" not in annotation
    preserved = preserve_unknown_term(
        "有效算力小时",
        "资料没有说明折算基准、设备类型与利用率",
    )
    assert preserved["mapped"] is False
    assert preserved["raw_term"] == "有效算力小时"
    assert len(preserved["closest_terms"]) <= 3


def test_research_prompt_receives_only_bounded_ontology_guidance(db: Path) -> None:
    model = ScriptedModelClient(
        [
            {
                "task_type": "single_entity",
                "target_queries": ["Demo A"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "检查显存口径"}],
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "读取实体规格",
            },
            {"action": "finish", "reason": "已核实原值"},
            {
                "summary": "已完成。",
                "sections": [
                    {
                        "title": "来源事实",
                        "content": "已核实。",
                        "citation_ids": ["evidence-demo-001"],
                    }
                ],
            },
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(),
    )
    service.run({"query": "比较显存容量和显存带宽时要注意什么？"})
    tool_prompt = json.loads(model.calls[1]["user_prompt"])
    guidance = tool_prompt["ontology_guidance"]
    assert guidance["version"] == "g02-3.0"
    assert 1 <= len(guidance["terms"]) <= 3
    assert any("不是现实产品事实" in rule for rule in guidance["rules"])
    assert "market_share" not in model.calls[1]["user_prompt"]
