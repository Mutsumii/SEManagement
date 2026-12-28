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
from app.db.database import connect, initialize
from app.db.repositories import knowledge as knowledge_repo
from app.services.research_intent import (
    ENTITY_COMPARISON,
    ENTITY_EXPLANATION,
    RECOMMENDATION,
    classify_research_intent,
)
from app.services.recommendation import RecommendationService
from app.services.recommendation_followup import answer_recommendation_followup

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


def test_research_route_keeps_open_language_in_agent(client: TestClient) -> None:
    assert classify_research_intent("为什么选择 NVIDIA H100 SXM？") == ENTITY_EXPLANATION
    assert classify_research_intent("比较 H100 和 H200 的功耗") == ENTITY_COMPARISON
    assert (
        classify_research_intent("为70B推理选择显存至少80GB、优先低功耗的方案")
        == RECOMMENDATION
    )

    calls: list[str] = []

    def stub_agent(body: dict, _registry) -> dict:
        calls.append(body["query"])
        return {
            "task_id": "task_intent_agent",
            "status": "completed",
            "query": body["query"],
            "summary": "NVIDIA H100 SXM 具备已核实的大模型加速能力，是否适合取决于模型规模和部署条件。",
            "plan": [],
            "steps": [],
            "sections": [],
            "comparison": {"columns": [], "rows": []},
            "citations": [],
            "missing_information": [],
            "warnings": [],
            "error": None,
        }

    client.app.state.research_service = stub_agent
    try:
        explanation = client.post(
            "/api/v1/research/run",
            json={
                "query": "为什么选择 NVIDIA H100 SXM？",
                "recommendation_context": {"session_id": "session-intent"},
            },
        )
        recommendation = client.post(
            "/api/v1/research/run",
            json={
                "query": "为70B推理选择显存至少80GB、优先低功耗的方案",
                "recommendation_context": {"session_id": "session-intent"},
            },
        )
    finally:
        del client.app.state.research_service

    assert explanation.status_code == 200
    assert recommendation.status_code == 200
    assert calls == [
        "为什么选择 NVIDIA H100 SXM？",
        "为70B推理选择显存至少80GB、优先低功耗的方案",
    ]
    assert explanation.json().get("recommendation") is None
    assert recommendation.json().get("recommendation") is None
    assert "H100" in explanation.json()["summary"]


def test_entity_explanation_does_not_bypass_agent_for_legacy_context(
    client: TestClient,
) -> None:
    _publish_fixture(client)
    calls: list[str] = []

    def stub_agent(body: dict, _registry) -> dict:
        calls.append(body["query"])
        return {
            "task_id": "task_no_fast_explanation_bypass",
            "status": "completed",
            "query": body["query"],
            "summary": "Agent path received the original question.",
            "plan": [],
            "steps": [],
            "sections": [],
            "comparison": {"columns": [], "rows": []},
            "citations": [],
            "missing_information": [],
            "warnings": [],
            "error": None,
        }

    client.app.state.research_service = stub_agent
    try:
        response = client.post(
            "/api/v1/research/run",
            json={
                "query": "为什么选择 Upgrade Product A？",
                "recommendation_context": {"session_id": "session-fast-explain"},
            },
        )
    finally:
        del client.app.state.research_service
    assert response.status_code == 200
    assert calls == ["为什么选择 Upgrade Product A？"]
    assert response.json().get("recommendation") is None


def test_recommendation_followup_uses_previous_result(client: TestClient) -> None:
    _publish_fixture(client)
    session_id = "session-recommendation-followup"
    first = client.post(
        "/api/v1/recommendations/run",
        json={
            "query": "为70B推理选择显存至少40GB、优先低功耗的方案",
            "recommendation_context": {"session_id": session_id},
        },
    )
    assert first.status_code == 200
    assert first.json()["recommendation"]["status"] == "ranked"

    body = answer_recommendation_followup("为什么1比2好？", session_id)
    assert body is not None
    assert body.get("recommendation") is None
    assert "Upgrade Product A" in body["summary"]
    assert "Upgrade Product B" in body["summary"]
    assert "功耗" in body["summary"]
    assert body["sections"] == []
    assert body["citations"]

    conclusion = answer_recommendation_followup("结论是什么？", session_id)
    assert conclusion is not None
    assert "本轮结论" in conclusion["summary"]


