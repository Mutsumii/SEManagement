"""Task understanding, multi-turn constraint merging, and research planning (Section 7.5)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .config import STANDARD_COMPARISON_DIMENSIONS
from .model_client import ModelClient
from .prompts import PLANNER_SYSTEM_PROMPT, build_planner_user_prompt
from .schemas import AgentRequest, PlanStep

VALID_TASK_TYPES = {
    "single_entity",
    "multi_entity_comparison",
    "requirement_analysis",
    "general_research",
}
VALID_ENTITY_TYPES = {"industry", "product", "technology"}
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")

# Natural-language aliases -> frozen MVP standard comparison keys
_DIMENSION_ALIAS_MAP: dict[str, str] = {
    "memory": "memory_capacity_gb",
    "vram": "memory_capacity_gb",
    "hbm": "memory_capacity_gb",
    "显存": "memory_capacity_gb",
    "显存容量": "memory_capacity_gb",
    "memory_capacity": "memory_capacity_gb",
    "memory_capacity_gb": "memory_capacity_gb",
    "bandwidth": "memory_bandwidth_tb_s",
    "显存带宽": "memory_bandwidth_tb_s",
    "带宽": "memory_bandwidth_tb_s",
    "memory_bandwidth": "memory_bandwidth_tb_s",
    "memory_bandwidth_tb_s": "memory_bandwidth_tb_s",
    "interconnect": "interconnect",
    "nvlink": "interconnect",
    "pcie": "interconnect",
    "互联": "interconnect",
    "互联技术": "interconnect",
    "互联方式": "interconnect",
    "power": "power_consumption_w",
    "tdp": "power_consumption_w",
    "功耗": "power_consumption_w",
    "power_consumption": "power_consumption_w",
    "power_consumption_w": "power_consumption_w",
    "precision": "compute_precision",
    "fp8": "compute_precision",
    "bf16": "compute_precision",
    "fp16": "compute_precision",
    "精度": "compute_precision",
    "计算精度": "compute_precision",
    "compute_precision": "compute_precision",
    "software": "software_ecosystem",
    "ecosystem": "software_ecosystem",
    "cuda": "software_ecosystem",
    "pytorch": "software_ecosystem",
    "软件生态": "software_ecosystem",
    "生态": "software_ecosystem",
    "框架": "software_ecosystem",
    "software_ecosystem": "software_ecosystem",
}


@dataclass
class ResearchPlanContext:
    """Normalized planning output used to guide bounded tool execution."""

    task_type: str
    target_queries: list[str]
    target_entity_types: list[str]
    dimensions: list[str]
    effective_constraints: dict[str, Any]
    plan_steps: list[PlanStep] = field(default_factory=list)
    constraint_change_notes: list[str] = field(default_factory=list)

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "task_type": self.task_type,
            "target_queries": list(self.target_queries),
            "target_entity_types": list(self.target_entity_types),
            "dimensions": list(self.dimensions),
            "effective_constraints": dict(self.effective_constraints),
            "constraint_change_notes": list(self.constraint_change_notes),
            "plan": [step.model_dump(mode="json") for step in self.plan_steps],
        }


def normalize_dimension(raw: str) -> str | None:
    """Map a user/LLM focus string to a valid snake_case attribute key if possible."""
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    if cleaned in _DIMENSION_ALIAS_MAP:
        return _DIMENSION_ALIAS_MAP[cleaned]
    for alias, std_key in _DIMENSION_ALIAS_MAP.items():
        if alias in cleaned:
            return std_key
    if _KEY_RE.match(cleaned):
        return cleaned
    return None


def _extract_history_hints(request: AgentRequest) -> tuple[list[str], str | None]:
    """Deterministically recover focus dimensions & deployment context from prior turns."""
    focus_hints: list[str] = []
    deployment_hint: str | None = None

    for msg in request.conversation_history:
        text = msg.content.lower()
        for alias, std_key in _DIMENSION_ALIAS_MAP.items():
            if alias in text and std_key not in focus_hints:
                focus_hints.append(std_key)
        if any(k in text for k in ("推理", "inference", "serving")):
            deployment_hint = "large_model_inference"
        elif any(k in text for k in ("训练", "training", "pretrain", "微调", "fine-tune")):
            deployment_hint = "large_model_training"

    return focus_hints, deployment_hint


def _merge_constraints(
    request: AgentRequest, llm_constraints: dict[str, Any] | None
) -> tuple[dict[str, Any], list[str]]:
    """Merge multi-turn history constraints, explicit request constraints, and LLM updates.

    Guarantees Risk R7 mitigation: modifying one constraint updates it while
    preserving other still-valid constraints from earlier turns.
    """
    hist_focus, hist_deployment = _extract_history_hints(request)
    req_focus = list(request.constraints.focus or [])
    req_deployment = request.constraints.deployment_context
    req_must_evidence = request.constraints.must_include_evidence

    llm_c = llm_constraints if isinstance(llm_constraints, dict) else {}
    llm_focus = llm_c.get("focus") if isinstance(llm_c.get("focus"), list) else []
    llm_deployment = llm_c.get("deployment_context")
    if not isinstance(llm_deployment, str) or not llm_deployment.strip():
        llm_deployment = None

    # An explicit request focus is the complete focus for the current turn.
    # Only infer from history/LLM when the request does not specify focus.
    focus_source = (
        req_focus
        if req_focus
        else [*hist_focus, *[str(x) for x in llm_focus if str(x).strip()]]
    )
    merged_focus: list[str] = []
    for item in focus_source:
        if item not in merged_focus:
            merged_focus.append(item)

    # Deployment context precedence: explicit request > LLM updated > history preserved
    effective_deployment = req_deployment or llm_deployment or hist_deployment

    notes: list[str] = []
    if isinstance(llm_c.get("updated_notes"), list):
        for note in llm_c["updated_notes"]:
            if isinstance(note, str) and note.strip() and note.strip() not in notes:
                notes.append(note.strip())

    if request.conversation_history:
        if hist_deployment and effective_deployment and hist_deployment != effective_deployment:
            notes.append(
                f"部署场景约束已从 '{hist_deployment}' 更新为 '{effective_deployment}'。"
            )
        elif hist_deployment and not req_deployment:
            notes.append(f"沿用前序对话中的部署场景约束：'{hist_deployment}'。")
        preserved = [f for f in hist_focus if f not in req_focus] if not req_focus else []
        if preserved:
            notes.append(f"保留前序对话中仍有效的关注维度：{', '.join(preserved)}。")

    effective = {
        "focus": merged_focus,
        "deployment_context": effective_deployment,
        "must_include_evidence": bool(req_must_evidence),
    }
    return effective, notes


class ResearchPlanner:
    """Parses AgentRequest and generates a structured, user-facing research plan."""

    def __init__(self, model_client: ModelClient) -> None:
        self.model_client = model_client

    def create_plan(
        self,
        request: AgentRequest,
        *,
        timeout_seconds: float | None = None,
        verified_history: dict[str, Any] | None = None,
    ) -> ResearchPlanContext:
        history_dicts = [m.model_dump(mode="json") for m in request.conversation_history]
        constraints_dict = request.constraints.model_dump(mode="json")

        user_prompt = build_planner_user_prompt(
            query=request.query,
            conversation_history=history_dicts,
            constraints=constraints_dict,
            verified_history=verified_history,
        )

        raw = self.model_client.complete_json(
            system_prompt=PLANNER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.0,
            timeout_seconds=timeout_seconds,
        )

        task_type = str(raw.get("task_type") or "general_research").strip()
        if task_type not in VALID_TASK_TYPES:
            task_type = "general_research"

        raw_queries = raw.get("target_queries")
        target_queries: list[str] = []
        if isinstance(raw_queries, list):
            for q in raw_queries:
                if isinstance(q, str) and q.strip() and q.strip() not in target_queries:
                    target_queries.append(q.strip())
        if not target_queries:
            target_queries = [request.query[:120]]

        raw_types = raw.get("target_entity_types")
        target_entity_types: list[str] = []
        if isinstance(raw_types, list):
            for et in raw_types:
                if isinstance(et, str) and et in VALID_ENTITY_TYPES and et not in target_entity_types:
                    target_entity_types.append(et)

        effective_constraints, change_notes = _merge_constraints(
            request, raw.get("effective_constraints")
        )

        # Normalize dimensions from LLM output + effective constraints
        dimensions: list[str] = []
        raw_dims = raw.get("dimensions") if isinstance(raw.get("dimensions"), list) else []
        for candidate in [*raw_dims, *effective_constraints.get("focus", [])]:
            if not isinstance(candidate, str):
                continue
            norm = normalize_dimension(candidate)
            if norm and norm not in dimensions:
                dimensions.append(norm)
        if task_type in {"multi_entity_comparison", "requirement_analysis"} and not dimensions:
            dimensions = list(STANDARD_COMPARISON_DIMENSIONS.keys())

        # Build valid PlanStep items (never leaking internal CoT)
        plan_steps: list[PlanStep] = []
        raw_plan = raw.get("plan")
        if isinstance(raw_plan, list):
            for idx, item in enumerate(raw_plan[:6], start=1):
                if not isinstance(item, dict):
                    continue
                desc = str(item.get("description") or "").strip()
                if not desc:
                    continue
                step_id = f"plan-{idx}"
                plan_steps.append(
                    PlanStep(step_id=step_id, description=desc, status="planned")
                )

        if not plan_steps:
            plan_steps = [
                PlanStep(
                    step_id="plan-1",
                    description="检索与研究目标相关的已发布实体并确认研究维度",
                    status="planned",
                ),
                PlanStep(
                    step_id="plan-2",
                    description="查询实体结构化属性、执行必要比较并核实来源证据",
                    status="planned",
                ),
                PlanStep(
                    step_id="plan-3",
                    description="整理来源事实、分析结论、口径差异与信息缺口",
                    status="planned",
                ),
            ]

        return ResearchPlanContext(
            task_type=task_type,
            target_queries=target_queries,
            target_entity_types=target_entity_types,
            dimensions=dimensions,
            effective_constraints=effective_constraints,
            plan_steps=plan_steps,
            constraint_change_notes=change_notes,
        )
