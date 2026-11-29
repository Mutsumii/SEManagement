"""Relation and document-chunk endpoints introduced by the upgrade."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from ...core.errors import envelope
from ...services.relations import (
    create_relation,
    list_published_relations,
    list_relations,
    publish_relation,
)
from ...services.retrieval import search_document_chunks

router = APIRouter()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RelationBody(StrictModel):
    relation_id: str | None = None
    subject_entity_id: str
    predicate: str
    object_entity_id: str
    qualifiers: dict[str, Any] | None = None
    evidence_ids: list[str] = Field(min_length=1)


@router.get(
    "/knowledge/entities/{entity_id}/relations",
    operation_id="listEntityRelations",
)
def get_entity_relations(entity_id: str):
    return envelope({"items": list_published_relations(entity_id)})


@router.get("/admin/relations", operation_id="listRelations")
def get_relations(status: str | None = None):
    return envelope({"items": list_relations(status)})


@router.post("/admin/relations", operation_id="createRelation")
def post_relation(body: RelationBody):
    return envelope(create_relation(body.model_dump(mode="json")))


@router.post(
    "/admin/relations/{relation_id}/publish",
    operation_id="publishRelation",
)
def post_publish_relation(relation_id: str):
    return envelope(publish_relation(relation_id))


@router.get("/knowledge/chunks", operation_id="searchDocumentChunks")
def get_document_chunks(
    query: str = Query(min_length=1, max_length=1000),
    limit: int = Query(10, ge=1, le=50),
):
    return envelope({"items": search_document_chunks(query, limit)})
