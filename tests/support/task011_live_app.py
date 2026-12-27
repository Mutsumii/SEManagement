"""Local full-stack TASK-011 probe: real FastAPI app, temp DB, scripted model.

Only the remote model service is replaced. The deployment collector factory,
registry, authorization, repository, HTTP and response assembly remain real.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _task012_html(values: list[tuple[int, str]]) -> str:
    rows = "".join(
        f"<tr><td>{value}<sup>{marker}</sup></td></tr>"
        for value, marker in values
    )
    return (
        "<html><head><title>Offline Task012</title></head><body>"
        "<p>UNREVIEWED_MARKER_TASK012_LIVE</p>"
        "<table><tr><th>Capacity GB (single device, decimal)</th></tr>"
        f"{rows}</table>"
        "<p id='footnote-1'>[1] Configuration: synthetic offline fixture</p>"
        "<p id='footnote-2'>[2] Configuration: synthetic offline fixture</p>"
        "<p id='footnote-3'>[3] Configuration: synthetic offline fixture</p>"
        "</body></html>"
    )


def build_state() -> tuple[tempfile.TemporaryDirectory, dict[str, Any]]:
    temp = tempfile.TemporaryDirectory(prefix="g02-task011-live-")
    root = Path(temp.name)
    db_path = root / "task011-live.db"
    os.environ["G02_DB_PATH"] = str(db_path)
    os.environ["RESEARCH_COLLECTION_ENABLED"] = "true"
    config_path = root / "collector.json"
    html_path = root / "offline.html"
    state: dict[str, Any] = {
        "scenario": 0,
        "tool_step": 0,
        "requests": [],
        "config_path": str(config_path),
        "html_path": str(html_path),
        "source_version": "offline-v1",
    }
    task012_mode = os.getenv("TASK012_LIVE_MODE") == "1"
    if task012_mode:
        html_path.write_text(
            _task012_html([(80, "1"), (96, "2"), (64, "3")]),
            encoding="utf-8",
        )
    else:
        html_path.write_text(
            "<html><head><title>Offline Task011</title></head><body>"
            "<p>UNREVIEWED_MARKER_TASK011_LIVE</p>"
            "<table><tr><th>Capacity GB (single device, decimal)</th></tr>"
            "<tr><td>64<sup>1</sup></td></tr></table>"
            "<p id='footnote-1'>[1] Evaluation engine: beta</p>"
            "</body></html>",
            encoding="utf-8",
        )
    config_path.write_text(
        json.dumps(
            {
                "enabled": True,
                "scope_id": "task011-browser-scope",
                "allowed_source_refs": ["watch-task011-live"],
                "offline_files": {"watch-task011-live": str(html_path)},
                "versions": {"watch-task011-live": "offline-v1"},
                "accessed_at": "2026-12-27T00:00:00Z",
                "max_actions": 4,
            }
        ),
        encoding="utf-8",
    )
    os.environ["RESEARCH_COLLECTION_CONFIG"] = str(config_path)
    os.environ["LLM_BASE_URL"] = "http://127.0.0.1:8101"
    os.environ["LLM_MODEL"] = "task011-local-script"
    os.environ["LLM_API_KEY"] = "local-only"

    from app.db.database import initialize
    from app.db.repositories import knowledge as repo
    from app.services import ingestion

    initialize(db_path)
    demo = {
        "dataset_version": "1.0",
        "entities": [
            {
                "entity_id": "product-demo-a",
                "entity_type": "product",
                "name": "Task011 Registered Device",
                "normalized_name": "task011 registered device",
                "aliases": [],
                "category": "GPU",
                "description": "GPU accelerator",
                "attributes": [
                    {
                        "attribute_id": "attr-task011-demo-memory",
                        "entity_id": "product-demo-a",
                        "key": "memory_capacity_gb",
                        "display_name": "显存容量",
                        "value": 80,
                        "normalized_value": 80,
                        "unit": "GB",
                        "comparison_key": "memory_capacity_gb",
                        "value_type": "number",
                        "evidence_ids": ["ev-task011-demo-memory"],
                    }
                ],
                "status": "pending_review",
                "version": 1,
                "created_at": "2026-12-27T00:00:00Z",
                "updated_at": "2026-12-27T00:00:00Z",
            }
        ],
        "sources": [
            {
                "source_id": "source-task011-demo",
                "title": "Task011 demo",
                "publisher": "test",
                "url": "https://example.invalid/task011-demo",
                "source_type": "other",
                "published_at": None,
                "accessed_at": "2026-12-27T00:00:00Z",
                "source_version": "demo-v1",
                "notes": None,
            }
        ],
        "evidence": [
            {
                "evidence_id": "ev-task011-demo-memory",
                "source_id": "source-task011-demo",
                "entity_id": "product-demo-a",
                "attribute_id": "attr-task011-demo-memory",
                "locator": "fixture#memory",
                "quote": "memory_capacity_gb=80 GB",
                "captured_at": "2026-12-27T00:00:00Z",
                "source_version": "demo-v1",
                "notes": None,
            }
        ],
    }
    preview = repo.preview(demo, db_path)
    repo.commit_import(preview["preview_id"], "task011", db_path)
    repo.publish("product-demo-a", "task011", "demo", db_path)
    ingestion.upsert_watch(
        {
            "watch_id": "watch-task011-live",
            "name": "Task011 Offline Source",
            "source_type": "manual_upload",
            "access_mode": "manual",
            "candidate_entity_type": "product",
        }
    )
    run_id = "technology-task011-run"
    specs = [
        ("success_count_a", "attr-task011-a", "ev-task011-a", 90, None),
        ("success_count_b", "attr-task011-b", "ev-task011-b", 85, None),
        ("total_requests", "attr-task011-population", "ev-task011-population", 100, None),
        ("window_duration_seconds", "attr-task011-duration", "ev-task011-duration", 10, "s"),
        ("joint_successes", "attr-task011-joint", "ev-task011-joint", 82, None),
    ]
    attrs = []
    evidence = []
    common_context = {
        "run_id": "run-task011",
        "population_id": "population-task011",
        "window_id": "window-task011",
        "success_definition": "all-thresholds",
        "dedup_rule": "request-id",
    }
    for key, attr_id, ev_id, value, unit in specs:
        context = dict(common_context)
        if key == "success_count_a":
            context["threshold_id"] = "latency-and-quality-a"
            context["threshold_meaning"] = "门槛A：请求时延与交付质量同时达标"
        elif key == "success_count_b":
            context["threshold_id"] = "latency-and-quality-b"
            context["threshold_meaning"] = "门槛B：吞吐门槛与质量门槛同时达标"
        elif key == "joint_successes":
            context["thresholds"] = "latency-and-quality-a,latency-and-quality-b"
        attrs.append(
            {
                "attribute_id": attr_id,
                "entity_id": run_id,
                "key": key,
                "display_name": key,
                "value": value,
                "normalized_value": value,
                "unit": unit,
                "comparison_key": key,
                "value_type": "number",
                "evidence_ids": [ev_id],
                "notes": json.dumps(context, ensure_ascii=False),
            }
        )
        evidence.append(
            {
                "evidence_id": ev_id,
                "source_id": "source-task011-run",
                "entity_id": run_id,
                "attribute_id": attr_id,
                "locator": f"run#{key}",
                "quote": f"{key}={value}",
                "captured_at": "2026-12-27T00:00:00Z",
                "source_version": "run-v1",
                "notes": None,
            }
        )
    run_data = {
        "dataset_version": "1.0",
        "entities": [
            {
                "entity_id": run_id,
                "entity_type": "technology",
                "name": "Task011 Goodput Run",
                "normalized_name": "task011 goodput run",
                "aliases": [],
                "category": "评测运行",
                "description": "benchmark run",
                "attributes": attrs,
                "status": "pending_review",
                "version": 1,
                "created_at": "2026-12-27T00:00:00Z",
                "updated_at": "2026-12-27T00:00:00Z",
            }
        ],
        "sources": [
            {
                "source_id": "source-task011-run",
                "title": "Task011 Goodput Run",
                "publisher": "test",
                "url": "https://example.invalid/task011-run",
                "source_type": "other",
                "published_at": None,
                "accessed_at": "2026-12-27T00:00:00Z",
                "source_version": "run-v1",
                "notes": None,
            }
        ],
        "evidence": evidence,
    }
    preview = repo.preview(run_data, db_path)
    repo.commit_import(preview["preview_id"], "task011", db_path)
    repo.publish(run_id, "task011", "run", db_path)
    return temp, state


class ScriptedModel:
    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self.task012_mode = os.getenv("TASK012_LIVE_MODE") == "1"
        self._last_role = ""

    def _current(self) -> dict[str, Any]:
        if not self.state["requests"]:
            self.state["requests"].append(
                {"number": 0, "query": "", "roles": {}, "actions": {}, "status": "open"}
            )
        return self.state["requests"][-1]

    def record_response(self, response: dict[str, Any]) -> None:
        request = self._current()
        if self._last_role in {"planner", "synthesis"}:
            action = self._last_role
        elif self._last_role == "collector":
            action = str(response.get("action") or "unknown")
        elif response.get("action") == "call_tool":
            action = f"tool:{response.get('tool_name')}"
        elif response.get("action") == "calculate":
            action = f"calculate:{response.get('operation')}"
        else:
            action = str(response.get("action") or "unknown")
        actions = request["actions"]
        actions[action] = int(actions.get(action) or 0) + 1
        if self._last_role == "synthesis":
            request["status"] = "delivered"

    def respond(self, system_prompt: str, payload: dict) -> dict:
        from app.agent.prompts import (
            PLANNER_SYSTEM_PROMPT,
            SYNTHESIS_SYSTEM_PROMPT,
            TOOL_STEP_SYSTEM_PROMPT,
        )
        from app.services.material_collection import COLLECTOR_SYSTEM_PROMPT

        role = (
            "planner"
            if system_prompt == PLANNER_SYSTEM_PROMPT
            else "tool"
            if system_prompt == TOOL_STEP_SYSTEM_PROMPT
            else "collector"
            if system_prompt == COLLECTOR_SYSTEM_PROMPT
            else "synthesis"
        )
        if role == "planner":
            self.state["scenario"] += 1
            self.state["tool_step"] = 0
            self.state["requests"].append(
                {
                    "number": self.state["scenario"],
                    "query": str(payload.get("query") or ""),
                    "roles": {},
                    "actions": {},
                    "status": "open",
                }
            )
        request = self._current()
        request["roles"][role] = int(request["roles"].get(role) or 0) + 1
        self._last_role = role
        print(
            f"TASK011_MODEL role={role} scenario={self.state['scenario']} "
            f"tool_step={self.state['tool_step']}",
            flush=True,
        )

        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["task011"],
                "target_entity_types": ["product", "technology"],
                "dimensions": [],
                "plan": [{"step_id": "plan-1", "description": "完成本轮任务"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.state["tool_step"] += 1
            step = self.state["tool_step"]
            scenario = self.state["scenario"]
            if self.task012_mode and scenario in {1, 2}:
                if step == 1:
                    return {
                        "action": "call_tool",
                        "tool_name": "get_entity",
                        "arguments": {"entity_id": "product-demo-a"},
                        "input_summary": "核实已发布设备",
                    }
                if step == 2:
                    return {
                        "action": "request_material",
                        "need": "缺少公开的单设备容量规范",
                    }
                return {"action": "finish", "reason": "补证或幂等重试完成"}
            if self.task012_mode and scenario == 4:
                if step == 1:
                    return {
                        "action": "call_tool",
                        "tool_name": "get_entity",
                        "arguments": {
                            "entity_id": "product-task011-collected-device-a"
                        },
                        "input_summary": "读取旧版本设备甲",
                    }
                if step == 2:
                    return {
                        "action": "request_material",
                        "need": "同一来源已有新版本，需形成新候选",
                    }
                return {"action": "finish", "reason": "新版本补证完成"}
            if self.task012_mode and scenario in {3, 5, 6, 7}:
                entity_a = "product-task011-collected-device-a"
                entity_b = "product-task011-collected-device-b"
                observations = payload.get("tool_observations") or []
                entity_payloads = {
                    item.get("data", {}).get("entity_id"): item.get("data", {})
                    for item in observations
                    if item.get("tool_name") == "get_entity"
                    and item.get("ok")
                }
                if step == 1:
                    return {
                        "action": "call_tool",
                        "tool_name": "get_entity",
                        "arguments": {"entity_id": entity_a},
                        "input_summary": "读取同一报告设备甲",
                    }
                if step == 2:
                    return {
                        "action": "call_tool",
                        "tool_name": "get_entity",
                        "arguments": {"entity_id": entity_b},
                        "input_summary": "读取同一报告设备乙",
                    }
                if step == 3:
                    evidence_ids = [
                        evidence_id
                        for entity in (entity_a, entity_b)
                        for attribute in entity_payloads.get(entity, {}).get(
                            "attributes", []
                        )
                        for evidence_id in attribute.get("evidence_ids", [])
                    ]
                    return {
                        "action": "call_tool",
                        "tool_name": "get_evidence",
                        "arguments": {"evidence_ids": list(dict.fromkeys(evidence_ids))},
                        "input_summary": "核实同一报告证据",
                    }
                if step == 4:
                    attr_a = entity_payloads[entity_a]["attributes"][0]["attribute_id"]
                    attr_b = entity_payloads[entity_b]["attributes"][0]["attribute_id"]
                    return {
                        "action": "calculate",
                        "operation": "difference",
                        "operands": {
                            "left": f"obs:{entity_b}:{attr_b}",
                            "right": f"obs:{entity_a}:{attr_a}",
                        },
                    }
                return {"action": "finish", "reason": "同源差值计算完成"}
            if self.task012_mode and scenario >= 8:
                if step == 1:
                    return {
                        "action": "call_tool",
                        "tool_name": "get_entity",
                        "arguments": {
                            "entity_id": "product-task011-collected-device-a"
                        },
                        "input_summary": "撤回后核实独立设备甲",
                    }
                if step == 2:
                    return {
                        "action": "calculate",
                        "operation": "difference",
                        "operands": {
                            "left": "obs:product-task011-collected-device-b:stale",
                            "right": "obs:product-task011-collected-device-a:attr-task011-collected-device-a-memory-capacity-gb",
                        },
                    }
                return {"action": "finish", "reason": "失效依赖已拒算"}
            if scenario == 1:
                if step == 1:
                    return {
                        "action": "call_tool",
                        "tool_name": "get_entity",
                        "arguments": {"entity_id": "product-demo-a"},
                        "input_summary": "核实已发布设备",
                    }
                if step == 2:
                    return {
                        "action": "request_material",
                        "need": "缺少公开的单设备容量规范",
                    }
                return {"action": "finish", "reason": "补证请求已提交"}
            entity = "technology-task011-run"
            if step == 1:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": entity},
                    "input_summary": "读取运行观察",
                }
            if step == 2:
                return {
                    "action": "call_tool",
                    "tool_name": "get_evidence",
                    "arguments": {
                        "evidence_ids": [
                            "ev-task011-a",
                            "ev-task011-b",
                            "ev-task011-population",
                            "ev-task011-duration",
                            "ev-task011-joint",
                        ]
                    },
                    "input_summary": "核实运行证据",
                }
            if step == 3:
                return {
                    "action": "calculate",
                    "operation": "goodput_v1",
                    "operands": {
                        "a": f"obs:{entity}:attr-task011-a",
                        "b": f"obs:{entity}:attr-task011-b",
                        "population": f"obs:{entity}:attr-task011-population",
                        "duration_seconds": f"obs:{entity}:attr-task011-duration",
                    },
                }
            if step == 4:
                return {
                    "action": "calculate",
                    "operation": "goodput_v1",
                    "operands": {
                        "joint_successes": f"obs:{entity}:attr-task011-joint",
                        "duration_seconds": f"obs:{entity}:attr-task011-duration",
                    },
                }
            return {"action": "finish", "reason": "计算完成"}
        if system_prompt == COLLECTOR_SYSTEM_PROMPT:
            observations = payload["observations"]
            if not observations:
                return {"action": "find_material", "query": "capacity"}
            if len(observations) == 1:
                return {
                    "action": "capture_material",
                    "source_ref": payload["authorized_sources"][0]["source_ref"],
                }
            if len(observations) == 2:
                return {
                    "action": "inspect_material",
                    "snapshot_ref": observations[-1]["result"]["snapshot_ref"],
                }
            if len(observations) == 3:
                cells = [
                    item
                    for item in observations[-1]["result"]["items"]
                    if item["kind"] == "cell"
                ]
                if self.task012_mode and self.state.get("source_version") == "offline-v2":
                    cell = cells[1]
                    claims = [
                        {
                            "entity_name": "Task011 Collected Device B",
                            "entity_type": "product",
                            "metric_id": "device_memory",
                            "attribute_key": "memory_capacity_gb",
                            "value": 84,
                            "unit": "GB",
                            "scope": "single_device",
                            "primary_locator": cell["locator"],
                            "context_locators": cell["footnote_locators"],
                        }
                    ]
                elif self.task012_mode:
                    claims = [
                        {
                            "entity_name": name,
                            "entity_type": "product",
                            "metric_id": "device_memory",
                            "attribute_key": "memory_capacity_gb",
                            "value": value,
                            "unit": "GB",
                            "scope": "single_device",
                            "primary_locator": cells[index]["locator"],
                            "context_locators": cells[index]["footnote_locators"],
                        }
                        for index, (name, value) in enumerate(
                            (
                                ("Task011 Collected Device A", 80),
                                ("Task011 Collected Device B", 96),
                                ("Task011 Collected Device C", 64),
                            )
                        )
                    ]
                else:
                    cell = cells[0]
                    claims = [
                        {
                            "entity_name": "Task011 Collected Device",
                            "entity_type": "product",
                            "metric_id": "device_memory",
                            "attribute_key": "memory_capacity_gb",
                            "value": 64,
                            "unit": "GB",
                            "scope": "single_device",
                            "primary_locator": cell["locator"],
                            "context_locators": cell["footnote_locators"],
                        }
                    ]
                return {
                    "action": "submit_candidate",
                    "snapshot_ref": observations[-1]["result"]["snapshot_ref"],
                    "claims": claims,
                }
            return {"action": "finish", "reason": "候选已提交"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            scenario = self.state["scenario"]
            if self.task012_mode and scenario == 1:
                return {
                    "summary": "仅形成待审候选，未审核值不进入研究结论。",
                    "sections": [],
                    "additional_missing_information": [],
                    "additional_warnings": [],
                }
            if self.task012_mode and scenario == 2:
                return {
                    "summary": "同一内容重试已完成，未形成新增候选。",
                    "sections": [],
                    "additional_missing_information": [],
                    "additional_warnings": [],
                }
            if self.task012_mode and scenario == 4:
                return {
                    "summary": "新来源版本已形成待审候选，发布前不改变当前结论。",
                    "sections": [],
                    "additional_missing_information": [],
                    "additional_warnings": [],
                }
            if self.task012_mode and scenario in {3, 5, 6}:
                return {
                    "summary": "WRONG: 99 GB difference and maximum production capacity",
                    "sections": [
                        {
                            "title": "WRONG",
                            "content": "WRONG_TEXT_SHOULD_NOT_SURVIVE",
                            "citation_ids": [],
                        }
                    ],
                }
            if self.task012_mode and scenario == 7:
                from app.services.maintenance import archive_entities

                archive_entities(
                    ["product-task011-collected-device-b"],
                    actor="task012-delivery-race",
                    note="withdraw B after calculation and before delivery",
                )
                return {
                    "summary": "WRONG: 4 GB remains maximum production capacity",
                    "sections": [
                        {
                            "title": "WRONG",
                            "content": "STALE_DIFFERENCE_MUST_NOT_SURVIVE",
                            "citation_ids": [],
                        }
                    ],
                }
            if self.task012_mode and scenario >= 8:
                return {
                    "summary": "WRONG: 4 GB remains valid after withdrawal",
                    "sections": [
                        {
                            "title": "WRONG",
                            "content": "STALE_DIFFERENCE_MUST_NOT_SURVIVE",
                            "citation_ids": [],
                        }
                    ],
                }
            if scenario == 1:
                return {
                    "summary": "当前只依据已发布资料回答。",
                    "sections": [],
                    "additional_missing_information": [],
                    "additional_warnings": [],
                }
            return {
                "summary": "WRONG: 99 request/s maximum capacity",
                "sections": [
                    {
                        "title": "WRONG",
                        "content": "WRONG_TEXT_SHOULD_NOT_SURVIVE",
                        "citation_ids": [],
                    }
                ],
            }
        raise ValueError("Unknown role")


def _trace_payload(state: dict[str, Any]) -> dict[str, Any]:
    from app.db.database import connect

    tables = (
        "document_snapshots",
        "knowledge_candidates",
        "entities",
        "sources",
        "evidence",
        "published_snapshots",
        "entity_history",
        "review_log",
        "material_action_receipts",
        "research_sessions",
        "research_result_bindings",
    )
    counts: dict[str, int] = {}
    candidates: dict[str, int] = {}
    with connect() as conn:
        for table in tables:
            counts[table] = int(
                conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            )
        for row in conn.execute(
            "SELECT review_status,COUNT(*) AS count "
            "FROM knowledge_candidates GROUP BY review_status"
        ):
            candidates[row["review_status"]] = int(row["count"])
    return {
        "requests": state["requests"],
        "counts": counts,
        "candidate_statuses": candidates,
        "source_version": state.get("source_version"),
    }


def start_model_server(state: dict[str, Any]) -> ThreadingHTTPServer:
    model = ScriptedModel(state)

    class Handler(BaseHTTPRequestHandler):
        def _json_response(self, payload: dict[str, Any]) -> None:
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            if self.path == "/trace":
                self._json_response(_trace_payload(state))
                return
            self.send_error(404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path == "/withdraw":
                from app.services.maintenance import archive_entities

                archived = archive_entities(
                    [str(body.get("entity_id") or "")],
                    actor="task012-local-maintenance",
                    note="withdraw dependent evidence in isolated fixture",
                )
                self._json_response({"archived": archived})
                return
            if self.path == "/source":
                version = str(body.get("version") or "offline-v2")
                config_path = Path(str(state["config_path"]))
                config = json.loads(config_path.read_text(encoding="utf-8"))
                watch_id = "watch-task011-live"
                Path(str(state["html_path"])).write_text(
                    _task012_html([(80, "1"), (84, "2"), (64, "3")]),
                    encoding="utf-8",
                )
                config.setdefault("versions", {})[watch_id] = version
                config.setdefault("offline_files", {})[watch_id] = str(
                    state["html_path"]
                )
                config_path.write_text(
                    json.dumps(config, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                state["source_version"] = version
                self._json_response({"source_version": version})
                return
            messages = body.get("messages") or []
            response = model.respond(
                messages[0]["content"],
                json.loads(messages[1]["content"]),
            )
            model.record_response(response)
            self._json_response(
                {
                    "id": "task011-local",
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(response, ensure_ascii=False),
                            },
                            "finish_reason": "stop",
                        }
                    ],
                }
            )

        def log_message(self, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 8101), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main() -> None:
    temp, state = build_state()
    model_server = start_model_server(state)
    try:
        import uvicorn
        from app.main import app
        from app.services.collector_config import build_deployment_collector_factory

        print(
            f"TASK011_LIVE collector_enabled={callable(build_deployment_collector_factory())}",
            flush=True,
        )

        uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
    finally:
        model_server.shutdown()
        temp.cleanup()


if __name__ == "__main__":
    main()
