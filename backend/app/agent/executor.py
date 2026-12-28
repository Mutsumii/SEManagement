"""Bounded single-Agent tool execution loop and evidence coverage checker (Section 7.5–7.7)."""
from __future__ import annotations

import copy
import json
import logging
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from .action_boundary import ActionBoundary
from .config import ALLOWED_TOOL_NAMES, AgentConfig
from .decision_protocol import (
    INTERNAL_ACTION_FIELDS,
)
from .model_client import ModelClient
from .planner import ResearchPlanContext
from .prompts import TOOL_STEP_SYSTEM_PROMPT, build_tool_step_user_prompt
from .registry import ToolCallLog, ToolNotAllowedError, ToolRegistry
from ..services.research_methods import (
    ResearchMethodError,
    ResearchMethodLibrary,
    bounded_selected_methods,
)
from ..services.ontology import (
    OntologyError,
    get_ontology_registry,
)
from ..services.calculation import (
    CalculationEngine,
    CalculationError,
    ObservationBinding,
)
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
_ASCII_WORD_RE = re.compile(r"[a-z0-9]+")
_NEGATED_MODEL_PREFIX_RE = re.compile(
    r"(?:不要用|不得用|不能用|不用|别用|禁止用|排除|除了|"
    r"do\s+not\s+use|don't\s+use|without|excluding|except)"
    r"\s*(?:使用|拿|把|将)?\s*$",
    re.IGNORECASE,
)


def _explicit_entity_ids(query: str) -> list[str]:
    """Return stable entity IDs explicitly supplied by the user."""
    return list(dict.fromkeys(_EXPLICIT_ENTITY_ID_RE.findall(query)))


def _explicit_model_tokens(query: str) -> list[str]:
    tokens: list[str] = []
    for match in _MODEL_TOKEN_RE.finditer(query):
        prefix = query[max(0, match.start() - 24):match.start()]
        if _NEGATED_MODEL_PREFIX_RE.search(prefix):
            continue
        token = match.group(1)
        if token not in tokens:
            tokens.append(token)
    return tokens


def _negated_only_model_tokens(query: str) -> set[str]:
    positive = {token.casefold() for token in _explicit_model_tokens(query)}
    negated: set[str] = set()
    for match in _MODEL_TOKEN_RE.finditer(query):
        prefix = query[max(0, match.start() - 24):match.start()]
        if _NEGATED_MODEL_PREFIX_RE.search(prefix):
            token = match.group(1).casefold()
            if token not in positive:
                negated.add(token)
    return negated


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


def _entity_identity_labels(entity: dict[str, Any]) -> list[str]:
    return [
        str(value)
        for value in [
            entity.get("name"),
            entity.get("normalized_name"),
            *(entity.get("aliases") or []),
        ]
        if value
    ]


def _sequence_index(words: list[str], needle: list[str]) -> int:
    if not needle or len(needle) > len(words):
        return -1
    width = len(needle)
    for index in range(len(words) - width + 1):
        if words[index : index + width] == needle:
            return index
    return -1


def _model_token_words(token: str) -> list[str]:
    return _ASCII_WORD_RE.findall(token.casefold())


def _entity_mentions_model_token(entity: dict[str, Any], token: str) -> bool:
    needle = _model_token_words(token)
    compact_needle = "".join(needle)
    for label in _entity_identity_labels(entity):
        words = _ASCII_WORD_RE.findall(label.casefold())
        if _sequence_index(words, needle) >= 0:
            return True
        if compact_needle and compact_needle in "".join(words):
            return True
    return False


def _model_prefix_words(entity: dict[str, Any], token: str) -> list[str]:
    needle = _model_token_words(token)
    for label in _entity_identity_labels(entity):
        words = _ASCII_WORD_RE.findall(label.casefold())
        index = _sequence_index(words, needle)
        if index >= 0:
            return words[:index]
    return []


def _candidate_mentioned_in_query(
    entity: dict[str, Any],
    query: str,
    token: str,
) -> bool:
    prefix = _model_prefix_words(entity, token)
    if not prefix:
        return False
    query_words = set(_ASCII_WORD_RE.findall(query.casefold()))
    return any(word in query_words for word in prefix)


def _model_token_anchor(
    token: str,
    discovered: dict[str, dict[str, Any]],
    query: str,
) -> str | None:
    candidates = [
        (entity_id, entity)
        for entity_id, entity in discovered.items()
        if _entity_mentions_model_token(entity, token)
    ]
    if not candidates:
        return None
    mentioned = [
        entity_id
        for entity_id, entity in candidates
        if _candidate_mentioned_in_query(entity, query, token)
    ]
    if mentioned:
        return mentioned[0]

    token_normalized = token.casefold().replace(" ", "-")
    scored: list[tuple[int, int, str]] = []
    for order, (entity_id, entity) in enumerate(candidates):
        aliases = [
            str(alias).casefold().replace(" ", "-")
            for alias in entity.get("aliases") or []
        ]
        names = [
            str(name).casefold().replace(" ", "-")
            for name in [
                entity.get("name"),
                entity.get("normalized_name"),
            ]
            if name
        ]
        if any(alias == token_normalized for alias in aliases):
            score = 0
        elif any(
            alias.startswith(token_normalized + "-") for alias in aliases
        ):
            score = 1
        elif any(name == token_normalized for name in names):
            score = 2
        elif any(name.startswith(token_normalized + "-") for name in names):
            score = 3
        else:
            score = 4
        scored.append((score, order, entity_id))
    return min(scored)[2]


