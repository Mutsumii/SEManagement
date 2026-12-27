"""Persistence using the frozen Dataset structure; never writes from research tools."""
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import jieba
from jsonschema import Draft202012Validator, FormatChecker
from rank_bm25 import BM25Okapi

from ..database import connect

jieba.setLogLevel(logging.WARNING)

_SEARCH_TOKEN_RE = re.compile(r"[0-9a-z]+|[\u3400-\u9fff]+")

ROOT = Path(__file__).resolve().parents[4]
SCHEMA = json.loads((ROOT / "contracts/knowledge.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())

class KnowledgeError(Exception):
    def __init__(self, code, message, status=422):
        super().__init__(message)
        self.code, self.status = code, status

def now():
    return datetime.now(timezone.utc).isoformat()

def _attribute_context_satisfied(conn, attribute):
    attribute_id = str(attribute.get("attribute_id") or "")
    if not attribute_id:
        return True
    evidence_ids = {
        str(item) for item in attribute.get("evidence_ids") or []
    }
    entity_id = str(attribute.get("entity_id") or "")
    snapshot_ids = set()
    if entity_id and evidence_ids:
        for candidate in conn.execute(
            "SELECT document_id,evidence_ids FROM knowledge_candidates "
            "WHERE candidate_type='entity' AND target_entity_id=?",
            (entity_id,),
        ):
            try:
                candidate_evidence = set(json.loads(candidate["evidence_ids"]))
            except (TypeError, json.JSONDecodeError):
                continue
            if candidate_evidence & evidence_ids:
                snapshot_ids.add(str(candidate["document_id"]))
    if snapshot_ids:
        placeholders = ",".join("?" for _ in snapshot_ids)
        row = conn.execute(
            """SELECT 1 FROM claim_context_requirements r
               JOIN knowledge_candidates c
                 ON c.candidate_id=r.required_candidate_id
               WHERE r.attribute_id=?
                 AND c.review_status<>'accepted'
                 AND c.document_id IN ("""
            + placeholders
            + ") LIMIT 1",
            (attribute_id, *sorted(snapshot_ids)),
        ).fetchone()
    else:
        row = conn.execute(
            """SELECT 1 FROM claim_context_requirements r
               JOIN knowledge_candidates c
                 ON c.candidate_id=r.required_candidate_id
               WHERE r.attribute_id=?
                 AND c.review_status<>'accepted'
               LIMIT 1""",
            (attribute_id,),
        ).fetchone()
    return row is None

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True)

def decode(row):
    return json.loads(row["payload"])

def validate_dataset(dataset):
    errors = [{"path": ".".join(map(str,e.absolute_path)), "message": e.message}
              for e in VALIDATOR.iter_errors(dataset)]
    if errors:
        return errors
    es, ss, vs = dataset["entities"], dataset["sources"], dataset["evidence"]
    attrs = [a for e in es for a in e["attributes"]]
    def index(items, field):
        result = {x[field]: x for x in items}
        if len(result) != len(items):
            errors.append({"path": field, "message": "Duplicate ID"})
        return result
    entities, sources, evidence, attributes = (
        index(es,"entity_id"), index(ss,"source_id"),
        index(vs,"evidence_id"), index(attrs,"attribute_id"))
    def fail(path,message):
        errors.append({"path":path,"message":message})
    for e in es:
        for a in e["attributes"]:
            if a["entity_id"] != e["entity_id"] or a["key"] != a["comparison_key"]:
                fail(a["attribute_id"],"Attribute entity/key mismatch")
            for vid in a["evidence_ids"]:
                v = evidence.get(vid)
                if not v or v["entity_id"] != e["entity_id"] or v.get("attribute_id") not in (None,a["attribute_id"]):
                    fail(a["attribute_id"],"Invalid evidence reference: "+vid)
    for v in vs:
        aid = v.get("attribute_id")
        if v["source_id"] not in sources or v["entity_id"] not in entities or (aid is not None and (aid not in attributes or attributes[aid]["entity_id"] != v["entity_id"])):
            fail(v["evidence_id"],"Invalid source/entity/attribute reference")
    return errors

def duplicate_candidates(conn, dataset):
    result = []
    names = set()
    for e in dataset["entities"]:
        key = (e["entity_type"],e["normalized_name"].casefold())
        rows = conn.execute("SELECT entity_id,normalized_name,entity_type FROM entities WHERE entity_id=? OR entity_type=?", (e["entity_id"],e["entity_type"]))
        for row in rows:
            if row["entity_id"] == e["entity_id"] or (row["entity_type"] == key[0] and row["normalized_name"].casefold() == key[1]):
                result.append({"entity_id":e["entity_id"],"existing_entity_id":row["entity_id"],"reason":"ID or normalized name"})
        if key in names:
            result.append({"entity_id":e["entity_id"],"reason":"Duplicate name within dataset"})
        names.add(key)
    return result

def insert_dataset(conn, dataset, actor):
    errors = validate_dataset(dataset)
    if errors:
        raise KnowledgeError("VALIDATION_ERROR", str(errors))
    if duplicate_candidates(conn,dataset):
        raise KnowledgeError("DUPLICATE_ENTITY","Resolve duplicate candidates before committing")
    for s in dataset["sources"]:
        existing = conn.execute("SELECT payload FROM sources WHERE source_id=?", (s["source_id"],)).fetchone()
        if existing:
            if decode(existing) != s:
                raise KnowledgeError("VALIDATION_ERROR","Source ID conflicts with existing record")
        else:
            conn.execute("INSERT INTO sources VALUES (?,?)",(s["source_id"],dump(s)))
    for original in dataset["entities"]:
        e = dict(original,status="pending_review",version=1,created_at=now(),updated_at=now())
        conn.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?)",(e["entity_id"],e["name"],e["normalized_name"],e["entity_type"],e["status"],e["version"],dump(e)))
        for a in e["attributes"]:
            conn.execute("INSERT INTO attributes VALUES (?,?,?,?)",(a["attribute_id"],e["entity_id"],a["key"],dump(a)))
        conn.execute("INSERT INTO review_log(entity_id,action,actor,note,at) VALUES (?,?,?,?,?)",(e["entity_id"],"import",actor,"",now()))
    for v in dataset["evidence"]:
        conn.execute("INSERT INTO evidence VALUES (?,?,?,?,?)",(v["evidence_id"],v["source_id"],v["entity_id"],v.get("attribute_id"),dump(v)))
    for e in dataset["entities"]:
        for a in e["attributes"]:
            for vid in a["evidence_ids"]:
                conn.execute("INSERT INTO attribute_evidence VALUES (?,?)",(a["attribute_id"],vid))
    return len(dataset["entities"])

