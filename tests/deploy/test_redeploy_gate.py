"""Deployment preflight and release-gate consistency."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

from tests.support.paths import REQUIRED_ENV_ASSIGNMENTS, ROOT
from tests.support.preflight import (
    REQUIRED_NODE_MAJOR,
    backend_defines_app,
    seed_status,
)


EXPECTED_CHECK_IDS = [
    "contract-validator",
    "fixed-tasks",
    "statistical-acceptance",
    "python-version",
    "node-version",
    "backend-entry",
    "frontend-entry",
    "backend-requirements",
    "env-example",
    "python-version-file",
    "nvmrc",
    "readme-runbook",
    "knowledge-seed",
    "health-endpoint",
    "basic-performance",
    "deployment-scripts",
]


def test_env_example_contains_frozen_assignments_without_secrets() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for item in REQUIRED_ENV_ASSIGNMENTS:
        assert item in text
    frozen_values = {
        "LLM_TIMEOUT_SECONDS": "60",
        "LLM_MAX_RETRIES": "1",
        "TOOL_TIMEOUT_SECONDS": "10",
        "RESEARCH_TIMEOUT_SECONDS": "180",
    }
    assignments: dict[str, str] = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        assignments[key.strip()] = value.strip()
    for key, expected in frozen_values.items():
        assert assignments[key] == expected
    assert assignments["LLM_API_KEY"] == ""


def test_seed_status_counts_at_least_60_entities() -> None:
    ok, detail = seed_status()
    assert ok is True, detail
    match = re.search(r"含 (\d+) 个实体", detail)
    assert match is not None, detail
    assert int(match.group(1)) >= 60


def test_run_local_check_matches_repository_state() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_local.py"), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    output = completed.stdout + completed.stderr
    if backend_defines_app() and completed.returncode == 0:
        assert "PREFLIGHT PASS" in output
    else:
        assert completed.returncode == 2
        assert "DEPLOY FAIL" in output
    if not backend_defines_app():
        assert "FastAPI" in output


def test_start_wrappers_delegate_to_python() -> None:
    powershell = (ROOT / "scripts" / "run_local.ps1").read_text(encoding="utf-8")
    shell = (ROOT / "scripts" / "run_local.sh").read_text(encoding="utf-8")
    starter = (ROOT / "scripts" / "run_local.py").read_text(encoding="utf-8")
    assert "run_local.py" in powershell
    assert "run_local.py" in shell
    assert "127.0.0.1" in starter
    assert "8000" in starter
    assert "5173" in starter
    assert ("npm.cmd" if os.name == "nt" else "npm") in starter


def test_node_baseline_files_agree() -> None:
    assert (ROOT / ".nvmrc").read_text(encoding="utf-8").strip() == REQUIRED_NODE_MAJOR
    package = json.loads(
        (ROOT / "frontend" / "package.json").read_text(encoding="utf-8")
    )
    assert package["engines"]["node"] == (
        f">={REQUIRED_NODE_MAJOR}.0.0 <{int(REQUIRED_NODE_MAJOR) + 1}.0.0"
    )


def test_release_gate_is_consistent(release_report: dict) -> None:
    checks = release_report["checks"]
    assert [item["id"] for item in checks] == EXPECTED_CHECK_IDS
    blocking = [
        item
        for item in checks + release_report["acceptance_blockers"]
        if item["severity"] in {"blocker", "major"}
    ]
    assert release_report["release_ready"] is all(item["status"] == "PASS" for item in blocking)
    by_id = {item["id"]: item for item in checks}
    assert by_id["contract-validator"]["status"] == "PASS"
    assert by_id["fixed-tasks"]["status"] == "PASS"
    assert by_id["deployment-scripts"]["status"] == "PASS"
    assert len(release_report["acceptance_blockers"]) == 12
    if by_id["health-endpoint"]["status"] != "PASS":
        for item in release_report["acceptance_blockers"]:
            if item["id"] != "BKR-12":
                assert item["status"] == "BLOCKED"
    if not backend_defines_app():
        assert by_id["backend-entry"]["status"] == "FAIL"
        assert release_report["release_ready"] is False


def test_redeploy_command_exit_matches_ready_flag(tmp_path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "redeploy_verify.py"),
            "--output-dir",
            str(tmp_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    payload = json.loads((tmp_path / "release-gate.json").read_text(encoding="utf-8"))
    if payload["release_ready"]:
        assert completed.returncode == 0
        assert "RELEASE READY" in completed.stdout
    else:
        assert completed.returncode == 1
        assert "RELEASE NOT READY" in completed.stdout
    assert (tmp_path / "test-report.md").exists()
    assert (tmp_path / "known-issues.md").exists()
    assert "fatal:" not in payload["commit"]
