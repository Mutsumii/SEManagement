"""Isolated S1→S2 validation for the five TASK-014 authorized sources."""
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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

IMPORT_ROOT = ROOT / "data" / "imports" / "task014"
MANIFEST = IMPORT_ROOT / "manifest.json"

from tests.support.task013_validate import (  # noqa: E402
    SNAPSHOT as DYNAMO_SNAPSHOT,
    _publish_seed,
    _run_s1,
    _snapshot_metadata as _dynamo_metadata,
    _tool_profile as _task013_tool_profile,
)


SOURCE_SPECS = {
    "b200-guide": {
        "watch_id": "task014-b200-guide",
        "title": "NVIDIA Blackwell Tuning Guide 12.9.2",
    },
    "cuda-guide": {
        "watch_id": "task014-cuda-guide",
        "title": "CUDA C++ Programming Guide 12.9.0",
    },
    "nvlink": {
        "watch_id": "task014-nvlink",
        "title": "NVLink & NVLink Switch for Advanced Multi-GPU Communication",
    },
    "a100": {
        "watch_id": "task014-a100",
        "title": "NVIDIA A100 Tensor Core GPU",
    },
    "l40s": {
        "watch_id": "task014-l40s",
        "title": "NVIDIA L40S GPU",
    },
}


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _load_manifest() -> dict[str, dict[str, Any]]:
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    sources = {item["name"]: item for item in payload["sources"]}
    if set(sources) != set(SOURCE_SPECS):
        raise RuntimeError("Authorized source manifest does not match TASK-014")
    for name, item in sources.items():
        path = ROOT / item["local_file"]
        raw = path.read_bytes()
        actual = hashlib.sha256(raw).hexdigest()
        if item["status"] != 200 or not item["ok"]:
            raise RuntimeError(f"Authorized fetch failed: {name}: {item['error']}")
        if actual != item["sha256"]:
            raise RuntimeError(f"Fetched source hash changed: {name}")
    return sources


def _source_version(meta: dict[str, Any]) -> str:
    last_modified = meta.get("last_modified") or "unknown"
    return f"sha256:{meta['sha256'][:12]};last_modified:{last_modified}"


def _register_watches(db_path: Path, manifest: dict[str, dict[str, Any]]) -> None:
    os.environ["G02_DB_PATH"] = str(db_path)
    from app.services import ingestion

    for name, spec in SOURCE_SPECS.items():
        meta = manifest[name]
        ingestion.upsert_watch(
            {
                "watch_id": spec["watch_id"],
                "name": spec["title"],
                "source_type": (
                    "official_document"
                    if name in {"b200-guide", "cuda-guide"}
                    else "official_web_page"
                ),
                "url": meta["requested_url"],
                "access_mode": "manual",
                "enabled": True,
            }
        )


def _selection_contains(item: dict[str, Any], spec: dict[str, Any]) -> bool:
    for key, expected in spec.items():
        if key == "text_contains":
            if str(expected).casefold() not in str(item.get("text") or "").casefold():
                return False
        elif key == "row_label":
            values = item.get("row_values") or []
            if not values or str(values[0]) != str(expected):
                return False
        else:
            if item.get(key) != expected:
                return False
    return True


def _select_blocks(
    items: list[dict[str, Any]],
    selector: dict[str, Any],
) -> dict[str, Any]:
    matches = [item for item in items if _selection_contains(item, selector)]
    if not matches:
        raise RuntimeError(f"No inspected block matched selector: {selector}")
    return matches[0]


