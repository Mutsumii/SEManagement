"""Repository paths shared by the test harness and deployment scripts."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
TASKS_PATH = ROOT / "evaluation" / "tasks" / "agent_tasks.jsonl"
RESULTS_DIR = ROOT / "evaluation" / "results"
FIXTURES = ROOT / "tests" / "fixtures"

LEGACY_TOOL_NAMES = (
    "search_knowledge",
    "get_entity",
    "get_evidence",
    "compare_entities",
)
TOOL_NAMES = (*LEGACY_TOOL_NAMES, "recommend_entities")

FROZEN_ERROR_CODES = (
    "VALIDATION_ERROR",
    "ENTITY_NOT_FOUND",
    "EVIDENCE_NOT_FOUND",
    "IMPORT_PREVIEW_NOT_FOUND",
    "DUPLICATE_ENTITY",
    "PUBLISH_CONFLICT",
    "DATABASE_ERROR",
    "LLM_UNAVAILABLE",
    "TOOL_TIMEOUT",
    "INTERNAL_ERROR",
)

REQUIRED_ENV_ASSIGNMENTS = (
    "LLM_PROVIDER=",
    "LLM_BASE_URL=",
    "LLM_API_KEY=",
    "LLM_MODEL=",
    "LLM_TIMEOUT_SECONDS=60",
    "LLM_MAX_RETRIES=1",
    "TOOL_TIMEOUT_SECONDS=10",
    "RESEARCH_TIMEOUT_SECONDS=180",
)

FIXTURE_EVIDENCE_IDS = frozenset({"evidence-demo-001", "evidence-demo-002"})
FIXTURE_ENTITY_IDS = frozenset({"product-demo-a", "product-demo-b"})

HEALTH_REQUESTS = 20
HEALTH_P95_MS = 1000
HEALTH_MAX_MS = 3000
ENTITY_REQUESTS = 10
ENTITY_P95_MS = 2000
MAX_TOOL_CALLS = 8
