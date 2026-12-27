"""Safe maintenance helpers for synthetic test entities."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from ..db.database import connect


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def find_synthetic_entity_ids() -> list[str]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT entity_id FROM entities
               WHERE entity_id LIKE 'product-demo-%'
                  OR entity_id LIKE 'product-e2e-%'
                  OR entity_id LIKE 'technology-e2e-%'
                  OR entity_id LIKE 'industry-e2e-%'
               ORDER BY entity_id"""
        ).fetchall()
    return [row["entity_id"] for row in rows]


def archive_entities(
    entity_ids: list[str],
    *,
    actor: str,
    note: str,
) -> list[str]:
    """Archive entities without deleting their evidence or version history."""

    archived: list[str] = []
    now = _now()
    with connect(write=True) as conn:
        for entity_id in dict.fromkeys(entity_ids):
            row = conn.execute(
                "SELECT payload,status FROM entities WHERE entity_id=?",
                (entity_id,),
            ).fetchone()
            if not row or row["status"] == "archived":
                continue
            payload = json.loads(row["payload"])
            payload["status"] = "archived"
            payload["updated_at"] = now
            conn.execute(
                "UPDATE entities SET status='archived',payload=? WHERE entity_id=?",
                (
                    json.dumps(payload, ensure_ascii=False, sort_keys=True),
                    entity_id,
                ),
            )
            conn.execute(
                "INSERT INTO review_log(entity_id,action,actor,note,at) VALUES (?,?,?,?,?)",
                (entity_id, "archive", actor, note, now),
            )
            archived.append(entity_id)
    return archived
