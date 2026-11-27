"""Contract schema round-trip and negative invariant tests for Member 3 models."""
from __future__ import annotations

import json
import pytest
from pydantic import ValidationError

from app.agent.config import (
    MAX_LLM_RETRIES,
    MAX_LLM_TIMEOUT_SECONDS,
    MAX_RESEARCH_TIMEOUT_SECONDS,
    MAX_TOOL_CALLS,
    MAX_TOOL_TIMEOUT_SECONDS,
    AgentConfig,
)
from app.agent.schemas import (
    AgentRequest,
    AgentResponse,
    CompareEntitiesInput,
    GetEntityInput,
    GetEvidenceInput,
    SearchKnowledgeInput,
    ToolResult,
)

from .conftest import (
    CONTRACTS_DIR,
    assert_agent_response_contract,
    assert_valid_against_contract,
)


def test_public_contract_examples_roundtrip() -> None:
    req_raw = json.loads((CONTRACTS_DIR / "examples/agent-request.json").read_text("utf-8"))
    req = AgentRequest.model_validate(req_raw)
    assert_valid_against_contract(req.model_dump(mode="json"), "agent-request.schema.json")

    resp_raw = json.loads((CONTRACTS_DIR / "examples/agent-response.json").read_text("utf-8"))
    resp = AgentResponse.model_validate(resp_raw)
    assert_agent_response_contract(resp.model_dump(mode="json"))

    ok_tool_raw = json.loads((CONTRACTS_DIR / "examples/tool-success.json").read_text("utf-8"))
    ok_tool = ToolResult.model_validate(ok_tool_raw)
    assert_valid_against_contract(ok_tool.model_dump(mode="json"), "tool-result.schema.json")

    err_tool_raw = json.loads((CONTRACTS_DIR / "examples/tool-error.json").read_text("utf-8"))
    err_tool = ToolResult.model_validate(err_tool_raw)
    assert_valid_against_contract(err_tool.model_dump(mode="json"), "tool-result.schema.json")


def test_agent_request_rejects_unknown_constraints_and_empty_query() -> None:
    with pytest.raises(ValidationError):
        AgentRequest.model_validate({"query": ""})

    with pytest.raises(ValidationError):
        AgentRequest.model_validate({"query": "test", "constraints": {"unknown_key": 1}})


def test_agent_response_enforces_error_and_citation_invariants() -> None:
    # failed with error=None must fail
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(
            {
                "task_id": "task-1",
                "status": "failed",
                "query": "q",
                "summary": "s",
                "plan": [],
                "steps": [],
                "sections": [],
                "comparison": {"columns": [], "rows": []},
                "citations": [],
                "missing_information": [],
                "warnings": [],
                "error": None,
            }
        )

    # completed with non-null error must fail
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(
            {
                "task_id": "task-2",
                "status": "completed",
                "query": "q",
                "summary": "s",
                "plan": [],
                "steps": [],
                "sections": [],
                "comparison": {"columns": [], "rows": []},
                "citations": [],
                "missing_information": [],
                "warnings": [],
                "error": {"code": "INTERNAL_ERROR", "message": "x", "retryable": False},
            }
        )

    # dangling citation_id in section must fail
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(
            {
                "task_id": "task-3",
                "status": "completed",
                "query": "q",
                "summary": "s",
                "plan": [],
                "steps": [],
                "sections": [
                    {"title": "T", "content": "C", "citation_ids": ["evidence-missing"]}
                ],
                "comparison": {"columns": [], "rows": []},
                "citations": [],
                "missing_information": [],
                "warnings": [],
                "error": None,
            }
        )


def test_tool_input_and_result_contract_validation() -> None:
    assert_valid_against_contract(
        SearchKnowledgeInput(query="H100", entity_types=["product"], limit=5).model_dump(
            mode="json"
        ),
        "tools/search-knowledge.schema.json",
    )
    assert_valid_against_contract(
        GetEntityInput(entity_id="product-demo-a").model_dump(mode="json"),
        "tools/get-entity.schema.json",
    )
    assert_valid_against_contract(
        GetEvidenceInput(evidence_ids=["evidence-demo-001"]).model_dump(mode="json"),
        "tools/get-evidence.schema.json",
    )
    assert_valid_against_contract(
        CompareEntitiesInput(
            entity_ids=["product-demo-a", "product-demo-b"],
            dimensions=["memory_capacity_gb", "interconnect"],
        ).model_dump(mode="json"),
        "tools/compare-entities.schema.json",
    )

    with pytest.raises(ValidationError):
        CompareEntitiesInput(entity_ids=["only-one"], dimensions=["memory_capacity_gb"])

    with pytest.raises(ValidationError):
        ToolResult.model_validate(
            {
                "ok": False,
                "tool_name": "get_entity",
                "data": {"wrong": 1},
                "evidence_ids": [],
                "missing_fields": [],
                "warnings": [],
                "error": {"code": "ENTITY_NOT_FOUND", "message": "no", "retryable": False},
            }
        )


def test_config_enforces_frozen_contract_ceilings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "999")
    monkeypatch.setenv("LLM_MAX_RETRIES", "5")
    monkeypatch.setenv("TOOL_TIMEOUT_SECONDS", "100")
    monkeypatch.setenv("RESEARCH_TIMEOUT_SECONDS", "9999")

    cfg = AgentConfig.from_env()
    assert cfg.llm_timeout_seconds == MAX_LLM_TIMEOUT_SECONDS
    assert cfg.llm_max_retries == MAX_LLM_RETRIES
    assert cfg.tool_timeout_seconds == MAX_TOOL_TIMEOUT_SECONDS
    assert cfg.research_timeout_seconds == MAX_RESEARCH_TIMEOUT_SECONDS
    assert cfg.max_tool_calls == MAX_TOOL_CALLS

    with pytest.raises(ValueError):
        AgentConfig(max_tool_calls=9)
