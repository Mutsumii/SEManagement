"""Single source of truth for the model's bounded tool-decision envelope.

Business tool names are values of ``call_tool.tool_name``.  They are not
top-level actions.  Keeping this validation separate from model text and tool
execution lets a malformed decision be explained back to the model without
silently dispatching, auto-finishing, or guessing a tool call.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


CALL_TOOL_ACTION = "call_tool"
FINISH_ACTION = "finish"
MAX_PROTOCOL_CORRECTIONS = 1

TOOL_CALL_FIELDS = frozenset(
    {"action", "tool_name", "arguments", "input_summary"}
)
FINISH_FIELDS = frozenset({"action", "reason"})
INTERNAL_ACTION_FIELDS: dict[str, frozenset[str]] = {
    "read_method": frozenset({"action", "id"}),
    "calculate": frozenset(
        {"action", "operation", "operands", "target_unit"}
    ),
    "request_material": frozenset({"action", "need"}),
}


@dataclass(frozen=True)
class DecisionIssue:
    """A short, model-correctable validation failure."""

    code: str
    message: str
    retryable: bool = True


def _unknown_fields(
    decision: dict[str, Any],
    allowed: frozenset[str],
) -> list[str]:
    return sorted(str(key) for key in decision if key not in allowed)


def validate_tool_decision(
    raw: Any,
    *,
    allowed_tool_names: Iterable[str],
    available_internal_actions: Iterable[dict[str, Any]],
) -> tuple[dict[str, Any] | None, DecisionIssue | None]:
    """Validate only the outer action envelope.

    Tool arguments are still validated by the existing frozen contracts.
    Calculation semantics, scope, budgets, freshness and authorization remain
    owned by their existing hosts.
    """

    if not isinstance(raw, dict):
        return None, DecisionIssue(
            "INVALID_DECISION",
            "工具决策必须是 JSON 对象；本次未执行任何动作，请在剩余预算内纠正。",
        )

    raw_action = raw.get("action")
    action = (
        raw_action.strip().lower()
        if isinstance(raw_action, str) and raw_action.strip()
        else ""
    )
    if not action:
        return None, DecisionIssue(
            "MISSING_ACTION",
            (
                "工具决策缺少合法的 action；本次未执行且未视为 finish。"
                f"请改用 action='{CALL_TOOL_ACTION}' 或 '{FINISH_ACTION}'。"
            ),
        )

    allowed_tools = tuple(str(name) for name in allowed_tool_names)
    allowed_internal = {
        str(item.get("action"))
        for item in available_internal_actions
        if isinstance(item, dict)
        and isinstance(item.get("action"), str)
        and item.get("action") in INTERNAL_ACTION_FIELDS
    }

    if action in allowed_tools:
        return None, DecisionIssue(
            "TOOL_NAME_AS_ACTION",
            (
                f"顶层 action='{action}' 不是可执行动作；{action} 是业务工具名。"
                f"请改用 action='{CALL_TOOL_ACTION}', tool_name='{action}', "
                "arguments={...}。本次未执行，也不自动代调，可在剩余预算内纠正。"
            ),
        )

    if action == CALL_TOOL_ACTION:
        unknown = _unknown_fields(raw, TOOL_CALL_FIELDS)
        if unknown:
            return None, DecisionIssue(
                "UNKNOWN_FIELDS",
                (
                    f"call_tool 含未知字段：{', '.join(unknown)}；"
                    "本次未执行，请只使用 action/tool_name/arguments/input_summary。"
                ),
            )
        tool_name = raw.get("tool_name")
        if not isinstance(tool_name, str) or not tool_name.strip():
            return None, DecisionIssue(
                "MISSING_TOOL_NAME",
                "call_tool 必须提供非空字符串 tool_name；本次未执行。",
            )
        tool_name = tool_name.strip()
        if tool_name not in allowed_tools:
            return None, DecisionIssue(
                "TOOL_NOT_ALLOWED",
                (
                    f"已拦截未在白名单中的工具调用请求：'{tool_name}'"
                    "（当前注册表不可用或未授权）。"
                ),
            )
        arguments = raw.get("arguments")
        if not isinstance(arguments, dict):
            return None, DecisionIssue(
                "INVALID_ARGUMENTS_ENVELOPE",
                "call_tool.arguments 必须是 JSON 对象；本次未执行。",
            )
        summary = raw.get("input_summary")
        if summary is not None and (
            not isinstance(summary, str) or not summary.strip()
        ):
            return None, DecisionIssue(
                "INVALID_INPUT_SUMMARY",
                "call_tool.input_summary 存在时必须是简短的非空字符串；本次未执行。",
            )
        return {
            **raw,
            "action": CALL_TOOL_ACTION,
            "tool_name": tool_name,
            "arguments": arguments,
        }, None

    if action == FINISH_ACTION:
        unknown = _unknown_fields(raw, FINISH_FIELDS)
        if unknown:
            return None, DecisionIssue(
                "UNKNOWN_FIELDS",
                (
                    f"finish 含未知字段：{', '.join(unknown)}；"
                    "本次未结束，请只使用 action/reason。"
                ),
            )
        reason = raw.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            return None, DecisionIssue(
                "MISSING_FINISH_REASON",
                "finish 必须提供简短非空字符串 reason；本次未结束。",
            )
        return {**raw, "action": FINISH_ACTION, "reason": reason.strip()}, None

    if action in INTERNAL_ACTION_FIELDS:
        if action not in allowed_internal:
            return None, DecisionIssue(
                "ACTION_NOT_AVAILABLE",
                f"动作 '{action}' 本轮未开放，系统未执行；允许在剩余预算内纠正。",
            )
        allowed_fields = INTERNAL_ACTION_FIELDS[action]
        unknown = _unknown_fields(raw, allowed_fields)
        if unknown:
            return None, DecisionIssue(
                "UNKNOWN_FIELDS",
                (
                    f"{action} 含未知字段：{', '.join(unknown)}；"
                    "本次未执行。内部动作必须使用扁平 JSON，只允许字段："
                    f"{', '.join(sorted(allowed_fields))}；"
                    "不要套 call_tool 的 arguments/input_summary 或 parameters 包装。"
                ),
            )
        if action == "read_method":
            value = raw.get("id")
            if not isinstance(value, str) or not value.strip():
                return None, DecisionIssue(
                    "INVALID_METHOD_ID",
                    "read_method 必须提供非空字符串 id；本次未执行。",
                )
            return {**raw, "action": action, "id": value.strip()}, None
        if action == "request_material":
            value = raw.get("need")
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value.strip()) > 2000
            ):
                return None, DecisionIssue(
                    "INVALID_MATERIAL_NEED",
                    "request_material 必须提供 1–2000 字符的 need；本次未提交。",
                )
            return {**raw, "action": action, "need": value.strip()}, None
        operation = raw.get("operation")
        operands = raw.get("operands")
        target_unit = raw.get("target_unit")
        if not isinstance(operation, str) or not operation.strip():
            return None, DecisionIssue(
                "MISSING_OPERATION",
                "calculate 必须提供非空字符串 operation；本次未计算。",
            )
        if not isinstance(operands, dict):
            return None, DecisionIssue(
                "INVALID_OPERANDS",
                "calculate.operands 必须是 JSON 对象；本次未计算。",
            )
        if target_unit is not None and (
            not isinstance(target_unit, str) or not target_unit.strip()
        ):
            return None, DecisionIssue(
                "INVALID_TARGET_UNIT",
                "calculate.target_unit 存在时必须是非空字符串；本次未计算。",
            )
        return {
            **raw,
            "action": action,
            "operation": operation.strip(),
            **(
                {"target_unit": target_unit.strip()}
                if isinstance(target_unit, str)
                else {}
            ),
        }, None

    return None, DecisionIssue(
        "UNKNOWN_ACTION",
        (
            f"工具决策返回未知动作 '{action}'；本次未执行。"
            f"允许动作：{', '.join((CALL_TOOL_ACTION, FINISH_ACTION, *sorted(allowed_internal)))}。"
        ),
    )


def decision_examples() -> dict[str, dict[str, Any]]:
    """Return prompt examples generated from the same envelope constants."""

    return {
        "call_tool": {
            "action": CALL_TOOL_ACTION,
            "tool_name": "search_knowledge",
            "arguments": {"query": "..."},
            "input_summary": "一句话中文说明本次调用意图",
        },
        "finish": {
            "action": FINISH_ACTION,
            "reason": "一句话中文说明为何结束",
        },
    }