def _collector_jobs() -> list[dict[str, Any]]:
    a100_footnote = {
        "query": "400W TDP for standard configuration",
        "selectors": [
            {
                "kind": "footnote",
                "text_contains": "400W TDP for standard configuration",
            }
        ],
    }
    jobs: list[dict[str, Any]] = []

    def add(
        *,
        job_id: str,
        source: str,
        topic: str,
        marker: str,
        entity_name: str,
        entity_type: str,
        primary_query: str,
        primary_selector: dict[str, Any],
        metric_id: str,
        attribute_key: str,
        value_type: str,
        value: Any = None,
        unit: str | None = None,
        scope: str | None = None,
        contexts: list[dict[str, Any]] | None = None,
    ) -> None:
        jobs.append(
            {
                "job_id": job_id,
                "source": source,
                "watch_id": SOURCE_SPECS[source]["watch_id"],
                "topic": topic,
                "marker": marker,
                "entity_name": entity_name,
                "entity_type": entity_type,
                "primary_query": primary_query,
                "primary_selector": primary_selector,
                "metric_id": metric_id,
                "attribute_key": attribute_key,
                "value_type": value_type,
                "value": value,
                "unit": unit,
                "scope": scope,
                "context_queries": contexts or [],
            }
        )

    add(
        job_id="b200-fifth-gen-nvlink",
        source="b200-guide",
        topic="NVIDIA B200 第五代 NVLink 与容量上限原始说明",
        marker="up to 180 GB",
        entity_name="NVIDIA B200",
        entity_type="product",
        primary_query="fifth generation of NVIDIA",
        primary_selector={
            "kind": "paragraph",
            "text_contains": "The fifth generation of NVIDIA",
        },
        metric_id="interconnect",
        attribute_key="interconnect",
        value_type="string",
        contexts=[
            {
                "query": "capacity up to 180 GB",
                "selectors": [
                    {
                        "kind": "paragraph",
                        "text_contains": "capacity up to 180 GB",
                    }
                ],
            }
        ],
    )
    add(
        job_id="cuda-software-environment",
        source="cuda-guide",
        topic="CUDA 的软件环境与支持语言",
        marker="DirectCompute",
        entity_name="CUDA",
        entity_type="technology",
        primary_query="CUDA comes with a software environment",
        primary_selector={
            "kind": "paragraph",
            "text_contains": "CUDA comes with a software environment",
        },
        metric_id="software_ecosystem",
        attribute_key="software_ecosystem",
        value_type="string",
        contexts=[
            {
                "query": "introduced CUDA",
                "selectors": [
                    {
                        "kind": "paragraph",
                        "text_contains": "introduced CUDA",
                    }
                ],
            }
        ],
    )
    add(
        job_id="nvlink-definition-and-use",
        source="nvlink",
        topic="NVLink 的互联含义和使用范围",
        marker="all-to-all connectivity",
        entity_name="NVLink",
        entity_type="technology",
        primary_query="sixth-generation NVIDIA NVLink",
        primary_selector={
            "kind": "paragraph",
            "text_contains": "With low latency, massive networking bandwidth",
        },
        metric_id="interconnect",
        attribute_key="interconnect",
        value_type="string",
    )

    for variant, bandwidth_text, bandwidth_value, tdp_text, tdp_value in (
        ("PCIe", "1,935 GB/s", 1935, "300W", 300),
        ("SXM", "2,039 GB/s", 2039, "400W", 400),
    ):
        entity = f"NVIDIA A100 80GB {variant}"
        header = f"A100 80GB {variant}"
        add(
            job_id=f"a100-{variant.lower()}-memory",
            source="a100",
            topic=f"{entity} 显存容量与规格脚注",
            marker="80GB HBM2e",
            entity_name=entity,
            entity_type="product",
            primary_query="80GB HBM2e",
            primary_selector={
                "kind": "cell",
                "header": header,
                "text_contains": "80GB HBM2e",
            },
            metric_id="device_memory",
            attribute_key="memory_capacity_gb",
            value_type="number",
            value=80,
            unit="GB",
            scope="single_device",
            contexts=[a100_footnote],
        )
        add(
            job_id=f"a100-{variant.lower()}-bandwidth",
            source="a100",
            topic=f"{entity} 显存带宽与规格脚注",
            marker=bandwidth_text,
            entity_name=entity,
            entity_type="product",
            primary_query=bandwidth_text,
            primary_selector={
                "kind": "cell",
                "header": header,
                "text_contains": bandwidth_text,
            },
            metric_id="memory_bandwidth",
            attribute_key="memory_bandwidth_tb_s",
            value_type="number",
            value=bandwidth_value,
            unit="GB/s",
            scope="single_device",
            contexts=[a100_footnote],
        )
        add(
            job_id=f"a100-{variant.lower()}-power",
            source="a100",
            topic=f"{entity} 最大 TDP 与标准/定制散热脚注",
            marker=f"{tdp_value}W",
            entity_name=entity,
            entity_type="product",
            primary_query=tdp_text,
            primary_selector={
                "kind": "cell",
                "header": header,
                "text_contains": tdp_text,
            },
            metric_id="device_power",
            attribute_key="power_consumption_w",
            value_type="number",
            value=tdp_value,
            unit="W",
            scope="single_device",
            contexts=[a100_footnote],
        )
        add(
            job_id=f"a100-{variant.lower()}-interconnect",
            source="a100",
            topic=f"{entity} 互联与规格脚注",
            marker="600 GB/s",
            entity_name=entity,
            entity_type="product",
            primary_query="600 GB/s",
            primary_selector={
                "kind": "cell",
                "header": header,
                "row_label": "Interconnect",
            },
            metric_id="interconnect",
            attribute_key="interconnect",
            value_type="string",
            scope="single_device",
            contexts=[a100_footnote],
        )

    l40s_nvlink_context = {
        "query": "NVLink",
        "selectors": [
            {
                "kind": "cell",
                "table": 2,
                "text_contains": "NVLink",
                "row_label": "NVIDIA® NVLink® Support",
            },
            {
                "kind": "cell",
                "table": 2,
                "text": "No",
                "row_label": "NVIDIA® NVLink® Support",
            },
        ],
    }
    l40s_power_context = {
        "query": "Max Power Consumption",
        "selectors": [
            {
                "kind": "cell",
                "table": 2,
                "text": "Max Power Consumption",
            },
            {
                "kind": "cell",
                "table": 2,
                "text": "350W",
                "row_label": "Max Power Consumption",
            },
        ],
    }
    add(
        job_id="l40s-memory",
        source="l40s",
        topic="NVIDIA L40S 显存容量",
        marker="48GB GDDR6 with ECC",
        entity_name="NVIDIA L40S",
        entity_type="product",
        primary_query="48GB GDDR6",
        primary_selector={
            "kind": "cell",
            "table": 2,
            "row_label": "GPU Memory",
            "text_contains": "48GB GDDR6",
        },
        metric_id="device_memory",
        attribute_key="memory_capacity_gb",
        value_type="number",
        value=48,
        unit="GB",
        scope="single_device",
    )
    add(
        job_id="l40s-bandwidth",
        source="l40s",
        topic="NVIDIA L40S 显存带宽",
        marker="864GB/s",
        entity_name="NVIDIA L40S",
        entity_type="product",
        primary_query="864GB/s",
        primary_selector={
            "kind": "cell",
            "table": 2,
            "row_label": "Memory Bandwidth",
            "text_contains": "864GB/s",
        },
        metric_id="memory_bandwidth",
        attribute_key="memory_bandwidth_tb_s",
        value_type="number",
        value=864,
        unit="GB/s",
        scope="single_device",
    )
    add(
        job_id="l40s-interconnect",
        source="l40s",
        topic="NVIDIA L40S PCIe 互联、最大功耗与 NVLink 支持",
        marker="64GB/s bidirectional",
        entity_name="NVIDIA L40S",
        entity_type="product",
        primary_query="PCIe Gen4 x16",
        primary_selector={
            "kind": "cell",
            "table": 2,
            "row_label": "Interconnect Interface",
            "text_contains": "PCIe Gen4 x16",
        },
        metric_id="interconnect",
        attribute_key="interconnect",
        value_type="string",
        scope="single_device",
        contexts=[l40s_power_context, l40s_nvlink_context],
    )
    return jobs


