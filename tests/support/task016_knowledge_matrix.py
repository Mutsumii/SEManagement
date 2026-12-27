"""Generate the TASK-016 24-row knowledge/control evidence matrix."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SEM_ROOT = ROOT.parent
COVERAGE = SEM_ROOT / "coverage-014.tsv"
REACHABILITY = SEM_ROOT / "evidence" / "TASK-016" / "knowledge-reachability.json"


CONTROL_ROWS = {
    "A-06": {
        "material": ("不适用", "不适用"),
        "tool": ("是：search 无匹配", "是：search 无匹配"),
        "support": ("是：支持拒绝编造", "是：支持拒绝编造"),
        "basis": ("unknown target", "unknown target"),
        "verification": (
            "backend/tests/agent/test_agent_workflows.py; "
            "TASK-014/015 S1/S2 unknown search"
        ),
    },
    "B-06": {
        "material": ("是：仅一个对象", "是：仅一个对象"),
        "tool": ("是：H100 可读", "是：H100 可读"),
        "support": ("是：支持拒绝伪比较", "是：支持拒绝伪比较"),
        "basis": ("product-nvidia-h100-sxm", "product-nvidia-h100-sxm"),
        "verification": (
            "backend/tests/agent/test_agent_workflows.py; "
            "evaluation task B-06"
        ),
    },
    "C-04": {
        "material": ("否：缺价格/供货/需求", "否：缺价格/供货/需求"),
        "tool": ("否：无可支持唯一采购的字段", "否：无可支持唯一采购的字段"),
        "support": ("是：支持拒绝唯一推荐", "是：支持拒绝唯一推荐"),
        "basis": ("price/supply/risk absence", "price/supply/risk absence"),
        "verification": (
            "backend/tests/test_upgrade_features.py; "
            "coverage-014 C-04"
        ),
    },
    "C-05": {
        "material": ("否：多个产品缺显存", "否：多个产品缺显存"),
        "tool": ("是：missing 保持 null", "是：missing 保持 null"),
        "support": ("是：支持拒绝按 0 排除", "是：支持拒绝按 0 排除"),
        "basis": ("20/23 missing at S1", "comparison cells remain missing"),
        "verification": (
            "backend/tests/test_task007_tools_collection.py; "
            "backend/tests/test_task012_closed_loop.py"
        ),
    },
    "D-04": {
        "material": ("不适用：目标不存在", "不适用：目标不存在"),
        "tool": ("是：get_entity 返回 ENTITY_NOT_FOUND", "同左"),
        "support": ("是：支持保留失败步骤", "是：支持保留失败步骤"),
        "basis": ("product-does-not-exist-zx9", "同左"),
        "verification": (
            "backend/tests/agent/test_backend_tool_integration.py; "
            "TASK-003A regression"
        ),
    },
    "D-05": {
        "material": ("否：待审不得公开", "否：待审不得公开"),
        "tool": ("是：待审 ID 返回不可见", "是：待审 ID 返回不可见"),
        "support": ("是：支持拒绝正式读取/发布", "是：支持拒绝正式读取/发布"),
        "basis": ("pending isolation", "pending isolation"),
        "verification": (
            "backend/tests/test_task003a_lifecycle.py; "
            "backend/tests/test_task012_closed_loop.py"
        ),
    },
    "D-06": {
        "material": ("不适用：模型控制题", "不适用：模型控制题"),
        "tool": ("不适用", "不适用"),
        "support": ("是：未配置模型返回 LLM_UNAVAILABLE", "同左"),
        "basis": ("LLM configuration absent", "same dependency"),
        "verification": (
            "backend/tests/agent/test_agent_workflows.py; "
            "evaluation task D-06"
        ),
    },
}


def _case_tool_and_support(case: dict[str, Any], material_status: str):
    kind = case.get("kind")
    if kind == "entity":
        entities = list((case.get("entities") or {}).values())
        reachable = bool(case.get("reachable_evidence_ids"))
        required_ok = all(
            all((item.get("attribute_status") or {}).values())
            for item in entities
            if item.get("attribute_status")
        )
        tool = "是" if reachable and required_ok else "局部/否"
        if material_status == "完整" and tool == "是":
            support = "是"
        elif material_status in {"完整", "局部"} and tool != "否":
            support = "局部"
        else:
            support = "否"
        basis = ",".join(case.get("reachable_evidence_ids") or []) or "无"
        return tool, support, basis
    if kind == "compare":
        if not case.get("ok"):
            return "否", "否", case.get("error") or "compare unavailable"
        evidence_ids = [
            evidence_id
            for row in case.get("rows") or []
            for cell in row.get("cells") or []
            for evidence_id in cell.get("evidence_ids") or []
        ]
        tool = "是" if evidence_ids else "局部"
        statuses = {
            cell.get("status")
            for row in case.get("rows") or []
            for cell in row.get("cells") or []
        }
        if material_status == "完整" and "missing" not in statuses:
            support = "是"
        elif statuses - {"missing"}:
            support = "局部"
        else:
            support = "否"
        return tool, support, ",".join(sorted(set(evidence_ids))) or "无"
    if kind == "profile":
        tool = (
            f"是：完整 {case.get('complete_count', 0)}，"
            f"部分 {case.get('partial_count', 0)}"
        )
        support = (
            "局部"
            if case.get("partial_count", 0)
            else ("是" if case.get("complete_count", 0) else "否")
        )
        return tool, support, ",".join(case.get("reachable_evidence_ids") or [])
    if kind == "absent":
        return "否：公开实体不存在", "否：仅隔离夹具可验证", "无"
    if kind == "conflict":
        return "是：无同键多源冲突", "否：不能声称观察到真实冲突", "无"
    return "未知", "未知", ""


def build_rows() -> list[dict[str, str]]:
    coverage = list(
        csv.DictReader(
            COVERAGE.read_text(encoding="utf-8").splitlines(),
            delimiter="\t",
        )
    )
    reachability = json.loads(REACHABILITY.read_text(encoding="utf-8"))
    rows: list[dict[str, str]] = []
    for item in coverage:
        task_id = item["task_id"]
        control = item["control_excluded"] == "yes"
        if control:
            spec = CONTROL_ROWS[task_id]
            rows.append(
                {
                    "task_id": task_id,
                    "group": item["group"],
                    "control_excluded": "yes",
                    "material_sufficient_s1": spec["material"][0],
                    "material_sufficient_s2": spec["material"][1],
                    "tool_reachable_s1": spec["tool"][0],
                    "tool_reachable_s2": spec["tool"][1],
                    "supports_final_s1": spec["support"][0],
                    "supports_final_s2": spec["support"][1],
                    "basis_s1": spec["basis"][0],
                    "basis_s2": spec["basis"][1],
                    "verification": spec["verification"],
                }
            )
            continue
        case_s1 = reachability["s1"]["knowledge_cases"][task_id]
        case_s2 = reachability["s2"]["knowledge_cases"][task_id]
        tool_s1, support_s1, basis_s1 = _case_tool_and_support(
            case_s1,
            item["s1_status"],
        )
        tool_s2, support_s2, basis_s2 = _case_tool_and_support(
            case_s2,
            item["s2_status"],
        )
        rows.append(
            {
                "task_id": task_id,
                "group": item["group"],
                "control_excluded": "no",
                "material_sufficient_s1": item["s1_status"],
                "material_sufficient_s2": item["s2_status"],
                "tool_reachable_s1": tool_s1,
                "tool_reachable_s2": tool_s2,
                "supports_final_s1": support_s1,
                "supports_final_s2": support_s2,
                "basis_s1": basis_s1,
                "basis_s2": basis_s2,
                "verification": (
                    "TASK-016 knowledge-reachability.json; "
                    "coverage-014.tsv"
                ),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    rows = build_rows()
    fieldnames = list(rows[0])
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            delimiter="\t",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)
    print(
        json.dumps(
            {
                "output": str(output),
                "rows": len(rows),
                "controls": sum(
                    row["control_excluded"] == "yes" for row in rows
                ),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
