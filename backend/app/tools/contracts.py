"""Runtime contracts: Pydantic input models plus exact frozen JSON Schema checks."""
from pathlib import Path
from typing import Literal
import json
from pydantic import BaseModel, ConfigDict, Field, model_validator
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[3] / "contracts"
SCHEMAS = {p.stem:json.loads(p.read_text(encoding="utf-8")) for p in (ROOT/"tools").glob("*.json")}
RESULT = json.loads((ROOT/"tool-result.schema.json").read_text(encoding="utf-8"))
REGISTRY = Registry().with_resources((s["$id"],Resource.from_contents(s)) for s in SCHEMAS.values())

class Input(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    @model_validator(mode="after")
    def contract(self):
        name = type(self).__name__
        key = {
            "SearchKnowledgeInput":"search-knowledge",
            "GetEntityInput":"get-entity",
            "GetEvidenceInput":"get-evidence",
            "CompareEntitiesInput":"compare-entities",
            "RecommendEntitiesInput":"recommend-entities",
        }[name]
        data=self.model_dump(exclude_none=True)
        errors=list(Draft202012Validator(SCHEMAS[key+".schema"]).iter_errors(data))
        if errors:
            raise ValueError(errors[0].message)
        return self

class SearchKnowledgeInput(Input):
    query:str
    entity_types:list[Literal["industry","product","technology"]]=Field(default_factory=list)
    limit:int=10
    @model_validator(mode="after")
    def nonblank(self):
        if not self.query.strip():
            raise ValueError("query must not be blank")
        return self

class GetEntityInput(Input):
    entity_id:str
class GetEvidenceInput(Input):
    evidence_ids:list[str]
class CompareEntitiesInput(Input):
    entity_ids:list[str]
    dimensions:list[str]

class RecommendHardConstraint(BaseModel):
    model_config=ConfigDict(extra="forbid")
    attribute_key:str
    operator:Literal["eq","ne","gt","gte","lt","lte","in","contains"]
    value:int|float|bool|str|list[int|float|bool|str]
    unit:str|None=None

class RecommendSoftPreference(BaseModel):
    model_config=ConfigDict(extra="forbid")
    attribute_key:str
    direction:Literal["minimize","maximize"]
    importance:int|None=None
    unit:str|None=None

class RecommendEntitiesInput(Input):
    query:str
    target_entity_type:Literal["industry","product","technology"]="product"
    hard_constraints:list[RecommendHardConstraint]=Field(default_factory=list)
    soft_preferences:list[RecommendSoftPreference]=Field(default_factory=list)
    ask_if_underspecified:bool=True
    candidate_limit:int=10
    session_id:str|None=None
    @model_validator(mode="after")
    def nonblank(self):
        if not self.query.strip():
            raise ValueError("query must not be blank")
        return self

ToolName=Literal["search_knowledge","get_entity","get_evidence","compare_entities","recommend_entities"]

class ToolError(BaseModel):
    model_config=ConfigDict(extra="forbid")
    code:str
    message:str
    retryable:bool=False

class ToolResult(BaseModel):
    model_config=ConfigDict(extra="forbid")
    ok:bool
    tool_name:ToolName
    data:dict|list|None=None
    evidence_ids:list[str]=Field(default_factory=list)
    missing_fields:list[str]=Field(default_factory=list)
    warnings:list[str]=Field(default_factory=list)
    error:ToolError|None=None

    @model_validator(mode="after")
    def contract(self):
        errors=list(Draft202012Validator(RESULT,registry=REGISTRY,format_checker=FormatChecker()).iter_errors(self.model_dump(mode="json")))
        if errors:
            raise ValueError(errors[0].message)
        return self

def success(name,data,evidence=(),missing=(),warnings=()):
    return ToolResult(ok=True,tool_name=name,data=data,evidence_ids=list(dict.fromkeys(evidence)),missing_fields=list(dict.fromkeys(missing)),warnings=list(warnings))

def failure(name,code,message,retryable=False):
    return ToolResult(ok=False,tool_name=name,error=ToolError(code=code,message=message,retryable=retryable))
