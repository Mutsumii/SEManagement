"""Shared contract-validation helpers and deterministic test doubles for Agent tests."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
CONTRACTS_DIR = REPO_ROOT / "contracts"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _build_contract_registry() -> tuple[dict[str, dict[str, Any]], Registry]:
    schema_files = [
        "knowledge.schema.json",
        "tool-result.schema.json",
        "agent-request.schema.json",
        "agent-response.schema.json",
        "tools/search-knowledge.schema.json",
        "tools/get-entity.schema.json",
        "tools/get-evidence.schema.json",
        "tools/compare-entities.schema.json",
        "tools/search-knowledge.result.schema.json",
        "tools/get-entity.result.schema.json",
        "tools/get-evidence.result.schema.json",
        "tools/compare-entities.result.schema.json",
    ]
    loaded: dict[str, dict[str, Any]] = {}
    reg = Registry()
    for rel in schema_files:
        data = json.loads((CONTRACTS_DIR / rel).read_text(encoding="utf-8"))
        loaded[rel] = data
        if data.get("$id"):
            reg = reg.with_resource(data["$id"], Resource.from_contents(data))
    return loaded, reg


SCHEMAS, CONTRACT_REGISTRY = _build_contract_registry()


def assert_valid_against_contract(instance: dict[str, Any], schema_rel: str) -> None:
    """Validate a JSON-serializable dict against the frozen JSON Schema in contracts/."""
    schema = SCHEMAS[schema_rel]
    validator = Draft202012Validator(
        schema, registry=CONTRACT_REGISTRY, format_checker=FormatChecker()
    )
    validator.validate(instance)


def assert_agent_response_contract(resp_dict: dict[str, Any]) -> None:
    """Validate both JSON Schema and cross-field reference rules (mirroring validate_contracts.py)."""
    assert_valid_against_contract(resp_dict, "agent-response.schema.json")

    citation_ids = [c["evidence_id"] for c in resp_dict["citations"]]
    citation_set = set(citation_ids)
    assert len(citation_ids) == len(citation_set), "Duplicate evidence_id in citations"

    for section in resp_dict["sections"]:
        for eid in section["citation_ids"]:
            assert eid in citation_set, f"Dangling section citation_id: {eid}"

    column_ids = {c["entity_id"] for c in resp_dict["comparison"]["columns"]}
    for row in resp_dict["comparison"]["rows"]:
        for cell in row["values"]:
            assert (
                cell["entity_id"] in column_ids
            ), f"Comparison entity {cell['entity_id']} missing from columns"
            if cell["status"] == "missing":
                assert cell["value"] is None, "Missing comparison cell must have value=None"
                assert cell["evidence_ids"] == []
            for eid in cell["evidence_ids"]:
                assert eid in citation_set, f"Dangling comparison evidence_id: {eid}"


class ScriptedModelClient:
    """Deterministic fake ModelClient for repeatable unit/workflow tests."""

    def __init__(
        self,
        responses: list[dict[str, Any] | Exception],
        *,
        configured: bool = True,
    ) -> None:
        self._responses = list(responses)
        self._configured = configured
        self.calls: list[dict[str, Any]] = []

    def is_configured(self) -> bool:
        return self._configured

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "temperature": temperature,
                "timeout_seconds": timeout_seconds,
            }
        )
        if not self._responses:
            raise AssertionError(
                f"ScriptedModelClient exhausted after {len(self.calls)} calls"
            )
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt
