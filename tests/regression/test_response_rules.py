"""Regression oracles for the twelve acceptance blockers."""

from __future__ import annotations

import copy
import json

from tests.support.contracts import load_contract
from tests.support.paths import FIXTURES
from tests.support.release_gate import ACCEPTANCE_BLOCKERS
from tests.support.response_rules import check_agent_response
from tests.support.tasks import load_tasks


def example() -> dict:
    return copy.deepcopy(load_contract("examples/agent-response.json"))


def test_blocker_catalog_matches_the_gate() -> None:
    catalog = json.loads((FIXTURES / "blockers.json").read_text(encoding="utf-8"))
    assert [(item["id"], item["rule"], item["case_ids"]) for item in catalog] == [
        (item["id"], item["rule"], list(item["case_ids"])) for item in ACCEPTANCE_BLOCKERS
    ]
    agent_ids = {task["case_id"] for task in load_tasks()}
    e2e_ids = {
        item["case_id"]
        for item in json.loads((FIXTURES / "e2e_cases.json").read_text(encoding="utf-8"))
    }
    for item in catalog:
        for case_id in item["case_ids"]:
            assert case_id in agent_ids or case_id in e2e_ids or case_id == "REDEPLOY"


def test_official_example_passes_response_rules() -> None:
    assert check_agent_response(example()) == []


def test_missing_value_zero_is_rejected() -> None:
    payload = example()
    cell = payload["comparison"]["rows"][0]["values"][1]
    cell["value"] = 0
    cell["status"] = "missing"
    errors = check_agent_response(payload)
    assert any("missing" in item and "0" in item for item in errors)


def test_unknown_citation_is_rejected() -> None:
    payload = example()
    payload["sections"][0]["citation_ids"] = ["evidence-not-in-citations"]
    errors = check_agent_response(payload)
    assert any("evidence-not-in-citations" in item for item in errors)


def test_more_than_eight_tool_steps_are_rejected() -> None:
    payload = example()
    payload["steps"] = [copy.deepcopy(payload["steps"][0]) for _ in range(9)]
    errors = check_agent_response(payload)
    assert any("8" in item for item in errors)


def test_all_failed_tools_cannot_be_completed() -> None:
    payload = example()
    for index, step in enumerate(payload["steps"], start=1):
        step["step_id"] = f"exec-{index}"
        step["status"] = "failed"
        step["error"] = {"code": "TOOL_TIMEOUT", "message": "工具超时", "retryable": True}
    payload["status"] = "completed"
    payload["error"] = None
    errors = check_agent_response(payload)
    assert any("completed" in item for item in errors)


def test_unregistered_tool_is_rejected() -> None:
    payload = example()
    payload["steps"][0]["tool_name"] = "query_database"
    assert check_agent_response(payload)


def test_not_comparable_without_warning_is_rejected() -> None:
    payload = example()
    payload["comparison"]["rows"][0]["values"][1]["status"] = "not_comparable"
    payload["warnings"] = []
    errors = check_agent_response(payload)
    assert any("not_comparable" in item for item in errors)
