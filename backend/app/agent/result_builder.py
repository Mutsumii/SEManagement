"""Evidence-grounded report synthesis and strict contract guardrails (Section 7.2–7.6)."""
from __future__ import annotations

import copy
import json
import re
from typing import Any

from .config import STANDARD_COMPARISON_DIMENSIONS
from .executor import ExecutionState
from .model_client import ModelClient
from .planner import ResearchPlanContext
from .prompts import SYNTHESIS_SYSTEM_PROMPT, build_synthesis_user_prompt
from ..services.protected_delivery import (
    build_protected_materials,
    deliver as deliver_protected,
    protected_prompt_materials,
)
from ..services.research_methods import bounded_selected_methods
from ..services.ontology import OntologyError, get_ontology_registry
from ..services.calculation import CalculationEngine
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


_PROTECTED_STEP_SUMMARIES = {
    "search_knowledge": "执行已发布知识的只读检索",
    "get_entity": "读取已发布实体的结构化属性",
    "get_evidence": "核实来源证据与定位信息",
    "compare_entities": "执行统一维度的结构化比较",
    "recommend_entities": "执行确定性候选筛选与排序",
}

_STABLE_ENTITY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def _resolve_missing_entity_id(
    raw_entity_id: Any,
    state: ExecutionState,
) -> tuple[str | None, bool]:
    """Resolve a model-supplied missing-item label without weakening the contract.

    The synthesis prompt asks for an entity_id, but a real model can repeat the
    human-readable entity name. Match names only against entities already
    returned by tools in this run. If no exact unique match exists, a free-form
    label becomes entity_id=None and a stable unknown ID may remain as an ID.
    The return flag says whether the original label was discarded.
    """

    if raw_entity_id is None:
        return None, False
    if not isinstance(raw_entity_id, str):
        return None, True
    value = raw_entity_id.strip()
    if not value:
        return None, False

    visible_entities = {
        **state.discovered_entities,
        **state.entity_details,
    }
    folded = value.casefold()
    for entity_id in visible_entities:
        if str(entity_id).casefold() == folded:
            return str(entity_id), False

    matches: set[str] = set()
    for entity_id, entity in visible_entities.items():
        labels = [
            entity.get("name"),
            entity.get("normalized_name"),
            *(entity.get("aliases") or []),
        ]
        if any(
            isinstance(label, str) and label.strip().casefold() == folded
            for label in labels
        ):
            matches.add(str(entity_id))
    if len(matches) == 1:
        return next(iter(matches)), False
    if _STABLE_ENTITY_ID_RE.fullmatch(value):
        return value, False
    return None, True


def _required_missing_fields(plan_context: ResearchPlanContext) -> set[str]:
    return {
        *STANDARD_COMPARISON_DIMENSIONS.keys(),
        "comparison_target",
        *plan_context.dimensions,
    }


def _missing_for_target_scope(
    missing: list[MissingInfoItem],
    *,
    target_entity_ids: set[str],
    required_fields: set[str],
    warnings: list[str],
) -> list[MissingInfoItem]:
    """Keep required gaps, while moving incidental coverage notes out of gaps."""

    if not target_entity_ids:
        return list(missing)
    kept: list[MissingInfoItem] = []
    for item in missing:
        if item.entity_id is not None and item.entity_id not in target_entity_ids:
            continue
        if item.field not in required_fields:
            note = f"知识库覆盖范围：{item.field}。{item.reason}"
            if note not in warnings:
                warnings.append(note)
            continue
        kept.append(item)
    return kept


