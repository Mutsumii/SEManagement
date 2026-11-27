"""Fixed-task file checks. Structural validity is not a product pass."""

from __future__ import annotations

import json
import subprocess
import sys

from tests.support.paths import ROOT
from tests.support.tasks import load_tasks, validate_tasks


def test_task_file_meets_the_contract() -> None:
    tasks = load_tasks()
    errors = validate_tasks(tasks)
    assert errors == []
    counts: dict[str, int] = {}
    for task in tasks:
        counts[task["category"]] = counts.get(task["category"], 0) + 1
    assert len(tasks) >= 24
    assert counts == {"A": 6, "B": 6, "C": 6, "D": 6}


def test_only_fixture_case_prewrites_evidence_ids() -> None:
    tasks = load_tasks()
    prewritten = [task["case_id"] for task in tasks if task["expected_evidence_ids"]]
    assert prewritten == ["B-04"]


def test_structural_runner_does_not_mark_cases_passed(tmp_path) -> None:
    output = tmp_path / "tasks.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "evaluation" / "scripts" / "run_agent_tasks.py"),
            "--output",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["live"] is False
    assert payload["structural_valid"] is True
    assert {item["status"] for item in payload["tasks"]} == {"NOT_RUN"}
