"""Run frozen-candidate local checks and retain sanitized command logs."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SEM_ROOT = ROOT.parent
PYTHON = ROOT / ".venv311" / "Scripts" / "python.exe"


def _run(name, command, *, cwd=ROOT, env=None):
    started = time.perf_counter()
    process = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = time.perf_counter() - started
    return {
        "name": name,
        "command": [str(item) for item in command],
        "cwd": str(cwd),
        "exit_code": process.returncode,
        "duration_seconds": round(elapsed, 3),
        "output": process.stdout,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    records = []
    with tempfile.TemporaryDirectory(
        prefix=".task016-runchecks-",
        dir=ROOT,
    ) as temp:
        backend_temp = Path(temp) / "backend"
        root_temp = Path(temp) / "root"
        commands = [
            (
                "backend_pytest",
                [
                    str(PYTHON),
                    "-m",
                    "pytest",
                    "backend/tests",
                    "-q",
                    "--basetemp",
                    str(backend_temp),
                ],
                ROOT,
            ),
            (
                "root_pytest",
                [
                    str(PYTHON),
                    "-m",
                    "pytest",
                    "tests",
                    "-m",
                    "not live",
                    "-q",
                    "--basetemp",
                    str(root_temp),
                ],
                ROOT,
            ),
            (
                "contract_validation",
                [str(PYTHON), "scripts/validate_contracts.py"],
                ROOT,
            ),
            (
                "document_audit",
                [str(PYTHON), "scripts/audit_parallel_contract.py"],
                ROOT,
            ),
            (
                "preflight",
                [str(PYTHON), "scripts/run_local.py", "--check"],
                ROOT,
            ),
            (
                "task_set_validation",
                [str(PYTHON), "evaluation/scripts/validate_tasks.py"],
                ROOT,
            ),
            (
                "frontend_build",
                ["npm.cmd", "--prefix", "frontend", "run", "build"],
                ROOT,
            ),
            (
                "task014_material_validation",
                [
                    str(PYTHON),
                    "-X",
                    "utf8",
                    "tests/support/task014_validate.py",
                ],
                ROOT,
            ),
            (
                "git_diff_check",
                ["git", "diff", "--check"],
                ROOT,
            ),
        ]
        for name, command, cwd in commands:
            record = _run(name, command, cwd=cwd, env=env)
            records.append(record)
            (output_dir / f"{name}.log").write_text(
                record["output"],
                encoding="utf-8",
            )
            if record["exit_code"] != 0:
                break
    summary = {
        "executed": len(records),
        "all_passed": all(item["exit_code"] == 0 for item in records),
        "results": [
            {
                "name": item["name"],
                "command": item["command"],
                "exit_code": item["exit_code"],
                "duration_seconds": item["duration_seconds"],
                "output_tail": item["output"].splitlines()[-8:],
                "log": f"{item['name']}.log",
            }
            for item in records
        ],
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
