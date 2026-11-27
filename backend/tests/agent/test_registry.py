"""Tests for ToolRegistry whitelist, validation, timeout, budget, and Member 4 interop."""
from __future__ import annotations

import time
from pydantic import BaseModel
import pytest

from app.agent.registry import (
    ToolNotAllowedError,
    ToolRegistry,
    build_default_registry,
)
from app.agent.schemas import GetEntityInput

from .conftest import assert_valid_against_contract


def test_registry_enforces_whitelist_and_sync_handlers() -> None:
    reg = ToolRegistry()

    with pytest.raises(ToolNotAllowedError):
        reg.register("delete_entity", "forbidden write tool", None, lambda x: x)

    async def async_handler(args: GetEntityInput):  # pragma: no cover
        return {}

    with pytest.raises(TypeError):
        reg.register("get_entity", "async forbidden", GetEntityInput, async_handler)

    with pytest.raises(ToolNotAllowedError):
        reg.call("raw_sql_query", {"sql": "SELECT 1"})


def test_registry_validates_params_and_records_logs() -> None:
    reg = build_default_registry(use_mock=True)
    assert reg.list_tools() == [
        "search_knowledge",
        "get_entity",
        "get_evidence",
        "compare_entities",
    ]

    # Valid call
    ok_res = reg.call("search_knowledge", {"query": "Demo A", "limit": 5})
    assert ok_res.ok is True
    assert_valid_against_contract(ok_res.model_dump(mode="json"), "tool-result.schema.json")
    assert len(ok_res.data["items"]) >= 1

    # Unpublished draft entity MUST NOT be returned
    draft_search = reg.call("search_knowledge", {"query": "Draft GPU"})
    assert draft_search.ok is True
    assert all(
        item["entity_id"] != "product-demo-draft" for item in draft_search.data["items"]
    )
    draft_get = reg.call("get_entity", {"entity_id": "product-demo-draft"})
    assert draft_get.ok is False
    assert draft_get.error is not None
    assert draft_get.error.code == "ENTITY_NOT_FOUND"

    # Invalid parameter caught by Pydantic
    bad_res = reg.call("compare_entities", {"entity_ids": ["only-one"], "dimensions": ["interconnect"]})
    assert bad_res.ok is False
    assert bad_res.data is None
    assert bad_res.error is not None
    assert bad_res.error.code == "VALIDATION_ERROR"
    assert_valid_against_contract(bad_res.model_dump(mode="json"), "tool-result.schema.json")
    assert len(reg.logs) == 4


def test_registry_timeout_returns_immediately_with_tool_timeout() -> None:
    def slow_handler(args: GetEntityInput):
        time.sleep(2.0)
        return {}

    reg = ToolRegistry(timeout_seconds=0.15)
    reg.register("get_entity", "slow test tool", GetEntityInput, slow_handler)

    t0 = time.monotonic()
    res = reg.call("get_entity", {"entity_id": "product-demo-a"})
    elapsed = time.monotonic() - t0

    assert elapsed < 1.0, f"Timeout blocked waiting for slow thread ({elapsed:.2f}s)"
    assert res.ok is False
    assert res.error is not None
    assert res.error.code == "TOOL_TIMEOUT"
    assert res.error.retryable is True
    assert_valid_against_contract(res.model_dump(mode="json"), "tool-result.schema.json")


def test_registry_budget_and_scoped_isolation() -> None:
    base_reg = build_default_registry(use_mock=True, max_calls=3)
    scoped_a = base_reg.scoped(max_calls=2)
    scoped_b = base_reg.scoped(max_calls=2)

    assert scoped_a.call("search_knowledge", {"query": "Demo"}).ok is True
    assert scoped_a.call("search_knowledge", {"query": "Demo"}).ok is True
    third = scoped_a.call("search_knowledge", {"query": "Demo"})
    assert third.ok is False
    assert third.error is not None
    assert third.error.code == "TOOL_BUDGET_EXCEEDED"

    # Separate scoped session still has full budget
    assert scoped_b.remaining_budget == 2
    assert scoped_b.call("search_knowledge", {"query": "Demo"}).ok is True


class _ExternalMember4GetEntityInput(BaseModel):
    entity_id: str


class _ExternalMember4ToolResult(BaseModel):
    ok: bool
    tool_name: str
    data: dict | None
    evidence_ids: list[str]
    missing_fields: list[str]
    warnings: list[str]
    error: dict | None


def test_registry_interoperates_with_external_member4_pydantic_models() -> None:
    """Simulates Member 4 defining their own Input/Output Pydantic classes in backend/app/schemas/."""
    received_types: list[type] = []

    def member4_get_entity(
        args: _ExternalMember4GetEntityInput,
    ) -> _ExternalMember4ToolResult:
        received_types.append(type(args))
        return _ExternalMember4ToolResult(
            ok=True,
            tool_name="get_entity",
            data={
                "entity_id": args.entity_id,
                "entity_type": "product",
                "name": "External Product",
                "normalized_name": "external product",
                "aliases": [],
                "category": "GPU",
                "description": "From Member 4",
                "status": "published",
                "version": 1,
                "attributes": [],
            },
            evidence_ids=[],
            missing_fields=[],
            warnings=[],
            error=None,
        )

    # 1. Auto-adaptation via module-level type annotation
    reg = build_default_registry(handlers={"get_entity": member4_get_entity})
    res = reg.call("get_entity", {"entity_id": "product-ext-1"})
    assert res.ok is True
    assert received_types == [_ExternalMember4GetEntityInput]
    assert res.data["name"] == "External Product"
    assert_valid_against_contract(res.model_dump(mode="json"), "tool-result.schema.json")

    # 2. Explicit input_model passed to register()
    reg2 = ToolRegistry()
    reg2.register("get_entity", "member4 tool", _ExternalMember4GetEntityInput, member4_get_entity)
    res2 = reg2.call("get_entity", {"entity_id": "product-ext-2"})
    assert res2.ok is True
    assert received_types == [_ExternalMember4GetEntityInput, _ExternalMember4GetEntityInput]


def test_registry_rejects_malformed_handler_output_and_exceptions() -> None:
    def broken_output_handler(args: GetEntityInput):
        # Violates contract: ok=True but data is invalid
        return {
            "ok": True,
            "tool_name": "get_entity",
            "data": {"invalid_field": 123},
            "evidence_ids": [],
            "missing_fields": [],
            "warnings": [],
            "error": None,
        }

    def crashing_handler(args):
        raise RuntimeError("db connection lost")

    reg = ToolRegistry()
    reg.register("get_entity", "bad output", GetEntityInput, broken_output_handler)
    reg.register("search_knowledge", "crash", None, crashing_handler)

    res1 = reg.call("get_entity", {"entity_id": "product-demo-a"})
    assert res1.ok is False
    assert res1.error is not None
    assert res1.error.code == "INTERNAL_ERROR"

    res2 = reg.call("search_knowledge", {"query": "H100"})
    assert res2.ok is False
    assert res2.error is not None
    assert res2.error.code == "INTERNAL_ERROR"
