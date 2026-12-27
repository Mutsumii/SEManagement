"""Offline before/after proof that published direct entity evidence is reachable."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for _path in (ROOT, BACKEND):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.agent import AgentConfig, AgentService, build_default_registry
from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)
from tests.support.task013_validate import _publish_seed


class _A03Model:
    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, **_kwargs):
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "single_entity",
                "target_queries": ["AI 算力产业"],
                "target_entity_types": ["industry"],
                "dimensions": [],
                "plan": [
                    {
                        "step_id": "plan-1",
                        "description": "读取产业实体及其直接证据",
                    }
                ],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            return {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "industry-ai-compute"},
                "input_summary": "读取 AI 算力产业实体和直接证据",
            }
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            return {
                "summary": "AI 算力产业实体说明了其覆盖范围，依据为直接绑定证据。",
                "sections": [
                    {
                        "title": "来源事实",
                        "content": "实体描述来自已发布知识与直接绑定证据。",
                        "citation_ids": [
                            "evidence-industry-ai-compute-supply-chain"
                        ],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise AssertionError("Unexpected model role")


def _dict(result):
    return {
        "ok": result.ok,
        "data": result.data,
        "evidence_ids": list(result.evidence_ids),
        "missing_fields": list(result.missing_fields),
        "error": result.error.model_dump(mode="json") if result.error else None,
    }


def build_payload() -> dict:
    with tempfile.TemporaryDirectory(
        prefix=".task016-a03-",
        dir=ROOT,
    ) as temp:
        db_path = Path(temp) / "a03.db"
        os.environ["G02_DB_PATH"] = str(db_path)
        _publish_seed(db_path)
        registry = build_default_registry(use_mock=False)
        search = registry.call(
            "search_knowledge",
            {
                "query": "AI 算力产业",
                "entity_types": ["industry"],
                "limit": 10,
            },
        )
        entity = registry.call(
            "get_entity",
            {"entity_id": "industry-ai-compute"},
        )
        evidence = registry.call(
            "get_evidence",
            {
                "evidence_ids": [
                    "evidence-industry-ai-compute-supply-chain"
                ]
            },
        )
        service = AgentService(
            registry=build_default_registry(use_mock=False),
            model_client=_A03Model(),
            config=AgentConfig(method_resources_enabled=False),
        )
        response = service.run(
            {
                "query": (
                    "请根据已发布知识说明 AI 算力产业这一对象覆盖什么，"
                    "不要补充没有来源的市场规模。"
                )
            }
        )
        return {
            "boundary": {
                "formal_database_read": False,
                "network": False,
                "remote_model": False,
                "source": "isolated seed publication",
            },
            "before_from_task015": {
                "search_and_get_entity_reachable": True,
                "direct_evidence_ids": [],
                "evidence_tool_reachable": False,
                "reference": "evidence/TASK-015/s1-s2-tool-reachability.json",
            },
            "after": {
                "search": _dict(search),
                "get_entity": _dict(entity),
                "get_evidence": _dict(evidence),
                "final_response": {
                    "status": response.status,
                    "citations": [
                        item.model_dump(mode="json")
                        for item in response.citations
                    ],
                    "warnings": list(response.warnings),
                },
            },
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(build_payload(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
