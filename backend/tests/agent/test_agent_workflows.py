"""End-to-end single-Agent orchestration tests covering all P0 & edge-case scenarios.

Every AgentResponse produced in these tests is validated directly against the
frozen JSON Schema (`contracts/agent-response.schema.json`) and cross-field
citation/comparison invariants.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.agent.config import AgentConfig
from app.agent.executor import (
    ExecutionState,
    _explicit_model_tokens,
    _named_discovered_entity_ids,
    _negated_only_model_tokens,
)
from app.agent.model_client import LLMUnavailableError
from app.agent.registry import ToolRegistry, build_default_registry
from app.agent.result_builder import _sanitize_comparison_table
from app.agent.schemas import ErrorDetail, ToolResult
from app.agent.service import AgentService

from .conftest import ScriptedModelClient, assert_agent_response_contract


def test_named_model_tokens_bind_discovered_entities_in_query_order() -> None:
    state = ExecutionState(
        discovered_entities={
            "product-azure-nd-h100-v5": {
                "entity_id": "product-azure-nd-h100-v5",
                "name": "Azure ND H100 v5",
                "aliases": [],
            },
            "product-nvidia-h200-sxm": {
                "entity_id": "product-nvidia-h200-sxm",
                "name": "NVIDIA H200 SXM",
                "aliases": ["H200"],
            },
            "product-nvidia-dgx-b200": {
                "entity_id": "product-nvidia-dgx-b200",
                "name": "NVIDIA DGX B200",
                "aliases": [],
            },
            "product-nvidia-h100-sxm": {
                "entity_id": "product-nvidia-h100-sxm",
                "name": "NVIDIA H100 SXM",
                "aliases": ["H100"],
            },
        }
    )
    assert _named_discovered_entity_ids(
        "比较 H100、H200 和 B200 的显存",
        state,
    ) == [
        "product-nvidia-h100-sxm",
        "product-nvidia-h200-sxm",
    ]


def test_negated_model_reference_is_not_a_comparison_target() -> None:
    query = (
        "请只说明 NVIDIA H200 的显存容量和显存带宽。"
        "不要用 H100 的参数代替 H200。"
    )
    assert _explicit_model_tokens(query) == ["H200"]
    assert _negated_only_model_tokens(query) == {"h100"}


def test_available_comparison_cell_without_verified_evidence_is_downgraded() -> None:
    from app.agent.schemas import (
        ComparisonCell,
        ComparisonColumn,
        ComparisonRow,
        ComparisonTable,
    )

    warnings: list[str] = []
    table = ComparisonTable(
        columns=[ComparisonColumn(entity_id="p1", name="Product 1")],
        rows=[
            ComparisonRow(
                dimension="memory_capacity_gb",
                display_name="显存容量",
                unit="GB",
                values=[
                    ComparisonCell(
                        entity_id="p1",
                        value=80,
                        display_value="80 GB",
                        status="available",
                        evidence_ids=["evidence-unverified"],
                    )
                ],
            )
        ],
    )
    sanitized = _sanitize_comparison_table(table, set(), warnings)
    cell = sanitized.rows[0].values[0]
    assert cell.status == "not_comparable"
    assert cell.evidence_ids == []
    assert any("没有已核实证据" in warning for warning in warnings)


def test_single_entity_research_with_auto_evidence_verification() -> None:
    registry = build_default_registry(use_mock=True)
    llm = ScriptedModelClient(
        [
            # 1. Planner
            {
                "task_type": "single_entity",
                "target_queries": ["Demo A"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb", "memory_bandwidth_tb_s", "interconnect"],
                "effective_constraints": {
                    "focus": ["memory_capacity_gb", "interconnect"],
                    "deployment_context": None,
                    "must_include_evidence": True,
                },
                "plan": [
                    {"step_id": "plan-1", "description": "检索示例产品 A 的已发布词条"},
                    {"step_id": "plan-2", "description": "读取结构化属性并核实来源证据"},
                ],
            },
            # 2. Tool call 1: search_knowledge
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "Demo A", "entity_types": ["product"], "limit": 5},
                "input_summary": "检索示例产品 A",
            },
            # 3. Tool call 2: get_entity
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "获取示例产品 A 结构化属性详情",
            },
            # 4. Finish (executor should automatically fetch missing evidence via get_evidence!)
            {"action": "finish", "reason": "已获取实体详情，交由后置步骤核实证据"},
            # 5. Synthesis
            {
                "summary": "示例产品 A 在已发布知识中配备 80 GB 显存、3.35 TB/s 显存带宽及 NVLink-class 互联。",
                "sections": [
                    {
                        "title": "来源事实",
                        "content": "根据合成产品规格文档，Demo GPU A 显存容量为 80 GB，带宽 3.35 TB/s。",
                        "citation_ids": ["evidence-demo-001", "evidence-demo-003"],
                    },
                    {
                        "title": "软件生态与互联",
                        "content": "支持 CUDA/PyTorch/Transformers 与 NVLink-class 互联。",
                        "citation_ids": ["evidence-demo-002", "evidence-demo-005"],
                    },
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )

    service = AgentService(registry=registry, model_client=llm, config=AgentConfig())
    resp = service.run({"query": "请研究示例产品 A 的显存、带宽和互联规格。"})
    dumped = resp.model_dump(mode="json")

    assert_agent_response_contract(dumped)
    assert resp.status == "completed"
    assert resp.error is None
    assert [s.tool_name for s in resp.steps] == [
        "search_knowledge",
        "get_entity",
        "get_evidence",
    ]
    assert len(resp.citations) >= 4
    assert all(c.source_id.startswith("source-") for c in resp.citations)


def test_multi_entity_comparison_missing_values_and_unit_mismatch() -> None:
    registry = build_default_registry(use_mock=True)
    llm = ScriptedModelClient(
        [
            # Planner
            {
                "task_type": "multi_entity_comparison",
                "target_queries": ["Demo A", "Demo B"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb", "interconnect", "power_consumption_w"],
                "effective_constraints": {
                    "focus": ["memory_capacity_gb", "interconnect", "power_consumption_w"],
                    "deployment_context": "large_model_inference",
                    "must_include_evidence": True,
                },
                "plan": [
                    {"step_id": "plan-1", "description": "检索示例产品 A 与 B"},
                    {"step_id": "plan-2", "description": "按显存容量、互联技术与功耗统一维度比较"},
                    {"step_id": "plan-3", "description": "核实来源证据并标注缺失项与口径差异"},
                ],
            },
            # Search
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "Demo", "entity_types": ["product"], "limit": 10},
                "input_summary": "检索所有已发布的示例 GPU 产品",
            },
            # Compare
            {
                "action": "call_tool",
                "tool_name": "compare_entities",
                "arguments": {
                    "entity_ids": ["product-demo-a", "product-demo-b"],
                    "dimensions": [
                        "memory_capacity_gb",
                        "interconnect",
                        "power_consumption_w",
                    ],
                },
                "input_summary": "按显存容量、互联技术与功耗比较示例产品 A 和 B",
            },
            # Get evidence
            {
                "action": "call_tool",
                "tool_name": "get_evidence",
                "arguments": {
                    "evidence_ids": [
                        "evidence-demo-001",
                        "evidence-demo-002",
                        "evidence-demo-004",
                        "evidence-demo-006",
                        "evidence-demo-007",
                    ]
                },
                "input_summary": "核实比较涉及的来源证据",
            },
            {"action": "finish", "reason": "比较与证据已齐全"},
            # Synthesis
            {
                "summary": "已完成示例产品 A 与 B 的多维比较；产品 B 缺少显存容量数据，功耗因 W 与 kW/口径不同不可直接数值比较。",
                "sections": [
                    {
                        "title": "关键维度对比（来源事实）",
                        "content": "产品 A 显存容量 80 GB，产品 B 显存容量缺失；互联分别为 NVLink-class 与 PCIe Gen5。",
                        "citation_ids": [
                            "evidence-demo-001",
                            "evidence-demo-002",
                            "evidence-demo-006",
                        ],
                    },
                    {
                        "title": "功耗口径差异与信息缺口",
                        "content": "产品 A 为 700 W 峰值 TDP，产品 B 为 0.45 kW 典型板卡功耗，单位与口径不一致，不可直接比较。",
                        "citation_ids": ["evidence-demo-004", "evidence-demo-007"],
                    },
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )

    service = AgentService(registry=registry, model_client=llm, config=AgentConfig())
    resp = service.run(
        {
            "query": "比较示例产品 A 和示例产品 B 的显存容量、互联方式与功耗。",
            "constraints": {
                "focus": ["memory_capacity_gb", "interconnect", "power_consumption_w"],
                "deployment_context": "large_model_inference",
                "must_include_evidence": True,
            },
        }
    )
    dumped = resp.model_dump(mode="json")

    assert_agent_response_contract(dumped)
    assert resp.status == "completed"
    assert len(resp.comparison.columns) == 2
    assert len(resp.comparison.rows) == 3

    # Verify missing cell for product-demo-b memory_capacity_gb is None (NEVER 0)
    mem_row = next(r for r in resp.comparison.rows if r.dimension == "memory_capacity_gb")
    cell_b = next(v for v in mem_row.values if v.entity_id == "product-demo-b")
    assert cell_b.status == "missing"
    assert cell_b.value is None
    assert cell_b.evidence_ids == []

    # Verify unit mismatch warning for power_consumption_w
    power_row = next(r for r in resp.comparison.rows if r.dimension == "power_consumption_w")
    assert all(v.status == "not_comparable" for v in power_row.values)
    assert any("不一致单位" in w for w in resp.warnings)
    assert any(
        m.entity_id == "product-demo-b" and m.field == "memory_capacity_gb"
        for m in resp.missing_information
    )


def test_requirement_analysis_and_multiturn_constraint_preservation() -> None:
    registry = build_default_registry(use_mock=True)
    llm = ScriptedModelClient(
        [
            # Planner updates focus while history had inference + memory
            {
                "task_type": "requirement_analysis",
                "target_queries": ["大模型推理", "Demo"],
                "target_entity_types": ["industry", "product", "technology"],
                "dimensions": ["memory_capacity_gb", "compute_precision", "software_ecosystem"],
                "effective_constraints": {
                    "focus": ["compute_precision"],
                    "deployment_context": None,
                    "must_include_evidence": True,
                    "updated_notes": ["新增关注计算精度支持，保留前序推理部署与显存约束。"],
                },
                "plan": [
                    {"step_id": "plan-1", "description": "结合推理部署约束检索相关产业、产品与技术方案"},
                    {"step_id": "plan-2", "description": "核实候选产品与推理引擎属性及证据"},
                ],
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "推理", "limit": 10},
                "input_summary": "检索大模型推理相关产业与技术词条",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "tech-demo-tensorrt"},
                "input_summary": "查看示例推理优化框架的计算精度支持",
            },
            {"action": "finish", "reason": "已获取推理技术与产业信息"},
            {
                "summary": "针对大模型推理部署需求，已梳理显存与计算精度（FP16/BF16/FP8）指标；分析仅供技术参考，不替代采购决策。",
                "sections": [
                    {
                        "title": "关键指标与候选技术分析",
                        "content": "大模型推理通常受显存容量与带宽制约；示例推理引擎支持 FP16/BF16/FP8。本分析不替代采购或部署决策。",
                        "citation_ids": ["evidence-demo-010", "evidence-demo-011"],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )

    service = AgentService(registry=registry, model_client=llm, config=AgentConfig())
    resp = service.run(
        {
            "query": "在此基础上，补充分析计算精度支持对候选技术方案的影响。",
            "conversation_history": [
                {"role": "user", "content": "我要做大模型推理部署，重点看显存容量。"},
                {"role": "assistant", "content": "已记录大模型推理部署与显存容量约束。"},
            ],
            "constraints": {
                "focus": ["compute_precision"],
                "must_include_evidence": True,
            },
        }
    )
    dumped = resp.model_dump(mode="json")

    assert_agent_response_contract(dumped)
    assert resp.status == "completed"
    # Focus changed explicitly; only the unchanged deployment constraint is preserved.
    tool_step_prompt = json.loads(llm.calls[1]["user_prompt"])
    eff = tool_step_prompt["plan_context"]["effective_constraints"]
    assert eff["deployment_context"] == "large_model_inference"
    assert eff["focus"] == ["compute_precision"]
    assert any("沿用前序对话" in w or "保留前序对话" in w for w in resp.warnings)


def test_source_conflict_is_preserved_without_silent_merging() -> None:
    registry = build_default_registry(use_mock=True)
    llm = ScriptedModelClient(
        [
            {
                "task_type": "single_entity",
                "target_queries": ["Demo C"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "查询示例产品 C 的显存规格与来源版本"}],
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-c"},
                "input_summary": "读取示例产品 C 详情",
            },
            {"action": "finish", "reason": "已完成实体读取"},
            {
                "summary": "示例产品 C 的显存容量在两个版本来源间存在冲突（141 GB vs 192 GB），已保留差异未强行合并。",
                "sections": [
                    {
                        "title": "来源冲突说明",
                        "content": "fixture-v1 记载为 141 GB，fixture-v2 记载为 192 GB（另一 SKU 口径）。",
                        "citation_ids": ["evidence-demo-008", "evidence-demo-009"],
                    }
                ],
            },
        ]
    )

    service = AgentService(registry=registry, model_client=llm, config=AgentConfig())
    resp = service.run({"query": "核查示例产品 C 的显存容量。"})
    assert_agent_response_contract(resp.model_dump(mode="json"))
    assert resp.status == "completed"
    assert any("多来源冲突值" in w for w in resp.warnings)
    assert any("多个来源版本" in w for w in resp.warnings)


def test_unresolvable_evidence_and_invented_citations_are_degraded_safely() -> None:
    """Section 7.3 rule 6: unresolvable evidence IDs must be stripped & downgraded with warnings."""
    registry = build_default_registry(use_mock=True)
    llm = ScriptedModelClient(
        [
            {
                "task_type": "single_entity",
                "target_queries": ["Demo A"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "核实证据"}],
            },
            {
                "action": "call_tool",
                "tool_name": "get_evidence",
                "arguments": {"evidence_ids": ["evidence-demo-001", "evidence-nonexistent-999"]},
                "input_summary": "查询两条证据（含一条不存在 ID）",
            },
            # Also try a forbidden tool name to verify whitelist interception
            {
                "action": "call_tool",
                "tool_name": "publish_entity",
                "arguments": {"entity_id": "product-demo-draft"},
                "input_summary": "尝试越权发布",
            },
            {"action": "finish", "reason": "结束"},
            # Synthesis attempts to cite a hallucinated ID alongside the valid one
            {
                "summary": "仅保留可核实证据。",
                "sections": [
                    {
                        "title": "核实结果",
                        "content": "有效证据已保留，不存在的证据已降级。",
                        "citation_ids": ["evidence-demo-001", "evidence-hallucinated-777"],
                    }
                ],
            },
        ]
    )

    service = AgentService(registry=registry, model_client=llm, config=AgentConfig())
    resp = service.run({"query": "核查证据有效性。"})
    dumped = resp.model_dump(mode="json")

    assert_agent_response_contract(dumped)
    assert resp.status == "partial"
    assert resp.sections[0].citation_ids == ["evidence-demo-001"]
    assert any("evidence-hallucinated-777" in w for w in resp.warnings)
    assert any("拦截未在白名单中" in w for w in resp.warnings)
    assert any(m.field == "evidence-nonexistent-999" for m in resp.missing_information)


def test_partial_failure_vs_all_tools_failed() -> None:
    # Case 1: One tool fails, another succeeds -> partial
    registry = build_default_registry(use_mock=True)
    llm_partial = ScriptedModelClient(
        [
            {"task_type": "single_entity", "target_queries": ["Demo A"], "plan": [{"step_id": "plan-1", "description": "查询"}]},
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-does-not-exist"},
                "input_summary": "查询不存在的实体",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "查询示例产品 A",
            },
            {"action": "finish", "reason": "部分查询成功"},
            {
                "summary": "部分实体查询失败，已返回示例产品 A 的已核实结果。",
                "sections": [{"title": "结果", "content": "已核实产品 A。", "citation_ids": ["evidence-demo-001"]}],
            },
        ]
    )
    resp_partial = AgentService(registry=registry, model_client=llm_partial, config=AgentConfig()).run(
        {"query": "查询两个产品。"}
    )
    assert_agent_response_contract(resp_partial.model_dump(mode="json"))
    assert resp_partial.status == "partial"
    assert resp_partial.error is None
    assert resp_partial.steps[0].status == "failed"
    assert resp_partial.steps[0].error is not None

    # Case 2: All tools fail -> failed with non-null error
    failing_reg = ToolRegistry()

    def always_fail(args):
        return ToolResult(
            ok=False,
            tool_name="search_knowledge",
            data=None,
            evidence_ids=[],
            missing_fields=[],
            warnings=[],
            error=ErrorDetail(
                code="DATABASE_ERROR", message="SQLite unavailable", retryable=True
            ),
        )

    failing_reg.register("search_knowledge", "failing search", None, always_fail)
    llm_all_fail = ScriptedModelClient(
        [
            {"task_type": "general_research", "target_queries": ["H100"], "plan": [{"step_id": "plan-1", "description": "检索"}]},
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "H100"},
                "input_summary": "检索 H100",
            },
            {"action": "finish", "reason": "工具失败"},
        ]
    )
    resp_fail = AgentService(registry=failing_reg, model_client=llm_all_fail, config=AgentConfig()).run(
        {"query": "研究 H100。"}
    )
    assert_agent_response_contract(resp_fail.model_dump(mode="json"))
    assert resp_fail.status == "failed"
    assert resp_fail.error is not None
    assert resp_fail.error.code == "DATABASE_ERROR"


def test_repeated_searches_stop_at_three_and_preserve_tool_budget() -> None:
    registry = build_default_registry(use_mock=True)
    # Script 12 search calls; executor MUST stop at 8
    scripted: list[dict] = [
        {"task_type": "general_research", "target_queries": ["Demo"], "plan": [{"step_id": "plan-1", "description": "连续检索"}]}
    ]
    for i in range(12):
        scripted.append(
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "Demo A"},
                "input_summary": f"第 {i + 1} 次检索",
            }
        )
    # Synthesis after budget stop
    scripted.append(
        {
            "summary": "达到调用次数上限后基于已有检索结果生成部分结论。",
            "sections": [{"title": "部分结果", "content": "已停止继续调用。", "citation_ids": []}],
        }
    )

    llm = ScriptedModelClient(scripted)
    # Wait: script pops in order; once executor stops after 8 calls, the next pop would be the 9th search unless we place synthesis right after 8 calls!
    # So construct exact 8 tool calls + synthesis to verify loop breaks right after the 8th call.
    exact_script = scripted[:9] + [scripted[-1]]
    llm = ScriptedModelClient(exact_script)

    resp = AgentService(registry=registry, model_client=llm, config=AgentConfig()).run(
        {"query": "深度检索 Demo 产品。"}
    )
    assert_agent_response_contract(resp.model_dump(mode="json"))
    assert sum(step.tool_name == "search_knowledge" for step in resp.steps) <= 3
    assert len(resp.steps) <= 8
    assert any("补充检索的上限" in w for w in resp.warnings)


def test_llm_unconfigured_and_runtime_failure_never_fabricate_success(
    tmp_path: Path,
) -> None:
    registry = build_default_registry(use_mock=True)
    log_file = tmp_path / "agent_runs.jsonl"
    cfg = AgentConfig(execution_log_path=str(log_file))

    # Case 1: LLM unconfigured
    unconfigured_llm = ScriptedModelClient([], configured=False)
    service = AgentService(registry=registry, model_client=unconfigured_llm, config=cfg)
    assert service.is_llm_configured() is False

    resp1 = service.run({"query": "比较 H100 和 H200。"})
    assert_agent_response_contract(resp1.model_dump(mode="json"))
    assert resp1.status == "failed"
    assert resp1.error is not None
    assert resp1.error.code == "LLM_UNAVAILABLE"
    assert resp1.sections == []
    assert service.last_task_record is not None
    assert log_file.exists()

    # Case 2: LLM fails mid-execution
    failing_llm = ScriptedModelClient(
        [LLMUnavailableError("Upstream 503 timeout", retryable=True)], configured=True
    )
    service2 = AgentService(registry=registry, model_client=failing_llm, config=cfg)
    resp2 = service2.run({"query": "比较 H100 和 H200。"})
    assert_agent_response_contract(resp2.model_dump(mode="json"))
    assert resp2.status == "failed"
    assert resp2.error is not None
    assert resp2.error.code == "LLM_UNAVAILABLE"
    assert resp2.error.retryable is True
