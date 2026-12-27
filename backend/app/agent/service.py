"""Top-level synchronous AgentService facade for POST /api/v1/research/run (Section 7 & 11.3).

Member 4's FastAPI research router only needs to instantiate AgentService with the
registered professional tools (or call AgentService.from_env()) and invoke:

    response: AgentResponse = agent_service.run(request)
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from .config import AgentConfig
from .executor import ExecutionState, ResearchExecutor
from .model_client import LLMUnavailableError, ModelClient, OpenAICompatibleModelClient
from .planner import ResearchPlanner
from .prompts import PROMPT_VERSION
from .registry import ToolRegistry, build_default_registry
from .result_builder import ResultBuilder
from .schemas import AgentRequest, AgentResponse, ComparisonTable, ErrorDetail
from ..services.collector_config import build_deployment_collector_factory
from ..services.web_acquisition import (
    LiveWebAcquisitionService,
    detect_public_gaps,
    web_collection_enabled,
)

logger = logging.getLogger("g02.agent.service")


class AgentService:
    """Single-Agent research orchestration service (synchronous per Section 6.6 & 21.6)."""

    def __init__(
        self,
        *,
        registry: ToolRegistry,
        model_client: ModelClient | None = None,
        config: AgentConfig | None = None,
        collector_factory: Callable[..., Any] | None = None,
        web_acquisition_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config or AgentConfig.from_env()
        self.registry = registry
        self.model_client: ModelClient = model_client or OpenAICompatibleModelClient(
            self.config
        )
        self.planner = ResearchPlanner(self.model_client)
        self.executor = ResearchExecutor(
            registry=self.registry,
            model_client=self.model_client,
            config=self.config,
        )
        self.result_builder = ResultBuilder(self.model_client)
        self.collector_factory = collector_factory
        self.web_acquisition_factory = web_acquisition_factory
        self._last_task_record: dict[str, Any] | None = None

    @classmethod
    def from_env(
        cls,
        *,
        tool_handlers: dict[str, Callable[[Any], Any]] | None = None,
        use_mock_tools: bool | None = None,
        model_client: ModelClient | None = None,
    ) -> "AgentService":
        """Build an AgentService configured from environment variables."""
        cfg = AgentConfig.from_env()
        resolved_mock = cfg.use_mock_tools if use_mock_tools is None else use_mock_tools
        registry = build_default_registry(
            handlers=tool_handlers,
            use_mock=resolved_mock,
            max_calls=cfg.max_tool_calls,
            timeout_seconds=cfg.tool_timeout_seconds,
        )
        collector_factory = build_deployment_collector_factory()
        web_factory = None
        if collector_factory is None and not resolved_mock and web_collection_enabled():
            def _default_web_factory(*, task_id: str, model_client: Any, deadline_monotonic: float) -> LiveWebAcquisitionService:
                return LiveWebAcquisitionService(
                    model_client=model_client,
                    task_id=task_id,
                    deadline_monotonic=deadline_monotonic,
                )
            web_factory = _default_web_factory
        return cls(
            registry=registry,
            model_client=model_client,
            config=cfg,
            collector_factory=collector_factory,
            web_acquisition_factory=web_factory,
        )

    @property
    def last_task_record(self) -> dict[str, Any] | None:
        """Return structured audit record for the most recent run (useful for tests/logging)."""
        return self._last_task_record

    def is_llm_configured(self) -> bool:
        """Expose LLM config presence check for GET /api/v1/health without calling LLM."""
        return self.model_client.is_configured()

    def run(
        self,
        request: AgentRequest | dict[str, Any],
        *,
        verified_history: dict[str, Any] | None = None,
    ) -> AgentResponse:
        """Synchronously execute one bounded research task and return a contract-valid AgentResponse."""
        if isinstance(request, dict):
            req = AgentRequest.model_validate(request)
        elif isinstance(request, AgentRequest):
            req = request
        else:
            # Support duck-typed Pydantic model from Member 4's backend/app/schemas/agent.py
            req = AgentRequest.model_validate(request.model_dump())

        task_id = f"task-{uuid.uuid4().hex[:12]}"
        started_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        start_mono = time.monotonic()
        deadline = start_mono + float(self.config.research_timeout_seconds)

        # Hard check: if LLM is unconfigured, never fabricate a preset answer (Section 0.2 #12, 7.8)
        if not self.model_client.is_configured():
            response = self._failed_response(
                task_id=task_id,
                query=req.query,
                code="LLM_UNAVAILABLE",
                message=(
                    "模型服务未配置或不可用，无法执行研究规划与结果综合。"
                    "请检查环境变量 LLM_BASE_URL、LLM_MODEL 与 LLM_API_KEY；"
                    "知识管理与基础查询功能不受影响。"
                ),
                retryable=False,
            )
            self._persist_record(
                req,
                response,
                started_at,
                start_mono,
                tool_logs=[],
                verified_history=verified_history,
                synthesis_invoked=False,
            )
            return response

        # Ensure at least one professional tool is registered
        if not self.registry.list_tools():
            response = self._failed_response(
                task_id=task_id,
                query=req.query,
                code="TOOL_NOT_REGISTERED",
                message="未注册任何可用的只读专业工具，Agent 无法访问已发布知识库。",
                retryable=False,
            )
            self._persist_record(
                req,
                response,
                started_at,
                start_mono,
                tool_logs=[],
                verified_history=verified_history,
                synthesis_invoked=False,
            )
            return response

        exec_state: ExecutionState | None = None
        plan_context = None
        try:
            # Stage 1: Task understanding, constraint merging, and planning
            remaining = deadline - time.monotonic()
            if remaining <= 1.0:
                raise TimeoutError("Research task deadline exceeded before planning.")

            plan_context = self.planner.create_plan(
                req,
                timeout_seconds=min(float(self.config.llm_timeout_seconds), remaining),
                verified_history=verified_history,
            )

            # Stage 2: Bounded whitelist tool execution & evidence verification
            exec_state = self.executor.execute(
                query=req.query,
                plan_context=plan_context,
                deadline_monotonic=deadline,
                verified_history=verified_history,
                material_collection_enabled=(
                    self.collector_factory is not None
                    or self.web_acquisition_factory is not None
                ),
            )

            # Stage 2.5: Controlled material acquisition & post-publish fresh DB re-query
            if self.collector_factory is not None:
                if exec_state.material_requests and exec_state.budget_registry is not None:
                    try:
                        collector = self.collector_factory(
                            task_id=task_id,
                            model_client=self.model_client,
                            deadline_monotonic=deadline,
                            registry=exec_state.budget_registry,
                        )
                        exec_state.material_collection_status = collector.run(
                            [
                                str(item.get("need") or "")
                                for item in exec_state.material_requests
                            ]
                        )
                    except Exception as exc:
                        logger.warning(
                            "Task %s collector phase failed: %s",
                            task_id,
                            type(exc).__name__,
                        )
                        exec_state.material_collection_status = {
                            "state": "collector_failed",
                            "executed": False,
                            "candidate_count": 0,
                        }
                    exec_state.tool_logs = exec_state.budget_registry.logs
            elif self.web_acquisition_factory is not None:
                public_gaps = detect_public_gaps(
                    query=req.query,
                    plan_context=plan_context,
                    state=exec_state,
                )
                if public_gaps and (deadline - time.monotonic()) > 15.0:
                    try:
                        web_acq = self.web_acquisition_factory(
                            task_id=task_id,
                            model_client=self.model_client,
                            deadline_monotonic=deadline,
                        )
                        acq_result = web_acq.acquire_gaps(public_gaps)
                        published_ids = list(acq_result.get("published_entity_ids") or [])
                        if published_ids:
                            requery_info = self.executor.requery_after_publish(
                                query=req.query,
                                plan_context=plan_context,
                                state=exec_state,
                                published_entity_ids=published_ids,
                                deadline_monotonic=deadline,
                            )
                            acq_result["requery"] = requery_info
                            acq_result["state"] = "auto_published_and_requeried"
                        exec_state.material_collection_status = acq_result
                    except Exception as exc:
                        logger.warning(
                            "Task %s live web acquisition failed: %s",
                            task_id,
                            type(exc).__name__,
                        )
                        exec_state.material_collection_status = {
                            "state": "web_acquisition_failed",
                            "executed": False,
                            "error": type(exc).__name__,
                        }
            elif exec_state.material_requests:
                exec_state.material_collection_status = {
                    "state": "collector_unavailable",
                    "executed": False,
                    "candidate_count": 0,
                }

            # Stage 3: Evidence-grounded structured synthesis
            remaining = deadline - time.monotonic()
            if remaining <= 1.0:
                exec_state.timed_out = True
                if not (
                    exec_state.discovered_entities
                    or exec_state.entity_details
                    or exec_state.resolved_citations
                ):
                    exec_state.finalize_method_delivery(
                        "run_ended_before_synthesis"
                    )
                    response = self._failed_response(
                        task_id=task_id,
                        query=req.query,
                        code="RESEARCH_TIMEOUT",
                        message=(
                            f"研究任务超出总超时限制（{self.config.research_timeout_seconds}s）。"
                        ),
                        retryable=True,
                        state=exec_state,
                    )
                    self._persist_record(
                        req,
                        response,
                        started_at,
                        start_mono,
                        tool_logs=[log.to_dict() for log in exec_state.tool_logs],
                        effective_constraints=plan_context.effective_constraints,
                        verified_history=verified_history,
                        synthesis_invoked=exec_state.synthesis_invoked,
                        method_events=list(exec_state.method_events),
                        protocol_events=list(exec_state.protocol_events),
                        protocol_error_count=exec_state.protocol_errors,
                    )
                    return response

            response = self.result_builder.build(
                task_id=task_id,
                query=req.query,
                plan_context=plan_context,
                state=exec_state,
                timeout_seconds=min(
                    float(self.config.llm_timeout_seconds), max(2.0, remaining)
                ),
                verified_history=verified_history,
            )

        except LLMUnavailableError as exc:
            logger.warning("Task %s failed due to LLMUnavailableError: %s", task_id, exc)
            response = self._failed_response(
                task_id=task_id,
                query=req.query,
                code="LLM_UNAVAILABLE",
                message=f"模型服务调用失败或不可用：{exc}",
                retryable=exc.retryable,
                state=exec_state,
            )
        except TimeoutError as exc:
            logger.warning("Task %s timed out: %s", task_id, exc)
            response = self._failed_response(
                task_id=task_id,
                query=req.query,
                code="RESEARCH_TIMEOUT",
                message=f"研究任务执行超时：{exc}",
                retryable=True,
                state=exec_state,
            )
        except ValidationError as exc:
            logger.exception("Task %s encountered contract validation error", task_id)
            response = self._failed_response(
                task_id=task_id,
                query=req.query,
                code="INTERNAL_ERROR",
                message=f"Agent 内部输出契约校验失败：{exc.error_count()} 项错误。",
                retryable=False,
                state=exec_state,
            )
        except Exception as exc:
            logger.exception("Task %s failed with unexpected error", task_id)
            response = self._failed_response(
                task_id=task_id,
                query=req.query,
                code="INTERNAL_ERROR",
                message=f"研究任务执行出现未预期错误：{type(exc).__name__}",
                retryable=False,
                state=exec_state,
            )

        if exec_state is not None:
            exec_state.finalize_method_delivery("run_ended_before_delivery")
        self._persist_record(
            req,
            response,
            started_at,
            start_mono,
            tool_logs=[log.to_dict() for log in (exec_state.tool_logs if exec_state else [])],
            effective_constraints=(
                plan_context.effective_constraints if plan_context is not None else None
            ),
            verified_history=verified_history,
            synthesis_invoked=bool(exec_state and exec_state.synthesis_invoked),
            method_events=(
                list(exec_state.method_events) if exec_state is not None else []
            ),
            protocol_events=(
                list(exec_state.protocol_events) if exec_state is not None else []
            ),
            protocol_error_count=(
                exec_state.protocol_errors if exec_state is not None else 0
            ),
            material_collection_status=(
                exec_state.material_collection_status
                if exec_state is not None
                else None
            ),
        )
        return response

    @staticmethod
    def _failed_response(
        *,
        task_id: str,
        query: str,
        code: str,
        message: str,
        retryable: bool,
        state: ExecutionState | None = None,
    ) -> AgentResponse:
        plan_steps = []
        if state is not None:
            for step in state.plan_steps:
                copied = step.model_copy(deep=True)
                if copied.status in ("planned", "in_progress"):
                    copied.status = "failed"
                plan_steps.append(copied)

        return AgentResponse(
            task_id=task_id,
            status="failed",
            query=query,
            summary=message,
            plan=plan_steps,
            steps=list(state.execution_steps) if state is not None else [],
            sections=[],
            comparison=ComparisonTable(columns=[], rows=[]),
            citations=list(state.resolved_citations.values()) if state is not None else [],
            missing_information=list(state.missing_information) if state is not None else [],
            warnings=list(state.warnings) if state is not None else [],
            error=ErrorDetail(code=code, message=message, retryable=retryable),
        )

    def _persist_record(
        self,
        request: AgentRequest,
        response: AgentResponse,
        started_at: str,
        start_mono: float,
        tool_logs: list[dict[str, Any]],
        effective_constraints: dict[str, Any] | None = None,
        verified_history: dict[str, Any] | None = None,
        synthesis_invoked: bool = False,
        method_events: list[dict[str, Any]] | None = None,
        protocol_events: list[dict[str, Any]] | None = None,
        protocol_error_count: int = 0,
        material_collection_status: dict[str, Any] | None = None,
    ) -> None:
        duration_ms = int((time.monotonic() - start_mono) * 1000)
        record = {
            "task_id": response.task_id,
            "prompt_version": PROMPT_VERSION,
            "started_at": started_at,
            "duration_ms": duration_ms,
            "status": response.status,
            "query": request.query,
            "constraints": request.constraints.model_dump(mode="json"),
            "effective_constraints": effective_constraints,
            "history_context": (
                {
                    "present": True,
                    "scope": verified_history.get("scope"),
                    "display_marker": verified_history.get("display_marker"),
                    "candidate_count": len(
                        verified_history.get("display_order") or []
                    ),
                    "display_complete": bool(
                        (verified_history.get("display_coverage") or {}).get(
                            "complete", False
                        )
                    ),
                }
                if isinstance(verified_history, dict)
                else {"present": False}
            ),
            "synthesis_invoked": synthesis_invoked,
            "protocol_error_count": protocol_error_count,
            "protocol_events": list(protocol_events or []),
            "method_events": list(method_events or []),
            "llm_calls": list(getattr(self.model_client, "call_records", []) or []),
            "web_acquisition": (
                dict(material_collection_status)
                if isinstance(material_collection_status, dict)
                else None
            ),
            "plan": [p.model_dump(mode="json") for p in response.plan],
            "tool_calls": tool_logs,
            "citation_ids": [c.evidence_id for c in response.citations],
            "missing_count": len(response.missing_information),
            "warning_count": len(response.warnings),
            "error": response.error.model_dump(mode="json") if response.error else None,
        }
        self._last_task_record = record
        logger.info(
            "task_id=%s status=%s duration_ms=%d tool_calls=%d citations=%d error=%s",
            response.task_id,
            response.status,
            duration_ms,
            len(tool_logs),
            len(response.citations),
            response.error.code if response.error else "NONE",
        )

        if self.config.execution_log_path:
            try:
                log_path = Path(self.config.execution_log_path)
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            except OSError:
                logger.warning("Failed to append execution audit record to %s", self.config.execution_log_path)