def stage_candidate_revision(conn, dataset, actor):
    """Stage one reviewed candidate as an entity-level version without exposing it."""
    errors = validate_dataset(dataset)
    if errors:
        raise KnowledgeError("VALIDATION_ERROR", str(errors))
    if len(dataset["entities"]) != 1:
        raise KnowledgeError("VALIDATION_ERROR", "Candidate revision requires one entity")
    incoming = dict(dataset["entities"][0])
    entity_id = incoming["entity_id"]
    row = conn.execute(
        "SELECT payload,status FROM entities WHERE entity_id=?", (entity_id,)
    ).fetchone()
    if not row:
        raise KnowledgeError("ENTITY_NOT_FOUND", "Entity not found", 404)
    if row["status"] != "published":
        raise KnowledgeError(
            "DUPLICATE_ENTITY",
            "Only a currently published entity may receive a candidate revision",
            409,
        )
    old = decode(row)
    for other in conn.execute(
        "SELECT entity_id,entity_type,normalized_name FROM entities WHERE entity_id<>?",
        (entity_id,),
    ):
        if (
            other["entity_type"] == incoming["entity_type"]
            and other["normalized_name"].casefold()
            == incoming["normalized_name"].casefold()
        ):
            raise KnowledgeError("DUPLICATE_ENTITY", "Normalized name conflicts with another entity")
    for source in dataset["sources"]:
        existing = conn.execute(
            "SELECT payload FROM sources WHERE source_id=?", (source["source_id"],)
        ).fetchone()
        if existing:
            if decode(existing) != source:
                raise KnowledgeError("VALIDATION_ERROR", "Source ID conflicts with existing record")
        else:
            conn.execute("INSERT INTO sources VALUES (?,?)", (source["source_id"], dump(source)))
    incoming_by_id = {item["attribute_id"]: item for item in incoming["attributes"]}
    old_by_id = {item["attribute_id"]: item for item in old["attributes"]}
    merged = [
        incoming_by_id.get(item["attribute_id"], item) for item in old["attributes"]
    ]
    merged.extend(
        item
        for item in incoming["attributes"]
        if item["attribute_id"] not in old_by_id
    )
    revision = {
        **old,
        "name": incoming["name"],
        "normalized_name": incoming["normalized_name"],
        "entity_type": incoming["entity_type"],
        "aliases": list(dict.fromkeys([*(old.get("aliases") or []), *(incoming.get("aliases") or [])])),
        "category": incoming.get("category") or old.get("category"),
        "description": incoming.get("description") or old.get("description"),
        "attributes": merged,
        "status": "pending_review",
        "version": int(old["version"]) + 1,
        "created_at": old["created_at"],
        "updated_at": now(),
    }
    conn.execute(
        "INSERT OR IGNORE INTO published_snapshots(entity_id,version,payload) VALUES (?,?,?)",
        (entity_id, old["version"], dump(old)),
    )
    conn.execute(
        "INSERT OR REPLACE INTO entity_history(entity_id,version,payload) VALUES (?,?,?)",
        (entity_id, old["version"], dump(old)),
    )
    for attribute in incoming["attributes"]:
        conn.execute(
            "DELETE FROM attribute_evidence WHERE attribute_id=?",
            (attribute["attribute_id"],),
        )
        exists = conn.execute(
            "SELECT 1 FROM attributes WHERE attribute_id=? AND entity_id=?",
            (attribute["attribute_id"], entity_id),
        ).fetchone()
        if exists:
            conn.execute(
                "UPDATE attributes SET key=?,payload=? WHERE attribute_id=? AND entity_id=?",
                (attribute["key"], dump(attribute), attribute["attribute_id"], entity_id),
            )
        else:
            conn.execute(
                "INSERT INTO attributes VALUES (?,?,?,?)",
                (
                    attribute["attribute_id"],
                    entity_id,
                    attribute["key"],
                    dump(attribute),
                ),
            )
    for evidence in dataset["evidence"]:
        existing = conn.execute(
            "SELECT payload FROM evidence WHERE evidence_id=?",
            (evidence["evidence_id"],),
        ).fetchone()
        if existing:
            if decode(existing) != evidence:
                raise KnowledgeError(
                    "VALIDATION_ERROR",
                    "Evidence ID conflicts with existing record",
                )
        else:
            conn.execute(
                "INSERT INTO evidence VALUES (?,?,?,?,?)",
                (
                    evidence["evidence_id"],
                    evidence["source_id"],
                    evidence["entity_id"],
                    evidence.get("attribute_id"),
                    dump(evidence),
                ),
            )
    for attribute in incoming["attributes"]:
        for evidence_id in attribute["evidence_ids"]:
            conn.execute(
                "INSERT INTO attribute_evidence VALUES (?,?)",
                (attribute["attribute_id"], evidence_id),
            )
    conn.execute(
        "UPDATE entities SET name=?,normalized_name=?,entity_type=?,status=?,version=?,payload=? "
        "WHERE entity_id=?",
        (
            revision["name"],
            revision["normalized_name"],
            revision["entity_type"],
            revision["status"],
            revision["version"],
            dump(revision),
            entity_id,
        ),
    )
    conn.execute(
        "INSERT INTO review_log(entity_id,action,actor,note,at) VALUES (?,?,?,?,?)",
        (
            entity_id,
            "candidate_accept_revision",
            actor,
            "candidate source/evidence staged; previous published snapshot retained",
            now(),
        ),
    )
    return revision

