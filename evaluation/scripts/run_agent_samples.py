#!/usr/bin/env python3
"""Runnable sample & contract-smoke runner for Member 3 (Research Agent).

Usage:
  # Offline synthetic-mock + scripted-LLM smoke check (verifies all 4 scenarios & logs):
  .venv/bin/python evaluation/scripts/run_agent_samples.py --mode smoke

  # Live run against configured LLM (.env / env vars) + real Member 4 tools (or --use-mock-tools):
  .venv/bin/python evaluation/scripts/run_agent_samples.py --mode live --query "比较 H100 和 H200"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
CONTRACTS_DIR = REPO_ROOT / "contracts"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.agent import AgentConfig, AgentService, build_default_registry  # noqa: E402


class _SmokeModelClient:
    """Deterministic scripted LLM strictly for offline contract smoke checks."""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)

    def is_configured(self) -> bool:
        return True

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        return self._responses.pop(0)


def _validate_response(resp_dict: dict[str, Any]) -> None:
    schema = json.loads(
        (CONTRACTS_DIR / "agent-response.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(resp_dict)
    citation_set = {c["evidence_id"] for c in resp_dict["citations"]}
    for sec in resp_dict["sections"]:
        for cid in sec["citation_ids"]:
            assert cid in citation_set, f"Dangling section citation_id: {cid}"
    col_set = {c["entity_id"] for c in resp_dict["comparison"]["columns"]}
    for row in resp_dict["comparison"]["rows"]:
        for cell in row["values"]:
            assert cell["entity_id"] in col_set
            for eid in cell["evidence_ids"]:
                assert eid in citation_set


def run_smoke_samples() -> dict[str, Any]:
    """Execute 4 required sample types (single, comparison, requirement, multi-turn) in mock mode."""
    registry = build_default_registry(use_mock=True)
    scenarios: list[tuple[str, dict[str, Any], list[dict[str, Any]]]] = [
        (
            "single_entity",
            {"query": "请研究示例产品 A 的显存容量、带宽与软件生态。"},
            [
                {
                    "task_type": "single_entity",
                    "target_queries": ["Demo A"],
                    "target_entity_types": ["product"],
                    "dimensions": ["memory_capacity_gb", "memory_bandwidth_tb_s", "software_ecosystem"],
                    "plan": [
                        {"step_id": "plan-1", "description": "检索示例产品 A"},
                        {"step_id": "plan-2", "description": "查询属性并核实来源证据"},
                    ],
                },
                {
                    "action": "call_tool",
                    "tool_name": "search_knowledge",
                    "arguments": {"query": "Demo A", "entity_types": ["product"], "limit": 5},
                    "input_summary": "检索示例产品 A",
                },
                {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-demo-a"},
                    "input_summary": "获取示例产品 A 完整属性",
                },
                {"action": "finish", "reason": "已完成检索与属性读取"},
                {
                    "summary": "示例产品 A 具备 80 GB 显存、3.35 TB/s 显存带宽，支持 CUDA/PyTorch/Transformers 生态。",
                    "sections": [
                        {
                            "title": "来源事实",
                            "content": "Demo GPU A 显存容量 80 GB、带宽 3.35 TB/s，生态涵盖 CUDA/PyTorch/Transformers。",
                            "citation_ids": [
                                "evidence-demo-001",
                                "evidence-demo-003",
                                "evidence-demo-005",
                            ],
                        }
                    ],
                },
            ],
        ),
        (
            "multi_entity_comparison",
            {
                "query": "比较示例产品 A 和示例产品 B 的显存容量、互联技术与功耗。",
                "constraints": {
                    "focus": ["memory_capacity_gb", "interconnect", "power_consumption_w"],
                    "deployment_context": "large_model_inference",
                    "must_include_evidence": True,
                },
            },
            [
                {
                    "task_type": "multi_entity_comparison",
                    "target_queries": ["Demo A", "Demo B"],
                    "target_entity_types": ["product"],
                    "dimensions": ["memory_capacity_gb", "interconnect", "power_consumption_w"],
                    "plan": [
                        {"step_id": "plan-1", "description": "检索示例产品 A 与 B"},
                        {"step_id": "plan-2", "description": "执行多维度比较并核实证据"},
                    ],
                },
                {
                    "action": "call_tool",
                    "tool_name": "search_knowledge",
                    "arguments": {"query": "Demo", "entity_types": ["product"], "limit": 10},
                    "input_summary": "检索对比产品",
                },
                {
                    "action": "call_tool",
                    "tool_name": "compare_entities",
                    "arguments": {
                        "entity_ids": ["product-demo-a", "product-demo-b"],
                        "dimensions": ["memory_capacity_gb", "interconnect", "power_consumption_w"],
                    },
                    "input_summary": "执行统一维度结构化对比",
                },
                {"action": "finish", "reason": "已完成比较，交由后置步骤核实证据"},
                {
                    "summary": "产品 A 显存 80 GB、NVLink-class 互联；产品 B 缺少显存容量数据且功耗单位/口径不同不可直接对比。",
                    "sections": [
                        {
                            "title": "对比结果与口径说明",
                            "content": "产品 B 显存容量缺失；功耗维度 W 与 kW/口径不一致，已标注 not_comparable。",
                            "citation_ids": [
                                "evidence-demo-001",
                                "evidence-demo-002",
                                "evidence-demo-004",
                                "evidence-demo-006",
                                "evidence-demo-007",
                            ],
                        }
                    ],
                },
            ],
        ),
        (
            "requirement_analysis",
            {
                "query": "面向大模型推理部署，应该关注哪些关键指标？有哪些候选技术/产品方向？",
                "constraints": {
                    "deployment_context": "large_model_inference",
                    "must_include_evidence": True,
                },
            },
            [
                {
                    "task_type": "requirement_analysis",
                    "target_queries": ["大模型推理", "Demo"],
                    "target_entity_types": ["industry", "technology", "product"],
                    "dimensions": ["memory_capacity_gb", "memory_bandwidth_tb_s", "compute_precision"],
                    "plan": [
                        {"step_id": "plan-1", "description": "检索大模型推理产业与技术知识"},
                        {"step_id": "plan-2", "description": "核实候选推理引擎与硬件指标及适用条件"},
                    ],
                },
                {
                    "action": "call_tool",
                    "tool_name": "search_knowledge",
                    "arguments": {"query": "推理", "limit": 10},
                    "input_summary": "检索推理部署相关产业与技术词条",
                },
                {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "tech-demo-tensorrt"},
                    "input_summary": "查询示例推理优化框架属性",
                },
                {"action": "finish", "reason": "已获取推理场景指标与候选技术"},
                {
                    "summary": "大模型推理重点关注显存容量、带宽与计算精度（FP16/BF16/FP8）；本分析仅提供技术依据，不替代采购决策。",
                    "sections": [
                        {
                            "title": "关键指标与候选技术适用性分析",
                            "content": "推理负载通常受显存容量与带宽约束，可结合 FP16/BF16/FP8 推理优化框架评估；不替代采购或部署决策。",
                            "citation_ids": ["evidence-demo-010", "evidence-demo-011"],
                        }
                    ],
                },
            ],
        ),
        (
            "multiturn_followup",
            {
                "query": "请保留前面的推理部署和显存关注，再补充核查示例产品 C 是否存在来源冲突。",
                "conversation_history": [
                    {"role": "user", "content": "我主要关注大模型推理部署和显存容量。"},
                    {"role": "assistant", "content": "已记录推理部署与显存容量约束。"},
                ],
                "constraints": {"must_include_evidence": True},
            },
            [
                {
                    "task_type": "single_entity",
                    "target_queries": ["Demo C"],
                    "target_entity_types": ["product"],
                    "dimensions": ["memory_capacity_gb"],
                    "plan": [
                        {"step_id": "plan-1", "description": "保留推理与显存约束并核查示例产品 C 的多版本来源"},
                    ],
                },
                {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-demo-c"},
                    "input_summary": "获取示例产品 C 多来源属性",
                },
                {"action": "finish", "reason": "已获取多来源属性"},
                {
                    "summary": "保留推理与显存约束后，核查发现示例产品 C 显存存在 141 GB（v1）与 192 GB（v2）来源冲突，未作静默合并。",
                    "sections": [
                        {
                            "title": "多轮约束保持与来源冲突说明",
                            "content": "沿用推理部署与显存容量约束；fixture-v1 与 fixture-v2 分别记载 141 GB 与 192 GB，请核对具体 SKU。",
                            "citation_ids": ["evidence-demo-008", "evidence-demo-009"],
                        }
                    ],
                },
            ],
        ),
    ]

    outputs: dict[str, Any] = {}
    for name, req_payload, scripted in scenarios:
        service = AgentService(
            registry=registry,
            model_client=_SmokeModelClient(scripted),
            config=AgentConfig(),
        )
        resp = service.run(req_payload)
        resp_dict = resp.model_dump(mode="json")
        _validate_response(resp_dict)
        outputs[name] = {
            "request": req_payload,
            "response": resp_dict,
            "audit_record": service.last_task_record,
        }
        print(
            f"[PASS] {name}: status={resp.status}, steps={len(resp.steps)}, "
            f"citations={len(resp.citations)}, warnings={len(resp.warnings)}"
        )
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="G02 Research Agent sample runner")
    parser.add_argument("--mode", choices=["smoke", "live"], default="smoke")
    parser.add_argument("--query", default="请比较示例产品 A 和 B 的显存容量与互联方式。")
    parser.add_argument("--use-mock-tools", action="store_true")
    parser.add_argument("--output", help="Optional path to save JSON sample output")
    args = parser.parse_args()

    if args.mode == "smoke":
        results = run_smoke_samples()
        if args.output:
            Path(args.output).write_text(
                json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        print("ALL 4 AGENT SMOKE SCENARIOS PASSED CONTRACT VALIDATION.")
        return 0

    service = AgentService.from_env(use_mock_tools=args.use_mock_tools)
    resp = service.run({"query": args.query})
    resp_dict = resp.model_dump(mode="json")
    _validate_response(resp_dict)
    print(json.dumps(resp_dict, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
