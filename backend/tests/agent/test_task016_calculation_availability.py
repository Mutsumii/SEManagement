"""Regression: an unbound/stale calculation request must be refused, not skipped."""
from __future__ import annotations

from app.agent import AgentConfig, AgentService, build_default_registry
from app.agent.prompts import SYNTHESIS_SYSTEM_PROMPT, TOOL_STEP_SYSTEM_PROMPT

from .conftest import ScriptedModelClient


def test_calculate_remains_available_for_controlled_refusal_without_bindings() -> None:
    model = ScriptedModelClient(
        [
            {
                "task_type": "single_entity",
                "target_queries": ["Demo A"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [
                    {
                        "step_id": "plan-1",
                        "description": "加载独立有效对象后尝试失效计算",
                    }
                ],
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "只加载仍有效的设备 A",
            },
            {
                "action": "calculate",
                "operation": "difference",
                "operands": {
                    "left": "obs:withdrawn:stale",
                    "right": "obs:product-demo-a:missing",
                },
            },
            {"action": "finish", "reason": "失效依赖由计算引擎拒算"},
            {
                "summary": "WRONG: stale derived value",
                "sections": [
                    {
                        "title": "WRONG",
                        "content": "STALE_VALUE_MUST_NOT_SURVIVE",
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

    response = service.run({"query": "撤回后追问失效差值。"})

    assert response.status == "partial"
    assert "受控计算未完成" in response.summary
    assert "独立已核实观察" in "\n".join(
        section.title for section in response.sections
    )
    assert "STALE_VALUE_MUST_NOT_SURVIVE" not in response.model_dump_json()
    tool_prompt = next(
        call["user_prompt"]
        for call in model.calls
        if call["system_prompt"] == TOOL_STEP_SYSTEM_PROMPT
    )
    assert '"action": "calculate"' in tool_prompt
    assert model.calls[-1]["system_prompt"] == SYNTHESIS_SYSTEM_PROMPT
