"""TASK-013 verified string-attribute collection without contract changes."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.db.database import connect, initialize
from app.db.repositories import knowledge as repo
from app.services import ingestion
from app.services.material_collection import (
    AuthorizedSource,
    CollectionError,
    CollectionScope,
    CollectionService,
)


HTML = (
    "<html><head><title>Offline software stack fixture</title></head><body>"
    "<h1>Example Runtime</h1>"
    "<p>Example Runtime works with Framework A and Engine B.</p>"
    "<p>Example Runtime supports NVIDIA and AMD GPUs and runs on Kubernetes or locally.</p>"
    "</body></html>"
).encode("utf-8")


def _claim(
    *,
    value: str = "Framework A and Engine B",
    value_type: str = "string",
) -> dict:
    return {
        "entity_name": "Example Runtime",
        "entity_type": "technology",
        "metric_id": "software_ecosystem",
        "attribute_key": "software_ecosystem",
        "value": value,
        "value_type": value_type,
        "scope": "unknown",
        "primary_locator": "paragraph:1",
        "context_locators": ["paragraph:2"],
    }


def test_collected_string_attribute_is_exact_reviewed_and_visible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "task013-string.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    initialize(db_path)
    scope = CollectionScope(
        scope_id="task013-offline",
        sources=(
            AuthorizedSource(
                source_ref="offline-example-runtime",
                title="Example Runtime documentation",
                version="offline-v1",
                raw_html=HTML,
                url="https://example.invalid/runtime",
                accessed_at="2026-12-27T00:00:00Z",
            ),
        ),
    )
    service = CollectionService(scope, task_id="task013")
    captured = service.capture_material("offline-example-runtime")
    inspected = service.inspect_material(captured["snapshot_ref"], limit=10)
    assert next(
        item for item in inspected["items"] if item["locator"] == "paragraph:1"
    )["text"] == "Example Runtime works with Framework A and Engine B."

    with pytest.raises(CollectionError) as non_source:
        service.submit_candidate(
            captured["snapshot_ref"],
            [_claim(value="Framework C and Engine D")],
        )
    assert non_source.value.code == "VALUE_NOT_IN_SOURCE"

    submitted = service.submit_candidate(captured["snapshot_ref"], [_claim()])
    result = submitted["results"][0]
    assert result["structured"] is True
    candidate = ingestion.get_candidate(result["candidate_id"])
    entity = candidate["payload"]["entity"]
    evidence = candidate["payload"]["evidence"]
    assert entity["attributes"] == [
        {
            "attribute_id": "attr-example-runtime-software-ecosystem",
            "entity_id": "technology-example-runtime",
            "key": "software_ecosystem",
            "display_name": "软件生态",
            "value": "Framework A and Engine B",
            "normalized_value": None,
            "unit": None,
            "comparison_key": "software_ecosystem",
            "value_type": "string",
            "evidence_ids": [evidence["evidence_id"]],
            "notes": "scope=unknown; value_type=string; locator=paragraph:1",
        }
    ]
    assert evidence["locator"] == "paragraph:1; paragraph:2"
    assert evidence["quote"] == (
        "Example Runtime works with Framework A and Engine B. "
        "Example Runtime supports NVIDIA and AMD GPUs and runs on Kubernetes or locally."
    )
    with connect() as conn:
        assert repo.entity(conn, "technology-example-runtime") is None
        assert repo.evidence(conn, evidence["evidence_id"]) is None

    ingestion.accept_candidate(result["candidate_id"], "task013-reviewer")
    with pytest.raises(repo.KnowledgeError) as pending_context:
        repo.publish(
            "technology-example-runtime",
            "task013-reviewer",
            "must wait for context acceptance",
        )
    assert pending_context.value.code == "CONTEXT_REQUIREMENT_PENDING"
    for context_id in result["context_candidate_ids"]:
        ingestion.accept_candidate(context_id, "task013-reviewer")
    published = repo.publish(
        "technology-example-runtime",
        "task013-reviewer",
        "string attribute and locator reviewed",
    )
    assert published["attributes"][0]["value"] == "Framework A and Engine B"
    with connect() as conn:
        visible = repo.entity(conn, "technology-example-runtime")
        visible_evidence = repo.evidence(conn, evidence["evidence_id"])
    assert visible["attributes"][0]["value_type"] == "string"
    assert visible_evidence["source_version"] == "offline-v1"
