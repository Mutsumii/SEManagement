"""Render the member-6 test report and known-issue list from a release-gate payload."""

from __future__ import annotations

from .preflight import REQUIRED_NODE_MAJOR

OWNERS = {
    "contract-validator": "成员1 张钊",
    "fixed-tasks": "成员6 陈昊",
    "python-version": "成员1 张钊；当前运行环境也需要安装 3.11",
    "node-version": (
        f"成员1 张钊；当前运行环境也需要安装 Node.js {REQUIRED_NODE_MAJOR}"
    ),
    "backend-entry": "成员4 潘阔",
    "frontend-entry": "成员5 王健宇",
    "backend-requirements": "成员4 潘阔",
    "env-example": "成员1 张钊",
    "python-version-file": "成员1 张钊",
    "nvmrc": "成员1 张钊",
    "readme-runbook": "成员1 张钊",
    "knowledge-seed": "成员2 宁文洁",
    "health-endpoint": "成员4 潘阔",
    "basic-performance": "成员4 交付可访问 API 后，由成员6复测",
    "deployment-scripts": "成员6 陈昊",
    "BKR-01": "成员4 潘阔、成员3 林哈利",
    "BKR-02": "成员3 林哈利",
    "BKR-03": "成员3 林哈利",
    "BKR-04": "成员3 林哈利、成员4 潘阔",
    "BKR-05": "成员4 潘阔、成员3 林哈利",
    "BKR-06": "成员4 潘阔、成员3 林哈利",
    "BKR-07": "成员3 林哈利",
    "BKR-08": "成员3 林哈利",
    "BKR-09": "成员3 林哈利",
    "BKR-10": "成员3 林哈利",
    "BKR-11": "成员5 王健宇",
    "BKR-12": "成员1 张钊组织启动；缺入口的模块见 DEF-003 至 DEF-007",
}


def _rows(items: list[dict], columns: tuple[str, ...]) -> str:
    header = "| " + " | ".join(columns) + " |"
    rule = "| " + " | ".join("---" for _ in columns) + " |"
    body = []
    for item in items:
        cells = [str(item.get(column, "")).replace("\n", " ").replace("|", "/") for column in columns]
        body.append("| " + " | ".join(cells) + " |")
    return "\n".join([header, rule, *body])


def _pytest_section(pytest_summary: dict) -> str:
    if not pytest_summary.get("present"):
        return "本次没有传入 JUnit 结果。\n"
    lines = [
        f"- 收集用例：{pytest_summary.get('tests', 0)}",
        f"- PASS：{pytest_summary.get('passed', 0)}",
        f"- FAIL：{pytest_summary.get('failed', 0)}",
        f"- BLOCKED：{pytest_summary.get('blocked', 0)}",
        f"- 其他跳过：{pytest_summary.get('skipped', 0)}",
        "",
    ]
    failed = pytest_summary.get("failures") or []
    blocked = pytest_summary.get("blocked_cases") or []
    if failed:
        lines.append("失败用例：")
        lines.append("")
        for item in failed:
            lines.append(f"- `{item['classname']}::{item['name']}`：{item['message']}")
        lines.append("")
    if blocked:
        lines.append("阻塞用例：")
        lines.append("")
        for item in blocked:
            lines.append(f"- `{item['classname']}::{item['name']}`：{item['message']}")
        lines.append("")
    return "\n".join(lines)


