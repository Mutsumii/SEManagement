"""Frozen runtime configuration and execution bounds for the G02 Research Agent.

All limits strictly follow Section 7.7 and Section 7.8 of
docs/architecture/G02_开发接口与任务交接规范_v1.3.md.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from ..core.config import load_project_env

# Frozen contract upper bounds (Section 7.7 & 7.8)
MAX_TOOL_CALLS: int = 8
MAX_SUPPLEMENT_ROUNDS: int = 2
MAX_TOOL_TIMEOUT_SECONDS: int = 10
MAX_LLM_TIMEOUT_SECONDS: int = 60
MAX_RESEARCH_TIMEOUT_SECONDS: int = 180
MAX_LLM_RETRIES: int = 1
MAX_LLM_OUTPUT_TOKENS: int = 32768
MAX_LLM_INPUT_TOKENS: int = 262144

# Legacy read-only tools remain frozen; recommend_entities is the explicit upgrade extension.
ALLOWED_TOOL_NAMES: tuple[str, ...] = (
    "search_knowledge",
    "get_entity",
    "get_evidence",
    "compare_entities",
    "recommend_entities",
)

# Frozen MVP standard comparison attribute keys (Section 21.3)
STANDARD_COMPARISON_DIMENSIONS: dict[str, dict[str, str | None]] = {
    "memory_capacity_gb": {"display_name": "显存容量", "unit": "GB", "type": "number"},
    "memory_bandwidth_tb_s": {"display_name": "显存带宽", "unit": "TB/s", "type": "number"},
    "interconnect": {"display_name": "互联技术", "unit": None, "type": "string"},
    "power_consumption_w": {"display_name": "功耗", "unit": "W", "type": "number"},
    "compute_precision": {"display_name": "计算精度支持", "unit": None, "type": "string"},
    "software_ecosystem": {"display_name": "软件生态", "unit": None, "type": "string"},
}


def _bounded_int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value


def _optional_bounded_int_env(
    name: str,
    minimum: int,
    maximum: int,
) -> int | None:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return None
    try:
        value = int(raw.strip())
    except ValueError:
        return None
    if value < minimum or value > maximum:
        return None
    return value


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class AgentConfig:
    """Runtime settings for LLM access and bounded Agent execution.

    Timeout and retry ceilings cannot exceed the frozen v1.3 contract limits.
    """

    llm_provider: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: int = MAX_LLM_TIMEOUT_SECONDS
    llm_max_retries: int = MAX_LLM_RETRIES
    llm_max_output_tokens: int | None = None
    llm_max_input_tokens: int | None = None
    tool_timeout_seconds: int = MAX_TOOL_TIMEOUT_SECONDS
    research_timeout_seconds: int = MAX_RESEARCH_TIMEOUT_SECONDS
    max_tool_calls: int = MAX_TOOL_CALLS
    max_supplement_rounds: int = MAX_SUPPLEMENT_ROUNDS
    method_resources_enabled: bool = True
    method_auto_route_enabled: bool = True
    use_mock_tools: bool = False
    execution_log_path: str | None = None

    def __post_init__(self) -> None:
        if not (1 <= self.llm_timeout_seconds <= MAX_LLM_TIMEOUT_SECONDS):
            raise ValueError(
                f"llm_timeout_seconds must be between 1 and {MAX_LLM_TIMEOUT_SECONDS}"
            )
        if not (0 <= self.llm_max_retries <= MAX_LLM_RETRIES):
            raise ValueError(
                f"llm_max_retries must be between 0 and {MAX_LLM_RETRIES}"
            )
        if self.llm_max_output_tokens is not None and not (
            64 <= self.llm_max_output_tokens <= MAX_LLM_OUTPUT_TOKENS
        ):
            raise ValueError(
                "llm_max_output_tokens must be between 64 and 32768"
            )
        if self.llm_max_input_tokens is not None and not (
            256 <= self.llm_max_input_tokens <= MAX_LLM_INPUT_TOKENS
        ):
            raise ValueError(
                "llm_max_input_tokens must be between 256 and 262144"
            )
        if not (1 <= self.tool_timeout_seconds <= MAX_TOOL_TIMEOUT_SECONDS):
            raise ValueError(
                f"tool_timeout_seconds must be between 1 and {MAX_TOOL_TIMEOUT_SECONDS}"
            )
        if not (1 <= self.research_timeout_seconds <= MAX_RESEARCH_TIMEOUT_SECONDS):
            raise ValueError(
                f"research_timeout_seconds must be between 1 and {MAX_RESEARCH_TIMEOUT_SECONDS}"
            )
        if not (1 <= self.max_tool_calls <= MAX_TOOL_CALLS):
            raise ValueError(f"max_tool_calls must be between 1 and {MAX_TOOL_CALLS}")
        if not (0 <= self.max_supplement_rounds <= MAX_SUPPLEMENT_ROUNDS):
            raise ValueError(
                f"max_supplement_rounds must be between 0 and {MAX_SUPPLEMENT_ROUNDS}"
            )

    @property
    def llm_configured(self) -> bool:
        """Return whether minimum LLM connection settings are present (no network call)."""
        has_endpoint = bool(self.llm_base_url.strip()) and bool(self.llm_model.strip())
        if not has_endpoint:
            return False
        provider = self.llm_provider.strip().lower()
        if provider in {"ollama", "local", "vllm", "lmstudio"}:
            return True
        return bool(self.llm_api_key.strip())

    @classmethod
    def from_env(cls) -> "AgentConfig":
        """Load AgentConfig from environment variables with contract ceiling enforcement."""
        load_project_env()
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", "").strip(),
            llm_base_url=os.getenv("LLM_BASE_URL", "").strip(),
            llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
            llm_model=os.getenv("LLM_MODEL", "").strip(),
            llm_timeout_seconds=_bounded_int_env(
                "LLM_TIMEOUT_SECONDS", MAX_LLM_TIMEOUT_SECONDS, 1, MAX_LLM_TIMEOUT_SECONDS
            ),
            llm_max_retries=_bounded_int_env(
                "LLM_MAX_RETRIES", MAX_LLM_RETRIES, 0, MAX_LLM_RETRIES
            ),
            llm_max_output_tokens=_optional_bounded_int_env(
                "LLM_MAX_OUTPUT_TOKENS", 64, MAX_LLM_OUTPUT_TOKENS
            ),
            llm_max_input_tokens=_optional_bounded_int_env(
                "LLM_MAX_INPUT_TOKENS", 256, MAX_LLM_INPUT_TOKENS
            ),
            tool_timeout_seconds=_bounded_int_env(
                "TOOL_TIMEOUT_SECONDS", MAX_TOOL_TIMEOUT_SECONDS, 1, MAX_TOOL_TIMEOUT_SECONDS
            ),
            research_timeout_seconds=_bounded_int_env(
                "RESEARCH_TIMEOUT_SECONDS",
                MAX_RESEARCH_TIMEOUT_SECONDS,
                1,
                MAX_RESEARCH_TIMEOUT_SECONDS,
            ),
            max_tool_calls=MAX_TOOL_CALLS,
            max_supplement_rounds=MAX_SUPPLEMENT_ROUNDS,
            method_resources_enabled=_bool_env(
                "AGENT_METHOD_RESOURCES_ENABLED", default=True
            ),
            method_auto_route_enabled=_bool_env(
                "AGENT_METHOD_AUTO_ROUTE_ENABLED", default=True
            ),
            use_mock_tools=_bool_env("AGENT_USE_MOCK_TOOLS", default=False),
            execution_log_path=os.getenv("AGENT_EXECUTION_LOG_PATH") or None,
        )
