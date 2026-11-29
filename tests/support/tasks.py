"""Load and validate evaluation/tasks/agent_tasks.jsonl."""

from __future__ import annotations

import json
from pathlib import Path

from tests.support.contracts import validation_error
from tests.support.paths import (
    FIXTURE_ENTITY_IDS,
    FIXTURE_EVIDENCE_IDS,
    LEGACY_TOOL_NAMES,
    TASKS_PATH,
    TOOL_NAMES,
)

CATEGORIES = {
    "A": "单对象研究",
    "B": "多对象/多维度比较",
    "C": "需求导向技术方案分析",
    "D": "异常与多轮追问",
}
REQUIRED_FIELDS = (
    "case_id",
    "category",
    "category_name",
    "title",
    "user_query",
    "initial_context",
    "expected_entities",
    "expected_tools",
    "allowed_tools",
    "expected_evidence_ids",
    "evidence_rule",
    "must_include",
    "must_not_claim",
    "expected_missing_information",
    "notes",
    "assertions",
)
ENTITY_MATCHES = {"name_or_alias", "entity_id", "unbound"}
ENTITY_BINDINGS = {"published-knowledge", "fixture", "must-not-exist"}
ENTITY_TYPES = {"industry", "product", "technology", None}
EMPTY_TOOL_EXPECTATION_CASES = {"D-06"}


def load_tasks(path: Path | None = None) -> list[dict]:
    task_path = path or TASKS_PATH
    tasks: list[dict] = []
    text = task_path.read_text(encoding="utf-8")
    for line_number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{task_path}:{line_number} 不是合法 JSON：{exc}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"{task_path}:{line_number} 必须是 JSON 对象")
        tasks.append(item)
    return tasks


def agent_request_for(task: dict) -> dict:
    context = task["initial_context"]
    request: dict = {"query": task["user_query"]}
    history = context.get("conversation_history") or []
    constraints = context.get("constraints") or {}
    if history:
        request["conversation_history"] = history
    if constraints:
        request["constraints"] = constraints
    return request


def validate_tasks(tasks: list[dict]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    counts = {key: 0 for key in CATEGORIES}

    if len(tasks) < 24:
        errors.append(f"固定任务只有 {len(tasks)} 条，至少需要 24 条")

    for task in tasks:
        case_id = str(task.get("case_id", "<missing>"))
        missing = [field for field in REQUIRED_FIELDS if field not in task]
        if missing:
            errors.append(f"{case_id} 缺少字段：{', '.join(missing)}")
            continue
        if case_id in seen:
            errors.append(f"重复的 case_id {case_id}")
        seen.add(case_id)

        category = task["category"]
        if category not in CATEGORIES:
            errors.append(f"{case_id} 的 category 必须是 A/B/C/D")
        elif task["category_name"] != CATEGORIES[category]:
            errors.append(f"{case_id} 的 category_name 与类别不一致")
        else:
            counts[category] += 1

        if not str(task["title"]).strip() or not str(task["user_query"]).strip():
            errors.append(f"{case_id} 的标题或 user_query 为空")
        if not str(task["evidence_rule"]).strip() or not str(task["notes"]).strip():
            errors.append(f"{case_id} 的 evidence_rule 或 notes 为空")
        assertions = task.get("assertions")
        if not isinstance(assertions, dict):
            errors.append(f"{case_id} 的 assertions 必须是对象")
        else:
            if not isinstance(assertions.get("allowed_statuses"), list):
                errors.append(f"{case_id} 的 assertions.allowed_statuses 必须是数组")
            if assertions.get("required_tools") != task["expected_tools"]:
                errors.append(f"{case_id} 的断言工具与 expected_tools 不一致")
            if not isinstance(assertions.get("max_tool_calls"), int):
                errors.append(f"{case_id} 的 assertions.max_tool_calls 必须是整数")
        for field in ("must_include", "must_not_claim", "expected_missing_information"):
            if not isinstance(task[field], list) or not task[field]:
                errors.append(f"{case_id} 的 {field} 必须是非空数组")
            elif any(not str(item).strip() for item in task[field]):
                errors.append(f"{case_id} 的 {field} 含空字符串")

        context = task["initial_context"]
        if not isinstance(context, dict):
            errors.append(f"{case_id} 的 initial_context 必须是对象")
            continue
        if "conversation_history" not in context or "constraints" not in context:
            errors.append(f"{case_id} 的 initial_context 必须包含 conversation_history 和 constraints")
            continue

        allowed = task["allowed_tools"]
        expected = task["expected_tools"]
        if allowed not in (list(LEGACY_TOOL_NAMES), list(TOOL_NAMES)):
            errors.append(
                f"{case_id} 的 allowed_tools 必须是旧四工具或当前扩展工具白名单"
            )
        if not isinstance(expected, list) or any(name not in TOOL_NAMES for name in expected):
            errors.append(f"{case_id} 的 expected_tools 含白名单之外的工具")
        elif len(set(expected)) != len(expected):
            errors.append(f"{case_id} 的 expected_tools 有重复")
        elif not expected and case_id not in EMPTY_TOOL_EXPECTATION_CASES:
            errors.append(f"{case_id} 必须给出 expected_tools；只有模型不可用用例可以留空")

        evidence_ids = task["expected_evidence_ids"]
        if not isinstance(evidence_ids, list):
            errors.append(f"{case_id} 的 expected_evidence_ids 必须是数组")
            evidence_ids = []
        else:
            unknown = [item for item in evidence_ids if item not in FIXTURE_EVIDENCE_IDS]
            if unknown:
                errors.append(
                    f"{case_id} 写了尚未冻结的证据 ID {unknown}；真实证据必须等已发布数据绑定，不能编造"
                )

        entities = task["expected_entities"]
        if not isinstance(entities, list):
            errors.append(f"{case_id} 的 expected_entities 必须是数组")
            entities = []
        fixture_bindings = set()
        for entity in entities:
            if not isinstance(entity, dict):
                errors.append(f"{case_id} 的 expected_entities 项必须是对象")
                continue
            fixture_bindings.add(entity.get("binding"))
            if entity.get("match") not in ENTITY_MATCHES:
                errors.append(f"{case_id} 的实体 match 不合法")
            if entity.get("binding") not in ENTITY_BINDINGS:
                errors.append(f"{case_id} 的实体 binding 不合法")
            if entity.get("entity_type") not in ENTITY_TYPES:
                errors.append(f"{case_id} 的实体类型不合法")
            if not str(entity.get("value", "")).strip():
                errors.append(f"{case_id} 的实体 value 为空")
            if entity.get("binding") == "fixture" and entity.get("value") not in FIXTURE_ENTITY_IDS:
                errors.append(f"{case_id} 的 fixture 实体必须使用合同样例 ID")
        if evidence_ids and fixture_bindings != {"fixture"}:
            errors.append(f"{case_id} 只有全部实体都绑定 fixture 时才能预写 evidence id")

        schema_message = validation_error(agent_request_for(task), "agent-request.schema.json")
        if schema_message:
            errors.append(f"{case_id} 不能组成合法 AgentRequest：{schema_message}")

    for category, count in counts.items():
        if count < 6:
            errors.append(f"类别 {category} 只有 {count} 条，至少需要 6 条")
    return errors
