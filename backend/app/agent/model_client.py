"""Unified synchronous LLM adapter layer for the G02 Research Agent (Section 7.8).

- Supports any OpenAI-compatible HTTP chat completions endpoint (OpenAI, DeepSeek,
  Qwen/DashScope, SiliconFlow, Ollama, vLLM, LocalAI, etc.) using Python stdlib
  so no extra vendor SDK dependency is forced onto teammates.
- Enforces frozen timeout (<= 60s) and retry (<= 1) bounds.
- Never fabricates preset answers when the model service is unconfigured or unavailable;
  raises `LLMUnavailableError` so AgentService returns `status="failed"` with `LLM_UNAVAILABLE`.
"""
from __future__ import annotations

import http.client
import json
import logging
import re
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Protocol, runtime_checkable

from .config import AgentConfig

logger = logging.getLogger("g02.agent.model_client")

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", re.DOTALL)


class LLMUnavailableError(RuntimeError):
    """Raised when the configured LLM service is missing, unreachable, or fails."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


@runtime_checkable
class ModelClient(Protocol):
    """Minimal synchronous LLM interface consumed by Planner, Executor, and ResultBuilder."""

    def is_configured(self) -> bool:
        """Return whether model configuration is present without calling the remote API."""
        ...

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        """Synchronously invoke the LLM and return a parsed JSON object."""
        ...


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object from raw LLM content, tolerating optional markdown fences."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("LLM returned empty response content.")

    def parse_candidate(candidate: str) -> dict[str, Any] | None:
        candidate = candidate.strip()
        variants = (
            candidate,
            re.sub(r",\s*([}\]])", r"\1", candidate),
        )
        decoder = json.JSONDecoder(strict=False)
        for variant in variants:
            try:
                parsed = json.loads(variant, strict=False)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
            for start, char in enumerate(variant):
                if char != "{":
                    continue
                try:
                    parsed, _end = decoder.raw_decode(variant[start:])
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    return parsed
        return None

    parsed = parse_candidate(text)
    if parsed is not None:
        return parsed

    fence_match = _JSON_FENCE_RE.search(text)
    if fence_match:
        parsed = parse_candidate(fence_match.group(1))
        if parsed is not None:
            return parsed

    parsed = parse_candidate(text)
    if parsed is not None:
        return parsed

    raise ValueError("LLM output did not contain a valid JSON object.")


class OpenAICompatibleModelClient:
    """Synchronous OpenAI-compatible Chat Completions client using urllib."""

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_env()
        self.call_records: list[dict[str, Any]] = []

    def is_configured(self) -> bool:
        return self.config.llm_configured

    def _chat_completions_url(self) -> str:
        base = self.config.llm_base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        if not self.is_configured():
            raise LLMUnavailableError(
                "LLM service is not configured. Please set LLM_BASE_URL, LLM_MODEL, and LLM_API_KEY.",
                retryable=False,
            )

        effective_timeout = self.config.llm_timeout_seconds
        if timeout_seconds is not None:
            effective_timeout = max(1.0, min(float(effective_timeout), float(timeout_seconds)))

        url = self._chat_completions_url()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.config.llm_api_key:
            headers["Authorization"] = f"Bearer {self.config.llm_api_key}"

        body: dict[str, Any] = {
            "model": self.config.llm_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        if self.config.llm_max_output_tokens is not None:
            body["max_tokens"] = self.config.llm_max_output_tokens

        max_attempts = 1 + self.config.llm_max_retries
        last_error: LLMUnavailableError | None = None

        current_user_prompt = user_prompt
        for attempt in range(1, max_attempts + 1):
            if self.config.llm_max_input_tokens is not None:
                input_upper_bound = len(
                    json.dumps(
                        body["messages"],
                        ensure_ascii=False,
                    ).encode("utf-8")
                )
                if input_upper_bound > self.config.llm_max_input_tokens:
                    raise LLMUnavailableError(
                        "LLM input exceeds the configured hard byte upper bound.",
                        retryable=False,
                    )
            call_started = time.monotonic()
            try:
                raw_response = self._post_json(url, headers, body, effective_timeout)
                content = self._extract_message_content(raw_response)
                parsed_obj = extract_json_object(content)
                usage = raw_response.get("usage") if isinstance(raw_response.get("usage"), dict) else {}
                self.call_records.append(
                    {
                        "requested_model": self.config.llm_model,
                        "returned_model": raw_response.get("model"),
                        "response_id": raw_response.get("id"),
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                        "latency_ms": int((time.monotonic() - call_started) * 1000),
                        "attempt": attempt,
                        "ok": True,
                        "error": None,
                    }
                )
                return parsed_obj
            except urllib.error.HTTPError as exc:
                status = exc.code
                self.call_records.append(
                    {
                        "requested_model": self.config.llm_model,
                        "returned_model": None,
                        "response_id": None,
                        "prompt_tokens": None,
                        "completion_tokens": None,
                        "total_tokens": None,
                        "latency_ms": int((time.monotonic() - call_started) * 1000),
                        "attempt": attempt,
                        "ok": False,
                        "error": f"HTTP_{status}",
                    }
                )
                # Some local/compatible providers reject response_format=json_object with 400
                if status == 400 and "response_format" in body and attempt < max_attempts:
                    body = {k: v for k, v in body.items() if k != "response_format"}
                    continue
                retryable = status in {408, 429, 500, 502, 503, 504}
                last_error = LLMUnavailableError(
                    f"LLM HTTP error (status={status}).",
                    retryable=retryable,
                )
                if not retryable or attempt >= max_attempts:
                    raise last_error from exc
            except (
                urllib.error.URLError,
                TimeoutError,
                socket.timeout,
                ConnectionError,
                http.client.IncompleteRead,
                http.client.RemoteDisconnected,
            ) as exc:
                last_error = LLMUnavailableError(
                    f"LLM request failed, disconnected, or timed out: {type(exc).__name__}.",
                    retryable=True,
                )
                if attempt >= max_attempts:
                    raise last_error from exc
            except ValueError as exc:
                last_error = LLMUnavailableError(
                    f"LLM returned malformed JSON payload: {exc}",
                    retryable=True,
                )
                if attempt >= max_attempts:
                    raise last_error from exc
                current_user_prompt += (
                    "\n\n上一次响应不是可解析的 JSON。"
                    "请重新输出一个完整 JSON 对象，禁止 Markdown、注释、尾随逗号和额外文字。"
                )
                body = {
                    **body,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": current_user_prompt},
                    ],
                }

            time.sleep(0.3)

        assert last_error is not None
        raise last_error

    def _post_json(
        self,
        url: str,
        headers: dict[str, str],
        body: dict[str, Any],
        timeout: float,
    ) -> dict[str, Any]:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=encoded, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_bytes = response.read()
        data = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected top-level JSON object from LLM endpoint.")
        return data

    @staticmethod
    def _extract_message_content(response_json: dict[str, Any]) -> str:
        choices = response_json.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ValueError("LLM response missing non-empty 'choices'.")
        first = choices[0]
        if not isinstance(first, dict):
            raise ValueError("LLM response choices[0] must be an object.")
        message = first.get("message")
        if not isinstance(message, dict):
            raise ValueError("LLM response missing choices[0].message.")
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            ]
            return "\n".join(parts)
        raise ValueError("LLM response choices[0].message.content is empty or unsupported.")
