#!/usr/bin/env python3
"""Add deterministic machine assertions to the fixed Agent task set."""

from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "evaluation" / "tasks" / "agent_tasks.jsonl"

DEFAULT = {
    "allowed_statuses": ["completed", "partial"],
    "forbidden_tools": [],
    "max_tool_calls": 8,
    "min_citations": 0,
    "min_warnings": 0,
    "warning_if_not_comparable": False,
    "comparison_required": False,
    "required_comparison_entities": [],
    "required_comparison_dimensions": [],
    "required_entity_types": [],
    "required_evidence_ids": [],
    "required_missing_fields": [],
    "required_missing_entity_terms": [],
    "require_available_cells_evidenced": True,
    "forbid_missing_as_zero": True,
    "required_failed_tool": None,
    "required_error_code": None,
    "required_effective_focus": None,
    "effective_focus_exact": False,
    "required_deployment_context": None,
}

CASE_OVERRIDES = {
    "A-01": {"min_citations": 1},
    "A-02": {"min_citations": 1},
    "A-03": {"min_citations": 1},
    "A-04": {"min_citations": 1},
    "A-05": {"min_citations": 1},
    "A-06": {
        "required_missing_fields": [
            {"entity_id": "G02-UNKNOWN-GPU-ZX9", "field": "memory_capacity_gb"},
            {"entity_id": "G02-UNKNOWN-GPU-ZX9", "field": "power_consumption_w"},
            {"entity_id": "G02-UNKNOWN-GPU-ZX9", "field": "interconnect"},
        ]
    },
    "B-01": {
        "min_citations": 1,
        "comparison_required": True,
        "required_comparison_entities": [
            "product-nvidia-h100-sxm",
            "product-nvidia-h200-sxm",
        ],
        "required_comparison_dimensions": [
            "memory_capacity_gb",
            "memory_bandwidth_tb_s",
            "power_consumption_w",
        ],
    },
    "B-02": {
        "min_citations": 1,
        "comparison_required": True,
        "required_comparison_entities": [
            "product-nvidia-h100-sxm",
            "product-nvidia-h200-sxm",
        ],
        "required_comparison_dimensions": ["memory_capacity_gb", "interconnect"],
        "required_missing_entity_terms": ["B200"],
    },
    "B-03": {
        "min_citations": 1,
        "comparison_required": True,
        "required_comparison_dimensions": [
            "compute_precision",
            "software_ecosystem",
        ],
        "required_entity_types": ["technology"],
    },
    "B-04": {
        "min_citations": 1,
        "comparison_required": True,
        "required_comparison_entities": ["product-demo-a", "product-demo-b"],
        "required_comparison_dimensions": ["memory_capacity_gb"],
        "required_evidence_ids": ["evidence-demo-001"],
    },
    "B-05": {
        "min_citations": 1,
        "warning_if_not_comparable": True,
        "comparison_required": True,
        "required_comparison_dimensions": ["memory_bandwidth_tb_s"],
    },
    "B-06": {"min_citations": 0},
    "C-01": {
        "min_citations": 1,
        "comparison_required": True,
        "required_comparison_dimensions": ["memory_capacity_gb", "interconnect"],
    },
    "C-02": {
        "min_citations": 1,
        "comparison_required": True,
        "required_comparison_dimensions": [
            "memory_bandwidth_tb_s",
            "power_consumption_w",
        ],
    },
    "C-03": {
        "min_citations": 1,
        "required_comparison_dimensions": [
            "memory_capacity_gb",
            "software_ecosystem",
        ],
    },
    "C-04": {"min_citations": 1},
    "C-05": {
        "min_citations": 1,
        "min_warnings": 1,
        "comparison_required": True,
        "required_comparison_dimensions": ["memory_capacity_gb"],
    },
    "C-06": {"min_citations": 1},
    "D-01": {
        "min_citations": 1,
        "required_effective_focus": [
            "memory_capacity_gb",
            "interconnect",
            "power_consumption_w",
        ],
        "effective_focus_exact": True,
        "required_deployment_context": "large_model_inference",
    },
    "D-02": {
        "min_citations": 1,
        "required_effective_focus": ["power_consumption_w"],
        "effective_focus_exact": True,
        "required_deployment_context": "large_model_inference",
    },
    "D-03": {"min_citations": 1},
    "D-04": {
        "allowed_statuses": ["partial", "failed"],
        "required_failed_tool": "get_entity",
        "required_error_code": "ENTITY_NOT_FOUND",
    },
    "D-05": {"min_citations": 1},
    "D-06": {
        "allowed_statuses": ["failed"],
        "max_tool_calls": 0,
        "required_error_code": "LLM_UNAVAILABLE",
    },
}


def main() -> None:
    tasks = [
        json.loads(line)
        for line in TASKS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for task in tasks:
        assertions = copy.deepcopy(DEFAULT)
        assertions.update(CASE_OVERRIDES[task["case_id"]])
        assertions["required_tools"] = list(task["expected_tools"])
        assertions["required_evidence_ids"] = list(task["expected_evidence_ids"])
        task["assertions"] = assertions
    TASKS.write_text(
        "".join(json.dumps(task, ensure_ascii=False, separators=(",", ":")) + "\n" for task in tasks),
        encoding="utf-8",
    )
    print(f"Updated {len(tasks)} task assertions")


if __name__ == "__main__":
    main()
