"""TASK-014 collection support for large official docs and spec tables."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.db.database import initialize
from app.db.database import connect
from app.db.repositories import knowledge as repo
from app.services.material_collection import (
    CollectionError,
    CollectionScope,
    CollectionService,
    AuthorizedSource,
    MAX_OFFLINE_SOURCE_BYTES,
)


SPEC_HTML = (
    "<html><head><title>Example GPU specification</title></head><body>"
    "<h1>Example GPU</h1>"
    "<table><thead><tr>"
    "<th></th><th>Example GPU PCIe</th><th>Example GPU SXM</th>"
    "</tr></thead><tbody>"
    "<tr><td>GPU Memory</td><td>48GB HBM</td><td>48GB HBM</td></tr>"
    "<tr><td>Memory Bandwidth</td><td>1,935 GB/s</td><td>2,039 GB/s</td></tr>"
    "<tr><td>Max Thermal Design Power (TDP)</td><td>300W</td><td>400W ***</td></tr>"
    "<tr><td>Interconnect</td>"
    "<td>NVIDIA<sup>®</sup> NVLink<sup>®</sup> Bridge: 600 GB/s **</td>"
    "<td>NVLink: 600 GB/s</td></tr>"
    "</tbody></table>"
    "<p class='description legal'>"
    "* With sparsity ** Bridge for two GPUs "
    "*** 400W TDP for standard configuration; custom solution supports up to 500W"
    "</p></body></html>"
).encode("utf-8")

VERTICAL_HTML = (
    "<html><head><title>NVIDIA Example GPU</title></head><body>"
    "<h1>NVIDIA Example GPU</h1><table><tbody>"
    "<tr><td>GPU Architecture</td><td>Example Architecture</td></tr>"
    "<tr><td>GPU Memory</td><td>48GB GDDR6 with ECC</td></tr>"
    "<tr><td>Memory Bandwidth</td><td>864GB/s</td></tr>"
    "<tr><td>Interconnect Interface</td><td>PCIe Gen4 x16: 64GB/s bidirectional</td></tr>"
    "<tr><td>NVLink Support</td><td>No</td></tr>"
    "</tbody></table></body></html>"
).encode("utf-8")


def _service(raw: bytes, tmp_path: Path, monkeypatch) -> CollectionService:
    db_path = tmp_path / "task014.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    initialize(db_path)
    return CollectionService(
        CollectionScope(
            scope_id="task014",
            sources=(
                AuthorizedSource(
                    source_ref="offline-spec",
                    title="NVIDIA Example GPU",
                    version="v1",
                    raw_html=raw,
                    url="https://example.invalid/spec",
                    accessed_at="2026-12-27T00:00:00Z",
                ),
            ),
        ),
        task_id="task014",
    )


def test_horizontal_spec_table_binds_registered_and_star_footnotes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(SPEC_HTML, tmp_path, monkeypatch)
    captured = service.capture_material("offline-spec")
    memory = next(
        item
        for item in service.inspect_material(
            captured["snapshot_ref"], query="48GB HBM", limit=20
        )["items"]
        if item.get("header") == "Example GPU PCIe"
    )
    bandwidth = next(
        item
        for item in service.inspect_material(
            captured["snapshot_ref"], query="1,935 GB/s", limit=20
        )["items"]
        if item.get("kind") == "cell" and item.get("text") == "1,935 GB/s"
    )
    power = next(
        item
        for item in service.inspect_material(
            captured["snapshot_ref"], query="400W", limit=20
        )["items"]
        if item.get("kind") == "cell" and "400W" in item.get("text", "")
    )
    interconnect = next(
        item
        for item in service.inspect_material(
            captured["snapshot_ref"], query="NVLink", limit=20
        )["items"]
        if item.get("kind") == "cell" and item.get("header") == "Example GPU PCIe"
    )
    assert memory["complete"] is True
    assert bandwidth["text"] == "1,935 GB/s"
    assert power["footnote_locators"] == ["footnote:1"]
    assert interconnect["footnote_locators"] == ["footnote:1"]
    assert interconnect["complete"] is True

    submitted = service.submit_candidate(
        captured["snapshot_ref"],
        [
            {
                "entity_name": "Example GPU PCIe",
                "entity_type": "product",
                "metric_id": "memory_bandwidth",
                "attribute_key": "memory_bandwidth_tb_s",
                "value": 1935,
                "unit": "GB/s",
                "scope": "single_device",
                "primary_locator": bandwidth["locator"],
                "context_locators": ["footnote:1"],
            },
            {
                "entity_name": "Example GPU SXM",
                "entity_type": "product",
                "metric_id": "device_power",
                "attribute_key": "power_consumption_w",
                "value": 400,
                "unit": "W",
                "scope": "single_device",
                "primary_locator": power["locator"],
                "context_locators": [],
            },
            {
                "entity_name": "Example GPU PCIe",
                "entity_type": "product",
                "metric_id": "interconnect",
                "attribute_key": "interconnect",
                "value": interconnect["text"],
                "value_type": "string",
                "scope": "single_device",
                "primary_locator": interconnect["locator"],
                "context_locators": [],
            },
        ],
    )
    assert [item["structured"] for item in submitted["results"]] == [
        True,
        True,
        True,
    ]
    bandwidth_entity = submitted["results"][0]["entity_id"]
    from app.services import ingestion

    bandwidth_candidate = ingestion.get_candidate(
        submitted["results"][0]["candidate_id"]
    )
    bandwidth_attribute = bandwidth_candidate["payload"]["entity"]["attributes"][0]
    assert bandwidth_attribute["value"] == 1.935
    assert bandwidth_attribute["unit"] == "TB/s"
    assert "source_value=1935" in bandwidth_attribute["notes"]
    assert "source_unit=GB/s" in bandwidth_attribute["notes"]
    assert bandwidth_entity == "product-example-gpu-pcie"


def test_vertical_spec_table_does_not_misclassify_first_data_row(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(VERTICAL_HTML, tmp_path, monkeypatch)
    captured = service.capture_material("offline-spec")
    memory = next(
        item
        for item in service.inspect_material(
            captured["snapshot_ref"], query="48GB GDDR6", limit=20
        )["items"]
        if item.get("kind") == "cell"
        and item.get("text") == "48GB GDDR6 with ECC"
    )
    assert memory["header"] == ""
    assert memory["header_locator"] is None
    assert memory["row_values"] == ["GPU Memory", "48GB GDDR6 with ECC"]
    nvlink = service.inspect_material(
        captured["snapshot_ref"], query="NVLink", limit=20
    )["items"]
    assert {item["text"] for item in nvlink} >= {"NVLink Support", "No"}

    submitted = service.submit_candidate(
        captured["snapshot_ref"],
        [
            {
                "entity_name": "NVIDIA Example GPU",
                "entity_type": "product",
                "metric_id": "device_memory",
                "attribute_key": "memory_capacity_gb",
                "value": 48,
                "unit": "GB",
                "scope": "single_device",
                "primary_locator": memory["locator"],
                "context_locators": [],
            }
        ],
    )
    assert submitted["results"][0]["structured"] is True


def test_offline_source_limit_supports_large_archived_guides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = SPEC_HTML + b"<!--" + (b"x" * 2_100_000) + b"-->"
    assert len(raw) > 2_000_000
    assert len(raw) < MAX_OFFLINE_SOURCE_BYTES
    service = _service(raw, tmp_path, monkeypatch)
    assert service.capture_material("offline-spec")["snapshot_ref"]

    too_large = b"x" * (MAX_OFFLINE_SOURCE_BYTES + 1)
    scope = CollectionScope(
        scope_id="too-large",
        sources=(
            AuthorizedSource(
                source_ref="too-large",
                title="Too large",
                version="v1",
                raw_html=too_large,
            ),
        ),
    )
    with pytest.raises(CollectionError) as error:
        CollectionService(scope, task_id="task014")
    assert error.value.code == "SOURCE_TOO_LARGE"


def test_candidate_revision_can_add_a_new_attribute_to_published_entity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "task014-revision.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    initialize(db_path)
    timestamp = "2026-12-27T00:00:00Z"

    def candidate(
        suffix: str,
        key: str,
        value: str,
    ) -> dict:
        entity_id = "technology-existing"
        attribute_id = f"attr-existing-{suffix}"
        evidence_id = f"ev-existing-{suffix}"
        source_id = f"source-existing-{suffix}"
        return {
            "dataset_version": "1.0",
            "entities": [
                {
                    "entity_id": entity_id,
                    "entity_type": "technology",
                    "name": "Existing Technology",
                    "normalized_name": "existing technology",
                    "aliases": [],
                    "category": "Technology",
                    "description": "Existing technology",
                    "attributes": [
                        {
                            "attribute_id": attribute_id,
                            "entity_id": entity_id,
                            "key": key,
                            "display_name": key,
                            "value": value,
                            "normalized_value": None,
                            "unit": None,
                            "comparison_key": key,
                            "value_type": "string",
                            "evidence_ids": [evidence_id],
                            "notes": "fixture",
                        }
                    ],
                    "status": "pending_review",
                    "version": 1,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
            ],
            "sources": [
                {
                    "source_id": source_id,
                    "title": source_id,
                    "source_type": "other",
                    "accessed_at": timestamp,
                }
            ],
            "evidence": [
                {
                    "evidence_id": evidence_id,
                    "source_id": source_id,
                    "entity_id": entity_id,
                    "attribute_id": attribute_id,
                    "locator": f"fixture#{suffix}",
                    "quote": value,
                    "captured_at": timestamp,
                }
            ],
        }

    first = candidate("interconnect", "interconnect", "Existing interconnect")
    preview = repo.preview(first, db_path)
    assert preview["valid"] is True
    repo.commit_import(preview["preview_id"], "task014", db_path)
    repo.publish(
        "technology-existing", "task014", "initial fixture", db_path
    )

    second = candidate(
        "software",
        "software_ecosystem",
        "Existing software ecosystem",
    )
    assert repo.validate_dataset(second) == []
    with connect(write=True) as conn:
        repo.stage_candidate_revision(conn, second, "task014")
    published = repo.publish(
        "technology-existing",
        "task014",
        "add independently evidenced attribute",
        db_path,
    )
    assert published["version"] == 2
    assert [item["key"] for item in published["attributes"]] == [
        "interconnect",
        "software_ecosystem",
    ]
    with connect() as conn:
        visible = repo.entity(conn, "technology-existing")
        assert repo.evidence(conn, "ev-existing-interconnect") is not None
        assert repo.evidence(conn, "ev-existing-software") is not None
    assert len(visible["attributes"]) == 2
