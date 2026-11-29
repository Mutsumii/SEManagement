"""Agent-to-backend integration using real SQLite repositories and professional tools."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from app.agent.config import AgentConfig
from app.agent.registry import build_default_registry
from app.agent.service import AgentService
from app.db.database import initialize
from app.db.repositories import knowledge as repository

from .conftest import ScriptedModelClient, assert_agent_response_contract


ROOT = Path(__file__).resolve().parents[3]


def _published_fixture() -> dict:
    dataset = json.loads(
        (ROOT / "tests" / "fixtures" / "datasets" / "valid_pending.json").read_text(
            encoding="utf-8"
        )
    )
    second = copy.deepcopy(dataset["entities"][0])
    second["entity_id"] = "product-demo-b"
    second["name"] = "示例产品 B"
    second["normalized_name"] = "示例产品 b"
    second["aliases"] = ["Demo B"]
    second["attributes"][0]["attribute_id"] = "attribute-demo-002"
    second["attributes"][0]["entity_id"] = "product-demo-b"
    second["attributes"][0]["evidence_ids"] = ["evidence-demo-002"]
    second_evidence = copy.deepcopy(dataset["evidence"][0])
    second_evidence.update(
        evidence_id="evidence-demo-002",
        entity_id="product-demo-b",
        attribute_id="attribute-demo-002",
        locator="fixture#memory-b",
        quote="Synthetic evidence text for product B.",
    )
    dataset["entities"].append(second)
    dataset["evidence"].append(second_evidence)
    return dataset


def test_agent_uses_real_backend_tools_and_published_sqlite_data(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "agent-integration.db"))
    initialize()

    dataset = _published_fixture()
    preview = repository.preview(dataset)
    assert preview["valid"] is True
    repository.commit_import(preview["preview_id"], "integration-test")

    tools = build_default_registry(use_mock=False)
    assert set(tools.list_tools()) == {
        "search_knowledge",
        "get_entity",
        "get_evidence",
        "compare_entities",
        "recommend_entities",
    }
    assert tools.call("search_knowledge", {"query": "Demo A"}).data["items"] == []

    repository.publish("product-demo-a", "integration-test", "fixture review")
    repository.publish("product-demo-b", "integration-test", "fixture review")

    comparison = tools.call(
        "compare_entities",
        {
            "entity_ids": ["product-demo-a", "product-demo-b"],
            "dimensions": ["memory_capacity_gb", "power_consumption_w"],
        },
    )
    assert comparison.ok is True
    assert [cell["status"] for cell in comparison.data["rows"][0]["values"]] == [
        "available",
        "available",
    ]
    assert [cell["status"] for cell in comparison.data["rows"][1]["values"]] == [
        "missing",
        "missing",
    ]

    model = ScriptedModelClient(
        [
            {
                "task_type": "single_entity",
                "target_queries": ["示例产品 A"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "effective_constraints": {
                    "focus": ["memory_capacity_gb"],
                    "deployment_context": None,
                    "must_include_evidence": True,
                },
                "plan": [
                    {
                        "step_id": "plan-1",
                        "description": "检索已发布的示例产品 A",
                    }
                ],
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {
                    "query": "示例产品 A",
                    "entity_types": ["product"],
                    "limit": 5,
                },
                "input_summary": "检索示例产品 A",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "读取示例产品 A 的属性",
            },
            {"action": "finish", "reason": "实体与证据已取得"},
            {
                "summary": "示例产品 A 的已发布知识记录显存容量为 80 GB。",
                "sections": [
                    {
                        "title": "来源事实",
                        "content": "示例产品 A 的显存容量为 80 GB。",
                        "citation_ids": ["evidence-demo-001"],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(),
    )

    response = service.run({"query": "研究示例产品 A 的显存容量。"})
    dumped = response.model_dump(mode="json")
    assert_agent_response_contract(dumped)
    assert response.status == "completed"
    assert response.citations[0].evidence_id == "evidence-demo-001"
    assert response.citations[0].source_title == "Synthetic Contract Fixture"
    assert [step.tool_name for step in response.steps] == [
        "search_knowledge",
        "get_entity",
        "get_evidence",
    ]
    assert service.last_task_record is not None
    assert all(call["ok"] for call in service.last_task_record["tool_calls"])
    assert service.last_task_record["effective_constraints"]["focus"] == [
        "memory_capacity_gb"
    ]


def test_explicit_missing_entity_id_produces_failed_get_entity_step(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "missing-entity.db"))
    initialize()
    model = ScriptedModelClient(
        [
            {
                "task_type": "general_research",
                "target_queries": ["product-does-not-exist-zx9"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "effective_constraints": {
                    "focus": ["memory_capacity_gb"],
                    "deployment_context": None,
                    "must_include_evidence": True,
                },
                "plan": [
                    {
                        "step_id": "plan-1",
                        "description": "核查用户显式给出的实体 ID",
                    }
                ],
            },
            {"action": "finish", "reason": "实体核查失败，停止继续调用"},
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(),
    )

    response = service.run(
        {"query": "请查询实体 product-does-not-exist-zx9 的详情。"}
    )
    assert_agent_response_contract(response.model_dump(mode="json"))
    assert response.status == "failed"
    assert response.steps[0].tool_name == "get_entity"
    assert response.steps[0].status == "failed"
    assert response.steps[0].error is not None
    assert response.steps[0].error.code == "ENTITY_NOT_FOUND"
