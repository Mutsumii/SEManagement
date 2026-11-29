"""Admin APIs for controlled source monitoring and knowledge candidates."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...core.errors import envelope
from ...services.ingestion import (
    accept_candidate,
    get_candidate,
    get_run,
    list_candidates,
    list_runs,
    list_watches,
    reject_candidate,
    sync_watch,
    upsert_watch,
)

router = APIRouter()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DataSourceBody(StrictModel):
    watch_id: str | None = None
    name: str = Field(min_length=1, max_length=300)
    source_type: Literal[
        "official_web_page",
        "official_document",
        "release_feed",
        "api",
        "manual_upload",
    ]
    url: str | None = None
    access_mode: Literal["rss", "api", "html", "manual"]
    poll_interval_minutes: int | None = Field(default=None, ge=1)
    enabled: bool = True
    trust_level: str = "official"
    candidate_entity_type: Literal["industry", "product", "technology"] = "technology"
    candidate_category: str | None = None
    entity_name_override: str | None = None


class AcceptBody(StrictModel):
    reviewed_by: str = Field(min_length=1)

    @field_validator("reviewed_by")
    @classmethod
    def _nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reviewed_by must not be blank")
        return value


class RejectBody(AcceptBody):
    reason: str = Field(min_length=1)


@router.get("/admin/data-sources", operation_id="listDataSourceWatches")
def get_data_sources():
    return envelope({"items": list_watches()})


@router.post("/admin/data-sources", operation_id="upsertDataSourceWatch")
def post_data_source(body: DataSourceBody):
    return envelope(upsert_watch(body.model_dump(mode="json")))


@router.post(
    "/admin/data-sources/{watch_id}/sync",
    operation_id="syncDataSourceWatch",
)
def post_sync(watch_id: str):
    return envelope(sync_watch(watch_id))


@router.get("/admin/ingestion-runs", operation_id="listIngestionRuns")
def get_ingestion_runs(watch_id: str | None = None, limit: int = 50):
    return envelope({"items": list_runs(watch_id, min(max(limit, 1), 200))})


@router.get(
    "/admin/ingestion-runs/{run_id}",
    operation_id="getIngestionRun",
)
def get_ingestion_run(run_id: str):
    return envelope(get_run(run_id))


@router.get(
    "/admin/knowledge-candidates",
    operation_id="listKnowledgeCandidates",
)
def get_candidates(status: str | None = None):
    return envelope({"items": list_candidates(status)})


@router.get(
    "/admin/knowledge-candidates/{candidate_id}",
    operation_id="getKnowledgeCandidate",
)
def get_candidate_detail(candidate_id: str):
    return envelope(get_candidate(candidate_id))


@router.post(
    "/admin/knowledge-candidates/{candidate_id}/accept",
    operation_id="acceptKnowledgeCandidate",
)
def post_accept(candidate_id: str, body: AcceptBody):
    return envelope(accept_candidate(candidate_id, body.reviewed_by))


@router.post(
    "/admin/knowledge-candidates/{candidate_id}/reject",
    operation_id="rejectKnowledgeCandidate",
)
def post_reject(candidate_id: str, body: RejectBody):
    return envelope(
        reject_candidate(candidate_id, body.reviewed_by, body.reason)
    )
