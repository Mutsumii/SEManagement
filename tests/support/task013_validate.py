"""Isolated S0/S1 material-coverage validation for TASK-013.

No network, formal database, or real model is used. The collector model is a
local script that selects an exact paragraph from an existing official HTML
snapshot. It proves the engineering/material path, not autonomous model skill.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

SNAPSHOT = (
    ROOT
    / "data"
    / "imports"
    / "snapshots"
    / "doc_35504dea6c61d3ef045b.html"
)
SEED = ROOT / "data" / "seed" / "poc" / "midterm-poc-dataset.json"
WATCH_ID = "task013-nvidia-dynamo-doc"
SOURCE_REF = "nvidia-dynamo-doc"


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _snapshot_metadata(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", errors="replace")
    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', text)
    version = re.search(r"Latest \(([^)]+)\)", text)
    revision = re.search(
        r'<meta name="fern-docs-build" content="([^"]+)"', text
    )
    modified = re.search(r'"dateModified":"([^"]+)"', text)
    build = {}
    if revision:
        try:
            build = json.loads(
                revision.group(1)
                .replace("&quot;", '"')
                .replace("&amp;", "&")
            )
        except json.JSONDecodeError:
            build = {}
    return {
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "canonical": canonical.group(1) if canonical else None,
        "page_version": version.group(1) if version else None,
        "build_version": build.get("version"),
        "build_revision": build.get("revision"),
        "date_modified": modified.group(1) if modified else None,
    }


def _publish_seed(db_path: Path) -> dict[str, Any]:
    os.environ["G02_DB_PATH"] = str(db_path)
    from app.db.database import initialize
    from app.db.repositories import knowledge as repo

    initialize(db_path)
    dataset = json.loads(SEED.read_text(encoding="utf-8"))
    preview = repo.preview(dataset, db_path)
    if not preview["valid"]:
        raise RuntimeError(f"Seed preview failed: {preview['errors']}")
    repo.commit_import(preview["preview_id"], "task013-s0", db_path)
    for entity in dataset["entities"]:
        repo.publish(
            entity["entity_id"],
            "task013-s0",
            "isolated S0 seed publication",
            db_path,
        )
    return {
        "entities": len(dataset["entities"]),
        "sources": len(dataset["sources"]),
        "evidence": len(dataset["evidence"]),
    }


def _tool_profile(db_path: Path) -> dict[str, Any]:
    os.environ["G02_DB_PATH"] = str(db_path)
    from app.db.database import connect
    from app.db.repositories import knowledge as repo
    from app.tools.registry import create_registry

    registry = create_registry()
    dynamo = registry.call(
        "search_knowledge",
        {
            "query": "NVIDIA Dynamo",
            "entity_types": ["technology"],
            "limit": 10,
        },
    )
    dynamo_get = registry.call(
        "get_entity", {"entity_id": "technology-nvidia-dynamo"}
    )
    cuda = registry.call(
        "search_knowledge",
        {"query": "CUDA", "entity_types": ["technology"], "limit": 10},
    )
    unknown = registry.call(
        "search_knowledge",
        {
            "query": "G02-UNKNOWN-GPU-ZX9",
            "entity_types": ["product"],
            "limit": 10,
        },
    )
    with connect() as conn:
        entities = [repo.entity(conn, row["entity_id"]) for row in (
            conn.execute("SELECT entity_id FROM entities ORDER BY entity_id")
        )]
    entities = [entity for entity in entities if entity is not None]
    products = [
        entity for entity in entities if entity["entity_type"] == "product"
    ]
    technologies = [
        entity for entity in entities if entity["entity_type"] == "technology"
    ]

    def attribute_counts(group: list[dict[str, Any]]) -> dict[str, int]:
        keys = (
            "memory_capacity_gb",
            "memory_bandwidth_tb_s",
            "power_consumption_w",
            "interconnect",
            "compute_precision",
            "software_ecosystem",
        )
        return {
            key: sum(
                any(attribute["key"] == key for attribute in entity["attributes"])
                for entity in group
            )
            for key in keys
        }

    cuda_entities = cuda.data.get("items", []) if cuda.ok else []
    cuda_detail = (
        registry.call(
            "get_entity", {"entity_id": cuda_entities[0]["entity_id"]}
        ).data
        if cuda_entities
        else None
    )
    conflicting_attributes = []
    for entity in entities:
        seen: dict[str, list[Any]] = {}
        for attribute in entity["attributes"]:
            seen.setdefault(attribute["key"], []).append(attribute.get("value"))
        for key, values in seen.items():
            if len(values) > 1:
                conflicting_attributes.append(
                    {
                        "entity_id": entity["entity_id"],
                        "key": key,
                        "values": values,
                    }
                )
    bandwidth_units = sorted(
        {
            str(attribute.get("unit"))
            for entity in products
            for attribute in entity["attributes"]
            if attribute["key"] == "memory_bandwidth_tb_s"
        }
    )
    dynamo_items = dynamo.data.get("items", []) if dynamo.ok else []
    return {
        "published_entities": len(entities),
        "product_count": len(products),
        "technology_count": len(technologies),
        "product_attribute_counts": attribute_counts(products),
        "technology_attribute_counts": attribute_counts(technologies),
        "products_missing_memory": sum(
            not any(
                attribute["key"] == "memory_capacity_gb"
                for attribute in entity["attributes"]
            )
            for entity in products
        ),
        "memory_bandwidth_units": bandwidth_units,
        "same_entity_duplicate_attribute_keys": conflicting_attributes,
        "product_demo_a_published": any(
            entity["entity_id"] == "product-demo-a" for entity in entities
        ),
        "product_demo_b_published": any(
            entity["entity_id"] == "product-demo-b" for entity in entities
        ),
        "dynamo_search_matches": [
            {
                "entity_id": item.get("entity_id"),
                "matched_by": item.get("matched_by"),
            }
            for item in dynamo_items
        ],
        "dynamo_direct_search_ids": [
            item["entity_id"]
            for item in dynamo_items
            if item.get("matched_by") in {"name", "alias"}
        ],
        "dynamo_search_warnings": list(dynamo.warnings),
        "dynamo_get_entity_ok": dynamo_get.ok,
        "dynamo_get_entity_error": (
            dynamo_get.error.code if dynamo_get.error else None
        ),
        "cuda_ids": [item["entity_id"] for item in cuda_entities],
        "cuda_attribute_keys": (
            [item["key"] for item in cuda_detail.get("attributes", [])]
            if cuda_detail
            else []
        ),
        "unknown_search_count": (
            len(unknown.data.get("items", [])) if unknown.ok else None
        ),
        "cuda_entity": cuda_detail,
    }


class _CollectorModel:
    def __init__(self) -> None:
        self.role_counts: Counter[str] = Counter()
        self.tool_step = 0
        self.collector_step = 0
        self.claim: dict[str, Any] | None = None

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        **_kwargs,
    ) -> dict[str, Any]:
        from app.agent.prompts import (
            PLANNER_SYSTEM_PROMPT,
            SYNTHESIS_SYSTEM_PROMPT,
            TOOL_STEP_SYSTEM_PROMPT,
        )
        from app.services.material_collection import COLLECTOR_SYSTEM_PROMPT

        payload = json.loads(user_prompt)
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            self.role_counts["planner"] += 1
            return {
                "task_type": "general_research",
                "target_queries": ["NVIDIA Dynamo"],
                "target_entity_types": ["technology"],
                "dimensions": ["software_ecosystem"],
                "plan": [
                    {
                        "step_id": "plan-1",
                        "description": "核查本地官方快照并形成待审候选",
                    }
                ],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.role_counts["tool"] += 1
            self.tool_step += 1
            if self.tool_step == 1:
                return {
                    "action": "request_material",
                    "need": "需要 NVIDIA Dynamo 软件生态与适用条件的官方原文",
                }
            return {"action": "finish", "reason": "补证候选办理状态已返回"}
        if system_prompt == COLLECTOR_SYSTEM_PROMPT:
            self.role_counts["collector"] += 1
            self.collector_step += 1
            observations = payload["observations"]
            if not observations:
                return {"action": "find_material", "query": "NVIDIA Dynamo"}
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
            items = observations[-1]["result"]["items"]
            paragraph3 = next(
                item for item in items if item["locator"] == "paragraph:3"
            )
            self.claim = {
                "entity_name": "NVIDIA Dynamo",
                "entity_type": "technology",
                "metric_id": "software_ecosystem",
                "attribute_key": "software_ecosystem",
                "value": "vLLM, SGLang, and TensorRT-LLM",
                "value_type": "string",
                "unit": None,
                "scope": "unknown",
                "primary_locator": paragraph3["locator"],
                "context_locators": ["paragraph:4"],
            }
            return {
                "action": "submit_candidate",
                "snapshot_ref": observations[-1]["result"]["snapshot_ref"],
                "claims": [self.claim],
            }
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            self.role_counts["synthesis"] += 1
            return {
                "summary": "官方原文仅形成待审候选，审核发布前不进入正式结论。",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise ValueError("Unknown model role")


def _run_s1(
    s1_db: Path,
    snapshot: Path,
    snapshot_meta: dict[str, Any],
) -> dict[str, Any]:
    os.environ["G02_DB_PATH"] = str(s1_db)
    from app.db.database import initialize
    from app.services import ingestion
    from app.tools.registry import create_registry

    initialize(s1_db)
    version = (
        f"docs:{snapshot_meta['page_version']}"
        f"+rev:{snapshot_meta['build_revision']}"
        f"+raw:{snapshot_meta['raw_sha256'][:12]}"
    )
    ingestion.upsert_watch(
        {
            "watch_id": WATCH_ID,
            "name": "NVIDIA Dynamo Documentation",
            "source_type": "official_document",
            "url": snapshot_meta["canonical"],
            "access_mode": "manual",
            "enabled": True,
            "candidate_entity_type": "technology",
        }
    )
    config_path = s1_db.parent / "collector-task013.json"
    config_path.write_text(
        json.dumps(
            {
                "enabled": True,
                "scope_id": "task013-local-official-snapshot",
                "allowed_source_refs": [WATCH_ID],
                "offline_files": {WATCH_ID: str(snapshot)},
                "versions": {WATCH_ID: version},
                "accessed_at": "2026-11-29T21:05:21Z",
                "max_actions": 4,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    os.environ["RESEARCH_COLLECTION_ENABLED"] = "true"
    os.environ["RESEARCH_COLLECTION_CONFIG"] = str(config_path)
    os.environ["LLM_BASE_URL"] = "http://127.0.0.1:1"
    os.environ["LLM_MODEL"] = "task013-local-script"
    os.environ["LLM_API_KEY"] = "local-only"

    from fastapi.testclient import TestClient
    import app.agent.service as agent_service
    from app.main import app

    model = _CollectorModel()
    original = agent_service.OpenAICompatibleModelClient
    agent_service.OpenAICompatibleModelClient = lambda _config: model
    if hasattr(app.state, "research_service"):
        del app.state.research_service
    try:
        with TestClient(app) as client:
            research = client.post(
                "/api/v1/research/run",
                json={
                    "query": "补充 NVIDIA Dynamo 官方软件生态证据",
                    "conversation_history": [],
                },
            )
            research_body = research.json()
            pending = client.get(
                "/api/v1/admin/knowledge-candidates?status=pending"
            ).json()["data"]["items"]
            entity_candidate = next(
                item
                for item in pending
                if item["candidate_type"] == "entity"
                and item["target_entity_id"] == "technology-nvidia-dynamo"
            )
            candidate_detail = client.get(
                "/api/v1/admin/knowledge-candidates/"
                + entity_candidate["candidate_id"]
            ).json()["data"]
            accepted = client.post(
                "/api/v1/admin/knowledge-candidates/"
                + entity_candidate["candidate_id"]
                + "/accept",
                json={"reviewed_by": "task013-local-reviewer"},
            )
            blocked_publish = client.post(
                "/api/v1/admin/entities/technology-nvidia-dynamo/publish",
                json={
                    "reviewed_by": "task013-local-reviewer",
                    "review_note": "context has not been accepted yet",
                },
            )
            context_ids = candidate_detail["payload"]["claims"][0][
                "required_locators"
            ]
            # Resolve the context candidate IDs through the returned result data.
            receipt_rows = pending
            context_candidates = [
                item
                for item in receipt_rows
                if item["candidate_type"] == "context"
                and item["document_id"] == entity_candidate["document_id"]
            ]
            context_candidate_ids = [
                item["candidate_id"] for item in context_candidates
            ]
            context_accepts = []
            for item in context_candidates:
                accepted_context = client.post(
                    "/api/v1/admin/knowledge-candidates/"
                    + item["candidate_id"]
                    + "/accept",
                    json={"reviewed_by": "task013-local-reviewer"},
                )
                context_accepts.append(accepted_context.status_code)
            published = client.post(
                "/api/v1/admin/entities/technology-nvidia-dynamo/publish",
                json={
                    "reviewed_by": "task013-local-reviewer",
                    "review_note": (
                        "official snapshot, exact paragraph excerpt, "
                        "version and applicability context reviewed"
                    ),
                },
            )
            entity = client.get(
                "/api/v1/knowledge/entities/technology-nvidia-dynamo"
            ).json()["data"]
            evidence_id = entity["attributes"][0]["evidence_ids"][0]
            evidence = client.get(
                f"/api/v1/evidence/{evidence_id}"
            ).json()["data"]
    finally:
        agent_service.OpenAICompatibleModelClient = original
        if hasattr(app.state, "research_service"):
            del app.state.research_service

    visible_entity = create_registry().call(
        "get_entity", {"entity_id": "technology-nvidia-dynamo"}
    )
    return {
        "source_version": version,
        "research_http_status": research.status_code,
        "research_status": research_body["status"],
        "research_steps": len(research_body["steps"]),
        "research_step_names": [
            step.get("tool_name") for step in research_body["steps"]
        ],
        "research_warnings": list(research_body.get("warnings") or []),
        "research_roles": dict(model.role_counts),
        "unreviewed_value_in_response": "SGLang" in _canonical(research_body),
        "snapshot_ref": candidate_detail["payload"]["snapshot_ref"],
        "primary_locator": candidate_detail["payload"]["primary_locator"],
        "required_context_locators": context_ids,
        "context_candidate_ids": context_candidate_ids,
        "candidate_id": entity_candidate["candidate_id"],
        "accept_status": accepted.status_code,
        "publish_before_context_status": blocked_publish.status_code,
        "publish_before_context_code": (
            blocked_publish.json().get("error") or {}
        ).get("code"),
        "context_accept_statuses": context_accepts,
        "publish_status": published.status_code,
        "entity": entity,
        "evidence": evidence,
        "tool_get_entity_ok": visible_entity.ok,
        "tool_get_entity_value": (
            visible_entity.data["attributes"][0]["value"]
            if visible_entity.ok and visible_entity.data["attributes"]
            else None
        ),
    }


def _f_fixture_profile() -> dict[str, Any]:
    from app.agent.mock_tools import SYNTHETIC_ENTITIES, SYNTHETIC_EVIDENCE

    demo_a = SYNTHETIC_ENTITIES["product-demo-a"]
    demo_b = SYNTHETIC_ENTITIES["product-demo-b"]
    demo_c = SYNTHETIC_ENTITIES["product-demo-c"]
    demo_engine = SYNTHETIC_ENTITIES["tech-demo-tensorrt"]
    return {
        "mode": "in-process mock; never published to S0/S1",
        "missing_value_scenario": {
            "a_memory": [attr["value"] for attr in demo_a["attributes"] if attr["key"] == "memory_capacity_gb"],
            "b_memory": [attr["value"] for attr in demo_b["attributes"] if attr["key"] == "memory_capacity_gb"],
        },
        "unit_conflict_scenario": {
            "a_bandwidth": [attr["value"] for attr in demo_a["attributes"] if attr["key"] == "memory_bandwidth_tb_s"],
            "b_bandwidth": [attr["value"] for attr in demo_b["attributes"] if attr["key"] == "memory_bandwidth_tb_s"],
        },
        "source_conflict_scenario": {
            "entity_id": demo_c["entity_id"],
            "values": [attr["value"] for attr in demo_c["attributes"] if attr["key"] == "memory_capacity_gb"],
            "evidence_ids": [
                eid
                for attr in demo_c["attributes"]
                if attr["key"] == "memory_capacity_gb"
                for eid in attr["evidence_ids"]
            ],
            "evidence_versions": sorted(
                ev["source_version"]
                for ev in SYNTHETIC_EVIDENCE.values()
                if ev["entity_id"] == demo_c["entity_id"]
            ),
        },
        "technology_precision_scenario": {
            "entity_id": demo_engine["entity_id"],
            "attribute_keys": [attr["key"] for attr in demo_engine["attributes"]],
        },
    }


def main() -> None:
    if not SNAPSHOT.is_file():
        raise SystemExit(f"Authorized local snapshot not found: {SNAPSHOT}")
    raw = SNAPSHOT.read_bytes()
    snapshot_meta = _snapshot_metadata(raw)
    if snapshot_meta["page_version"] != "v1.6.2":
        raise SystemExit("Unexpected snapshot version")
    with tempfile.TemporaryDirectory(
        prefix=".task013-run-", dir=ROOT
    ) as temp:
        temp_root = Path(temp)
        s0_db = temp_root / "s0.db"
        s1_db = temp_root / "s1.db"
        s0_seed = _publish_seed(s0_db)
        s0_profile = _tool_profile(s0_db)
        shutil.copy2(s0_db, s1_db)
        s1_run = _run_s1(s1_db, SNAPSHOT, snapshot_meta)
        s1_profile = _tool_profile(s1_db)
        output = {
            "boundaries": {
                "s0": "copy of seed; isolated published SQLite",
                "s1": "S0 copy plus one reviewed candidate from local official snapshot",
                "f": "in-process mock only; never enters S0/S1",
                "formal_db_read": False,
                "network": False,
                "external_model": False,
            },
            "snapshot": {
                "path": SNAPSHOT.relative_to(ROOT).as_posix(),
                **snapshot_meta,
            },
            "s0_seed": s0_seed,
            "s0_profile": s0_profile,
            "s1_run": s1_run,
            "s1_profile": s1_profile,
            "f_fixture": _f_fixture_profile(),
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
