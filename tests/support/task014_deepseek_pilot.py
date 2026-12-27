"""Authorized six-request DeepSeek A/B pilot on an isolated S2 snapshot."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.agent.config import AgentConfig  # noqa: E402
from app.agent.model_client import OpenAICompatibleModelClient  # noqa: E402
from app.agent.prompts import (  # noqa: E402
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)
from tests.support.task014_validate import (  # noqa: E402
    _collector_jobs,
    _load_manifest,
    _publish_seed,
    _run_s1,
    _run_s2_jobs,
    DYNAMO_SNAPSHOT,
)
from tests.support.task013_validate import _snapshot_metadata  # noqa: E402
from tests.support.task_assertions import assertion_errors  # noqa: E402
from tests.support.tasks import agent_request_for, load_tasks  # noqa: E402

SELECTED = ("A-01", "D-01", "B-03")
PAIRS = (
    ("A-01", [("A", False), ("B", True)]),
    ("D-01", [("B", True), ("A", False)]),
    ("B-03", [("A", False), ("B", True)]),
)
MODEL_LIMITS = {
    "LLM_MAX_OUTPUT_TOKENS": "4096",
    "LLM_MAX_INPUT_TOKENS": "65536",
    "LLM_MAX_RETRIES": "1",
    "LLM_TIMEOUT_SECONDS": "60",
    "RESEARCH_TIMEOUT_SECONDS": "180",
}
ENV_KEYS_TO_RESTORE = (
    "G02_DB_PATH",
    "RESEARCH_COLLECTION_ENABLED",
    "RESEARCH_COLLECTION_CONFIG",
    "LLM_PROVIDER",
    "LLM_BASE_URL",
    "LLM_API_KEY",
    "LLM_MODEL",
    "LLM_MAX_RETRIES",
    "LLM_TIMEOUT_SECONDS",
    "RESEARCH_TIMEOUT_SECONDS",
    "LLM_MAX_OUTPUT_TOKENS",
    "LLM_MAX_INPUT_TOKENS",
    "AGENT_METHOD_RESOURCES_ENABLED",
    "AGENT_EXECUTION_LOG_PATH",
)


def _numeric_usage(usage: Any) -> dict[str, Any]:
    if not isinstance(usage, dict):
        return {}
    normalized: dict[str, Any] = {}
    for key, value in usage.items():
        if isinstance(value, dict):
            normalized[str(key)] = _numeric_usage(value)
        elif isinstance(value, (int, float, str, bool)) or value is None:
            normalized[str(key)] = value
    return normalized


def _flatten_usage(
    usage: dict[str, Any],
    prefix: str = "",
) -> dict[str, float | int]:
    flattened: dict[str, float | int] = {}
    for key, value in usage.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flattened.update(_flatten_usage(value, name))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            flattened[name] = value
    return flattened


def _tool_prompt_summary(user_prompt: str) -> dict[str, Any]:
    payload = json.loads(user_prompt)
    candidates = [
        item.get("id")
        for item in payload.get("method_candidates") or []
        if isinstance(item, dict)
    ]
    actions = {
        str(item.get("action"))
        for item in payload.get("available_internal_actions") or []
        if isinstance(item, dict)
    }
    selected = [
        item.get("id")
        for item in payload.get("selected_methods") or []
        if isinstance(item, dict)
    ]
    read_observations = [
        item
        for item in payload.get("tool_observations") or []
        if isinstance(item, dict)
        and item.get("internal_action") == "read_method"
    ]
    return {
        "method_candidates": [item for item in candidates if item],
        "read_method_exposed": "read_method" in actions,
        "selected_method_ids": [item for item in selected if item],
        "read_method_attempts_observed": len(read_observations),
        "read_method_successes_observed": sum(
            bool(item.get("ok")) for item in read_observations
        ),
    }


class _RecordingModelClient(OpenAICompatibleModelClient):
    def __init__(self, config: AgentConfig) -> None:
        super().__init__(config)
        self.role_counts: Counter[str] = Counter()
        self.tool_prompts: list[dict[str, Any]] = []
        self.attempts: list[dict[str, Any]] = []

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            self.role_counts["planner"] += 1
        elif system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.role_counts["tool"] += 1
            self.tool_prompts.append(_tool_prompt_summary(user_prompt))
        elif system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            self.role_counts["synthesis"] += 1
        else:
            self.role_counts["other"] += 1
        return super().complete_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
        )

    def _post_json(
        self,
        url: str,
        headers: dict[str, str],
        body: dict[str, Any],
        timeout: float,
    ) -> dict[str, Any]:
        attempt_number = len(self.attempts) + 1
        input_upper_bound = len(
            json.dumps(
                body.get("messages") or [],
                ensure_ascii=False,
            ).encode("utf-8")
        )
        started = time.monotonic()
        record: dict[str, Any] = {
            "attempt": attempt_number,
            "ok": False,
            "input_byte_upper_bound": input_upper_bound,
            "max_tokens": body.get("max_tokens"),
            "timeout_seconds": timeout,
            "usage": {},
            "error_type": None,
        }
        try:
            response = super()._post_json(url, headers, body, timeout)
            record.update(
                ok=True,
                usage=_numeric_usage(response.get("usage")),
                response_model=response.get("model"),
            )
            return response
        except Exception as exc:
            record["error_type"] = type(exc).__name__
            raise
        finally:
            record["latency_ms"] = int((time.monotonic() - started) * 1000)
            self.attempts.append(record)

    def summary(self) -> dict[str, Any]:
        candidate_ids = sorted(
            {
                item
                for prompt in self.tool_prompts
                for item in prompt["method_candidates"]
            }
        )
        selected_ids = sorted(
            {
                item
                for prompt in self.tool_prompts
                for item in prompt["selected_method_ids"]
            }
        )
        read_successes = max(
            (
                prompt["read_method_successes_observed"]
                for prompt in self.tool_prompts
            ),
            default=0,
        )
        usage_totals: Counter[str] = Counter()
        for attempt in self.attempts:
            for key, value in _flatten_usage(attempt["usage"]).items():
                usage_totals[key] += value
        return {
            "model_request_count": sum(self.role_counts.values()),
            "roles": dict(self.role_counts),
            "http_attempts": len(self.attempts),
            "failed_http_attempts": sum(
                not attempt["ok"] for attempt in self.attempts
            ),
            "max_input_byte_upper_bound": max(
                (
                    attempt["input_byte_upper_bound"]
                    for attempt in self.attempts
                ),
                default=0,
            ),
            "max_tokens_requested": 4096,
            "method_candidates_visible": candidate_ids,
            "read_method_exposed_calls": sum(
                prompt["read_method_exposed"] for prompt in self.tool_prompts
            ),
            "selected_method_ids": selected_ids,
            "read_method_successes": read_successes,
            "usage_totals": dict(usage_totals),
            "attempts": self.attempts,
        }


def _build_s2(temp_root: Path) -> Path:
    manifest = _load_manifest()
    s1_db = temp_root / "s1.db"
    s2_db = temp_root / "s2.db"
    _publish_seed(s1_db)
    dynamo_meta = _snapshot_metadata(DYNAMO_SNAPSHOT.read_bytes())
    _run_s1(s1_db, DYNAMO_SNAPSHOT, dynamo_meta)
    shutil.copy2(s1_db, s2_db)
    _run_s2_jobs(s2_db, manifest, _collector_jobs())
    return s2_db


def _entity_types(db_path: Path) -> dict[str, str]:
    os.environ["G02_DB_PATH"] = str(db_path)
    from app.db.database import connect

    with connect() as conn:
        return {
            row["entity_id"]: row["entity_type"]
            for row in conn.execute("SELECT entity_id,entity_type FROM entities")
        }


def _run_trial(
    *,
    task: dict[str, Any],
    arm: str,
    method_enabled: bool,
    s2_db: Path,
    temp_root: Path,
    order: int,
) -> dict[str, Any]:
    trial_db = temp_root / f"{task['case_id']}-{arm}.db"
    audit_path = temp_root / f"{task['case_id']}-{arm}-audit.jsonl"
    shutil.copy2(s2_db, trial_db)
    os.environ["G02_DB_PATH"] = str(trial_db)
    os.environ["AGENT_METHOD_RESOURCES_ENABLED"] = (
        "true" if method_enabled else "false"
    )
    os.environ["AGENT_EXECUTION_LOG_PATH"] = str(audit_path)
    os.environ["RESEARCH_COLLECTION_ENABLED"] = "false"
    os.environ.pop("RESEARCH_COLLECTION_CONFIG", None)
    for key, value in MODEL_LIMITS.items():
        os.environ[key] = value

    from fastapi.testclient import TestClient
    import app.agent.service as agent_service
    from app.main import app

    config = AgentConfig.from_env()
    recorded: dict[str, Any] = {}

    def factory(current_config: AgentConfig) -> _RecordingModelClient:
        client = _RecordingModelClient(current_config)
        recorded["client"] = client
        return client

    original = agent_service.OpenAICompatibleModelClient
    agent_service.OpenAICompatibleModelClient = factory
    if hasattr(app.state, "research_service"):
        del app.state.research_service
    started = time.monotonic()
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/research/run",
                json=agent_request_for(task),
            )
        elapsed_ms = int((time.monotonic() - started) * 1000)
        body = response.json()
    finally:
        agent_service.OpenAICompatibleModelClient = original
        if hasattr(app.state, "research_service"):
            del app.state.research_service

    assertion_messages: list[str] = []
    hard_messages: list[str] = []
    audit: dict[str, Any] | None = None
    if audit_path.is_file():
        lines = [
            line for line in audit_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if lines:
            audit = json.loads(lines[-1])
    if isinstance(body, dict) and "task_id" in body:
        assertion_messages, hard_messages = assertion_errors(
            task,
            body,
            audit=audit,
            entity_types=_entity_types(trial_db),
        )

    model_summary = recorded["client"].summary()
    return {
        "case_id": task["case_id"],
        "arm": arm,
        "order": order,
        "method_resources_enabled": method_enabled,
        "http_status": response.status_code,
        "agent_status": body.get("status"),
        "latency_ms": elapsed_ms,
        "model": config.llm_model,
        "endpoint": config.llm_base_url,
        "limits": {
            "max_output_tokens": config.llm_max_output_tokens,
            "max_input_byte_upper_bound": config.llm_max_input_tokens,
            "max_retries": config.llm_max_retries,
            "llm_timeout_seconds": config.llm_timeout_seconds,
            "research_timeout_seconds": config.research_timeout_seconds,
        },
        "model_usage": model_summary,
        "assertion_errors": assertion_messages,
        "hard_errors": hard_messages,
        "host_audit": {
            "protocol_error_count": (
                int(audit.get("protocol_error_count") or 0)
                if isinstance(audit, dict)
                else 0
            ),
            "protocol_events": (
                list(audit.get("protocol_events") or [])
                if isinstance(audit, dict)
                else []
            ),
            "method_events": (
                list(audit.get("method_events") or [])
                if isinstance(audit, dict)
                else []
            ),
        },
        "answer": {
            "summary": body.get("summary"),
            "status": body.get("status"),
            "sections": body.get("sections"),
            "comparison": body.get("comparison"),
            "citations": body.get("citations"),
            "missing_information": body.get("missing_information"),
            "warnings": body.get("warnings"),
            "steps": [
                {
                    "tool_name": step.get("tool_name"),
                    "status": step.get("status"),
                    "input_summary": step.get("input_summary"),
                    "output_summary": step.get("output_summary"),
                    "error": step.get("error"),
                    "evidence_ids": step.get("evidence_ids"),
                }
                for step in body.get("steps") or []
                if isinstance(step, dict)
            ],
            "error": body.get("error"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output_path = Path(args.output).resolve()

    saved_env = {key: os.environ.get(key) for key in ENV_KEYS_TO_RESTORE}
    tasks = {task["case_id"]: task for task in load_tasks()}
    if set(SELECTED) - set(tasks):
        raise SystemExit("Selected TASK-014 cases are missing")

    with tempfile.TemporaryDirectory(
        prefix=".task014-deepseek-", dir=ROOT
    ) as temp:
        temp_root = Path(temp)
        print("TASK014_PILOT phase=build-s2", file=sys.stderr, flush=True)
        s2_db = _build_s2(temp_root)

        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        os.environ["RESEARCH_COLLECTION_ENABLED"] = "false"
        os.environ.pop("RESEARCH_COLLECTION_CONFIG", None)
        config = AgentConfig.from_env()
        if (
            not config.llm_configured
            or config.llm_model != "deepseek-chat"
            or config.llm_base_url.rstrip("/") != "https://api.deepseek.com"
        ):
            raise SystemExit("Configured DeepSeek pilot endpoint is unavailable")

        results: list[dict[str, Any]] = []
        stopped = False
        stop_reason = None
        order = 0
        for case_id, arms in PAIRS:
            for arm, enabled in arms:
                order += 1
                if stopped:
                    results.append(
                        {
                            "case_id": case_id,
                            "arm": arm,
                            "order": order,
                            "status": "NOT_RUN_AFTER_STOP",
                            "reason": stop_reason,
                        }
                    )
                    continue
                print(
                    f"TASK014_PILOT request={order}/6 case={case_id} arm={arm}",
                    file=sys.stderr,
                    flush=True,
                )
                result = _run_trial(
                    task=tasks[case_id],
                    arm=arm,
                    method_enabled=enabled,
                    s2_db=s2_db,
                    temp_root=temp_root,
                    order=order,
                )
                results.append(result)
                if (
                    result["http_status"] != 200
                    or result["agent_status"] == "failed"
                    or result["answer"].get("error")
                ):
                    stopped = True
                    stop_reason = "HTTP_OR_LLM_FAILURE"
                elif result["hard_errors"]:
                    stopped = True
                    stop_reason = "HARD_ASSERTION_FAILURE"
                time.sleep(0.5)

        payload = {
            "authorization": {
                "scope": "three paired cases, six research requests",
                "budget_cap_override": (
                    "user waived the CNY 5 cap; existing DeepSeek endpoint/model only"
                ),
                "network": "only existing DeepSeek /chat/completions",
                "formal_db_read": False,
            },
            "control": {
                "positive_order": [
                    {"order": item["order"], "case_id": item["case_id"], "arm": item["arm"]}
                    for item in results
                ],
                "A": "method resources disabled",
                "B": "method resources enabled; read optional",
                "model": config.llm_model,
                "endpoint": config.llm_base_url,
                "max_output_tokens": 4096,
                "max_input_byte_upper_bound": 65536,
                "max_retries": 1,
                "llm_timeout_seconds": 60,
                "research_timeout_seconds": 180,
                "initial_balance_or_price_available": False,
            },
            "stop_reason": stop_reason,
            "results": results,
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
