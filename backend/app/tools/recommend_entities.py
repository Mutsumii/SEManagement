"""Read-only professional tool for evidence-grounded entity recommendations."""

from __future__ import annotations

from ..services.recommendation import RecommendationService
from .contracts import RecommendEntitiesInput, ToolResult, success


def recommend_entities(args: RecommendEntitiesInput) -> ToolResult:
    result = RecommendationService().recommend(
        args.query,
        args.model_dump(mode="json", exclude_none=True),
    )
    recommendation = result["recommendation"]
    candidates = recommendation["candidates"]
    data = {
        "status": recommendation["status"],
        "target_entity_type": recommendation["target_entity_type"],
        "recommendation_task_id": result.get("task_id"),
        "normalized_requirements": recommendation["normalized_requirements"],
        "ranking_method": recommendation["ranking_method"],
        "candidate_count": len(candidates),
        "candidates": candidates,
        "excluded_candidates": recommendation["excluded_candidates"],
        "missing_information": result["missing_information"],
        "interaction": result["interaction"],
        "explanation": recommendation["explanation"],
        "evidence_ids": recommendation["evidence_ids"],
    }
    missing_fields = []
    for item in result["missing_information"]:
        field = str(item.get("field") or "")
        entity_id = item.get("entity_id")
        if field:
            missing_fields.append(
                f"{entity_id}:{field}" if entity_id else field
            )
    return success(
        "recommend_entities",
        data,
        evidence=data["evidence_ids"],
        missing=missing_fields,
        warnings=result["warnings"],
    )
