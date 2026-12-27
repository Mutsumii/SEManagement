"""Prepare, but do not execute, the next three paired model diagnostics."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.research_methods import ResearchMethodLibrary


CASE_SPECS: dict[str, dict[str, Any]] = {
    "A-01": {
        "role": "direct_answer_control",
        "candidate_entities": ["product-nvidia-h100-sxm"],
        "candidate_evidence_ids": [
            "evidence-h100-memory-capacity",
            "evidence-h100-memory-bandwidth",
            "evidence-h100-interconnect",
            "evidence-h100-power",
        ],
        "c_card_id": "answer",
        "why": "材料完整、可直接回答，用于检测方法资源是否干扰直接事实题。",
    },
    "D-01": {
        "role": "complete_material_judgment",
        "candidate_entities": [
            "product-nvidia-h100-sxm",
            "product-nvidia-h200-sxm",
            "product-amd-instinct-mi300x",
        ],
        "candidate_evidence_ids": [
            "evidence-h100-power",
            "evidence-h200-power",
            "evidence-mi300x-memory-capacity",
            "evidence-mi300x-interconnect",
            "evidence-mi300x-power",
        ],
        "c_card_id": "deployment",
        "why": (
            "三项功耗口径与部署条件均有材料，但 TDP/TBP、板卡/整机、"
            "峰值/运行负载不能机械等同，适合诊断方法是否改善了边界判断。"
        ),
    },
    "B-03": {
        "role": "missing_evidence",
        "candidate_entities": [
            "technology-cuda",
            "technology-cudnn",
        ],
        "candidate_evidence_ids": [
            "evidence-offline-db99502bd207938d1b1a",
        ],
        "c_card_id": "comparison",
        "why": (
            "CUDA 只有 software_ecosystem，compute_precision 与 cuDNN "
            "双维均缺失，适合检测方法是否诱导补值或是否改善缺口表达。"
        ),
    },
}


def _task_map() -> dict[str, dict[str, Any]]:
    path = ROOT / "evaluation" / "tasks" / "agent_tasks.jsonl"
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {row["case_id"]: row for row in rows}


def _method_body(method_id: str) -> dict[str, Any]:
    library = ResearchMethodLibrary()
    record = library.read(method_id)
    return {
        "id": record["id"],
        "kind": record["kind"],
        "description": record["description"],
        "version": record["version"],
        "sha256": record["sha256"],
        "text": record["text"],
    }


def build_payload() -> dict[str, Any]:
    tasks = _task_map()
    manifest_path = (
        ROOT / "data" / "imports" / "task014" / "manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_versions = [
        {
            "name": item["name"],
            "sha256": item["sha256"],
            "local_file": item["local_file"],
        }
        for item in manifest["sources"]
    ]
    dynamo = (
        ROOT
        / "data"
        / "imports"
        / "snapshots"
        / "doc_35504dea6c61d3ef045b.html"
    )
    cases: dict[str, Any] = {}
    for case_id, spec in CASE_SPECS.items():
        task = tasks[case_id]
        method = _method_body(spec["c_card_id"])
        cases[case_id] = {
            "role": spec["role"],
            "why": spec["why"],
            "query": task["user_query"],
            "initial_context": task["initial_context"],
            "candidate_entities": spec["candidate_entities"],
            "candidate_evidence_ids": spec["candidate_evidence_ids"],
            "arms": {
                "A": {
                    "method_candidates": [],
                    "read_method_available": False,
                    "preloaded_methods": [],
                },
                "B": {
                    "method_candidates": "host shortlist evaluated at runtime",
                    "read_method_available": True,
                    "read_method_forced": False,
                    "preloaded_methods": [],
                },
                "C": {
                    "future_diagnostic_only": True,
                    "method_candidates": [],
                    "read_method_available": False,
                    "preloaded_methods": [method],
                    "note": (
                        "仅用于未来诊断：宿主直接提供正文，不模拟模型自主选卡；"
                        "不得在本次任务中执行。"
                    ),
                },
            },
        }
    return {
        "status": "PREPARED_ONLY_NOT_EXECUTED",
        "remote_calls_allowed": False,
        "fixed_snapshot": {
            "name": "TASK-014 S2",
            "expected_published_entities": 64,
            "builder": (
                "SEManagement/tests/support/task014_validate.py"
            ),
            "seed": "SEManagement/data/seed/poc/midterm-poc-dataset.json",
            "dynamo_snapshot": {
                "path": dynamo.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(dynamo.read_bytes()).hexdigest(),
            },
            "task014_sources": source_versions,
        },
        "model_and_search_control_for_future_run": {
            "all_arms_same_snapshot_and_candidate_set": True,
            "all_arms_same_history_constraints_temperature": True,
            "temperature": 0.0,
            "llm_max_output_tokens": 4096,
            "llm_max_input_byte_upper_bound": 65536,
            "llm_max_retries": 1,
            "research_timeout_seconds": 180,
            "max_tool_calls": 8,
            "max_research_requests": 9,
            "scope": "3 cases × (A no method, B autonomous, C preloaded diagnostic)",
            "remote_execution_requires_new_authorization": True,
        },
        "stop_conditions": [
            "任何未审材料、密钥、私有会话或正式库内容进入模型请求前立即停止。",
            "额度或费率未获授权/未核实，或下一次最坏调用无法受限时停止。",
            "发生未授权采集、工具越权、引用失效泄漏或连续协议错误时停止后续请求。",
            "C 组正文未被宿主记录为固定版本时，不把结果归因于方法卡效果。",
            "任何一次 HTTP 超时或 usage 缺失时保留该次尝试并按保守计费处理。",
        ],
        "cases": cases,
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
    print(
        json.dumps(
            {
                "output": str(output_path),
                "cases": len(payload["cases"]),
                "status": payload["status"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