def preview(dataset, path=None):
    from uuid import uuid4
    errors = validate_dataset(dataset)
    ident = "preview_"+uuid4().hex
    counts = {k:len(dataset[k]) if isinstance(dataset.get(k),list) else 0 for k in ("entities","sources","evidence")} if isinstance(dataset,dict) else dict.fromkeys(("entities","sources","evidence"),0)
    with connect(path,write=True) as conn:
        dup = duplicate_candidates(conn,dataset) if not errors else []
        if not errors:
            for i, source in enumerate(dataset["sources"]):
                existing = conn.execute("SELECT payload FROM sources WHERE source_id=?", (source["source_id"],)).fetchone()
                if existing and decode(existing) != source:
                    errors.append({"path":f"sources.{i}.source_id","message":"Existing source ID has conflicting content"})
            for i, ev in enumerate(dataset["evidence"]):
                existing = conn.execute("SELECT 1 FROM evidence WHERE evidence_id=?", (ev["evidence_id"],)).fetchone()
                if existing:
                    errors.append({"path":f"evidence.{i}.evidence_id","message":"Evidence ID already exists"})
            for entity_index, entity in enumerate(dataset["entities"]):
                for attr_index, attr in enumerate(entity["attributes"]):
                    existing = conn.execute("SELECT 1 FROM attributes WHERE attribute_id=?", (attr["attribute_id"],)).fetchone()
                    if existing:
                        errors.append({"path":f"entities.{entity_index}.attributes.{attr_index}.attribute_id","message":"Attribute ID already exists"})
        warnings = ["Resolve duplicate candidates before commit"] if dup else []
        if not errors:
            for e in dataset["entities"]:
                warnings.extend(f"{a['attribute_id']}: no evidence" for a in e["attributes"] if not a["evidence_ids"])
        valid = not errors and not dup
        if valid:
            conn.execute("INSERT INTO import_previews(preview_id,payload) VALUES (?,?)",(ident,dump(dataset)))
    return {"preview_id":ident,"valid":valid,"entity_count":counts["entities"],"source_count":counts["sources"],"evidence_count":counts["evidence"],"errors":errors,"warnings":warnings,"duplicate_candidates":dup}

