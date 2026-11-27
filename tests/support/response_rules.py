"""Semantic checks for AgentResponse beyond the JSON Schema."""

from __future__ import annotations

from tests.support.contracts import validation_error
from tests.support.paths import MAX_TOOL_CALLS, TOOL_NAMES

WHITELIST = set(TOOL_NAMES)


def check_agent_response(payload: dict) -> list[str]:
    schema_message = validation_error(payload, "agent-response.schema.json")
    if schema_message:
        return [f"SCHEMA: {schema_message}"]

    errors: list[str] = []
    steps = payload["steps"]
    if len(steps) > MAX_TOOL_CALLS:
        errors.append(f"专业工具调用记录为 {len(steps)} 次，超过冻结上限 {MAX_TOOL_CALLS}")

    for step in steps:
        if step["tool_name"] not in WHITELIST:
            errors.append(f"步骤 {step['step_id']} 使用了白名单之外的工具 {step['tool_name']}")
        if step["status"] == "succeeded" and step["error"] is not None:
            errors.append(f"步骤 {step['step_id']} 标记成功，但带有 error")
        if step["status"] == "failed" and step["error"] is None:
            errors.append(f"步骤 {step['step_id']} 标记失败，但 error 为空")

    if steps and all(step["status"] == "failed" for step in steps):
        if payload["status"] == "completed":
            errors.append("全部工具调用失败时，研究状态不得为 completed")

    citation_ids = [item["evidence_id"] for item in payload["citations"]]
    if len(citation_ids) != len(set(citation_ids)):
        errors.append("citations 中存在重复 evidence_id")
    citation_set = set(citation_ids)

    for section in payload["sections"]:
        for evidence_id in section["citation_ids"]:
            if evidence_id not in citation_set:
                errors.append(f"章节“{section['title']}”引用了 citations 中不存在的 {evidence_id}")

    comparison = payload["comparison"]
    column_ids = {column["entity_id"] for column in comparison["columns"]}
    for row in comparison["rows"]:
        for cell in row["values"]:
            if cell["entity_id"] not in column_ids:
                errors.append(
                    f"比较单元格 {cell['entity_id']} 不在 comparison.columns 中"
                )
            for evidence_id in cell["evidence_ids"]:
                if evidence_id not in citation_set:
                    errors.append(
                        f"比较单元格引用了 citations 中不存在的 {evidence_id}"
                    )
            if cell["status"] == "missing" and cell["value"] is not None:
                errors.append(
                    f"{cell['entity_id']} 的 {row['dimension']} 状态为 missing，值必须为 null，实际为 {cell['value']!r}"
                )
            if cell["status"] == "missing" and cell["evidence_ids"]:
                errors.append(
                    f"{cell['entity_id']} 的 {row['dimension']} 状态为 missing，不应附带 evidence_ids"
                )
            if cell["status"] == "available" and cell["value"] is None:
                errors.append(
                    f"{cell['entity_id']} 的 {row['dimension']} 状态为 available，但值为 null"
                )
            if cell["status"] == "available" and not cell["evidence_ids"]:
                errors.append(
                    f"{cell['entity_id']} 的 {row['dimension']} 状态为 available，但没有 evidence_ids"
                )
            if cell["status"] == "not_comparable" and not payload["warnings"]:
                errors.append(
                    f"{row['dimension']} 存在 not_comparable 单元格，但 warnings 为空"
                )
    return errors
