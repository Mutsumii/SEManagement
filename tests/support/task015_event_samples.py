"""Emit minimal, redacted host events for the three TASK-015 fixes."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for _path in (ROOT, BACKEND):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.agent import AgentConfig, AgentService, build_default_registry


class _Scripted:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, **_kwargs) -> dict[str, Any]:
        return self.responses.pop(0)


def _plan() -> dict[str, Any]:
    return {
        "task_type": "single_entity",
        "target_queries": ["Demo A"],
        "target_entity_types": ["product"],
        "dimensions": ["memory_capacity_gb"],
        "plan": [{"step_id": "plan-1", "description": "脱敏事件探针"}],
    }


def _get_a() -> dict[str, Any]:
    return {
        "action": "call_tool",
        "tool_name": "get_entity",
        "arguments": {"entity_id": "product-demo-a"},
        "input_summary": "核实示例产品 A",
    }


def _finish() -> dict[str, Any]:
    return {"action": "finish", "reason": "已取得可核实依据"}


def _synthesis(citation_ids: list[str]) -> dict[str, Any]:
    return {
        "summary": "脱敏探针结果。",
        "sections": [
            {
                "title": "核实结果",
                "content": "仅使用最终结构化绑定。",
                "citation_ids": citation_ids,
            }
        ],
        "additional_missing_information": [],
        "additional_warnings": [],
    }


def _run(responses: list[dict[str, Any]], query: str, enabled: bool):
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=_Scripted(responses),
        config=AgentConfig(method_resources_enabled=enabled),
    )
    response = service.run({"query": query})
    assert service.last_task_record is not None
    return response, service.last_task_record


def build_payload() -> dict[str, Any]:
    d01_response, d01_audit = _run(
        [
            _plan(),
            {"action": "get_entity", "entity_id": "product-demo-a"},
            _get_a(),
            _finish(),
            _synthesis(["evidence-demo-001"]),
        ],
        "核实示例产品 A；此动作对象是按旧警告重建，不是原始响应回放。",
        False,
    )

    method_response, method_audit = _run(
        [
            _plan(),
            {"action": "read_method", "id": "denominator"},
            _get_a(),
            _finish(),
            _synthesis(["evidence-demo-001"]),
        ],
        "请分析命中率的分母与样例产品 A。",
        True,
    )

    citation_response, citation_audit = _run(
        [
            {
                "task_type": "general_research",
                "target_queries": ["GPU"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "引用绑定探针"}],
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "GPU", "limit": 10},
                "input_summary": "检索多个候选",
            },
            _get_a(),
            _finish(),
            _synthesis(["evidence-demo-001"]),
        ],
        "只说明示例产品 A 的显存。",
        False,
    )

    return {
        "basis": {
            "original_raw_model_bodies_saved": False,
            "reconstructed_actions_are_not_replays": True,
            "network": False,
            "formal_database_read": False,
        },
        "reconstructed_get_entity": {
            "status": d01_response.status,
            "protocol_events": d01_audit["protocol_events"],
            "warnings": [
                warning
                for warning in d01_response.warnings
                if "TOOL_NAME_AS_ACTION" in warning
            ],
            "tool_names": [step.tool_name for step in d01_response.steps],
            "final_citation_ids": [
                citation.evidence_id for citation in d01_response.citations
            ],
        },
        "active_method_read": {
            "status": method_response.status,
            "method_events": method_audit["method_events"],
            "final_citation_ids": [
                citation.evidence_id for citation in method_response.citations
            ],
        },
        "final_citation_binding": {
            "status": citation_response.status,
            "tool_seen_evidence_count": len(
                {
                    evidence_id
                    for call in citation_audit["tool_calls"]
                    for evidence_id in call.get("evidence_ids") or []
                }
            ),
            "final_citation_ids": [
                citation.evidence_id for citation in citation_response.citations
            ],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output_path = Path(args.output).resolve()
    payload = build_payload()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
