"""Pydantic v2 contract models for the G02 Research Agent and Professional Tools.

Strictly aligned with the frozen v1.3 JSON Schemas under `contracts/`:
- contracts/agent-request.schema.json
- contracts/agent-response.schema.json
- contracts/tool-result.schema.json
- contracts/tools/search-knowledge.schema.json & .result.schema.json
- contracts/tools/get-entity.schema.json & .result.schema.json
- contracts/tools/get-evidence.schema.json & .result.schema.json
- contracts/tools/compare-entities.schema.json & .result.schema.json
- contracts/tools/recommend-entities.schema.json & .result.schema.json
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
KEY_PATTERN = r"^[a-z][a-z0-9_]*$"
ERROR_CODE_PATTERN = r"^[A-Z][A-Z0-9_]*$"

StableId = Annotated[str, Field(min_length=1, max_length=128, pattern=ID_PATTERN)]
AttributeKey = Annotated[str, Field(min_length=1, max_length=100, pattern=KEY_PATTERN)]
ErrorCode = Annotated[str, Field(min_length=1, pattern=ERROR_CODE_PATTERN)]

ToolName = Literal[
    "search_knowledge",
    "get_entity",
    "get_evidence",
    "compare_entities",
    "recommend_entities",
]
EntityType = Literal["industry", "product", "technology"]
SourceType = Literal["official_doc", "vendor_page", "paper", "dataset", "other"]
MatchedBy = Literal["name", "alias", "keyword", "semantic"]
ValueType = Literal["number", "string", "boolean", "object"]
CellStatus = Literal["available", "missing", "not_comparable"]
PlanStatus = Literal["planned", "in_progress", "completed", "skipped", "failed"]
StepStatus = Literal["succeeded", "failed", "skipped"]
AgentStatus = Literal["completed", "partial", "failed"]


def _check_unique(values: list[str], field_name: str) -> list[str]:
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} must contain unique items")
    return values


def _check_iso_datetime(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.replace("Z", "+00:00") if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO 8601 date-time string: {value}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"date-time string must include timezone: {value}")
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Shared Error Detail
# ---------------------------------------------------------------------------


class ErrorDetail(StrictModel):
    code: ErrorCode
    message: str = Field(min_length=1)
    retryable: bool


# ---------------------------------------------------------------------------
# Agent Request Models (contracts/agent-request.schema.json)
# ---------------------------------------------------------------------------


class ConversationMessage(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)


class ResearchConstraints(StrictModel):
    focus: list[Annotated[str, Field(min_length=1)]] | None = None
    deployment_context: str | None = None
    must_include_evidence: bool = True

    @field_validator("focus")
    @classmethod
    def _validate_unique_focus(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            _check_unique(v, "focus")
        return v


class AgentRequest(StrictModel):
    query: str = Field(min_length=1, max_length=5000)
    conversation_history: list[ConversationMessage] = Field(
        default_factory=list, max_length=20
    )
    constraints: ResearchConstraints = Field(default_factory=ResearchConstraints)
    recommendation_context: dict[str, Any] | None = None
    previous_result_ref: StableId | None = None


# ---------------------------------------------------------------------------
# Tool Input Models (contracts/tools/*.schema.json)
# ---------------------------------------------------------------------------


class SearchKnowledgeInput(StrictModel):
    query: str = Field(min_length=1, max_length=1000)
    entity_types: list[EntityType] | None = None
    limit: int = Field(default=10, ge=1, le=50)

    @field_validator("entity_types")
    @classmethod
    def _validate_unique_entity_types(
        cls, v: list[EntityType] | None
    ) -> list[EntityType] | None:
        if v is not None:
            _check_unique(list(v), "entity_types")
        return v


class GetEntityInput(StrictModel):
    entity_id: StableId


class GetEvidenceInput(StrictModel):
    evidence_ids: list[StableId] = Field(min_length=1, max_length=20)

    @field_validator("evidence_ids")
    @classmethod
    def _validate_unique_evidence_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "evidence_ids")


class CompareEntitiesInput(StrictModel):
    entity_ids: list[StableId] = Field(min_length=2, max_length=8)
    dimensions: list[AttributeKey] = Field(min_length=1, max_length=20)

    @field_validator("entity_ids")
    @classmethod
    def _validate_unique_entity_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "entity_ids")

    @field_validator("dimensions")
    @classmethod
    def _validate_unique_dimensions(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "dimensions")


class RecommendationHardConstraint(StrictModel):
    attribute_key: AttributeKey
    operator: Literal["eq", "ne", "gt", "gte", "lt", "lte", "in", "contains"]
    value: int | float | bool | str | list[int | float | bool | str]
    unit: str | None = None


class RecommendationSoftPreference(StrictModel):
    attribute_key: AttributeKey
    direction: Literal["minimize", "maximize"]
    importance: int | None = Field(default=None, ge=1, le=5)
    unit: str | None = None


class RecommendEntitiesInput(StrictModel):
    query: str = Field(min_length=1, max_length=5000)
    target_entity_type: EntityType = "product"
    hard_constraints: list[RecommendationHardConstraint] = Field(
        default_factory=list, max_length=20
    )
    soft_preferences: list[RecommendationSoftPreference] = Field(
        default_factory=list, max_length=20
    )
    ask_if_underspecified: bool = True
    candidate_limit: int = Field(default=10, ge=1, le=50)
    session_id: str | None = Field(default=None, min_length=1, max_length=128)


# ---------------------------------------------------------------------------
# Tool Result Data Models (contracts/tools/*.result.schema.json)
# ---------------------------------------------------------------------------


class SearchKnowledgeItem(StrictModel):
    entity_id: StableId
    entity_type: EntityType
    name: str = Field(min_length=1)
    aliases: list[Annotated[str, Field(min_length=1)]]
    category: str | None
    description: str | None
    matched_by: MatchedBy
    score: float | None = Field(default=None, ge=0)
    version: int = Field(ge=1)
    evidence_ids: list[StableId]

    @field_validator("aliases")
    @classmethod
    def _unique_aliases(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "aliases")

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "evidence_ids")


class SearchKnowledgeResultData(StrictModel):
    items: list[SearchKnowledgeItem]


class EntityAttributeItem(StrictModel):
    attribute_id: StableId
    entity_id: StableId
    key: AttributeKey
    display_name: str = Field(min_length=1)
    value: str | int | float | bool | dict[str, Any]
    normalized_value: int | float | str | None
    unit: str | None
    comparison_key: AttributeKey
    value_type: ValueType
    evidence_ids: list[StableId]
    notes: str | None

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "evidence_ids")

    @model_validator(mode="after")
    def _check_value_type_consistency(self) -> "EntityAttributeItem":
        vt = self.value_type
        val = self.value
        if vt == "boolean" and not isinstance(val, bool):
            raise ValueError("value_type='boolean' requires a boolean value")
        if vt == "number" and (isinstance(val, bool) or not isinstance(val, (int, float))):
            raise ValueError("value_type='number' requires a numeric value")
        if vt == "string" and not isinstance(val, str):
            raise ValueError("value_type='string' requires a string value")
        if vt == "object" and not isinstance(val, dict):
            raise ValueError("value_type='object' requires an object value")
        return self


class GetEntityResultData(StrictModel):
    entity_id: StableId
    entity_type: EntityType
    name: str = Field(min_length=1)
    normalized_name: str = Field(min_length=1)
    aliases: list[str]
    category: str | None
    description: str | None
    status: Literal["published"]
    version: int = Field(ge=1)
    attributes: list[EntityAttributeItem]

    @field_validator("aliases")
    @classmethod
    def _unique_aliases(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "aliases")


class SourceDetail(StrictModel):
    source_id: StableId
    title: str = Field(min_length=1)
    publisher: str | None
    url: str | None
    source_type: SourceType
    published_at: str | None
    accessed_at: str
    source_version: str | None

    @field_validator("published_at")
    @classmethod
    def _validate_published_at(cls, v: str | None) -> str | None:
        return _check_iso_datetime(v)

    @field_validator("accessed_at")
    @classmethod
    def _validate_accessed_at(cls, v: str) -> str:
        checked = _check_iso_datetime(v)
        assert checked is not None
        return checked


class EvidenceRecordItem(StrictModel):
    evidence_id: StableId
    source_id: StableId
    entity_id: StableId
    attribute_id: StableId | None
    locator: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    captured_at: str
    source_version: str | None
    source: SourceDetail

    @field_validator("captured_at")
    @classmethod
    def _validate_captured_at(cls, v: str) -> str:
        checked = _check_iso_datetime(v)
        assert checked is not None
        return checked


class GetEvidenceResultData(StrictModel):
    items: list[EvidenceRecordItem]


class ComparisonEntityRef(StrictModel):
    entity_id: StableId
    name: str = Field(min_length=1)


class ComparisonCell(StrictModel):
    entity_id: StableId
    value: str | int | float | bool | dict[str, Any] | None
    display_value: str
    status: CellStatus
    evidence_ids: list[StableId]

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "evidence_ids")


class ComparisonRow(StrictModel):
    dimension: AttributeKey
    display_name: str = Field(min_length=1)
    unit: str | None
    values: list[ComparisonCell]


class CompareEntitiesResultData(StrictModel):
    entities: list[ComparisonEntityRef]
    rows: list[ComparisonRow]


class RecommendationNormalizedRequirements(StrictModel):
    goal: str
    hard_constraints: list[dict[str, Any]]
    soft_preferences: list[dict[str, Any]]
    unknowns: list[str]


class RecommendationInteraction(StrictModel):
    state: Literal["ready", "awaiting_clarification"]
    questions: list[dict[str, Any]]


class RecommendEntitiesResultData(StrictModel):
    status: Literal[
        "ranked",
        "needs_clarification",
        "no_match",
        "insufficient_data",
    ]
    target_entity_type: EntityType
    recommendation_task_id: StableId | None = None
    normalized_requirements: RecommendationNormalizedRequirements
    ranking_method: Literal["rule_based", "none"]
    candidate_count: int = Field(ge=0)
    candidates: list[dict[str, Any]]
    excluded_candidates: list[dict[str, Any]]
    missing_information: list[dict[str, Any]]
    interaction: RecommendationInteraction
    explanation: str
    evidence_ids: list[StableId]

    @field_validator("evidence_ids")
    @classmethod
    def _validate_unique_evidence_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "evidence_ids")


TOOL_INPUT_MODELS: dict[str, type[BaseModel]] = {
    "search_knowledge": SearchKnowledgeInput,
    "get_entity": GetEntityInput,
    "get_evidence": GetEvidenceInput,
    "compare_entities": CompareEntitiesInput,
    "recommend_entities": RecommendEntitiesInput,
}

TOOL_RESULT_DATA_MODELS: dict[str, type[BaseModel]] = {
    "search_knowledge": SearchKnowledgeResultData,
    "get_entity": GetEntityResultData,
    "get_evidence": GetEvidenceResultData,
    "compare_entities": CompareEntitiesResultData,
    "recommend_entities": RecommendEntitiesResultData,
}


# ---------------------------------------------------------------------------
# Unified ToolResult (contracts/tool-result.schema.json)
# ---------------------------------------------------------------------------


class ToolResult(StrictModel):
    ok: bool
    tool_name: ToolName
    data: dict[str, Any] | list[Any] | None
    evidence_ids: list[StableId] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: ErrorDetail | None = None

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "evidence_ids")

    @field_validator("missing_fields")
    @classmethod
    def _unique_missing_fields(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "missing_fields")

    @model_validator(mode="after")
    def _validate_envelope_rules(self) -> "ToolResult":
        if self.ok:
            if self.error is not None:
                raise ValueError("ToolResult with ok=True must have error=None")
            data_model = TOOL_RESULT_DATA_MODELS[self.tool_name]
            validated = data_model.model_validate(self.data)
            self.data = validated.model_dump(mode="json")
        else:
            if self.data is not None:
                raise ValueError("ToolResult with ok=False must have data=None")
            if self.error is None:
                raise ValueError("ToolResult with ok=False must include non-null error")
        return self


# ---------------------------------------------------------------------------
# Agent Response Models (contracts/agent-response.schema.json)
# ---------------------------------------------------------------------------


class PlanStep(StrictModel):
    step_id: StableId
    description: str = Field(min_length=1)
    status: PlanStatus


class ExecutionStep(StrictModel):
    step_id: StableId
    tool_name: ToolName
    status: StepStatus
    input_summary: str
    output_summary: str
    evidence_ids: list[StableId] = Field(default_factory=list)
    error: ErrorDetail | None = None

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "evidence_ids")


class ReportSection(StrictModel):
    title: str = Field(min_length=1)
    content: str
    citation_ids: list[StableId] = Field(default_factory=list)

    @field_validator("citation_ids")
    @classmethod
    def _unique_citation_ids(cls, v: list[str]) -> list[str]:
        return _check_unique(v, "citation_ids")


class ComparisonColumn(StrictModel):
    entity_id: StableId
    name: str = Field(min_length=1)


class ComparisonTable(StrictModel):
    columns: list[ComparisonColumn] = Field(default_factory=list)
    rows: list[ComparisonRow] = Field(default_factory=list)


class CitationItem(StrictModel):
    evidence_id: StableId
    source_id: StableId
    source_title: str = Field(min_length=1)
    url: str | None
    locator: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    source_version: str | None
    captured_at: str

    @field_validator("captured_at")
    @classmethod
    def _validate_captured_at(cls, v: str) -> str:
        checked = _check_iso_datetime(v)
        assert checked is not None
        return checked


class MissingInfoItem(StrictModel):
    entity_id: StableId | None
    field: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class AgentResponse(StrictModel):
    task_id: StableId
    status: AgentStatus
    query: str = Field(min_length=1)
    summary: str
    plan: list[PlanStep] = Field(default_factory=list)
    steps: list[ExecutionStep] = Field(default_factory=list)
    sections: list[ReportSection] = Field(default_factory=list)
    comparison: ComparisonTable = Field(default_factory=ComparisonTable)
    citations: list[CitationItem] = Field(default_factory=list)
    missing_information: list[MissingInfoItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: ErrorDetail | None = None
    result_ref: StableId | None = None
    interaction: dict[str, Any] | None = None
    recommendation: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _validate_response_invariants(self) -> "AgentResponse":
        if self.status == "failed" and self.error is None:
            raise ValueError("AgentResponse with status='failed' must provide error")
        if self.status in ("completed", "partial") and self.error is not None:
            raise ValueError(
                f"AgentResponse with status='{self.status}' must have error=None"
            )

        citation_ids = [c.evidence_id for c in self.citations]
        citation_set = set(citation_ids)
        if len(citation_ids) != len(citation_set):
            raise ValueError("AgentResponse.citations must not contain duplicate evidence_id")

        for section in self.sections:
            for eid in section.citation_ids:
                if eid not in citation_set:
                    raise ValueError(
                        f"Section '{section.title}' references unknown citation_id '{eid}'"
                    )

        column_ids = {c.entity_id for c in self.comparison.columns}
        for row in self.comparison.rows:
            for cell in row.values:
                if cell.entity_id not in column_ids:
                    raise ValueError(
                        f"Comparison row '{row.dimension}' references entity '{cell.entity_id}' not in columns"
                    )
                for eid in cell.evidence_ids:
                    if eid not in citation_set:
                        raise ValueError(
                            f"Comparison cell '{row.dimension}/{cell.entity_id}' references unknown evidence_id '{eid}'"
                        )
        return self
