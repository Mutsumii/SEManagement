"""Protected delivery for history-bearing and recommendation responses.

The model may select and order server-owned fragments. It cannot supply the
claim text, values, ranks, or citations used in a protected response.
"""
from __future__ import annotations

import copy
from typing import Any

from ..db.database import connect
from ..db.repositories import knowledge as repo
from .recommendation import RecommendationService


def _fact_text(entity: dict[str, Any], attribute: dict[str, Any]) -> str:
    name = str(entity.get("name") or entity.get("entity_id"))
    label = str(attribute.get("display_name") or attribute.get("key"))
    unit = f" {attribute['unit']}" if attribute.get("unit") else ""
    return f"{name}的{label}为 {attribute.get('value')}{unit}。"


def _current_fact(conn, fact: dict[str, Any]) -> bool:
    entity = repo.entity(conn, fact["entity_id"])
    if not entity or entity.get("version") != fact["version"]:
        return False
    attribute = next(
        (
            item
            for item in entity.get("attributes") or []
            if item.get("attribute_id") == fact["attribute_id"]
        ),
        None,
    )
    if not attribute:
        return False
    if any(
        attribute.get(key) != fact.get(key)
        for key in (
            "key",
            "display_name",
            "value",
            "unit",
            "value_type",
            "notes",
        )
    ):
        return False
    if set(attribute.get("evidence_ids") or []) != set(fact["evidence_ids"]):
        return False
    for evidence_id in fact["evidence_ids"]:
        evidence = repo.evidence(conn, evidence_id)
        if not evidence:
            return False
        if (
            evidence.get("entity_id") != fact["entity_id"]
            or evidence.get("attribute_id") != fact["attribute_id"]
        ):
            return False
    return True


def _current_pick_ranking(conn, picks: dict[str, dict[str, Any]]) -> bool:
    if not picks:
        return False
    for pick in picks.values():
        entity = repo.entity(conn, pick["entity_id"])
        if not entity:
            return False
        for evidence_id in pick["evidence_ids"]:
            evidence = repo.evidence(conn, evidence_id)
            if not evidence or evidence.get("entity_id") != pick["entity_id"]:
                return False
    return True


def _recommendation_signature(recommendation: dict[str, Any]) -> dict[str, Any]:
    """Capture every deterministic field that can change eligibility or order."""

    return copy.deepcopy(
        {
            "status": recommendation.get("status"),
            "target_entity_type": recommendation.get("target_entity_type"),
            "ranking_method": recommendation.get("ranking_method"),
            "normalized_requirements": recommendation.get(
                "normalized_requirements"
            ),
            "candidates": [
                {
                    key: candidate.get(key)
                    for key in (
                        "rank",
                        "entity_id",
                        "name",
                        "eligibility",
                        "matched_constraints",
                        "violated_constraints",
                        "unknown_constraints",
                        "preference_summary",
                        "score",
                        "evidence_ids",
                        "reason",
                    )
                }
                for candidate in recommendation.get("candidates") or []
                if isinstance(candidate, dict)
            ],
            "excluded_candidates": recommendation.get("excluded_candidates")
            or [],
        }
    )


def _ranking_check_from_state(
    state: Any,
    recommendation: dict[str, Any],
) -> dict[str, Any] | None:
    request = getattr(state, "recommendation_request", None)
    if not isinstance(request, dict):
        return None
    query = request.get("query")
    if not isinstance(query, str) or not query.strip():
        return None
    context = {
        key: copy.deepcopy(value)
        for key, value in request.items()
        if key != "query"
    }
    return {
        "query": query,
        "context": context,
        "expected": _recommendation_signature(recommendation),
    }


def _ranking_matches_expected(
    *,
    query: str,
    context: dict[str, Any],
    expected: dict[str, Any],
) -> bool:
    try:
        current = RecommendationService().recommend(
            query,
            copy.deepcopy(context),
            persist=False,
        )
    except Exception:
        return False
    recommendation = current.get("recommendation")
    if not isinstance(recommendation, dict):
        return False
    return _recommendation_signature(recommendation) == expected


def _ranking_check_is_current(check: Any) -> bool:
    if not isinstance(check, dict):
        return False
    query = check.get("query")
    context = check.get("context")
    expected = check.get("expected")
    if (
        not isinstance(query, str)
        or not isinstance(context, dict)
        or not isinstance(expected, dict)
    ):
        return False
    return _ranking_matches_expected(
        query=query,
        context=context,
        expected=expected,
    )


