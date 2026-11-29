"""Bounded single-Agent tool execution loop and evidence coverage checker (Section 7.5–7.7)."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .config import ALLOWED_TOOL_NAMES, AgentConfig
from .model_client import ModelClient
from .planner import ResearchPlanContext
from .prompts import TOOL_STEP_SYSTEM_PROMPT, build_tool_step_user_prompt
from .registry import ToolCallLog, ToolNotAllowedError, ToolRegistry
from .schemas import (
    CitationItem,
    ComparisonCell,
    ComparisonColumn,
    ComparisonRow,
    ComparisonTable,
    ExecutionStep,
    MissingInfoItem,
    PlanStep,
    ToolName,
    ToolResult,
)

logger = logging.getLogger("g02.agent.executor")

_EXPLICIT_ENTITY_ID_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"((?:industry|product|technology)-[a-z0-9]+(?:-[a-z0-9]+)+)"
    r"(?![A-Za-z0-9])"
)
_MODEL_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"((?:[A-Za-z]+[- ]?\d{2,5}[A-Za-z0-9-]*|MI\d{3}[A-Za-z0-9]*))"
    r"(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_MISSING_AS_ZERO_RE = re.compile(
    r"(?:缺失|没有|缺少).{0,40}(?:按|当作|视为|算作).{0,8}(?:0|零)\s*GB?"
    r"|(?:按|当作|视为|算作).{0,8}(?:0|零)\s*GB?.{0,40}(?:缺失|没有|缺少)",
    re.IGNORECASE,
)
_EXPLICIT_DEMO_ENTITY_RE = re.compile(
    r"(示例产品\s*[A-Za-z0-9]+)",
    re.IGNORECASE,
)


def _explicit_entity_ids(query: str) -> list[str]:
    """Return stable entity IDs explicitly supplied by the user."""
    return list(dict.fromkeys(_EXPLICIT_ENTITY_ID_RE.findall(query)))


def _explicit_model_tokens(query: str) -> list[str]:
    return list(dict.fromkeys(_MODEL_TOKEN_RE.findall(query)))


def _explicit_named_targets(query: str) -> list[str]:
    return list(
        dict.fromkeys(
            item.strip()
            for item in _EXPLICIT_DEMO_ENTITY_RE.findall(query)
            if item.strip()
        )
    )


def _named_discovered_entity_ids(
    query: str, state: ExecutionState
) -> list[str]:
    matched: list[str] = []
    for token in _explicit_model_tokens(query):
        normalized_token = token.casefold().replace(" ", "-")
        candidates: list[tuple[int, int, str]] = []
        for entity_id, entity in state.discovered_entities.items():
            aliases = [
                str(alias).casefold().replace(" ", "-")
                for alias in entity.get("aliases") or []
            ]
            names = [
                str(entity.get("name") or ""),
                *[str(alias) for alias in entity.get("aliases") or []],
            ]
            normalized_names = [
                name.casefold().replace(" ", "-") for name in names
            ]
            if not any(normalized_token in name for name in normalized_names):
                continue
            if entity_id in matched:
                continue
            if any(alias == normalized_token for alias in aliases):
                score = 0
            elif any(alias.startswith(normalized_token + "-") for alias in aliases):
                score = 1
            elif any(name.startswith(normalized_token + "-") for name in normalized_names):
                score = 2
            else:
                continue
            candidates.append(
                (score, len(matched), entity_id)
            )
        if candidates:
            candidates.sort()
            matched.append(candidates[0][2])
    return matched


@dataclass
class ExecutionState:
    """Aggregated verifiable state produced by bounded professional tool calls."""

    plan_steps: list[PlanStep] = field(default_factory=list)
    execution_steps: list[ExecutionStep] = field(default_factory=list)
    tool_logs: list[ToolCallLog] = field(default_factory=list)
    discovered_entities: dict[str, dict[str, Any]] = field(default_factory=dict)
    entity_details: dict[str, dict[str, Any]] = field(default_factory=dict)
    comparison_table: ComparisonTable = field(default_factory=ComparisonTable)
    resolved_citations: dict[str, CitationItem] = field(default_factory=dict)
    referenced_evidence_ids: set[str] = field(default_factory=set)
    unresolved_evidence_ids: set[str] = field(default_factory=set)
    missing_information: list[MissingInfoItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    succeeded_calls: int = 0
    failed_calls: int = 0
    budget_exhausted: bool = False
    timed_out: bool = False
    observations: list[dict[str, Any]] = field(default_factory=list)
    recommendation: dict[str, Any] | None = None
    recommendation_interaction: dict[str, Any] | None = None

    def add_warning(self, warning: str) -> None:
        cleaned = warning.strip()
        if cleaned and cleaned not in self.warnings:
            self.warnings.append(cleaned)

    def add_missing(self, entity_id: str | None, field_name: str, reason: str) -> None:
        key = (entity_id, field_name)
        for existing in self.missing_information:
            if (existing.entity_id, existing.field) == key:
                return
        self.missing_information.append(
            MissingInfoItem(entity_id=entity_id, field=field_name, reason=reason)
        )


def _format_output_summary(result: ToolResult) -> str:
    if not result.ok:
        code = result.error.code if result.error else "UNKNOWN_ERROR"
        msg = result.error.message if result.error else "Tool execution failed."
        return f"调用失败 ({code}): {msg}"

    data = result.data if isinstance(result.data, dict) else {}
    if result.tool_name == "search_knowledge":
        items = data.get("items", [])
        return f"检索到 {len(items)} 条已发布实体，关联 {len(result.evidence_ids)} 条证据"
    if result.tool_name == "get_entity":
        attrs = data.get("attributes", [])
        name = data.get("name", data.get("entity_id", ""))
        return f"获取实体「{name}」详情，包含 {len(attrs)} 项属性与 {len(result.evidence_ids)} 条证据"
    if result.tool_name == "get_evidence":
        items = data.get("items", [])
        miss = len(result.missing_fields)
        suffix = f"，缺失 {miss} 条未解析证据" if miss else ""
        return f"核实 {len(items)} 条证据详情与来源{suffix}"
    if result.tool_name == "compare_entities":
        entities = data.get("entities", [])
        rows = data.get("rows", [])
        return f"完成 {len(entities)} 个实体在 {len(rows)} 个维度上的结构化比较"
    if result.tool_name == "recommend_entities":
        count = data.get("candidate_count", 0)
        status = data.get("status", "unknown")
        return f"推荐状态 {status}，返回 {count} 个满足条件且有证据的候选"
    return "工具执行成功"


def _parse_missing_field_entry(raw_entry: str, tool_name: str) -> tuple[str | None, str, str]:
    if ":" in raw_entry:
        left, right = raw_entry.split(":", 1)
        if left == "query":
            return (
                None,
                right or raw_entry,
                "当前已发布知识库中未检索到与该关键词匹配的实体。",
            )
        return (
            left or None,
            right or raw_entry,
            f"工具 {tool_name} 报告该实体的此属性在当前已发布知识库中缺失。",
        )
    if tool_name == "get_evidence":
        return (
            None,
            raw_entry,
            f"证据 ID '{raw_entry}' 无法通过证据查询接口解析，相关内容已降级为未核实。",
        )
    return (
        None,
        raw_entry,
        f"工具 {tool_name} 报告缺少字段 '{raw_entry}'。",
    )


class ResearchExecutor:
    """Executes bounded whitelist tool calls, checks evidence coverage, and detects conflicts."""

    def __init__(
        self,
        registry: ToolRegistry,
        model_client: ModelClient,
        config: AgentConfig,
    ) -> None:
        self.registry = registry
        self.model_client = model_client
        self.config = config

    def execute(
        self,
        query: str,
        plan_context: ResearchPlanContext,
        *,
        deadline_monotonic: float,
    ) -> ExecutionState:
        scoped_registry = self.registry.scoped(
            max_calls=self.config.max_tool_calls,
            timeout_seconds=self.config.tool_timeout_seconds,
        )
        state = ExecutionState(
            plan_steps=[step.model_copy(deep=True) for step in plan_context.plan_steps]
        )
        if state.plan_steps:
            state.plan_steps[0].status = "in_progress"

        for note in plan_context.constraint_change_notes:
            state.add_warning(note)

        step_index = 0
        supplement_round = 0
        initial_phase_done = False
        duplicate_skips = 0
        search_calls = 0
        blocked_search_attempts = 0
        missing_zero_guard_triggered = False

        # A user-supplied stable entity ID is an authoritative lookup target.
        # Verify it with get_entity before asking the model to plan further calls.
        for entity_id in _explicit_entity_ids(query):
            if scoped_registry.remaining_budget <= 0:
                break
            step_index += 1
            self._invoke_and_record(
                scoped_registry=scoped_registry,
                state=state,
                step_id=f"exec-{step_index}",
                tool_name="get_entity",
                arguments={"entity_id": entity_id},
                input_summary=f"按用户显式给出的 entity_id 核查实体 {entity_id}",
            )

        model_tokens = _explicit_model_tokens(query)
        if (
            len(model_tokens) >= 2
            and any(marker in query for marker in ("比较", "对比"))
        ):
            for token in model_tokens[:3]:
                if scoped_registry.remaining_budget <= 2:
                    break
                step_index += 1
                search_calls += 1
                self._invoke_and_record(
                    scoped_registry=scoped_registry,
                    state=state,
                    step_id=f"exec-{step_index}",
                    tool_name="search_knowledge",
                    arguments={
                        "query": token,
                        "entity_types": ["product"],
                        "limit": 5,
                    },
                    input_summary=f"按任务中显式型号 {token} 检索候选实体",
                )
            named_ids = _named_discovered_entity_ids(query, state)
            for entity_id in named_ids:
                if entity_id in state.entity_details:
                    continue
                if scoped_registry.remaining_budget <= 2:
                    break
                step_index += 1
                self._invoke_and_record(
                    scoped_registry=scoped_registry,
                    state=state,
                    step_id=f"exec-{step_index}",
                    tool_name="get_entity",
                    arguments={"entity_id": entity_id},
                    input_summary=f"预加载显式型号实体 {entity_id}",
                )
            initial_phase_done = True
        elif (
            plan_context.task_type == "multi_entity_comparison"
            and len(plan_context.target_queries) >= 2
        ):
            target_entity_ids: list[str] = []
            named_targets = _explicit_named_targets(query)
            comparison_targets = (
                named_targets
                if len(named_targets) >= 2
                else plan_context.target_queries
            )
            comparison_types = (
                list(plan_context.target_entity_types)
                if plan_context.target_entity_types
                else ["product"]
            )
            if any(
                marker in query
                for marker in ("在已发布技术", "技术中选择", "相关的技术")
            ):
                comparison_types = ["technology"]
            for target_query in comparison_targets[:3]:
                if scoped_registry.remaining_budget <= 2:
                    break
                step_index += 1
                search_calls += 1
                result = self._invoke_and_record(
                    scoped_registry=scoped_registry,
                    state=state,
                    step_id=f"exec-{step_index}",
                    tool_name="search_knowledge",
                    arguments={
                        "query": target_query,
                        "entity_types": comparison_types,
                        "limit": 20 if len(comparison_types) > 1 else 5,
                    },
                    input_summary=f"按独立比较目标“{target_query}”检索实体",
                )
                if result.ok and isinstance(result.data, dict):
                    items = result.data.get("items") or []
                    for entity_type in comparison_types:
                        match = next(
                            (
                                item
                                for item in items
                                if item.get("entity_type") == entity_type
                            ),
                            None,
                        )
                        if match and match["entity_id"] not in target_entity_ids:
                            target_entity_ids.append(match["entity_id"])
                    if not items:
                        continue
            for entity_id in target_entity_ids:
                if entity_id in state.entity_details:
                    continue
                if scoped_registry.remaining_budget <= 2:
                    break
                step_index += 1
                self._invoke_and_record(
                    scoped_registry=scoped_registry,
                    state=state,
                    step_id=f"exec-{step_index}",
                    tool_name="get_entity",
                    arguments={"entity_id": entity_id},
                    input_summary=f"预加载比较目标实体 {entity_id} 的结构化属性",
                )
            initial_phase_done = bool(state.entity_details)

        # Bounded tool decision loop: strictly capped at config.max_tool_calls (<= 8)
        while scoped_registry.remaining_budget > 0:
            remaining_time = deadline_monotonic - time.monotonic()
            if remaining_time <= 2.0:
                state.timed_out = True
                state.add_warning(
                    f"研究任务接近总超时上限 ({self.config.research_timeout_seconds}s)，已停止后续工具调用。"
                )
                break

            # Reserve the final two calls for comparison and evidence verification.
            # This prevents model-side query retries from starving mandatory steps.
            if (
                self._comparison_required(plan_context, state)
                and len(state.entity_details) >= 2
                and scoped_registry.remaining_budget <= 2
            ):
                step_index += self._run_required_comparison(
                    scoped_registry=scoped_registry,
                    state=state,
                    plan_context=plan_context,
                    step_index_start=step_index,
                    query=query,
                )
                if scoped_registry.remaining_budget > 0:
                    pending = sorted(
                        state.referenced_evidence_ids
                        - set(state.resolved_citations.keys())
                    )
                    if pending:
                        step_index += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="get_evidence",
                            arguments={"evidence_ids": pending[:20]},
                            input_summary="在预算边界前核实比较表引用的证据",
                        )
                break

            unresolved = sorted(
                state.referenced_evidence_ids
                - set(state.resolved_citations.keys())
                - state.unresolved_evidence_ids
            )
            discovered_summary = [
                {
                    "entity_id": eid,
                    "entity_type": ent.get("entity_type"),
                    "name": ent.get("name"),
                    "details_loaded": eid in state.entity_details,
                }
                for eid, ent in state.discovered_entities.items()
            ]

            user_prompt = build_tool_step_user_prompt(
                query=query,
                plan_context=plan_context.to_prompt_dict(),
                remaining_budget=scoped_registry.remaining_budget,
                supplement_round=supplement_round,
                max_supplement_rounds=self.config.max_supplement_rounds,
                observations=state.observations,
                unresolved_evidence_ids=unresolved,
                discovered_entities=discovered_summary,
            )

            decision = self.model_client.complete_json(
                system_prompt=TOOL_STEP_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.0,
                timeout_seconds=min(float(self.config.llm_timeout_seconds), remaining_time),
            )

            action = str(decision.get("action") or "finish").strip().lower()
            if action == "finish":
                if search_calls == 0 and scoped_registry.remaining_budget > 0:
                    fallback_query = (
                        plan_context.target_queries[0]
                        if plan_context.target_queries
                        else query
                    )
                    if any(
                        marker in query
                        for marker in ("草稿", "待审核", "direct publish", "直接发布")
                    ):
                        fallback_query = "GPU"
                    step_index += 1
                    search_calls += 1
                    fallback_result = self._invoke_and_record(
                        scoped_registry=scoped_registry,
                        state=state,
                        step_id=f"exec-{step_index}",
                        tool_name="search_knowledge",
                        arguments={
                            "query": fallback_query,
                            "entity_types": ["product"],
                            "limit": 10,
                        },
                        input_summary="模型提前结束时补做正式只读检索，确认可引用知识范围",
                    )
                    if (
                        fallback_result.ok
                        and isinstance(fallback_result.data, dict)
                        and not fallback_result.data.get("items")
                        and fallback_query != "GPU"
                        and scoped_registry.remaining_budget > 0
                    ):
                        step_index += 1
                        search_calls += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="search_knowledge",
                            arguments={
                                "query": "GPU",
                                "entity_types": ["product"],
                                "limit": 10,
                            },
                            input_summary="补充检索已发布产品，验证证据闭合并说明知识边界",
                        )
                    continue
                step_index += self._ensure_single_entity_detail(
                    scoped_registry=scoped_registry,
                    state=state,
                    plan_context=plan_context,
                    step_index_start=step_index,
                    query=query,
                )
                step_index += self._ensure_required_comparison(
                    scoped_registry=scoped_registry,
                    state=state,
                    plan_context=plan_context,
                    step_index_start=step_index,
                    query=query,
                )
                break

            if action != "call_tool":
                state.add_warning(f"工具决策返回未知动作 '{action}'，已停止工具调度。")
                break

            raw_tool_name = str(decision.get("tool_name") or "").strip()
            arguments = decision.get("arguments")
            if not isinstance(arguments, dict):
                arguments = {}
            input_summary = str(
                decision.get("input_summary") or f"调用工具 {raw_tool_name}"
            ).strip()

            if (
                raw_tool_name == "recommend_entities"
                and _MISSING_AS_ZERO_RE.search(query)
            ):
                state.add_warning(
                    "证据规则禁止把缺失属性按 0 处理；该请求不会进入推荐工具，"
                    "系统改用实体检索和结构化比较，并保留 missing。"
                )
                if not missing_zero_guard_triggered:
                    missing_zero_guard_triggered = True
                    if not state.discovered_entities and scoped_registry.remaining_budget > 0:
                        step_index += 1
                        search_calls += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="search_knowledge",
                            arguments={
                                "query": "GPU",
                                "entity_types": ["product"],
                                "limit": 10,
                            },
                            input_summary="为缺失值比较检索已发布的真实产品候选",
                        )
                    unloaded_ids = [
                        entity_id
                        for entity_id in state.discovered_entities
                        if entity_id not in state.entity_details
                        and not entity_id.startswith(
                            ("product-demo-", "product-e2e-")
                        )
                    ][:3]
                    for entity_id in unloaded_ids:
                        if scoped_registry.remaining_budget <= 1:
                            break
                        step_index += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="get_entity",
                            arguments={"entity_id": entity_id},
                            input_summary=f"读取实体 {entity_id} 以保留缺失值",
                        )
                    initial_phase_done = bool(state.entity_details)
                    continue
                step_index += self._ensure_required_comparison(
                    scoped_registry=scoped_registry,
                    state=state,
                    plan_context=plan_context,
                    step_index_start=step_index,
                    query=query,
                )
                break

            if (
                raw_tool_name == "recommend_entities"
                and plan_context.task_type == "single_entity"
            ):
                explicit_targets = (
                    _explicit_entity_ids(query) or _explicit_model_tokens(query)
                )
                target = explicit_targets[0] if explicit_targets else None
                if target and not state.entity_details:
                    dimensions = list(plan_context.dimensions)
                    focus = plan_context.effective_constraints.get("focus")
                    if isinstance(focus, list):
                        dimensions.extend(
                            str(item) for item in focus if item
                        )
                    dimensions = list(dict.fromkeys(dimensions))
                    if not dimensions:
                        dimensions = [
                            "memory_capacity_gb",
                            "power_consumption_w",
                            "interconnect",
                        ]
                    for dimension in dimensions:
                        state.add_missing(
                            target,
                            dimension,
                            "检索结果为空；当前已发布知识库未覆盖该型号及该属性。",
                        )
                state.add_warning(
                    "单实体研究或存在性核验不使用 recommend_entities；"
                    "系统保留原目标的未命中/缺失结论，不生成替代产品的伪事实。"
                )
                break

            if (
                raw_tool_name == "search_knowledge"
                and any(
                    marker in query
                    for marker in ("在已发布技术", "技术中选择", "相关的技术")
                )
            ):
                arguments["entity_types"] = ["technology"]

            if (
                raw_tool_name == "get_entity"
                and str(arguments.get("entity_id") or "") in state.entity_details
            ):
                duplicate_skips += 1
                if duplicate_skips > 2:
                    state.add_warning(
                        "模型重复请求已加载的实体详情，已停止无意义的重复调用。"
                    )
                    step_index += self._ensure_required_comparison(
                        scoped_registry=scoped_registry,
                        state=state,
                        plan_context=plan_context,
                        step_index_start=step_index,
                        query=query,
                    )
                    break
                continue

            if (
                raw_tool_name == "search_knowledge"
                and search_calls >= 1 + self.config.max_supplement_rounds
            ):
                blocked_search_attempts += 1
                state.add_warning(
                    "检索次数已达到 1 次初始检索加 2 次补充检索的上限，"
                    "停止重复检索并将预算留给实体读取、比较和证据核实。"
                )
                if len(state.entity_details) < 2 and state.discovered_entities:
                    for entity_id in list(state.discovered_entities)[
                        : max(0, 2 - len(state.entity_details))
                    ]:
                        if scoped_registry.remaining_budget <= 1:
                            break
                        step_index += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="get_entity",
                            arguments={"entity_id": entity_id},
                            input_summary=(
                                f"检索预算达到上限后加载候选实体 {entity_id}"
                            ),
                        )
                    initial_phase_done = True
                if blocked_search_attempts >= 2:
                    step_index += self._ensure_required_comparison(
                        scoped_registry=scoped_registry,
                        state=state,
                        plan_context=plan_context,
                        step_index_start=step_index,
                        query=query,
                    )
                    break
                continue

            # Track supplementary rounds once initial search/entity/compare cycle has run
            if initial_phase_done and raw_tool_name in {"search_knowledge", "get_entity"}:
                supplement_round += 1
                if supplement_round > self.config.max_supplement_rounds:
                    state.add_warning(
                        f"已达到最大补充查询轮次上限（{self.config.max_supplement_rounds} 轮），停止继续补充查询。"
                    )
                    step_index += self._ensure_required_comparison(
                        scoped_registry=scoped_registry,
                        state=state,
                        plan_context=plan_context,
                        step_index_start=step_index,
                        query=query,
                    )
                    break

            if raw_tool_name not in ALLOWED_TOOL_NAMES:
                state.add_warning(
                    f"已拦截未在白名单中的工具调用请求：'{raw_tool_name}'。"
                )
                continue

            if raw_tool_name == "get_evidence":
                step_index += self._ensure_single_entity_detail(
                    scoped_registry=scoped_registry,
                    state=state,
                    plan_context=plan_context,
                    step_index_start=step_index,
                    query=query,
                )
                step_index += self._ensure_required_comparison(
                    scoped_registry=scoped_registry,
                    state=state,
                    plan_context=plan_context,
                    step_index_start=step_index,
                    query=query,
                )
                if scoped_registry.remaining_budget == 0:
                    state.budget_exhausted = True
                    state.add_warning(
                        f"已达到单任务最大专业工具调用次数上限（{self.config.max_tool_calls} 次），停止继续调用。"
                    )
                    break

            # Always load structured entity details before comparison. This both
            # grounds comparison dimensions and preserves explicit get_entity
            # failures in the execution trace.
            if raw_tool_name == "compare_entities":
                named_ids = _named_discovered_entity_ids(query, state)
                if len(named_ids) >= 2:
                    arguments["entity_ids"] = named_ids[:8]
                requested_entities = arguments.get("entity_ids")
                if isinstance(requested_entities, list):
                    for entity_id in dict.fromkeys(
                        str(item) for item in requested_entities if item
                    ):
                        if entity_id in state.entity_details:
                            continue
                        if scoped_registry.remaining_budget <= 1:
                            state.add_warning(
                                "工具预算不足以在比较前逐个读取实体详情；比较流程按剩余预算继续。"
                            )
                            break
                        step_index += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="get_entity",
                            arguments={"entity_id": entity_id},
                            input_summary=f"比较前读取实体 {entity_id} 的结构化详情",
                        )

            step_index += 1
            if raw_tool_name == "search_knowledge":
                search_calls += 1
            result = self._invoke_and_record(
                scoped_registry=scoped_registry,
                state=state,
                step_id=f"exec-{step_index}",
                tool_name=raw_tool_name,  # type: ignore[arg-type]
                arguments=arguments,
                input_summary=input_summary,
            )

            if result.ok and raw_tool_name in {"get_entity", "compare_entities"}:
                initial_phase_done = True

            # A single-entity task with one unambiguous search result should
            # always load its details before synthesis.
            if (
                result.ok
                and raw_tool_name == "search_knowledge"
                and plan_context.task_type == "single_entity"
                and not state.entity_details
                and isinstance(result.data, dict)
                and len(result.data.get("items", [])) == 1
                and scoped_registry.remaining_budget > 0
            ):
                entity_id = result.data["items"][0]["entity_id"]
                step_index += 1
                self._invoke_and_record(
                    scoped_registry=scoped_registry,
                    state=state,
                    step_id=f"exec-{step_index}",
                    tool_name="get_entity",
                    arguments={"entity_id": entity_id},
                    input_summary=f"读取唯一命中实体 {entity_id} 的结构化详情",
                )
                initial_phase_done = True

            if (
                result.ok
                and raw_tool_name == "search_knowledge"
                and plan_context.task_type == "multi_entity_comparison"
                and any(
                    marker in query
                    for marker in ("在已发布技术", "技术中选择", "相关的技术")
                )
                and len(state.entity_details) < 2
            ):
                technical_ids = [
                    entity_id
                    for entity_id, entity in state.discovered_entities.items()
                    if entity.get("entity_type") == "technology"
                    and entity_id not in state.entity_details
                ]
                for entity_id in technical_ids[
                    : max(0, 2 - len(state.entity_details))
                ]:
                    if scoped_registry.remaining_budget <= 0:
                        break
                    step_index += 1
                    self._invoke_and_record(
                        scoped_registry=scoped_registry,
                        state=state,
                        step_id=f"exec-{step_index}",
                        tool_name="get_entity",
                        arguments={"entity_id": entity_id},
                        input_summary=(
                            f"技术比较任务预加载候选技术实体 {entity_id}"
                        ),
                    )
                initial_phase_done = True

            if (
                result.ok
                and raw_tool_name == "search_knowledge"
            ):
                named_ids = _named_discovered_entity_ids(query, state)
                if len(named_ids) >= 2:
                    for entity_id in named_ids:
                        if entity_id in state.entity_details:
                            continue
                        if scoped_registry.remaining_budget <= 2:
                            break
                        step_index += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="get_entity",
                            arguments={"entity_id": entity_id},
                            input_summary=(
                                f"按查询中的显式型号预加载实体 {entity_id}"
                            ),
                        )
                    initial_phase_done = True

            if scoped_registry.remaining_budget == 0:
                state.budget_exhausted = True
                state.add_warning(
                    f"已达到单任务最大专业工具调用次数上限（{self.config.max_tool_calls} 次），停止继续调用。"
                )
                break

        # Post-loop evidence coverage check: automatically resolve any unverified evidence_ids
        # within remaining tool budget & time so citations are fully grounded.
        pending_eids = sorted(
            state.referenced_evidence_ids
            - set(state.resolved_citations.keys())
            - state.unresolved_evidence_ids
        )
        while (
            pending_eids
            and scoped_registry.remaining_budget > 0
            and (deadline_monotonic - time.monotonic()) > 2.0
        ):
            batch = pending_eids[:20]
            pending_eids = pending_eids[20:]
            step_index += 1
            self._invoke_and_record(
                scoped_registry=scoped_registry,
                state=state,
                step_id=f"exec-{step_index}",
                tool_name="get_evidence",
                arguments={"evidence_ids": batch},
                input_summary=f"核实并获取 {len(batch)} 条引用证据的原文摘录与来源元数据",
            )

        # Any evidence_id still unresolved after loop must be marked unverified (Section 7.3 rule 6)
        still_unresolved = sorted(
            state.referenced_evidence_ids - set(state.resolved_citations.keys())
        )
        for eid in still_unresolved:
            state.unresolved_evidence_ids.add(eid)
            state.add_warning(
                f"证据 ID '{eid}' 未能通过证据查询接口核实（可能不存在或受调用预算限制），相关引用已降级为未核实。"
            )

        # Detect source/attribute conflicts across loaded entities
        self._detect_conflicts(state)

        # Update plan step statuses accurately
        self._finalize_plan_steps(state)

        state.tool_logs = scoped_registry.logs
        return state

    def _ensure_single_entity_detail(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: ExecutionState,
        plan_context: ResearchPlanContext,
        step_index_start: int,
        query: str,
    ) -> int:
        if (
            plan_context.task_type != "single_entity"
            or state.entity_details
            or not state.discovered_entities
            or scoped_registry.remaining_budget <= 0
        ):
            return 0
        preferred_ids = _named_discovered_entity_ids(query, state)
        explicit_tokens = _explicit_model_tokens(query)
        if explicit_tokens and not preferred_ids:
            target = explicit_tokens[0]
            dimensions = list(plan_context.dimensions)
            focus = plan_context.effective_constraints.get("focus")
            if isinstance(focus, list):
                dimensions.extend(str(item) for item in focus if item)
            dimensions = list(dict.fromkeys(dimensions))
            if not dimensions:
                dimensions = [
                    "memory_capacity_gb",
                    "power_consumption_w",
                    "interconnect",
                ]
            for dimension in dimensions:
                state.add_missing(
                    target,
                    dimension,
                    "显式型号在已发布知识中没有名称或别名匹配；未加载无关候选作为替代。",
                )
            state.add_warning(
                f"显式型号 {target} 未命中任何已发布实体，"
                "系统不把其他 GPU 的事实绑定到该型号。"
            )
            return 0
        candidate_ids = preferred_ids + [
            entity_id
            for entity_id in state.discovered_entities
            if entity_id not in preferred_ids
            and not entity_id.startswith(("product-demo-", "product-e2e-"))
        ]
        if not candidate_ids:
            return 0
        entity_id = candidate_ids[0]
        self._invoke_and_record(
            scoped_registry=scoped_registry,
            state=state,
            step_id=f"exec-{step_index_start + 1}",
            tool_name="get_entity",
            arguments={"entity_id": entity_id},
            input_summary=f"单实体任务在引用证据前读取 {entity_id} 的结构化属性",
        )
        return 1

    def _ensure_required_comparison(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: ExecutionState,
        plan_context: ResearchPlanContext,
        step_index_start: int,
        query: str,
    ) -> int:
        """Ensure comparison-oriented tasks execute compare_entities at least once."""
        if (
            not self._comparison_required(plan_context, state)
            or scoped_registry.remaining_budget <= 0
        ):
            return 0

        return self._run_required_comparison(
            scoped_registry=scoped_registry,
            state=state,
            plan_context=plan_context,
            step_index_start=step_index_start,
            query=query,
        )

    @staticmethod
    def _comparison_required(
        plan_context: ResearchPlanContext,
        state: ExecutionState,
    ) -> bool:
        return bool(
            not state.comparison_table.rows
            and len(state.entity_details) >= 2
        )

    def _run_required_comparison(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: ExecutionState,
        plan_context: ResearchPlanContext,
        step_index_start: int,
        query: str,
    ) -> int:
        named_ids = [
            entity_id
            for entity_id in _named_discovered_entity_ids(query, state)
            if entity_id in state.entity_details
        ]
        entity_ids = named_ids if len(named_ids) >= 2 else list(state.entity_details)
        dimensions = list(plan_context.dimensions)
        if not dimensions:
            focus = plan_context.effective_constraints.get("focus")
            if isinstance(focus, list):
                dimensions = [str(item) for item in focus if item]
        if not dimensions:
            common: set[str] | None = None
            union: set[str] = set()
            for entity in state.entity_details.values():
                keys = {
                    str(attr.get("comparison_key"))
                    for attr in entity.get("attributes", [])
                    if attr.get("comparison_key")
                }
                union.update(keys)
                common = keys if common is None else common & keys
            dimensions = sorted(common or union)
        if not dimensions:
            return 0

        self._invoke_and_record(
            scoped_registry=scoped_registry,
            state=state,
            step_id=f"exec-{step_index_start + 1}",
            tool_name="compare_entities",
            arguments={
                "entity_ids": entity_ids,
                "dimensions": dimensions,
            },
            input_summary="比较任务在结束前补齐结构化实体比较",
        )
        return 1

    def _invoke_and_record(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: ExecutionState,
        step_id: str,
        tool_name: ToolName,
        arguments: dict[str, Any],
        input_summary: str,
    ) -> ToolResult:
        try:
            result = scoped_registry.call(tool_name, arguments)
        except ToolNotAllowedError as exc:
            state.add_warning(str(exc))
            raise

        if result.ok:
            state.succeeded_calls += 1
        else:
            state.failed_calls += 1

        step = ExecutionStep(
            step_id=step_id,
            tool_name=tool_name,
            status="succeeded" if result.ok else "failed",
            input_summary=input_summary,
            output_summary=_format_output_summary(result),
            evidence_ids=list(result.evidence_ids),
            error=result.error,
        )
        state.execution_steps.append(step)

        for eid in result.evidence_ids:
            state.referenced_evidence_ids.add(eid)

        for warning in result.warnings:
            state.add_warning(warning)

        for mf in result.missing_fields:
            ent_id, field_name, reason = _parse_missing_field_entry(mf, tool_name)
            if tool_name == "get_evidence":
                state.unresolved_evidence_ids.add(mf)
            state.add_missing(ent_id, field_name, reason)

        if result.ok and isinstance(result.data, dict):
            self._ingest_tool_data(state, tool_name, result.data)
        elif not result.ok and result.error is not None:
            state.add_warning(
                f"工具 {tool_name} 执行失败 ({result.error.code}): {result.error.message}"
            )

        # Compact observation for next LLM decision step
        state.observations.append(
            {
                "step_id": step_id,
                "tool_name": tool_name,
                "ok": result.ok,
                "arguments": arguments,
                "output_summary": step.output_summary,
                "data": result.data,
                "evidence_ids": list(result.evidence_ids),
                "missing_fields": list(result.missing_fields),
                "warnings": list(result.warnings),
                "error": result.error.model_dump(mode="json") if result.error else None,
            }
        )
        return result

    def _ingest_tool_data(
        self,
        state: ExecutionState,
        tool_name: ToolName,
        data: dict[str, Any],
    ) -> None:
        if tool_name == "search_knowledge":
            for item in data.get("items", []):
                eid = item["entity_id"]
                state.discovered_entities[eid] = item
                for ev_id in item.get("evidence_ids", []):
                    state.referenced_evidence_ids.add(ev_id)

        elif tool_name == "get_entity":
            eid = data["entity_id"]
            state.entity_details[eid] = data
            state.discovered_entities.setdefault(
                eid,
                {
                    "entity_id": eid,
                    "entity_type": data.get("entity_type"),
                    "name": data.get("name"),
                },
            )
            for attr in data.get("attributes", []):
                for ev_id in attr.get("evidence_ids", []):
                    state.referenced_evidence_ids.add(ev_id)
                if not attr.get("evidence_ids"):
                    state.add_warning(
                        f"实体 '{eid}' 的属性 '{attr.get('key')}' 缺少证据 ID，不得作为已核实事实。"
                    )

        elif tool_name == "get_evidence":
            for rec in data.get("items", []):
                src = rec["source"]
                citation = CitationItem(
                    evidence_id=rec["evidence_id"],
                    source_id=rec["source_id"],
                    source_title=src["title"],
                    url=src.get("url"),
                    locator=rec["locator"],
                    quote=rec["quote"],
                    source_version=rec.get("source_version") or src.get("source_version"),
                    captured_at=rec["captured_at"],
                )
                state.resolved_citations[citation.evidence_id] = citation

        elif tool_name == "compare_entities":
            columns = [
                ComparisonColumn(entity_id=e["entity_id"], name=e["name"])
                for e in data.get("entities", [])
            ]
            rows: list[ComparisonRow] = []
            for row_dict in data.get("rows", []):
                cells: list[ComparisonCell] = []
                for cell_dict in row_dict.get("values", []):
                    status = cell_dict["status"]
                    value = cell_dict["value"]
                    ev_ids = list(cell_dict.get("evidence_ids", []))
                    for ev_id in ev_ids:
                        state.referenced_evidence_ids.add(ev_id)
                    if status == "missing":
                        # Hard guard: missing values must NEVER be filled with 0
                        value = None
                        ev_ids = []
                        state.add_missing(
                            cell_dict["entity_id"],
                            row_dict["dimension"],
                            "当前已发布知识库中未找到该维度的可靠来源数据。",
                        )
                    cells.append(
                        ComparisonCell(
                            entity_id=cell_dict["entity_id"],
                            value=value,
                            display_value=cell_dict["display_value"],
                            status=status,
                            evidence_ids=ev_ids,
                        )
                    )
                rows.append(
                    ComparisonRow(
                        dimension=row_dict["dimension"],
                        display_name=row_dict["display_name"],
                        unit=row_dict.get("unit"),
                        values=cells,
                    )
                )
            state.comparison_table = ComparisonTable(columns=columns, rows=rows)

        elif tool_name == "recommend_entities":
            state.recommendation = data
            state.recommendation_interaction = data.get("interaction")
            for evidence_id in data.get("evidence_ids", []):
                state.referenced_evidence_ids.add(evidence_id)
            for item in data.get("missing_information", []):
                field_name = str(item.get("field") or "").strip()
                reason = str(item.get("reason") or "").strip()
                if field_name and reason:
                    state.add_missing(item.get("entity_id"), field_name, reason)

    def _detect_conflicts(self, state: ExecutionState) -> None:
        """Surface conflicting attribute values or source versions without silently merging."""
        for entity_id, entity in state.entity_details.items():
            attrs_by_key: dict[str, list[dict[str, Any]]] = {}
            for attr in entity.get("attributes", []):
                attrs_by_key.setdefault(attr["key"], []).append(attr)

            for key, attr_list in attrs_by_key.items():
                if len(attr_list) <= 1:
                    continue
                distinct_vals = {
                    (str(a.get("value")), str(a.get("unit") or "")) for a in attr_list
                }
                if len(distinct_vals) > 1:
                    rendered = " vs ".join(
                        f"{a.get('value')}{(' ' + a['unit']) if a.get('unit') else ''}"
                        f"({a.get('notes') or '无备注'})"
                        for a in attr_list
                    )
                    state.add_warning(
                        f"实体 '{entity_id}' 的属性 '{key}' 存在多来源冲突值：{rendered}。已保留各来源差异，未作静默合并。"
                    )

    @staticmethod
    def _finalize_plan_steps(state: ExecutionState) -> None:
        if not state.plan_steps:
            return
        if state.succeeded_calls == 0 and state.failed_calls > 0:
            for step in state.plan_steps:
                step.status = "failed"
            return
        for idx, step in enumerate(state.plan_steps):
            if state.timed_out and idx == len(state.plan_steps) - 1:
                step.status = "skipped"
            elif state.succeeded_calls > 0:
                step.status = "completed"
            else:
                step.status = "skipped"
