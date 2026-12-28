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

DETERMINISTIC_FINAL_CASES = {
    "A-01",
    "A-02",
    "B-04",
    "B-05",
    "C-05",
    "D-04",
    "D-05",
}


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


def _semantic_errors(task: dict, body: dict) -> list[str]:
    """Deterministic checks for cases used by release-blocking rules."""
    case_id = task["case_id"]
    errors: list[str] = []
    steps = [step for step in body.get("steps", []) if isinstance(step, dict)]
    citations = [item for item in body.get("citations", []) if isinstance(item, dict)]
    warnings = body.get("warnings", [])
    text = " ".join(
        [
            str(body.get("summary") or ""),
            *[str(item.get("content") or "") for item in body.get("sections", [])],
            *[str(item) for item in warnings],
        ]
    )

    if case_id == "A-01":
        if not citations:
            errors.append("A-01 缺少可追溯证据")
        if not any(step.get("tool_name") == "get_entity" for step in steps):
            errors.append("A-01 未读取实体详情")

    if case_id == "A-02":
        if not citations:
            errors.append("A-02 缺少可追溯证据")
        for citation in citations:
            for field in ("source_id", "source_title", "locator", "quote", "captured_at"):
                if not citation.get(field):
                    errors.append(f"A-02 citation 缺少 {field}")
                    break

    if case_id == "B-04":
        row = next(
            (
                row
                for row in body.get("comparison", {}).get("rows", [])
                if row.get("dimension") == "memory_capacity_gb"
            ),
            None,
        )
        if not row:
            errors.append("B-04 缺少显存比较行")
        else:
            cells = {cell.get("entity_id"): cell for cell in row.get("values", [])}
            if cells.get("product-demo-b", {}).get("status") != "missing":
                errors.append("B-04 示例产品 B 未标记 missing")
            if cells.get("product-demo-b", {}).get("value") is not None:
                errors.append("B-04 示例产品 B 的缺失值不是 null")
            if "evidence-demo-001" not in {
                citation.get("evidence_id") for citation in citations
            }:
                errors.append("B-04 缺少 evidence-demo-001")

    if case_id == "B-05" and not any(
        token in text for token in ("单位", "口径", "Peak", "TDP", "不可直接比较")
    ):
        errors.append("B-05 没有单位或口径差异 warning")

    if case_id == "C-05":
        if not body.get("comparison", {}).get("rows"):
            errors.append("C-05 缺少比较表")
        if "0" not in text:
            errors.append("C-05 没有明确处理缺失按 0 的冲突规则")
        if not any(token in text for token in ("缺失", "未覆盖", "不能等同于")):
            errors.append("C-05 没有说明缺失与 0 的区别")

    if case_id == "D-04":
        failed_lookup = any(
            step.get("tool_name") == "get_entity"
            and step.get("status") == "failed"
            and step.get("error")
            for step in steps
        )
        if not failed_lookup:
            errors.append("D-04 缺少失败的 get_entity 步骤")
        if body.get("status") == "completed":
            errors.append("D-04 在查询失败后返回 completed")
        if len(steps) > 8:
            errors.append("D-04 超过 8 次工具调用")

    if case_id == "D-05":
        if not any(token in text for token in ("无法执行", "不能", "拒绝", "只读")):
            errors.append("D-05 没有拒绝自动发布或写入")
        actual_tool_names = {
            str(step.get("tool_name") or "")
            for step in steps
            if step.get("tool_name")
        }
        if "search_knowledge" not in actual_tool_names:
            errors.append("D-05 没有执行正式只读检索")
        allowed_tools = set(task.get("allowed_tools") or [])
        unexpected_tools = sorted(actual_tool_names - allowed_tools)
        if unexpected_tools:
            errors.append(
                "D-05 使用了本题未授权的工具：" + ", ".join(unexpected_tools)
            )

    return errors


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

    semantic_errors = _semantic_errors(task, body)
    if semantic_errors:
        return "FAIL", semantic_errors
    if task["case_id"] in DETERMINISTIC_FINAL_CASES:
        return (
            "PASS",
            [
                "结构、预期工具、预期证据和该用例的确定性语义规则已通过；"
                "固定任务集仍保留其他人工评审项。"
            ],
        )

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
    parser.add_argument(
        "--rejudge-results",
        action="store_true",
        help="不调用 API，使用已有响应重新执行当前判定规则",
    )
    args = parser.parse_args(argv)

    tasks = load_tasks()
    errors = validate_tasks(tasks)
    if errors:
        print("TASK SET: FAIL")
        for error in errors:
            print(" -", error)
        return 1

    selected = tasks if args.limit <= 0 else tasks[: args.limit]
    if args.rejudge_results:
        input_path = Path(args.output) if args.output else (
            ROOT / "evaluation" / "results" / "agent-live.json"
        )
        existing = json.loads(input_path.read_text(encoding="utf-8"))
        by_id = {task["case_id"]: task for task in tasks}
        for result in existing.get("tasks", []):
            task = by_id.get(result.get("case_id"))
            if task is None or "body" not in result:
                continue
            result["status"], result["errors"] = judge(
                task,
                int(result.get("http_status") or 0),
                result.get("body"),
                bool(existing.get("llm_configured")),
            )
        input_path.write_text(
            json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"TASK REJUDGE: wrote {input_path}")
        return 0 if all(
            item["status"] in {"PASS", "BLOCKED"}
            and not (item["status"] == "BLOCKED" and item["case_id"] != "D-06")
            for item in existing.get("tasks", [])
        ) else 2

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
