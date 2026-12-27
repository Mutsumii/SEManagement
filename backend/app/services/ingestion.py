"""Controlled source monitoring, snapshots, and HTML knowledge candidates."""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..db.database import ROOT, connect
from ..db.repositories import knowledge as repo
from .ontology import get_ontology_registry


class IngestionError(Exception):
    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def _loads(value: str) -> Any:
    return json.loads(value)


def _slug(value: str, prefix: str) -> str:
    ascii_slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    if not ascii_slug:
        ascii_slug = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{ascii_slug[:80]}"


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.description = ""
        self.paragraphs: list[str] = []
        self._in_title = False
        self._in_paragraph = False
        self._current_paragraph: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            data = {key.casefold(): value for key, value in attrs if key}
            name = (data.get("name") or data.get("property") or "").casefold()
            if name in {"description", "og:description"} and not self.description:
                self.description = (data.get("content") or "").strip()
        elif tag in {"p", "li"}:
            self._in_paragraph = True
            self._current_paragraph = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag in {"p", "li"} and self._in_paragraph:
            text = re.sub(r"\s+", " ", "".join(self._current_paragraph)).strip()
            if len(text) >= 20:
                self.paragraphs.append(text)
            self._in_paragraph = False
            self._current_paragraph = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if self._in_paragraph:
            self._current_paragraph.append(data)


def _watch_from_row(row) -> dict:
    payload = _loads(row["payload"])
    payload.update(
        {
            "last_checked_at": row["last_checked_at"],
            "last_success_at": row["last_success_at"],
            "last_content_hash": row["last_content_hash"],
            "etag": row["etag"],
            "last_modified": row["last_modified"],
        }
    )
    return payload


def upsert_watch(payload: dict) -> dict:
    source_type = payload.get("source_type")
    if source_type not in {
        "official_web_page",
        "official_document",
        "release_feed",
        "api",
        "manual_upload",
    }:
        raise IngestionError("VALIDATION_ERROR", "Invalid source_type")
    access_mode = payload.get("access_mode")
    if access_mode not in {"rss", "api", "html", "manual"}:
        raise IngestionError("VALIDATION_ERROR", "Invalid access_mode")
    url = payload.get("url")
    if access_mode != "manual" and not (isinstance(url, str) and url.startswith(("http://", "https://"))):
        raise IngestionError("VALIDATION_ERROR", "A valid http(s) URL is required")
    watch_id = payload.get("watch_id") or "watch_" + uuid4().hex[:12]
    now = _now()
    record = {
        "watch_id": watch_id,
        "name": str(payload.get("name") or "").strip(),
        "source_type": source_type,
        "url": url,
        "access_mode": access_mode,
        "poll_interval_minutes": payload.get("poll_interval_minutes"),
        "enabled": bool(payload.get("enabled", True)),
        "trust_level": str(payload.get("trust_level") or "official"),
        "candidate_entity_type": payload.get("candidate_entity_type") or "technology",
        "candidate_category": payload.get("candidate_category"),
        "entity_name_override": payload.get("entity_name_override"),
    }
    if not record["name"]:
        raise IngestionError("VALIDATION_ERROR", "Data source name is required")
    with connect(write=True) as conn:
        existing = conn.execute(
            "SELECT payload,created_at,last_checked_at,last_success_at,last_content_hash,etag,last_modified FROM data_source_watches WHERE watch_id=?",
            (watch_id,),
        ).fetchone()
        created_at = existing["created_at"] if existing else now
        if existing:
            kept = _watch_from_row(existing)
            record["last_checked_at"] = kept.get("last_checked_at")
            record["last_success_at"] = kept.get("last_success_at")
            record["last_content_hash"] = kept.get("last_content_hash")
            record["etag"] = kept.get("etag")
            record["last_modified"] = kept.get("last_modified")
        conn.execute(
            """INSERT INTO data_source_watches(
                watch_id,name,source_type,url,access_mode,poll_interval_minutes,enabled,
                trust_level,last_checked_at,last_success_at,last_content_hash,etag,last_modified,
                payload,created_at,updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(watch_id) DO UPDATE SET
                name=excluded.name,source_type=excluded.source_type,url=excluded.url,
                access_mode=excluded.access_mode,poll_interval_minutes=excluded.poll_interval_minutes,
                enabled=excluded.enabled,trust_level=excluded.trust_level,payload=excluded.payload,
                updated_at=excluded.updated_at""",
            (
                watch_id,
                record["name"],
                record["source_type"],
                record["url"],
                record["access_mode"],
                record["poll_interval_minutes"],
                int(record["enabled"]),
                record["trust_level"],
                record.get("last_checked_at"),
                record.get("last_success_at"),
                record.get("last_content_hash"),
                record.get("etag"),
                record.get("last_modified"),
                _dump(record),
                created_at,
                now,
            ),
        )
    return record