def test_recommendation_followup_explains_tie_honestly(client: TestClient) -> None:
    session_id = "session-tie-followup"
    stored = {
        "task_id": "task_tie_followup",
        "status": "completed",
        "query": "为70B推理选择显存至少80GB、优先低功耗的方案",
        "summary": "已完成推荐",
        "plan": [],
        "steps": [],
        "sections": [],
        "comparison": {
            "columns": [
                {"entity_id": "product-nvidia-h100-sxm", "name": "NVIDIA H100 SXM"},
                {"entity_id": "product-nvidia-h200-sxm", "name": "NVIDIA H200 SXM"},
            ],
            "rows": [
                {
                    "dimension": "memory_capacity_gb",
                    "display_name": "显存容量",
                    "unit": "GB",
                    "values": [
                        {"entity_id": "product-nvidia-h100-sxm", "value": 80, "display_value": "80 GB", "status": "available", "evidence_ids": ["evidence-h100-memory"]},
                        {"entity_id": "product-nvidia-h200-sxm", "value": 141, "display_value": "141 GB", "status": "available", "evidence_ids": ["evidence-h200-memory"]},
                    ],
                },
                {
                    "dimension": "power_consumption_w",
                    "display_name": "功耗",
                    "unit": "W",
                    "values": [
                        {"entity_id": "product-nvidia-h100-sxm", "value": 700, "display_value": "700 W", "status": "available", "evidence_ids": ["evidence-h100-power"]},
                        {"entity_id": "product-nvidia-h200-sxm", "value": 700, "display_value": "700 W", "status": "available", "evidence_ids": ["evidence-h200-power"]},
                    ],
                },
            ],
        },
        "citations": [],
        "missing_information": [],
        "warnings": [],
        "error": None,
        "recommendation": {
            "status": "ranked",
            "target_entity_type": "product",
            "normalized_requirements": {
                "goal": "为70B推理选择方案",
                "hard_constraints": [
                    {"attribute_key": "memory_capacity_gb", "operator": "gte", "value": 80, "unit": "GB"},
                    {"attribute_key": "power_consumption_w", "operator": "lte", "value": 750, "unit": "W"},
                ],
                "soft_preferences": [
                    {"attribute_key": "power_consumption_w", "direction": "minimize", "importance": 5, "unit": "W"}
                ],
                "unknowns": [],
            },
            "ranking_method": "rule_based",
            "candidates": [
                {
                    "rank": 1,
                    "entity_id": "product-nvidia-h100-sxm",
                    "name": "NVIDIA H100 SXM",
                    "eligibility": "eligible",
                    "matched_constraints": ["显存容量不低于 80GB", "功耗不超过 750W"],
                    "violated_constraints": [],
                    "unknown_constraints": [],
                    "preference_summary": [{"attribute_key": "power_consumption_w", "direction": "minimize", "value": 700, "status": "available"}],
                    "score": None,
                    "evidence_ids": ["evidence-h100-power"],
                    "reason": "满足约束",
                },
                {
                    "rank": 1,
                    "entity_id": "product-nvidia-h200-sxm",
                    "name": "NVIDIA H200 SXM",
                    "eligibility": "eligible",
                    "matched_constraints": ["显存容量不低于 80GB", "功耗不超过 750W"],
                    "violated_constraints": [],
                    "unknown_constraints": [],
                    "preference_summary": [{"attribute_key": "power_consumption_w", "direction": "minimize", "value": 700, "status": "available"}],
                    "score": None,
                    "evidence_ids": ["evidence-h200-power"],
                    "reason": "满足约束",
                },
            ],
            "excluded_candidates": [],
            "explanation": "已完成推荐",
            "evidence_ids": ["evidence-h100-power", "evidence-h200-power"],
        },
    }
    with connect(write=True) as conn:
        conn.execute(
            "INSERT INTO recommendation_tasks(task_id,session_id,query,response,created_at) VALUES (?,?,?,?,?)",
            (stored["task_id"], session_id, stored["query"], json.dumps(stored, ensure_ascii=False), TIMESTAMP),
        )
    response = answer_recommendation_followup("为什么1比2好？", session_id)
    assert response is not None
    summary = response["summary"]
    assert "前提并不成立" in summary
    assert "并列" in summary
    assert "显存容量 80 GB" in summary
    assert "显存容量 141 GB" in summary
    assert "更重视显存容量" in summary
    assert "NVIDIA H200 SXM" in summary
    assert response["sections"] == []