def _resolved_target_entity_ids(
    query: str,
    state: ExecutionState,
) -> set[str]:
    """Resolve explicit user targets without promoting fuzzy search candidates.

    Search results are a candidate pool.  A cloud instance or adjacent product
    that merely shares a model token must not become a target version unless
    the user mentions its distinguishing prefix/category or it shares the
    anchor product's same category and vendor/product prefix.
    """

    targets = set(_explicit_entity_ids(query))
    for named_target in _explicit_named_targets(query):
        folded = named_target.casefold()
        for entity_id, entity in state.discovered_entities.items():
            labels = [
                *(_entity_identity_labels(entity)),
                str(entity.get("entity_id") or ""),
            ]
            if any(label.casefold() == folded for label in labels):
                targets.add(entity_id)
                break

    for token in _explicit_model_tokens(query):
        candidates = [
            (entity_id, entity)
            for entity_id, entity in state.discovered_entities.items()
            if _entity_mentions_model_token(entity, token)
        ]
        if not candidates:
            continue
        anchor_id = _model_token_anchor(
            token,
            state.discovered_entities,
            query,
        )
        if anchor_id is None:
            continue
        anchor = state.discovered_entities.get(anchor_id) or {}
        anchor_prefix = set(_model_prefix_words(anchor, token))
        anchor_category = str(anchor.get("category") or "").casefold()

        for entity_id, entity in candidates:
            if entity_id == anchor_id:
                targets.add(entity_id)
                continue
            candidate_prefix = set(_model_prefix_words(entity, token))
            candidate_category = str(entity.get("category") or "").casefold()
            same_category = (
                not anchor_category
                or not candidate_category
                or anchor_category == candidate_category
            )
            shared_prefix = bool(anchor_prefix & candidate_prefix)
            compatible_family = same_category and (
                not anchor_prefix
                or not candidate_prefix
                or shared_prefix
            )
            mentioned = _candidate_mentioned_in_query(
                entity,
                query,
                token,
            )
            if compatible_family or mentioned:
                targets.add(entity_id)

    return targets


