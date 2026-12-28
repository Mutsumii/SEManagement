"""TASK-015 offline probes for model action recovery, method events and citations."""
from __future__ import annotations

import json

import app.agent.executor as executor_module
from app.agent import AgentConfig, AgentService, build_default_registry
from app.agent.decision_protocol import validate_tool_decision
from app.agent.executor import ExecutionState
from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)

from .conftest import ScriptedModelClient, assert_agent_response_contract


def _plan(
    *,
    task_type: str = "single_entity",
    targets: list[str] | None = None,
    dimensions: list[str] | None = None,
) -> dict:
    return {
        "task_type": task_type,
        "target_queries": targets or ["Demo A"],
        "target_entity_types": ["product"],
        "dimensions": dimensions or ["memory_capacity_gb"],
        "plan": [{"step_id": "plan-1", "description": "离线协议探针"}],
    }


def _synthesis(*citation_ids: str) -> dict:
    return {
        "summary": "已依据结构化证据整理结果。",
        "sections": [
            {
                "title": "核实结果",
                "content": "结果仅使用本轮最终绑定的依据。",
                "citation_ids": list(citation_ids or ("evidence-demo-001",)),
            }
        ],
        "additional_missing_information": [],
        "additional_warnings": [],
    }


def _get_entity(entity_id: str = "product-demo-a") -> dict:
    return {
        "action": "call_tool",
        "tool_name": "get_entity",
        "arguments": {"entity_id": entity_id},
        "input_summary": f"核实实体 {entity_id}",
    }


