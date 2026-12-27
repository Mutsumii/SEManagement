"""Whitelist ToolRegistry for the G02 Research Agent (Section 6.7).

Enforces:
- Strict 4-tool read-only whitelist (search_knowledge, get_entity, get_evidence, compare_entities)
- Synchronous execution contract (Section 6.6)
- Pydantic parameter validation against frozen contracts/tools/*.schema.json
- ToolResult contract validation against contracts/tool-result.schema.json & *.result.schema.json
- Per-call timeout enforcement (TOOL_TIMEOUT_SECONDS <= 10s)
- Per-task call budget enforcement (MAX_TOOL_CALLS <= 8)
- Secret-free structured execution logs
"""
from __future__ import annotations

import inspect
import logging
import time
import typing
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from .config import (
    ALLOWED_TOOL_NAMES,
    MAX_TOOL_CALLS,
    MAX_TOOL_TIMEOUT_SECONDS,
)
from .schemas import (
    TOOL_INPUT_MODELS,
    ErrorDetail,
    ToolName,
    ToolResult,
)

logger = logging.getLogger("g02.agent.registry")


class ToolNotAllowedError(ValueError):
    """Raised when attempting to register or call a tool outside the frozen whitelist."""


@dataclass(frozen=True)
class RegisteredTool:
    name: ToolName
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any], Any]


@dataclass(frozen=True)
class ToolCallLog:
    tool_name: str
    arguments_summary: str
    ok: bool
    latency_ms: int
    evidence_ids: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "arguments_summary": self.arguments_summary,
            "ok": self.ok,
            "latency_ms": self.latency_ms,
            "evidence_ids": list(self.evidence_ids),
            "missing_fields": list(self.missing_fields),
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "error_message": self.error_message,
        }


def _summarize_arguments(arguments: dict[str, Any]) -> str:
    """Create a concise, secret-safe summary of tool arguments for logs."""
    if not isinstance(arguments, dict):
        return "<invalid-arguments>"
    parts: list[str] = []
    for k, v in arguments.items():
        if any(secret in k.lower() for secret in ("key", "token", "secret", "password")):
            parts.append(f"{k}=<redacted>")
            continue
        rendered = repr(v)
        if len(rendered) > 120:
            rendered = rendered[:117] + "..."
        parts.append(f"{k}={rendered}")
    return ", ".join(parts)


def _adapt_handler_input(
    tool_name: str,
    validated_contract_input: BaseModel,
    registered_input_model: type[BaseModel],
    handler: Callable[[Any], Any],
) -> Any:
    """Adapt validated arguments to Member 4's expected input type seamlessly.

    Always validates against our frozen contract schema first, then instantiates
    either the caller-supplied input_model or the handler's annotated Pydantic
    model if it differs, ensuring zero coupling across module boundaries.
    """
    payload = validated_contract_input.model_dump()
    if registered_input_model is not type(validated_contract_input):
        if isinstance(registered_input_model, type) and issubclass(
            registered_input_model, BaseModel
        ):
            return registered_input_model.model_validate(payload)

    # Check if handler explicitly annotates a different Pydantic BaseModel subclass
    try:
        hints = typing.get_type_hints(handler)
        sig = inspect.signature(handler)
        params = list(sig.parameters.values())
        if params:
            first_name = params[0].name
            annotated = hints.get(first_name)
            if (
                isinstance(annotated, type)
                and issubclass(annotated, BaseModel)
                and annotated is not type(validated_contract_input)
            ):
                return annotated.model_validate(payload)
            if annotated is dict:
                return payload
    except Exception:
        pass

    return validated_contract_input


