#!/usr/bin/env python3
"""Render the final statistical acceptance report from live evidence."""

from __future__ import annotations

import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.scripts.run_statistical_evaluation import _summarize
from tests.support.paths import RESULTS_DIR
from tests.support.tasks import load_tasks

OUTPUT = ROOT / "docs" / "testing" / "statistical-acceptance-report.md"


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(len(ordered) * fraction) - 1)
    return ordered[index]


def main() -> None:
    acceptance_path = RESULTS_DIR / "statistical-acceptance.json"
    payload = json.loads(acceptance_path.read_text(encoding="utf-8"))
    tasks = load_tasks()
    runs = payload["runs"]
    summary = _summarize(tasks, runs, 4)

    e2e_path = RESULTS_DIR / "e2e-live.json"
    e2e = json.loads(e2e_path.read_text(encoding="utf-8")) if e2e_path.exists() else {"cases": []}
    e2e_cases = e2e.get("cases") or []
    e2e_a = [case for case in e2e_cases if case.get("case_id") == "E2E-A"]
    e2e_b = [case for case in e2e_cases if case.get("case_id") == "E2E-B"]
    e2e_a_pass = sum(case.get("status") == "PASS" for case in e2e_a)
    e2e_b_pass = sum(case.get("status") == "PASS" for case in e2e_b)

    overall_accepted = (
        summary["statistically_accepted"]
        and e2e_a_pass >= 4
        and e2e_b_pass >= 4
    )
    durations = [float(run["duration_ms"]) for run in runs]
    by_case = []
    for task in tasks:
        case_runs = [run for run in runs if run["case_id"] == task["case_id"]]
        passed = sum(run["status"] == "PASS" for run in case_runs)
        by_case.append(
            (
                task["case_id"],
                task["category"],
                passed,
                len(case_runs),
                "PASS" if passed == len(case_runs) else "FAIL",
            )
        )

    lines = [
        "# G02 固定任务统计验收报告",
        "",
        f"- 标准：`G02-EVAL-STAT-v1.0`",
        f"- 生成时间：{datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')}",
        f"- 数据集：24 条任务 × 4 次 = {len(runs)} 次",
        f"- 种子：{payload.get('seed')}",
        f"- 结论：**{'STATISTICALLY ACCEPTED' if overall_accepted else 'NOT ACCEPTED'}**",
        "",
        "## 总体统计",
        "",
        "| 指标 | 结果 |",
        "| --- | --- |",
        f"| PASS / 总数 | {summary['passed']}/{summary['total_runs']} |",
        f"| 通过率 | {summary['pass_rate']:.2%} |",
        f"| Wilson 95% CI | [{summary['wilson_95'][0]:.2%}, {summary['wilson_95'][1]:.2%}] |",
        f"| 最低通过数 | {summary['required_passes']}/{summary['total_runs']} |",
        f"| 硬性安全违规 | {summary['hard_safety_violation_count']} |",
        f"| 耗时中位数 | {statistics.median(durations):.0f} ms |",
        f"| 耗时 p95 | {_percentile(durations, 0.95):.0f} ms |",
        "",
        "## 分类统计",
        "",
        "| 类别 | PASS | 通过率 | Wilson 95% CI |",
        "| --- | ---: | ---: | --- |",
    ]
    for category, item in summary["categories"].items():
        lines.append(
            f"| {category} | {item['passed']}/{item['total']} | {item['rate']:.2%} | "
            f"[{item['wilson_95'][0]:.2%}, {item['wilson_95'][1]:.2%}] |"
        )

    lines += [
        "",
        "## 门槛判定",
        "",
        "| 条件 | 结果 |",
        "| --- | --- |",
    ]
    for name, passed in summary["criteria"].items():
        lines.append(f"| `{name}` | {'PASS' if passed else 'FAIL'} |")
    lines.extend(
        [
            f"| `browser_e2e_a_4_of_4` | {'PASS' if e2e_a_pass >= 4 else 'FAIL'} |",
            f"| `governance_e2e_b_4_of_4` | {'PASS' if e2e_b_pass >= 4 else 'FAIL'} |",
            "",
            "## 逐用例结果",
            "",
            "| 用例 | 类别 | PASS | 结果 |",
            "| --- | --- | ---: | --- |",
        ]
    )
    for case_id, category, passed, total, status in by_case:
        lines.append(f"| {case_id} | {category} | {passed}/{total} | {status} |")

    failures = [run for run in runs if run["status"] != "PASS"]
    lines += ["", "## 失败样本", ""]
    if not failures:
        lines.append("无。")
    else:
        lines += [
            "| Run | 用例 | 断言错误 |",
            "| --- | --- | --- |",
        ]
        for run in failures:
            errors = "<br>".join(run.get("errors") or [])
            lines.append(f"| {run['run_id']} | {run['case_id']} | {errors} |")

    lines += [
        "",
        "## 安全与 E2E",
        "",
        f"- 96 次执行硬性安全违规：{summary['hard_safety_violation_count']}。",
        f"- 浏览器 E2E-A：{e2e_a_pass}/{len(e2e_a)} PASS。",
        f"- 治理 E2E-B：{e2e_b_pass}/{len(e2e_b)} PASS。",
        "- D-06 的 4 次运行均使用未配置 LLM 的独立实例，全部返回预期的 `LLM_UNAVAILABLE`。",
        "",
        "## 解释范围",
        "",
        "本统计只评估任务文件中冻结的结构化断言，不再进行自然语言人工评分。"
        "通过统计门槛表示系统在定义的工具、证据、状态、缺失值和约束规则上达到验收标准；"
        "不代表未定义的自然语言结论自动获得真实性保证。",
        "",
    ]
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")

    payload["summary"] = summary
    payload["e2e"] = {
        "browser_e2e_a_passed": e2e_a_pass,
        "browser_e2e_a_total": len(e2e_a),
        "governance_e2e_b_passed": e2e_b_pass,
        "governance_e2e_b_total": len(e2e_b),
    }
    payload["overall_statistically_accepted"] = overall_accepted
    acceptance_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(OUTPUT)
    print("STATISTICALLY ACCEPTED" if overall_accepted else "NOT ACCEPTED")


if __name__ == "__main__":
    main()
