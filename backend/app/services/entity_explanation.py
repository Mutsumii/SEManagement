"""Fast, evidence-grounded explanations for one known published entity."""

from __future__ import annotations

import re
from typing import Any
from uuid import uuid4

from ..db.database import connect
from ..db.repositories import knowledge as repo

_MODEL_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"((?:[A-Za-z]+[- ]?\d{2,5}[A-Za-z0-9-]*|MI\d{3}[A-Za-z0-9]*))"
    r"(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_ATTRIBUTE_LABELS = {
    "memory_capacity_gb": "显存容量",
    "memory_bandwidth_tb_s": "显存带宽",
    "power_consumption_w": "功耗",
    "interconnect": "互联技术",
    "compute_precision": "计算精度",
    "software_ecosystem": "软件生态",
}
_ATTRIBUTE_ORDER = [
    "memory_capacity_gb",
    "memory_bandwidth_tb_s",
    "power_consumption_w",
    "interconnect",
    "compute_precision",
    "software_ecosystem",
]


def _candidate_score(query: str, entity: dict) -> int:
    q = query.casefold()
    name = str(entity.get("name") or "").casefold()
    aliases = [str(item).casefold() for item in entity.get("aliases") or []]
    if name and name in q:
        return 1000 + len(name)
    for alias in aliases:
        if alias and alias in q:
            return 800 + len(alias)
    query_tokens = {item.casefold() for item in _MODEL_TOKEN_RE.findall(query)}
    name_tokens = {item.casefold() for item in _MODEL_TOKEN_RE.findall(name)}
    return max(
        (len(token) for token in query_tokens & name_tokens),
        default=0,
    )


def _find_one_entity(conn, query: str) -> tuple[dict, list[str]] | None:
    scored: list[tuple[int, dict, list[str]]] = []
    for _, summary in repo.search(conn, "", ["product"]):
        entity = repo.entity(conn, summary["entity_id"])
        if not entity:
            continue
        score = _candidate_score(query, entity)
        if score:
            scored.append(
                (
                    score,
                    entity,
                    list(summary.get("evidence_ids") or []),
                )
            )
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[0], item[1]["name"].casefold()))
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None
    _, entity, entity_evidence = scored[0]
    return entity, entity_evidence


def _fact_sentence(entity: dict) -> str:
    attributes = {
        item["key"]: item
        for item in entity.get("attributes") or []
    }
    facts = []
    for key in _ATTRIBUTE_ORDER:
        attribute = attributes.get(key)
        if not attribute:
            continue
        value = attribute.get("value")
        unit = attribute.get("unit")
        facts.append(
            f"{_ATTRIBUTE_LABELS.get(key, key)}为 {value}"
            f"{f' {unit}' if unit else ''}"
        )
    return "；".join(facts)


def _citations(conn, evidence_ids: list[str]) -> list[dict[str, Any]]:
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


def explain_entity(query: str) -> dict[str, Any] | None:
    with connect() as conn:
        found = _find_one_entity(conn, query)
        if not found:
            return None
        entity, entity_evidence = found
        evidence_ids = list(entity_evidence)
        for attribute in entity.get("attributes") or []:
            evidence_ids.extend(attribute.get("evidence_ids") or [])
        citations = _citations(conn, evidence_ids)

    name = entity["name"]
    category = entity.get("category") or "相关产品"
    description = (entity.get("description") or "").strip().rstrip("。.")
    facts = _fact_sentence(entity)
    summary = (
        f"{name} 在当前已发布知识中的定位是{category}。"
        f"{f'{description}。' if description else ''}"
        f"{f'已核实的关键信息包括：{facts}。' if facts else ''}"
        "如果这些指标与你的模型规模、并发量、预算和部署方式匹配，"
        "它可以作为候选方案。"
        "但当前知识不能证明它在所有场景下都是最优选择；"
        "实际选型还需要结合推理吞吐、价格、兼容性和部署限制核实。"
    )
    return {
        "task_id": "task_" + uuid4().hex,
        "status": "completed" if citations else "partial",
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
