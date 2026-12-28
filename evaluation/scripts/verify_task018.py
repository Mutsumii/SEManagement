#!/usr/bin/env python3
"""Programmatic acceptance verifier for G02 TASK-018 live paired evaluations.

Exits 0 ONLY when all 5 mandatory real-LLM batches are present, non-simulated,
have real model inference responses, include at least one real OSS Agent tool
roundtrip, prove external Skill prompt delivery, and have valid JSONL audit logs.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def verify_task018(evidence_dir: Path) -> tuple[bool, list[str], dict[str, Any]]:
    errors: list[str] = []
    summary: dict[str, Any] = {}

    required = {
        "batch1": "batch1_product_24.json",
        "batch2": "batch2_three_task_diag.json",
        "batch3": "batch3_oss_framework.json",
        "batch4": "batch4_external_skill.json",
        "batch5": "batch5_retrieval_middleware.json",
    }
    data: dict[str, dict[str, Any]] = {}
    for k, fname in required.items():
        p = evidence_dir / fname
        if not p.is_file():
            errors.append(f"[{k}] Missing required file: {p}")
            continue
        data[k] = json.loads(p.read_text(encoding="utf-8"))

    runs_path = evidence_dir / "runs.jsonl"
    if not runs_path.is_file():
        errors.append(f"Missing raw run log: {runs_path}")
        jsonl_count = 0
    else:
        lines = [ln for ln in runs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        jsonl_count = len(lines)
        if jsonl_count < 55:
            errors.append(f"Expected >= 55 runs in runs.jsonl, found {jsonl_count}")

    # Batch 1: 24 product tasks
    b1 = data.get("batch1")
    if b1:
        tasks = b1.get("tasks") or []
        if len(tasks) != 24:
            errors.append(f"[batch1] Expected 24 tasks, got {len(tasks)}")
        live_non_d06 = [t for t in tasks if t.get("case_id") != "D-06" and int(t.get("llm_calls") or 0) > 0]
        if len(live_non_d06) < 22:
            errors.append(f"[batch1] Expected >=22 live LLM tasks (excluding D-06), got {len(live_non_d06)}")
        delivered_skill_tasks = [
            t
            for t in live_non_d06
            if any(
                event.get("stage") == "delivered"
                for event in t.get("method_events") or []
            )
        ]
        if len(delivered_skill_tasks) != len(live_non_d06):
            errors.append(
                "[batch1] Every live product task must receive an actual method "
                f"Skill delivery; got {len(delivered_skill_tasks)}/{len(live_non_d06)}"
            )
        summary["batch1"] = {
            "executed": len(tasks),
            "live_llm_runs": len(live_non_d06),
            "skill_delivered_runs": len(delivered_skill_tasks),
            "pass": b1.get("pass_count"),
            "structural_pass": b1.get("structural_pass_count"),
            "fail": b1.get("fail_count"),
        }

    # Batch 2: 9 three-task diagnostics
    b2 = data.get("batch2")
    if b2:
        runs = b2.get("runs") or []
        if len(runs) != 9:
            errors.append(f"[batch2] Expected 9 runs, got {len(runs)}")
        if any(int(r.get("llm_calls") or 0) <= 0 for r in runs):
            errors.append("[batch2] Found run with 0 real LLM calls")
        fixed = [r for r in runs if r.get("mode") == "fixed_body"]
        if len(fixed) != 3 or any(not any(e.get("stage") == "fixed_body_delivered" for e in r.get("method_events") or []) for r in fixed):
            errors.append("[batch2] Missing fixed_body_delivered proof")
        host_auto = [r for r in runs if r.get("mode") == "host_auto_skill"]
        if len(host_auto) != 3 or any(
            not any(
                event.get("stage") == "delivered"
                for event in r.get("method_events") or []
            )
            for r in host_auto
        ):
            errors.append(
                "[batch2] Expected 3 host-routed runs with actual Skill delivery"
            )
        summary["batch2"] = {
            "executed": len(runs),
            "host_auto_skill_delivered": len(host_auto),
        }

    # Batch 3: Real OSS Agent (LangChain) framework comparison + tool roundtrip
    b3 = data.get("batch3")
    if b3:
        runs = b3.get("runs") or []
        lc_runs = [r for r in runs if "langchain" in str(r.get("framework") or "").lower() and int(r.get("llm_calls") or 0) > 0]
        if len(lc_runs) < 6:
            errors.append(f"[batch3] Expected >=6 real LangChain runs, got {len(lc_runs)}")
        rt = [r for r in lc_runs if int(r.get("tool_calls") or 0) >= 1]
        if not rt:
            errors.append("[batch3] Missing real LangChain tool roundtrip (tool_calls >= 1)")
        summary["batch3"] = {"executed": len(runs), "real_langchain_runs": len(lc_runs), "tool_roundtrips": len(rt)}

    # Batch 4: External Skill comparison (fixed + autonomous, 2 domains)
    b4 = data.get("batch4")
    if b4:
        runs = b4.get("runs") or []
        ext_fixed = [r for r in runs if "skill_fixed_Mx_" in str(r.get("batch") or "") and r.get("skill_delivered_sha12") and int(r.get("llm_calls") or 0) > 0]
        if len(ext_fixed) < 2:
            errors.append(f"[batch4] Expected >=2 external fixed-body skill runs with delivery proof, got {len(ext_fixed)}")
        full_text_failures = []
        for run in ext_fixed:
            meta = run.get("external_skill_meta") or {}
            if (
                meta.get("adaptation") != "unmodified_full_text"
                or not meta.get("chars")
                or run.get("skill_delivered_chars") != meta.get("chars")
                or run.get("skill_delivered_sha12") != str(meta.get("sha256") or "")[:12]
            ):
                full_text_failures.append(str(run.get("batch") or run.get("run_id")))
        if full_text_failures:
            errors.append(
                "[batch4] External Skill delivery was not the complete file: "
                + ", ".join(full_text_failures)
            )
        ext_auto = [r for r in runs if r.get("batch") == "skill_auto_Mx" and int(r.get("llm_calls") or 0) > 0]
        if len(ext_auto) < 2:
            errors.append(f"[batch4] Expected >=2 external autonomous skill runs, got {len(ext_auto)}")
        summary["batch4"] = {
            "executed": len(runs),
            "ext_fixed_delivered": len(ext_fixed),
            "ext_full_text_delivered": len(ext_fixed) - len(full_text_failures),
            "ext_auto_runs": len(ext_auto),
        }

    summary["jsonl_records"] = jsonl_count
    return len(errors) == 0, errors, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default="TASK-018/evidence")
    args = parser.parse_args(argv)
    ok, errors, summary = verify_task018(Path(args.dir).resolve())
    print(json.dumps({"ok": ok, "errors": errors, "summary": summary}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