def _restrict_comparison_table(
    table: ComparisonTable,
    target_entity_ids: set[str],
) -> ComparisonTable:
    """Keep only user targets; a single target needs no comparison table."""

    if not target_entity_ids:
        return table
    if len(target_entity_ids) < 2:
        return ComparisonTable(columns=[], rows=[])
    columns = [
        column
        for column in table.columns
        if column.entity_id in target_entity_ids
    ]
    if len(columns) < 2:
        return ComparisonTable(columns=[], rows=[])
    rows: list[ComparisonRow] = []
    for row in table.rows:
        cells = [
            cell
            for cell in row.values
            if cell.entity_id in target_entity_ids
        ]
        if len(cells) >= 2:
            rows.append(row.model_copy(update={"values": cells}))
    return ComparisonTable(columns=columns, rows=rows)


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
    if state.comparison_table.columns:
        return state.comparison_table

    entities = [
        entity
        for entity_id, entity in state.entity_details.items()
        if not state.target_entity_ids
        or entity_id in state.target_entity_ids
    ]
    if len(entities) < 2:
        return ComparisonTable(columns=[], rows=[])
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
        verified_history: dict[str, Any] | None = None,
    ) -> AgentResponse:
        # If every tool call failed and zero verifiable entity/evidence data exists -> failed
        has_usable_data = bool(
            state.discovered_entities
            or state.entity_details
            or state.resolved_citations
            or state.comparison_table.rows
            or state.recommendation is not None
        )

        if state.failed_calls > 0 and not has_usable_data:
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

        target_entity_ids = set(state.target_entity_ids)
        required_missing_fields = _required_missing_fields(plan_context)
        verified_citations_list = list(state.resolved_citations.values())
        if target_entity_ids and state.entity_evidence_ids:
            target_evidence_ids = {
                evidence_id
                for entity_id in target_entity_ids
                for evidence_id in state.entity_evidence_ids.get(entity_id, set())
            }
            if target_evidence_ids:
                target_scoped_citations = [
                    citation
                    for citation in verified_citations_list
                    if citation.evidence_id in target_evidence_ids
                ]
                if target_scoped_citations:
                    verified_citations_list = target_scoped_citations
        verified_citation_ids = {c.evidence_id for c in verified_citations_list}
        missing_for_prompt = _missing_for_target_scope(
            list(state.missing_information),
            target_entity_ids=target_entity_ids,
            required_fields=required_missing_fields,
            warnings=state.warnings,
        )
        synthesis_entities = (
            [
                entity
                for entity_id, entity in state.entity_details.items()
                if entity_id in target_entity_ids
            ]
            or [
                entity
                for entity_id, entity in state.discovered_entities.items()
                if entity_id in target_entity_ids
            ]
            if target_entity_ids
            else list(state.entity_details.values())
            or list(state.discovered_entities.values())
        )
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
                "recommendation_task_id": raw_recommendation.get(
                    "recommendation_task_id"
                ),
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
        raw_comparison = _restrict_comparison_table(
            raw_comparison,
            target_entity_ids,
        )
        comparison = _sanitize_comparison_table(
            table=raw_comparison,
            verified_citation_ids=verified_citation_ids,
            warnings=state.warnings,
        )
        recommendation_ranked = bool(
            recommendation is not None
            and recommendation.get("status") == "ranked"
        )
        protected_materials = (
            build_protected_materials(state, verified_history)
            if verified_history is not None or recommendation is not None
            else None
        )
        recommendation_current = bool(
            recommendation_ranked
            and protected_materials
            and protected_materials.get("picks")
        )
        if recommendation_ranked and not recommendation_current:
            invalidated_explanation = (
                "候选、排序条件或依据在本轮生成后已变化，"
                "原排名已失效，请重新研究。"
            )
            recommendation["status"] = "insufficient_data"
            recommendation["ranking_method"] = "none"
            recommendation["candidates"] = []
            recommendation["evidence_ids"] = []
            recommendation["explanation"] = invalidated_explanation
        protected_mode = (
            verified_history is not None or recommendation_current
        )
        if recommendation is not None and not recommendation_current:
            state.add_warning(
                f"确定性推荐未形成可用排名（{recommendation['status']}）："
                f"{recommendation['explanation']} "
                "本轮继续依据已核实的实体和比较结果回答，不虚构确定排名。"
            )
            unknowns = list(
                (recommendation.get("normalized_requirements") or {}).get(
                    "unknowns"
                )
                or []
            )
            if unknowns:
                state.add_missing(
                    None,
                    "推荐约束",
                    "继续澄清这些条件后才能形成确定排名："
                    + "、".join(str(item) for item in unknowns),
                )
        ontology_guidance = None
        try:
            ontology_guidance = get_ontology_registry().guidance(
                query,
                context_text=" ".join(
                    [
                        f"{entity.get('name') or ''} "
                        f"{entity.get('category') or ''} "
                        f"{entity.get('description') or ''}"
                        for entity in synthesis_entities
                    ]
                    + [
                        f"{attribute.get('key')} "
                        f"{attribute.get('display_name')} "
                        f"{attribute.get('notes') or ''}"
                        for entity in synthesis_entities
                        for attribute in entity.get("attributes") or []
                    ]
                ),
            )
        except OntologyError as exc:
            state.add_warning(
                f"领域词表不可用 ({exc.code})：{exc} 本轮保留原值边界。"
            )
        verified_calculations = CalculationEngine.refresh_results(
            state.calculations,
            state.observation_bindings,
        )
        if protected_mode and verified_calculations:
            state.add_warning(
                "受影响字段处于受保护交付路径，未开放派生计算片段；"
                "仅保留已核实的原值并说明限制。"
            )
            verified_calculations = []
        if state.material_requests and state.material_collection_status is None:
            state.add_warning(
                "已表达补证需求，但宿主没有可执行的隔离采集作用域；本次回答仅依据已发布资料。"
            )
        elif (
            isinstance(state.material_collection_status, dict)
            and state.material_collection_status.get("state")
            == "candidate_pending_review"
        ):
            state.add_warning(
                "补充材料已形成待审候选；审核发布前不会进入本次或后续正式研究。"
            )
        elif (
            isinstance(state.material_collection_status, dict)
            and state.material_collection_status.get("state")
            == "staged_pending"
        ):
            state.add_warning(
                "已联网检索到待进一步核实的外部资料，因未满足自动发布等级或存在冲突已隔离为待审候选，未覆盖正式知识。"
            )

        # Prepare strictly grounded payload for LLM synthesis
        selected_methods_for_synthesis = bounded_selected_methods(
            state.methods, state.method_order
        )
        synthesis_prompt = build_synthesis_user_prompt(
            query=query,
            task_type=plan_context.task_type,
            effective_constraints=plan_context.effective_constraints,
            entities=synthesis_entities,
            comparison=comparison.model_dump(mode="json"),
            verified_citations=[c.model_dump(mode="json") for c in verified_citations_list],
            missing_information=[m.model_dump(mode="json") for m in missing_for_prompt],
            warnings=list(state.warnings),
            step_summaries=[s.model_dump(mode="json") for s in state.execution_steps],
            verified_history=verified_history,
            protected_materials=(
                protected_prompt_materials(protected_materials)
                if protected_materials is not None
                else None
            ),
            selected_methods=selected_methods_for_synthesis,
            ontology_guidance=ontology_guidance,
            verified_calculations=verified_calculations,
            material_collection_status=state.material_collection_status,
        )

        if recommendation_current:
            state.finalize_method_delivery(
                "recommendation_path_skips_synthesis"
            )
            raw_synthesis = {
                "summary": recommendation["explanation"],
                "sections": [],
            }
        else:
            state.record_method_prompt(
                request_role="synthesis",
                method_candidates=[],
                selected_methods=selected_methods_for_synthesis,
            )
            state.synthesis_invoked = True
            raw_synthesis = self.model_client.complete_json(
                system_prompt=SYNTHESIS_SYSTEM_PROMPT,
                user_prompt=synthesis_prompt,
                temperature=0.1,
                timeout_seconds=timeout_seconds,
            )
        if not protected_mode and verified_calculations:
            current_calculations = CalculationEngine.refresh_results(
                state.calculations,
                state.observation_bindings,
            )
            prompt_refs = {
                item.get("result_ref") for item in verified_calculations
            }
            current_refs = {
                item.get("result_ref") for item in current_calculations
            }
            if current_refs != prompt_refs:
                state.calculation_invalidated = True
                surviving_bindings = CalculationEngine.current_bindings(
                    state.observation_bindings
                )
                surviving_sections: list[dict[str, Any]] = []
                if surviving_bindings:
                    surviving_sections.append(
                        {
                            "title": "仍有效的独立观察",
                            "content": "\n".join(
                                f"{binding.entity_name}.{binding.attribute_key} = "
                                f"{binding.value}"
                                f"{(' ' + binding.unit) if binding.unit else ''}"
                                + (
                                    "；上下文："
                                    + "，".join(
                                        f"{key}={value}"
                                        for key, value in sorted(
                                            binding.context.items()
                                        )
                                    )
                                    if binding.context
                                    else ""
                                )
                                for binding in surviving_bindings.values()
                            ),
                            "citation_ids": list(
                                dict.fromkeys(
                                    evidence_id
                                    for binding in surviving_bindings.values()
                                    for evidence_id in binding.evidence_ids
                                )
                            ),
                        }
                    )
                state.add_warning(
                    "计算依赖在综合期间失效，原派生数值已整体撤回；"
                    "仍保留独立有效的已核实原值。"
                )
                raw_synthesis = {
                    "summary": (
                        "计算依赖在综合期间发生变化，原派生数值已撤回；"
                        "本次只保留仍有效的已核实原值与限制。"
                    ),
                    "sections": [
                        {
                            "title": "计算依赖已失效",
                            "content": "依赖计算的原值或版本已不再当前有效，派生结果不可沿用。",
                            "citation_ids": [],
                        },
                        *surviving_sections,
                    ],
                    "additional_missing_information": [],
                    "additional_warnings": [],
                }
            else:
                sections = []
                summary_parts = []
                skipped_refs: set[str] = set()
                for point in current_calculations:
                    marginal = point.get("marginal_range")
                    if not marginal:
                        continue
                    point_refs = {
                        str(item.get("ref") or "")
                        for item in point.get("operands") or []
                    }
                    for interval in current_calculations:
                        if interval.get("result_kind") != "joint_interval":
                            continue
                        interval_refs = {
                            str(item.get("ref") or "")
                            for item in interval.get("operands") or []
                        }
                        if len(point_refs & interval_refs) == 1:
                            skipped_refs.add(str(interval.get("result_ref") or ""))
                for calculation in current_calculations:
                    if str(calculation.get("result_ref") or "") in skipped_refs:
                        continue
                    inputs = "；".join(
                        f"{operand.get('ref')}={operand.get('value')}"
                        f"{(' ' + operand['unit']) if operand.get('unit') else ''}"
                        for operand in calculation.get("operands") or []
                    )
                    limits = "；".join(calculation.get("limits") or [])
                    marginal_range = calculation.get("marginal_range")
                    threshold_descriptions = [
                        (
                            f"{item.get('threshold_id')}：{item.get('meaning')}"
                            if item.get("threshold_id") and item.get("meaning")
                            else str(item.get("meaning") or "")
                        )
                        for item in (
                            calculation.get("thresholds")
                            or (marginal_range or {}).get("thresholds")
                            or []
                        )
                        if isinstance(item, dict)
                        and (item.get("threshold_id") or item.get("meaning"))
                    ]
                    conditions = "；".join(
                        str(item)
                        for item in [
                            calculation.get("result_kind"),
                            *(
                                f"{operand.get('ref')}: scope={operand.get('scope')}, "
                                f"definition={operand.get('definition')}, "
                                f"context={json.dumps(operand.get('context') or {}, ensure_ascii=False, sort_keys=True)}"
                                for operand in calculation.get("operands") or []
                                if operand.get("scope")
                                or operand.get("definition")
                                or operand.get("context")
                            ),
                        ]
                        if item
                    )
                    content = "\n".join(
                        [
                            f"所算量：{calculation.get('operation')}",
                            f"输入：{inputs}",
                            f"公式：{calculation.get('formula')}（{calculation.get('formula_version')}）",
                            f"结果：{calculation.get('display_value')}",
                            *(
                                [
                                    f"仅凭边际计数可推得的界限："
                                    f"{marginal_range.get('display_value')}"
                                    + (
                                        f"；公式：{marginal_range.get('formula')}"
                                        f"（{marginal_range.get('formula_version')}）"
                                        if marginal_range.get("formula")
                                        else ""
                                    )
                                ]
                                if marginal_range
                                else []
                            ),
                            *(
                                ["门槛含义：" + "；".join(threshold_descriptions)]
                                if threshold_descriptions
                                else []
                            ),
                            f"条件与限制：{limits or '无额外限制'}",
                            f"条件记录：{conditions or '未列明'}",
                            "本响应未提供独立机器可读计算对象；以上为服务端确定性计算片段。",
                        ]
                    )
                    sections.append(
                        {
                            "title": f"受控计算 · {calculation.get('operation')}",
                            "content": content,
                            "citation_ids": list(
                                calculation.get("dependencies") or []
                            ),
                        }
                    )
                    summary_parts.append(
                        f"{calculation.get('operation')} = {calculation.get('display_value')}"
                        + (
                            f"（仅凭边际计数可推得界限 "
                            f"{marginal_range.get('display_value')}）"
                            if marginal_range
                            else ""
                        )
                    )
                raw_synthesis = {
                    "summary": (
                        "服务端受控计算结果："
                        + "；".join(summary_parts)
                        + "。结果仅适用于所列输入、范围与限制，不代表未列明的物理或生产保证。"
                    ),
                    "sections": sections,
                    "additional_missing_information": [],
                    "additional_warnings": [],
                }
        elif not protected_mode and state.calculation_failures:
            failures = state.calculation_failures
            observation_sections = [
                {
                    "title": "独立已核实观察",
                    "content": "\n".join(
                        f"{binding.entity_name}.{binding.attribute_key} = "
                        f"{binding.value}{(' ' + binding.unit) if binding.unit else ''}"
                        + (
                            "；上下文："
                            + "，".join(
                                f"{key}={value}"
                                for key, value in sorted(binding.context.items())
                            )
                            if binding.context
                            else ""
                        )
                        for binding in state.observation_bindings.values()
                    ),
                    "citation_ids": list(
                        dict.fromkeys(
                            evidence_id
                            for binding in state.observation_bindings.values()
                            for evidence_id in binding.evidence_ids
                        )
                    ),
                }
            ] if state.observation_bindings else []
            raw_synthesis = {
                "summary": (
                    "受控计算未完成：条件不足或输入冲突，未产生确定派生数值；"
                    "独立已核实的原始观察仍按原值保留。"
                ),
                "sections": [
                    {
                        "title": "受控计算已拒算",
                        "content": "\n".join(
                            f"{item.get('operation') or 'calculate'}: "
                            f"{item.get('error_code')} — {item.get('message')}"
                            for item in failures
                        ),
                        "citation_ids": [],
                    }
                ] + observation_sections,
                "additional_missing_information": [],
                "additional_warnings": [],
            }

        summary = str(raw_synthesis.get("summary") or "").strip()
        if recommendation_current:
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
                    citation_ids=(
                        list(verified_citation_ids) if target_entity_ids else []
                    ),
                )
            )
        if recommendation_current:
            sections = [
                ReportSection(
                    title="推荐结论与依据",
                    content=recommendation["explanation"],
                    citation_ids=list(recommendation["evidence_ids"]),
                )
            ]

        protected_rejected = False
        protected_parts: list[dict[str, Any]] = []
        protected_applied = False
        response_citations = verified_citations_list
        if (
            protected_mode
            and protected_materials is not None
            and (
                recommendation_current
                or verified_history is not None
            )
        ):
            protected_applied = True
            protected_output = deliver_protected(
                protected_materials,
                raw_synthesis.get("protected_plan"),
                recommendation_branch=recommendation_current,
            )
            protected_rejected = bool(protected_output["rejected"])
            protected_parts = protected_output["parts"]
            summary = protected_output["summary"]
            sections = [
                ReportSection(
                    title=str(item["title"]),
                    content=str(item["content"]),
                    citation_ids=list(item["citation_ids"]),
                )
                for item in protected_output["sections"]
            ]
            used_citation_ids = {
                evidence_id
                for section in sections
                for evidence_id in section.citation_ids
            }
            response_citations = [
                citation
                for citation in verified_citations_list
                if citation.evidence_id in used_citation_ids
            ]
            if recommendation_current:
                recommendation["explanation"] = summary
                recommendation["evidence_ids"] = list(
                    dict.fromkeys(
                        evidence_id
                        for section in sections
                        for evidence_id in section.citation_ids
                    )
                )
                if recommendation["status"] == "ranked" and not protected_parts:
                    invalidated_explanation = (
                        "候选、排序条件或依据在本轮生成后已变化，"
                        "原排名已失效，请重新研究。"
                    )
                    recommendation["status"] = "insufficient_data"
                    recommendation["ranking_method"] = "none"
                    recommendation["candidates"] = []
                    recommendation["evidence_ids"] = []
                    recommendation["explanation"] = invalidated_explanation

        supported_ids = {
            evidence_id
            for section in sections
            for evidence_id in section.citation_ids
        }
        supported_ids.update(
            evidence_id
            for row in comparison.rows
            for cell in row.values
            for evidence_id in cell.evidence_ids
        )
        if supported_ids:
            response_citations = [
                citation
                for citation in verified_citations_list
                if citation.evidence_id in supported_ids
            ]
        elif not protected_mode and verified_citations_list:
            if target_entity_ids or state.entity_details:
                state.add_warning(
                    "模型未提供可核查的章节或比较单元格引用绑定；"
                    "系统仅保留已加载或已限定到本轮目标实体的已核实引用。"
                )
            else:
                response_citations = []
                state.add_warning(
                    "模型未提供可核查的章节或比较单元格引用绑定，"
                    "且本轮没有已确认的目标实体；为避免无关引用误导，"
                    "不保留自由搜索命中实体的引用。"
                )

        # Merge any additional missing_information from synthesis
        raw_extra_missing = raw_synthesis.get("additional_missing_information")
        if not protected_mode and isinstance(raw_extra_missing, list):
            for item in raw_extra_missing:
                if not isinstance(item, dict):
                    continue
                field_name = str(item.get("field") or "").strip()
                reason = str(item.get("reason") or "").strip()
                raw_ent_id = item.get("entity_id")
                ent_id, discarded_label = _resolve_missing_entity_id(
                    raw_ent_id, state
                )
                if discarded_label:
                    state.add_warning(
                        f"综合模块返回的缺失项实体标签「{raw_ent_id}」"
                        "未唯一匹配本轮工具实体；已保留缺失说明但不绑定具体实体。"
                    )
                if field_name and reason:
                    state.add_missing(ent_id, field_name, reason)

        raw_extra_warnings = raw_synthesis.get("additional_warnings")
        if not protected_mode and isinstance(raw_extra_warnings, list):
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
        final_missing = _missing_for_target_scope(
            list(state.missing_information),
            target_entity_ids=target_entity_ids,
            required_fields=required_missing_fields,
            warnings=state.warnings,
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
            or protected_rejected
            or (protected_applied and not protected_parts)
            or (state.protocol_errors > 0 and not verified_citations_list)
            or (
                state.protocol_stopped
                and plan_context.task_type == "multi_entity_comparison"
                and not comparison.rows
            )
            or (
                bool(state.calculation_failures)
                and not verified_calculations
            )
            or state.calculation_invalidated
        )
        status = "partial" if is_partial else "completed"
        response_steps = state.execution_steps
        if protected_mode:
            response_steps = [
                step.model_copy(
                    update={
                        "input_summary": _PROTECTED_STEP_SUMMARIES.get(
                            step.tool_name,
                            "执行受控只读研究动作",
                        )
                    }
                )
                for step in state.execution_steps
            ]

        return AgentResponse(
            task_id=task_id,
            status=status,
            query=query,
            summary=summary,
            plan=state.plan_steps,
            steps=response_steps,
            sections=sections,
            comparison=comparison,
            citations=response_citations,
            missing_information=final_missing,
            warnings=state.warnings,
            error=None,
            interaction=recommendation_interaction,
            recommendation=recommendation,
        )
