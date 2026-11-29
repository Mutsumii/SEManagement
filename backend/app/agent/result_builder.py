"""Evidence-grounded report synthesis and strict contract guardrails (Section 7.2–7.6)."""
from __future__ import annotations

import copy
from typing import Any

from .config import STANDARD_COMPARISON_DIMENSIONS
from .executor import ExecutionState
from .model_client import ModelClient
from .planner import ResearchPlanContext
from .prompts import SYNTHESIS_SYSTEM_PROMPT, build_synthesis_user_prompt
from .schemas import (
    AgentResponse,
    ComparisonCell,
    ComparisonColumn,
    ComparisonRow,
    ComparisonTable,
    ErrorDetail,
    MissingInfoItem,
    ReportSection,
)


def _sanitize_comparison_table(
    table: ComparisonTable,
    verified_citation_ids: set[str],
    warnings: list[str],
) -> ComparisonTable:
    """Ensure every comparison cell obeys frozen contract & citation integrity rules."""
    if not table.columns and not table.rows:
        return ComparisonTable(columns=[], rows=[])

    column_ids = {c.entity_id for c in table.columns}
    sanitized_rows: list[ComparisonRow] = []
    for row in table.rows:
        sanitized_cells: list[ComparisonCell] = []
        for cell in row.values:
            if cell.entity_id not in column_ids:
                continue
            filtered_eids = [eid for eid in cell.evidence_ids if eid in verified_citation_ids]
            removed_eids = [eid for eid in cell.evidence_ids if eid not in verified_citation_ids]
            if removed_eids:
                msg = (
                    f"比较表维度 '{row.dimension}'（实体 {cell.entity_id}）的证据 "
                    f"{', '.join(removed_eids)} 未能通过证据接口核实，已移除引用并降级标注。"
                )
                if msg not in warnings:
                    warnings.append(msg)

            status = cell.status
            value = cell.value
            display_value = cell.display_value
            if status == "missing":
                value = None
                filtered_eids = []
            elif status == "available" and not filtered_eids:
                status = "not_comparable"
                display_value = f"{display_value}（缺少已核实证据）"
                msg = (
                    f"比较表维度 '{row.dimension}'（实体 {cell.entity_id}）"
                    "没有已核实证据，available 状态已降级为 not_comparable。"
                )
                if msg not in warnings:
                    warnings.append(msg)
            elif removed_eids and not filtered_eids:
                status = "not_comparable"
                display_value = f"{display_value}（证据未核实）"

            sanitized_cells.append(
                ComparisonCell(
                    entity_id=cell.entity_id,
                    value=value,
                    display_value=display_value,
                    status=status,
                    evidence_ids=filtered_eids,
                )
            )
        sanitized_rows.append(
            ComparisonRow(
                dimension=row.dimension,
                display_name=row.display_name,
                unit=row.unit,
                values=sanitized_cells,
            )
        )
    return ComparisonTable(columns=list(table.columns), rows=sanitized_rows)


def _build_fallback_comparison_from_entities(
    state: ExecutionState,
    dimensions: list[str],
    verified_citation_ids: set[str],
) -> ComparisonTable:
    """If >=2 entities were loaded via get_entity without compare_entities, build structured table."""
    if state.comparison_table.columns or len(state.entity_details) < 2:
        return state.comparison_table

    entities = list(state.entity_details.values())
    columns = [
        ComparisonColumn(entity_id=e["entity_id"], name=e["name"]) for e in entities
    ]

    candidate_dims = list(dimensions)
    if not candidate_dims:
        seen: list[str] = []
        for ent in entities:
            for attr in ent.get("attributes", []):
                k = attr["comparison_key"]
                if k not in seen:
                    seen.append(k)
        candidate_dims = seen

    rows: list[ComparisonRow] = []
    for dim in candidate_dims:
        std = STANDARD_COMPARISON_DIMENSIONS.get(dim, {})
        display_name = str(std.get("display_name") or dim)
        observed_units: set[str] = set()
        attrs_per_ent: dict[str, list[dict[str, Any]]] = {}

        for ent in entities:
            matches = [a for a in ent.get("attributes", []) if a["comparison_key"] == dim]
            attrs_per_ent[ent["entity_id"]] = matches
            for m in matches:
                if m.get("unit"):
                    observed_units.add(m["unit"])
                if m.get("display_name"):
                    display_name = m["display_name"]

        unit_mismatch = len(observed_units) > 1
        if unit_mismatch:
            state.add_warning(
                f"维度 '{dim}' 存在不一致单位 ({', '.join(sorted(observed_units))})，不可直接数值比较。"
            )
        row_unit = None if unit_mismatch else (next(iter(observed_units), None) or std.get("unit"))

        cells: list[ComparisonCell] = []
        for ent in entities:
            eid = ent["entity_id"]
            matches = attrs_per_ent[eid]
            if not matches:
                state.add_missing(
                    eid,
                    dim,
                    "当前已发布知识库中未找到该维度的可靠来源数据。",
                )
                cells.append(
                    ComparisonCell(
                        entity_id=eid,
                        value=None,
                        display_value="未找到可靠数据",
                        status="missing",
                        evidence_ids=[],
                    )
                )
            elif len(matches) > 1:
                ev_ids: list[str] = []
                parts: list[str] = []
                for m in matches:
                    for ev_id in m.get("evidence_ids", []):
                        if ev_id in verified_citation_ids and ev_id not in ev_ids:
                            ev_ids.append(ev_id)
                    u = f" {m['unit']}" if m.get("unit") else ""
                    parts.append(f"{m['value']}{u}")
                cells.append(
                    ComparisonCell(
                        entity_id=eid,
                        value=None,
                        display_value=f"来源冲突: {' / '.join(parts)}",
                        status="not_comparable",
                        evidence_ids=ev_ids,
                    )
                )
            else:
                attr = matches[0]
                ev_ids = [
                    ev_id
                    for ev_id in attr.get("evidence_ids", [])
                    if ev_id in verified_citation_ids
                ]
                u_suffix = f" {attr['unit']}" if attr.get("unit") else ""
                status = "not_comparable" if unit_mismatch else "available"
                if attr.get("normalized_value") is None and attr.get("value_type") == "number":
                    status = "not_comparable"
                cells.append(
                    ComparisonCell(
                        entity_id=eid,
                        value=attr["value"],
                        display_value=f"{attr['value']}{u_suffix}",
                        status=status,
                        evidence_ids=ev_ids,
                    )
                )
        rows.append(
            ComparisonRow(
                dimension=dim,
                display_name=display_name,
                unit=row_unit,
                values=cells,
            )
        )
    return ComparisonTable(columns=columns, rows=rows)


