"""Unified action validation, protocol-correction, and budget boundary (TASK-018 R1).

Centralizes outer action envelope checking, whitelist enforcement, bounded
protocol correction, method-read event recording, and shared-budget exhaustion
handling into a single production boundary consumed by ResearchExecutor.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable

from .decision_protocol import (
    MAX_PROTOCOL_CORRECTIONS,
    DecisionIssue,
    validate_tool_decision,
)
from .registry import ToolRegistry

logger = logging.getLogger("g02.agent.action_boundary")


@dataclass(frozen=True)
class BoundaryVerdict:
    """Outcome of passing one raw model decision through the execution boundary."""

    accepted: bool
    decision: dict[str, Any] | None
    stop_loop: bool = False
    issue: DecisionIssue | None = None


class ActionBoundary:
    """Single source of truth for bounded action validation and budget checks."""

    def __init__(self, *, max_tool_calls: int) -> None:
        self.max_tool_calls = max_tool_calls

    def evaluate_decision(
        self,
        raw_decision: Any,
        *,
        scoped_registry: ToolRegistry,
        available_internal_actions: Iterable[dict[str, Any]],
        state: Any,
        method_candidates: list[dict[str, str]],
    ) -> BoundaryVerdict:
        """Validate one model decision, record audit/protocol events, and decide next step."""
        raw_action = raw_decision.get("action") if isinstance(raw_decision, dict) else None
        requested_action = (
            raw_action.strip().lower()
            if isinstance(raw_action, str) and raw_action.strip()
            else None
        )
        validated, issue = validate_tool_decision(
            raw_decision,
            allowed_tool_names=scoped_registry.list_tools(),
            available_internal_actions=available_internal_actions,
        )
        if issue is not None:
            if requested_action == "read_method":
                state.add_method_event(
                    "attempted",
                    prompt_seq=state.method_prompt_seq,
                    method_id=(
                        raw_decision.get("id")
                        if isinstance(raw_decision, dict)
                        and isinstance(raw_decision.get("id"), str)
                        else None
                    ),
                    source="model_decision",
                )
                state.add_method_event(
                    "rejected",
                    prompt_seq=state.method_prompt_seq,
                    validation_stage="decision_validation",
                    error_code=issue.code,
                )
            state.protocol_errors += 1
            correction_allowed = state.protocol_errors <= MAX_PROTOCOL_CORRECTIONS
            protocol_event = {
                "seq": len(state.protocol_events) + 1,
                "turn": state.protocol_errors,
                "received_action": requested_action,
                "issue_code": issue.code,
                "issue_message": issue.message,
                "dispatched": False,
                "correction_allowed": correction_allowed,
            }
            state.protocol_events.append(protocol_event)
            logger.info("protocol_event=%s", protocol_event)
            if not correction_allowed:
                state.add_warning(
                    "工具调用格式连续异常，已停止工具调度；"
                    "当前结果仅基于此前已取得并核实的资料。"
                )
            elif issue.code == "TOOL_NOT_ALLOWED":
                blocked_name = (
                    str(raw_decision.get("tool_name") or "").strip()
                    if isinstance(raw_decision, dict)
                    else ""
                )
                state.add_warning(
                    "已拦截未在白名单中的工具调用请求"
                    + (f"：{blocked_name}" if blocked_name else "。")
                )
            state.observations.append(
                {
                    "host_action": "decision_rejected",
                    "ok": False,
                    "code": issue.code,
                    "message": issue.message,
                    "retryable": correction_allowed,
                    "remaining_tool_budget": scoped_registry.remaining_budget,
                }
            )
            if not correction_allowed:
                state.protocol_stopped = True
                return BoundaryVerdict(
                    accepted=False,
                    decision=None,
                    stop_loop=True,
                    issue=issue,
                )
            return BoundaryVerdict(
                accepted=False,
                decision=None,
                stop_loop=False,
                issue=issue,
            )

        assert validated is not None
        action = str(validated["action"])
        if action == "read_method":
            state.add_method_event(
                "attempted",
                prompt_seq=state.method_prompt_seq,
                method_id=str(validated["id"]),
                source="model_decision",
            )
        elif method_candidates:
            state.add_method_event(
                "skipped",
                prompt_seq=state.method_prompt_seq,
                decision_action=action,
            )
        return BoundaryVerdict(accepted=True, decision=validated, stop_loop=False)

    def check_budget_exhausted(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: Any,
        context_label: str,
    ) -> bool:
        """Record shared-budget exhaustion consistently across public and internal actions."""
        if scoped_registry.remaining_budget > 0:
            return False
        state.budget_exhausted = True
        state.add_warning(
            f"已达到单任务最大调用次数上限（{self.max_tool_calls} 次，"
            f"{context_label}共享预算），停止继续调用。"
        )
        return True