def test_agent_result_builder_preserves_recommendation_and_verified_evidence(
    tmp_path: Path, monkeypatch
) -> None:
    # Protected delivery revalidates recommendation dependencies against a
    # current read snapshot, so this unit adapter must provide that snapshot.
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "recommendation-builder.db"))
    initialize()
    preview = knowledge_repo.preview(_dataset())
    assert preview["valid"] is True
    knowledge_repo.commit_import(preview["preview_id"], "task004-test")
    knowledge_repo.publish(
        "upgrade-product-a",
        "task004-test",
        "isolated protected-delivery fixture",
    )

    class StubModelClient:
        @staticmethod
        def complete_json(**_kwargs) -> dict:
            raise AssertionError("recommendation result must not depend on LLM synthesis")

    query = "为70B模型推理选择显存至少80GB的产品"
    recommendation_request = {
        "query": query,
        "target_entity_type": "product",
        "hard_constraints": [
            {
                "attribute_key": "memory_capacity_gb",
                "operator": "gte",
                "value": 80,
                "unit": "GB",
            }
        ],
        "soft_preferences": [],
        "ask_if_underspecified": False,
        "candidate_limit": 10,
    }
    deterministic = RecommendationService().recommend(
        query, recommendation_request
    )
    state = ExecutionState(succeeded_calls=1)
    state.recommendation = deterministic["recommendation"]
    state.recommendation_request = recommendation_request
    state.recommendation_interaction = {"state": "ready", "questions": []}
    for citation in deterministic["citations"]:
        state.resolved_citations[citation["evidence_id"]] = CitationItem(
            **citation
        )
    response = ResultBuilder(StubModelClient()).build(
        task_id="task_recommendation_tool",
        query=query,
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


def test_nonranked_recommendation_continues_grounded_synthesis(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "nonranked-builder.db"))
    initialize()

    class SynthesisModelClient:
        def __init__(self) -> None:
            self.calls = 0

        def complete_json(self, **_kwargs) -> dict:
            self.calls += 1
            return {
                "summary": (
                    "已比较 NVIDIA H200 SXM 与 AMD Instinct MI300X："
                    "两者显存规格明确，但部署约束不足，暂不作唯一采购决定。"
                ),
                "sections": [
                    {
                        "title": "候选与限制",
                        "content": (
                            "H200 SXM 为 141 GB，MI300X 为 192 GB；"
                            "仍需确认模型规模与部署环境。"
                        ),
                        "citation_ids": ["evidence-demo-001"],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            }

    model = SynthesisModelClient()
    state = ExecutionState(succeeded_calls=2)
    state.recommendation = {
        "status": "needs_clarification",
        "target_entity_type": "product",
        "recommendation_task_id": "task-nonranked",
        "normalized_requirements": {
            "goal": "推理部署候选",
            "hard_constraints": [],
            "soft_preferences": [],
            "unknowns": ["model_scale", "deployment_environment"],
        },
        "ranking_method": "none",
        "candidates": [],
        "excluded_candidates": [],
        "explanation": "预算或目标模型规模未明确，暂不生成确定排名。",
        "evidence_ids": [],
    }
    state.resolved_citations["evidence-demo-001"] = CitationItem(
        evidence_id="evidence-demo-001",
        source_id="source-demo-001",
        source_title="Synthetic fixture",
        url="https://example.invalid/fixture",
        locator="fixture#memory",
        quote="Synthetic fixture",
        source_version="fixture-v1",
        captured_at=TIMESTAMP,
    )
    response = ResultBuilder(model).build(
        task_id="task_nonranked_recommendation",
        query="请为推理部署推荐候选，只分析显存容量和软件生态。",
        plan_context=ResearchPlanContext(
            task_type="requirement_analysis",
            target_queries=[],
            target_entity_types=["product"],
            dimensions=["memory_capacity_gb", "software_ecosystem"],
            effective_constraints={
                "focus": ["memory_capacity_gb", "software_ecosystem"],
                "deployment_context": "large_model_inference",
                "must_include_evidence": True,
            },
        ),
        state=state,
    )

    assert model.calls == 1
    assert response.status == "partial"
    assert response.recommendation["status"] == "needs_clarification"
    assert "已比较 NVIDIA H200 SXM" in response.summary
    assert response.sections[0].title == "候选与限制"
    assert any(
        item.field == "推荐约束"
        and "model_scale" in item.reason
        for item in response.missing_information
    )
