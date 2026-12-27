"""Server-scoped research session and verified prior-result projection."""

from __future__ import annotations

import copy
import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import Request, Response

from ..db.database import connect
from ..db.repositories import knowledge as repo

SESSION_COOKIE = "g02_research_session"
COOKIE_PATH = "/api/v1"
MAX_PROJECTED_CANDIDATES = 20


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _session_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _plausible_token(token: str | None) -> bool:
    return bool(token and 32 <= len(token) <= 128 and all(
        char.isalnum() or char in "-_" for char in token
    ))


def ensure_research_session(request: Request, response: Response) -> str:
    """Bind this HTTP exchange to a server-issued opaque session token."""
    token = request.cookies.get(SESSION_COOKIE)
    now = _now()
    with connect(write=True) as conn:
        if _plausible_token(token):
            row = conn.execute(
                "SELECT session_hash FROM research_sessions WHERE session_hash=?",
                (_session_hash(token),),
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE research_sessions SET last_seen_at=? WHERE session_hash=?",
                    (now, row["session_hash"]),
                )
                return token
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO research_sessions(session_hash,created_at,last_seen_at) VALUES (?,?,?)",
            (_session_hash(token), now, now),
        )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        path=COOKIE_PATH,
    )
    return token


def bind_recommendation_result(
    session_token: str,
    response_body: dict[str, Any],
) -> str | None:
    """Bind a recommendation-bearing response to its server-owned session."""
    if not isinstance(response_body.get("recommendation"), dict):
        return None
    stored = copy.deepcopy(response_body)
    stored.pop("result_ref", None)
    result_ref = "result_" + secrets.token_urlsafe(18)
    now = _now()
    with connect(write=True) as conn:
        session_row = conn.execute(
            "SELECT 1 FROM research_sessions WHERE session_hash=?",
            (_session_hash(session_token),),
        ).fetchone()
        if session_row is None:
            return None
        conn.execute(
            "INSERT INTO research_result_bindings(result_ref,session_hash,response,created_at) "
            "VALUES (?,?,?,?)",
            (
                result_ref,
                _session_hash(session_token),
                json.dumps(stored, ensure_ascii=False, sort_keys=True),
                now,
            ),
        )
    return result_ref


def resolve_verified_history(
    session_token: str | None,
    result_ref: str | None,
) -> dict[str, Any] | None:
    """Resolve only a result bound to the current server-issued session."""
    if not _plausible_token(session_token) or not result_ref:
        return None
    with connect() as conn:
        row = conn.execute(
            """SELECT response FROM research_result_bindings
               WHERE result_ref=? AND session_hash=?""",
            (result_ref, _session_hash(session_token)),
        ).fetchone()
    if not row:
        return None
    try:
        stored = json.loads(row["response"])
    except (TypeError, json.JSONDecodeError):
        return None
    return project_verified_history(stored)


def reset_research_session(request: Request, response: Response) -> bool:
    """Invalidate the current session bindings and clear its browser cookie."""
    token = request.cookies.get(SESSION_COOKIE)
    invalidated = False
    if _plausible_token(token):
        with connect(write=True) as conn:
            cursor = conn.execute(
                "DELETE FROM research_sessions WHERE session_hash=?",
                (_session_hash(token),),
            )
            invalidated = cursor.rowcount > 0
    response.delete_cookie(
        key=SESSION_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
    )
    return invalidated


