"""Fail-closed offline cost preflight for the authorized TASK-014 pilot."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.agent.config import AgentConfig  # noqa: E402


REQUIRED_RATES = (
    "DEEPSEEK_INPUT_CACHE_MISS_CNY_PER_MTOK",
    "DEEPSEEK_OUTPUT_CNY_PER_MTOK",
    "DEEPSEEK_MAX_OUTPUT_TOKENS",
)


def main() -> None:
    config = AgentConfig.from_env()
    model_client_source = (
        BACKEND / "app" / "agent" / "model_client.py"
    ).read_text(encoding="utf-8")
    missing = [name for name in REQUIRED_RATES if not os.getenv(name)]
    blockers = []
    if config.llm_provider.casefold() != "openai_compatible":
        blockers.append("unexpected_provider")
    if config.llm_base_url.rstrip("/") != "https://api.deepseek.com":
        blockers.append("unexpected_endpoint")
    if config.llm_model != "deepseek-chat":
        blockers.append("unexpected_model")
    if not config.llm_api_key:
        blockers.append("api_key_missing")
    if missing:
        blockers.append("verified_rate_or_output_cap_missing")
    if (
        "max_tokens" not in model_client_source
        and "max_completion_tokens" not in model_client_source
    ):
        blockers.append("client_does_not_force_max_output_tokens")
    if "max_input_tokens" not in model_client_source:
        blockers.append("client_does_not_force_max_input_tokens")

    result = {
        "authorized_budget_cny": "5.00",
        "provider": config.llm_provider,
        "endpoint": config.llm_base_url,
        "model": config.llm_model,
        "api_key_present": bool(config.llm_api_key),
        "missing_offline_rate_or_cap_variables": missing,
        "http_attempt_bound": {
            "max_retries": config.llm_max_retries,
            "max_attempts_per_model_request": 1 + config.llm_max_retries,
        },
        "timeout_seconds": {
            "llm": config.llm_timeout_seconds,
            "research": config.research_timeout_seconds,
        },
        "paid_requests_sent": 0,
        "spent_cny_upper_bound": "0.00",
        "status": "BLOCKED" if blockers else "READY",
        "blockers": blockers,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if blockers:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
