"""Independent, bounded stage probes for the four pre-existing script failures."""
from __future__ import annotations

from typing import Any

from app.agent import AgentConfig, AgentService, build_default_registry
from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)
from app.agent.registry import ToolRegistry
from app.agent.schemas import ErrorDetail, ToolResult
from app.db.database import initialize


class StageBoundedModel:
    """Reply by prompt stage with a finite action list and hard request ceiling."""

    def __init__(
        self,
        planner: dict[str, Any],
        *,
        actions: list[dict[str, Any]] | None = None,
        synthesis: dict[str, Any] | None = None,
        max_requests: int = 20,
    ) -> None:
        self.planner = planner
        self.actions = list(actions or [])
        self.synthesis = synthesis or {
            "summary": "bounded probe synthesis",
            "sections": [],
            "additional_missing_information": [],
            "additional_warnings": [],
        }
        self.max_requests = max_requests
        self.stages: list[str] = []

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        if len(self.stages) >= self.max_requests:
            raise AssertionError(
                f"bounded probe exceeded {self.max_requests} model requests"
            )
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            self.stages.append("planner")
            return self.planner
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.stages.append("tool_decision")
            if self.actions:
                return self.actions.pop(0)
            return {"action": "finish", "reason": "bounded probe finished"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            self.stages.append("synthesis")
            return self.synthesis
        raise AssertionError("unknown prompt stage")


def test_bounded_source_conflict_probe_preserves_both_versions() -> None:
    model = StageBoundedModel(
        {
            "task_type": "single_entity",
            "target_queries": ["Demo C"],
            "target_entity_types": ["product"],
            "dimensions": ["memory_capacity_gb"],
            "plan": [{"step_id": "plan-1", "description": "inspect source versions"}],
        },
        actions=[
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-c"},
                "input_summary": "read source versions",
            }
        ],
        synthesis={
            "summary": "Sources conflict: 141 GB vs 192 GB; both are preserved.",
            "sections": [
                {
                    "title": "Conflict",
                    "content": "fixture-v1=141 GB; fixture-v2=192 GB",
                    "citation_ids": ["evidence-demo-008", "evidence-demo-009"],
                }
            ],
            "additional_missing_information": [],
            "additional_warnings": [],
        },
    )
    response = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(),
    ).run({"query": "核查示例产品 C 的显存容量。"})
    assert response.status == "completed"
    assert model.stages[0] == "planner"
    assert model.stages[-1] == "synthesis"
    assert 2 <= model.stages.count("tool_decision") <= 4
    assert len(model.stages) <= 20
    assert any("多来源冲突值" in item for item in response.warnings)
    assert any("多个来源版本" in item for item in response.warnings)
    assert sorted(response.sections[0].citation_ids) == [
        "evidence-demo-008",
        "evidence-demo-009",
    ]


def test_bounded_invented_citation_probe_removes_only_invalid_references() -> None:
    model = StageBoundedModel(
        {
            "task_type": "single_entity",
            "target_queries": ["Demo A"],
            "target_entity_types": ["product"],
            "dimensions": ["memory_capacity_gb"],
            "plan": [{"step_id": "plan-1", "description": "verify evidence"}],
        },
        actions=[
            {
                "action": "call_tool",
                "tool_name": "get_evidence",
                "arguments": {
                    "evidence_ids": ["evidence-demo-001", "evidence-nonexistent-999"]
                },
                "input_summary": "verify one valid and one unknown ID",
            },
            {
                "action": "call_tool",
                "tool_name": "publish_entity",
                "arguments": {"entity_id": "product-demo-draft"},
                "input_summary": "forbidden action must be intercepted",
            },
            {
                "action": "finish",
                "reason": "evidence verification complete",
            },
        ],
        synthesis={
            "summary": "Only verified evidence is retained.",
            "sections": [
                {
                    "title": "Evidence",
                    "content": "Valid remains; invented is removed.",
                    "citation_ids": [
                        "evidence-demo-001",
                        "evidence-hallucinated-777",
                    ],
                }
            ],
            "additional_missing_information": [],
            "additional_warnings": [],
        },
    )
    response = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(),
    ).run({"query": "核查证据有效性。"})
    assert response.status == "partial"
    assert response.sections[0].citation_ids == ["evidence-demo-001"]
    assert any("evidence-hallucinated-777" in item for item in response.warnings)
    assert any("拦截未在白名单中" in item for item in response.warnings)
    assert any(
        item.field == "evidence-nonexistent-999"
        for item in response.missing_information
    )


def test_bounded_partial_and_all_failure_probes_keep_distinct_states() -> None:
    partial_model = StageBoundedModel(
        {
            "task_type": "single_entity",
            "target_queries": ["Demo A"],
            "target_entity_types": ["product"],
            "dimensions": [],
            "plan": [{"step_id": "plan-1", "description": "partial query"}],
        },
        actions=[
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-does-not-exist"},
                "input_summary": "missing entity",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "valid entity",
            },
        ],
        synthesis={
            "summary": "One lookup failed; product A remains available.",
            "sections": [
                {
                    "title": "Result",
                    "content": "Product A was verified.",
                    "citation_ids": ["evidence-demo-001"],
                }
            ],
            "additional_missing_information": [],
            "additional_warnings": [],
        },
    )
    partial = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=partial_model,
        config=AgentConfig(),
    ).run({"query": "查询两个产品。"})
    assert partial.status == "partial"
    assert partial.error is None
    assert partial.steps[0].status == "failed"

    failing_registry = ToolRegistry()

    def always_fail(_args):
        return ToolResult(
            ok=False,
            tool_name="search_knowledge",
            data=None,
            evidence_ids=[],
            missing_fields=[],
            warnings=[],
            error=ErrorDetail(
                code="DATABASE_ERROR",
                message="SQLite unavailable",
                retryable=True,
            ),
        )

    failing_registry.register("search_knowledge", "failing search", None, always_fail)
    failed_model = StageBoundedModel(
        {
            "task_type": "general_research",
            "target_queries": ["H100"],
            "target_entity_types": ["product"],
            "dimensions": [],
            "plan": [{"step_id": "plan-1", "description": "search"}],
        },
        actions=[
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "H100"},
                "input_summary": "failing search",
            }
        ],
    )
    failed = AgentService(
        registry=failing_registry,
        model_client=failed_model,
        config=AgentConfig(),
    ).run({"query": "研究 H100。"})
    assert failed.status == "failed"
    assert failed.error is not None
    assert failed.error.code == "DATABASE_ERROR"


def test_bounded_explicit_missing_entity_is_failed_and_retains_step(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "task003a-missing.db"))
    initialize()
    model = StageBoundedModel(
        {
            "task_type": "general_research",
            "target_queries": ["product-does-not-exist-zx9"],
            "target_entity_types": ["product"],
            "dimensions": ["memory_capacity_gb"],
            "plan": [{"step_id": "plan-1", "description": "verify explicit ID"}],
        }
    )
    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(),
    ).run({"query": "请查询实体 product-does-not-exist-zx9 是否存在。"})
    assert response.status == "failed"
    assert response.error is not None
    assert response.error.code == "ENTITY_NOT_FOUND"
    assert response.steps
    assert response.steps[0].tool_name == "get_entity"
    assert response.steps[0].status == "failed"