def project_verified_history(response_body: dict[str, Any]) -> dict[str, Any] | None:
    """Project a stored recommendation result without promoting it to current facts."""
    recommendation = response_body.get("recommendation")
    if not isinstance(recommendation, dict):
        return None
    candidates = [
        item for item in recommendation.get("candidates") or []
        if isinstance(item, dict)
    ]
    projected_candidates = candidates[:MAX_PROJECTED_CANDIDATES]
    requirements = recommendation.get("normalized_requirements") or {}
    return {
        "scope": "historical_display_only",
        "display_marker": "previous-result-1",
        "recorded_query": response_body.get("query"),
        "recorded_recommendation_status": recommendation.get("status"),
        "display_order": [
            {
                "position": index,
                "entity_id": candidate.get("entity_id"),
                "name": candidate.get("name"),
                "rank": candidate.get("rank"),
            }
            for index, candidate in enumerate(projected_candidates, start=1)
        ],
        "display_coverage": {
            "complete": len(candidates) <= MAX_PROJECTED_CANDIDATES,
            "projected_count": len(projected_candidates),
            "original_count": len(candidates),
            "limit": MAX_PROJECTED_CANDIDATES,
        },
        "hard_constraints": copy.deepcopy(requirements.get("hard_constraints") or []),
        "soft_preferences": copy.deepcopy(requirements.get("soft_preferences") or []),
        "candidate_preferences": [
            {
                "entity_id": candidate.get("entity_id"),
                "name": candidate.get("name"),
                "rank": candidate.get("rank"),
                "preference_summary": copy.deepcopy(
                    candidate.get("preference_summary") or []
                ),
            }
            for candidate in projected_candidates
        ],
        "limitations": [
            "This is the server-verified past displayed result, not current published knowledge.",
            "Use current tools to validate current facts; do not copy historical ranks into current citations.",
        ],
    }


