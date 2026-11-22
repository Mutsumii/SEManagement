#!/usr/bin/env python3
"""Run the release gate and write the test report from the observed result."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.support.release_gate import build_release_report
from tests.support.report_writer import render_known_issues, render_test_report


def load_junit(path: Path) -> dict:
    if not path.exists():
        return {"present": False, "tests": 0, "passed": 0, "failed": 0, "blocked": 0, "skipped": 0,
                "failures": [], "blocked_cases": []}
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    failures = []
    blocked = []
    skipped = []
    for case in cases:
        name = case.get("name") or ""
        classname = case.get("classname") or ""
        failure = case.find("failure")
        error = case.find("error")
        skipped_node = case.find("skipped")
        if failure is not None or error is not None:
            node = failure if failure is not None else error
            failures.append(
                {
                    "name": name,
                    "classname": classname,
                    "message": (node.get("message") or "").splitlines()[0] if node is not None else "",
                }
            )
        elif skipped_node is not None:
            message = skipped_node.get("message") or ""
            item = {"name": name, "classname": classname, "message": message}
            if "BLOCKED" in message:
                blocked.append(item)
            else:
                skipped.append(item)
    return {
        "present": True,
        "tests": len(cases),
        "passed": len(cases) - len(failures) - len(blocked) - len(skipped),
        "failed": len(failures),
        "blocked": len(blocked),
        "skipped": len(skipped),
        "failures": failures,
        "blocked_cases": blocked,
    }


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="重新部署验证与发布门禁")
    parser.add_argument("--junit", default="", help="pytest JUnit XML 路径")
    parser.add_argument("--executed", action="append", default=[], help="写入报告的实际命令，可重复")
    parser.add_argument("--output-dir", default="", help="把结果写到该目录，不覆盖 docs/testing")
    args = parser.parse_args(argv)

    report = build_release_report(refresh=True)
    junit_path = Path(args.junit) if args.junit else Path()
    pytest_summary = load_junit(junit_path) if args.junit else {"present": False}
    report["pytest"] = pytest_summary
    report["executed_commands"] = args.executed

    if args.output_dir:
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        gate_path = output_dir / "release-gate.json"
        report_path = output_dir / "test-report.md"
        issues_path = output_dir / "known-issues.md"
    else:
        results = ROOT / "evaluation" / "results"
        results.mkdir(parents=True, exist_ok=True)
        docs = ROOT / "docs" / "testing"
        docs.mkdir(parents=True, exist_ok=True)
        gate_path = results / "release-gate.json"
        report_path = docs / "test-report.md"
        issues_path = docs / "known-issues.md"
    gate_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_path.write_text(
        render_test_report(report, pytest_summary, args.executed),
        encoding="utf-8",
    )
    issues_path.write_text(render_known_issues(report), encoding="utf-8")

    print("RELEASE READY" if report["release_ready"] else "RELEASE NOT READY")
    print(gate_path)
    return 0 if report["release_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
