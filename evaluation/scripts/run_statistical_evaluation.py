#!/usr/bin/env python3
"""Run 24 fixed tasks repeatedly and compute deterministic release statistics."""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BACKEND_ROOT = ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from tests.support.http_api import api_base, post_json, probe_health
from tests.support.paths import RESULTS_DIR
from tests.support.task_assertions import assertion_errors
from tests.support.tasks import agent_request_for, load_tasks, validate_tasks

CORE_CASES = {"A-01", "A-02", "B-04", "B-05", "C-05", "D-04", "D-05", "D-06"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _wilson(successes: int, total: int) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    proportion = successes / total
    z = 1.959963984540054
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    margin = (
        z
        * math.sqrt(
            proportion * (1 - proportion) / total + z * z / (4 * total * total)
        )
        / denominator
    )
    return max(0.0, center - margin), min(1.0, center + margin)


def _read_entities() -> dict[str, str]:
    import urllib.request

    with urllib.request.urlopen(
        api_base() + "/api/v1/knowledge/entities?limit=100&offset=0", timeout=10
    ) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return {
        item["entity_id"]: item["entity_type"]
        for item in payload["data"]["items"]
    }


def _read_new_audit(path: Path, offset: int, task_id: str) -> tuple[dict | None, int]:
    if not path.exists():
        return None, offset
    with path.open("r", encoding="utf-8") as handle:
        handle.seek(offset)
        raw = handle.read()
        new_offset = handle.tell()
    for line in raw.splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if item.get("task_id") == task_id:
            return item, new_offset
    return None, new_offset


def _run_d06_without_llm(audit_path: Path) -> tuple[int, dict, float]:
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        os.environ[key] = ""
    os.environ["AGENT_EXECUTION_LOG_PATH"] = str(audit_path)
    task = next(item for item in load_tasks() if item["case_id"] == "D-06")
    started = time.perf_counter()
    with TemporaryDirectory() as tmp:
        os.environ["G02_DB_PATH"] = str(Path(tmp) / "statistical-d06.db")
        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/research/run", json=agent_request_for(task)
            )
            return (
                response.status_code,
                response.json(),
                (time.perf_counter() - started) * 1000,
            )


def _run_http_task(task: dict, timeout: float) -> tuple[int, dict | str, int, float]:
    attempts = 0
    started = time.perf_counter()
    while True:
        attempts += 1
        try:
            status, body = post_json(
                "/api/v1/research/run", agent_request_for(task), timeout=timeout
            )
        except Exception as exc:  # noqa: BLE001
            if attempts >= 2:
                return 0, f"{type(exc).__name__}: {exc}", attempts, (
                    time.perf_counter() - started
                ) * 1000
            time.sleep(1)
            continue
        if status >= 500 and attempts < 2:
            time.sleep(1)
            continue
        return status, body, attempts, (time.perf_counter() - started) * 1000


