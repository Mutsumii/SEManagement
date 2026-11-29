"""Recommendation and session feedback REST endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...core.errors import envelope
from ...services.recommendation import (
    RecommendationError,
    RecommendationService,
    get_session_preferences,
    store_feedback,
)

router = APIRouter()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecommendationRun(StrictModel):
    query: str = Field(min_length=1, max_length=5000)
    recommendation_context: dict[str, Any] | None = None


class FeedbackRequest(StrictModel):
    task_id: str = Field(min_length=1, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    feedback_type: str
    selected_entity_ids: list[str] = Field(default_factory=list)
    rejected_entity_ids: list[str] = Field(default_factory=list)
    preference_updates: dict[str, Any] | None = None
    comment: str | None = None

    @field_validator("feedback_type")
    @classmethod
    def _feedback_type(cls, value: str) -> str:
        if value not in {"accept", "reject", "modify_constraints", "other"}:
            raise ValueError("invalid feedback_type")
        return value


@router.post("/recommendations/run", operation_id="runRecommendation")
def run_recommendation(body: RecommendationRun):
    return RecommendationService().recommend(
        body.query, body.recommendation_context
    )


@router.post("/research/feedback", operation_id="submitRecommendationFeedback")
def submit_feedback(body: FeedbackRequest):
    return envelope(store_feedback(body.model_dump(mode="json")))


@router.get(
    "/research/session-preferences/{session_id}",
    operation_id="getSessionPreferences",
)
def session_preferences(session_id: str):
    return envelope(get_session_preferences(session_id))
