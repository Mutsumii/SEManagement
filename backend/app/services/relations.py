"""Controlled entity relation storage and published relation retrieval."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ..db.database import connect

ALLOWED_PREDICATES = {
    "belongs_to",
    "supports",
    "compatible_with",
    "contains",
    "requires",
    "suitable_for",
    "produced_by",
}


class RelationError(Exception):
    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _row_to_relation(row) -> dict[str, Any]:
    payload = json.loads(row["payload"])
    payload.update(
        {
            "evidence_ids": json.loads(row["evidence_ids"]),
            "status": row["status"],
            "version": row["version"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
    )
    return payload


def create_relation(payload: dict[str, Any]) -> dict[str, Any]:
    predicate = payload.get("predicate")
    if predicate not in ALLOWED_PREDICATES:
        raise RelationError("VALIDATION_ERROR", "Unsupported relation predicate")
    subject = payload.get("subject_entity_id")
    object_id = payload.get("object_entity_id")
    evidence_ids = list(dict.fromkeys(payload.get("evidence_ids") or []))
    if not subject or not object_id or not evidence_ids:
        raise RelationError(
            "VALIDATION_ERROR",
            "subject_entity_id, object_entity_id and evidence_ids are required",
        )
    with connect(write=True) as conn:
        for entity_id in (subject, object_id):
            if not conn.execute(
                "SELECT 1 FROM entities WHERE entity_id=?", (entity_id,)
            ).fetchone():
                raise RelationError("ENTITY_NOT_FOUND", f"Entity not found: {entity_id}", 404)
        for evidence_id in evidence_ids:
            if not conn.execute(
                "SELECT 1 FROM evidence WHERE evidence_id=?", (evidence_id,)
            ).fetchone():
                raise RelationError(
                    "EVIDENCE_NOT_FOUND", f"Evidence not found: {evidence_id}", 404
                )
        relation_id = payload.get("relation_id") or "relation_" + uuid4().hex
        now = _now()
        relation = {
            "relation_id": relation_id,
            "subject_entity_id": subject,
            "predicate": predicate,
            "object_entity_id": object_id,
            "qualifiers": payload.get("qualifiers"),
            "evidence_ids": evidence_ids,
            "status": "pending_review",
            "version": 1,
            "created_at": now,
            "updated_at": now,
        }
        conn.execute(
            """INSERT INTO entity_relations(
                relation_id,subject_entity_id,predicate,object_entity_id,qualifiers,
                evidence_ids,status,version,payload,created_at,updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(relation_id) DO UPDATE SET
                subject_entity_id=excluded.subject_entity_id,predicate=excluded.predicate,
                object_entity_id=excluded.object_entity_id,qualifiers=excluded.qualifiers,
                evidence_ids=excluded.evidence_ids,status='pending_review',
                version=entity_relations.version+1,payload=excluded.payload,
                updated_at=excluded.updated_at""",
            (
                relation_id,
                subject,
                predicate,
                object_id,
                json.dumps(payload.get("qualifiers"), ensure_ascii=False),
                json.dumps(evidence_ids, ensure_ascii=False),
                "pending_review",
                1,
                json.dumps(relation, ensure_ascii=False, sort_keys=True),
                now,
                now,
            ),
        )
    return relation


def publish_relation(relation_id: str) -> dict[str, Any]:
    with connect(write=True) as conn:
        row = conn.execute(
            "SELECT * FROM entity_relations WHERE relation_id=?", (relation_id,)
        ).fetchone()
        if not row:
            raise RelationError("RELATION_NOT_FOUND", "Relation not found", 404)
        if row["status"] != "pending_review":
            raise RelationError(
                "PUBLISH_CONFLICT", "Only pending_review relation can be published", 409
            )
        entity_ids = (
            row["subject_entity_id"],
            row["object_entity_id"],
        )
        for entity_id in entity_ids:
            entity = conn.execute(
                "SELECT status FROM entities WHERE entity_id=?", (entity_id,)
            ).fetchone()
            if not entity or entity["status"] != "published":
                raise RelationError(
                    "PUBLISH_CONFLICT",
                    f"Both relation endpoints must be published: {entity_id}",
                    409,
                )
        payload = json.loads(row["payload"])
        payload.update(status="published", updated_at=_now())
        conn.execute(
            "UPDATE entity_relations SET status='published',payload=?,updated_at=? WHERE relation_id=?",
            (
                json.dumps(payload, ensure_ascii=False, sort_keys=True),
                payload["updated_at"],
                relation_id,
            ),
        )
    return payload


def list_published_relations(entity_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT relation.* FROM entity_relations relation
               JOIN entities subject ON subject.entity_id=relation.subject_entity_id
               JOIN entities object ON object.entity_id=relation.object_entity_id
               WHERE relation.status='published'
                 AND subject.status='published'
                 AND object.status='published'
                 AND (
                   relation.subject_entity_id=? OR relation.object_entity_id=?
                 )
               ORDER BY relation.relation_id""",
            (entity_id, entity_id),
        )
        return [_row_to_relation(row) for row in rows]


def list_relations(status: str | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM entity_relations WHERE status=? ORDER BY relation_id",
                (status,),
            )
        else:
            rows = conn.execute(
                "SELECT * FROM entity_relations ORDER BY relation_id"
            )
        return [_row_to_relation(row) for row in rows]