def commit_import(preview_id, actor, path=None):
    with connect(path,write=True) as conn:
        row=conn.execute("SELECT payload,used FROM import_previews WHERE preview_id=?",(preview_id,)).fetchone()
        if not row or row["used"]:
            raise KnowledgeError("IMPORT_PREVIEW_NOT_FOUND","No unused valid preview",404)
        count=insert_dataset(conn,decode(row),actor)
        conn.execute("UPDATE import_previews SET used=1 WHERE preview_id=?",(preview_id,))
        return {"created_count":count,"skipped_count":0,"failed_count":0}

def publish(entity_id, actor, note, path=None):
    with connect(path,write=True) as conn:
        row=conn.execute("SELECT payload,status FROM entities WHERE entity_id=?",(entity_id,)).fetchone()
        if not row:
            raise KnowledgeError("ENTITY_NOT_FOUND","Entity not found",404)
        if row["status"] != "pending_review":
            raise KnowledgeError("PUBLISH_CONFLICT","Only pending_review may be published",409)
        e=decode(row)
        if any(not a["evidence_ids"] for a in e["attributes"]):
            raise KnowledgeError("VALIDATION_ERROR","Attributes without evidence must be resolved before publishing")
        if any(
            not _attribute_context_satisfied(conn, attribute)
            for attribute in e["attributes"]
        ):
            raise KnowledgeError(
                "CONTEXT_REQUIREMENT_PENDING",
                "Required source context has not been independently accepted.",
                409,
            )
        e.update(status="published",updated_at=now())
        conn.execute("UPDATE entities SET status=?,payload=? WHERE entity_id=?",("published",dump(e),entity_id))
        conn.execute("INSERT INTO published_snapshots(entity_id,version,payload) VALUES (?,?,?) ON CONFLICT(entity_id) DO UPDATE SET version=excluded.version,payload=excluded.payload",(entity_id,e["version"],dump(e)))
        conn.execute(
            """INSERT OR IGNORE INTO published_entity_evidence
               (entity_id,entity_version,evidence_id)
               SELECT entity_id,?,evidence_id
               FROM evidence
               WHERE entity_id=? AND attribute_id IS NULL""",
            (e["version"],entity_id),
        )
        conn.execute("INSERT INTO review_log(entity_id,action,actor,note,at) VALUES (?,?,?,?,?)",(entity_id,"publish",actor,note,now()))
        return e