class ResultBuilder:
    """Synthesizes final structured AgentResponse with strict evidence & schema enforcement."""

    def __init__(self, model_client: ModelClient) -> None:
        self.model_client = model_client

    def build(
        self,
        *,
        task_id: str,
        query: str,
        plan_context: ResearchPlanContext,
        state: ExecutionState,
        timeout_seconds: float | None = None,
    ) -> AgentResponse:
        # If every tool call failed and zero verifiable entity/evidence data exists -> failed
        has_usable_data = bool(
            state.discovered_entities
            or state.entity_details
            or state.resolved_citations
            or state.comparison_table.rows
            or state.recommendation is not None
        )

        if state.succeeded_calls == 0 and state.failed_calls > 0 and not has_usable_data:
            first_error = next(
                (s.error for s in state.execution_steps if s.error is not None),
                ErrorDetail(
                    code="INTERNAL_ERROR",
                    message="所有专业工具调用均失败，无法形成有效研究结果。",
                    retryable=True,
                ),
            )
            return AgentResponse(
                task_id=task_id,
                status="failed",
                query=query,
                summary="专业工具调用全部失败，未能获取到可追溯的知识与证据，无法生成有效研究结论。",
                plan=state.plan_steps,
                steps=state.execution_steps,
                sections=[],
                comparison=ComparisonTable(columns=[], rows=[]),
                citations=[],
                missing_information=state.missing_information,
                warnings=state.warnings,
                error=first_error,
            )

        if state.timed_out and not has_usable_data:
            return AgentResponse(
                task_id=task_id,
                status="failed",
                query=query,
                summary="研究任务超出总执行时间上限且尚未获取到有效知识与证据。",
                plan=state.plan_steps,
                steps=state.execution_steps,
                sections=[],
                comparison=ComparisonTable(columns=[], rows=[]),
                citations=[],
                missing_information=state.missing_information,
                warnings=state.warnings,
                error=ErrorDetail(
                    code="RESEARCH_TIMEOUT",
                    message="Research task exceeded total execution timeout before retrieving usable evidence.",
                    retryable=True,
                ),
            )

        verified_citations_list = list(state.resolved_citations.values())
        verified_citation_ids = {c.evidence_id for c in verified_citations_list}
        recommendation: dict[str, Any] | None = None
        recommendation_interaction: dict[str, Any] | None = None
        recommendation_evidence_incomplete = False
        if state.recommendation is not None:
            raw_recommendation = copy.deepcopy(state.recommendation)
            raw_evidence_ids = set(raw_recommendation.get("evidence_ids", []))
            recommendation_evidence_incomplete = bool(
                raw_evidence_ids - verified_citation_ids
            )
            candidates = raw_recommendation.get("candidates") or []
            for candidate in candidates:
                candidate["evidence_ids"] = [
                    evidence_id
                    for evidence_id in candidate.get("evidence_ids", [])
                    if evidence_id in verified_citation_ids
                ]
            recommendation = {
                "status": raw_recommendation["status"],
                "target_entity_type": raw_recommendation["target_entity_type"],
                "normalized_requirements": raw_recommendation[
                    "normalized_requirements"
                ],
                "ranking_method": raw_recommendation["ranking_method"],
                "candidates": candidates,
                "excluded_candidates": raw_recommendation.get(
                    "excluded_candidates", []
                ),
                "explanation": raw_recommendation.get("explanation", ""),
                "evidence_ids": [
                    evidence_id
                    for evidence_id in raw_recommendation.get("evidence_ids", [])
                    if evidence_id in verified_citation_ids
                ],
            }
            recommendation_interaction = copy.deepcopy(
                state.recommendation_interaction
            )

        raw_comparison = _build_fallback_comparison_from_entities(
            state=state,
            dimensions=plan_context.dimensions,
            verified_citation_ids=verified_citation_ids,
        )
        comparison = _sanitize_comparison_table(
            table=raw_comparison,
            verified_citation_ids=verified_citation_ids,
            warnings=state.warnings,
        )

        # Prepare strictly grounded payload for LLM synthesis
        synthesis_prompt = build_synthesis_user_prompt(
            query=query,
            task_type=plan_context.task_type,
            effective_constraints=plan_context.effective_constraints,
            entities=list(state.entity_details.values())
            or list(state.discovered_entities.values()),
            comparison=comparison.model_dump(mode="json"),
            verified_citations=[c.model_dump(mode="json") for c in verified_citations_list],
            missing_information=[m.model_dump(mode="json") for m in state.missing_information],
            warnings=list(state.warnings),
            step_summaries=[s.model_dump(mode="json") for s in state.execution_steps],
        )

        if recommendation is not None:
            raw_synthesis = {
                "summary": recommendation["explanation"],
                "sections": [],
            }
        else:
            raw_synthesis = self.model_client.complete_json(
                system_prompt=SYNTHESIS_SYSTEM_PROMPT,
                user_prompt=synthesis_prompt,
                temperature=0.1,
                timeout_seconds=timeout_seconds,
            )

        summary = str(raw_synthesis.get("summary") or "").strip()
        if recommendation is not None:
            summary = recommendation["explanation"] or summary
        if not summary:
            summary = "已基于当前已发布知识库和可核实证据整理研究结果，请结合引用与信息缺口查看详情。"

        sections: list[ReportSection] = []
        raw_sections = raw_synthesis.get("sections")
        if isinstance(raw_sections, list):
            for sec in raw_sections:
                if not isinstance(sec, dict):
                    continue
                title = str(sec.get("title") or "").strip()
                content = str(sec.get("content") or "").strip()
                if not title:
                    continue
                raw_cids = sec.get("citation_ids")
                valid_cids: list[str] = []
                invalid_cids: list[str] = []
                if isinstance(raw_cids, list):
                    for cid in raw_cids:
                        if not isinstance(cid, str):
                            continue
                        if cid in verified_citation_ids:
                            if cid not in valid_cids:
                                valid_cids.append(cid)
                        else:
                            invalid_cids.append(cid)
                if invalid_cids:
                    state.add_warning(
                        f"章节「{title}」中过滤了无法在已核实证据中解析的引用 ID：{', '.join(invalid_cids)}。"
                    )
                sections.append(
                    ReportSection(title=title, content=content, citation_ids=valid_cids)
                )

        if not sections:
            sections.append(
                ReportSection(
                    title="研究结论与来源事实",
                    content=summary,
                    citation_ids=list(verified_citation_ids),
                )
            )
        if recommendation is not None:
            sections = [
                ReportSection(
                    title="推荐结论与依据",
                    content=recommendation["explanation"],
                    citation_ids=list(recommendation["evidence_ids"]),
                )
            ]

        # Merge any additional missing_information from synthesis
        raw_extra_missing = raw_synthesis.get("additional_missing_information")
        if isinstance(raw_extra_missing, list):
            for item in raw_extra_missing:
                if not isinstance(item, dict):
                    continue
                field_name = str(item.get("field") or "").strip()
                reason = str(item.get("reason") or "").strip()
                ent_id = item.get("entity_id")
                if ent_id is not None and (
                    not isinstance(ent_id, str) or not ent_id.strip()
                ):
                    ent_id = None
                if field_name and reason:
                    state.add_missing(ent_id, field_name, reason)

        raw_extra_warnings = raw_synthesis.get("additional_warnings")
        if isinstance(raw_extra_warnings, list):
            for w in raw_extra_warnings:
                if isinstance(w, str) and w.strip():
                    state.add_warning(w.strip())

        if (
            plan_context.effective_constraints.get("must_include_evidence", True)
            and not verified_citations_list
        ):
            state.add_warning(
                "本次任务未能获取到可核实的来源证据，请谨慎参考结论并核对知识库覆盖范围。"
            )

        # Determine completed vs partial accurately (Section 7.4 & 21.5 #9)
        is_partial = (
            state.failed_calls > 0
            or state.budget_exhausted
            or state.timed_out
            or bool(state.unresolved_evidence_ids)
            or (
                recommendation is not None
                and (
                    recommendation["status"] != "ranked"
                    or not recommendation["evidence_ids"]
                    or recommendation_evidence_incomplete
                )
            )
        )
        status = "partial" if is_partial else "completed"

        return AgentResponse(
            task_id=task_id,
            status=status,
            query=query,
            summary=summary,
            plan=state.plan_steps,
            steps=state.execution_steps,
            sections=sections,
            comparison=comparison,
            citations=verified_citations_list,
            missing_information=state.missing_information,
            warnings=state.warnings,
            error=None,
            interaction=recommendation_interaction,
            recommendation=recommendation,
        )
