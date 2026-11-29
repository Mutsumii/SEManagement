"""Tool input and ToolResult checks against contracts/."""

from __future__ import annotations

import pytest

from tests.support.contracts import is_valid, load_contract

pytestmark = pytest.mark.contract

VALID_INPUTS = {
    "tools/search-knowledge.schema.json": {
        "query": "H100",
        "entity_types": ["product", "technology"],
        "limit": 10,
    },
    "tools/get-entity.schema.json": {"entity_id": "product-demo-a"},
    "tools/get-evidence.schema.json": {"evidence_ids": ["evidence-demo-001"]},
    "tools/compare-entities.schema.json": {
        "entity_ids": ["product-demo-a", "product-demo-b"],
        "dimensions": ["memory_capacity_gb"],
    },
    "tools/recommend-entities.schema.json": {
        "query": "推荐显存至少 80GB 的产品",
        "hard_constraints": [{
            "attribute_key": "memory_capacity_gb",
            "operator": "gte",
            "value": 80,
            "unit": "GB",
        }],
    },
}

INVALID_INPUTS = {
    "tools/search-knowledge.schema.json": {"query": ""},
    "tools/get-entity.schema.json": {},
    "tools/get-evidence.schema.json": {"evidence_ids": []},
    "tools/compare-entities.schema.json": {
        "entity_ids": ["product-demo-a"],
        "dimensions": ["memory_capacity_gb"],
    },
    "tools/recommend-entities.schema.json": {"query": "", "candidate_limit": 0},
}


@pytest.mark.parametrize("schema_name,payload", list(VALID_INPUTS.items()))
def test_valid_tool_inputs(schema_name: str, payload: dict) -> None:
    assert is_valid(payload, schema_name)


@pytest.mark.parametrize("schema_name,payload", list(INVALID_INPUTS.items()))
def test_invalid_tool_inputs(schema_name: str, payload: dict) -> None:
    assert not is_valid(payload, schema_name)


def test_search_limit_above_50_is_rejected() -> None:
    assert not is_valid({"query": "H100", "limit": 51}, "tools/search-knowledge.schema.json")


def test_success_and_error_examples() -> None:
    success = load_contract("examples/tool-success.json")
    failure = load_contract("examples/tool-error.json")
    assert success["ok"] is True and success["error"] is None
    assert failure["ok"] is False and failure["data"] is None
    assert failure["error"]["code"] == "ENTITY_NOT_FOUND"
    assert failure["error"]["retryable"] is False


def test_missing_comparison_cell_is_null_not_zero() -> None:
    success = load_contract("examples/tool-success.json")
    missing = [
        cell
        for row in success["data"]["rows"]
        for cell in row["values"]
        if cell["status"] == "missing"
    ]
    assert missing
    assert all(cell["value"] is None and cell["evidence_ids"] == [] for cell in missing)


def test_unregistered_tool_name_is_rejected() -> None:
    payload = load_contract("examples/tool-error.json")
    payload["tool_name"] = "drop_database"
    assert not is_valid(payload, "tool-result.schema.json")
