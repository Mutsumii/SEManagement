#!/usr/bin/env python3
"""Operator-confirmed publication of already reviewed release seed entities."""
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

from app.db.database import connect
from app.db.repositories import knowledge as repo
from app.db.repositories.knowledge import KnowledgeError


CONFIRMATION = "PUBLISH_REVIEWED_SEED"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--reviewed-by", required=True)
    parser.add_argument("--review-note", required=True)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        raise SystemExit(
            f"Refusing publication: --confirm must be {CONFIRMATION}"
        )
    if not args.reviewed_by.strip() or not args.review_note.strip():
        raise SystemExit("reviewed-by and review-note must be non-empty")
    db_path = Path(args.db).resolve()
    if not db_path.is_file():
        raise SystemExit(f"Database does not exist: {db_path}")
    os.environ["G02_DB_PATH"] = str(db_path)
    with connect() as connection:
        pending = [
            row["entity_id"]
            for row in connection.execute(
                "SELECT entity_id FROM entities WHERE status='pending_review' ORDER BY entity_id"
            )
        ]
    published = []
    failures = []
    for entity_id in pending:
        try:
            repo.publish(
                entity_id,
                args.reviewed_by.strip(),
                args.review_note.strip(),
                db_path,
            )
            published.append(entity_id)
        except KnowledgeError as exc:
            failures.append(
                {
                    "entity_id": entity_id,
                    "code": exc.code,
                    "message": str(exc),
                }
            )
            break
    print(
        json.dumps(
            {
                "database": str(db_path),
                "pending_before": len(pending),
                "published": len(published),
                "failures": failures,
                "reviewed_by": args.reviewed_by.strip(),
                "automatic": False,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
