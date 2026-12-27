"""Freeze the 36-request TASK-016 live plan without executing remote calls."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEM_ROOT = ROOT.parent
BACKEND = ROOT / "backend"
for _path in (ROOT, BACKEND):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.agent.prompts import PROMPT_VERSION


def _tasks() -> dict[str, dict]:
    path = ROOT / "evaluation" / "tasks" / "agent_tasks.jsonl"
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {row["case_id"]: row for row in rows}


def build_plan() -> dict:
    tasks = _tasks()
    next_inputs = json.loads(
        (
            SEM_ROOT / "evidence" / "TASK-015" / "next-pair-inputs.json"
        ).read_text(encoding="utf-8")
    )
    diagnostic = []
    for task_id in ("A-01", "D-01", "B-03"):
        case = tasks[task_id]
        prepared = next_inputs["cases"][task_id]
        for arm in ("A", "B", "C"):
            diagnostic.append(
                {
                    "sample_id": f"diag-{task_id}-{arm}",
                    "batch": "fix-diagnostic",
                    "task_id": task_id,
                    "arm": arm,
                    "query": case["user_query"],
                    "initial_context": case["initial_context"],
                    "snapshot": "TASK-014 S2 (64 entities, rebuilt per run)",
                    "method_setting": prepared["arms"][arm],
                }
            )
    main = [
        {
            "sample_id": f"main-{task_id}",
            "batch": "24-task-acceptance",
            "task_id": task_id,
            "arm": "normal-autonomous",
            "query": task["user_query"],
            "initial_context": task["initial_context"],
            "snapshot": "TASK-016 formal 61-entity consistent copy",
            "method_setting": {
                "method_resources_enabled": True,
                "read_method_forced": False,
            },
        }
        for task_id, task in sorted(tasks.items())
    ]
    browser = [
        {
            "sample_id": "browser-fact-A-01",
            "batch": "browser-three-classes",
            "task_id": "A-01",
            "browser_class": "fact-query",
            "query": tasks["A-01"]["user_query"],
            "initial_context": tasks["A-01"]["initial_context"],
            "snapshot": "TASK-016 formal 61-entity consistent copy",
        },
        {
            "sample_id": "browser-comparison-B-01",
            "batch": "browser-three-classes",
            "task_id": "B-01",
            "browser_class": "comparison",
            "query": tasks["B-01"]["user_query"],
            "initial_context": tasks["B-01"]["initial_context"],
            "snapshot": "TASK-016 formal 61-entity consistent copy",
        },
        {
            "sample_id": "browser-followup-D-01",
            "batch": "browser-three-classes",
            "task_id": "D-01",
            "browser_class": "follow-up",
            "query": tasks["D-01"]["user_query"],
            "initial_context": tasks["D-01"]["initial_context"],
            "snapshot": "TASK-016 formal 61-entity consistent copy",
        },
    ]
    all_samples = [*diagnostic, *main, *browser]
    return {
        "status": "BLOCKED_AUTHORIZATION",
        "planned_study_requests": len(all_samples),
        "batch_counts": {
            "fix-diagnostic": len(diagnostic),
            "24-task-acceptance": len(main),
            "browser-three-classes": len(browser),
        },
        "provider_request_note": (
            "Each study request can issue multiple provider calls; no fixed "
            "provider-call cap follows from the 36 study-request count."
        ),
        "authorization_evidence": {
            "existing_local_scope": "TASK-014: 3 cases × A/B = 6 research requests",
            "new_scope_authorized": False,
            "reason": (
                "TASK-016 expands to 36 new study requests; no independent local "
                "authorization record covers the expansion."
            ),
        },
        "provider": {
            "endpoint_from_existing_env": (
                os.getenv("LLM_BASE_URL")
                or "https://api.deepseek.com (configured in local .env)"
            ),
            "request_model": os.getenv("LLM_MODEL") or "deepseek-chat",
            "api_key_exported": False,
            "price_or_account_balance_verified": False,
        },
        "fixed_controls": {
            "prompt_version": PROMPT_VERSION,
            "temperature": 0.0,
            "llm_max_output_tokens": 4096,
            "llm_max_input_byte_upper_bound": 65536,
            "llm_max_retries": 1,
            "research_timeout_seconds": 180,
            "max_tool_calls": 8,
            "reset_session_per_sample": True,
            "interleaved_arm_order": True,
        },
        "data_scope": (
            "Only fixed published knowledge snapshots, task questions/history, "
            "approved method cards, and necessary verified evidence excerpts. "
            "No keys, cookies, private conversations, unreviewed candidate text, "
            "raw HTML, or formal live database file are sent."
        ),
        "samples": all_samples,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = build_plan()
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(output),
                "status": payload["status"],
                "requests": payload["planned_study_requests"],
                "batches": payload["batch_counts"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