class _Task014CollectorModel:
    def __init__(self, job: dict[str, Any]) -> None:
        self.job = job
        self.role_counts: Counter[str] = Counter()
        self.tool_step = 0
        self.snapshot: dict[str, Any] | None = None
        self.claim: dict[str, Any] | None = None
        self.selected: dict[str, Any] = {}
        self.selection_error: str | None = None

    @staticmethod
    def is_configured() -> bool:
        return True

    @staticmethod
    def _inspected(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for observation in observations:
            if (
                observation.get("action") == "inspect_material"
                and observation.get("ok")
            ):
                items.extend(observation["result"]["items"])
        return items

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
                "target_queries": [self.job["topic"]],
                "target_entity_types": [self.job["entity_type"]],
                "dimensions": [self.job["attribute_key"]],
                "plan": [
                    {
                        "step_id": "plan-1",
                        "description": "核查授权原件并形成待审候选",
                    }
                ],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.role_counts["tool"] += 1
            self.tool_step += 1
            if self.tool_step == 1:
                return {
                    "action": "request_material",
                    "need": self.job["topic"],
                }
            return {"action": "finish", "reason": "待审候选状态已返回"}
        if system_prompt == COLLECTOR_SYSTEM_PROMPT:
            self.role_counts["collector"] += 1
            observations = payload["observations"]
            if not observations:
                sources = payload["authorized_sources"]
                source = next(
                    item
                    for item in sources
                    if item["source_ref"] == self.job["watch_id"]
                )
                return {
                    "action": "capture_material",
                    "source_ref": source["source_ref"],
                }
            if len(observations) == 1:
                snapshot_ref = observations[-1]["result"]["snapshot_ref"]
                self.snapshot = observations[-1]["result"]
                return {
                    "action": "inspect_material",
                    "snapshot_ref": snapshot_ref,
                    "query": self.job["primary_query"],
                    "limit": 20,
                }
            context_count = len(self.job["context_queries"])
            completed_contexts = len(observations) - 2
            if completed_contexts < context_count:
                context_query = self.job["context_queries"][completed_contexts]
                return {
                    "action": "inspect_material",
                    "snapshot_ref": observations[-1]["result"].get(
                        "snapshot_ref"
                    )
                    if observations[-1].get("action") == "inspect_material"
                    else next(
                        item["result"]["snapshot_ref"]
                        for item in observations
                        if item.get("action") == "capture_material"
                    ),
                    "query": context_query["query"],
                    "limit": 20,
                }

            inspected = self._inspected(observations)
            try:
                primary = _select_blocks(
                    inspected, self.job["primary_selector"]
                )
                context_locators: list[str] = []
                if primary.get("kind") == "cell":
                    row_prefix = re.sub(
                        r"\.cell:\d+$", "", primary["locator"]
                    )
                    label_locator = f"{row_prefix}.cell:1"
                    if primary["locator"] != label_locator:
                        label_block = _select_blocks(
                            inspected, {"locator": label_locator}
                        )
                        context_locators.append(label_block["locator"])
                for context_query in self.job["context_queries"]:
                    for selector in context_query["selectors"]:
                        block = _select_blocks(inspected, selector)
                        context_locators.append(block["locator"])
            except Exception as exc:
                self.selection_error = f"{type(exc).__name__}: {exc}"
                raise
            self.selected = {"primary": primary}
            value = (
                primary["text"]
                if self.job["value_type"] == "string"
                else self.job["value"]
            )
            self.claim = {
                "entity_name": self.job["entity_name"],
                "entity_type": self.job["entity_type"],
                "metric_id": self.job["metric_id"],
                "attribute_key": self.job["attribute_key"],
                "value": value,
                "value_type": self.job["value_type"],
                "unit": self.job["unit"],
                "scope": self.job["scope"],
                "primary_locator": primary["locator"],
                "context_locators": list(dict.fromkeys(context_locators)),
            }
            snapshot_ref = next(
                item["result"]["snapshot_ref"]
                for item in observations
                if item.get("action") == "capture_material"
            )
            return {
                "action": "submit_candidate",
                "snapshot_ref": snapshot_ref,
                "claims": [self.claim],
            }
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            self.role_counts["synthesis"] += 1
            return {
                "summary": "授权原件仅形成待审候选，审核发布前不进入正式结论。",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise ValueError("Unknown model role")


def _run_s2_jobs(
    s2_db: Path,
    manifest: dict[str, dict[str, Any]],
    jobs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    os.environ["G02_DB_PATH"] = str(s2_db)
    _register_watches(s2_db, manifest)
    config_path = s2_db.parent / "collector-task014.json"
    config = {
        "enabled": True,
        "scope_id": "task014-authorized-five-sources",
        "allowed_source_refs": [
            SOURCE_SPECS[name]["watch_id"] for name in SOURCE_SPECS
        ],
        "offline_files": {
            SOURCE_SPECS[name]["watch_id"]: str(
                ROOT / manifest[name]["local_file"]
            )
            for name in SOURCE_SPECS
        },
        "versions": {
            SOURCE_SPECS[name]["watch_id"]: _source_version(manifest[name])
            for name in SOURCE_SPECS
        },
        "accessed_at": max(
            str(item["fetched_at"]) for item in manifest.values()
        ),
        "max_actions": 6,
    }
    config_path.write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.environ["RESEARCH_COLLECTION_ENABLED"] = "true"
    os.environ["RESEARCH_COLLECTION_CONFIG"] = str(config_path)
    os.environ["LLM_BASE_URL"] = "http://127.0.0.1:1"
    os.environ["LLM_MODEL"] = "task014-local-script"
    os.environ["LLM_API_KEY"] = "local-only"

    from fastapi.testclient import TestClient
    import app.agent.service as agent_service
    from app.main import app

    holder: dict[str, Any] = {"job": None, "model": None}
    original = agent_service.OpenAICompatibleModelClient
    agent_service.OpenAICompatibleModelClient = (
        lambda _config: _Task014CollectorModel(holder["job"])
    )
    if hasattr(app.state, "research_service"):
        del app.state.research_service
    records: list[dict[str, Any]] = []
    try:
        with TestClient(app) as client:
            for job in jobs:
                holder["job"] = job
                model = _Task014CollectorModel(job)
                agent_service.OpenAICompatibleModelClient = (
                    lambda _config, current=model: current
                )
                config["accessed_at"] = str(
                    manifest[job["source"]]["fetched_at"]
                )
                config_path.write_text(
                    json.dumps(config, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                response = client.post(
                    "/api/v1/research/run",
                    json={
                        "query": (
                            f"请补充核查 {job['topic']}，"
                            "仅接受已授权本地原件形成的待审候选。"
                        ),
                        "conversation_history": [],
                    },
                )
                body = response.json()
                pending = client.get(
                    "/api/v1/admin/knowledge-candidates?status=pending"
                ).json()["data"]["items"]
                entity_candidate = next(
                    (
                        item
                        for item in pending
                        if item["candidate_type"] == "entity"
                        and item["payload"]["entity"]["name"]
                        == job["entity_name"]
                        and item["payload"]["primary_locator"]
                        == model.selected["primary"]["locator"]
                    ),
                    None,
                )
                if entity_candidate is None:
                    raise RuntimeError(
                        json.dumps(
                            {
                                "job_id": job["job_id"],
                                "response": body,
                                "selected": model.selected,
                                "model_roles": dict(model.role_counts),
                                "selection_error": model.selection_error,
                                "pending": [
                                    {
                                        "candidate_type": item["candidate_type"],
                                        "name": item["payload"].get("entity", {}).get("name"),
                                        "primary": item["payload"].get("primary_locator"),
                                    }
                                    for item in pending
                                ],
                            },
                            ensure_ascii=False,
                        )
                    )
                detail = client.get(
                    "/api/v1/admin/knowledge-candidates/"
                    + entity_candidate["candidate_id"]
                ).json()["data"]
                entity_id = detail["payload"]["entity"]["entity_id"]
                accepted = client.post(
                    "/api/v1/admin/knowledge-candidates/"
                    + entity_candidate["candidate_id"]
                    + "/accept",
                    json={"reviewed_by": "task014-local-reviewer"},
                )
                published = client.post(
                    f"/api/v1/admin/entities/{entity_id}/publish",
                    json={
                        "reviewed_by": "task014-local-reviewer",
                        "review_note": (
                            "authorized snapshot, exact locator, units, "
                            "footnotes and applicability conditions reviewed"
                        ),
                    },
                )
                initial_publish_status = published.status_code
                initial_publish_code = (
                    (published.json().get("error") or {}).get("code")
                    if published.status_code != 200
                    else None
                )
                context_accepts: list[dict[str, Any]] = []
                if (
                    published.status_code == 409
                    and (
                        published.json().get("error") or {}
                    ).get("code")
                    == "CONTEXT_REQUIREMENT_PENDING"
                ):
                    all_candidates = client.get(
                        "/api/v1/admin/knowledge-candidates"
                    ).json()["data"]["items"]
                    required = set(
                        detail["payload"]["claims"][0]["required_locators"]
                    )
                    for context in all_candidates:
                        if (
                            context["candidate_type"] != "context"
                            or context["document_id"]
                            != entity_candidate["document_id"]
                            or context["payload"].get("locator") not in required
                            or context["review_status"] == "accepted"
                        ):
                            continue
                        accepted_context = client.post(
                            "/api/v1/admin/knowledge-candidates/"
                            + context["candidate_id"]
                            + "/accept",
                            json={"reviewed_by": "task014-local-reviewer"},
                        )
                        context_accepts.append(
                            {
                                "candidate_id": context["candidate_id"],
                                "locator": context["payload"].get("locator"),
                                "http_status": accepted_context.status_code,
                            }
                        )
                    published = client.post(
                        f"/api/v1/admin/entities/{entity_id}/publish",
                        json={
                            "reviewed_by": "task014-local-reviewer",
                            "review_note": (
                                "authorized snapshot, exact locator, units, "
                                "footnotes and applicability conditions reviewed"
                            ),
                        },
                    )
                published_entity = client.get(
                    f"/api/v1/knowledge/entities/{entity_id}"
                ).json()["data"]
                evidence_id = detail["payload"]["evidence"]["evidence_id"]
                evidence_response = client.get(
                    f"/api/v1/evidence/{evidence_id}"
                )
                if evidence_response.status_code != 200:
                    raise RuntimeError(
                        f"Evidence read failed: {job['job_id']} "
                        f"{evidence_id} {evidence_response.status_code} "
                        f"{evidence_response.text} "
                        f"accept={accepted.status_code}:{accepted.text} "
                        f"publish={published.status_code}:{published.text} "
                        f"published_entity={json.dumps(published_entity, ensure_ascii=False)}"
                    )
                evidence = evidence_response.json()["data"]
                records.append(
                    {
                        "job_id": job["job_id"],
                        "source": job["source"],
                        "watch_id": job["watch_id"],
                        "research_http_status": response.status_code,
                        "research_status": body["status"],
                        "research_steps": [
                            step.get("tool_name") for step in body["steps"]
                        ],
                        "research_roles": dict(model.role_counts),
                        "unreviewed_marker_in_response": (
                            job["marker"].casefold()
                            in _canonical(body).casefold()
                        ),
                        "snapshot_ref": detail["payload"]["snapshot_ref"],
                        "primary_locator": detail["payload"]["primary_locator"],
                        "required_context": detail["payload"]["claims"][0][
                            "required_locators"
                        ],
                        "claim": model.claim,
                        "candidate_id": entity_candidate["candidate_id"],
                        "entity_id": entity_id,
                        "entity_version": published_entity["version"],
                        "accept_status": accepted.status_code,
                        "publish_before_context_status": initial_publish_status,
                        "publish_before_context_code": initial_publish_code,
                        "context_accept_reads": context_accepts,
                        "publish_status": published.status_code,
                        "publish_error": (
                            (published.json().get("error") or {}).get("code")
                            if published.status_code != 200
                            else None
                        ),
                        "evidence_id": evidence_id,
                        "evidence_locator": evidence["locator"],
                        "evidence_quote": evidence["quote"],
                        "source_version": evidence["source_version"],
                    }
                )
                if response.status_code != 200:
                    raise RuntimeError(f"Research request failed: {job['job_id']}")
                if records[-1]["unreviewed_marker_in_response"]:
                    raise RuntimeError(
                        f"Unreviewed material leaked: {job['job_id']}"
                    )
                if published.status_code != 200:
                    raise RuntimeError(
                        f"Publish failed: {job['job_id']}: "
                        f"{published.status_code} {published.text}"
                    )
    finally:
        agent_service.OpenAICompatibleModelClient = original
        if hasattr(app.state, "research_service"):
            del app.state.research_service
    return records


def _public_profile(db_path: Path) -> dict[str, Any]:
    os.environ["G02_DB_PATH"] = str(db_path)
    from app.db.database import connect
    from app.db.repositories import knowledge as repo
    from app.tools.registry import create_registry

    ids = (
        "technology-cuda",
        "technology-nvlink",
        "product-nvidia-b200",
        "product-nvidia-a100-80gb-pcie",
        "product-nvidia-a100-80gb-sxm",
        "product-nvidia-l40s",
    )
    def serialized(result: Any) -> dict[str, Any]:
        if hasattr(result, "model_dump_json"):
            return json.loads(result.model_dump_json())
        return dict(result)

    entities = {
        entity_id: create_registry().call(
            "get_entity", {"entity_id": entity_id}
        )
        for entity_id in ids
    }
    evidence: dict[str, dict[str, Any]] = {}
    for entity_id, result in entities.items():
        result_data = serialized(result)
        if not result_data.get("ok"):
            continue
        entity = result_data["data"]
        for attribute in entity.get("attributes", []):
            for evidence_id in attribute.get("evidence_ids", []):
                evidence_result = create_registry().call(
                    "get_evidence", {"evidence_ids": [evidence_id]}
                )
                evidence_data = serialized(evidence_result)
                if evidence_data.get("ok") and evidence_data["data"]["items"]:
                    evidence[evidence_id] = evidence_data["data"]["items"][0]
    compare = create_registry().call(
        "compare_entities",
        {
            "entity_ids": [
                "product-nvidia-h100-sxm",
                "product-nvidia-h200-sxm",
                "product-nvidia-b200",
            ],
            "dimensions": ["memory_capacity_gb", "interconnect"],
        },
    )
    with connect() as conn:
        all_entities = [
            repo.entity(conn, row["entity_id"])
            for row in conn.execute(
                "SELECT entity_id FROM entities ORDER BY entity_id"
            )
        ]
    all_entities = [item for item in all_entities if item is not None]
    products = [
        item for item in all_entities if item["entity_type"] == "product"
    ]
    technologies = [
        item for item in all_entities if item["entity_type"] == "technology"
    ]

    def counts(group: list[dict[str, Any]]) -> dict[str, int]:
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

    return {
        "published_entities": len(all_entities),
        "product_count": len(products),
        "technology_count": len(technologies),
        "product_attribute_counts": counts(products),
        "technology_attribute_counts": counts(technologies),
        "entities": {
            key: {
                "ok": serialized(value).get("ok"),
                "data": serialized(value).get("data"),
                "error": serialized(value).get("error"),
            }
            for key, value in entities.items()
        },
        "evidence": evidence,
        "b02_compare": {
            "ok": serialized(compare).get("ok"),
            "data": serialized(compare).get("data"),
            "error": serialized(compare).get("error"),
        },
    }


def main() -> None:
    manifest = _load_manifest()
    dynamo_raw = DYNAMO_SNAPSHOT.read_bytes()
    dynamo_meta = _dynamo_metadata(dynamo_raw)
    with tempfile.TemporaryDirectory(
        prefix=".task014-run-", dir=ROOT
    ) as temp:
        temp_root = Path(temp)
        s1_db = temp_root / "s1.db"
        s2_db = temp_root / "s2.db"
        s0_seed = _publish_seed(s1_db)
        dynamo_run = _run_s1(s1_db, DYNAMO_SNAPSHOT, dynamo_meta)
        s1_profile = _task013_tool_profile(s1_db)
        shutil.copy2(s1_db, s2_db)
        jobs = _collector_jobs()
        s2_records = _run_s2_jobs(s2_db, manifest, jobs)
        s2_profile = _public_profile(s2_db)
        result = {
            "boundaries": {
                "s0_seed_entities": s0_seed["entities"],
                "s1": "seed + TASK-013 Dynamo v1.6.2",
                "s2": "S1 copy + five newly authorized official HTML sources",
                "formal_db_read": False,
                "network_in_validation": False,
                "external_model": False,
                "fetch_policy": "five explicit anonymous GETs; no redirects/cookies",
            },
            "source_manifest": manifest,
            "s1_dynamo": {
                "snapshot_ref": dynamo_run["snapshot_ref"],
                "candidate_id": dynamo_run["candidate_id"],
                "entity_id": dynamo_run["entity"]["entity_id"],
                "evidence_id": dynamo_run["evidence"]["evidence_id"],
                "source_version": dynamo_run["source_version"],
            },
            "s1_profile": {
                key: s1_profile[key]
                for key in (
                    "published_entities",
                    "product_count",
                    "technology_count",
                    "product_attribute_counts",
                    "technology_attribute_counts",
                )
            },
            "s2_records": s2_records,
            "s2_profile": s2_profile,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
