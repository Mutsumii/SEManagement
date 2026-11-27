"""End-to-end catalog and live flow checks."""

from __future__ import annotations

import json

import pytest

from tests.support.contracts import load_contract
from tests.support.http_api import post_json, probe_health
from tests.support.paths import FIXTURES
from tests.support.response_rules import check_agent_response


def catalog() -> list[dict]:
    return json.loads((FIXTURES / "e2e_cases.json").read_text(encoding="utf-8"))


def test_e2e_catalog_covers_three_acceptance_flows() -> None:
    cases = catalog()
    assert [item["case_id"] for item in cases] == ["E2E-A", "E2E-B", "E2E-C"]
    assert [item["flow"] for item in cases] == ["A", "B", "C"]
    for item in cases:
        assert item["steps"]
        assert item["expected"]
        assert item["related_task_ids"]


@pytest.mark.live
def test_live_research_example_matches_response_rules() -> None:
    reachable, detail, _body = probe_health()
    if not reachable:
        pytest.skip(f"BLOCKED: {detail}")
    status, body = post_json(
        "/api/v1/research/run",
        load_contract("examples/agent-request.json"),
        timeout=185,
    )
    assert status == 200, body
    assert isinstance(body, dict)
    assert check_agent_response(body) == []


@pytest.mark.live
def test_live_import_preview_rejects_unknown_entity_type() -> None:
    reachable, detail, _body = probe_health()
    if not reachable:
        pytest.skip(f"BLOCKED: {detail}")
    payload = json.loads((FIXTURES / "datasets" / "valid_pending.json").read_text(encoding="utf-8"))
    payload["entities"][0]["entity_type"] = "company"
    status, body = post_json("/api/v1/admin/import/preview", {"dataset": payload}, timeout=30)
    # Section 5.7 defines validation failures as a preview result, not a REST error.
    # The UI needs valid/errors so it can show the rejected record and allow correction.
    assert status == 200, body
    assert isinstance(body, dict)
    assert body["ok"] is True
    assert body["data"]["valid"] is False
    assert body["data"]["errors"]
    assert body["request_id"]
