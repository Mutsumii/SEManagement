"""HTTP research boundary: delegate to Member 3's real Agent when integrated.

No stub research result is ever reported as completed. Public response is validated
against the frozen AgentResponse schema on every call.
"""
from pathlib import Path
from uuid import uuid4
import inspect
import json

from fastapi import APIRouter, Request, Response
from jsonschema import Draft202012Validator, FormatChecker

from ...db.repositories.knowledge import KnowledgeError
from ...core.errors import envelope
from ...services.research_history import (
    bind_recommendation_result,
    enforce_current_visibility,
    ensure_research_session,
    reset_research_session,
    resolve_verified_history,
)
from ...tools.registry import create_registry

router = APIRouter()
ROOT = Path(__file__).resolve().parents[4] / "contracts"
REQUEST = Draft202012Validator(json.loads((ROOT / "agent-request.schema.json").read_text(encoding="utf-8")), format_checker=FormatChecker())
RESPONSE = Draft202012Validator(json.loads((ROOT / "agent-response.schema.json").read_text(encoding="utf-8")), format_checker=FormatChecker())


def unavailable(query: str) -> dict:
    return {
        "task_id": "task_" + uuid4().hex,
        "status": "failed",
        "query": query,
        "summary": "Agent service is not connected",
        "plan": [],
        "steps": [],
        "sections": [],
        "comparison": {"columns": [], "rows": []},
        "citations": [],
        "missing_information": [],
        "warnings": [],
        "error": {
            "code": "LLM_UNAVAILABLE",
            "message": "Agent service is not connected",
            "retryable": True,
        },
    }


@router.post("/research/run", operation_id="runResearch")
def run_research(body: dict, request: Request, response: Response):
    errors = list(REQUEST.iter_errors(body))
    if errors:
        raise KnowledgeError("VALIDATION_ERROR", errors[0].message)

    session_token = ensure_research_session(request, response)
    verified_history = resolve_verified_history(
        session_token, body.get("previous_result_ref")
    )

    injected = getattr(request.app.state, "research_service", None)
    if injected is not None:
        if hasattr(injected, "run"):
            try:
                parameters = inspect.signature(injected.run).parameters
            except (TypeError, ValueError):
                parameters = {}
            if "verified_history" in parameters:
                result = injected.run(body, verified_history=verified_history)
            else:
                result = injected.run(body)
        else:
            result = injected(body, create_registry())
    else:
        try:
            from ...agent.service import AgentService
        except ModuleNotFoundError as exc:
            # During parallel development Member 3's agent may not be merged yet.
            # Other missing dependencies are genuine failures and must not be hidden.
            if exc.name not in {"app.agent", "app.agent.service"}:
                raise
            result = unavailable(body["query"])
        else:
            # This loads only Member 4's real tools (no mock fallback).
            # Agent owns the per-task registry, timeouts and execution records.
            result = AgentService.from_env(use_mock_tools=False).run(
                body,
                verified_history=verified_history,
            )

    if hasattr(result, "model_dump"):
        result = result.model_dump(mode="json")
    else:
        result = dict(result)
    if not RESPONSE.is_valid(result):
        raise KnowledgeError("INTERNAL_ERROR", "Agent response violates frozen contract", 500)
    result = enforce_current_visibility(result)
    if not RESPONSE.is_valid(result):
        raise KnowledgeError(
            "INTERNAL_ERROR",
            "Final visibility check violates response contract",
            500,
        )
    result_ref = bind_recommendation_result(session_token, result)
    if result_ref is not None:
        result["result_ref"] = result_ref
        if not RESPONSE.is_valid(result):
            raise KnowledgeError(
                "INTERNAL_ERROR",
                "Bound research response violates contract",
                500,
            )
    return result


@router.post("/research/session/reset", operation_id="resetResearchSession")
def reset_research_session_endpoint(request: Request, response: Response):
    reset_research_session(request, response)
    return envelope({"reset": True})
