#!/usr/bin/env python3
"""Initialize an isolated release database with pending seed knowledge."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.database import connect, initialize
from app.db.repositories import knowledge as repo


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument(
        "--dataset",
        default="data/seed/poc/midterm-poc-dataset.json",
    )
    args = parser.parse_args()
    db_path = Path(args.db).resolve()
    dataset_path = (ROOT / args.dataset).resolve()
    if not dataset_path.is_file():
        raise SystemExit(f"Dataset not found: {dataset_path}")
    os.environ["G02_DB_PATH"] = str(db_path)
    initialize(db_path)
    with connect() as connection:
        existing = connection.execute(
            "SELECT COUNT(*) FROM entities"
        ).fetchone()[0]
    if existing:
        raise SystemExit(
            f"Refusing to seed non-empty database ({existing} entities): {db_path}"
        )
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    preview = repo.preview(dataset, db_path)
    if not preview["valid"]:
        raise SystemExit(
            "Seed preview failed: "
            + json.dumps(preview["errors"], ensure_ascii=False)
        )
    committed = repo.commit_import(
        preview["preview_id"],
        "task016-release-initializer",
        db_path,
    )
    with connect() as connection:
        statuses = {
            row["status"]: row["count"]
            for row in connection.execute(
                "SELECT status,COUNT(*) AS count FROM entities GROUP BY status"
            )
        }
    print(
        json.dumps(
            {
                "database": str(db_path),
                "dataset": str(dataset_path.relative_to(ROOT)),
                "committed": committed,
                "statuses": statuses,
                "auto_published": False,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