def entity(conn, entity_id):
    row=conn.execute("""SELECT COALESCE(p.payload,e.payload) AS payload FROM entities e
                        LEFT JOIN published_snapshots p ON p.entity_id=e.entity_id
                        WHERE e.entity_id=? AND (e.status='published' OR (e.status='pending_review' AND p.entity_id IS NOT NULL))""",(entity_id,)).fetchone()
    return decode(row) if row else None

def evidence(conn,evidence_id):
    row=conn.execute("SELECT v.payload,s.payload AS source_payload FROM evidence v JOIN sources s ON s.source_id=v.source_id JOIN entities e ON e.entity_id=v.entity_id WHERE v.evidence_id=? AND (e.status='published' OR (e.status='pending_review' AND EXISTS(SELECT 1 FROM published_snapshots p WHERE p.entity_id=e.entity_id)))",(evidence_id,)).fetchone()
    if not row:
        return None
    v=decode(row)
    visible_entity=entity(conn,v["entity_id"])
    if not visible_entity:
        return None
    visible_evidence={
        evidence_id
        for attribute in visible_entity.get("attributes",[])
        for evidence_id in attribute.get("evidence_ids",[])
    }
    visible_evidence.update(
        _published_direct_evidence_ids(
            conn,
            visible_entity["entity_id"],
            int(visible_entity["version"]),
        )
    )
    if v["evidence_id"] not in visible_evidence:
        return None
    source=json.loads(row["source_payload"])
    return {**{k:v.get(k) for k in ("evidence_id","source_id","entity_id","attribute_id","locator","quote","captured_at","source_version")},
            "source":{k:source.get(k) for k in ("source_id","title","publisher","url","source_type","published_at","accessed_at","source_version")}}

def entity_evidence(conn,eid):
    visible_entity=entity(conn,eid)
    if not visible_entity:
        return []
    evidence_ids={
        evidence_id
        for attribute in visible_entity.get("attributes",[])
        for evidence_id in attribute.get("evidence_ids",[])
    }
    evidence_ids.update(
        _published_direct_evidence_ids(
            conn,
            visible_entity["entity_id"],
            int(visible_entity["version"]),
        )
    )
    return sorted(evidence_ids)


def _published_direct_evidence_ids(conn,entity_id,version):
    rows=conn.execute(
        """SELECT evidence_id
           FROM published_entity_evidence
           WHERE entity_id=? AND entity_version=?
           ORDER BY evidence_id""",
        (entity_id,int(version)),
    )
    return {row["evidence_id"] for row in rows}

def _normalize_search_text(value):
    return unicodedata.normalize("NFKC", str(value or "")).casefold()


def _search_tokens(value):
    """Use the jieba/rank-bm25 tokenizer already validated in TASK-016."""

    normalized = _normalize_search_text(value)
    return [
        token.strip()
        for token in jieba.lcut_for_search(normalized)
        if token.strip() and _SEARCH_TOKEN_RE.search(token)
    ]


def _search_document(entity):
    return " ".join(
        str(item or "")
        for item in [
            entity.get("entity_id"),
            entity.get("name"),
            entity.get("normalized_name"),
            " ".join(entity.get("aliases") or []),
            entity.get("category"),
            entity.get("description"),
        ]
    )


