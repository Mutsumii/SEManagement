"""TASK-004 method-card host and bounded tool-decision probes."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_TESTS_ROOT = Path(__file__).resolve().parent
for _path in (_BACKEND_ROOT, _TESTS_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.agent import AgentConfig, AgentService, build_default_registry
from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)
from app.services.research_methods import (
    EXPECTED_METHOD_IDS,
    ResearchMethodError,
    ResearchMethodLibrary,
)
from agent.conftest import ScriptedModelClient, assert_agent_response_contract


def _resources_root() -> Path:
    return (
        Path(__file__).resolve().parents[1]
        / "app"
        / "resources"
        / "research_methods"
    )


def _single_entity_plan() -> dict[str, Any]:
    return {
        "task_type": "single_entity",
        "target_queries": ["Demo A"],
        "target_entity_types": ["product"],
        "dimensions": ["memory_capacity_gb"],
        "plan": [{"step_id": "plan-1", "description": "读取实体并核实证据"}],
    }


def _synthesis() -> dict[str, Any]:
    return {
        "summary": "已基于已核实证据整理结果。",
        "sections": [
            {
                "title": "来源事实",
                "content": "示例产品 A 的显存为 80 GB。",
                "citation_ids": ["evidence-demo-001"],
            }
        ],
        "additional_missing_information": [],
        "additional_warnings": [],
    }


def test_bundled_method_resources_are_five_verified_read_only_cards() -> None:
    library = ResearchMethodLibrary()
    candidates = library.shortlist("命中率的分母和重复请求复用差异", limit=3)
    assert 1 <= len(candidates) <= 3
    assert set(candidate["id"] for candidate in candidates) <= EXPECTED_METHOD_IDS
    assert all(
        set(candidate) == {"id", "kind", "description", "version"}
        for candidate in candidates
    )

    for method_id in sorted(EXPECTED_METHOD_IDS):
        record = library.read(method_id)
        assert record["id"] == method_id
        assert record["kind"] in {"method", "example"}
        assert len(record["sha256"]) == 64
        assert record["text"].startswith("# ")
        assert "cards" not in json.dumps(record, ensure_ascii=False)


def test_method_host_rejects_invalid_id_and_changed_digest(tmp_path: Path) -> None:
    copied = tmp_path / "methods"
    shutil.copytree(_resources_root(), copied)
    library = ResearchMethodLibrary(copied)

    with pytest.raises(ResearchMethodError) as invalid:
        library.read("../reuse")
    assert invalid.value.code == "METHOD_INVALID_ID"

    with pytest.raises(ResearchMethodError) as missing:
        library.read("unknown")
    assert missing.value.code == "METHOD_NOT_FOUND"

    card = copied / "cards" / "reuse.md"
    card.write_text(card.read_text(encoding="utf-8") + "\nchanged", encoding="utf-8")
    with pytest.raises(ResearchMethodError) as changed:
        library.read("reuse")
    assert changed.value.code == "METHOD_INTEGRITY_ERROR"


def test_method_card_is_read_on_demand_and_never_becomes_evidence() -> None:
    query = "请分析重复请求命中率为什么会被不同分母误导。"
    library = ResearchMethodLibrary()
    expected = library.read("denominator")
    model = ScriptedModelClient(
        [
            _single_entity_plan(),
            {"action": "read_method", "id": "denominator"},
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "验证示例产品 A 的事实",
            },
            {"action": "finish", "reason": "事实与证据已可核实"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_auto_route_enabled=False),
    )

    response = service.run({"query": query})
    assert_agent_response_contract(response.model_dump(mode="json"))
    assert response.status == "completed"
    assert [step.tool_name for step in response.steps] == [
        "get_entity",
        "get_evidence",
    ]
    assert response.citations
    assert all(
        citation.evidence_id.startswith("evidence-demo-")
        for citation in response.citations
    )

    first_tool_prompt = json.loads(model.calls[1]["user_prompt"])
    assert 1 <= len(first_tool_prompt["method_candidates"]) <= 3
    assert "denominator" in {
        item["id"] for item in first_tool_prompt["method_candidates"]
    }
    assert first_tool_prompt["selected_methods"] == []
    assert "同一个百分数究竟在除什么" not in model.calls[1]["user_prompt"]

    second_tool_prompt = json.loads(model.calls[2]["user_prompt"])
    assert [item["id"] for item in second_tool_prompt["selected_methods"]] == [
        "denominator"
    ]
    assert second_tool_prompt["selected_methods"][0]["text"] == expected["text"]
    assert "从重复内容到可复用的工作" not in model.calls[2]["user_prompt"]

    synthesis_prompt = json.loads(model.calls[-1]["user_prompt"])
    assert [item["id"] for item in synthesis_prompt["selected_methods"]] == [
        "denominator"
    ]
    assert service.last_task_record is not None
    audit = service.last_task_record["tool_calls"]
    assert len(audit) == 3
    assert sum(call["tool_name"] == "internal:read_method" for call in audit) == 1
    assert audit[0]["tool_name"] == "internal:read_method"
    assert "同一个百分数究竟在除什么" not in json.dumps(
        response.model_dump(mode="json"), ensure_ascii=False
    )


def test_method_candidates_can_be_skipped_without_forcing_analysis() -> None:
    query = "请分析命中率分母对示例产品 A 解释的影响。"
    model = ScriptedModelClient(
        [
            _single_entity_plan(),
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "直接核实示例产品 A",
            },
            {"action": "finish", "reason": "无需方法卡即可回答"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_auto_route_enabled=False),
    )

    response = service.run({"query": query})
    assert response.status == "completed"
    assert json.loads(model.calls[1]["user_prompt"])["method_candidates"]
    for call in model.calls[1:-1]:
        assert json.loads(call["user_prompt"])["selected_methods"] == []
    assert service.last_task_record is not None
    assert not any(
        call["tool_name"] == "internal:read_method"
        for call in service.last_task_record["tool_calls"]
    )


def test_method_read_failures_repeat_and_exhaust_only_the_shared_eight_call_budget() -> None:
    model = ScriptedModelClient(
        [
            _single_entity_plan(),
            *[
                {"action": "read_method", "id": "unknown"}
                for _ in range(8)
            ],
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(
            max_tool_calls=8,
            method_auto_route_enabled=False,
        ),
    )

    response = service.run({"query": "请分析命中率的分母与统计权重。"})
    assert_agent_response_contract(response.model_dump(mode="json"))
    assert response.status == "partial"
    assert response.steps == []
    assert service.last_task_record is not None
    calls = service.last_task_record["tool_calls"]
    assert len(calls) == 8
    assert all(
        call["tool_name"] == "internal:read_method" and call["ok"] is False
        for call in calls
    )
    assert any("共享预算" in warning for warning in response.warnings)


def test_missing_action_is_not_finish_and_uses_no_blind_search_fallback() -> None:
    model = ScriptedModelClient(
        [
            _single_entity_plan(),
            {
                "tool_name": "search_knowledge",
                "arguments": {"query": "Demo"},
                "input_summary": "非法缺失 action",
            },
            {
                "arguments": {"query": "Demo"},
                "input_summary": "连续非法缺失 action",
            },
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(),
    )

    response = service.run({"query": "请直接分析问题。"})
    assert_agent_response_contract(response.model_dump(mode="json"))
    assert response.status == "partial"
    assert response.steps == []
    assert not any(
        "缺少合法的 action" in warning for warning in response.warnings
    )
    assert service.last_task_record is not None
    assert service.last_task_record["protocol_events"][0]["issue_code"] == (
        "MISSING_ACTION"
    )
    assert model.calls[1]["system_prompt"] == TOOL_STEP_SYSTEM_PROMPT
    assert model.calls[-1]["system_prompt"] == SYNTHESIS_SYSTEM_PROMPT
    assert model.calls[0]["system_prompt"] == PLANNER_SYSTEM_PROMPT


def test_generic_finish_without_evidence_still_performs_required_scope_search() -> None:
    model = ScriptedModelClient(
        [
            {
                "task_type": "general_research",
                "target_queries": ["unmapped research topic"],
                "target_entity_types": ["product"],
                "dimensions": [],
                "plan": [{"step_id": "plan-1", "description": "确认知识边界"}],
            },
            {"action": "finish", "reason": "先结束"},
            {"action": "finish", "reason": "已确认知识边界"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(),
    )

    response = service.run({"query": "研究完全未知的通用主题。"})
    assert response.steps
    assert response.steps[0].tool_name == "search_knowledge"
    assert service.last_task_record is not None
    assert 1 <= len(service.last_task_record["tool_calls"]) <= 8
