"""TASK-016 published direct-entity evidence visibility and lifecycle probes."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.agent.registry import build_default_registry
from app.db.database import connect, initialize
from app.db.repositories import knowledge as repo
from app.services.maintenance import archive_entities


ROOT = Path(__file__).resolve().parents[2]
PENDING_FIXTURE = ROOT / "tests" / "fixtures" / "datasets" / "valid_pending.json"


def _direct_dataset(*, include_attribute_entity: bool = False) -> dict:
    now = "2026-12-27T00:00:00Z"
    dataset = {
        "dataset_version": "1.0",
        "entities": [
            {
                "entity_id": "industry-direct-evidence",
                "entity_type": "industry",
                "name": "Direct Evidence Industry",
                "normalized_name": "direct evidence industry",
                "aliases": [],
                "category": "AI compute",
                "description": "Entity whose evidence is direct, not attribute-level.",
                "attributes": [],
                "status": "pending_review",
                "version": 1,
                "created_at": now,
                "updated_at": now,
            }
        ],
        "sources": [
            {
                "source_id": "source-direct-old",
                "title": "Direct Entity Source",
                "publisher": "G02 Test",
                "url": "https://example.invalid/direct",
                "source_type": "other",
                "published_at": None,
                "accessed_at": now,
                "source_version": "direct-v1",
                "notes": "Synthetic direct evidence fixture",
            }
        ],
        "evidence": [
            {
                "evidence_id": "evidence-direct-old",
                "source_id": "source-direct-old",
                "entity_id": "industry-direct-evidence",
                "attribute_id": None,
                "locator": "section:scope",
                "quote": "The industry covers accelerated compute and model deployment.",
                "captured_at": now,
                "source_version": "direct-v1",
                "notes": "Synthetic direct evidence fixture",
            }
        ],
    }
    if include_attribute_entity:
        pending = json.loads(PENDING_FIXTURE.read_text(encoding="utf-8"))
        dataset["entities"].extend(pending["entities"])
        dataset["sources"].extend(pending["sources"])
        dataset["evidence"].extend(pending["evidence"])
    return dataset


def _publish_dataset(dataset: dict, entity_ids: list[str]) -> None:
    preview = repo.preview(dataset)
    assert preview["valid"] is True, preview["errors"]
    repo.commit_import(preview["preview_id"], "task016-test")
    for entity_id in entity_ids:
        repo.publish(entity_id, "task016-test", "fixture publication")


def test_direct_and_attribute_evidence_are_both_visible_through_public_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "direct-evidence.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    initialize(db_path)
    _publish_dataset(
        _direct_dataset(include_attribute_entity=True),
        ["industry-direct-evidence", "product-demo-a"],
    )

    registry = build_default_registry(use_mock=False)
    direct_entity = registry.call(
        "get_entity",
        {"entity_id": "industry-direct-evidence"},
    )
    assert direct_entity.ok is True
    assert direct_entity.data["attributes"] == []
    assert direct_entity.evidence_ids == ["evidence-direct-old"]

    direct_evidence = registry.call(
        "get_evidence",
        {"evidence_ids": ["evidence-direct-old"]},
    )
    assert direct_evidence.ok is True
    assert direct_evidence.data["items"][0]["locator"] == "section:scope"

    attribute_entity = registry.call(
        "get_entity",
        {"entity_id": "product-demo-a"},
    )
    assert "evidence-demo-001" in attribute_entity.evidence_ids

    search = registry.call(
        "search_knowledge",
        {
            "query": "Direct Evidence Industry",
            "entity_types": ["industry"],
            "limit": 10,
        },
    )
    assert search.ok is True
    matched = next(
        item
        for item in search.data["items"]
        if item["entity_id"] == "industry-direct-evidence"
    )
    assert matched["evidence_ids"] == ["evidence-direct-old"]


def test_pending_direct_evidence_is_hidden_until_publish_and_archive_removes_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "direct-lifecycle.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    initialize(db_path)
    _publish_dataset(_direct_dataset(), ["industry-direct-evidence"])

    with connect(write=True) as conn:
        old = json.loads(
            conn.execute(
                "SELECT payload FROM published_snapshots WHERE entity_id=?",
                ("industry-direct-evidence",),
            ).fetchone()["payload"]
        )
        staged = copy.deepcopy(old)
        staged["status"] = "pending_review"
        staged["version"] = 2
        staged["updated_at"] = "2026-12-27T00:01:00Z"
        conn.execute(
            "UPDATE entities SET status='pending_review',version=2,payload=? WHERE entity_id=?",
            (json.dumps(staged, ensure_ascii=False, sort_keys=True), "industry-direct-evidence"),
        )
        conn.execute(
            "INSERT INTO sources VALUES (?,?)",
            (
                "source-direct-new",
                json.dumps(
                    {
                        "source_id": "source-direct-new",
                        "title": "New Direct Entity Source",
                        "publisher": "G02 Test",
                        "url": "https://example.invalid/direct-v2",
                        "source_type": "other",
                        "published_at": None,
                        "accessed_at": "2026-12-27T00:01:00Z",
                        "source_version": "direct-v2",
                        "notes": "Synthetic pending direct fixture",
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            ),
        )
        conn.execute(
            "INSERT INTO evidence VALUES (?,?,?,?,?)",
            (
                "evidence-direct-new",
                "source-direct-new",
                "industry-direct-evidence",
                None,
                json.dumps(
                    {
                        "evidence_id": "evidence-direct-new",
                        "source_id": "source-direct-new",
                        "entity_id": "industry-direct-evidence",
                        "attribute_id": None,
                        "locator": "section:new-scope",
                        "quote": "Unreviewed v2 claim must stay hidden.",
                        "captured_at": "2026-12-27T00:01:00Z",
                        "source_version": "direct-v2",
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            ),
        )

    with connect() as conn:
        visible = repo.entity(conn, "industry-direct-evidence")
        assert visible["version"] == 1
        assert repo.entity_evidence(conn, "industry-direct-evidence") == [
            "evidence-direct-old"
        ]
        assert repo.evidence(conn, "evidence-direct-old") is not None
        assert repo.evidence(conn, "evidence-direct-new") is None
        assert repo.evidence(conn, "evidence-does-not-exist") is None

    repo.publish(
        "industry-direct-evidence",
        "task016-reviewer",
        "reviewed v2 direct evidence",
    )
    with connect() as conn:
        visible = repo.entity(conn, "industry-direct-evidence")
        assert visible["version"] == 2
        assert repo.entity_evidence(conn, "industry-direct-evidence") == [
            "evidence-direct-new",
            "evidence-direct-old",
        ]
        assert repo.evidence(conn, "evidence-direct-new") is not None

    archive_entities(
        ["industry-direct-evidence"],
        actor="task016-reviewer",
        note="archive direct evidence probe",
    )
    registry = build_default_registry(use_mock=False)
    archived = registry.call(
        "get_entity",
        {"entity_id": "industry-direct-evidence"},
    )
    assert archived.ok is False
    assert archived.error.code == "ENTITY_NOT_FOUND"
    assert registry.call(
        "get_evidence",
        {"evidence_ids": ["evidence-direct-old"]},
    ).missing_fields == ["evidence-direct-old"]


def test_one_time_upgrade_binds_legacy_published_direct_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "direct-legacy.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    initialize(db_path)
    _publish_dataset(_direct_dataset(), ["industry-direct-evidence"])
    with connect(write=True) as conn:
        conn.execute("DROP TABLE published_entity_evidence")

    initialize(db_path)
    with connect() as conn:
        assert repo.entity_evidence(conn, "industry-direct-evidence") == [
            "evidence-direct-old"
        ]
        assert repo.evidence(conn, "evidence-direct-old") is not None