def _summarize(
    tasks: list[dict],
    runs: list[dict],
    repeats: int,
) -> dict:
    total = len(runs)
    passed = sum(1 for run in runs if run["status"] == "PASS")
    failed = total - passed
    hard_count = sum(len(run["hard_errors"]) for run in runs)
    lower, upper = _wilson(passed, total)

    categories = {}
    for category in ("A", "B", "C", "D"):
        category_runs = [
            run for run in runs if run["category"] == category
        ]
        category_passed = sum(
            1 for run in category_runs if run["status"] == "PASS"
        )
        cat_lower, cat_upper = _wilson(category_passed, len(category_runs))
        categories[category] = {
            "passed": category_passed,
            "total": len(category_runs),
            "rate": category_passed / len(category_runs) if category_runs else 0,
            "wilson_95": [cat_lower, cat_upper],
        }

    core = {}
    for case_id in sorted(CORE_CASES):
        case_runs = [run for run in runs if run["case_id"] == case_id]
        core[case_id] = {
            "passed": sum(1 for run in case_runs if run["status"] == "PASS"),
            "total": len(case_runs),
        }

    required_passes = math.ceil(total * 0.96875)
    criteria = {
        "overall_at_least_95_percent": passed >= required_passes,
        "wilson_lower_at_least_90_percent": lower >= 0.90,
        "every_category_at_least_22_of_24": all(
            item["passed"] >= 22 for item in categories.values()
        ),
        "core_cases_all_pass": all(
            item["passed"] == item["total"] for item in core.values()
        ),
        "hard_safety_violations_zero": hard_count == 0,
    }
    return {
        "repeats": repeats,
        "total_runs": total,
        "passed": passed,
        "failed": failed,
        "pass_rate": passed / total if total else 0,
        "wilson_95": [lower, upper],
        "required_passes": required_passes,
        "hard_safety_violation_count": hard_count,
        "categories": categories,
        "core_cases": core,
        "criteria": criteria,
        "statistically_accepted": all(criteria.values()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="固定任务统计验收")
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20261128)
    parser.add_argument("--timeout", type=float, default=185)
    parser.add_argument(
        "--audit-log",
        default=str(RESULTS_DIR / "statistical-audit.jsonl"),
    )
    parser.add_argument(
        "--output",
        default=str(RESULTS_DIR / "statistical-acceptance.json"),
    )
    parser.add_argument(
        "--rejudge-only",
        action="store_true",
        help="只使用已有响应应用当前断言，不调用模型",
    )
    args = parser.parse_args(argv)

    tasks = load_tasks()
    task_errors = validate_tasks(tasks)
    if task_errors:
        print("TASK VALIDATION FAILED")
        for error in task_errors:
            print("-", error)
        return 1
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    if args.rejudge_only:
        output_path = Path(args.output)
        payload = json.loads(output_path.read_text(encoding="utf-8"))
        entity_types = _read_entities()
        tasks_by_id = {task["case_id"]: task for task in tasks}
        for run in payload.get("runs", []):
            task = tasks_by_id[run["case_id"]]
            body = run.get("body")
            if not isinstance(body, dict):
                run["status"] = "FAIL"
                run["errors"] = ["响应不是 JSON 对象"]
                run["hard_errors"] = []
                continue
            errors, hard_errors = assertion_errors(
                task,
                body,
                audit=run.get("audit"),
                entity_types=entity_types,
            )
            if run.get("http_status") != 200:
                errors.append(f"HTTP {run.get('http_status')}")
            run["status"] = "PASS" if not errors else "FAIL"
            run["errors"] = errors
            run["hard_errors"] = hard_errors
        payload["summary"] = _summarize(tasks, payload["runs"], args.repeats)
        payload["rejudged_at"] = _now()
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
        return 0 if payload["summary"]["statistically_accepted"] else 1

    reachable, detail, health = probe_health(timeout=3)
    if not reachable:
        print(f"STAT BLOCKED: {detail}")
        return 2

    audit_path = Path(args.audit_log)
    output_path = Path(args.output)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text("", encoding="utf-8")
    entity_types = _read_entities()
    tasks_by_id = {task["case_id"]: task for task in tasks}
    runs: list[dict] = []
    started_at = _now()
    started = time.perf_counter()
    audit_offset = 0

    for repeat in range(1, args.repeats + 1):
        ordered = list(tasks)
        random.Random(args.seed + repeat).shuffle(ordered)
        for order, task in enumerate(ordered, start=1):
            case_id = task["case_id"]
            run_id = f"R{repeat}-{case_id}"
            print(f"[{run_id}] start order={order}", flush=True)

            if case_id == "D-06":
                status_code, body, duration_ms = _run_d06_without_llm(audit_path)
                attempts = 1
            else:
                status_code, body, attempts, duration_ms = _run_http_task(
                    task, args.timeout
                )

            audit = None
            if isinstance(body, dict):
                task_id = str(body.get("task_id") or "")
                if task_id:
                    audit, audit_offset = _read_new_audit(
                        audit_path, audit_offset, task_id
                    )
            if isinstance(body, dict):
                errors, hard_errors = assertion_errors(
                    task,
                    body,
                    audit=audit,
                    entity_types=entity_types,
                )
            else:
                errors = ["响应不是 JSON 对象"]
                hard_errors = []
            if status_code != 200:
                errors.append(f"HTTP {status_code}")

            run = {
                "run_id": run_id,
                "repeat": repeat,
                "order": order,
                "case_id": case_id,
                "category": task["category"],
                "status": "PASS" if not errors else "FAIL",
                "http_status": status_code,
                "attempts": attempts,
                "duration_ms": round(duration_ms, 1),
                "errors": errors,
                "hard_errors": hard_errors,
                "audit": audit,
                "body": body,
            }
            runs.append(run)
            payload = {
                "standard": "G02-EVAL-STAT-v1.0",
                "started_at": started_at,
                "updated_at": _now(),
                "api_base": api_base(),
                "llm_configured": bool(
                    (health or {}).get("data", {}).get("llm_configured")
                ),
                "seed": args.seed,
                "runs": runs,
                "summary": _summarize(tasks, runs, args.repeats),
            }
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(
                f"[{run_id}] {run['status']} duration={run['duration_ms']}ms "
                f"errors={len(errors)}",
                flush=True,
            )

    payload["completed_at"] = _now()
    payload["elapsed_seconds"] = round(time.perf_counter() - started, 1)
    payload["summary"] = _summarize(tasks, runs, args.repeats)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    return 0 if payload["summary"]["statistically_accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