@dataclass
class ExecutionState:
    """Aggregated verifiable state produced by bounded professional tool calls."""

    plan_steps: list[PlanStep] = field(default_factory=list)
    execution_steps: list[ExecutionStep] = field(default_factory=list)
    tool_logs: list[ToolCallLog] = field(default_factory=list)
    discovered_entities: dict[str, dict[str, Any]] = field(default_factory=dict)
    entity_details: dict[str, dict[str, Any]] = field(default_factory=dict)
    entity_evidence_ids: dict[str, set[str]] = field(default_factory=dict)
    target_entity_ids: set[str] = field(default_factory=set)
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
    recommendation_request: dict[str, Any] | None = None
    recommendation_interaction: dict[str, Any] | None = None
    synthesis_invoked: bool = False
    methods: dict[str, dict[str, Any]] = field(default_factory=dict)
    method_order: list[str] = field(default_factory=list)
    method_observations: list[dict[str, Any]] = field(default_factory=list)
    method_events: list[dict[str, Any]] = field(default_factory=list)
    delivered_method_ids: set[str] = field(default_factory=set)
    undelivered_method_ids: set[str] = field(default_factory=set)
    method_prompt_seq: int = 0
    method_read_failures: int = 0
    protocol_errors: int = 0
    protocol_stopped: bool = False
    protocol_events: list[dict[str, Any]] = field(default_factory=list)
    ontology_registry: Any = None
    observation_bindings: dict[str, ObservationBinding] = field(default_factory=dict)
    calculations: list[dict[str, Any]] = field(default_factory=list)
    calculation_failures: list[dict[str, Any]] = field(default_factory=list)
    calculation_invalidated: bool = False
    material_requests: list[dict[str, Any]] = field(default_factory=list)
    material_collection_status: dict[str, Any] | None = None
    budget_registry: Any = None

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

    def add_method_event(self, stage: str, **fields: Any) -> None:
        event = {
            "seq": len(self.method_events) + 1,
            "stage": stage,
            **fields,
        }
        self.method_events.append(event)
        logger.info("method_event=%s", event)

    def record_method_prompt(
        self,
        *,
        request_role: str,
        method_candidates: list[dict[str, Any]],
        selected_methods: list[dict[str, Any]],
    ) -> None:
        """Record visibility and delivery at the moment a model prompt is built."""

        self.method_prompt_seq += 1
        candidate_ids = [
            str(item.get("id"))
            for item in method_candidates
            if isinstance(item, dict) and item.get("id")
        ]
        if candidate_ids:
            self.add_method_event(
                "visible",
                prompt_seq=self.method_prompt_seq,
                request_role=request_role,
                method_ids=candidate_ids,
            )

        selected_ids = {
            str(item.get("id"))
            for item in selected_methods
            if isinstance(item, dict) and item.get("id")
        }
        for method_id, record in self.methods.items():
            if (
                method_id in self.delivered_method_ids
                or method_id in self.undelivered_method_ids
            ):
                continue
            if method_id in selected_ids:
                self.delivered_method_ids.add(method_id)
                self.add_method_event(
                    "delivered",
                    method_id=method_id,
                    prompt_seq=self.method_prompt_seq,
                    request_role=request_role,
                    version=str(record.get("version") or ""),
                    sha256_prefix=str(record.get("sha256") or "")[:12],
                )
            elif method_id in self.method_order:
                self.undelivered_method_ids.add(method_id)
                self.add_method_event(
                    "not_delivered",
                    method_id=method_id,
                    prompt_seq=self.method_prompt_seq,
                    request_role=request_role,
                    reason="method_context_limit",
                )

    def finalize_method_delivery(self, reason: str) -> None:
        for method_id in self.method_order:
            if (
                method_id in self.delivered_method_ids
                or method_id in self.undelivered_method_ids
            ):
                continue
            self.undelivered_method_ids.add(method_id)
            self.add_method_event(
                "not_delivered",
                method_id=method_id,
                prompt_seq=self.method_prompt_seq,
                request_role=None,
                reason=reason,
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


def _observations_for_prompt(
    observations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep full payloads once while retaining a discoverable duplicate marker."""

    seen_payloads: dict[str, str] = {}
    compact: list[dict[str, Any]] = []
    for observation in observations:
        tool_name = observation.get("tool_name")
        data = observation.get("data")
        if tool_name in {"search_knowledge", "get_entity", "compare_entities"} and data is not None:
            signature = json.dumps(
                {"tool_name": tool_name, "data": data},
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
            first_step = seen_payloads.get(signature)
            if first_step is not None:
                compact.append(
                    {
                        "host_action": "duplicate_observation",
                        "step_id": observation.get("step_id"),
                        "same_as_step_id": first_step,
                        "tool_name": tool_name,
                        "arguments": observation.get("arguments"),
                        "ok": observation.get("ok"),
                        "output_summary": (
                            f"与 {first_step} 的工具返回数据相同；"
                            "本次不重复注入正文，请复用该结果。"
                        ),
                        "evidence_ids": list(
                            observation.get("evidence_ids") or []
                        ),
                        "warnings": list(observation.get("warnings") or []),
                        "error": observation.get("error"),
                    }
                )
                continue
            seen_payloads[signature] = str(
                observation.get("step_id") or len(compact) + 1
            )
        compact.append(observation)
    return compact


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
        *,
        method_library: ResearchMethodLibrary | None = None,
    ) -> None:
        self.registry = registry
        self.model_client = model_client
        self.config = config
        self.method_library = method_library
        self.action_boundary = ActionBoundary(max_tool_calls=self.config.max_tool_calls)

    def execute(
        self,
        query: str,
        plan_context: ResearchPlanContext,
        *,
        deadline_monotonic: float,
        verified_history: dict[str, Any] | None = None,
        material_collection_enabled: bool = False,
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
        method_candidates: list[dict[str, str]] = []
        ontology_registry = None
        if self.config.method_resources_enabled:
            try:
                if self.method_library is None:
                    self.method_library = ResearchMethodLibrary()
                method_candidates = self.method_library.shortlist(query, limit=3)
                if method_candidates:
                    state.add_method_event(
                        "catalog_candidate",
                        method_ids=[
                            str(item["id"])
                            for item in method_candidates
                            if item.get("id")
                        ],
                        read_method_available=bool(
                            self.config.method_resources_enabled
                        ),
                    )
                    hypothesis_only = any(
                        marker in query
                        for marker in (
                            "只有假设",
                            "没有观测",
                            "没有实测",
                            "hypothesis only",
                        )
                    )
                    existence_lookup_control = bool(
                        _explicit_entity_ids(query)
                        and not plan_context.dimensions
                    )
                    if (
                        not hypothesis_only
                        and not existence_lookup_control
                        and self.config.method_auto_route_enabled
                        and scoped_registry.remaining_budget > 0
                    ):
                        selected_method_id = str(
                            method_candidates[0]["id"]
                        )
                        state.add_method_event(
                            "attempted",
                            prompt_seq=state.method_prompt_seq,
                            method_id=selected_method_id,
                            source="host_auto_route",
                        )
                        self._invoke_method_read(
                            scoped_registry=scoped_registry,
                            state=state,
                            decision={"id": selected_method_id},
                        )
            except ResearchMethodError as exc:
                state.add_warning(
                    f"研究方法目录不可用 ({exc.code})：{exc} 本轮将跳过方法卡。"
                )
        try:
            ontology_registry = get_ontology_registry()
            state.ontology_registry = ontology_registry
        except OntologyError as exc:
            state.add_warning(
                f"领域词表不可用 ({exc.code})：{exc} 本轮仅按原有证据边界处理。"
            )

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
        explanation_request = any(
            marker in query
            for marker in (
                "为什么",
                "为何",
                "解释",
                "介绍",
                "优势",
                "劣势",
                "适用场景",
                "适合",
            )
        )
        if len(model_tokens) == 1 and explanation_request:
            token = model_tokens[0]
            if scoped_registry.remaining_budget > 1:
                step_index += 1
                search_calls += 1
                result = self._invoke_and_record(
                    scoped_registry=scoped_registry,
                    state=state,
                    step_id=f"exec-{step_index}",
                    tool_name="search_knowledge",
                    arguments={
                        "query": token,
                        "entity_types": ["product"],
                        "limit": 5,
                    },
                    input_summary=f"按问题中的显式产品型号 {token} 定位解释对象",
                )
                if result.ok and isinstance(result.data, dict):
                    items = result.data.get("items") or []
                    if items and scoped_registry.remaining_budget > 0:
                        entity_id = items[0]["entity_id"]
                        step_index += 1
                        self._invoke_and_record(
                            scoped_registry=scoped_registry,
                            state=state,
                            step_id=f"exec-{step_index}",
                            tool_name="get_entity",
                            arguments={"entity_id": entity_id},
                            input_summary=(
                                f"读取 {entity_id} 的属性和证据，"
                                "用于回答用户的选择问题"
                            ),
                        )
                        initial_phase_done = True
        elif (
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
            negated_tokens = _negated_only_model_tokens(query)
            if negated_tokens:
                comparison_targets = [
                    target
                    for target in comparison_targets
                    if not any(
                        token in target.casefold()
                        for token in negated_tokens
                    )
                ]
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
                self._comparison_required(plan_context, state, query=query)
                and scoped_registry.remaining_budget <= 2
            ):
                step_index += self._ensure_required_comparison(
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
            available_internal_actions: list[dict[str, Any]] = [
                *(
                    [
                        {
                            "action": "read_method",
                            "purpose": "按 ID 读取一张与问题相关的研究方法卡",
                            "fields": sorted(INTERNAL_ACTION_FIELDS["read_method"]),
                            "response_example": {
                                "action": "read_method",
                                "id": "method_candidates 中的方法 ID",
                            },
                        }
                    ]
                    if self.config.method_resources_enabled
                    else []
                ),
                *(
                    [
                        {
                            "action": "calculate",
                            "purpose": "对 observation_refs 中已核实观察做受控计算",
                            "fields": sorted(INTERNAL_ACTION_FIELDS["calculate"]),
                            "operations": {
                                "convert": {
                                    "value": "ref",
                                    "target_unit": "unit",
                                },
                                "difference": {
                                    "left": "ref",
                                    "right": "ref",
                                },
                                "relative_change": {
                                    "before": "ref",
                                    "after": "ref",
                                },
                                "kv_payload_v1": {
                                    "layers": "ref",
                                    "kv_heads": "ref",
                                    "head_dimension": "ref",
                                    "bytes_per_element": "ref",
                                    "sequence_lengths": ["ref"],
                                },
                                "device_headroom_v1": {
                                    "budget_capacity": "ref",
                                    "resident_weights": "ref",
                                    "runtime_workspace": "ref",
                                    "reserved": "ref",
                                    "cache_occupancy": "ref",
                                },
                                "goodput_v1": {
                                    "joint_point": {
                                        "joint_successes": "ref",
                                        "duration_seconds": "ref",
                                    },
                                    "marginal_range": {
                                        "a": "ref",
                                        "b": "ref",
                                        "population": "ref",
                                        "duration_seconds": "ref",
                                    },
                                    "joint_with_marginal_bounds": {
                                        "joint_successes": "ref",
                                        "a": "ref",
                                        "b": "ref",
                                        "population": "ref",
                                        "duration_seconds": "ref",
                                    },
                                },
                            },
                            "operation_names": [
                                "convert",
                                "difference",
                                "relative_change",
                                "kv_payload_v1",
                                "device_headroom_v1",
                                "goodput_v1",
                            ],
                        }
                    ]
                    if ontology_registry is not None
                    else []
                ),
                *(
                    [
                        {
                            "action": "request_material",
                            "purpose": "表达一个会改变判断的公开材料缺口，由宿主授权作用域决定是否采集",
                            "fields": sorted(
                                INTERNAL_ACTION_FIELDS["request_material"]
                            ),
                            "need_guidance": "说明缺失观察、判断价值和必要范围，不含私有细节",
                        }
                    ]
                    if material_collection_enabled
                    else []
                ),
            ]
            selected_methods_for_prompt = bounded_selected_methods(
                state.methods, state.method_order
            )
            state.record_method_prompt(
                request_role="tool_step",
                method_candidates=method_candidates,
                selected_methods=selected_methods_for_prompt,
            )

            user_prompt = build_tool_step_user_prompt(
                query=query,
                plan_context=plan_context.to_prompt_dict(),
                remaining_budget=scoped_registry.remaining_budget,
                supplement_round=supplement_round,
                max_supplement_rounds=self.config.max_supplement_rounds,
                observations=_observations_for_prompt(state.observations),
                unresolved_evidence_ids=unresolved,
                discovered_entities=discovered_summary,
                verified_history=verified_history,
                method_candidates=method_candidates,
                selected_methods=selected_methods_for_prompt,
                ontology_guidance=(
                    ontology_registry.guidance(
                        query,
                        context_text=" ".join(
                            [
                                str(entity.get("name") or "")
                                + " "
                                + str(entity.get("category") or "")
                                + " "
                                + str(entity.get("description") or "")
                                for entity in state.discovered_entities.values()
                            ]
                            + [
                                f"{attribute.get('key')} "
                                f"{attribute.get('display_name')} "
                                f"{attribute.get('notes') or ''}"
                                for entity in state.entity_details.values()
                                for attribute in entity.get("attributes") or []
                            ]
                        ),
                    )
                    if ontology_registry is not None
                    else None
                ),
                observation_refs=[
                    binding.prompt_dict()
                    for binding in state.observation_bindings.values()
                ],
                verified_calculations=list(state.calculations),
                available_internal_actions=available_internal_actions,
            )

            decision = self.model_client.complete_json(
                system_prompt=TOOL_STEP_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.0,
                timeout_seconds=min(float(self.config.llm_timeout_seconds), remaining_time),
            )

            verdict = self.action_boundary.evaluate_decision(
                decision,
                scoped_registry=scoped_registry,
                available_internal_actions=available_internal_actions,
                state=state,
                method_candidates=method_candidates,
            )
            if not verdict.accepted:
                if verdict.stop_loop:
                    break
                continue

            assert verdict.decision is not None
            decision = verdict.decision
            action = str(decision["action"])

            if action == "read_method":
                self._invoke_method_read(
                    scoped_registry=scoped_registry,
                    state=state,
                    decision=decision,
                )
                if self.action_boundary.check_budget_exhausted(
                    scoped_registry=scoped_registry,
                    state=state,
                    context_label="方法与专业工具",
                ):
                    break
                continue

            if action == "calculate":
                self._invoke_calculation(
                    scoped_registry=scoped_registry,
                    state=state,
                    decision=decision,
                )
                if self.action_boundary.check_budget_exhausted(
                    scoped_registry=scoped_registry,
                    state=state,
                    context_label="计算、方法与专业工具",
                ):
                    break
                continue

            if action == "request_material":
                self._record_material_request(
                    scoped_registry=scoped_registry,
                    state=state,
                    decision=decision,
                    collection_enabled=material_collection_enabled,
                )
                if self.action_boundary.check_budget_exhausted(
                    scoped_registry=scoped_registry,
                    state=state,
                    context_label="补证请求与专业工具",
                ):
                    break
                continue

            if action == "finish":
                if (
                    search_calls == 0
                    and scoped_registry.remaining_budget > 0
                    and (
                        verified_history is not None
                        or self._should_backfill_search(
                            query=query,
                            plan_context=plan_context,
                            state=state,
                        )
                    )
                ):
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

            raw_tool_name = str(decision.get("tool_name") or "").strip()
            arguments = decision.get("arguments")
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
                requested_entity_id = str(arguments.get("entity_id") or "")
                state.observations.append(
                    {
                        "host_action": "duplicate_skipped",
                        "tool_name": "get_entity",
                        "ok": False,
                        "arguments": copy.deepcopy(arguments),
                        "output_summary": (
                            f"实体 {requested_entity_id} 的详情已经加载；"
                            "宿主未执行重复工具调用，请直接使用已有属性或继续比较/取证。"
                        ),
                        "evidence_ids": [],
                        "missing_fields": [],
                        "warnings": [],
                        "error": None,
                    }
                )
                if duplicate_skips >= 2:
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

        if (
            _explicit_entity_ids(query)
            or _explicit_model_tokens(query)
            or _explicit_named_targets(query)
        ):
            state.target_entity_ids = _resolved_target_entity_ids(query, state)

        state.tool_logs = scoped_registry.logs
        state.budget_registry = scoped_registry
        return state

    def requery_after_publish(
        self,
        *,
        query: str,
        plan_context: ResearchPlanContext,
        state: ExecutionState,
        published_entity_ids: list[str],
        deadline_monotonic: float,
    ) -> dict[str, Any]:
        """Re-read freshly auto-published knowledge through the normal read-only tools.

        Opens a fresh read-only scoped registry pass so all entities, comparison
        cells, and citations come strictly from the committed SQLite snapshots
        (never from in-memory collector text).
        """
        fresh_registry = self.registry.scoped(
            max_calls=self.config.max_tool_calls,
            timeout_seconds=self.config.tool_timeout_seconds,
        )
        # Keep prior steps for audit, start fresh step IDs for post-publish re-query
        step_index = len(state.execution_steps)

        # Remove stale "missing/not found" warnings & missing_information for entities now published
        published_set = set(published_entity_ids)
        # Preserve already-loaded relevant entities that match explicit user targets (e.g. T2 comparison partner)
        existing_relevant_ids = [
            eid
            for eid in list(state.target_entity_ids or state.entity_details.keys())
            if eid in state.entity_details and eid not in published_set
        ]
        # If initial search hit unrelated fallback entities (e.g. Cerebras when asking for Gaudi 3),
        # keep only entities actually named in the query + newly published entities.
        query_folded = query.casefold()
        kept_partner_ids: list[str] = []
        for eid in existing_relevant_ids:
            ent = state.entity_details.get(eid) or {}
            labels = [
                str(ent.get("name") or "").casefold(),
                *(str(a).casefold() for a in ent.get("aliases") or []),
            ]
            # Check if any distinctive token of this entity is in the user query
            tokens = [
                tok
                for lbl in labels
                for tok in re.findall(r"[a-z0-9]{3,}", lbl)
                if tok not in {"nvidia", "amd", "intel", "gpu", "sxm", "pcie", "pro", "ai"}
            ]
            if any(tok in query_folded for tok in tokens) or eid.casefold() in query_folded:
                kept_partner_ids.append(eid)

        target_ids = list(dict.fromkeys([*kept_partner_ids, *published_entity_ids]))

        # Clear stale empty/fallback state so fresh DB results take full precedence
        state.entity_details = {
            eid: ent for eid, ent in state.entity_details.items() if eid in kept_partner_ids
        }
        state.discovered_entities = {
            eid: ent for eid, ent in state.discovered_entities.items() if eid in kept_partner_ids
        }
        state.comparison_table = ComparisonTable()
        state.missing_information = []
        state.warnings = [
            w for w in state.warnings
            if not any(
                stale in w
                for stale in (
                    "未命中任何已发布实体",
                    "未找到",
                    "工具预算",
                    "调用次数上限",
                    "原始需求关键词未直接命中",
                    "已表达补证需求",
                )
            )
        ]

        requeried_entity_ids: list[str] = []
        requeried_evidence_ids: list[str] = []

        # 1. Re-fetch each published entity (and kept comparison partner) via read-only get_entity
        for eid in target_ids:
            if fresh_registry.remaining_budget <= 1 or (deadline_monotonic - time.monotonic()) <= 3.0:
                break
            step_index += 1
            res = self._invoke_and_record(
                scoped_registry=fresh_registry,
                state=state,
                step_id=f"exec-requery-{step_index}",
                tool_name="get_entity",
                arguments={"entity_id": eid},
                input_summary=f"联网核验入库后重新从已发布库读取实体 {eid}",
            )
            if res.ok:
                requeried_entity_ids.append(eid)

        # 2. If >=2 target entities exist, run compare_entities via normal read-only tool
        if (
            len(requeried_entity_ids) >= 2
            and fresh_registry.remaining_budget >= 2
            and (deadline_monotonic - time.monotonic()) > 3.0
        ):
            dims = list(plan_context.dimensions or [])
            if not dims:
                dims = ["memory_capacity_gb", "memory_bandwidth_tb_s", "power_consumption_w", "interconnect"]
            step_index += 1
            self._invoke_and_record(
                scoped_registry=fresh_registry,
                state=state,
                step_id=f"exec-requery-{step_index}",
                tool_name="compare_entities",
                arguments={"entity_ids": requeried_entity_ids[:8], "dimensions": dims},
                input_summary="基于补证入库后的最新已发布快照执行结构化比较",
            )

        # 3. Resolve all target evidence IDs via read-only get_evidence from the fresh DB
        target_ev_ids = sorted(
            {
                ev_id
                for eid in requeried_entity_ids
                for ev_id in state.entity_evidence_ids.get(eid, set())
            }
        )
        # Drop citations that belong only to unrelated entities from the pre-acquisition miss
        state.resolved_citations = {
            ev_id: cit
            for ev_id, cit in state.resolved_citations.items()
            if ev_id in target_ev_ids
        }
        pending_eids = [ev_id for ev_id in target_ev_ids if ev_id not in state.resolved_citations]
        while (
            pending_eids
            and fresh_registry.remaining_budget > 0
            and (deadline_monotonic - time.monotonic()) > 2.0
        ):
            batch = pending_eids[:20]
            pending_eids = pending_eids[20:]
            step_index += 1
            res = self._invoke_and_record(
                scoped_registry=fresh_registry,
                state=state,
                step_id=f"exec-requery-{step_index}",
                tool_name="get_evidence",
                arguments={"evidence_ids": batch},
                input_summary=f"从已发布库核实补证入库的 {len(batch)} 条证据原文与定位",
            )
            if res.ok:
                requeried_evidence_ids.extend(res.evidence_ids)

        state.target_entity_ids = set(requeried_entity_ids)
        self._detect_conflicts(state)
        self._finalize_plan_steps(state)
        state.tool_logs.extend(fresh_registry.logs)
        return {
            "requeried_entity_ids": requeried_entity_ids,
            "requeried_evidence_ids": sorted(set(requeried_evidence_ids or list(state.resolved_citations.keys()))),
            "tool_calls_used": fresh_registry.call_count,
        }

    @staticmethod
    def _should_backfill_search(
        *,
        query: str,
        plan_context: ResearchPlanContext,
        state: ExecutionState,
    ) -> bool:
        """Avoid replacing an evidence-driven finish with an unrelated search."""

        recommendation_has_candidates = bool(
            isinstance(state.recommendation, dict)
            and state.recommendation.get("candidates")
        )
        if (
            state.discovered_entities
            or state.entity_details
            or state.resolved_citations
            or state.comparison_table.rows
            or recommendation_has_candidates
        ):
            return False

        explicit_ids = _explicit_entity_ids(query)
        if explicit_ids and state.execution_steps:
            all_steps_were_id_lookups = all(
                step.tool_name == "get_entity"
                for step in state.execution_steps
            )
            all_lookups_failed = all(
                step.status == "failed" and step.error is not None
                for step in state.execution_steps
            )
            has_new_named_target = bool(
                _explicit_model_tokens(query) or _explicit_named_targets(query)
            )
            other_plan_targets = [
                target
                for target in plan_context.target_queries
                if not any(entity_id in target for entity_id in explicit_ids)
            ]
            if (
                all_steps_were_id_lookups
                and all_lookups_failed
                and not has_new_named_target
                and not other_plan_targets
            ):
                return False
        return True

    def _invoke_method_read(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: ExecutionState,
        decision: dict[str, Any],
    ) -> None:
        """Execute one host-only method read under the shared tool budget."""

        raw_method_id = decision.get("id")
        method_id = (
            raw_method_id.strip()
            if isinstance(raw_method_id, str)
            else raw_method_id
        )
        started = time.monotonic()
        record: dict[str, str] | None = None
        reused_existing = False
        error_code: str | None = None
        error_message: str | None = None
        state.add_method_event(
            "dispatched",
            prompt_seq=state.method_prompt_seq,
            method_id=method_id if isinstance(method_id, str) else None,
        )
        try:
            if self.method_library is None:
                raise ResearchMethodError(
                    "METHOD_UNAVAILABLE", "Method library is not available."
                )
            if not isinstance(method_id, str):
                raise ResearchMethodError(
                    "METHOD_INVALID_ID", "Method decision must include a string id."
                )
            if method_id in state.methods:
                record = state.methods[method_id]
                reused_existing = True
            else:
                record = self.method_library.read(method_id)
        except ResearchMethodError as exc:
            error_code = exc.code
            error_message = str(exc)
        except Exception:
            error_code = "METHOD_UNAVAILABLE"
            error_message = "Method card could not be read."

        latency_ms = int((time.monotonic() - started) * 1000)
        warnings: list[str] = []
        if record is None:
            state.method_read_failures += 1
            state.add_method_event(
                "failed",
                prompt_seq=state.method_prompt_seq,
                method_id=method_id if isinstance(method_id, str) else None,
                error_code=error_code or "METHOD_UNAVAILABLE",
            )
            warnings.append(
                "方法卡读取失败，未将其内容作为研究依据，也未生成 Evidence。"
            )
            state.add_warning(
                f"方法卡读取失败 ({error_code or 'METHOD_UNAVAILABLE'}): "
                f"{error_message or 'Method card could not be read.'}"
            )
        else:
            state.methods[record["id"]] = record
            if record["id"] in state.method_order:
                state.method_order.remove(record["id"])
            state.method_order.append(record["id"])
            state.add_method_event(
                "reused" if reused_existing else "read_succeeded",
                prompt_seq=state.method_prompt_seq,
                method_id=record["id"],
                version=record["version"],
                sha256_prefix=record["sha256"][:12],
            )

        consumed = scoped_registry.consume_internal_call(
            "internal:read_method",
            {"id": method_id},
            ok=record is not None,
            latency_ms=latency_ms,
            warnings=warnings,
            error_code=error_code,
            error_message=error_message,
        )
        if not consumed:
            return

        if record is not None:
            summary = (
                (
                    f"已复用本轮已读取的研究方法 {record['id']} "
                    f"（版本 {record['version']}），不重复注入正文，"
                    if reused_existing
                    else f"已读取研究方法 {record['id']}（版本 {record['version']}），"
                )
                +
                "仅用于分析，不作为 Evidence。"
            )
        else:
            summary = "方法卡读取失败，未载入正文。"
        observation = {
            "internal_action": "read_method",
            "id": method_id if isinstance(method_id, str) else None,
            "ok": record is not None,
            "output_summary": summary,
            "error": (
                {"code": error_code, "message": error_message}
                if error_code
                else None
            ),
            "warnings": warnings,
        }
        state.method_observations.append(observation)
        state.observations.append(dict(observation))

    @staticmethod
    def _refresh_observation_bindings(state: ExecutionState) -> None:
        """Bind only verified, request-visible observations for calculation."""

        ontology = state.ontology_registry
        if ontology is None:
            state.observation_bindings = {}
            return
        bindings: dict[str, ObservationBinding] = {}
        for entity_id, entity in state.entity_details.items():
            for attribute in entity.get("attributes") or []:
                evidence_ids = [
                    str(item)
                    for item in attribute.get("evidence_ids") or []
                    if str(item) in state.resolved_citations
                ]
                required_evidence = [
                    str(item) for item in attribute.get("evidence_ids") or []
                ]
                if (
                    not evidence_ids
                    or set(evidence_ids) != set(required_evidence)
                ):
                    continue
                metric_id = ontology.metric_for_attribute(attribute)
                if metric_id is not None:
                    evaluation = ontology.evaluate_attributes(
                        metric_id,
                        [attribute],
                        entity=entity,
                    )
                    if evaluation.status != "available":
                        continue
                    raw_value = evaluation.original_value
                    unit = evaluation.unit
                    scope = evaluation.scope
                    definition = evaluation.definition
                else:
                    if attribute.get("value_type") != "number":
                        continue
                    raw_value = attribute.get("normalized_value")
                    if raw_value is None:
                        raw_value = attribute.get("value")
                    if isinstance(raw_value, bool) or raw_value is None:
                        continue
                    unit = attribute.get("unit")
                    scope = None
                    definition = None
                ref = f"obs:{entity_id}:{attribute.get('attribute_id')}"
                bindings[ref] = ObservationBinding(
                    ref=ref,
                    entity_id=entity_id,
                    entity_name=str(entity.get("name") or entity_id),
                    attribute_id=str(attribute.get("attribute_id") or ""),
                    attribute_key=str(attribute.get("key") or ""),
                    metric_id=metric_id,
                    value=str(raw_value),
                    unit=unit,
                    scope=scope,
                    definition=definition,
                    evidence_ids=tuple(evidence_ids),
                    version=(
                        int(entity["version"])
                        if isinstance(entity.get("version"), int)
                        else None
                    ),
                    context=ontology.attribute_context(attribute),
                )
        state.observation_bindings = bindings

    def _invoke_calculation(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: ExecutionState,
        decision: dict[str, Any],
    ) -> None:
        operation = str(decision.get("operation") or "").strip()
        operands = decision.get("operands")
        action_arguments = {
            "operation": operation,
            "operands": operands,
            "target_unit": decision.get("target_unit"),
        }
        started = time.monotonic()
        result: dict[str, Any] | None = None
        error_code: str | None = None
        error_message: str | None = None
        try:
            if state.ontology_registry is None:
                raise CalculationError(
                    "ONTOLOGY_UNAVAILABLE",
                    "Ontology is unavailable; calculation was not executed.",
                )
            engine = CalculationEngine(state.ontology_registry)
            current = engine.current_bindings(state.observation_bindings)
            result = engine.calculate(decision, current)
            existing_ids = {
                int(str(item.get("result_ref", "")).split(":", 1)[-1])
                for item in state.calculations
                if str(item.get("result_ref", "")).startswith("calc:")
                and str(item.get("result_ref", "")).split(":", 1)[-1].isdigit()
            }
            result["result_ref"] = f"calc:{max(existing_ids, default=0) + 1}"
            state.calculations = CalculationEngine.refresh_results(
                state.calculations,
                state.observation_bindings,
            )
            state.calculations.append(result)
            self._reconcile_goodput_results(state)
        except CalculationError as exc:
            error_code = exc.code
            error_message = str(exc)
        except Exception:
            error_code = "NOT_CALCULABLE"
            error_message = "Calculation could not be completed."

        latency_ms = int((time.monotonic() - started) * 1000)
        consumed = scoped_registry.consume_internal_call(
            "internal:calculate",
            action_arguments,
            ok=result is not None,
            latency_ms=latency_ms,
            error_code=error_code,
            error_message=error_message,
        )
        if not consumed:
            return
        if result is None:
            state.calculation_failures.append(
                {
                    "operation": operation,
                    "error_code": error_code or "NOT_CALCULABLE",
                    "message": error_message or "条件不足，未产生数值。",
                }
            )
            state.add_warning(
                f"受控计算未执行 ({error_code or 'NOT_CALCULABLE'}): "
                f"{error_message or '条件不足，已拒绝产生数值。'}"
            )
        observation = {
            "internal_action": "calculate",
            "ok": result is not None,
            "operation": operation,
            "result_ref": result.get("result_ref") if result else None,
            "display_value": result.get("display_value") if result else None,
            "formula_version": result.get("formula_version") if result else None,
            "error": (
                {"code": error_code, "message": error_message}
                if error_code
                else None
            ),
        }
        state.observations.append(observation)

    @staticmethod
    def _reconcile_goodput_results(state: ExecutionState) -> None:
        """Reject a point estimate that contradicts verified marginal bounds."""

        points = [
            item
            for item in state.calculations
            if item.get("operation") == "goodput_v1"
            and item.get("result_kind") == "observed_rate"
        ]
        intervals = [
            item
            for item in state.calculations
            if item.get("operation") == "goodput_v1"
            and item.get("result_kind") == "joint_interval"
        ]
        for point in points:
            point_refs = {
                str(operand.get("ref") or "")
                for operand in point.get("operands") or []
            }
            for interval in intervals:
                interval_operands = interval.get("operands") or []
                interval_refs = {
                    str(operand.get("ref") or "")
                    for operand in interval_operands
                }
                common = point_refs & interval_refs
                if len(common) != 1:
                    continue
                duration_operand = next(
                    (
                        operand
                        for operand in interval_operands
                        if str(operand.get("ref") or "") in common
                    ),
                    None,
                )
                count_range = interval.get("joint_count_range")
                if not duration_operand or not isinstance(count_range, list):
                    continue
                try:
                    joint_count = Decimal(str(point["exact_decimal"])) * Decimal(
                        str(duration_operand.get("value"))
                    )
                except (InvalidOperation, ValueError):
                    continue
                if (
                    joint_count != joint_count.to_integral_value()
                    or not (int(count_range[0]) <= int(joint_count) <= int(count_range[1]))
                ):
                    state.calculations.remove(point)
                    state.calculation_failures.append(
                        {
                            "operation": "goodput_v1",
                            "error_code": "INPUT_CONFLICT",
                            "message": (
                                "联合计数与边际计数可证明的交集范围冲突，"
                                "已撤下确定点值并保留边际区间。"
                            ),
                        }
                    )
                    state.add_warning(
                        "联合 goodput 与边际界限冲突，确定点值已拒算；"
                        "仅保留可独立证明的区间和原始观察。"
                    )
                else:
                    interval_operands = [
                        operand
                        for operand in interval_operands
                        if isinstance(operand, dict)
                    ]
                    threshold_operands = sorted(
                        (
                            {
                                "threshold_id": (
                                    (operand.get("context") or {}).get(
                                        "threshold_id"
                                    )
                                ),
                                "meaning": (
                                    (operand.get("context") or {}).get(
                                        "threshold_meaning"
                                    )
                                ),
                            }
                            for operand in interval_operands
                            if (operand.get("context") or {}).get("threshold_id")
                        ),
                        key=lambda item: str(item.get("threshold_id") or ""),
                    )
                    point["marginal_range"] = interval.get("marginal_range") or {
                        "display_value": interval.get("display_value"),
                        "exact_range": interval.get("exact_range"),
                        "joint_count_range": list(count_range),
                        "formula": interval.get("formula"),
                        "formula_version": interval.get("formula_version"),
                        "limits": list(interval.get("limits") or []),
                        "thresholds": (
                            list(interval.get("thresholds") or [])
                            or threshold_operands
                        ),
                    }
                break

    def _record_material_request(
        self,
        *,
        scoped_registry: ToolRegistry,
        state: ExecutionState,
        decision: dict[str, Any],
        collection_enabled: bool,
    ) -> None:
        raw_need = decision.get("need")
        need = raw_need.strip() if isinstance(raw_need, str) else ""
        ok = collection_enabled and bool(need) and len(need) <= 2000
        error_code: str | None = None
        error_message: str | None = None
        if not collection_enabled:
            error_code = "SCOPE_DENIED"
            error_message = "Material collection is not enabled for this host."
        elif not need or len(need) > 2000:
            error_code = "VALIDATION_ERROR"
            error_message = "request_material requires a concise non-empty need."
        if ok:
            state.material_requests.append(
                {
                    "need": need,
                    "scope": "host_mediated_public_gap",
                }
            )
        consumed = scoped_registry.consume_internal_call(
            "internal:request_material",
            {"need": need[:240]},
            ok=ok,
            warnings=[],
            error_code=error_code,
            error_message=error_message,
        )
        if not consumed:
            return
        state.observations.append(
            {
                "internal_action": "request_material",
                "ok": ok,
                "status": (
                    "submitted_to_host" if ok else "rejected"
                ),
                "output_summary": (
                    "补证需求已提交宿主，是否执行由授权作用域决定；"
                    "未审材料不会进入本次研究上下文。"
                    if ok
                    else "补证需求未提交。"
                ),
                "error": (
                    {"code": error_code, "message": error_message}
                    if error_code
                    else None
                ),
            }
        )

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
        comparison_intent = any(
            marker in query.casefold()
            for marker in ("比较", "对比", "compare")
        )
        if comparison_intent and len(state.entity_details) < 2:
            loaded = ", ".join(
                str(entity.get("name") or entity_id)
                for entity_id, entity in state.entity_details.items()
            ) or "无"
            state.add_missing(
                None,
                "comparison_target",
                (
                    "比较至少需要两个已发布实体；当前仅核实到"
                    f" {loaded}，缺少第二个比较对象，不能形成完整比较表。"
                ),
            )
            state.add_warning(
                "比较任务不足两个已发布实体；保留单对象事实并明确比较失败，"
                "不自行编造第二个产品。"
            )
            return 0
        if (
            not self._comparison_required(plan_context, state, query=query)
            or scoped_registry.remaining_budget <= 0
        ):
            return 0

        calls_used = 0
        if len(state.entity_details) < 2:
            unloaded_candidates = [
                entity_id
                for entity_id in state.discovered_entities
                if entity_id not in state.entity_details
            ]
            for entity_id in unloaded_candidates:
                if len(state.entity_details) >= 2 or scoped_registry.remaining_budget <= 1:
                    break
                calls_used += 1
                self._invoke_and_record(
                    scoped_registry=scoped_registry,
                    state=state,
                    step_id=f"exec-{step_index_start + calls_used}",
                    tool_name="get_entity",
                    arguments={"entity_id": entity_id},
                    input_summary=f"为保留缺失值比较补载候选实体 {entity_id}",
                )

        if len(state.entity_details) < 2 or scoped_registry.remaining_budget <= 0:
            return calls_used

        calls_used += self._run_required_comparison(
            scoped_registry=scoped_registry,
            state=state,
            plan_context=plan_context,
            step_index_start=step_index_start + calls_used,
            query=query,
        )
        return calls_used

    @staticmethod
    def _comparison_required(
        plan_context: ResearchPlanContext,
        state: ExecutionState,
        *,
        query: str = "",
    ) -> bool:
        if state.comparison_table.rows:
            return False
        if len(state.entity_details) >= 2:
            return True
        return bool(
            query
            and _MISSING_AS_ZERO_RE.search(query)
            and len(
                set(state.entity_details) | set(state.discovered_entities)
            ) >= 2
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
            if tool_name == "recommend_entities":
                state.recommendation_request = copy.deepcopy(arguments)
            self._ingest_tool_data(
                state,
                tool_name,
                result.data,
                evidence_ids=result.evidence_ids,
            )
        elif not result.ok and result.error is not None:
            state.add_warning(
                f"工具 {tool_name} 执行失败 ({result.error.code}): {result.error.message}"
            )

        self._refresh_observation_bindings(state)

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
        *,
        evidence_ids: list[str] | None = None,
    ) -> None:
        if tool_name == "search_knowledge":
            for item in data.get("items", []):
                eid = item["entity_id"]
                state.discovered_entities[eid] = item
                state.entity_evidence_ids.setdefault(eid, set()).update(
                    str(evidence_id)
                    for evidence_id in item.get("evidence_ids", [])
                )
                for ev_id in item.get("evidence_ids", []):
                    state.referenced_evidence_ids.add(ev_id)

        elif tool_name == "get_entity":
            eid = data["entity_id"]
            state.entity_details[eid] = data
            state.entity_evidence_ids.setdefault(eid, set()).update(
                str(evidence_id) for evidence_id in (evidence_ids or [])
            )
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
