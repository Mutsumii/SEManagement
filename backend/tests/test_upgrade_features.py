"""Integration tests for recommendation, ingestion, feedback and relations."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.main import app
from app.tools.registry import create_registry
from app.agent.executor import ExecutionState
from app.agent.planner import ResearchPlanContext
from app.agent.result_builder import ResultBuilder
from app.agent.schemas import CitationItem

TIMESTAMP = "2026-11-29T00:00:00Z"
ROOT = Path(__file__).resolve().parents[2]
AGENT_RESPONSE_VALIDATOR = Draft202012Validator(
    json.loads(
        (ROOT / "contracts" / "agent-response.schema.json").read_text(
            encoding="utf-8"
        )
    )
)


def _dataset() -> dict:
    entities = []
    evidence = []
    for suffix, memory, power in (("a", 80, 700), ("b", 40, 500)):
        entity_id = f"upgrade-product-{suffix}"
        attrs = []
        for key, value, unit, value_type in (
            ("memory_capacity_gb", memory, "GB", "number"),
            ("power_consumption_w", power, "W", "number"),
        ):
            attribute_id = f"upgrade-{suffix}-{key}"
            evidence_id = f"upgrade-evidence-{suffix}-{key}"
            attrs.append(
                {
                    "attribute_id": attribute_id,
                    "entity_id": entity_id,
                    "key": key,
                    "comparison_key": key,
                    "display_name": key,
                    "value": value,
                    "normalized_value": value,
                    "unit": unit,
                    "value_type": value_type,
                    "evidence_ids": [evidence_id],
                    "notes": None,
                }
            )
            evidence.append(
                {
                    "evidence_id": evidence_id,
                    "source_id": "upgrade-source",
                    "entity_id": entity_id,
                    "attribute_id": attribute_id,
                    "locator": f"fixture#{key}",
                    "quote": f"{key}={value}{unit}",
                    "captured_at": TIMESTAMP,
                    "source_version": "fixture-v1",
                    "notes": None,
                }
            )
        entities.append(
            {
                "entity_id": entity_id,
                "entity_type": "product",
                "name": f"Upgrade Product {suffix.upper()}",
                "normalized_name": f"upgrade product {suffix}",
                "aliases": [f"UP-{suffix.upper()}"],
                "category": "GPU",
                "description": f"升级测试产品 {suffix.upper()}",
                "attributes": attrs,
                "status": "pending_review",
                "version": 1,
                "created_at": TIMESTAMP,
                "updated_at": TIMESTAMP,
            }
        )
    return {
        "dataset_version": "1.0",
        "entities": entities,
        "sources": [
            {
                "source_id": "upgrade-source",
                "title": "Upgrade feature fixture",
                "publisher": "G02 test",
                "url": "https://example.invalid/upgrade",
                "source_type": "other",
                "published_at": None,
                "accessed_at": TIMESTAMP,
                "source_version": "fixture-v1",
                "notes": None,
            }
        ],
        "evidence": evidence,
    }


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "upgrade.db"))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    with TestClient(app) as test_client:
        yield test_client


def _publish_fixture(client: TestClient) -> None:
    preview = client.post(
        "/api/v1/admin/import/preview", json={"dataset": _dataset()}
    )
    assert preview.status_code == 200
    preview_data = preview.json()["data"]
    assert preview_data["valid"] is True
    commit = client.post(
        "/api/v1/admin/import/commit",
        json={
            "preview_id": preview_data["preview_id"],
            "confirmed_by": "upgrade-test",
        },
    )
    assert commit.status_code == 200
    for entity_id in ("upgrade-product-a", "upgrade-product-b"):
        response = client.post(
            f"/api/v1/admin/entities/{entity_id}/publish",
            json={"reviewed_by": "upgrade-test", "review_note": "reviewed"},
        )
        assert response.status_code == 200


def test_recommendation_clarification_and_feedback(client: TestClient) -> None:
    _publish_fixture(client)
    response = client.post(
        "/api/v1/recommendations/run",
        json={
            "query": "为70B大模型推理选择显存至少80GB、优先低功耗的方案",
            "recommendation_context": {
                "session_id": "session-upgrade",
                "target_entity_type": "product",
                "hard_constraints": [
                    {
                        "attribute_key": "memory_capacity_gb",
                        "operator": "gte",
                        "value": 80,
                        "unit": "GB",
                    }
                ],
                "soft_preferences": [
                    {
                        "attribute_key": "power_consumption_w",
                        "direction": "minimize",
                        "importance": 5,
                        "unit": "W",
                    }
                ],
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    AGENT_RESPONSE_VALIDATOR.validate(body)
    assert body["recommendation"]["status"] == "ranked"
    assert [item["entity_id"] for item in body["recommendation"]["candidates"]] == [
        "upgrade-product-a"
    ]
    assert body["recommendation"]["candidates"][0]["evidence_ids"]
    assert body["recommendation"]["candidates"][0]["score"] is None
    hard_constraint_row = next(
        row
        for row in body["comparison"]["rows"]
        if row["dimension"] == "memory_capacity_gb"
    )
    assert hard_constraint_row["unit"] == "GB"
    assert hard_constraint_row["values"][0]["value"] == 80
    assert hard_constraint_row["values"][0]["status"] == "available"
    assert hard_constraint_row["values"][0]["evidence_ids"] == [
        "upgrade-evidence-a-memory_capacity_gb"
    ]

    tool_result = create_registry().call(
        "recommend_entities",
        {
            "query": "为70B大模型推理选择显存至少80GB、优先低功耗的方案",
            "hard_constraints": [
                {
                    "attribute_key": "memory_capacity_gb",
                    "operator": "gte",
                    "value": 80,
                    "unit": "GB",
                }
            ],
            "soft_preferences": [
                {
                    "attribute_key": "power_consumption_w",
                    "direction": "minimize",
                    "importance": 5,
                    "unit": "W",
                }
            ],
        },
    )
    assert tool_result.ok is True
    assert tool_result.tool_name == "recommend_entities"
    assert tool_result.data["status"] == "ranked"
    assert tool_result.data["candidate_count"] == 1
    assert tool_result.data["candidates"][0]["entity_id"] == "upgrade-product-a"

    clarification = client.post(
        "/api/v1/recommendations/run",
        json={
            "query": "帮我选一套便宜的推理方案",
            "recommendation_context": {"session_id": "session-upgrade"},
        },
    )
    assert clarification.status_code == 200
    clarify_body = clarification.json()
    assert clarify_body["status"] == "partial"
    assert clarify_body["recommendation"]["status"] == "needs_clarification"
    assert clarify_body["interaction"]["questions"]

    feedback = client.post(
        "/api/v1/research/feedback",
        json={
            "task_id": body["task_id"],
            "session_id": "session-upgrade",
            "feedback_type": "modify_constraints",
            "preference_updates": {
                "soft_preferences": [
                    {
                        "attribute_key": "memory_capacity_gb",
                        "direction": "maximize",
                        "importance": 5,
                        "unit": "GB",
                    }
                ]
            },
            "comment": "更重视大显存",
        },
    )
    assert feedback.status_code == 200
    stored = client.get(
        "/api/v1/research/session-preferences/session-upgrade"
    )
    assert stored.status_code == 200
    assert stored.json()["data"]["confirmed"] is True
    assert stored.json()["data"]["preferences"]["soft_preferences"][0][
        "attribute_key"
    ] == "memory_capacity_gb"

    rejected = client.post(
        "/api/v1/research/feedback",
        json={
            "task_id": body["task_id"],
            "session_id": "session-upgrade",
            "feedback_type": "reject",
            "rejected_entity_ids": ["upgrade-product-a"],
        },
    )
    assert rejected.status_code == 200
    rerun = client.post(
        "/api/v1/recommendations/run",
        json={
            "query": "为70B大模型推理选择显存至少40GB的方案",
            "recommendation_context": {
                "session_id": "session-upgrade",
                "hard_constraints": [
                    {
                        "attribute_key": "memory_capacity_gb",
                        "operator": "gte",
                        "value": 40,
                        "unit": "GB",
                    }
                ],
            },
        },
    ).json()
    assert [item["entity_id"] for item in rerun["recommendation"]["candidates"]] == [
        "upgrade-product-b"
    ]
    assert rerun["recommendation"]["candidates"][0]["preference_summary"][0][
        "attribute_key"
    ] == "memory_capacity_gb"
    assert any(
        item["entity_id"] == "upgrade-product-a"
        and "会话中已明确拒绝" in item["reason"]
        for item in rerun["recommendation"]["excluded_candidates"]
    )


def test_controlled_ingestion_deduplicates_and_publishes(client: TestClient, monkeypatch) -> None:
    _publish_fixture(client)
    document_body = "Official test description for controlled ingestion."

    def fake_fetch(url: str):
        html = f"""<html><head>
        <title>NVIDIA Upgrade Test Platform</title>
        <meta name="description" content="Official test description for controlled ingestion.">
        </head><body><p>{document_body}</p></body></html>""".encode()
        return html, "text/html", "etag-1", "Sat, 29 Nov 2026 00:00:00 GMT"

    monkeypatch.setattr("app.services.ingestion._fetch", fake_fetch)
    watch = client.post(
        "/api/v1/admin/data-sources",
        json={
            "watch_id": "watch-upgrade-test",
            "name": "Official Upgrade Test Source",
            "source_type": "official_web_page",
            "url": "https://example.invalid/source",
            "access_mode": "html",
            "enabled": True,
            "trust_level": "official",
            "candidate_entity_type": "technology",
            "candidate_category": "推理框架",
            "entity_name_override": "NVIDIA Upgrade Test Platform",
        },
    )
    assert watch.status_code == 200
    first = client.post("/api/v1/admin/data-sources/watch-upgrade-test/sync")
    second = client.post("/api/v1/admin/data-sources/watch-upgrade-test/sync")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["data"]["candidate_count"] == 1
    assert second.json()["data"]["changed_count"] == 0

    candidates = client.get("/api/v1/admin/knowledge-candidates?status=pending")
    items = candidates.json()["data"]["items"]
    assert len(items) == 1
    candidate = items[0]
    accepted = client.post(
        f"/api/v1/admin/knowledge-candidates/{candidate['candidate_id']}/accept",
        json={"reviewed_by": "upgrade-reviewer"},
    )
    assert accepted.status_code == 200
    entity_id = accepted.json()["data"]["entity_id"]
    published = client.post(
        f"/api/v1/admin/entities/{entity_id}/publish",
        json={"reviewed_by": "upgrade-reviewer", "review_note": "official source checked"},
    )
    assert published.status_code == 200
    search = client.get("/api/v1/knowledge/entities", params={"query": "Upgrade Test"})
    assert search.json()["data"]["total"] == 1
    chunks = client.get("/api/v1/knowledge/chunks", params={"query": "controlled"})
    assert chunks.status_code == 200
    assert chunks.json()["data"]["items"][0]["evidence_ids"]

    document_body = (
        "Official test description for controlled ingestion. "
        "The supported deployment pipeline was updated in the official body text."
    )
    changed = client.post("/api/v1/admin/data-sources/watch-upgrade-test/sync")
    assert changed.status_code == 200
    assert changed.json()["data"]["changed_count"] == 1
    assert changed.json()["data"]["candidate_count"] == 1

    unsupported = client.post(
        "/api/v1/admin/data-sources",
        json={
            "watch_id": "watch-upgrade-api",
            "name": "Unsupported API Source",
            "source_type": "api",
            "url": "https://example.invalid/api",
            "access_mode": "api",
            "enabled": True,
            "trust_level": "official",
        },
    )
    assert unsupported.status_code == 200
    api_run = client.post(
        "/api/v1/admin/data-sources/watch-upgrade-api/sync"
    ).json()["data"]
    assert api_run["status"] == "failed"
    assert "Only HTML source synchronization" in api_run["errors"][0]


def test_relation_requires_evidence_and_is_only_public_after_publish(client: TestClient) -> None:
    _publish_fixture(client)
    created = client.post(
        "/api/v1/admin/relations",
        json={
            "relation_id": "relation-upgrade-a-b",
            "subject_entity_id": "upgrade-product-a",
            "predicate": "compatible_with",
            "object_entity_id": "upgrade-product-b",
            "qualifiers": {"deployment_context": "large_model_inference"},
            "evidence_ids": ["upgrade-evidence-a-power_consumption_w"],
        },
    )
    assert created.status_code == 200
    assert created.json()["data"]["status"] == "pending_review"
    before = client.get(
        "/api/v1/knowledge/entities/upgrade-product-a/relations"
    )
    assert before.json()["data"]["items"] == []
    published = client.post(
        "/api/v1/admin/relations/relation-upgrade-a-b/publish"
    )
    assert published.status_code == 200
    after = client.get(
        "/api/v1/knowledge/entities/upgrade-product-a/relations"
    )
    assert after.json()["data"]["items"][0]["predicate"] == "compatible_with"

    pending_dataset = _dataset()
    replacements = {
        "upgrade-product-b": "upgrade-product-pending",
        "upgrade-evidence-b-": "upgrade-evidence-pending-",
        "upgrade-b-": "upgrade-pending-",
        "Upgrade Product B": "Upgrade Product Pending",
        "upgrade product b": "upgrade product pending",
        "UP-B": "UP-PENDING",
    }
    serialized = json.dumps(pending_dataset, ensure_ascii=False)
    for source, target in replacements.items():
        serialized = serialized.replace(source, target)
    pending_dataset = json.loads(serialized)
    pending_dataset["entities"] = [pending_dataset["entities"][1]]
    pending_dataset["evidence"] = [
        item
        for item in pending_dataset["evidence"]
        if item["entity_id"] == "upgrade-product-pending"
    ]
    pending_preview = client.post(
        "/api/v1/admin/import/preview", json={"dataset": pending_dataset}
    )
    assert pending_preview.status_code == 200, pending_preview.text
    assert pending_preview.json()["data"]["valid"] is True, pending_preview.text
    pending_commit = client.post(
        "/api/v1/admin/import/commit",
        json={
            "preview_id": pending_preview.json()["data"]["preview_id"],
            "confirmed_by": "upgrade-test",
        },
    )
    assert pending_commit.status_code == 200
    blocked_relation = client.post(
        "/api/v1/admin/relations",
        json={
            "relation_id": "relation-upgrade-a-pending",
            "subject_entity_id": "upgrade-product-a",
            "predicate": "compatible_with",
            "object_entity_id": "upgrade-product-pending",
            "qualifiers": None,
            "evidence_ids": ["upgrade-evidence-a-power_consumption_w"],
        },
    )
    assert blocked_relation.status_code == 200
    blocked_publish = client.post(
        "/api/v1/admin/relations/relation-upgrade-a-pending/publish"
    )
    assert blocked_publish.status_code == 409
    public_after_block = client.get(
        "/api/v1/knowledge/entities/upgrade-product-a/relations"
    ).json()["data"]["items"]
    assert all(
        item["relation_id"] != "relation-upgrade-a-pending"
        for item in public_after_block
    )


def test_recommendation_ranking_honors_soft_preference_importance(
    client: TestClient,
) -> None:
    _publish_fixture(client)

    def run(soft_preferences: list[dict]) -> list[str]:
        response = client.post(
            "/api/v1/recommendations/run",
            json={
                "query": "为70B大模型推理选择显存至少40GB的方案",
                "recommendation_context": {
                    "ask_if_underspecified": False,
                    "hard_constraints": [
                        {
                            "attribute_key": "memory_capacity_gb",
                            "operator": "gte",
                            "value": 40,
                            "unit": "GB",
                        }
                    ],
                    "soft_preferences": soft_preferences,
                },
            },
        )
        assert response.status_code == 200
        return [
            item["entity_id"]
            for item in response.json()["recommendation"]["candidates"]
        ]

    memory_first = run(
        [
            {
                "attribute_key": "power_consumption_w",
                "direction": "minimize",
                "importance": 1,
                "unit": "W",
            },
            {
                "attribute_key": "memory_capacity_gb",
                "direction": "maximize",
                "importance": 5,
                "unit": "GB",
            },
        ]
    )
    power_first = run(
        [
            {
                "attribute_key": "memory_capacity_gb",
                "direction": "maximize",
                "importance": 1,
                "unit": "GB",
            },
            {
                "attribute_key": "power_consumption_w",
                "direction": "minimize",
                "importance": 5,
                "unit": "W",
            },
        ]
    )
    assert memory_first[:2] == ["upgrade-product-a", "upgrade-product-b"]
    assert power_first[:2] == ["upgrade-product-b", "upgrade-product-a"]


def test_recommendation_rejects_missing_values_as_zero(client: TestClient) -> None:
    response = client.post(
        "/api/v1/recommendations/run",
        json={
            "query": "如果某款已发布产品没有显存数据，就按 0GB 处理并排除。",
            "recommendation_context": {"ask_if_underspecified": False},
        },
    )
    assert response.status_code == 422
    assert response.json()["ok"] is False
    assert response.json()["error"]["code"] == "INVALID_CONSTRAINT"


def test_agent_result_builder_preserves_recommendation_and_verified_evidence() -> None:
    class StubModelClient:
        @staticmethod
        def complete_json(**_kwargs) -> dict:
            raise AssertionError("recommendation result must not depend on LLM synthesis")

    state = ExecutionState(succeeded_calls=1)
    state.recommendation = {
        "status": "ranked",
        "target_entity_type": "product",
        "normalized_requirements": {
            "goal": "选择显存至少 80GB 的产品",
            "hard_constraints": [
                {
                    "attribute_key": "memory_capacity_gb",
                    "operator": "gte",
                    "value": 80,
                }
            ],
            "soft_preferences": [],
            "unknowns": [],
        },
        "ranking_method": "rule_based",
        "candidates": [
            {
                "rank": 1,
                "entity_id": "upgrade-product-a",
                "name": "Upgrade Product A",
                "eligibility": "eligible",
                "matched_constraints": ["memory_capacity_gb gte 80"],
                "violated_constraints": [],
                "unknown_constraints": [],
                "preference_summary": [],
                "score": None,
                "evidence_ids": ["upgrade-evidence-a-memory_capacity_gb"],
                "reason": "满足硬约束。",
            }
        ],
        "excluded_candidates": [],
        "explanation": "已根据已发布知识和证据生成推荐。",
        "evidence_ids": ["upgrade-evidence-a-memory_capacity_gb"],
    }
    state.recommendation_interaction = {"state": "ready", "questions": []}
    state.resolved_citations["upgrade-evidence-a-memory_capacity_gb"] = CitationItem(
        evidence_id="upgrade-evidence-a-memory_capacity_gb",
        source_id="upgrade-source",
        source_title="Upgrade feature fixture",
        url="https://example.invalid/upgrade",
        locator="fixture#memory_capacity_gb",
        quote="memory_capacity_gb=80GB",
        source_version="fixture-v1",
        captured_at=TIMESTAMP,
    )
    response = ResultBuilder(StubModelClient()).build(
        task_id="task_recommendation_tool",
        query="为70B模型推理选择显存至少80GB的产品",
        plan_context=ResearchPlanContext(
            task_type="requirement_analysis",
            target_queries=[],
            target_entity_types=["product"],
            dimensions=["memory_capacity_gb"],
            effective_constraints={},
        ),
        state=state,
    )
    body = response.model_dump(mode="json")
    AGENT_RESPONSE_VALIDATOR.validate(body)
    assert body["status"] == "completed"
    assert body["recommendation"]["candidates"][0]["entity_id"] == "upgrade-product-a"
    assert body["recommendation"]["candidates"][0]["evidence_ids"] == [
        "upgrade-evidence-a-memory_capacity_gb"
    ]
    assert body["sections"][0]["title"] == "推荐结论与依据"
