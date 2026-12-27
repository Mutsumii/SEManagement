"""TASK-011 normal application entry, collector authority and calculation delivery."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_TESTS_ROOT = Path(__file__).resolve().parent
for _path in (_BACKEND_ROOT, _TESTS_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)
from app.agent.schemas import AgentRequest
from app.agent.service import OpenAICompatibleModelClient, AgentService
from app.db.database import connect, initialize
from app.db.repositories import knowledge as repo
from app.main import app
from app.services import ingestion
from app.services.collector_config import build_deployment_collector_factory
from app.services.material_collection import COLLECTOR_SYSTEM_PROMPT


def _demo_dataset() -> dict:
    return {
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
                        "notes": "scope=single_device; definition=decimal",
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


class _CollectionModel:
    def __init__(self) -> None:
        self.tool_prompts: list[tuple[str, str]] = []
        self.collector_prompts: list[str] = []
        self.synthesis_prompts: list[str] = []
        self.tool_step = 0

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, user_prompt: str, **_kwargs):
        payload = json.loads(user_prompt)
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["registered device"],
                "target_entity_types": ["product"],
                "dimensions": [],
                "plan": [{"step_id": "plan-1", "description": "核实资料缺口"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.tool_prompts.append((system_prompt, user_prompt))
            self.tool_step += 1
            if self.tool_step == 1:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-demo-a"},
                    "input_summary": "核实已发布设备",
                }
            if self.tool_step == 2:
                return {
                    "action": "request_material",
                    "need": "缺少公开的单设备容量规范，决定能否比较",
                }
            return {"action": "finish", "reason": "研究阶段结束"}
        if system_prompt == COLLECTOR_SYSTEM_PROMPT:
            self.collector_prompts.append(user_prompt)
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
                items = observations[-1]["result"]["items"]
                cell = next(item for item in items if item["kind"] == "cell")
                return {
                    "action": "submit_candidate",
                    "snapshot_ref": observations[-1]["result"]["snapshot_ref"],
                    "claims": [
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
                    ],
                }
            return {"action": "finish", "reason": "候选已提交"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            self.synthesis_prompts.append(user_prompt)
            return {
                "summary": "当前只依据已发布资料回答；补证仅为办理状态。",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise AssertionError("Unknown model stage")


def _setup_collector(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    enabled: bool,
) -> tuple[_CollectionModel, Path]:
    db_path = tmp_path / "task011-collector.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    initialize(db_path)
    preview = repo.preview(_demo_dataset(), db_path)
    repo.commit_import(preview["preview_id"], "task011", db_path)
    repo.publish("product-demo-a", "task011", "fixture", db_path)
    watch = ingestion.upsert_watch(
        {
            "watch_id": "watch-task011-offline",
            "name": "Task011 Offline Source",
            "source_type": "manual_upload",
            "access_mode": "manual",
            "candidate_entity_type": "product",
        }
    )
    html = (
        "<html><head><title>Offline Task011</title></head><body>"
        "<p>UNREVIEWED_MARKER_TASK011</p>"
        "<table><tr><th>Capacity GB (single device, decimal)</th></tr>"
        "<tr><td>64<sup>1</sup></td></tr></table>"
        "<p id='footnote-1'>[1] Evaluation engine: beta</p>"
        "</body></html>"
    )
    fixture = tmp_path / "offline-task011.html"
    fixture.write_text(html, encoding="utf-8")
    config = tmp_path / "collector.json"
    config.write_text(
        json.dumps(
            {
                "enabled": True,
                "scope_id": "task011-scope",
                "allowed_source_refs": [watch["watch_id"]],
                "offline_files": {watch["watch_id"]: str(fixture)},
                "versions": {watch["watch_id"]: "offline-v1"},
                "accessed_at": "2026-12-27T00:00:00Z",
                "max_actions": 4,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv(
        "RESEARCH_COLLECTION_ENABLED", "true" if enabled else "false"
    )
    monkeypatch.setenv("RESEARCH_COLLECTION_CONFIG", str(config))
    model = _CollectionModel()
    monkeypatch.setattr(
        "app.agent.service.OpenAICompatibleModelClient",
        lambda _config: model,
    )
    if hasattr(app.state, "research_service"):
        del app.state.research_service
    return model, config


@pytest.mark.parametrize("enabled", [False, True])
def test_normal_http_entry_respects_deployment_grant(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
) -> None:
    model, _config = _setup_collector(tmp_path, monkeypatch, enabled=enabled)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/research/run",
            json={"query": "还缺什么公开材料才能判断？", "conversation_history": []},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    with connect() as conn:
        pending = conn.execute(
            "SELECT COUNT(*) FROM knowledge_candidates WHERE review_status='pending'"
        ).fetchone()[0]
        published_collected = conn.execute(
            "SELECT COUNT(*) FROM entities WHERE entity_id='product-task011-collected-device' "
            "AND status='published'"
        ).fetchone()[0]
    if enabled:
        assert pending >= 1
        assert any("待审候选" in warning for warning in body["warnings"])
        assert model.collector_prompts
        assert any("request_material" in prompt for _, prompt in model.tool_prompts)
        assert any("UNREVIEWED_MARKER_TASK011" in prompt for prompt in model.collector_prompts)
        assert all(
            "UNREVIEWED_MARKER_TASK011" not in prompt
            for _, prompt in model.tool_prompts
        )
    else:
        assert pending == 0
        assert model.collector_prompts == []
        assert all(
            "request_material" not in prompt
            and "request_material" not in system_prompt
            for system_prompt, prompt in model.tool_prompts[:2]
        )
    assert published_collected == 0
    assert "UNREVIEWED_MARKER_TASK011" not in response.text


def _goodput_dataset() -> dict:
    entity_id = "technology-task011-run"
    specs = [
        ("success_count_a", "attr-task011-a", "ev-task011-a", 90, None),
        ("success_count_b", "attr-task011-b", "ev-task011-b", 85, None),
        ("total_requests", "attr-task011-population", "ev-task011-population", 100, None),
        ("window_duration_seconds", "attr-task011-duration", "ev-task011-duration", 10, "s"),
        ("joint_successes", "attr-task011-joint", "ev-task011-joint", 82, None),
    ]
    attributes = []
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
        attributes.append(
            {
                "attribute_id": attr_id,
                "entity_id": entity_id,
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
                "entity_id": entity_id,
                "attribute_id": attr_id,
                "locator": f"run#{key}",
                "quote": f"{key}={value}",
                "captured_at": "2026-12-27T00:00:00Z",
                "source_version": "run-v1",
                "notes": None,
            }
        )
    return {
        "dataset_version": "1.0",
        "entities": [
            {
                "entity_id": entity_id,
                "entity_type": "technology",
                "name": "Task011 Goodput Run",
                "normalized_name": "task011 goodput run",
                "aliases": [],
                "category": "评测运行",
                "description": "benchmark run",
                "attributes": attributes,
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


class _CalculationModel:
    def __init__(self) -> None:
        self.tool_step = 0
        self.synthesis_prompt = ""

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, user_prompt: str, **_kwargs):
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["goodput run"],
                "target_entity_types": ["technology"],
                "dimensions": [],
                "plan": [{"step_id": "plan-1", "description": "计算同窗联合达标率"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.tool_step += 1
            entity_id = "technology-task011-run"
            if self.tool_step == 1:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": entity_id},
                    "input_summary": "读取运行观察",
                }
            if self.tool_step == 2:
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
            if self.tool_step == 3:
                return {
                    "action": "calculate",
                    "operation": "goodput_v1",
                    "operands": {
                        "a": f"obs:{entity_id}:attr-task011-a",
                        "b": f"obs:{entity_id}:attr-task011-b",
                        "population": f"obs:{entity_id}:attr-task011-population",
                        "duration_seconds": f"obs:{entity_id}:attr-task011-duration",
                    },
                }
            if self.tool_step == 4:
                return {
                    "action": "calculate",
                    "operation": "goodput_v1",
                    "operands": {
                        "joint_successes": f"obs:{entity_id}:attr-task011-joint",
                        "duration_seconds": f"obs:{entity_id}:attr-task011-duration",
                    },
                }
            return {"action": "finish", "reason": "计算完成"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            self.synthesis_prompt = user_prompt
            return {
                "summary": "WRONG: 99 request/s is maximum production capacity.",
                "sections": [
                    {
                        "title": "WRONG",
                        "content": "WRONG_TEXT_SHOULD_NOT_SURVIVE",
                        "citation_ids": [],
                    }
                ],
            }
        raise AssertionError("Unexpected stage")


def test_goodput_governance_to_normal_http_and_deterministic_delivery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "task011-calc.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    monkeypatch.delenv("RESEARCH_COLLECTION_ENABLED", raising=False)
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    model = _CalculationModel()
    monkeypatch.setattr(
        "app.agent.service.OpenAICompatibleModelClient",
        lambda _config: model,
    )
    if hasattr(app.state, "research_service"):
        del app.state.research_service

    with TestClient(app) as client:
        preview = client.post(
            "/api/v1/admin/import/preview",
            json={"dataset": _goodput_dataset()},
        ).json()["data"]
        assert preview["valid"] is True
        client.post(
            "/api/v1/admin/import/commit",
            json={"preview_id": preview["preview_id"], "confirmed_by": "task011"},
        )
        publish = client.post(
            "/api/v1/admin/entities/technology-task011-run/publish",
            json={"reviewed_by": "task011", "review_note": "synthetic accepted run"},
        )
        assert publish.status_code == 200
        response = client.post(
            "/api/v1/research/run",
            json={
                "query": (
                    "这次实际达标速率是多少，能证明达到最大容量吗？"
                    "另说明两项门槛的含义。"
                ),
                "conversation_history": [],
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert "goodput_v1 = 8.2 request/s" in body["summary"]
    assert "仅凭边际计数可推得界限 7.5–8.5 request/s" in body["summary"]
    assert "WRONG" not in json.dumps(body, ensure_ascii=False)
    assert "WRONG_TEXT_SHOULD_NOT_SURVIVE" not in json.dumps(body, ensure_ascii=False)
    combined_sections = "\n".join(item["content"] for item in body["sections"])
    assert "joint_successes / duration_seconds" in combined_sections
    assert "max(0, a+b-N)/dt .. min(a,b)/dt" in combined_sections
    assert "g02-calc-v1" in combined_sections
    assert "不代表最大可承载到达率" in combined_sections
    assert "门槛A：请求时延与交付质量同时达标" in combined_sections
    assert "门槛B：吞吐门槛与质量门槛同时达标" in combined_sections
    assert "未提供独立机器可读计算对象" in combined_sections
    assert body["citations"]


def test_deployment_collector_requires_config_and_registered_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "authority.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    initialize(db_path)
    ingestion.upsert_watch(
        {
            "watch_id": "registered-but-not-granted",
            "name": "Registered",
            "source_type": "manual_upload",
            "access_mode": "manual",
        }
    )
    monkeypatch.setenv("RESEARCH_COLLECTION_ENABLED", "false")
    assert build_deployment_collector_factory() is None

    config = tmp_path / "collector.json"
    config.write_text(
        json.dumps(
            {
                "enabled": True,
                "scope_id": "scope",
                "allowed_source_refs": ["not-registered"],
                "max_actions": 4,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("RESEARCH_COLLECTION_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_COLLECTION_CONFIG", str(config))
    assert build_deployment_collector_factory() is None

    config.write_text(
        json.dumps(
            {
                "enabled": True,
                "scope_id": "scope",
                "allowed_source_refs": ["registered-but-not-granted"],
                "max_actions": 2,
            }
        ),
        encoding="utf-8",
    )
    assert callable(build_deployment_collector_factory())