def render_test_report(report: dict, pytest_summary: dict, commands: list[str]) -> str:
    env = report["environment"]
    verdict = "可以进入最终验收" if report["release_ready"] else "不能进入最终验收"
    command_lines = "\n".join(f"- `{item}`" for item in commands) or "- 未记录"
    checks = _rows(
        report["checks"],
        ("id", "defect_id", "severity", "status", "name", "actual"),
    )
    blockers = _rows(
        report["acceptance_blockers"],
        ("id", "defect_id", "status", "rule", "actual"),
    )
    records = []
    for item in report["checks"]:
        records.append(
            "\n".join(
                [
                    f"### {item['defect_id']} {item['name']}",
                    "",
                    f"- Test ID：{item['id']}",
                    f"- Build/Commit：{report['commit']}",
                    f"- Environment：{env['os']}；Python {env['python']}；Node {env['node']}",
                    f"- Input：{item['evidence']}",
                    f"- Expected：{item['expected']}",
                    f"- Actual：{item['actual']}",
                    f"- Evidence：{item['evidence']}",
                    f"- Status：{item['status']}",
                    f"- Defect ID：{item['defect_id'] if item['status'] != 'PASS' else '无'}",
                    f"- Tester：{report['tester']}",
                    f"- Time：{report['generated_at']}",
                ]
            )
        )
    return f"""# G02 系统测试报告

- 测试人：{report['tester']}
- 生成时间：{report['generated_at']}
- 被测提交：{report['commit']}
- 结论：**{verdict}**
- `release_ready`：{str(report['release_ready']).lower()}

本报告由 `scripts/redeploy_verify.py` 根据同一次门禁结果生成。状态只有 PASS、FAIL、BLOCKED。没有执行的端到端、性能和固定任务记为 BLOCKED，不记为通过。

## 环境

| 项 | 值 |
| --- | --- |
| 操作系统 | {env['os']} |
| Python | {env['python']} |
| Python 路径 | {env['python_executable']} |
| Node.js | {env['node']} |
| API | {env['api_base']} |

冻结基线是 Python 3.11.x 和 Node.js {REQUIRED_NODE_MAJOR}。测试工具可以在其他版本上检查契约和任务文件；这不表示运行环境已经满足基线。

## 执行命令

{command_lines}

## 门禁结果

{checks}

## 十二条验收阻塞项

{blockers}

判定规则本身由回归测试固定。规则测试通过，只说明检查器工作正常；产品侧用例没有执行时，上表保持 BLOCKED 或 FAIL。

## 自动化测试

{_pytest_section(pytest_summary)}
## 记录

{chr(10).join(record + chr(10) for record in records)}

## 发布判断

最终发布版需要门禁和十二条验收阻塞项全部为 PASS。当前结论是{verdict}。成员 6 不通过改写预期、预写成功回答或替其他模块补业务实现来改变这个结论。
"""


def render_known_issues(report: dict) -> str:
    open_items = [
        item
        for item in report["checks"] + report["acceptance_blockers"]
        if item["status"] != "PASS"
    ]
    if not open_items:
        body = "本次门禁没有未通过项。\n"
    else:
        table_items = []
        sections = []
        for item in open_items:
            name = item.get("name") or item.get("rule")
            owner = OWNERS.get(item["id"], "对应模块负责人修复；成员6复测")
            table_items.append(
                {
                    "defect_id": item["defect_id"],
                    "severity": item["severity"],
                    "status": item["status"],
                    "name": name,
                    "owner": owner,
                }
            )
            sections.append(
                "\n".join(
                    [
                        f"## {item['defect_id']} {name}",
                        "",
                        f"- 状态：{item['status']}",
                        f"- 级别：{item['severity']}",
                        f"- 处理人：{owner}",
                        f"- 预期：{item.get('expected', item.get('rule', ''))}",
                        f"- 实际：{item.get('actual', '')}",
                        f"- 证据：{item.get('evidence', '')}",
                        "- 复现：`python scripts/redeploy_verify.py`",
                        "- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。",
                    ]
                )
            )
        body = _rows(
            table_items,
            ("defect_id", "severity", "status", "name", "owner"),
        )
        body += "\n\n" + "\n\n".join(sections) + "\n"
    return f"""# 已知问题

本文件由 `python scripts/redeploy_verify.py` 在 {report['generated_at']} 生成。这里只列出该次结果中不是 PASS 的项。

{body}"""
