"""TASK-012 same-source candidate lifecycle and delivery-time withdrawal."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)
from app.db.database import connect, initialize
from app.db.repositories import knowledge as repo
from app.main import app
from app.services import ingestion
from app.services.maintenance import archive_entities
from app.services.material_collection import (
    AuthorizedSource,
    CollectionScope,
    CollectionService,
)
from app.services.ontology import get_ontology_registry


TIMESTAMP = "2026-12-27T00:00:00Z"
ENTITY_NAME = "Task012 Collected Device"


def _scope(value: int, version: str) -> CollectionScope:
    html = (
        "<html><head><title>Task012 synthetic report</title></head><body>"
        "<table><tr>"
        "<th>Capacity GB (single device, decimal)</th>"
        "</tr><tr>"
        f"<td>{value}<sup>1</sup></td>"
        "</tr></table>"
        "<p id='footnote-1'>[1] Measured configuration: offline fixture</p>"
        "</body></html>"
    ).encode("utf-8")
    return CollectionScope(
        scope_id="task012-closed-loop",
        sources=(
            AuthorizedSource(
                source_ref="offline-task012-report",
                title="Task012 synthetic report",
                version=version,
                raw_html=html,
                url="https://example.invalid/task012-report",
                accessed_at=TIMESTAMP,
            ),
        ),
    )


def _collect(value: int, version: str, task_id: str) -> tuple[dict, dict]:
    service = CollectionService(_scope(value, version), task_id=task_id)
    captured = service.capture_material("offline-task012-report")
    inspected = service.inspect_material(captured["snapshot_ref"])
    cell = next(item for item in inspected["items"] if item["kind"] == "cell")
    submitted = service.submit_candidate(
        captured["snapshot_ref"],
        [
            {
                "entity_name": ENTITY_NAME,
                "entity_type": "product",
                "category": "GPU",
                "metric_id": "device_memory",
                "attribute_key": "memory_capacity_gb",
                "value": value,
                "unit": "GB",
                "scope": "single_device",
                "primary_locator": cell["locator"],
                "context_locators": cell["footnote_locators"],
            }
        ],
    )
    return captured, submitted


def _accept_and_publish(result: dict) -> dict:
    for candidate_id in result["context_candidate_ids"]:
        ingestion.accept_candidate(candidate_id, "task012-reviewer")
    accepted = ingestion.accept_candidate(
        result["candidate_id"], "task012-reviewer"
    )
    assert accepted["status"] == "pending_review"
    return repo.publish(
        result["entity_id"],
        "task012-reviewer",
        "source, locator and context independently reviewed",
    )


def test_same_source_candidate_version_update_and_withdrawal(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "task012-candidate.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    initialize(db_path)

    captured_v1, submitted_v1 = _collect(64, "offline-v1", "task012-v1")
    inspected_v1 = CollectionService(
        _scope(64, "offline-v1"), task_id="task012-v1-inspect"
    ).inspect_material(captured_v1["snapshot_ref"])
    cell_v1 = next(
        item for item in inspected_v1["items"] if item["kind"] == "cell"
    )
    assert cell_v1["footnote_locators"] == ["footnote:1"]
    result_v1 = submitted_v1["results"][0]
    assert result_v1["context_candidate_ids"]
    published_v1 = _accept_and_publish(result_v1)
    assert published_v1["version"] == 1
    assert published_v1["attributes"][0]["value"] == 64
    old_evidence_id = published_v1["attributes"][0]["evidence_ids"][0]

    captured_v2, submitted_v2 = _collect(84, "offline-v2", "task012-v2")
    assert captured_v2["snapshot_ref"] != captured_v1["snapshot_ref"]
    assert captured_v2["changed"] is True
    result_v2 = submitted_v2["results"][0]
    assert result_v2["entity_id"] == result_v1["entity_id"]
    assert result_v2["candidate_id"] != result_v1["candidate_id"]
    accepted_v2 = ingestion.accept_candidate(
        result_v2["candidate_id"], "task012-reviewer"
    )
    assert accepted_v2["status"] == "pending_review"
    candidate_v2 = ingestion.get_candidate(result_v2["candidate_id"])
    new_evidence_id = candidate_v2["payload"]["evidence"]["evidence_id"]

    # The accepted candidate remains a pending entity-level version. Public
    # retrieval still serves version 1 and cannot retrieve its new evidence.
    with connect() as conn:
        public_before = repo.entity(conn, result_v1["entity_id"])
        pending_evidence = repo.evidence(conn, new_evidence_id)
        pending_row = conn.execute(
            "SELECT status,version FROM entities WHERE entity_id=?",
            (result_v1["entity_id"],),
        ).fetchone()
        published_version = conn.execute(
            "SELECT version FROM published_snapshots WHERE entity_id=?",
            (result_v1["entity_id"],),
        ).fetchone()
        history_count = conn.execute(
            "SELECT COUNT(*) FROM entity_history WHERE entity_id=? AND version=1",
            (result_v1["entity_id"],),
        ).fetchone()[0]
        public_evaluation = get_ontology_registry().evaluate_attributes(
            "device_memory",
            public_before["attributes"],
            entity=public_before,
        )
    assert public_before["version"] == 1
    assert public_before["attributes"][0]["value"] == 64
    assert pending_evidence is None
    assert public_evaluation.status == "available"
    assert public_evaluation.value == 64
    assert pending_row["status"] == "pending_review"
    assert pending_row["version"] == 2
    assert published_version["version"] == 1
    assert history_count == 1

    with pytest.raises(repo.KnowledgeError) as pending_context:
        repo.publish(
            result_v1["entity_id"],
            "task012-reviewer",
            "must not publish before v2 context acceptance",
        )
    assert pending_context.value.code == "CONTEXT_REQUIREMENT_PENDING"
    for candidate_id in result_v2["context_candidate_ids"]:
        ingestion.accept_candidate(candidate_id, "task012-reviewer")
    published_v2 = repo.publish(
        result_v1["entity_id"],
        "task012-reviewer",
        "publish independently reviewed v2 candidate",
    )
    assert published_v2["version"] == 2
    with connect() as conn:
        public_after = repo.entity(conn, result_v1["entity_id"])
        old_evidence = repo.evidence(conn, old_evidence_id)
        new_evidence = repo.evidence(conn, new_evidence_id)
    assert public_after["attributes"][0]["value"] == 84
    assert new_evidence["source_version"] == "offline-v2"
    assert new_evidence["locator"].startswith("table:")
    assert "footnote:" in new_evidence["locator"]
    assert old_evidence is None

    assert archive_entities(
        [result_v1["entity_id"]],
        actor="task012-local-maintenance",
        note="withdraw entity-level evidence in isolated fixture",
    ) == [result_v1["entity_id"]]
    with connect() as conn:
        assert repo.entity(conn, result_v1["entity_id"]) is None
        assert repo.evidence(conn, new_evidence_id) is None
        assert conn.execute(
            "SELECT COUNT(*) FROM evidence WHERE evidence_id IN (?,?)",
            (old_evidence_id, new_evidence_id),
        ).fetchone()[0] == 2


def _delivery_dataset() -> dict:
    source = {
        "source_id": "source-task012-delivery",
        "title": "TASK-012 synthetic delivery fixture",
        "publisher": "test",
        "url": "https://example.invalid/task012-delivery",
        "source_type": "other",
        "published_at": None,
        "accessed_at": TIMESTAMP,
        "source_version": "delivery-v1",
        "notes": None,
    }
    entities = []
    evidence = []
    for suffix, name, value in (
        ("a", "Task012 Device A", 80),
        ("b", "Task012 Device B", 96),
    ):
        entity_id = f"product-task012-{suffix}"
        attribute_id = f"attr-task012-{suffix}-memory"
        evidence_id = f"ev-task012-{suffix}-memory"
        entities.append(
            {
                "entity_id": entity_id,
                "entity_type": "product",
                "name": name,
                "normalized_name": name.casefold(),
                "aliases": [],
                "category": "GPU",
                "description": "GPU accelerator",
                "attributes": [
                    {
                        "attribute_id": attribute_id,
                        "entity_id": entity_id,
                        "key": "memory_capacity_gb",
                        "display_name": "显存容量",
                        "value": value,
                        "normalized_value": value,
                        "unit": "GB",
                        "comparison_key": "memory_capacity_gb",
                        "value_type": "number",
                        "evidence_ids": [evidence_id],
                        "notes": "scope=single_device; definition=decimal",
                    }
                ],
                "status": "pending_review",
                "version": 1,
                "created_at": TIMESTAMP,
                "updated_at": TIMESTAMP,
            }
        )
        evidence.append(
            {
                "evidence_id": evidence_id,
                "source_id": "source-task012-delivery",
                "entity_id": entity_id,
                "attribute_id": attribute_id,
                "locator": f"fixture#{suffix}/memory",
                "quote": f"memory_capacity_gb={value} GB",
                "captured_at": TIMESTAMP,
                "source_version": "delivery-v1",
                "notes": None,
            }
        )
    return {
        "dataset_version": "1.0",
        "entities": entities,
        "sources": [source],
        "evidence": evidence,
    }


class _WithdrawDuringSynthesisModel:
    def __init__(self) -> None:
        self.tool_step = 0

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, user_prompt: str, **_kwargs):
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["task012 devices"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "计算并交付"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.tool_step += 1
            if self.tool_step == 1:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-task012-a"},
                    "input_summary": "读取独立设备 A",
                }
            if self.tool_step == 2:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-task012-b"},
                    "input_summary": "读取待撤设备 B",
                }
            if self.tool_step == 3:
                return {
                    "action": "call_tool",
                    "tool_name": "get_evidence",
                    "arguments": {
                        "evidence_ids": [
                            "ev-task012-a-memory",
                            "ev-task012-b-memory",
                        ]
                    },
                    "input_summary": "核实两项原值",
                }
            if self.tool_step == 4:
                return {
                    "action": "calculate",
                    "operation": "difference",
                    "operands": {
                        "left": "obs:product-task012-b:attr-task012-b-memory",
                        "right": "obs:product-task012-a:attr-task012-a-memory",
                    },
                }
            return {"action": "finish", "reason": "派生值已计算"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            archive_entities(
                ["product-task012-b"],
                actor="task012-delivery-race",
                note="withdraw B after calculation and before delivery",
            )
            return {
                "summary": "WRONG: 16 GB is maximum production capacity.",
                "sections": [
                    {
                        "title": "WRONG",
                        "content": "STALE_DERIVED_VALUE",
                        "citation_ids": [],
                    }
                ],
            }
        raise AssertionError("Unexpected prompt")


class _RemainingObservationModel:
    def __init__(self) -> None:
        self.tool_step = 0

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, user_prompt: str, **_kwargs):
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["remaining observation"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "确认仍有效观察"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.tool_step += 1
            if self.tool_step == 1:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-task012-a"},
                    "input_summary": "确认撤回后仍存在的设备 A",
                }
            return {"action": "finish", "reason": "剩余观察已核实"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            return {
                "summary": "当前仍可确认 Task012 Device A 的显存为 80 GB。",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise AssertionError("Unexpected prompt")


class _SuccessfulPlusAuxiliaryFailureModel:
    def __init__(self) -> None:
        self.tool_step = 0

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, user_prompt: str, **_kwargs):
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["task014 devices"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "完成主计算"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.tool_step += 1
            if self.tool_step == 1:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-task012-a"},
                    "input_summary": "读取设备 A",
                }
            if self.tool_step == 2:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-task012-b"},
                    "input_summary": "读取设备 B",
                }
            if self.tool_step == 3:
                return {
                    "action": "call_tool",
                    "tool_name": "get_evidence",
                    "arguments": {
                        "evidence_ids": [
                            "ev-task012-a-memory",
                            "ev-task012-b-memory",
                        ]
                    },
                    "input_summary": "核实两项原值",
                }
            if self.tool_step == 4:
                return {
                    "action": "calculate",
                    "operation": "difference",
                    "operands": {
                        "left": "obs:product-task012-b:attr-task012-b-memory",
                        "right": "obs:product-task012-a:attr-task012-a-memory",
                    },
                }
            if self.tool_step == 5:
                return {
                    "action": "calculate",
                    "operation": "difference",
                    "operands": {
                        "left": "obs:product-task012-b:stale",
                        "right": "obs:product-task012-a:attr-task012-a-memory",
                    },
                }
            return {"action": "finish", "reason": "主计算完成，辅助尝试拒算"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            return {
                "summary": "WRONG: unsupported synthesis",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise AssertionError("Unexpected prompt")


def test_delivery_time_withdrawal_drops_derived_value_but_keeps_a(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "task012-delivery.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    initialize(db_path)
    preview = repo.preview(_delivery_dataset(), db_path)
    assert preview["valid"] is True
    repo.commit_import(preview["preview_id"], "task012", db_path)
    repo.publish("product-task012-a", "task012", "fixture", db_path)
    repo.publish("product-task012-b", "task012", "fixture", db_path)
    model = _WithdrawDuringSynthesisModel()
    monkeypatch.setattr(
        "app.agent.service.OpenAICompatibleModelClient",
        lambda _config: model,
    )
    if hasattr(app.state, "research_service"):
        del app.state.research_service

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/research/run",
            json={
                "query": "计算两台设备的容量差，并在交付时复核依据。",
                "conversation_history": [],
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "partial"
    visible_text = body["summary"] + "\n" + "\n".join(
        section["title"] + "\n" + section["content"]
        for section in body["sections"]
    )
    assert "原派生数值已撤回" in body["summary"]
    assert "16 GB" not in visible_text
    assert "maximum production capacity" not in visible_text
    assert "STALE_DERIVED_VALUE" not in visible_text
    assert "仍有效的独立观察" in visible_text
    assert "Task012 Device A.memory_capacity_gb = 80 GB" in visible_text
    assert [item["evidence_id"] for item in body["citations"]] == [
        "ev-task012-a-memory"
    ]
    with connect() as conn:
        assert repo.entity(conn, "product-task012-a") is not None
        assert repo.entity(conn, "product-task012-b") is None

    remaining_model = _RemainingObservationModel()
    monkeypatch.setattr(
        "app.agent.service.OpenAICompatibleModelClient",
        lambda _config: remaining_model,
    )
    with TestClient(app) as client:
        remaining = client.post(
            "/api/v1/research/run",
            json={
                "query": "撤回后还能确认哪些仍然有效的内容？",
                "conversation_history": [],
            },
        )
    assert remaining.status_code == 200
    remaining_body = remaining.json()
    assert remaining_body["status"] == "completed"
    assert "80 GB" in remaining_body["summary"]
    assert [item["evidence_id"] for item in remaining_body["citations"]] == [
        "ev-task012-a-memory"
    ]


def test_auxiliary_calculation_failure_does_not_partialize_complete_result(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "task014-auxiliary-calc.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    initialize(db_path)
    preview = repo.preview(_delivery_dataset(), db_path)
    assert preview["valid"] is True
    repo.commit_import(preview["preview_id"], "task014", db_path)
    repo.publish("product-task012-a", "task014", "fixture", db_path)
    repo.publish("product-task012-b", "task014", "fixture", db_path)
    model = _SuccessfulPlusAuxiliaryFailureModel()
    monkeypatch.setattr(
        "app.agent.service.OpenAICompatibleModelClient",
        lambda _config: model,
    )
    if hasattr(app.state, "research_service"):
        del app.state.research_service

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/research/run",
            json={
                "query": "计算两台设备容量差；已有完整独立答案时辅助计算失败不应否定主结果。",
                "conversation_history": [],
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert "difference = 16 GB" in body["summary"]
    assert any("UNKNOWN_REFERENCE" in item for item in body["warnings"])

