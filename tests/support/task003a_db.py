"""Prepare an isolated TASK-003A synthetic database."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.db.database import initialize
from app.db.repositories import knowledge as repo

TIMESTAMP = "2026-12-23T00:00:00Z"


def dataset() -> dict:
    rows = {"a": (500, 1000), "b": (600, 800), "c": (600, 800), "d": (700, 900)}
    data = {
        "dataset_version": "1.0",
        "entities": [],
        "sources": [
            {
                "source_id": "source-task003a",
                "title": "TASK-003A live fixture",
                "publisher": "test",
                "url": "https://example.invalid/task003a",
                "source_type": "other",
                "published_at": None,
                "accessed_at": TIMESTAMP,
                "source_version": "task003a-v1",
                "notes": None,
            }
        ],
        "evidence": [],
    }
    for suffix, (power, price) in rows.items():
        entity_id = f"product-task003a-{suffix}"
        attrs = []
        for key, value, unit in (
            ("memory_capacity_gb", 80, "GB"),
            ("power_consumption_w", power, "W"),
            ("price_usd", price, "USD"),
        ):
            attribute_id = f"attr-task003a-{suffix}-{key}"
            evidence_id = f"ev-task003a-{suffix}-{key}"
            attrs.append(
                {
                    "attribute_id": attribute_id,
                    "entity_id": entity_id,
                    "key": key,
                    "display_name": key,
                    "value": value,
                    "normalized_value": value,
                    "unit": unit,
                    "comparison_key": key,
                    "value_type": "number",
                    "evidence_ids": [evidence_id],
                    "notes": None,
                }
            )
            data["evidence"].append(
                {
                    "evidence_id": evidence_id,
                    "source_id": "source-task003a",
                    "entity_id": entity_id,
                    "attribute_id": attribute_id,
                    "locator": f"fixture#{suffix}/{key}",
                    "quote": f"{key}={value} {unit}",
                    "captured_at": TIMESTAMP,
                    "source_version": "task003a-v1",
                    "notes": None,
                }
            )
        data["entities"].append(
            {
                "entity_id": entity_id,
                "entity_type": "product",
                "name": f"Task003A {suffix.upper()}",
                "normalized_name": f"task003a {suffix}",
                "aliases": [],
                "category": "GPU",
                "description": "GPU inference fixture for TASK-003A",
                "attributes": attrs,
                "status": "pending_review",
                "version": 1,
                "created_at": TIMESTAMP,
                "updated_at": TIMESTAMP,
            }
        )
    return data


def prepare(db_path: Path) -> None:
    initialize(db_path)
    preview = repo.preview(dataset(), db_path)
    if not preview["valid"]:
        raise RuntimeError(json.dumps(preview["errors"], ensure_ascii=False))
    repo.commit_import(preview["preview_id"], "task003a", db_path)
    for suffix in "abcd":
        repo.publish(
            f"product-task003a-{suffix}",
            "task003a",
            "isolated live browser fixture",
            db_path,
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    prepare(Path(args.db))


if __name__ == "__main__":
    main()