def search(conn, query="", types=None, category=None, *, ranked=False):
    """Rank visible entities with exact matches plus validated BM25 retrieval.

    A long natural-language question is not a substring of an entity name. The
    previous substring-only implementation therefore fell back to arbitrary
    first-row candidates even when the question explicitly named an entity.
    BM25Okapi 0.2.2 + jieba 0.42.1 were already validated on the frozen 24-task
    benchmark; this keeps that measured implementation in the production search
    path instead of maintaining a second tokenizer or matching heuristic.
    """

    q = _normalize_search_text(query).strip()
    visible = []
    for row in conn.execute(
        """SELECT COALESCE(p.payload,e.payload) AS payload FROM entities e
           LEFT JOIN published_snapshots p ON p.entity_id=e.entity_id
           WHERE e.status='published'
              OR (e.status='pending_review' AND p.entity_id IS NOT NULL)
           ORDER BY e.entity_id"""
    ):
        entity = decode(row)
        if types and entity["entity_type"] not in types:
            continue
        if category is not None and entity.get("category") != category:
            continue
        visible.append(entity)

    if not visible:
        return []
    if not q:
        return [("keyword", entity) for entity in visible]

    if not ranked:
        # Existing management/API search keeps its frozen substring semantics.
        # BM25 is opt-in for the research tool where long natural-language
        # questions previously returned arbitrary fallback rows.
        matches = []
        for entity in visible:
            entity_id = str(entity.get("entity_id") or "")
            names = [
                _normalize_search_text(entity.get("name")),
                _normalize_search_text(entity.get("normalized_name")),
            ]
            aliases = [
                _normalize_search_text(alias)
                for alias in entity.get("aliases") or []
            ]
            if q in names:
                rank, matched_by = 0, "name"
            elif q in aliases:
                rank, matched_by = 1, "alias"
            elif any(q in value for value in names):
                rank, matched_by = 2, "name"
            elif any(q in value for value in aliases):
                rank, matched_by = 3, "alias"
            elif q in " ".join(
                [
                    str(entity.get("description") or ""),
                    str(entity.get("category") or ""),
                    str(entity.get("entity_type") or ""),
                ]
            ).casefold():
                rank, matched_by = 4, "keyword"
            else:
                continue
            matches.append((rank, entity_id, matched_by, entity))
        return [
            (matched_by, entity)
            for _, _, matched_by, entity in sorted(matches)
        ]

    query_tokens = _search_tokens(q)
    tokenized_corpus = [
        _search_tokens(_search_document(entity))
        or [str(entity.get("entity_id") or "").casefold()]
        for entity in visible
    ]
    bm25_scores = (
        BM25Okapi(tokenized_corpus, k1=1.5, b=0.75).get_scores(query_tokens)
        if query_tokens
        else [0.0] * len(visible)
    )
    query_token_set = set(query_tokens)

    matches = []
    for entity, document_tokens, bm25_score in zip(
        visible, tokenized_corpus, bm25_scores
    ):
        entity_id = str(entity.get("entity_id") or "")
        names = [
            _normalize_search_text(entity.get("name")),
            _normalize_search_text(entity.get("normalized_name")),
        ]
        aliases = [
            _normalize_search_text(alias)
            for alias in entity.get("aliases") or []
        ]
        if q in {entity_id.casefold(), *names}:
            exact_rank, matched_by = 0, "name"
        elif q in aliases:
            exact_rank, matched_by = 1, "alias"
        elif any(q in value for value in names):
            exact_rank, matched_by = 2, "name"
        elif any(q in value for value in aliases):
            exact_rank, matched_by = 3, "alias"
        elif q in entity_id.casefold():
            exact_rank, matched_by = 4, "name"
        else:
            exact_rank, matched_by = 5, "keyword"

        overlap = len(query_token_set.intersection(document_tokens))
        score = float(bm25_score) + (0.15 * overlap)
        if exact_rank == 5 and overlap == 0 and score <= 0.0:
            continue
        matches.append(
            (exact_rank, -score, entity_id, matched_by, entity)
        )

    return [
        (matched_by, entity)
        for _, _, _, matched_by, entity in sorted(matches)
    ]

