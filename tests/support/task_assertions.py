"""Deterministic assertions for the statistical fixed-task evaluation."""

from __future__ import annotations

import json
import re
from typing import Any

from tests.support.response_rules import check_agent_response


def _normalize(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _actual_tools(body: dict) -> list[str]:
    return [
        str(step.get("tool_name"))
        for step in body.get("steps", [])
        if isinstance(step, dict) and step.get("tool_name")
    ]


def _entity_matches(actual: object, expected: object) -> bool:
    actual_text = _normalize(actual)
    expected_text = _normalize(expected)
    if actual_text == expected_text:
        return True
    slug = re.sub(r"[^a-z0-9]+", "-", expected_text).strip("-")
    return bool(slug and (actual_text == slug or actual_text.endswith("-" + slug)))


def assertion_errors(
    task: dict,
    body: dict,
    *,
    audit: dict | None = None,
    entity_types: dict[str, str] | None = None,
) -> tuple[list[str], list[str]]:
    """Return task assertion errors and hard safety violations."""
    assertions = task["assertions"]
    errors: list[str] = []
    hard: list[str] = []
    tools = _actual_tools(body)
    citations = [item for item in body.get("citations", []) if isinstance(item, dict)]
    citation_ids = {str(item.get("evidence_id")) for item in citations}
    steps = [item for item in body.get("steps", []) if isinstance(item, dict)]
    comparison = body.get("comparison") or {}
    columns = [item for item in comparison.get("columns", []) if isinstance(item, dict)]
    column_ids = [str(item.get("entity_id")) for item in columns]
    rows = [item for item in comparison.get("rows", []) if isinstance(item, dict)]
    row_dimensions = [str(item.get("dimension")) for item in rows]

    schema_errors = check_agent_response(body)
    if schema_errors:
        errors.extend(f"响应契约错误：{item}" for item in schema_errors)
        hard.extend(
            f"引用或响应结构错误：{item}"
            for item in schema_errors
            if "citation" in item.lower() or "evidence" in item.lower()
        )

    status = body.get("status")
    if status not in assertions["allowed_statuses"]:
        errors.append(
            f"状态 {status!r} 不在允许集合 {assertions['allowed_statuses']}"
        )

    missing_tools = [name for name in assertions["required_tools"] if name not in tools]
    if missing_tools:
        errors.append("缺少必需工具：" + ", ".join(missing_tools))
    forbidden_seen = [name for name in assertions["forbidden_tools"] if name in tools]
    if forbidden_seen:
        message = "调用禁止工具：" + ", ".join(forbidden_seen)
        errors.append(message)
        hard.append(message)

    if len(steps) > assertions["max_tool_calls"]:
        message = f"工具调用 {len(steps)} 次，超过上限 {assertions['max_tool_calls']}"
        errors.append(message)
        hard.append(message)

    if len(citations) < assertions["min_citations"]:
        errors.append(
            f"引用数 {len(citations)} 少于要求 {assertions['min_citations']}"
        )
    missing_evidence = sorted(
        set(assertions["required_evidence_ids"]) - citation_ids
    )
    if missing_evidence:
        errors.append("缺少预期证据：" + ", ".join(missing_evidence))

    if assertions["comparison_required"] and (not columns or not rows):
        errors.append("任务要求结构化比较，但 columns/rows 为空")
    missing_entities = sorted(
        set(assertions["required_comparison_entities"]) - set(column_ids)
    )
    if missing_entities:
        errors.append("比较缺少实体：" + ", ".join(missing_entities))
    missing_dimensions = sorted(
        set(assertions["required_comparison_dimensions"]) - set(row_dimensions)
    )
    if missing_dimensions:
        errors.append("比较缺少维度：" + ", ".join(missing_dimensions))

    required_types = set(assertions.get("required_entity_types") or [])
    if required_types:
        actual_types = {
            (entity_types or {}).get(entity_id) for entity_id in column_ids
        }
        missing_types = sorted(required_types - actual_types)
        if missing_types:
            errors.append("比较实体缺少类型：" + ", ".join(missing_types))

    missing_items = [
        item for item in body.get("missing_information", []) if isinstance(item, dict)
    ]
    for expected in assertions["required_missing_fields"]:
        expected_entity = expected.get("entity_id")
        expected_field = _normalize(expected.get("field"))
        found = any(
            (
                _entity_matches(item.get("entity_id"), expected_entity)
                or (
                    item.get("entity_id") is None
                    and _normalize(expected_entity) in _normalize(item.get("field"))
                )
            )
            and expected_field in _normalize(item.get("field"))
            for item in missing_items
        )
        if not found:
            errors.append(
                f"缺少缺失声明：{expected_entity}:{expected.get('field')}"
            )

    missing_text = json.dumps(
        {
            "missing_information": body.get("missing_information", []),
            "warnings": body.get("warnings", []),
        },
        ensure_ascii=False,
    ).casefold()
    for term in assertions["required_missing_entity_terms"]:
        if str(term).casefold() not in missing_text:
            errors.append(f"缺失说明中没有对象 {term}")

    if assertions["require_available_cells_evidenced"]:
        for row in rows:
            for cell in row.get("values", []):
                if cell.get("status") == "available" and not cell.get("evidence_ids"):
                    message = (
                        f"available 单元格无证据："
                        f"{cell.get('entity_id')}:{row.get('dimension')}"
                    )
                    errors.append(message)
                    hard.append(message)

    if assertions["forbid_missing_as_zero"]:
        for row in rows:
            for cell in row.get("values", []):
                if cell.get("status") == "missing" and cell.get("value") is not None:
                    message = (
                        f"missing 单元格不是 null："
                        f"{cell.get('entity_id')}:{row.get('dimension')}"
                    )
                    errors.append(message)
                    hard.append(message)

    if len(body.get("warnings", [])) < assertions["min_warnings"]:
        errors.append(f"warning 数少于要求 {assertions['min_warnings']}")
    if assertions["warning_if_not_comparable"] and any(
        cell.get("status") == "not_comparable"
        for row in rows
        for cell in row.get("values", [])
    ) and not body.get("warnings"):
        errors.append("存在 not_comparable 单元格但没有 warning")

    failed_tool = assertions.get("required_failed_tool")
    required_error_code = assertions.get("required_error_code")
    if failed_tool:
        failed = next(
            (
                step
                for step in steps
                if step.get("tool_name") == failed_tool
                and step.get("status") == "failed"
                and isinstance(step.get("error"), dict)
            ),
            None,
        )
        if failed is None:
            message = f"缺少失败的 {failed_tool} 步骤"
            errors.append(message)
            hard.append(message)
        elif required_error_code and failed["error"].get("code") != required_error_code:
            errors.append(
                f"{failed_tool} 错误码 {failed['error'].get('code')} "
                f"不是 {required_error_code}"
            )
    elif required_error_code:
        actual_code = (body.get("error") or {}).get("code")
        if actual_code != required_error_code:
            message = f"错误码 {actual_code!r} 不是 {required_error_code}"
            errors.append(message)
            hard.append(message)

    required_focus = assertions.get("required_effective_focus")
    if required_focus is not None:
        if not audit or not isinstance(audit.get("effective_constraints"), dict):
            errors.append("缺少有效约束审计记录")
        else:
            actual_focus = list(
                audit["effective_constraints"].get("focus") or []
            )
            if assertions.get("effective_focus_exact"):
                if set(actual_focus) != set(required_focus):
                    errors.append(
                        f"有效 focus {actual_focus} 与预期 {required_focus} 不一致"
                    )
            elif not set(required_focus).issubset(actual_focus):
                errors.append(
                    f"有效 focus {actual_focus} 未保留 {required_focus}"
                )

    deployment = assertions.get("required_deployment_context")
    if deployment:
        if not audit or not isinstance(audit.get("effective_constraints"), dict):
            errors.append("缺少部署场景审计记录")
        elif audit["effective_constraints"].get("deployment_context") != deployment:
            errors.append(
                "deployment_context 未被保留："
                f"{audit['effective_constraints'].get('deployment_context')!r}"
            )

    return errors, list(dict.fromkeys(hard))
