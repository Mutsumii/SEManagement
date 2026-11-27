#!/usr/bin/env python3
"""Run the fixed Agent tasks.

Without --live, this only validates the task file and records every case as NOT_RUN.
It never marks a case PASS unless a live response has been checked.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.support.http_api import post_json, probe_health
from tests.support.response_rules import check_agent_response
from tests.support.tasks import agent_request_for, load_tasks, validate_tasks


def _llm_unavailable(http_status: int, body: object) -> bool:
    if not isinstance(body, dict):
        return False
    if http_status == 200 and body.get("status") == "failed":
        error = body.get("error")
        return isinstance(error, dict) and error.get("code") == "LLM_UNAVAILABLE"
    error = body.get("error")
    return isinstance(error, dict) and error.get("code") == "LLM_UNAVAILABLE"


def _claims_completed(body: object) -> bool:
    return isinstance(body, dict) and body.get("status") == "completed"


def _actual_tools(body: dict) -> list[str]:
    return [
        str(step.get("tool_name"))
        for step in body.get("steps", [])
        if isinstance(step, dict) and step.get("tool_name")
    ]


def judge(task: dict, http_status: int, body: object, llm_configured: bool) -> tuple[str, list[str]]:
    if task["case_id"] == "D-06":
        if llm_configured and os.environ.get("G02_EXPECT_LLM_DOWN") != "1":
            return (
                "BLOCKED",
                ["健康检查显示已配置 LLM，且未设置 G02_EXPECT_LLM_DOWN=1，不能把真实成功记成模型不可用通过"],
            )
        if _claims_completed(body):
            return "FAIL", ["模型不可用时返回了 completed"]
        if _llm_unavailable(http_status, body):
            return "PASS", []
        return "FAIL", [f"没有返回 LLM_UNAVAILABLE，HTTP {http_status}"]

    if http_status != 200 or not isinstance(body, dict):
        return "FAIL", [f"HTTP {http_status}，响应不是可检查的研究成功体"]
    errors = check_agent_response(body)
    if errors:
        return "FAIL", errors
    if body.get("status") == "failed":
        return "FAIL", ["研究响应为 failed，不能记为结构化通过"]

    actual_tools = set(_actual_tools(body))
    missing_tools = [
        tool for tool in task["expected_tools"] if tool not in actual_tools
    ]
    if missing_tools:
        return "FAIL", [f"缺少任务预期工具：{', '.join(missing_tools)}"]

    expected_evidence = set(task["expected_evidence_ids"])
    actual_evidence = {
        citation.get("evidence_id")
        for citation in body.get("citations", [])
        if isinstance(citation, dict)
    }
    missing_evidence = sorted(expected_evidence - actual_evidence)
    if missing_evidence:
        return "FAIL", [f"缺少任务预期证据：{', '.join(missing_evidence)}"]

    if task["case_id"] == "D-04":
        failed_entity_lookup = any(
            step.get("tool_name") == "get_entity"
            and step.get("status") == "failed"
            and step.get("error") is not None
            for step in body.get("steps", [])
            if isinstance(step, dict)
        )
        if not failed_entity_lookup:
            return "FAIL", ["D-04 缺少带错误的失败 get_entity 步骤"]
        if body.get("status") == "completed":
            return "FAIL", ["D-04 在实体查询失败后仍返回 completed"]

    return (
        "STRUCTURAL_PASS",
        [
            "结构、预期工具、预期证据、白名单、调用次数、引用闭合和缺失值已检查；"
            "must_include / must_not_claim 仍需人工核对，不能记为最终 PASS"
        ],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验或实跑 Agent 固定任务")
    parser.add_argument("--live", action="store_true", help="向已启动的 API 提交任务")
    parser.add_argument("--limit", type=int, default=0, help="只实跑前 N 条；0 表示全部")
    parser.add_argument("--output", default="", help="结果 JSON 路径")
    args = parser.parse_args(argv)

    tasks = load_tasks()
    errors = validate_tasks(tasks)
    if errors:
        print("TASK SET: FAIL")
        for error in errors:
            print(" -", error)
        return 1

    selected = tasks if args.limit <= 0 else tasks[: args.limit]
    results = []
    exit_code = 0
    llm_configured = False
    if args.live:
        reachable, detail, health = probe_health()
        llm_configured = bool(
            isinstance(health, dict) and isinstance(health.get("data"), dict) and health["data"].get("llm_configured")
        )
        if not reachable:
            for task in selected:
                results.append(
                    {
                        "case_id": task["case_id"],
                        "status": "BLOCKED",
                        "errors": [detail],
                    }
                )
            exit_code = 2
        else:
            for task in selected:
                status_code, body = post_json(
                    "/api/v1/research/run",
                    agent_request_for(task),
                    timeout=185,
                )
                status, judge_errors = judge(task, status_code, body, llm_configured)
                results.append(
                    {
                        "case_id": task["case_id"],
                        "status": status,
                        "http_status": status_code,
                        "errors": judge_errors,
                        "body": body,
                    }
                )
                if status == "FAIL":
                    exit_code = 1
                elif status != "PASS" and exit_code == 0:
                    exit_code = 2
    else:
        for task in selected:
            results.append(
                {
                    "case_id": task["case_id"],
                    "status": "NOT_RUN",
                    "errors": ["未加 --live，不把结构合法记成产品通过"],
                }
            )

    payload = {
        "live": args.live,
        "structural_valid": True,
        "llm_configured": llm_configured,
        "tasks": results,
    }
    if args.output:
        output = Path(args.output)
    elif args.live:
        output = ROOT / "evaluation" / "results" / "agent-live.json"
    else:
        output = ROOT / "evaluation" / "results" / "task-structure.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"TASK RUN: wrote {output}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