def list_watches() -> list[dict]:
    with connect() as conn:
        return [
            _watch_from_row(row)
            for row in conn.execute(
                "SELECT * FROM data_source_watches ORDER BY name"
            )
        ]


def list_runs(watch_id: str | None = None, limit: int = 50) -> list[dict]:
    with connect() as conn:
        if watch_id:
            rows = conn.execute(
                "SELECT payload FROM ingestion_runs WHERE watch_id=? ORDER BY started_at DESC LIMIT ?",
                (watch_id, limit),
            )
        else:
            rows = conn.execute(
                "SELECT payload FROM ingestion_runs ORDER BY started_at DESC LIMIT ?",
                (limit,),
            )
        return [_loads(row["payload"]) for row in rows]


def get_run(run_id: str) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT payload FROM ingestion_runs WHERE run_id=?", (run_id,)
        ).fetchone()
    if not row:
        raise IngestionError("RUN_NOT_FOUND", "Ingestion run not found", 404)
    return _loads(row["payload"])


def _fetch(url: str) -> tuple[bytes, str, str | None, str | None]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "G02-Research-Ingestion/1.0 (+local academic prototype)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        raw = response.read(2_000_000 + 1)
        if len(raw) > 2_000_000:
            raise IngestionError(
                "SOURCE_TOO_LARGE", "Source exceeds 2 MB ingestion limit"
            )
        content_type = response.headers.get("Content-Type", "")
        etag = response.headers.get("ETag")
        last_modified = response.headers.get("Last-Modified")
    return raw, content_type, etag, last_modified


