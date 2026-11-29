"""Published document chunk retrieval for the controlled ingestion pipeline."""

from __future__ import annotations

import json

from ..db.database import connect


def search_document_chunks(query: str, limit: int = 10) -> list[dict]:
    pattern = f"%{query.casefold()}%"
    with connect() as conn:
        rows = conn.execute(
            """SELECT c.*, d.title, d.source_id, d.source_version, d.url
               FROM document_chunks c
               JOIN document_snapshots d ON d.document_id=c.document_id
               JOIN evidence v ON v.source_id=d.source_id
               JOIN entities e ON e.entity_id=v.entity_id
               WHERE e.status='published'
                 AND lower(c.text) LIKE ?
               ORDER BY c.created_at DESC
               LIMIT ?""",
            (pattern, limit),
        ).fetchall()
        result = []
        for row in rows:
            docs = json.loads(
                conn.execute(
                    "SELECT payload FROM document_snapshots WHERE document_id=?",
                    (row["document_id"],),
                ).fetchone()["payload"]
            )
            evidence_ids = [
                item[0]
                for item in conn.execute(
                    "SELECT evidence_id FROM evidence WHERE source_id=?",
                    (row["source_id"],),
                )
            ]
            result.append(
                {
                    "chunk_id": row["chunk_id"],
                    "document_id": row["document_id"],
                    "text": row["text"],
                    "locator": row["locator"],
                    "source_id": row["source_id"],
                    "source_title": row["title"],
                    "source_version": row["source_version"],
                    "url": row["url"],
                    "evidence_ids": evidence_ids,
                    "matched_by": "keyword",
                    "raw_content_path": docs.get("raw_content_path"),
                }
            )
        return result