def _normalize_tool_result(tool_name: ToolName, raw_result: Any) -> ToolResult:
    """Normalize a ToolResult (our Pydantic model, Member 4's model, or dict)."""
    if isinstance(raw_result, ToolResult):
        # Re-validate to ensure tool_name and nested data match frozen schema
        dumped = raw_result.model_dump(mode="json")
    elif isinstance(raw_result, BaseModel):
        dumped = raw_result.model_dump(mode="json")
    elif isinstance(raw_result, dict):
        dumped = raw_result
    else:
        raise TypeError(
            f"Tool '{tool_name}' returned unsupported type {type(raw_result).__name__}"
        )

    result = ToolResult.model_validate(dumped)
    if result.tool_name != tool_name:
        raise ValueError(
            f"Tool '{tool_name}' returned mismatched tool_name '{result.tool_name}'"
        )
    return result


class ToolRegistry:
    """Frozen-interface whitelist registry for G02 professional tools (Section 6.7)."""

    def __init__(
        self,
        *,
        max_calls: int = MAX_TOOL_CALLS,
        timeout_seconds: float = MAX_TOOL_TIMEOUT_SECONDS,
        _shared_tools: dict[str, RegisteredTool] | None = None,
    ) -> None:
        if not (1 <= max_calls <= MAX_TOOL_CALLS):
            raise ValueError(f"max_calls must be between 1 and {MAX_TOOL_CALLS}")
        if not (0 < timeout_seconds <= MAX_TOOL_TIMEOUT_SECONDS):
            raise ValueError(
                f"timeout_seconds must be in (0, {MAX_TOOL_TIMEOUT_SECONDS}]"
            )
        self._tools: dict[str, RegisteredTool] = (
            _shared_tools if _shared_tools is not None else {}
        )
        self.max_calls: int = max_calls
        self.timeout_seconds: float = timeout_seconds
        self._call_count: int = 0
        self._logs: list[ToolCallLog] = []

    def register(
        self,
        name: str,
        description: str,
        input_model: type[BaseModel] | None,
        handler: Callable[[Any], Any],
    ) -> None:
        """Register one of the 4 whitelisted read-only professional tools."""
        if name not in ALLOWED_TOOL_NAMES:
            raise ToolNotAllowedError(
                f"Tool '{name}' is not in the frozen whitelist: {ALLOWED_TOOL_NAMES}"
            )
        if not callable(handler):
            raise TypeError(f"Handler for tool '{name}' must be callable")
        if inspect.iscoroutinefunction(handler):
            raise TypeError(
                f"Tool '{name}' handler must be synchronous per Section 6.6 contract"
            )
        model = input_model or TOOL_INPUT_MODELS[name]
        self._tools[name] = RegisteredTool(
            name=name,  # type: ignore[arg-type]
            description=description,
            input_model=model,
            handler=handler,
        )

    def get(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[str]:
        return [name for name in ALLOWED_TOOL_NAMES if name in self._tools]

    @property
    def call_count(self) -> int:
        return self._call_count

    @property
    def remaining_budget(self) -> int:
        return max(0, self.max_calls - self._call_count)

    @property
    def logs(self) -> list[ToolCallLog]:
        return list(self._logs)

    def reset_session(self) -> None:
        self._call_count = 0
        self._logs.clear()

    def scoped(
        self,
        *,
        max_calls: int | None = None,
        timeout_seconds: float | None = None,
    ) -> "ToolRegistry":
        """Create an isolated per-task registry view sharing the registered handlers."""
        return ToolRegistry(
            max_calls=max_calls if max_calls is not None else self.max_calls,
            timeout_seconds=(
                timeout_seconds if timeout_seconds is not None else self.timeout_seconds
            ),
            _shared_tools=dict(self._tools),
        )

    def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Validate, execute synchronously within timeout/budget, and log a tool call."""
        if name not in ALLOWED_TOOL_NAMES:
            raise ToolNotAllowedError(
                f"Tool '{name}' is not allowed. Whitelist: {ALLOWED_TOOL_NAMES}"
            )

        tool_name: ToolName = name  # type: ignore[assignment]
        args_summary = _summarize_arguments(arguments)
        start = time.monotonic()

        if self._call_count >= self.max_calls:
            res = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="TOOL_BUDGET_EXCEEDED",
                    message=(
                        f"Maximum tool call limit ({self.max_calls}) reached for this task."
                    ),
                    retryable=False,
                ),
            )
            self._record_log(tool_name, args_summary, start, res)
            return res

        registered = self._tools.get(tool_name)
        if registered is None:
            res = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="TOOL_NOT_REGISTERED",
                    message=f"Whitelisted tool '{tool_name}' is not registered.",
                    retryable=False,
                ),
            )
            self._record_log(tool_name, args_summary, start, res)
            return res

        # Consume budget on every validated execution attempt against a registered tool
        self._call_count += 1

        if not isinstance(arguments, dict):
            res = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="VALIDATION_ERROR",
                    message="Tool arguments must be a JSON object.",
                    retryable=False,
                ),
            )
            self._record_log(tool_name, args_summary, start, res)
            return res

        # 1. Strict contract schema validation
        contract_model = TOOL_INPUT_MODELS[tool_name]
        try:
            validated_contract = contract_model.model_validate(arguments)
        except ValidationError as exc:
            err_msg = "; ".join(
                f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
                for e in exc.errors()[:5]
            )
            res = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="VALIDATION_ERROR",
                    message=f"Invalid parameters for '{tool_name}': {err_msg}",
                    retryable=False,
                ),
            )
            self._record_log(tool_name, args_summary, start, res)
            return res

        # 2. Adapt input to registered handler's signature/model
        try:
            handler_arg = _adapt_handler_input(
                tool_name, validated_contract, registered.input_model, registered.handler
            )
        except Exception as exc:
            res = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="VALIDATION_ERROR",
                    message=f"Failed to adapt arguments for '{tool_name}': {exc}",
                    retryable=False,
                ),
            )
            self._record_log(tool_name, args_summary, start, res)
            return res

        # 3. Execute synchronously with strict non-blocking timeout teardown
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(registered.handler, handler_arg)
        try:
            raw_result = future.result(timeout=self.timeout_seconds)
            executor.shutdown(wait=False)
        except FuturesTimeoutError:
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            res = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="TOOL_TIMEOUT",
                    message=(
                        f"Tool '{tool_name}' exceeded timeout of {self.timeout_seconds}s."
                    ),
                    retryable=True,
                ),
            )
            self._record_log(tool_name, args_summary, start, res)
            return res
        except Exception as exc:
            executor.shutdown(wait=False)
            logger.exception("Tool '%s' raised unhandled exception", tool_name)
            res = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="INTERNAL_ERROR",
                    message=f"Tool '{tool_name}' execution failed: {type(exc).__name__}",
                    retryable=False,
                ),
            )
            self._record_log(tool_name, args_summary, start, res)
            return res

        # 4. Validate ToolResult envelope and tool-specific result data schema
        try:
            result = _normalize_tool_result(tool_name, raw_result)
        except Exception as exc:
            logger.error("Tool '%s' returned contract-invalid result: %s", tool_name, exc)
            result = ToolResult(
                ok=False,
                tool_name=tool_name,
                data=None,
                evidence_ids=[],
                missing_fields=[],
                warnings=[],
                error=ErrorDetail(
                    code="INTERNAL_ERROR",
                    message=f"Tool '{tool_name}' returned invalid ToolResult contract.",
                    retryable=False,
                ),
            )

        self._record_log(tool_name, args_summary, start, result)
        return result

    def consume_internal_call(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        ok: bool,
        latency_ms: int = 0,
        warnings: list[str] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> bool:
        """Charge a host-only read action to the same per-task tool budget.

        Internal actions are kept in the existing audit log with an
        ``internal:`` prefix.  They are deliberately outside the five public
        tool names, ToolResult validation, and user Evidence.
        """

        if not name.startswith("internal:"):
            raise ValueError("Internal audit actions must use the internal: prefix.")
        if self._call_count >= self.max_calls:
            return False
        self._call_count += 1
        self._logs.append(
            ToolCallLog(
                tool_name=name,
                arguments_summary=_summarize_arguments(arguments),
                ok=ok,
                latency_ms=max(0, int(latency_ms)),
                warnings=list(warnings or []),
                error_code=error_code,
                error_message=error_message,
            )
        )
        return True

    def _record_log(
        self,
        tool_name: str,
        args_summary: str,
        start_monotonic: float,
        result: ToolResult,
    ) -> None:
        latency_ms = int((time.monotonic() - start_monotonic) * 1000)
        entry = ToolCallLog(
            tool_name=tool_name,
            arguments_summary=args_summary,
            ok=result.ok,
            latency_ms=latency_ms,
            evidence_ids=list(result.evidence_ids),
            missing_fields=list(result.missing_fields),
            warnings=list(result.warnings),
            error_code=result.error.code if result.error else None,
            error_message=result.error.message if result.error else None,
        )
        self._logs.append(entry)
        logger.info(
            "tool=%s ok=%s latency_ms=%d evidence_count=%d error=%s args=[%s]",
            entry.tool_name,
            entry.ok,
            entry.latency_ms,
            len(entry.evidence_ids),
            entry.error_code or "NONE",
            entry.arguments_summary,
        )


TOOL_DESCRIPTIONS: dict[str, str] = {
    "search_knowledge": "检索已发布（published）的产业、产品或技术知识实体。",
    "get_entity": "按 entity_id 获取单个已发布实体的结构化属性详情。",
    "get_evidence": "按 evidence_ids 获取证据摘录、定位信息与来源元数据。",
    "compare_entities": "按统一比较维度对多个已发布实体进行结构化比较。",
    "recommend_entities": "按硬约束和软偏好对已发布实体执行确定性筛选、排序并返回证据。",
}


def build_default_registry(
    handlers: dict[str, Callable[[Any], Any]] | None = None,
    *,
    use_mock: bool = False,
    max_calls: int = MAX_TOOL_CALLS,
    timeout_seconds: float = MAX_TOOL_TIMEOUT_SECONDS,
) -> ToolRegistry:
    """Build a ToolRegistry from explicit Member 4 handlers, auto-imported app.tools, or mock tools.

    By default (`use_mock=False`), never silently falls back to synthetic mocks.
    """
    registry = ToolRegistry(max_calls=max_calls, timeout_seconds=timeout_seconds)

    if handlers is not None:
        for name, fn in handlers.items():
            registry.register(
                name=name,
                description=TOOL_DESCRIPTIONS.get(name, name),
                input_model=TOOL_INPUT_MODELS.get(name),
                handler=fn,
            )
        return registry

    if use_mock:
        from .mock_tools import create_mock_tool_handlers

        mock_handlers = create_mock_tool_handlers()
        for name in ALLOWED_TOOL_NAMES:
            if name not in mock_handlers:
                continue
            registry.register(
                name=name,
                description=TOOL_DESCRIPTIONS[name],
                input_model=TOOL_INPUT_MODELS[name],
                handler=mock_handlers[name],
            )
        return registry

    # Attempt clean auto-discovery of Member 4's real tools in backend/app/tools/
    discovered = _discover_backend_tools()
    for name, fn in discovered.items():
        registry.register(
            name=name,
            description=TOOL_DESCRIPTIONS[name],
            input_model=TOOL_INPUT_MODELS[name],
            handler=fn,
        )
    return registry


def _discover_backend_tools() -> dict[str, Callable[[Any], Any]]:
    """Try importing the read-only synchronous tool functions from app.tools.*."""
    discovered: dict[str, Callable[[Any], Any]] = {}
    for tool_name in ALLOWED_TOOL_NAMES:
        try:
            module = __import__(f"app.tools.{tool_name}", fromlist=[tool_name])
            fn = getattr(module, tool_name, None)
            if callable(fn):
                discovered[tool_name] = fn
        except ImportError:
            continue
    return discovered
