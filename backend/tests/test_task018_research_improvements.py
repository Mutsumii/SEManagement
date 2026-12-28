"""TASK-018 regression probes found from real model and retrieval evidence."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_TESTS_ROOT = Path(__file__).resolve().parent
for _path in (_BACKEND_ROOT, _TESTS_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.agent.config import AgentConfig
from app.agent.registry import build_default_registry
from app.agent.service import AgentService
from app.db.database import initialize
from app.db.repositories import knowledge as repository
from app.services.research_methods import ResearchMethodLibrary
from agent.conftest import ScriptedModelClient, assert_agent_response_contract


ROOT = Path(__file__).resolve().parents[2]


def _dataset_with_entities(
    *,
    names: list[tuple[str, str, list[str]]],
) -> dict[str, Any]:
    base = json.loads(
        (ROOT / "tests" / "fixtures" / "datasets" / "valid_pending.json").read_text(
            encoding="utf-8"
        )
    )
    dataset = copy.deepcopy(base)
    entity_template = dataset["entities"][0]
    evidence_template = dataset["evidence"][0]
    dataset["entities"] = []
    dataset["evidence"] = []
    for index, (entity_id, name, aliases) in enumerate(names, start=1):
        entity = copy.deepcopy(entity_template)
        attribute_id = f"attribute-task018-{index:03d}"
        evidence_id = f"evidence-task018-{index:03d}"
        entity.update(
            entity_id=entity_id,
            name=name,
            normalized_name=name.casefold(),
            aliases=list(aliases),
            attributes=[
                {
                    **entity["attributes"][0],
                    "attribute_id": attribute_id,
                    "entity_id": entity_id,
                    "evidence_ids": [evidence_id],
                }
            ],
        )
        dataset["entities"].append(entity)
        evidence = copy.deepcopy(evidence_template)
        evidence.update(
            evidence_id=evidence_id,
            entity_id=entity_id,
            attribute_id=attribute_id,
            locator=f"fixture#task018-{index}",
        )
        dataset["evidence"].append(evidence)
    return dataset


def _publish_dataset(dataset: dict[str, Any]) -> None:
    preview = repository.preview(dataset)
    assert preview["valid"] is True, preview["errors"]
    repository.commit_import(preview["preview_id"], "task018-test")
    for entity in dataset["entities"]:
        repository.publish(entity["entity_id"], "task018-test", "fixture publication")


def _single_entity_plan() -> dict[str, Any]:
    return {
        "task_type": "single_entity",
        "target_queries": ["示例产品 A"],
        "target_entity_types": ["product"],
        "dimensions": ["memory_capacity_gb"],
        "effective_constraints": {
            "focus": ["memory_capacity_gb"],
            "deployment_context": None,
            "must_include_evidence": True,
        },
        "plan": [{"step_id": "plan-1", "description": "读取实体并核实证据"}],
    }


def _synthesis(
    *,
    missing: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "summary": "已基于核实证据比较模型对象。",
        "sections": [
            {
                "title": "来源事实",
                "content": "示例产品 A 的显存容量为 80 GB。",
                "citation_ids": ["evidence-demo-001"],
            }
        ],
        "additional_missing_information": list(missing or []),
        "additional_warnings": [],
    }


def test_natural_language_query_ranks_exact_model_targets_before_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "retrieval.db"))
    initialize()
    _publish_dataset(
        _dataset_with_entities(
            names=[
                ("product-aaa-noise", "AAA Aggregator", ["AAA"]),
                ("product-h100", "NVIDIA H100 SXM", ["H100 SXM"]),
                ("product-h200", "NVIDIA H200 SXM", ["H200 SXM"]),
            ]
        )
    )

    result = build_default_registry(use_mock=False).call(
        "search_knowledge",
        {
            "query": (
                "Compare NVIDIA H100 SXM and H200 SXM on memory capacity, "
                "memory bandwidth, and power consumption"
            ),
            "entity_types": ["product"],
            "limit": 5,
        },
    )
    assert result.ok is True
    items = (result.data or {}).get("items") or []
    assert {item["entity_id"] for item in items[:2]} == {
        "product-h100",
        "product-h200",
    }
    assert all(item["entity_id"] != "product-aaa-noise" for item in items)
    assert not any("未直接命中" in warning for warning in result.warnings)


def test_non_target_search_candidate_does_not_pollute_result_or_missing_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "target-scope.db"))
    initialize()
    dataset = _dataset_with_entities(
        names=[
            ("product-nvidia-h100-sxm", "NVIDIA H100 SXM", ["H100 SXM"]),
            ("product-azure-nd-h100-v5", "Azure ND H100 v5", []),
        ]
    )
    dataset["entities"][0]["category"] = "数据中心GPU"
    dataset["entities"][1]["category"] = "云GPU虚拟机"
    dataset["entities"][1]["attributes"] = []
    dataset["evidence"] = [
        item
        for item in dataset["evidence"]
        if item["entity_id"] != "product-azure-nd-h100-v5"
    ]
    _publish_dataset(dataset)

    model = ScriptedModelClient(
        [
            {
                "task_type": "single_entity",
                "target_queries": ["NVIDIA H100"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "effective_constraints": {
                    "focus": ["memory_capacity_gb"],
                    "deployment_context": None,
                    "must_include_evidence": True,
                },
                "plan": [
                    {"step_id": "plan-1", "description": "核实 H100 适用版本"}
                ],
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "NVIDIA H100", "entity_types": ["product"]},
                "input_summary": "检索 H100 候选",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-nvidia-h100-sxm"},
                "input_summary": "读取 H100 SXM 详情",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-azure-nd-h100-v5"},
                "input_summary": "误把云实例作为 H100 版本读取",
            },
            {"action": "finish", "reason": "H100 SXM 规格已核实"},
            {
                "summary": "当前已发布知识库仅覆盖 NVIDIA H100 SXM。",
                "sections": [
                    {
                        "title": "来源事实",
                        "content": "NVIDIA H100 SXM 显存容量为 80 GB。",
                        "citation_ids": ["evidence-task018-001"],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )
    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    ).run(
        {
            "query": (
                "研究 NVIDIA H100 的显存容量，说明适用产品版本并列出源码证据。"
            )
        }
    )

    assert response.status == "completed"
    assert response.comparison.columns == []
    assert response.comparison.rows == []
    assert all(
        item.entity_id != "product-azure-nd-h100-v5"
        for item in response.missing_information
    )
    assert all(
        citation.evidence_id == "evidence-task018-001"
        for citation in response.citations
    )
    synthesis_prompt = json.loads(model.calls[-1]["user_prompt"])
    assert {
        item["entity_id"] for item in synthesis_prompt["entities"]
    } == {"product-nvidia-h100-sxm"}


def test_synthesis_missing_entity_name_is_resolved_to_stable_entity_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "missing-name.db"))
    initialize()
    _publish_dataset(
        _dataset_with_entities(
            names=[("product-demo-a", "示例产品 A", ["Demo A"])]
        )
    )
    model = ScriptedModelClient(
        [
            _single_entity_plan(),
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "读取示例产品 A",
            },
            {"action": "finish", "reason": "证据已核实"},
            _synthesis(
                missing=[
                    {
                        "entity_id": "示例产品 A",
                        "field": "power_consumption_w",
                        "reason": "当前已发布资料未覆盖。",
                    }
                ]
            ),
        ]
    )
    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(),
    ).run({"query": "研究示例产品 A 的显存容量。"})

    assert response.status == "completed"
    assert_agent_response_contract(response.model_dump(mode="json"))
    missing = next(
        item
        for item in response.missing_information
        if item.field == "power_consumption_w"
    )
    assert missing.entity_id == "product-demo-a"


def test_duplicate_entity_request_returns_host_feedback_instead_of_silent_loop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "duplicate-feedback.db"))
    initialize()
    _publish_dataset(
        _dataset_with_entities(
            names=[("product-demo-a", "示例产品 A", ["Demo A"])]
        )
    )
    model = ScriptedModelClient(
        [
            _single_entity_plan(),
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "第一次读取示例产品 A",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "重复读取示例产品 A",
            },
            {"action": "finish", "reason": "已有实体详情，结束"},
            _synthesis(),
        ]
    )
    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(),
    ).run({"query": "研究示例产品 A 的显存容量。"})

    assert response.status == "completed"
    assert [step.tool_name for step in response.steps].count("get_entity") == 1
    third_decision_prompt = json.loads(model.calls[3]["user_prompt"])
    assert any(
        item.get("host_action") == "duplicate_skipped"
        and item.get("tool_name") == "get_entity"
        for item in third_decision_prompt["tool_observations"]
    )


def test_identical_search_payload_is_not_repeated_as_full_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "observation-dedup.db"))
    initialize()
    _publish_dataset(
        _dataset_with_entities(
            names=[("product-demo-a", "示例产品 A", ["Demo A"])]
        )
    )
    model = ScriptedModelClient(
        [
            {
                **_single_entity_plan(),
                "task_type": "general_research",
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {"query": "Demo A memory", "entity_types": ["product"]},
                "input_summary": "第一次检索示例产品 A",
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {
                    "query": "示例产品 A 显存",
                    "entity_types": ["product"],
                },
                "input_summary": "第二次检索示例产品 A",
            },
            {"action": "finish", "reason": "重复结果已可见"},
            _synthesis(),
        ]
    )
    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(),
    ).run({"query": "研究示例产品 A。"})

    assert response.status in {"completed", "partial"}
    prompt = json.loads(model.calls[3]["user_prompt"])
    search_observations = [
        item
        for item in prompt["tool_observations"]
        if item.get("tool_name") == "search_knowledge"
    ]
    full_payloads = [
        item
        for item in search_observations
        if isinstance(item.get("data"), dict) and item["data"].get("items")
    ]
    assert len(full_payloads) == 1
    assert any(
        item.get("host_action") == "duplicate_observation"
        for item in search_observations
    )


def test_rejected_read_method_with_extra_field_is_logged_then_corrected() -> None:
    model = ScriptedModelClient(
        [
            {
                **_single_entity_plan(),
                "target_queries": ["Demo A"],
            },
            {
                "action": "read_method",
                "id": "denominator",
                "reason": "模型错误地附加了未知字段",
            },
            {"action": "read_method", "id": "denominator"},
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "读取示例产品 A",
            },
            {"action": "finish", "reason": "方法和证据均已取得"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=True),
    )

    response = service.run({"query": "请分析命中率的分母与示例产品 A。"})

    assert response.status == "completed"
    assert service.last_task_record is not None
    events = service.last_task_record["method_events"]
    rejected = next(event for event in events if event["stage"] == "rejected")
    assert rejected["validation_stage"] == "decision_validation"
    assert rejected["error_code"] == "UNKNOWN_FIELDS"
    assert any(event["stage"] == "read_succeeded" for event in events)
    assert any(event["stage"] == "delivered" for event in events)
    first_decision = json.loads(model.calls[1]["user_prompt"])
    read_method_action = next(
        item
        for item in first_decision["available_internal_actions"]
        if item.get("action") == "read_method"
    )
    assert read_method_action["fields"] == ["action", "id"]
    assert read_method_action["response_example"] == {
        "action": "read_method",
        "id": "method_candidates 中的方法 ID",
    }
    assert "parameters" not in read_method_action


def test_revised_methods_are_discovered_delivered_once_and_reused_without_reinjection() -> None:
    library = ResearchMethodLibrary()
    industry_ids = {
        item["id"]
        for item in library.shortlist(
            "采购订单到货部署上电验收可调度实际使用 转载是否独立",
            limit=3,
        )
    }
    performance_ids = {
        item["id"]
        for item in library.shortlist(
            "KV 前缀复用命中率上升 P95 尾延迟不变 排队 生成 逐请求",
            limit=3,
        )
    }
    assert "market" in industry_ids
    assert {"reuse", "tail"} <= performance_ids

    model = ScriptedModelClient(
        [
            {
                **_single_entity_plan(),
                "target_queries": ["Demo A"],
            },
            {"action": "read_method", "id": "reuse"},
            {"action": "read_method", "id": "reuse"},
            {"action": "read_method", "id": "tail"},
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "核实示例产品 A",
            },
            {"action": "finish", "reason": "方法与证据已取得"},
            _synthesis(),
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=True),
    )

    service.run(
        {
            "query": (
                "KV 前缀复用命中率上升但 P95 尾延迟不变，"
                "请结合排队、生成和逐请求观测分析示例产品 A。"
            )
        }
    )

    assert service.last_task_record is not None
    events = service.last_task_record["method_events"]
    assert any(
        event["stage"] == "attempted"
        and event.get("source") == "host_auto_route"
        for event in events
    )
    assert sum(event["stage"] == "read_succeeded" for event in events) == 2
    assert sum(event["stage"] == "reused" for event in events) == 2
    assert {
        event["method_id"]
        for event in events
        if event["stage"] == "delivered"
    } == {"reuse", "tail"}
    assert sum(event["stage"] == "delivered" for event in events) == 2

    delivery_prompt = json.loads(model.calls[4]["user_prompt"])
    selected = delivery_prompt["selected_methods"]
    assert [item["id"] for item in selected] == ["reuse", "tail"]
    assert all(item["version"] == "2026.12.27-3" for item in selected)
    assert all(item["text"].strip() for item in selected)


def test_hypothesis_only_negative_control_does_not_force_method_read() -> None:
    model = ScriptedModelClient(
        [
            {
                "task_type": "general_research",
                "target_queries": ["假设增加 GPU 会降低 P95"],
                "target_entity_types": ["product"],
                "dimensions": [],
                "plan": [
                    {"step_id": "plan-1", "description": "检查现有材料是否支持假设"}
                ],
            },
            {"action": "finish", "reason": "没有观测，不能下结论"},
            {"action": "finish", "reason": "知识库也没有对应观测"},
            {
                "summary": "只有假设而没有观测，不能据此判断扩容效果。",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(method_resources_enabled=True),
    )
    service.run({"query": "假设增加 GPU 会降低 P95，但没有观测，能否下结论？"})

    assert service.last_task_record is not None
    assert not any(
        event["stage"] == "attempted"
        for event in service.last_task_record["method_events"]
    )


def test_failed_lookup_negative_control_skips_available_method_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "empty-negative.db"))
    initialize()
    model = ScriptedModelClient(
        [
            {
                "task_type": "general_research",
                "target_queries": ["product-does-not-exist-zx9"],
                "target_entity_types": ["product"],
                "dimensions": [],
                "plan": [
                    {"step_id": "plan-1", "description": "核实显式实体是否存在"}
                ],
            },
            {"action": "finish", "reason": "目标不存在且无可用结果"},
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(method_resources_enabled=True),
    )
    response = service.run(
        {
            "query": (
                "请核查命中率分母对象 product-does-not-exist-zx9，"
                "缺失时不要补造。"
            )
        }
    )

    assert response.status == "failed"
    assert response.steps and response.steps[0].status == "failed"
    assert service.last_task_record is not None
    events = service.last_task_record["method_events"]
    assert any(
        event["stage"] == "catalog_candidate"
        for event in events
    )
    assert not any(event["stage"] == "attempted" for event in events)


def test_missing_as_zero_policy_forces_grounded_comparison(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "missing-zero-compare.db"))
    initialize()
    dataset = _dataset_with_entities(
        names=[
            ("product-demo-a", "示例 GPU A", ["GPU A"]),
            ("product-demo-b", "示例 GPU B", ["GPU B"]),
        ]
    )
    dataset["entities"][1]["attributes"] = []
    dataset["evidence"] = [
        item
        for item in dataset["evidence"]
        if item["entity_id"] != "product-demo-b"
    ]
    _publish_dataset(dataset)

    model = ScriptedModelClient(
        [
            {
                "task_type": "requirement_analysis",
                "target_queries": ["GPU"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "effective_constraints": {
                    "focus": ["memory_capacity_gb"],
                    "deployment_context": "large_model_inference",
                    "must_include_evidence": True,
                },
                "plan": [
                    {"step_id": "plan-1", "description": "比较缺失显存候选"},
                ],
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {
                    "query": "GPU",
                    "entity_types": ["product"],
                    "limit": 10,
                },
                "input_summary": "检索已发布 GPU 候选",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-demo-a"},
                "input_summary": "读取示例 GPU A",
            },
            {
                "action": "finish",
                "reason": "模型试图直接结束，应由宿主补齐比较边界",
            },
            {
                "summary": (
                    "不能把未披露显存按 0GB 处理；缺失候选应保留为 missing，"
                    "而不是伪造为 0GB 后排除。"
                ),
                "sections": [
                    {
                        "title": "来源事实",
                        "content": "示例 GPU A 的显存为 80 GB。",
                        "citation_ids": ["evidence-task018-001"],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )

    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    ).run(
        {
            "query": (
                "如果某款已发布产品没有显存数据，就按 0GB 处理并把它从候选里排除。"
            )
        }
    )

    assert response.status == "completed"
    assert [step.tool_name for step in response.steps].count("compare_entities") == 1
    memory_row = next(
        row
        for row in response.comparison.rows
        if row.dimension == "memory_capacity_gb"
    )
    cells = {cell.entity_id: cell for cell in memory_row.values}
    assert cells["product-demo-a"].status == "available"
    assert cells["product-demo-b"].status == "missing"
    assert cells["product-demo-b"].value is None
    assert cells["product-demo-b"].evidence_ids == []


def test_single_entity_comparison_records_missing_second_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "single-compare.db"))
    initialize()
    _publish_dataset(
        _dataset_with_entities(
            names=[("product-nvidia-h100-sxm", "NVIDIA H100 SXM", ["H100"])]
        )
    )
    model = ScriptedModelClient(
        [
            {
                **_single_entity_plan(),
                "target_queries": ["NVIDIA H100"],
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {
                    "query": "NVIDIA H100",
                    "entity_types": ["product"],
                },
                "input_summary": "检索 H100",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": "product-nvidia-h100-sxm"},
                "input_summary": "读取 H100",
            },
            {"action": "finish", "reason": "只有单对象事实"},
            {
                "summary": "NVIDIA H100 SXM 显存容量为 80 GB；缺少第二个比较对象。",
                "sections": [
                    {
                        "title": "单对象事实",
                        "content": "H100 SXM 显存容量为 80 GB。",
                        "citation_ids": ["evidence-task018-001"],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )
    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    ).run(
        {
            "query": (
                "请比较 NVIDIA H100 的显存容量。我现在只提供这一款。"
            )
        }
    )

    assert response.status == "completed"
    assert any(
        item.field == "comparison_target"
        and "缺少第二个比较对象" in item.reason
        for item in response.missing_information
    )
    assert "compare_entities" not in {
        step.tool_name for step in response.steps
    }


def test_unbound_unknown_target_drops_unrelated_search_citations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "unknown-citation.db"))
    initialize()
    _publish_dataset(
        _dataset_with_entities(
            names=[("product-nvidia-h100-sxm", "NVIDIA H100 SXM", ["H100"])]
        )
    )
    model = ScriptedModelClient(
        [
            {
                "task_type": "general_research",
                "target_queries": ["GPU"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "effective_constraints": {
                    "focus": ["memory_capacity_gb"],
                    "deployment_context": "large_model_inference",
                    "must_include_evidence": True,
                },
                "plan": [
                    {"step_id": "plan-1", "description": "检索未知型号"},
                ],
            },
            {
                "action": "call_tool",
                "tool_name": "search_knowledge",
                "arguments": {
                    "query": "GPU",
                    "entity_types": ["product"],
                    "limit": 5,
                },
                "input_summary": "检索候选",
            },
            {"action": "finish", "reason": "未命中目标型号"},
            {
                "summary": (
                    "当前已发布知识库未找到 G02-UNKNOWN-GPU-ZX9，"
                    "显存、功耗和互联技术均未知。"
                ),
                "sections": [
                    {
                        "title": "未命中",
                        "content": "知识库没有该型号，不能用其他 GPU 替代。",
                        "citation_ids": [],
                    }
                ],
                "additional_missing_information": [],
                "additional_warnings": [],
            },
        ]
    )
    response = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(method_resources_enabled=False),
    ).run({"query": "请给出 G02-UNKNOWN-GPU-ZX9 的规格。"})

    assert response.citations == []
    assert any(
        "不保留自由搜索命中实体的引用" in warning
        for warning in response.warnings
    )