def sync_watch(watch_id: str) -> dict:
    run_id = "run_" + uuid4().hex
    started_at = _now()
    with connect(write=True) as conn:
        row = conn.execute(
            "SELECT * FROM data_source_watches WHERE watch_id=?", (watch_id,)
        ).fetchone()
        if not row:
            raise IngestionError("WATCH_NOT_FOUND", "Data source watch not found", 404)
        watch = _watch_from_row(row)
        if not watch.get("enabled", True):
            raise IngestionError("WATCH_DISABLED", "Data source watch is disabled")
        run = {
            "run_id": run_id,
            "watch_id": watch_id,
            "status": "running",
            "discovered_count": 0,
            "fetched_count": 0,
            "changed_count": 0,
            "parsed_count": 0,
            "candidate_count": 0,
            "error_count": 0,
            "started_at": started_at,
            "finished_at": None,
            "summary": "Fetching registered source",
            "errors": [],
        }
        conn.execute(
            "INSERT INTO ingestion_runs(run_id,watch_id,status,started_at,payload) VALUES (?,?,?,?,?)",
            (run_id, watch_id, "running", started_at, _dump(run)),
        )
        conn.execute(
            "UPDATE data_source_watches SET last_checked_at=?,updated_at=? WHERE watch_id=?",
            (started_at, started_at, watch_id),
        )

    try:
        if watch.get("access_mode") != "html":
            raise IngestionError(
                "UNSUPPORTED_ACCESS_MODE",
                "Only HTML source synchronization is implemented in this build",
            )
        raw, content_type, etag, last_modified = _fetch(watch["url"])
        parser = _PageParser()
        parser.feed(raw.decode("utf-8", errors="replace"))
        title = re.sub(r"\s+", " ", "".join(parser.title_parts)).strip()
        title = title.split("|", 1)[0].strip()
        description = parser.description.strip()
        if not description and parser.paragraphs:
            description = parser.paragraphs[0]
        if not title:
            raise IngestionError("PARSE_ERROR", "HTML title not found")
        canonical_content = "\n".join(
            part for part in [title, description, *parser.paragraphs] if part
        ).strip()
        content_hash = hashlib.sha256(canonical_content.encode("utf-8")).hexdigest()
        run["discovered_count"] = 1
        run["fetched_count"] = 1

        with connect(write=True) as conn:
            if content_hash == watch.get("last_content_hash"):
                run.update(
                    status="completed",
                    finished_at=_now(),
                    summary="Source fetched; content hash unchanged",
                )
                conn.execute(
                    "UPDATE ingestion_runs SET status=?,finished_at=?,payload=? WHERE run_id=?",
                    (run["status"], run["finished_at"], _dump(run), run_id),
                )
                conn.execute(
                    "UPDATE data_source_watches SET last_success_at=?,etag=?,last_modified=?,updated_at=? WHERE watch_id=?",
                    (_now(), etag, last_modified, _now(), watch_id),
                )
                return run

            entity_name = watch.get("entity_name_override") or title
            entity_id = _slug(entity_name, watch["candidate_entity_type"])
            source_id = "source-" + watch_id + "-" + content_hash[:8]
            evidence_id = "evidence-" + watch_id + "-" + content_hash[:8]
            document_id = (
                "doc_"
                + hashlib.sha256(
                    f"{watch_id}\n{content_hash}".encode("utf-8")
                ).hexdigest()[:20]
            )
            snapshot_dir = ROOT / "data" / "imports" / "snapshots"
            snapshot_dir.mkdir(parents=True, exist_ok=True)
            raw_path = snapshot_dir / f"{document_id}.html"
            raw_path.write_bytes(raw)
            now = _now()
            source = {
                "source_id": source_id,
                "title": title,
                "publisher": watch["name"],
                "url": watch["url"],
                "source_type": "official_doc"
                if watch["source_type"] == "official_document"
                else "vendor_page",
                "published_at": None,
                "accessed_at": now,
                "source_version": content_hash[:12],
                "notes": f"Fetched by watch {watch_id}",
            }
            evidence = {
                "evidence_id": evidence_id,
                "source_id": source_id,
                "entity_id": entity_id,
                "attribute_id": None,
                "locator": "HTML title/meta description",
                "quote": description or title,
                "captured_at": now,
                "source_version": content_hash[:12],
                "notes": None,
            }
            entity = {
                "entity_id": entity_id,
                "entity_type": watch["candidate_entity_type"],
                "name": entity_name,
                "normalized_name": entity_name.casefold(),
                "aliases": [],
                "category": watch.get("candidate_category"),
                "description": description or title,
                "attributes": [],
                "status": "pending_review",
                "version": 1,
                "created_at": now,
                "updated_at": now,
            }
            document = {
                "document_id": document_id,
                "watch_id": watch_id,
                "source_id": source_id,
                "title": title,
                "url": watch["url"],
                "published_at": None,
                "fetched_at": now,
                "content_hash": content_hash,
                "source_version": content_hash[:12],
                "raw_content_path": raw_path.relative_to(ROOT).as_posix(),
                "parse_status": "succeeded",
                "content_type": content_type,
                "created_at": now,
            }
            conn.execute(
                "INSERT INTO document_snapshots(document_id,watch_id,source_id,title,url,published_at,fetched_at,content_hash,source_version,raw_content_path,parse_status,payload,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    document_id,
                    watch_id,
                    source_id,
                    title,
                    watch["url"],
                    None,
                    now,
                    content_hash,
                    content_hash[:12],
                    document["raw_content_path"],
                    "succeeded",
                    _dump(document),
                    now,
                ),
            )
            chunk_id = (
                "chunk_"
                + hashlib.sha256(
                    f"{document_id}\n0".encode("utf-8")
                ).hexdigest()[:20]
            )
            chunk_text = description or title
            conn.execute(
                "INSERT INTO document_chunks(chunk_id,document_id,chunk_index,text,locator,token_count,content_hash,embedding_ref,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    chunk_id,
                    document_id,
                    0,
                    chunk_text,
                    "HTML title/meta description",
                    len(chunk_text),
                    hashlib.sha256(chunk_text.encode("utf-8")).hexdigest(),
                    None,
                    now,
                ),
            )
            candidate_id = "candidate_" + uuid4().hex
            candidate_payload = {
                "entity": entity,
                "source": source,
                "evidence": evidence,
                "document": document,
                "ontology": get_ontology_registry().annotation_for_text(
                    f"{title} {description}"
                ),
            }
            candidate = {
                "candidate_id": candidate_id,
                "document_id": document_id,
                "candidate_type": "entity",
                "target_entity_id": entity_id,
                "payload": candidate_payload,
                "evidence_ids": [evidence_id],
                "confidence": None,
                "review_status": "pending",
                "warnings": [
                    "HTML 自动抽取仅形成待审核候选，必须人工核对后才能发布。"
                ],
                "created_at": now,
                "reviewed_at": None,
                "reviewed_by": None,
            }
            conn.execute(
                "INSERT INTO knowledge_candidates(candidate_id,document_id,candidate_type,target_entity_id,payload,evidence_ids,confidence,review_status,warnings,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    candidate_id,
                    document_id,
                    "entity",
                    entity_id,
                    _dump(candidate_payload),
                    _dump([evidence_id]),
                    None,
                    "pending",
                    _dump(candidate["warnings"]),
                    now,
                ),
            )
            run.update(
                status="completed",
                changed_count=1,
                parsed_count=1,
                candidate_count=1,
                finished_at=now,
                summary=f"Fetched and parsed '{title}', created one pending candidate",
            )
            conn.execute(
                "UPDATE ingestion_runs SET status=?,discovered_count=?,fetched_count=?,changed_count=?,parsed_count=?,candidate_count=?,error_count=?,finished_at=?,summary=?,payload=? WHERE run_id=?",
                (
                    run["status"],
                    run["discovered_count"],
                    run["fetched_count"],
                    run["changed_count"],
                    run["parsed_count"],
                    run["candidate_count"],
                    run["error_count"],
                    run["finished_at"],
                    run["summary"],
                    _dump(run),
                    run_id,
                ),
            )
            conn.execute(
                "UPDATE data_source_watches SET last_success_at=?,last_content_hash=?,etag=?,last_modified=?,updated_at=? WHERE watch_id=?",
                (now, content_hash, etag, last_modified, now, watch_id),
            )
        return run
    except Exception as exc:
        run.update(
            status="failed",
            error_count=1,
            finished_at=_now(),
            summary=f"Ingestion failed: {type(exc).__name__}",
            errors=[str(exc)],
        )
        with connect(write=True) as conn:
            conn.execute(
                "UPDATE ingestion_runs SET status=?,error_count=?,finished_at=?,summary=?,errors=?,payload=? WHERE run_id=?",
                (
                    run["status"],
                    run["error_count"],
                    run["finished_at"],
                    run["summary"],
                    _dump(run["errors"]),
                    _dump(run),
                    run_id,
                ),
            )
        return run