def enforce_current_visibility(
    response_body: dict[str, Any],
    *,
    ranking_is_current: bool | None = None,
) -> dict[str, Any]:
    """Final structured visibility check at HTTP delivery time.

    This deliberately does not scan free text. It removes only structured
    citations/cells/candidates that stopped being currently visible while the
    research was running.
    """
    cleaned = copy.deepcopy(response_body)
    citations = [
        item for item in cleaned.get("citations") or [] if isinstance(item, dict)
    ]
    evidence_ids = {
        str(item.get("evidence_id"))
        for item in citations
        if item.get("evidence_id")
    }
    recommendation = cleaned.get("recommendation")
    candidate_ids: set[str] = set()
    excluded_ids: set[str] = set()
    if isinstance(recommendation, dict):
        candidate_ids = {
            str(item.get("entity_id"))
            for item in recommendation.get("candidates") or []
            if isinstance(item, dict) and item.get("entity_id")
        }
        for candidate in recommendation.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            evidence_ids.update(
                str(item)
                for item in candidate.get("evidence_ids") or []
            )
        excluded_ids = {
            str(item.get("entity_id"))
            for item in recommendation.get("excluded_candidates") or []
            if isinstance(item, dict) and item.get("entity_id")
        }
        evidence_ids.update(
            str(item)
            for item in recommendation.get("evidence_ids") or []
        )

    comparison = cleaned.get("comparison") or {}
    column_ids = {
        str(item.get("entity_id"))
        for item in comparison.get("columns") or []
        if isinstance(item, dict) and item.get("entity_id")
    }
    for row in comparison.get("rows") or []:
        if not isinstance(row, dict):
            continue
        for cell in row.get("values") or []:
            if not isinstance(cell, dict):
                continue
            evidence_ids.update(
                str(item) for item in cell.get("evidence_ids") or []
            )

    with connect() as conn:
        visible_evidence = {
            evidence_id
            for evidence_id in evidence_ids
            if repo.evidence(conn, evidence_id) is not None
        }
        visible_entities = {
            entity_id
            for entity_id in candidate_ids | excluded_ids | column_ids
            if repo.entity(conn, entity_id) is not None
        }

    removed_evidence = sorted(evidence_ids - visible_evidence)
    if removed_evidence:
        cleaned["citations"] = [
            item
            for item in citations
            if str(item.get("evidence_id")) in visible_evidence
        ]
        for section in cleaned.get("sections") or []:
            if isinstance(section, dict):
                section["citation_ids"] = [
                    item
                    for item in section.get("citation_ids") or []
                    if str(item) in visible_evidence
                ]
        for step in cleaned.get("steps") or []:
            if isinstance(step, dict):
                step["evidence_ids"] = [
                    item
                    for item in step.get("evidence_ids") or []
                    if str(item) in visible_evidence
                ]
        for row in comparison.get("rows") or []:
            if not isinstance(row, dict):
                continue
            for cell in row.get("values") or []:
                if not isinstance(cell, dict):
                    continue
                cell["evidence_ids"] = [
                    item
                    for item in cell.get("evidence_ids") or []
                    if str(item) in visible_evidence
                ]
                if cell.get("status") == "available" and not cell["evidence_ids"]:
                    cell["status"] = "not_comparable"
                    cell["display_value"] = (
                        f"{cell.get('display_value') or ''}（当前证据不可用）"
                    )
        _append_warning(
            cleaned,
            f"最终交付前发现 {len(removed_evidence)} 条引用已不再当前可见，已从结构化引用中移除。",
        )

    removed_candidates = sorted(candidate_ids - visible_entities)
    removed_columns = sorted(column_ids - visible_entities)
    if removed_candidates or removed_columns:
        if isinstance(recommendation, dict):
            was_ranked = recommendation.get("status") == "ranked"
            recommendation["candidates"] = [
                candidate
                for candidate in recommendation.get("candidates") or []
                if isinstance(candidate, dict)
                and str(candidate.get("entity_id")) in visible_entities
            ]
            recommendation["excluded_candidates"] = [
                candidate
                for candidate in recommendation.get("excluded_candidates") or []
                if isinstance(candidate, dict)
                and str(candidate.get("entity_id")) in visible_entities
            ]
            for candidate in recommendation["candidates"]:
                candidate["evidence_ids"] = [
                    item
                    for item in candidate.get("evidence_ids") or []
                    if str(item) in visible_evidence
                ]
            recommendation["evidence_ids"] = [
                item
                for item in recommendation.get("evidence_ids") or []
                if str(item) in visible_evidence
            ]
            ranking_dependencies_lost = removed_candidates or any(
                not candidate.get("evidence_ids")
                for candidate in recommendation["candidates"]
            )
            if was_ranked and (
                ranking_dependencies_lost or ranking_is_current is False
            ):
                _invalidate_ranking(
                    recommendation,
                    "候选、排序条件或依据在本轮生成后已变化，"
                    "原排名已失效，请重新研究。",
                )
        if removed_columns:
            comparison["columns"] = [
                item
                for item in comparison.get("columns") or []
                if isinstance(item, dict)
                and str(item.get("entity_id")) in visible_entities
            ]
            for row in comparison.get("rows") or []:
                if isinstance(row, dict):
                    row["values"] = [
                        item
                        for item in row.get("values") or []
                        if isinstance(item, dict)
                        and str(item.get("entity_id")) in visible_entities
                    ]
        _append_warning(
            cleaned,
            f"最终交付前发现 {len(set(removed_candidates + removed_columns))} 个对象已不再当前可见，已从结构化结果中移除。",
        )
    elif (
        isinstance(recommendation, dict)
        and recommendation.get("status") == "ranked"
        and ranking_is_current is False
    ):
        _invalidate_ranking(
            recommendation,
            "候选、排序条件或依据在本轮生成后已变化，原排名已失效，请重新研究。",
        )
        _append_warning(
            cleaned,
            "最终交付前重算排序与本轮结果不一致，原排名已整体撤下。",
        )
    return cleaned


def _append_warning(response_body: dict[str, Any], warning: str) -> None:
    warnings = response_body.setdefault("warnings", [])
    if isinstance(warnings, list) and warning not in warnings:
        warnings.append(warning)


def _invalidate_ranking(
    recommendation: dict[str, Any],
    explanation: str,
) -> None:
    recommendation["status"] = "insufficient_data"
    recommendation["ranking_method"] = "none"
    recommendation["candidates"] = []
    recommendation["evidence_ids"] = []
    recommendation["explanation"] = explanation
