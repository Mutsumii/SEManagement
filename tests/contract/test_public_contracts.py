"""Machine-contract regression. These tests read contracts/ directly."""

from __future__ import annotations

import subprocess
import sys

import pytest

from tests.support.contracts import is_valid, load_contract
from tests.support.paths import FROZEN_ERROR_CODES, ROOT

pytestmark = pytest.mark.contract

REQUIRED_PATHS = {
    "/api/v1/health",
    "/api/v1/research/run",
    "/api/v1/research/session/reset",
    "/api/v1/knowledge/entities",
    "/api/v1/knowledge/entities/{entity_id}",
    "/api/v1/evidence/{evidence_id}",
    "/api/v1/admin/import/preview",
    "/api/v1/admin/import/commit",
    "/api/v1/admin/entities/{entity_id}/publish",
    "/api/v1/admin/entities/{entity_id}/revise",
    "/api/v1/recommendations/run",
    "/api/v1/research/feedback",
    "/api/v1/research/session-preferences/{session_id}",
    "/api/v1/admin/data-sources",
    "/api/v1/admin/data-sources/{watch_id}/sync",
    "/api/v1/admin/ingestion-runs",
    "/api/v1/admin/ingestion-runs/{run_id}",
    "/api/v1/admin/knowledge-candidates",
    "/api/v1/admin/knowledge-candidates/{candidate_id}",
    "/api/v1/admin/knowledge-candidates/{candidate_id}/accept",
    "/api/v1/admin/knowledge-candidates/{candidate_id}/reject",
    "/api/v1/knowledge/entities/{entity_id}/relations",
    "/api/v1/admin/relations",
    "/api/v1/admin/relations/{relation_id}/publish",
    "/api/v1/knowledge/chunks",
}


def test_contract_validator_passes() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_contracts.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_openapi_surface_matches_frozen_paths() -> None:
    document = load_contract("openapi.json")
    assert document["openapi"] == "3.1.0"
    assert set(document["paths"]) == REQUIRED_PATHS
    assert document["servers"][0]["url"] == "http://127.0.0.1:8000"


def test_public_examples_match_their_schemas() -> None:
    assert is_valid(load_contract("examples/agent-request.json"), "agent-request.schema.json")
    assert is_valid(load_contract("examples/agent-response.json"), "agent-response.schema.json")
    assert is_valid(load_contract("examples/tool-success.json"), "tool-result.schema.json")
    assert is_valid(load_contract("examples/tool-error.json"), "tool-result.schema.json")


def test_frozen_error_codes_cover_the_tool_error_example() -> None:
    error = load_contract("examples/tool-error.json")["error"]
    assert error["code"] in FROZEN_ERROR_CODES
    assert "LLM_UNAVAILABLE" in FROZEN_ERROR_CODES