def list_candidates(status: str | None = None) -> list[dict]:
    with connect() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM knowledge_candidates WHERE review_status=? ORDER BY created_at DESC",
                (status,),
            )
        else:
            rows = conn.execute(
                "SELECT * FROM knowledge_candidates ORDER BY created_at DESC"
            )
        return [_candidate_from_row(row) for row in rows]


def get_candidate(candidate_id: str) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM knowledge_candidates WHERE candidate_id=?",
            (candidate_id,),
        ).fetchone()
    if not row:
        raise IngestionError("CANDIDATE_NOT_FOUND", "Candidate not found", 404)
    return _candidate_from_row(row)


def _candidate_from_row(row) -> dict:
    return {
        "candidate_id": row["candidate_id"],
        "document_id": row["document_id"],
        "candidate_type": row["candidate_type"],
        "target_entity_id": row["target_entity_id"],
        "payload": _loads(row["payload"]),
        "evidence_ids": _loads(row["evidence_ids"]),
        "confidence": row["confidence"],
        "review_status": row["review_status"],
        "warnings": _loads(row["warnings"]),
        "created_at": row["created_at"],
        "reviewed_at": row["reviewed_at"],
        "reviewed_by": row["reviewed_by"],
    }


def accept_candidate(candidate_id: str, reviewed_by: str) -> dict:
    candidate = get_candidate(candidate_id)
    if candidate["review_status"] != "pending":
        raise IngestionError(
            "CANDIDATE_CONFLICT", "Candidate has already been reviewed", 409
        )
    if candidate["candidate_type"] == "context":
        with connect(write=True) as conn:
            conn.execute(
                "UPDATE knowledge_candidates SET review_status='accepted',"
                "reviewed_at=?,reviewed_by=? WHERE candidate_id=?",
                (_now(), reviewed_by, candidate_id),
            )
        return {
            "candidate_id": candidate_id,
            "status": "accepted",
            "candidate_type": "context",
        }
    payload = candidate["payload"]
    dataset = {
        "dataset_version": "1.0",
        "entities": [payload["entity"]],
        "sources": [payload["source"]],
        "evidence": [payload["evidence"]],
    }
    with connect(write=True) as conn:
        existing = conn.execute(
            "SELECT status FROM entities WHERE entity_id=?",
            (payload["entity"]["entity_id"],),
        ).fetchone()
        if existing:
            repo.stage_candidate_revision(conn, dataset, reviewed_by)
        else:
            repo.insert_dataset(conn, dataset, reviewed_by)
        conn.execute(
            "UPDATE knowledge_candidates SET review_status='accepted',reviewed_at=?,reviewed_by=? WHERE candidate_id=?",
            (_now(), reviewed_by, candidate_id),
        )
    return {
        "candidate_id": candidate_id,
        "entity_id": payload["entity"]["entity_id"],
        "status": "pending_review",
    }


def reject_candidate(candidate_id: str, reviewed_by: str, reason: str) -> dict:
    with connect(write=True) as conn:
        row = conn.execute(
            "SELECT review_status FROM knowledge_candidates WHERE candidate_id=?",
            (candidate_id,),
        ).fetchone()
        if not row:
            raise IngestionError("CANDIDATE_NOT_FOUND", "Candidate not found", 404)
        if row["review_status"] != "pending":
            raise IngestionError(
                "CANDIDATE_CONFLICT", "Candidate has already been reviewed", 409
            )
        conn.execute(
            "UPDATE knowledge_candidates SET review_status='rejected',reviewed_at=?,reviewed_by=?,warnings=? WHERE candidate_id=?",
            (_now(), reviewed_by, _dump([reason]), candidate_id),
        )
    return {"candidate_id": candidate_id, "status": "rejected"}