def test_reconstructed_get_entity_action_is_rejected_then_corrected() -> None:
    """The TASK-014 raw body was lost; this object is an explicitly reconstructed probe."""

    model = ScriptedModelClient(
        [
            _plan(),
            {"action": "get_entity", "entity_id": "product-demo-a"},
            _get_entity(),
            {"action": "finish", "reason": "实体与证据已核实"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    )

    response = service.run({"query": "查询示例产品 A 的已发布信息。"})

    assert_agent_response_contract(response.model_dump(mode="json"))
    assert response.status == "completed"
    assert not any(
        "TOOL_NAME_AS_ACTION" in warning for warning in response.warnings
    )
    assert any(step.tool_name == "get_entity" for step in response.steps)
    assert service.last_task_record is not None
    protocol_events = service.last_task_record["protocol_events"]
    assert len(protocol_events) == 1
    assert protocol_events[0]["issue_code"] == "TOOL_NAME_AS_ACTION"
    assert protocol_events[0]["dispatched"] is False
    assert protocol_events[0]["correction_allowed"] is True
    assert service.last_task_record["protocol_error_count"] == 1

    corrected_prompt = json.loads(model.calls[2]["user_prompt"])
    rejection = corrected_prompt["tool_observations"][-1]
    assert rejection["host_action"] == "decision_rejected"
    assert rejection["code"] == "TOOL_NAME_AS_ACTION"
    assert "call_tool" in rejection["message"]


def test_reconstructed_get_evidence_action_is_corrected_without_implicit_call() -> None:
    model = ScriptedModelClient(
        [
            _plan(),
            _get_entity(),
            {
                "action": "get_evidence",
                "evidence_ids": ["evidence-demo-001"],
            },
            {
                "action": "call_tool",
                "tool_name": "get_evidence",
                "arguments": {"evidence_ids": ["evidence-demo-001"]},
                "input_summary": "核实示例证据",
            },
            {"action": "finish", "reason": "证据已核实"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    )

    response = service.run({"query": "查询示例产品 A 的信息并核实证据。"})

    assert_agent_response_contract(response.model_dump(mode="json"))
    assert response.status == "completed"
    assert not any(
        "TOOL_NAME_AS_ACTION" in warning for warning in response.warnings
    )
    assert service.last_task_record is not None
    assert service.last_task_record["protocol_error_count"] == 1
    assert sum(
        step.tool_name == "get_evidence" for step in response.steps
    ) >= 1
    assert model.calls[2]["system_prompt"] == TOOL_STEP_SYSTEM_PROMPT


def test_consecutive_protocol_errors_stop_without_finish_or_dispatch() -> None:
    model = ScriptedModelClient(
        [
            _plan(),
            {"action": "get_entity", "entity_id": "product-demo-a"},
            {"action": "get_evidence", "evidence_ids": ["evidence-demo-001"]},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    )

    response = service.run({"query": "直接查询但不执行非法动作。"})

    assert_agent_response_contract(response.model_dump(mode="json"))
    assert response.status == "partial"
    assert response.steps == []
    assert any("停止工具调度" in warning for warning in response.warnings)
    assert service.last_task_record is not None
    events = service.last_task_record["protocol_events"]
    assert [item["correction_allowed"] for item in events] == [True, False]
    assert all(item["dispatched"] is False for item in events)


def test_unknown_tool_and_unknown_fields_are_rejected_without_dispatch() -> None:
    available = [{"action": "read_method"}]
    valid, valid_issue = validate_tool_decision(
        _get_entity(),
        allowed_tool_names=("get_entity",),
        available_internal_actions=available,
    )
    assert valid_issue is None
    assert valid is not None

    bad_tool, tool_issue = validate_tool_decision(
        {
            "action": "call_tool",
            "tool_name": "publish_entity",
            "arguments": {"entity_id": "product-demo-a"},
        },
        allowed_tool_names=("get_entity",),
        available_internal_actions=available,
    )
    assert bad_tool is None
    assert tool_issue is not None
    assert tool_issue.code == "TOOL_NOT_ALLOWED"

    bad_fields, fields_issue = validate_tool_decision(
        {**_get_entity(), "entity_id": "product-demo-a"},
        allowed_tool_names=("get_entity",),
        available_internal_actions=available,
    )
    assert bad_fields is None
    assert fields_issue is not None
    assert fields_issue.code == "UNKNOWN_FIELDS"


def test_unavailable_material_action_is_rejected_and_scoped_out() -> None:
    model = ScriptedModelClient(
        [
            _plan(task_type="general_research", targets=["公开缺口"]),
            {
                "action": "request_material",
                "need": "申请一个未授权采集作用域",
            },
            {"action": "finish", "reason": "无授权时不补证"},
            {"action": "finish", "reason": "已确认无可用结果"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    )

    response = service.run({"query": "缺少公开材料时如何处理？"})

    assert_agent_response_contract(response.model_dump(mode="json"))
    assert not any(
        "ACTION_NOT_AVAILABLE" in warning for warning in response.warnings
    )
    assert service.last_task_record is not None
    assert not any(
        call["tool_name"] == "internal:request_material"
        for call in service.last_task_record["tool_calls"]
    )
    assert service.last_task_record["protocol_events"][0][
        "issue_code"
    ] == "ACTION_NOT_AVAILABLE"


def test_method_skip_and_active_read_have_action_time_events() -> None:
    skip_model = ScriptedModelClient(
        [
            _plan(),
            _get_entity(),
            {"action": "finish", "reason": "无需方法卡"},
            _synthesis(),
        ]
    )
    skip_service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=skip_model,
        config=AgentConfig(
            method_resources_enabled=True,
            method_auto_route_enabled=False,
        ),
    )
    skip_service.run({"query": "请分析命中率的分母与样例产品 A。"})
    assert skip_service.last_task_record is not None
    skipped = [
        event
        for event in skip_service.last_task_record["method_events"]
        if event["stage"] == "skipped"
    ]
    assert skipped
    assert not any(
        event["stage"] == "attempted"
        for event in skip_service.last_task_record["method_events"]
    )

    read_model = ScriptedModelClient(
        [
            _plan(),
            {"action": "read_method", "id": "denominator"},
            _get_entity(),
            {"action": "finish", "reason": "方法已读取"},
            _synthesis(),
        ]
    )
    read_service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=read_model,
        config=AgentConfig(
            method_resources_enabled=True,
            method_auto_route_enabled=False,
        ),
    )
    read_service.run({"query": "请分析命中率的分母与样例产品 A。"})
    assert read_service.last_task_record is not None
    stages = [
        event["stage"]
        for event in read_service.last_task_record["method_events"]
    ]
    assert "visible" in stages
    assert "attempted" in stages
    assert "dispatched" in stages
    assert "read_succeeded" in stages
    assert "delivered" in stages
    delivered = next(
        event
        for event in read_service.last_task_record["method_events"]
        if event["stage"] == "delivered"
    )
    assert delivered["method_id"] == "denominator"
    assert delivered["sha256_prefix"]
    assert "text" not in delivered


def test_last_budget_method_failure_records_failed_without_fake_delivery() -> None:
    model = ScriptedModelClient(
        [
            _plan(),
            {"action": "read_method", "id": "unknown"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(
            max_tool_calls=1,
            method_resources_enabled=True,
            method_auto_route_enabled=False,
        ),
    )

    response = service.run({"query": "请读取一个不存在的分母方法卡。"})

    assert response.status == "partial"
    assert service.last_task_record is not None
    events = service.last_task_record["method_events"]
    assert [
        event["stage"]
        for event in events
        if event["stage"] not in {"catalog_candidate", "visible"}
    ] == [
        "attempted",
        "dispatched",
        "failed",
    ]
    assert not any(event["stage"] == "delivered" for event in events)


def test_successful_method_read_over_context_limit_is_not_delivered(
    monkeypatch,
) -> None:
    class _LongMethodLibrary:
        def shortlist(self, _query: str, *, limit: int = 3):
            return [
                {
                    "id": "long",
                    "kind": "method",
                    "description": "超长方法",
                    "version": "test-v1",
                }
            ]

        def read(self, method_id: str):
            assert method_id == "long"
            return {
                "id": "long",
                "kind": "method",
                "description": "超长方法",
                "version": "test-v1",
                "sha256": "a" * 64,
                "text": "x" * 5001,
            }

    monkeypatch.setattr(
        executor_module,
        "ResearchMethodLibrary",
        _LongMethodLibrary,
    )
    model = ScriptedModelClient(
        [
            _plan(),
            {"action": "read_method", "id": "long"},
            _get_entity(),
            {"action": "finish", "reason": "方法正文未能装入上下文"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=True),
    )

    service.run({"query": "请读取超长方法卡后继续核实样例产品 A。"})

    assert service.last_task_record is not None
    events = service.last_task_record["method_events"]
    not_delivered = next(
        event for event in events if event["stage"] == "not_delivered"
    )
    assert not_delivered["method_id"] == "long"
    assert not_delivered["reason"] == "method_context_limit"
    assert not any(event["stage"] == "delivered" for event in events)


def test_auxiliary_method_failure_keeps_complete_evidence_result_completed() -> None:
    model = ScriptedModelClient(
        [
            _plan(),
            _get_entity(),
            {"action": "read_method", "id": "unknown"},
            {"action": "finish", "reason": "主证据完整，辅助方法失败"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=True),
    )

    response = service.run({"query": "核实示例产品 A 的显存信息。"})

    assert response.status == "completed"
    assert response.citations
    assert any("方法卡读取失败" in warning for warning in response.warnings)


def test_response_citations_follow_final_bindings_not_search_noise() -> None:
    model = ScriptedModelClient(
        [
            _plan(task_type="general_research", targets=["GPU"]),
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "GPU", "limit": 10},
                "input_summary": "检索多个候选实体",
            },
            _get_entity(),
            {"action": "finish", "reason": "仅采用产品 A 最终依据"},
            _synthesis("evidence-demo-001"),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    )

    response = service.run({"query": "只说明示例产品 A 的显存。"})

    assert_agent_response_contract(response.model_dump(mode="json"))
    assert [item.evidence_id for item in response.citations] == [
        "evidence-demo-001"
    ]
    assert any(
        "evidence-demo-009" in step.evidence_ids for step in response.steps
    )


def test_unbound_free_text_preserves_verified_citations_with_limitation() -> None:
    model = ScriptedModelClient(
        [
            _plan(),
            _get_entity(),
            {"action": "finish", "reason": "实体证据已核实"},
            {
                "summary": "自由文本没有给出逐节引用绑定。",
                "sections": [
                    {
                        "title": "未绑定章节",
                        "content": "无法仅凭自由文本证明逐句支持关系。",
                        "citation_ids": [],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    )

    response = service.run({"query": "核实示例产品 A。"})

    assert len(response.citations) > 1
    assert any(
        "未提供可核查的章节或比较单元格引用绑定" in warning
        for warning in response.warnings
    )
    assert_agent_response_contract(response.model_dump(mode="json"))


def test_cross_entity_comparison_keeps_both_final_evidence_bindings() -> None:
    model = ScriptedModelClient(
        [
            _plan(
                task_type="multi_entity_comparison",
                targets=["Demo A", "Demo C"],
                dimensions=["memory_capacity_gb"],
            ),
            {
                "action": "call_tool",
                "tool_name": "compare_entities",
                "arguments": {
                    "entity_ids": ["product-demo-a", "product-demo-c"],
                    "dimensions": ["memory_capacity_gb"],
                },
                "input_summary": "比较两个实体的显存",
            },
            {"action": "finish", "reason": "双端证据已核实"},
            _synthesis(
                "evidence-demo-001",
                "evidence-demo-008",
                "evidence-demo-009",
            ),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    )

    response = service.run({"query": "比较示例产品 A 和示例产品 C 的显存。"})

    citation_ids = {item.evidence_id for item in response.citations}
    assert {
        "evidence-demo-001",
        "evidence-demo-008",
        "evidence-demo-009",
    }.issubset(citation_ids)
    assert_agent_response_contract(response.model_dump(mode="json"))


def test_method_prompt_records_context_limit_without_claiming_delivery() -> None:
    state = ExecutionState(
        methods={
            "long": {
                "id": "long",
                "kind": "method",
                "description": "long",
                "version": "v1",
                "sha256": "b" * 64,
                "text": "x" * 5001,
            }
        },
        method_order=["long"],
    )
    state.add_method_event("read_succeeded", method_id="long")
    state.record_method_prompt(
        request_role="tool_step",
        method_candidates=[],
        selected_methods=[],
    )
    assert state.method_events[-1]["stage"] == "not_delivered"
    assert state.method_events[-1]["reason"] == "method_context_limit"
    assert "long" not in state.delivered_method_ids


def test_prompt_examples_use_shared_call_tool_envelope() -> None:
    assert '"action": "call_tool"' in TOOL_STEP_SYSTEM_PROMPT
    assert '"action": "finish"' in TOOL_STEP_SYSTEM_PROMPT
    assert "业务工具名只能放在" in TOOL_STEP_SYSTEM_PROMPT
    assert PLANNER_SYSTEM_PROMPT
    assert SYNTHESIS_SYSTEM_PROMPT
