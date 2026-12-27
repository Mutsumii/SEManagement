"""Answer conversational follow-ups from the latest recommendation task."""

from __future__ import annotations

import json
import re
from typing import Any

from ..db.database import connect

_RANK_RE = re.compile(
    r"(?:第\s*)?([1-9一二三四五六七八九])\s*(?:名|个|号)?"
)
_RANK_VALUES = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_ATTRIBUTE_LABELS = {
    "memory_capacity_gb": "显存容量",
    "power_consumption_w": "功耗",
    "memory_bandwidth_tb_s": "显存带宽",
    "interconnect": "互联技术",
    "compute_precision": "计算精度",
    "software_ecosystem": "软件生态",
}
_OPERATOR_LABELS = {
    "eq": "等于",
    "ne": "不等于",
    "gt": "高于",
    "gte": "不低于",
    "lt": "低于",
    "lte": "不超过",
    "in": "属于",
    "contains": "包含",
}


def is_recommendation_followup(query: str) -> bool:
    text = query.strip()
    if any(
        marker in text
        for marker in ("结论是什么", "最终结论", "总结一下", "为什么这么排", "排名依据")
    ):
        return True
    if any(marker in text for marker in ("为什么", "为何")) and (
        len(_rank_numbers(text)) >= 2
        or any(marker in text for marker in ("它", "这个", "两者", "推荐", "前面"))
    ):
        return True
    return False


def _rank_numbers(text: str) -> list[int]:
    values: list[int] = []
    for raw in _RANK_RE.findall(text):
        value = int(raw) if raw.isdigit() else _RANK_VALUES[raw]
        if value not in values:
            values.append(value)
    return values


def _latest_response(session_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """SELECT response FROM recommendation_tasks
               WHERE session_id=?
               ORDER BY created_at DESC LIMIT 1""",
            (session_id,),
        ).fetchone()
    return json.loads(row["response"]) if row else None


def _candidate_at_position(response: dict[str, Any], position: int) -> dict | None:
    recommendation = response.get("recommendation") or {}
    candidates = recommendation.get("candidates") or []
    return candidates[position - 1] if 0 < position <= len(candidates) else None


def _constraint_sentence(previous: dict[str, Any]) -> str:
    recommendation = previous.get("recommendation") or {}
    constraints = (
        recommendation.get("normalized_requirements", {}).get("hard_constraints")
        or []
    )
    parts = []
    for item in constraints:
        label = _ATTRIBUTE_LABELS.get(
            item.get("attribute_key"), item.get("attribute_key")
        )
        operator = _OPERATOR_LABELS.get(
            item.get("operator"), item.get("operator")
        )
        unit = f" {item['unit']}" if item.get("unit") else ""
        parts.append(f"{label}{operator} {item.get('value')}{unit}")
    return "、".join(parts) if parts else "没有额外硬约束"


def _comparison_value(previous: dict[str, Any], entity_id: str, key: str):
    for row in previous.get("comparison", {}).get("rows") or []:
        if row.get("dimension") != key:
            continue
        for cell in row.get("values") or []:
            if cell.get("entity_id") == entity_id:
                return cell.get("value")
    return None


def _candidate_facts(previous: dict[str, Any], candidate: dict) -> str:
    keys = []
    for constraint in (
        (previous.get("recommendation") or {})
        .get("normalized_requirements", {})
        .get("hard_constraints")
        or []
    ):
        key = constraint.get("attribute_key")
        if key and key not in keys:
            keys.append(key)
    facts = []
    for key in keys:
        value = _comparison_value(previous, candidate["entity_id"], key)
        if value is not None:
            unit = next(
                (
                    item.get("unit")
                    for item in (
                        (previous.get("recommendation") or {})
                        .get("normalized_requirements", {})
                        .get("hard_constraints")
                        or []
                    )
                    if item.get("attribute_key") == key
                ),
                None,
            )
            facts.append(
                f"{_ATTRIBUTE_LABELS.get(key, key)} {value}{f' {unit}' if unit else ''}"
            )
    return "，".join(facts)


def _preference_values_equal(first: dict, second: dict) -> bool:
    first_preferences = {
        item.get("attribute_key"): item.get("value")
        for item in first.get("preference_summary") or []
    }
    second_preferences = {
        item.get("attribute_key"): item.get("value")
        for item in second.get("preference_summary") or []
    }
    if not first_preferences or set(first_preferences) != set(second_preferences):
        return False
    return all(
        first_preferences[key] == second_preferences[key]
        for key in first_preferences
    )


def _differentiating_fact_sentence(
    previous: dict[str, Any],
    first: dict,
    second: dict,
) -> str:
    preference_keys = {
        item.get("attribute_key")
        for item in first.get("preference_summary") or []
    }
    for constraint in (
        (previous.get("recommendation") or {})
        .get("normalized_requirements", {})
        .get("hard_constraints")
        or []
    ):
        key = constraint.get("attribute_key")
        if not key or key in preference_keys:
            continue
        first_value = _comparison_value(previous, first["entity_id"], key)
        second_value = _comparison_value(previous, second["entity_id"], key)
        if (
            isinstance(first_value, (int, float))
            and isinstance(second_value, (int, float))
            and first_value != second_value
        ):
            higher = first if first_value > second_value else second
            higher_value = max(first_value, second_value)
            lower_value = min(first_value, second_value)
            label = _ATTRIBUTE_LABELS.get(key, key)
            unit = constraint.get("unit") or ""
            return (
                f"如果你真正更重视{label}，应优先考虑 {higher['name']}："
                f"它的{label}为 {higher_value}{f' {unit}' if unit else ''}，"
                f"另一项为 {lower_value}{f' {unit}' if unit else ''}。"
            )
    return ""