def recommendation_is_current(
    response_body: dict[str, Any],
    *,
    query: str,
    context: dict[str, Any] | None,
) -> bool:
    """Re-run deterministic ranking without persistence and compare its snapshot."""

    recommendation = response_body.get("recommendation")
    if not isinstance(recommendation, dict):
        return False
    return _ranking_matches_expected(
        query=query,
        context=copy.deepcopy(context or {}),
        expected=_recommendation_signature(recommendation),
    )


def build_protected_materials(
    state: Any,
    verified_history: dict[str, Any] | None,
) -> dict[str, Any]:
    """Capture request-owned past rows, verified facts, and current picks."""
    history: dict[str, dict[str, Any]] = {}
    if isinstance(verified_history, dict):
        for item in verified_history.get("display_order") or []:
            if not isinstance(item, dict):
                continue
            position = item.get("position")
            rank = item.get("rank")
            label = item.get("name")
            if position is None or rank is None or not label:
                continue
            ref = f"past:{position}"
            history[ref] = {
                "kind": "history",
                "ref": ref,
                "label": str(label),
                "position": int(position),
                "rank": int(rank),
                "text": (
                    f"上次榜单第{position}行的{label}当时排第{rank}名。"
                ),
            }

    facts: dict[str, dict[str, Any]] = {}
    picks: dict[str, dict[str, Any]] = {}
    ranking_check: dict[str, Any] | None = None
    with connect() as conn:
        for entity_id, entity in state.entity_details.items():
            current_entity = repo.entity(conn, entity_id)
            if not current_entity or (
                current_entity.get("version") != entity.get("version")
            ):
                continue
            for attribute in entity.get("attributes") or []:
                evidence_ids = [
                    str(item)
                    for item in attribute.get("evidence_ids") or []
                    if str(item) in state.resolved_citations
                ]
                if not evidence_ids:
                    continue
                fact = {
                    "kind": "fact",
                    "ref": (
                        f"fact:{entity_id}:{attribute.get('attribute_id')}"
                    ),
                    "entity_id": entity_id,
                    "version": int(entity.get("version") or 0),
                    "attribute_id": attribute.get("attribute_id"),
                    "key": attribute.get("key"),
                    "display_name": attribute.get("display_name"),
                    "value": attribute.get("value"),
                    "unit": attribute.get("unit"),
                    "value_type": attribute.get("value_type"),
                    "notes": attribute.get("notes"),
                    "evidence_ids": list(dict.fromkeys(evidence_ids)),
                    "statement": _fact_text(entity, attribute),
                    "limit": (
                        str(attribute.get("notes")).strip()
                        if attribute.get("notes")
                        else "限当前已发布资料所载版本、单位和条件。"
                    ),
                }
                if _current_fact(conn, fact):
                    facts[fact["ref"]] = fact

        recommendation = state.recommendation
        if (
            isinstance(recommendation, dict)
            and recommendation.get("status") == "ranked"
        ):
            ranking_check = _ranking_check_from_state(state, recommendation)
            candidate_picks: dict[str, dict[str, Any]] = {}
            valid = True
            for candidate in recommendation.get("candidates") or []:
                if not isinstance(candidate, dict):
                    valid = False
                    break
                evidence_ids = [
                    str(item)
                    for item in candidate.get("evidence_ids") or []
                    if str(item) in state.resolved_citations
                ]
                if not evidence_ids:
                    valid = False
                    break
                pick = {
                    "kind": "pick",
                    "ref": f"pick:{candidate.get('entity_id')}",
                    "entity_id": candidate.get("entity_id"),
                    "label": candidate.get("name"),
                    "rank": candidate.get("rank"),
                    "evidence_ids": evidence_ids,
                    "text": (
                        f"本次已核实的排序中，{candidate.get('name')}"
                        f"位列第{candidate.get('rank')}名。"
                    ),
                }
                candidate_picks[pick["ref"]] = pick
            if valid and _current_pick_ranking(conn, candidate_picks):
                picks = candidate_picks

    if picks and not _ranking_check_is_current(ranking_check):
        # The complete snapshot must remain identical.  Dropping one candidate
        # from an old order would falsely preserve the remaining ranks.
        picks = {}

    return {
        "origin_marker": "server-protected-delivery",
        "history": history,
        "facts": facts,
        "picks": picks,
        "ranking_check": ranking_check,
    }


