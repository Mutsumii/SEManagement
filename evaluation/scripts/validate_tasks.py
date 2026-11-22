#!/usr/bin/env python3
"""Validate evaluation/tasks/agent_tasks.jsonl and print a structural result."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.support.tasks import load_tasks, validate_tasks


def main() -> int:
    tasks = load_tasks()
    errors = validate_tasks(tasks)
    if errors:
        print("TASK SET: FAIL")
        for error in errors:
            print(" -", error)
        return 1
    counts: dict[str, int] = {}
    for task in tasks:
        counts[task["category"]] = counts.get(task["category"], 0) + 1
    print(f"TASK SET: PASS ({len(tasks)} tasks, {counts})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
