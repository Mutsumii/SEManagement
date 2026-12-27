#!/usr/bin/env python3
"""Start the frozen local ports, or report why startup must not be called successful."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.support.preflight import collect_start_blockers


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="按冻结端口检查或启动 G02 本地环境")
    parser.add_argument("--check", action="store_true", help="只检查启动条件，不启动进程")
    args = parser.parse_args(argv)

    blockers = collect_start_blockers()
    if blockers:
        for item in blockers:
            print(f"DEPLOY FAIL: {item}")
        return 2

    print("PREFLIGHT PASS")
    if args.check:
        return 0

    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT / "backend",
    )
    frontend = subprocess.Popen(
        [
            "npm.cmd" if os.name == "nt" else "npm",
            "run",
            "dev",
            "--",
            "--host",
            "127.0.0.1",
            "--port",
            "5173",
        ],
        cwd=ROOT / "frontend",
    )
    print(f"后端 PID {backend.pid}：http://127.0.0.1:8000")
    print(f"前端 PID {frontend.pid}：http://127.0.0.1:5173")
    print("停止时结束这两个进程，然后运行 python scripts/redeploy_verify.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