def _comparison_sentence(
    previous: dict[str, Any],
    first: dict,
    second: dict,
) -> str:
    first_facts = _candidate_facts(previous, first)
    second_facts = _candidate_facts(previous, second)
    first_preferences = {
        item["attribute_key"]: item
        for item in first.get("preference_summary") or []
    }
    second_preferences = {
        item["attribute_key"]: item
        for item in second.get("preference_summary") or []
    }
    for key, first_value in first_preferences.items():
        second_value = second_preferences.get(key)
        if not second_value:
            continue
        label = _ATTRIBUTE_LABELS.get(key, key)
        left = first_value.get("value")
        right = second_value.get("value")
        if left is None or right is None:
            continue
        if left == right:
            return (
                f"这个前提并不成立：{first['name']}（{first_facts}）和"
                f"{second['name']}（{second_facts}）都满足本轮硬约束，"
                f"而且在“{label}优先”上都是 {left}，无法据此分出高下。"
                f"页面把 {first['name']} 放在前面，只是并列时按名称稳定排序，"
                "不代表它性能更好或更值得购买。"
            )
        direction = first_value.get("direction")
        better = (
            "更低" if direction == "minimize" and left < right
            else "更高" if direction == "maximize" and left > right
            else ""
        )
        if better:
            return (
                f"{first['name']}（{first_facts}）和"
                f"{second['name']}（{second_facts}）都满足硬约束；"
                f"前者的{label}为 {left}，后者为 {right}，"
                f"按“{label}优先”的本轮规则，第一名的{label}{better}，"
                "因此排在前面。这个排序只反映本轮偏好，不代表所有方面都更优。"
            )
    return (
        f"{first['name']}（{first_facts}）和"
        f"{second['name']}（{second_facts}）都满足当前硬约束。"
        "现有知识不足以证明第一名在所有方面更优，"
        "本轮名次只反映已定义的硬约束和偏好排序。"
    )


def answer_recommendation_followup(
    query: str,
    session_id: str | None,
) -> dict[str, Any] | None:
    if not session_id or not is_recommendation_followup(query):
        return None
    previous = _latest_response(session_id)
    if not previous:
        return None
    recommendation = previous.get("recommendation") or {}
    candidates = recommendation.get("candidates") or []
    if not candidates:
        return None

    ranks = _rank_numbers(query)
    first = _candidate_at_position(previous, ranks[0]) if len(ranks) >= 2 else candidates[0]
    if not first:
        return None
    second = (
        _candidate_at_position(previous, ranks[1])
        if len(ranks) >= 2
        else candidates[1] if len(candidates) > 1 else None
    )

    if second and any(marker in query for marker in ("为什么", "为何")):
        tied = _preference_values_equal(first, second)
        summary = (
            f"本轮硬约束是{_constraint_sentence(previous)}。"
            f"{_comparison_sentence(previous, first, second)}"
        )
        if tied:
            summary += (
                "因此这两项在当前条件下应视为并列；"
                "如果改变最重视的条件，排序才可能变化。"
            )
            summary += _differentiating_fact_sentence(previous, first, second)
    else:
        tied_top = len(candidates) > 1 and _preference_values_equal(
            candidates[0], candidates[1]
        )
        if tied_top:
            summary = (
                f"本轮硬约束是{_constraint_sentence(previous)}。"
                f"{candidates[0]['name']} 和 {candidates[1]['name']} "
                "在本轮偏好上并列，不能仅凭页面先后顺序判断谁更好。"
            )
            if len(candidates) > 2:
                summary += f"其余候选依次为 {'、'.join(item['name'] for item in candidates[2:])}。"
        else:
            summary = "本轮结论是：" + "；".join(
                f"第 {item['rank']} 名 {item['name']}" for item in candidates[:3]
            ) + "。"
            if candidates:
                summary += (
                    f"综合当前硬约束和偏好，优先考虑 {candidates[0]['name']}。"
                )

    evidence_ids = list(
        dict.fromkeys(
            evidence_id
            for candidate in (first, second)
            if candidate
            for evidence_id in candidate.get("evidence_ids") or []
        )
    )
    citations = [
        item
        for item in previous.get("citations") or []
        if item.get("evidence_id") in evidence_ids
    ]
    return {
        "task_id": previous.get("task_id", "task_recommendation_followup"),
        "status": "completed",
        "query": query,
        "summary": summary,
        "plan": [],
        "steps": [],
        "sections": [],
        "comparison": {"columns": [], "rows": []},
        "citations": citations,
        "missing_information": [],
        "warnings": [],
        "error": None,
        "interaction": {"state": "ready", "questions": []},
    }
