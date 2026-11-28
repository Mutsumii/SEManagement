"""Dataset rules used by import, review and publish tests."""

from __future__ import annotations

import copy
import json

import pytest

from tests.support.contracts import is_valid
from tests.support.dataset_rules import import_policy_errors, semantic_errors, unverified_attribute_ids
from tests.support.paths import FIXTURES, ROOT

pytestmark = pytest.mark.contract


def dataset() -> dict:
    path = FIXTURES / "datasets" / "valid_pending.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_pending_sample_is_schema_valid_and_not_published() -> None:
    payload = dataset()
    assert is_valid(payload, "knowledge.schema.json")
    assert semantic_errors(payload) == []
    assert import_policy_errors(payload) == []
    assert unverified_attribute_ids(payload) == []
    assert payload["entities"][0]["status"] == "pending_review"


def test_invalid_entity_type_is_rejected() -> None:
    payload = dataset()
    payload["entities"][0]["entity_type"] = "company"
    assert not is_valid(payload, "knowledge.schema.json")


def test_missing_required_name_is_rejected() -> None:
    payload = dataset()
    del payload["entities"][0]["name"]
    assert not is_valid(payload, "knowledge.schema.json")


def test_value_type_mismatch_is_rejected() -> None:
    payload = dataset()
    payload["entities"][0]["attributes"][0]["value_type"] = "string"
    assert not is_valid(payload, "knowledge.schema.json")


def test_comparison_key_must_match_key() -> None:
    payload = dataset()
    payload["entities"][0]["attributes"][0]["comparison_key"] = "memory_bandwidth_tb_s"
    assert is_valid(payload, "knowledge.schema.json")
    assert semantic_errors(payload)


def test_dangling_source_is_reported() -> None:
    payload = dataset()
    payload["evidence"][0]["source_id"] = "source-missing"
    assert any("来源" in item for item in semantic_errors(payload))


def test_duplicate_entity_is_reported() -> None:
    payload = dataset()
    payload["entities"].append(copy.deepcopy(payload["entities"][0]))
    assert any("entity_id" in item for item in semantic_errors(payload))


def test_published_status_in_a_new_import_is_policy_failure() -> None:
    payload = dataset()
    payload["entities"][0]["status"] = "published"
    assert import_policy_errors(payload)


def test_attribute_without_evidence_is_unverified() -> None:
    payload = dataset()
    payload["entities"][0]["attributes"][0]["evidence_ids"] = []
    assert unverified_attribute_ids(payload) == ["attribute-demo-001"]


def test_midterm_poc_dataset_is_valid_and_pending_review() -> None:
    payload = json.loads(
        (ROOT / "data" / "seed" / "poc" / "midterm-poc-dataset.json").read_text(
            encoding="utf-8"
        )
    )
    assert is_valid(payload, "knowledge.schema.json")
    assert semantic_errors(payload) == []
    assert import_policy_errors(payload) == []
    assert unverified_attribute_ids(payload) == []
    assert len(payload["entities"]) >= 60
    assert len(payload["sources"]) >= 50
    assert len(payload["evidence"]) >= 60
    assert {entity["status"] for entity in payload["entities"]} == {"pending_review"}
