"""Live fixed-task deterministic judge checks."""

from __future__ import annotations

from evaluation.scripts.run_agent_tasks import judge
from tests.support.contracts import load_contract
from tests.support.task_assertions import _entity_matches
from tests.support.tasks import load_tasks


def _task(case_id: str) -> dict:
    return next(task for task in load_tasks() if task["case_id"] == case_id)


def test_judge_rejects_missing_expected_tool() -> None:
    body = load_contract("examples/agent-response.json")
    status, errors = judge(_task("B-04"), 200, body, llm_configured=True)
    assert status == "FAIL"
    assert any("get_evidence" in error for error in errors)


def test_judge_requires_failed_entity_lookup_for_d04() -> None:
    body = load_contract("examples/agent-response.json")
    status, errors = judge(_task("D-04"), 200, body, llm_configured=True)
    assert status == "FAIL"
    assert any("get_entity" in error for error in errors)


def test_normalized_unknown_entity_id_matches_original_name() -> None:
    assert _entity_matches(
        "product-g02-unknown-gpu-zx9",
        "G02-UNKNOWN-GPU-ZX9",
    )
    assert not _entity_matches("product-other", "G02-UNKNOWN-GPU-ZX9")