def revise(entity_id, replacement, actor, reason, path=None):
    """Create pending revision, retain original snapshot; existing evidence is immutable."""
    with connect(path,write=True) as conn:
        row=conn.execute("SELECT payload,status FROM entities WHERE entity_id=?",(entity_id,)).fetchone()
        if not row:
            raise KnowledgeError("ENTITY_NOT_FOUND","Entity not found",404)
        old=decode(row)
        if row["status"]!="published":
            raise KnowledgeError("VALIDATION_ERROR","Only a published entity can start a revision")
        if replacement.get("entity_id")!=entity_id:
            raise KnowledgeError("VALIDATION_ERROR","Revision must preserve entity_id")
        if replacement.get("version") not in (old["version"],old["version"]+1):
            raise KnowledgeError("VALIDATION_ERROR","Revision version must be current or current plus one")
        # Frontend editor starts from the current JSON; assign next revision server-side.
        replacement = dict(replacement,version=old["version"]+1)
        # The frozen revision request contains no new source/evidence objects.
        ev=[decode(r) for r in conn.execute("SELECT payload FROM evidence WHERE entity_id=?",(entity_id,))]
        sources=[decode(r) for r in conn.execute("SELECT DISTINCT s.payload FROM sources s JOIN evidence v ON v.source_id=s.source_id WHERE v.entity_id=?",(entity_id,))]
        new=dict(replacement,status="pending_review",created_at=old["created_at"],updated_at=now())
        errors=validate_dataset({"dataset_version":"1.0","entities":[new],"sources":sources,"evidence":ev})
        if errors:
            raise KnowledgeError("VALIDATION_ERROR",str(errors))
        previous={a["attribute_id"]:a for a in old["attributes"]}
        incoming={a["attribute_id"]:a for a in new["attributes"]}
        for aid in previous.keys()-incoming.keys():
            if any(v.get("attribute_id")==aid for v in ev):
                raise KnowledgeError("VALIDATION_ERROR","Cannot remove an attribute referenced by immutable evidence")
        # Prevent using old evidence to assert a changed factual value.
        for aid,a in incoming.items():
            previous_attr=previous.get(aid)
            if previous_attr is None or any(previous_attr.get(k)!=a.get(k) for k in ("key","value","normalized_value","unit","value_type")):
                raise KnowledgeError("VALIDATION_ERROR","Fact changes require new evidence via coordinated import/revision contract")
        for other in conn.execute("SELECT entity_id,entity_type,normalized_name FROM entities WHERE entity_id<>?",(entity_id,)):
            if other["entity_type"]==new["entity_type"] and other["normalized_name"].casefold()==new["normalized_name"].casefold():
                raise KnowledgeError("DUPLICATE_ENTITY","Normalized name conflicts with another entity")
        conn.execute("INSERT OR IGNORE INTO published_snapshots(entity_id,version,payload) VALUES (?,?,?)",(entity_id,old["version"],dump(old)))
        conn.execute("INSERT INTO entity_history VALUES (?,?,?)",(entity_id,old["version"],dump(old)))
        for aid in previous:
            conn.execute("DELETE FROM attribute_evidence WHERE attribute_id=?",(aid,))
        for aid in previous.keys()-incoming.keys():
            conn.execute("DELETE FROM attributes WHERE attribute_id=?",(aid,))
        for aid,a in incoming.items():
            conn.execute("UPDATE attributes SET key=?,payload=? WHERE attribute_id=? AND entity_id=?",(a["key"],dump(a),aid,entity_id))
            for vid in a["evidence_ids"]:
                conn.execute("INSERT INTO attribute_evidence VALUES (?,?)",(aid,vid))
        conn.execute("UPDATE entities SET name=?,normalized_name=?,entity_type=?,status=?,version=?,payload=? WHERE entity_id=?",(new["name"],new["normalized_name"],new["entity_type"],new["status"],new["version"],dump(new),entity_id))
        conn.execute("INSERT INTO review_log(entity_id,action,actor,note,at) VALUES (?,?,?,?,?)",(entity_id,"revise",actor,reason,now()))
        return new
