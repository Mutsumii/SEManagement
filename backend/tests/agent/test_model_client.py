"""Tests for synchronous OpenAICompatibleModelClient and LLM failure semantics."""
from __future__ import annotations

import http.client
import io
import json
import urllib.error
import pytest

from app.agent.config import AgentConfig
from app.agent.model_client import (
    LLMUnavailableError,
    OpenAICompatibleModelClient,
    extract_json_object,
)


def test_is_configured_checks_remote_vs_local_providers() -> None:
    empty_cfg = AgentConfig()
    assert OpenAICompatibleModelClient(empty_cfg).is_configured() is False

    no_key_remote = AgentConfig(
        llm_provider="openai",
        llm_base_url="https://api.openai.com/v1",
        llm_model="gpt-4o-mini",
        llm_api_key="",
    )
    assert OpenAICompatibleModelClient(no_key_remote).is_configured() is False

    local_ollama = AgentConfig(
        llm_provider="ollama",
        llm_base_url="http://127.0.0.1:11434/v1",
        llm_model="qwen2.5:14b",
        llm_api_key="",
    )
    assert OpenAICompatibleModelClient(local_ollama).is_configured() is True


def test_unconfigured_client_raises_llm_unavailable() -> None:
    client = OpenAICompatibleModelClient(AgentConfig())
    with pytest.raises(LLMUnavailableError) as exc_info:
        client.complete_json(system_prompt="sys", user_prompt="usr")
    assert exc_info.value.retryable is False


def test_extract_json_object_handles_raw_and_fenced_json() -> None:
    assert extract_json_object('{"a": 1}') == {"a": 1}
    assert extract_json_object('```json\n{"action": "finish"}\n```') == {
        "action": "finish"
    }
    assert extract_json_object('Prefix text {"ok": true} trailing') == {"ok": True}
    assert extract_json_object('{"action": "finish",}') == {"action": "finish"}
    assert extract_json_object('{"text": "line\nbreak", "ok": true}') == {
        "text": "line\nbreak",
        "ok": True,
    }
    with pytest.raises(ValueError):
        extract_json_object("plain non-json text")


def test_client_retries_once_on_transient_503_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = AgentConfig(
        llm_provider="openai",
        llm_base_url="https://llm.example.invalid/v1",
        llm_api_key="test-key",
        llm_model="test-model",
        llm_max_retries=1,
    )
    client = OpenAICompatibleModelClient(cfg)
    attempts = {"count": 0}

    class _FakeResp:
        def __init__(self, payload: dict) -> None:
            self._bytes = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._bytes

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=None):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise urllib.error.HTTPError(
                req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b"busy")
            )
        return _FakeResp(
            {"choices": [{"message": {"content": '{"action": "finish", "reason": "done"}'}}]}
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = client.complete_json(system_prompt="sys", user_prompt="usr")
    assert result == {"action": "finish", "reason": "done"}
    assert attempts["count"] == 2


def test_client_retries_truncated_http_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = AgentConfig(
        llm_provider="openai",
        llm_base_url="https://llm.example.invalid/v1",
        llm_api_key="test-key",
        llm_model="test-model",
        llm_max_retries=1,
    )
    client = OpenAICompatibleModelClient(cfg)
    attempts = {"count": 0}

    def fake_post_json(*args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise http.client.IncompleteRead(b"")
        return {
            "choices": [
                {"message": {"content": '{"action": "finish", "reason": "retried"}'}}
            ]
        }

    monkeypatch.setattr(client, "_post_json", fake_post_json)
    result = client.complete_json(system_prompt="sys", user_prompt="usr")
    assert result == {"action": "finish", "reason": "retried"}
    assert attempts["count"] == 2


def test_client_retries_malformed_json_with_repair_instruction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = AgentConfig(
        llm_provider="openai",
        llm_base_url="https://llm.example.invalid/v1",
        llm_api_key="test-key",
        llm_model="test-model",
        llm_max_retries=1,
    )
    client = OpenAICompatibleModelClient(cfg)
    payloads: list[dict] = []

    def fake_post_json(url, headers, body, timeout):
        payloads.append(body)
        if len(payloads) == 1:
            return {"choices": [{"message": {"content": "not valid json"}}]}
        return {
            "choices": [
                {"message": {"content": '{"action": "finish", "reason": "repaired"}'}}
            ]
        }

    monkeypatch.setattr(client, "_post_json", fake_post_json)
    result = client.complete_json(system_prompt="sys", user_prompt="usr")
    assert result == {"action": "finish", "reason": "repaired"}
    assert "上一次响应不是可解析的 JSON" in payloads[1]["messages"][1]["content"]
