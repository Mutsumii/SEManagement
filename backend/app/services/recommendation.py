"""Deterministic requirement modeling and evidence-grounded recommendations."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..db.database import connect
from ..db.repositories import knowledge as repo
from .ontology import get_ontology_registry


class RecommendationError(Exception):
    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


_MISSING_AS_ZERO_RE = re.compile(
    r"(?:缺失|没有|缺少).{0,40}(?:按|当作|视为|算作).{0,8}(?:0|零)\s*GB?"
    r"|(?:按|当作|视为|算作).{0,8}(?:0|零)\s*GB?.{0,40}(?:缺失|没有|缺少)",
    re.IGNORECASE,
)


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def _loads(value: str) -> Any:
    return json.loads(value)


def _attribute_map(entity: dict) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    for attribute in entity.get("attributes", []):
        result.setdefault(attribute["key"], []).append(attribute)
    return result


def _attribute_value(attribute: dict) -> Any:
    if attribute.get("value_type") == "number":
        return attribute.get("normalized_value", attribute.get("value"))
    return attribute.get("value")


def _constraint_label(constraint: dict) -> str:
    unit = f" {constraint['unit']}" if constraint.get("unit") else ""
    operator_labels = {
        "eq": "等于",
        "ne": "不等于",
        "gt": "高于",
        "gte": "不低于",
        "lt": "低于",
        "lte": "不超过",
        "in": "属于",
        "contains": "包含",
    }
    attribute = {
        "memory_capacity_gb": "显存容量",
        "power_consumption_w": "功耗",
        "memory_bandwidth_tb_s": "显存带宽",
        "interconnect": "互联技术",
        "compute_precision": "计算精度",
        "software_ecosystem": "软件生态",
    }.get(constraint["attribute_key"], constraint["attribute_key"])
    operator = operator_labels.get(
        constraint["operator"], constraint["operator"]
    )
    return f"{attribute}{operator} {constraint['value']}{unit}"


_ATTRIBUTE_LABELS = {
    "memory_capacity_gb": "显存容量",
    "power_consumption_w": "功耗",
    "memory_bandwidth_tb_s": "显存带宽",
    "interconnect": "互联技术",
    "compute_precision": "计算精度",
    "software_ecosystem": "软件生态",
    "price_usd": "价格",
}


def _attribute_label(key: str) -> str:
    return _ATTRIBUTE_LABELS.get(key, key)


def _is_relevant_product(
    query: str,
    entity: dict,
    hard_constraints: list[dict],
) -> bool:
    """Avoid presenting unrelated product classes as comparable GPU candidates."""

    constraint_keys = {item.get("attribute_key") for item in hard_constraints}
    gpu_request = bool(
        constraint_keys & {"memory_capacity_gb", "power_consumption_w"}
    ) or any(
        token in query
        for token in ("GPU", "显存", "加速卡", "算力卡", "推理部署", "算力方案")
    )
    if not gpu_request:
        return True
    text = " ".join(
        str(entity.get(key) or "")
        for key in ("entity_id", "name", "category", "description")
    )
    return any(
        token in text
        for token in (
            "GPU",
            "加速卡",
            "加速器",
            "推理芯片",
            "训练芯片",
            "AI芯片",
            "AI服务器",
            "计算系统",
            "超级芯片",
        )
    )


def _satisfies(actual: Any, constraint: dict) -> bool:
    expected = constraint.get("value")
    operator = constraint.get("operator")
    if operator == "eq":
        return actual == expected
    if operator == "ne":
        return actual != expected
    if operator in {"gt", "gte", "lt", "lte"}:
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        if isinstance(expected, bool) or not isinstance(expected, (int, float)):
            return False
        return {
            "gt": actual > expected,
            "gte": actual >= expected,
            "lt": actual < expected,
            "lte": actual <= expected,
        }[operator]
    if operator == "in":
        return actual in expected if isinstance(expected, list) else False
    if operator == "contains":
        return str(expected).casefold() in str(actual).casefold()
    return False


def _parse_requirements(query: str, supplied: dict | None) -> dict[str, Any]:
    supplied = supplied or {}
    hard = list(supplied.get("hard_constraints") or [])
    preferences = list(supplied.get("soft_preferences") or [])
    unknowns: list[str] = []

    if not hard:
        memory_match = re.search(
            r"显存(?:容量)?(?:至少|不低于|>=|≥)\s*(\d+(?:\.\d+)?)\s*GB",
            query,
            re.IGNORECASE,
        )
        if memory_match:
            hard.append(
                {
                    "attribute_key": "memory_capacity_gb",
                    "operator": "gte",
                    "value": float(memory_match.group(1)),
                    "unit": "GB",
                }
            )
        power_match = re.search(
            r"功耗(?:不超过|不高于|<=|≤)\s*(\d+(?:\.\d+)?)\s*W",
            query,
            re.IGNORECASE,
        )
        if power_match:
            hard.append(
                {
                    "attribute_key": "power_consumption_w",
                    "operator": "lte",
                    "value": float(power_match.group(1)),
                    "unit": "W",
                }
            )

    preference_keys = {item.get("attribute_key") for item in preferences}
    if not preferences:
        if any(token in query for token in ("低功耗", "功耗优先", "省电")):
            preferences.append(
                {
                    "attribute_key": "power_consumption_w",
                    "direction": "minimize",
                    "importance": 5,
                    "unit": "W",
                }
            )
        if any(token in query for token in ("显存优先", "大显存")):
            preferences.append(
                {
                    "attribute_key": "memory_capacity_gb",
                    "direction": "maximize",
                    "importance": 4,
                    "unit": "GB",
                }
            )
        if any(token in query for token in ("便宜", "成本优先", "价格优先")):
            preferences.append(
                {
                    "attribute_key": "price_usd",
                    "direction": "minimize",
                    "importance": 5,
                    "unit": "USD",
                }
            )
        preference_keys = {item.get("attribute_key") for item in preferences}

    if "price_usd" in preference_keys:
        unknowns.append("budget_range")
    if not any(token in query.casefold() for token in ("推理", "训练", "inference", "training")):
        unknowns.append("workload")
    if not re.search(r"\d+(?:\.\d+)?\s*(?:B|亿)", query, re.IGNORECASE):
        unknowns.append("model_scale")
    if not any(token in query for token in ("单节点", "多节点", "本地", "云端")):
        unknowns.append("deployment_environment")

    return {
        "target_entity_type": supplied.get("target_entity_type")
        or "product",
        "goal": supplied.get("goal") or query,
        "hard_constraints": hard,
        "soft_preferences": preferences,
        "unknowns": list(dict.fromkeys(unknowns)),
        "ask_if_underspecified": supplied.get("ask_if_underspecified", True),
        "candidate_limit": int(supplied.get("candidate_limit") or 10),
        "session_id": supplied.get("session_id"),
    }


class RecommendationService:
    def recommend(
        self,
        query: str,
        context: dict | None = None,
        *,
        persist: bool = True,
    ) -> dict[str, Any]:
        if _MISSING_AS_ZERO_RE.search(query):
            raise RecommendationError(
                "INVALID_CONSTRAINT",
                "Missing attributes cannot be treated as zero or excluded as a zero-valued fact.",
            )
        requirements = _parse_requirements(query, context)
        ontology = get_ontology_registry()
        connection = connect(write=True) if persist else connect()
        with connection as conn:
            session_id = requirements.get("session_id")
            if session_id:
                row = conn.execute(
                    "SELECT preferences FROM session_preferences WHERE session_id=?",
                    (session_id,),
                ).fetchone()
                if row:
                    stored = _loads(row["preferences"])
                    current_hard_keys = {
                        item.get("attribute_key")
                        for item in requirements["hard_constraints"]
                    }
                    requirements["hard_constraints"] = [
                        item
                        for item in stored.get("hard_constraints") or []
                        if item.get("attribute_key") not in current_hard_keys
                    ] + requirements["hard_constraints"]
                    current_preference_keys = {
                        item.get("attribute_key")
                        for item in requirements["soft_preferences"]
                    }
                    requirements["soft_preferences"] = [
                        item
                        for item in stored.get("soft_preferences") or []
                        if item.get("attribute_key") not in current_preference_keys
                    ] + requirements["soft_preferences"]
                    rejected_entity_ids = set(
                        stored.get("rejected_entity_ids") or []
                    )
                else:
                    rejected_entity_ids = set()
            else:
                rejected_entity_ids = set()

            if (
                requirements["ask_if_underspecified"]
                and requirements["unknowns"]
                and not requirements["hard_constraints"]
            ):
                response = self._clarification_response(query, requirements)
                if persist:
                    self._persist_task(conn, query, requirements, response)
                return response

            matched = repo.search(
                conn, "", [requirements["target_entity_type"]]
            )
            scoped_match_count = 0
            synthetic_excluded_count = 0
            candidates: list[dict[str, Any]] = []
            excluded: list[dict[str, Any]] = []
            missing: list[dict[str, Any]] = []
            warnings: list[str] = []
            evidence_ids: list[str] = []

            for _, summary in matched:
                entity_id = summary["entity_id"]
                if entity_id.startswith(("product-demo-", "product-e2e-")):
                    synthetic_excluded_count += 1
                    continue
                if summary["entity_id"] in rejected_entity_ids:
                    excluded.append(
                        {
                            "entity_id": summary["entity_id"],
                            "name": summary["name"],
                            "eligibility": "excluded",
                            "violated_constraints": [],
                            "unknown_constraints": [],
                            "reason": "用户在本次会话中已明确拒绝该候选",
                        }
                    )
                    warnings.append(
                        f"已按会话反馈排除用户拒绝的候选 {summary['entity_id']}。"
                    )
                    continue
                entity = repo.entity(conn, summary["entity_id"])
                if not entity:
                    continue
                if any(
                    token in (entity.get("description") or "").casefold()
                    for token in ("synthetic", "只用于", "仅用于", "合成样例")
                ):
                    synthetic_excluded_count += 1
                    continue
                if not _is_relevant_product(
                    query, entity, requirements["hard_constraints"]
                ):
                    continue
                scoped_match_count += 1
                attrs = _attribute_map(entity)
                matched_labels: list[str] = []
                violated_labels: list[str] = []
                unknown_labels: list[str] = []
                candidate_evidence: list[str] = []
                constraint_values: list[dict[str, Any]] = []
                for constraint in requirements["hard_constraints"]:
                    key = constraint["attribute_key"]
                    label = _constraint_label(constraint)
                    values = attrs.get(key) or []
                    metric_id = ontology.metric_for_attribute(
                        {"key": key, "display_name": key}
                    )
                    metric_evaluation = (
                        ontology.evaluation_for_constraint(
                            key,
                            values,
                            entity=entity,
                            target_unit=constraint.get("unit"),
                        )
                        if metric_id is not None
                        else None
                    )
                    if not values or (
                        metric_evaluation is not None
                        and metric_evaluation.status != "available"
                    ):
                        unknown_labels.append(label)
                        missing.append(
                            {
                                "entity_id": entity["entity_id"],
                                "field": key,
                                "reason": (
                                    (
                                        f"该指标的当前条件不能支持自动判断："
                                        f"{metric_evaluation.reason}。"
                                    )
                                    if metric_evaluation is not None
                                    else (
                                        f"当前已发布知识未收录该产品的"
                                        f"{_attribute_label(key)}结构化参数，"
                                        "因此无法判断是否满足硬约束。"
                                    )
                                ),
                            }
                        )
                        continue
                    actual = (
                        metric_evaluation.value
                        if metric_evaluation is not None
                        else _attribute_value(values[0])
                    )
                    attribute_evidence_ids = (
                        list(metric_evaluation.evidence_ids)
                        if metric_evaluation is not None
                        else list(
                            dict.fromkeys(values[0].get("evidence_ids") or [])
                        )
                    )
                    constraint_values.append(
                        {
                            "attribute_key": key,
                            "operator": constraint["operator"],
                            "expected_value": constraint.get("value"),
                            "value": actual,
                            "unit": constraint.get("unit"),
                            "status": "available",
                            "evidence_ids": attribute_evidence_ids,
                        }
                    )
                    for attribute in values:
                        candidate_evidence.extend(attribute.get("evidence_ids") or [])
                    if _satisfies(actual, constraint):
                        matched_labels.append(label)
                    else:
                        violated_labels.append(
                            f"{label}（实际 {actual}）"
                        )

                eligibility = (
                    "excluded"
                    if violated_labels
                    else "uncertain"
                    if unknown_labels
                    else "eligible"
                )
                preference_summary = []
                preference_values = []
                for preference in requirements["soft_preferences"]:
                    key = preference["attribute_key"]
                    values = attrs.get(key) or []
                    metric_id = ontology.metric_for_attribute(
                        {"key": key, "display_name": key}
                    )
                    metric_evaluation = (
                        ontology.evaluation_for_constraint(
                            key,
                            values,
                            entity=entity,
                            target_unit=preference.get("unit"),
                        )
                        if metric_id is not None
                        else None
                    )
                    if metric_evaluation is not None:
                        value = (
                            metric_evaluation.value
                            if metric_evaluation.status == "available"
                            else None
                        )
                    else:
                        value = _attribute_value(values[0]) if values else None
                    status = "available" if value is not None else "missing"
                    if values:
                        candidate_evidence.extend(values[0].get("evidence_ids") or [])
                    else:
                        missing.append(
                            {
                                "entity_id": entity["entity_id"],
                                "field": key,
                                "reason": (
                                    f"当前已发布知识缺少该产品的"
                                    f"{_attribute_label(key)}可靠数据，"
                                    "因此未参与该项偏好排序。"
                                ),
                            }
                        )
                    preference_summary.append(
                        {
                            "attribute_key": key,
                            "direction": preference["direction"],
                            "value": value,
                            "status": status,
                        }
                    )
                    preference_values.append(value)

                if eligibility != "eligible":
                    excluded.append(
                        {
                            "entity_id": entity["entity_id"],
                            "name": entity["name"],
                            "eligibility": eligibility,
                            "violated_constraints": violated_labels,
                            "unknown_constraints": unknown_labels,
                            "reason": (
                                "违反硬约束"
                                if eligibility == "excluded"
                                else "关键属性缺失，不能确认满足硬约束"
                            ),
                        }
                    )
                    continue

                candidate_evidence = list(dict.fromkeys(candidate_evidence))
                evidence_ids.extend(candidate_evidence)
                candidates.append(
                    {
                        "rank": None,
                        "entity_id": entity["entity_id"],
                        "name": entity["name"],
                        "eligibility": "eligible",
                        "matched_constraints": matched_labels,
                        "violated_constraints": [],
                        "unknown_constraints": [],
                        "_constraint_values": constraint_values,
                        "preference_summary": preference_summary,
                        "score": None,
                        "evidence_ids": candidate_evidence,
                        "_preference_values": preference_values,
                        "reason": self._build_reason(
                            matched_labels, preference_summary
                        ),
                    }
                )

            ranked = self._rank(candidates, requirements["soft_preferences"])
            previous_signature: tuple | None = None
            current_rank = 0
            for index, candidate in enumerate(ranked, start=1):
                if requirements["soft_preferences"]:
                    signature = tuple(
                        (
                            item["attribute_key"],
                            item["direction"],
                            item["value"],
                            item["status"],
                        )
                        for item in candidate["preference_summary"]
                    )
                    if signature != previous_signature:
                        current_rank = index
                        previous_signature = signature
                    candidate["rank"] = current_rank
                else:
                    candidate["rank"] = index
                candidate.pop("_preference_values", None)

            if synthetic_excluded_count:
                warnings.append(
                    f"已忽略 {synthetic_excluded_count} 个测试实体，"
                    "它们不计入正式推荐结果。"
                )

            if not scoped_match_count:
                rec_status = "no_match"
            elif not ranked:
                rec_status = "no_match" if excluded else "insufficient_data"
            elif requirements["soft_preferences"] and all(
                not any(
                    item["status"] == "available"
                    for item in candidate["preference_summary"]
                )
                for candidate in ranked
            ):
                rec_status = "insufficient_data"
            else:
                rec_status = "ranked"

            if rec_status == "insufficient_data":
                warnings.append("缺少可用于排序的偏好属性，未生成数值分数或确定排名。")
            if requirements["soft_preferences"] and any(
                item["attribute_key"] == "price_usd"
                for item in requirements["soft_preferences"]
            ):
                warnings.append("已发布知识缺少可靠价格数据，不能得出最低成本结论。")

            missing = self._deduplicate_missing(missing)
            missing_entity_count = len(
                {
                    item["entity_id"]
                    for item in missing
                    if item.get("entity_id")
                }
            )
            if len(missing) > 4 and missing_entity_count:
                missing = [
                    {
                        "entity_id": None,
                        "field": "候选数据覆盖",
                        "reason": (
                            f"本轮候选范围中有 {missing_entity_count} 个产品"
                            "缺少至少一项关键结构化参数，未参与完整排序；"
                            "系统没有把缺失值当作 0。"
                        ),
                    }
                ]
            citations = self._citations(conn, evidence_ids)
            response = self._response(
                query=query,
                requirements=requirements,
                status=rec_status,
                candidates=ranked[: requirements["candidate_limit"]],
                excluded=excluded[: requirements["candidate_limit"]],
                missing=missing,
                warnings=warnings,
                citations=citations,
            )
            if persist:
                self._persist_task(conn, query, requirements, response)
            return response

    @staticmethod
    def _rank(
        candidates: list[dict], preferences: list[dict]
    ) -> list[dict]:
        if not candidates:
            return []
        if not preferences:
            return sorted(candidates, key=lambda item: item["name"].casefold())

        def key(item: dict) -> tuple:
            parts = []
            preference_values = item.get("_preference_values", [])
            ordered_preferences = sorted(
                enumerate(preferences),
                key=lambda pair: (-int(pair[1].get("importance") or 0), pair[0]),
            )
            for original_index, preference in ordered_preferences:
                value = (
                    preference_values[original_index]
                    if original_index < len(preference_values)
                    else None
                )
                missing = value is None or isinstance(value, bool) or not isinstance(
                    value, (int, float)
                )
                numeric = 0 if missing else float(value)
                if preference["direction"] == "minimize":
                    numeric = numeric if missing else numeric
                elif preference["direction"] == "maximize":
                    numeric = numeric if missing else -numeric
                parts.append((1 if missing else 0, numeric))
            return tuple(parts) + (item["name"].casefold(),)

        return sorted(candidates, key=key)

    @staticmethod
    def _build_reason(
        matched: list[str], preference_summary: list[dict]
    ) -> str:
        matched_text = "、".join(matched) if matched else "无硬约束"
        preference_parts = []
        for item in preference_summary:
            if item["status"] == "available":
                attribute = _ATTRIBUTE_LABELS.get(
                    item["attribute_key"], item["attribute_key"]
                )
                preference_parts.append(
                    f"{attribute}={item['value']}"
                )
            else:
                attribute = _ATTRIBUTE_LABELS.get(
                    item["attribute_key"], item["attribute_key"]
                )
                preference_parts.append(
                    f"{attribute}缺失"
                )
        return (
            f"满足已验证约束：{matched_text}；"
            f"偏好依据：{'，'.join(preference_parts) if preference_parts else '未提供'}。"
        )

    @staticmethod
    def _deduplicate_missing(items: list[dict]) -> list[dict]:
        result = []
        seen = set()
        for item in items:
            key = (item.get("entity_id"), item.get("field"))
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
        return result

    @staticmethod
    def _citations(conn, evidence_ids: list[str]) -> list[dict]:
        result = []
        for evidence_id in dict.fromkeys(evidence_ids):
            value = repo.evidence(conn, evidence_id)
            if not value:
                continue
            source = value["source"]
            result.append(
                {
                    "evidence_id": value["evidence_id"],
                    "source_id": value["source_id"],
                    "source_title": source["title"],
                    "url": source.get("url"),
                    "locator": value["locator"],
                    "quote": value["quote"],
                    "source_version": value.get("source_version"),
                    "captured_at": value["captured_at"],
                }
            )
        return result

    def _clarification_response(
        self, query: str, requirements: dict
    ) -> dict:
        questions = []
        if "budget_range" in requirements["unknowns"]:
            questions.append(
                {
                    "question_id": "q_budget",
                    "question": "你希望把预算控制在什么范围？",
                    "reason": "预算会影响成本偏好；当前知识库没有可靠价格数据。",
                }
            )
        if "model_scale" in requirements["unknowns"]:
            questions.append(
                {
                    "question_id": "q_model_scale",
                    "question": "目标模型的参数量或量化规模大约是多少？",
                    "reason": "模型规模会影响显存和部署条件。",
                }
            )
        if not questions:
            questions.append(
                {
                    "question_id": "q_goal",
                    "question": "请补充推理或训练场景、显存下限和部署范围。",
                    "reason": "当前信息不足以形成可验证的候选筛选。",
                }
            )
        return {
            "task_id": "task_" + uuid4().hex,
            "status": "partial",
            "query": query,
            "summary": "当前需求仍缺少会影响推荐结论的关键条件，暂不生成确定排名。",
            "plan": [],
            "steps": [],
            "sections": [],
            "comparison": {"columns": [], "rows": []},
            "citations": [],
            "missing_information": [],
            "warnings": ["未回答的未知条件不会被当作确定值。"],
            "error": None,
            "interaction": {
                "state": "awaiting_clarification",
                "questions": questions,
            },
            "recommendation": {
                "status": "needs_clarification",
                "target_entity_type": requirements["target_entity_type"],
                "normalized_requirements": {
                    "goal": requirements["goal"],
                    "hard_constraints": requirements["hard_constraints"],
                    "soft_preferences": requirements["soft_preferences"],
                    "unknowns": requirements["unknowns"],
                },
                "ranking_method": "none",
                "candidates": [],
                "excluded_candidates": [],
                "explanation": "预算或目标模型规模未明确，暂不生成确定排名。",
                "evidence_ids": [],
            },
        }

    def _response(
        self,
        *,
        query: str,
        requirements: dict,
        status: str,
        candidates: list[dict],
        excluded: list[dict],
        missing: list[dict],
        warnings: list[str],
        citations: list[dict],
    ) -> dict:
        summary = (
            "已完成结构化需求筛选和透明排序。"
            if status == "ranked"
            else "已完成需求结构化，但当前数据不足，不能形成可靠排名。"
        )
        sections = [
            {
                "title": "需求理解",
                "content": (
                    f"目标：{requirements['goal']}；"
                    f"硬约束 {len(requirements['hard_constraints'])} 项；"
                    f"软偏好 {len(requirements['soft_preferences'])} 项；"
                    f"未知项：{', '.join(requirements['unknowns']) or '无'}。"
                ),
                "citation_ids": [],
            }
        ]
        columns = [
            {"entity_id": item["entity_id"], "name": item["name"]}
            for item in candidates
        ]
        rows = []
        for constraint in requirements["hard_constraints"]:
            key = constraint["attribute_key"]
            values = []
            for item in candidates:
                summary_item = next(
                    (
                        constraint_value
                        for constraint_value in item["_constraint_values"]
                        if constraint_value["attribute_key"] == key
                    ),
                    None,
                )
                values.append(
                    {
                        "entity_id": item["entity_id"],
                        "value": summary_item["value"] if summary_item else None,
                        "display_value": (
                            str(summary_item["value"])
                            if summary_item and summary_item["value"] is not None
                            else "未找到可靠数据"
                        ),
                        "status": (
                            "available"
                            if summary_item and summary_item["value"] is not None
                            else "missing"
                        ),
                        "evidence_ids": (
                            summary_item["evidence_ids"] if summary_item else []
                        ),
                    }
                )
            rows.append(
                {
                    "dimension": key,
                    "display_name": key,
                    "unit": constraint.get("unit"),
                    "values": values,
                }
            )
        for item in candidates:
            item.pop("_constraint_values", None)
        response = {
            "task_id": "task_" + uuid4().hex,
            "status": "completed" if status == "ranked" else "partial",
            "query": query,
            "summary": summary,
            "plan": [
                {
                    "step_id": "plan-1",
                    "description": "结构化用户目标、硬约束、软偏好与未知项",
                    "status": "completed",
                },
                {
                    "step_id": "plan-2",
                    "description": "使用已发布知识执行确定性筛选与透明排序",
                    "status": "completed" if status == "ranked" else "skipped",
                },
            ],
            "steps": [],
            "sections": sections,
            "comparison": {"columns": columns, "rows": rows},
            "citations": citations,
            "missing_information": missing,
            "warnings": warnings,
            "error": None,
            "interaction": {"state": "ready", "questions": []},
            "recommendation": {
                "status": status,
                "target_entity_type": requirements["target_entity_type"],
                "normalized_requirements": {
                    "goal": requirements["goal"],
                    "hard_constraints": requirements["hard_constraints"],
                    "soft_preferences": requirements["soft_preferences"],
                    "unknowns": requirements["unknowns"],
                },
                "ranking_method": "rule_based" if status == "ranked" else "none",
                "candidates": candidates,
                "excluded_candidates": excluded,
                "explanation": summary,
                "evidence_ids": [item["evidence_id"] for item in citations],
            },
        }
        return response

    @staticmethod
    def _persist_task(
        conn, query: str, requirements: dict, response: dict
    ) -> None:
        conn.execute(
            "INSERT INTO recommendation_tasks(task_id,session_id,query,response,created_at) VALUES (?,?,?,?,?)",
            (
                response["task_id"],
                requirements.get("session_id"),
                query,
                _dump(response),
                _now(),
            ),
        )


def get_session_preferences(session_id: str) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM session_preferences WHERE session_id=?", (session_id,)
        ).fetchone()
    if not row:
        raise RecommendationError("SESSION_NOT_FOUND", "Session preference not found", 404)
    return {
        "session_id": row["session_id"],
        "preferences": _loads(row["preferences"]),
        "source": row["source"],
        "confirmed": bool(row["confirmed"]),
        "updated_at": row["updated_at"],
    }


def store_feedback(payload: dict) -> dict:
    feedback_type = payload.get("feedback_type")
    if feedback_type not in {"accept", "reject", "modify_constraints", "other"}:
        raise RecommendationError("VALIDATION_ERROR", "Invalid feedback_type")
    task_id = str(payload.get("task_id") or "")
    if not task_id:
        raise RecommendationError("VALIDATION_ERROR", "task_id is required")
    session_id = payload.get("session_id")
    preference_updates = payload.get("preference_updates")
    feedback_id = "feedback_" + uuid4().hex
    now = _now()
    with connect(write=True) as conn:
        task = conn.execute(
            "SELECT task_id FROM recommendation_tasks WHERE task_id=?", (task_id,)
        ).fetchone()
        if not task:
            raise RecommendationError("TASK_NOT_FOUND", "Recommendation task not found", 404)
        conn.execute(
            "INSERT INTO recommendation_feedback(feedback_id,task_id,session_id,feedback_type,selected_entity_ids,rejected_entity_ids,preference_updates,comment,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                feedback_id,
                task_id,
                session_id,
                feedback_type,
                _dump(payload.get("selected_entity_ids") or []),
                _dump(payload.get("rejected_entity_ids") or []),
                _dump(preference_updates) if preference_updates is not None else None,
                payload.get("comment"),
                now,
            ),
        )
        if session_id:
            existing = conn.execute(
                "SELECT preferences FROM session_preferences WHERE session_id=?",
                (session_id,),
            ).fetchone()
            current = _loads(existing["preferences"]) if existing else {}
            if preference_updates is not None and not isinstance(
                preference_updates, dict
            ):
                raise RecommendationError("VALIDATION_ERROR", "preference_updates must be an object")
            if preference_updates is not None:
                current.update(preference_updates)
            rejected_entity_ids = set(current.get("rejected_entity_ids") or [])
            rejected_entity_ids.update(payload.get("rejected_entity_ids") or [])
            rejected_entity_ids.difference_update(
                payload.get("selected_entity_ids") or []
            )
            if rejected_entity_ids:
                current["rejected_entity_ids"] = sorted(rejected_entity_ids)
            else:
                current.pop("rejected_entity_ids", None)
            conn.execute(
                "INSERT INTO session_preferences(session_id,preferences,source,confirmed,updated_at) VALUES (?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET preferences=excluded.preferences,source=excluded.source,confirmed=excluded.confirmed,updated_at=excluded.updated_at",
                (
                    session_id,
                    _dump(current),
                    "explicit_user_input",
                    1,
                    now,
                ),
            )
    return {
        "feedback_id": feedback_id,
        "stored": True,
        "preference_scope": "session" if session_id else "task",
    }
