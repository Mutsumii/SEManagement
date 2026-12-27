"""TASK-014 real-model pilot controls and hard per-request limits."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.agent import AgentConfig, AgentService, build_default_registry
from app.agent.model_client import (
    LLMUnavailableError,
    OpenAICompatibleModelClient,
)
from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)


def test_model_client_applies_hard_input_and_output_bounds() -> None:
    client = OpenAICompatibleModelClient(
        AgentConfig(
            llm_provider="openai_compatible",
            llm_base_url="https://example.invalid",
            llm_api_key="local-test",
            llm_model="local-test",
            llm_max_output_tokens=123,
            llm_max_input_tokens=10000,
        )
    )
    captured: dict = {}

    def fake_post(url, headers, body, timeout):
        captured.update(body)
        return {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }

    client._post_json = fake_post  # type: ignore[method-assign]
    assert client.complete_json(system_prompt="s", user_prompt="u") == {}
    assert captured["max_tokens"] == 123

    too_small = OpenAICompatibleModelClient(
        AgentConfig(
            llm_provider="openai_compatible",
            llm_base_url="https://example.invalid",
            llm_api_key="local-test",
            llm_model="local-test",
            llm_max_input_tokens=256,
        )
    )
    called = False

    def should_not_run(*_args):
        nonlocal called
        called = True
        return {}

    too_small._post_json = should_not_run  # type: ignore[method-assign]
    with pytest.raises(LLMUnavailableError) as error:
        too_small.complete_json(
            system_prompt="s",
            user_prompt="x" * 1000,
        )
    assert error.value.retryable is False
    assert "hard byte upper bound" in str(error.value)
    assert called is False


class _CaptureModel:
    def __init__(self) -> None:
        self.tool_prompts: list[dict] = []
        self.tool_step = 0

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, user_prompt: str, **_kwargs):
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["goodput capacity"],
                "target_entity_types": ["technology"],
                "dimensions": [],
                "plan": [{"step_id": "plan-1", "description": "核查方法可见性"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.tool_prompts.append(json.loads(user_prompt))
            self.tool_step += 1
            if self.tool_step == 1:
                return {"action": "finish", "reason": "完成方法可见性检查"}
            return {"action": "finish", "reason": "结束"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            return {
                "summary": "完成。",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise AssertionError("Unexpected prompt")


def test_method_resource_switch_hides_catalog_and_read_action() -> None:
    query = "请核对 request_goodput 和最大容量判断的方法边界。"

    disabled_model = _CaptureModel()
    disabled = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=disabled_model,
        config=AgentConfig(method_resources_enabled=False),
    ).run({"query": query})
    disabled_prompt = disabled_model.tool_prompts[0]
    assert disabled_prompt["method_candidates"] == []
    assert "read_method" not in {
        item["action"]
        for item in disabled_prompt["available_internal_actions"]
    }
    assert disabled.status in {"completed", "partial"}

    enabled_model = _CaptureModel()
    AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=enabled_model,
        config=AgentConfig(method_resources_enabled=True),
    ).run({"query": query})
    enabled_prompt = enabled_model.tool_prompts[0]
    assert enabled_prompt["method_candidates"]
    assert "read_method" in {
        item["action"]
        for item in enabled_prompt["available_internal_actions"]
    }