def protected_prompt_materials(materials: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in (materials.get("history") or {}).values():
        rows.append(
            {
                "kind": "history",
                "ref": item["ref"],
                "description": item["text"],
            }
        )
    for item in (materials.get("facts") or {}).values():
        rows.append(
            {
                "kind": "fact",
                "ref": item["ref"],
                "description": item["statement"] + " " + item["limit"],
            }
        )
    for item in (materials.get("picks") or {}).values():
        rows.append(
            {
                "kind": "pick",
                "ref": item["ref"],
                "description": item["text"],
            }
        )
    return rows


def refresh_protected_materials(materials: dict[str, Any]) -> dict[str, Any]:
    """Revalidate exact facts and the complete ranking before delivery."""
    fresh = copy.deepcopy(materials)
    with connect() as conn:
        fresh["facts"] = {
            ref: fact
            for ref, fact in (fresh.get("facts") or {}).items()
            if _current_fact(conn, fact)
        }
    if fresh.get("picks"):
        if (
            not _current_pick_ranking_without_transaction(fresh.get("picks") or {})
            or not _ranking_check_is_current(fresh.get("ranking_check"))
        ):
            fresh["picks"] = {}
    return fresh


def _current_pick_ranking_without_transaction(
    picks: dict[str, dict[str, Any]]
) -> bool:
    with connect() as conn:
        return _current_pick_ranking(conn, picks)


def default_plan(materials: dict[str, Any]) -> list[dict[str, str]]:
    """Select a safe, compact default plan when the model supplies none."""
    plan: list[dict[str, str]] = []
    picks = list((materials.get("picks") or {}).values())
    if picks:
        plan.extend({"kind": "pick", "ref": item["ref"]} for item in picks)
    else:
        plan.extend(
            {"kind": "history", "ref": item["ref"]}
            for item in list((materials.get("history") or {}).values())[:8]
        )
        plan.extend(
            {"kind": "fact", "ref": item["ref"]}
            for item in list((materials.get("facts") or {}).values())[:12]
        )
    return plan


def deliver(
    materials: dict[str, Any],
    plan: Any,
    *,
    recommendation_branch: bool = False,
) -> dict[str, Any]:
    """Accept only known server refs and render their immutable text."""
    fresh = refresh_protected_materials(materials)
    history = fresh.get("history") or {}
    facts = fresh.get("facts") or {}
    picks = fresh.get("picks") or {}
    rejected = 0
    if isinstance(plan, list) and 1 <= len(plan) <= 32:
        candidate_plan = plan
    else:
        candidate_plan = (
            [{"kind": "pick", "ref": item["ref"]} for item in picks.values()]
            if recommendation_branch
            else default_plan(fresh)
        )
        rejected = 1 if plan is not None else 0

    parts: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for choice in candidate_plan:
        if (
            not isinstance(choice, dict)
            or set(choice) != {"kind", "ref"}
            or not all(isinstance(value, str) for value in choice.values())
        ):
            rejected += 1
            continue
        key = (choice["kind"], choice["ref"])
        if key in seen:
            continue
        seen.add(key)
        if recommendation_branch and choice["kind"] != "pick":
            rejected += 1
            continue
        if choice["kind"] == "history" and choice["ref"] in history:
            item = history[choice["ref"]]
            parts.append(
                {
                    "kind": "history",
                    "text": item["text"],
                    "citations": [],
                }
            )
        elif choice["kind"] == "fact" and choice["ref"] in facts:
            item = facts[choice["ref"]]
            parts.append(
                {
                    "kind": "fact",
                    "text": item["statement"] + " " + item["limit"],
                    "citations": list(item["evidence_ids"]),
                }
            )
        elif choice["kind"] == "pick" and choice["ref"] in picks:
            item = picks[choice["ref"]]
            parts.append(
                {
                    "kind": "pick",
                    "text": item["text"],
                    "citations": list(item["evidence_ids"]),
                }
            )
        else:
            rejected += 1

    notice = (
        "部分依据不足，无法确认相应结论。"
        if rejected or not parts
        else ""
    )
    summary = "\n\n".join(
        [part["text"] for part in parts] + ([notice] if notice else [])
    )
    if recommendation_branch:
        citation_ids = list(
            dict.fromkeys(
                evidence_id
                for part in parts
                for evidence_id in part["citations"]
            )
        )
        sections = [
            {
                "title": "推荐结论与依据",
                "content": summary,
                "citation_ids": citation_ids,
            }
        ]
    else:
        title_map = {
            "history": "历史榜单",
            "fact": "当前已核实事实",
            "pick": "本轮推荐排序",
        }
        sections = [
            {
                "title": title_map[part["kind"]],
                "content": part["text"],
                "citation_ids": part["citations"],
            }
            for part in parts
        ]
        if not sections:
            sections = [
                {
                    "title": "依据不足",
                    "content": notice,
                    "citation_ids": [],
                }
            ]
    return {
        "summary": summary,
        "sections": sections,
        "rejected": rejected,
        "parts": parts,
        "notice": notice,
        "materials": fresh,
    }
