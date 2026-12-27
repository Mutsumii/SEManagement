"""TASK-007/TASK-008 calculation, budget, collection and review isolation."""
from __future__ import annotations

import copy
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_TESTS_ROOT = Path(__file__).resolve().parent
for _path in (_BACKEND_ROOT, _TESTS_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from agent.conftest import ScriptedModelClient
from app.agent import AgentConfig, AgentService, build_default_registry
from app.agent.prompts import (
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)
from app.agent.schemas import CompareEntitiesInput
from app.db.database import connect, initialize
from app.db.repositories import knowledge as repo
from app.services import ingestion
from app.services.calculation import (
    CalculationEngine,
    CalculationError,
    ObservationBinding,
)
from app.services.maintenance import archive_entities
from app.services.material_collection import (
    COLLECTOR_SYSTEM_PROMPT,
    AuthorizedSource,
    CollectionError,
    CollectionScope,
    CollectionService,
    MaterialCollectorRuntime,
)
from app.services.ontology import get_ontology_registry
from app.services.skill_resources import (
    AcquisitionSkillLibrary,
    ResearchSkillLibrary,
    SkillResourceError,
)
from app.tools.compare_entities import compare_entities


TIMESTAMP = "2026-12-27T00:00:00Z"
A = "product-task007-a"
B = "product-task007-b"
ATTR_A = "attr-task007-a-memory"
ATTR_B = "attr-task007-b-memory"
EV_A = "ev-task007-a-memory"
EV_B = "ev-task007-b-memory"


def _dataset() -> dict:
    source = {
        "source_id": "source-task007",
        "title": "TASK-007 fixture",
        "publisher": "test",
        "url": "https://example.invalid/task007",
        "source_type": "other",
        "published_at": None,
        "accessed_at": TIMESTAMP,
        "source_version": "task007-v1",
        "notes": None,
    }
    entities = []
    evidence = []
    for suffix, entity_id, name, attribute_id, evidence_id, value in (
        ("a", A, "Task007 Device A", ATTR_A, EV_A, 80),
        ("b", B, "Task007 Device B", ATTR_B, EV_B, 96),
    ):
        entities.append(
            {
                "entity_id": entity_id,
                "entity_type": "product",
                "name": name,
                "normalized_name": name.casefold(),
                "aliases": [],
                "category": "GPU",
                "description": "GPU accelerator device",
                "attributes": [
                    {
                        "attribute_id": attribute_id,
                        "entity_id": entity_id,
                        "key": "memory_capacity_gb",
                        "display_name": "显存容量",
                        "value": value,
                        "normalized_value": value,
                        "unit": "GB",
                        "comparison_key": "memory_capacity_gb",
                        "value_type": "number",
                        "evidence_ids": [evidence_id],
                        "notes": (
                            "scope=single_device; definition=decimal"
                        ),
                    }
                ],
                "status": "pending_review",
                "version": 1,
                "created_at": TIMESTAMP,
                "updated_at": TIMESTAMP,
            }
        )
        evidence.append(
            {
                "evidence_id": evidence_id,
                "source_id": "source-task007",
                "entity_id": entity_id,
                "attribute_id": attribute_id,
                "locator": f"fixture#{suffix}/memory",
                "quote": f"memory_capacity_gb={value} GB",
                "captured_at": TIMESTAMP,
                "source_version": "task007-v1",
                "notes": None,
            }
        )
    return {
        "dataset_version": "1.0",
        "entities": entities,
        "sources": [source],
        "evidence": evidence,
    }


def _seed() -> None:
    preview = repo.preview(_dataset())
    assert preview["valid"], preview
    repo.commit_import(preview["preview_id"], "task007")
    repo.publish(A, "task007", "fixture")
    repo.publish(B, "task007", "fixture")


@pytest.fixture
def db(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "task007.db"))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    initialize()
    _seed()
    return tmp_path


def _binding(ref: str, value: int, unit: str = "GB") -> ObservationBinding:
    return ObservationBinding(
        ref=ref,
        entity_id=B if ref == "obs-b" else A,
        entity_name="B" if ref == "obs-b" else "A",
        attribute_id="attr-b" if ref == "obs-b" else "attr-a",
        attribute_key="memory_capacity_gb",
        metric_id="device_memory",
        value=str(value),
        unit=unit,
        scope="single_device",
        definition="decimal",
        evidence_ids=("ev-b",) if ref == "obs-b" else ("ev-a",),
        version=1,
    )


def test_calculation_engine_is_exact_bounded_and_dependency_aware(db: Path) -> None:
    engine = CalculationEngine(get_ontology_registry())
    bindings = {"obs-a": _binding("obs-a", 80), "obs-b": _binding("obs-b", 96)}
    difference = engine.calculate(
        {
            "operation": "difference",
            "operands": {"left": "obs-b", "right": "obs-a"},
        },
        bindings,
    )
    assert difference["exact_decimal"] == "16"
    assert difference["display_value"] == "16 GB"
    assert difference["dependencies"] == ["ev-b", "ev-a"]

    forward = engine.calculate(
        {
            "operation": "relative_change",
            "operands": {"before": "obs-a", "after": "obs-b"},
        },
        bindings,
    )
    reverse = engine.calculate(
        {
            "operation": "relative_change",
            "operands": {"before": "obs-b", "after": "obs-a"},
        },
        bindings,
    )
    assert forward["value"] == 0.2
    assert forward["display_value"] == "+20%"
    assert reverse["value"] < 0
    converted = engine.calculate(
        {
            "operation": "convert",
            "operands": {"value": "obs-a"},
            "target_unit": "GiB",
        },
        bindings,
    )
    assert converted["unit"] == "GiB"
    assert converted["exact_decimal"].startswith("74.5058")
    with pytest.raises(CalculationError) as zero:
        engine.calculate(
            {
                "operation": "relative_change",
                "operands": {"before": "zero", "after": "obs-a"},
            },
            {"zero": _binding("zero", 0), "obs-a": bindings["obs-a"]},
        )
    assert zero.value.code == "ZERO_BASELINE"

    exact_bindings = {
        "obs-a": ObservationBinding(
            **{
                **_binding("obs-a", 80).__dict__,
                "ref": "obs-a",
                "entity_id": A,
                "attribute_id": ATTR_A,
                "evidence_ids": (EV_A,),
            }
        ),
        "obs-b": ObservationBinding(
            **{
                **_binding("obs-b", 96).__dict__,
                "ref": "obs-b",
                "entity_id": B,
                "attribute_id": ATTR_B,
                "evidence_ids": (EV_B,),
            }
        ),
    }
    calculated = engine.calculate(
        {
            "operation": "difference",
            "operands": {"left": "obs-b", "right": "obs-a"},
        },
        exact_bindings,
    )
    assert len(engine.refresh_results([calculated], exact_bindings)) == 1
    archive_entities([B], actor="task007", note="retract B")
    assert engine.refresh_results([calculated], exact_bindings) == []


def test_agent_calculate_uses_request_refs_and_shared_budget(db: Path) -> None:
    model = ScriptedModelClient(
        [
            {
                "task_type": "general_research",
                "target_queries": ["Device A", "Device B"],
                "target_entity_types": ["product"],
                "dimensions": ["memory_capacity_gb"],
                "plan": [{"step_id": "plan-1", "description": "核实原值并计算差值"}],
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": B},
                "input_summary": "读取乙",
            },
            {
                "action": "call_tool",
                "tool_name": "get_entity",
                "arguments": {"entity_id": A},
                "input_summary": "读取甲",
            },
            {
                "action": "call_tool",
                "tool_name": "get_evidence",
                "arguments": {"evidence_ids": [EV_A, EV_B]},
                "input_summary": "核实两条依据",
            },
            {
                "action": "calculate",
                "operation": "difference",
                "operands": {
                    "left": f"obs:{B}:{ATTR_B}",
                    "right": f"obs:{A}:{ATTR_A}",
                },
            },
            {"action": "finish", "reason": "计算完成"},
            {
                "summary": "乙比甲多 16 GB。",
                "sections": [
                    {
                        "title": "计算结果",
                        "content": "乙 96 GB，甲 80 GB，差值为 16 GB。",
                        "citation_ids": [EV_A, EV_B],
                    }
                ],
            },
        ]
    )
    service = AgentService(
        registry=build_default_registry(use_mock=False),
        model_client=model,
        config=AgentConfig(),
    )
    response = service.run(
        {"query": "计算 Task007 Device B 比 Device A 多多少显存。"}
    )
    assert response.status == "completed"
    assert {item.evidence_id for item in response.citations} == {EV_A, EV_B}
    step_names = [step.tool_name for step in response.steps]
    assert step_names[:2] == ["get_entity", "get_entity"]
    assert "get_evidence" in step_names
    assert all(name in {"get_entity", "get_evidence", "compare_entities"} for name in step_names)
    synthesis_prompt = json.loads(model.calls[-1]["user_prompt"])
    assert synthesis_prompt["verified_calculations"][0]["display_value"] == "16 GB"
    assert service.last_task_record is not None
    calls = service.last_task_record["tool_calls"]
    assert len(calls) <= 6
    calculation_calls = [
        call for call in calls if call["tool_name"] == "internal:calculate"
    ]
    assert len(calculation_calls) == 1
    assert calculation_calls[0]["ok"] is True


def _scope_with_single_source() -> tuple[CollectionScope, str]:
    html = (
        "<html><head><title>Device C specification</title></head><body>"
        "<h1>Device C specification</h1>"
        "<table><tr><th>Capacity GB (single device, decimal)</th></tr>"
        "<tr><td>64<sup>1</sup></td></tr></table>"
        "<p id='footnote-1'>[1] Evaluation engine: beta</p>"
        "</body></html>"
    ).encode("utf-8")
    source = AuthorizedSource(
        source_ref="offline-spec-c",
        title="Device C specification",
        version="offline-v1",
        raw_html=html,
        url="https://example.invalid/device-c",
        accessed_at=TIMESTAMP,
    )
    return CollectionScope(scope_id="task007-scope", sources=(source,)), source.source_ref


def _snapshot_and_claim(service: CollectionService):
    captured = service.capture_material("offline-spec-c")
    inspected = service.inspect_material(captured["snapshot_ref"])
    cell = next(item for item in inspected["items"] if item["kind"] == "cell")
    claim = {
        "entity_name": "Device C",
        "entity_type": "product",
        "category": "GPU",
        "metric_id": "device_memory",
        "attribute_key": "memory_capacity_gb",
        "value": 64,
        "unit": "GB",
        "scope": "single_device",
        "primary_locator": cell["locator"],
        "context_locators": cell["footnote_locators"],
    }
    submitted = service.submit_candidate(
        captured["snapshot_ref"],
        [claim],
    )
    return captured, inspected, claim, submitted


def test_offline_collection_partial_approval_and_publish_gate(db: Path) -> None:
    scope, _ = _scope_with_single_source()
    service = CollectionService(scope, task_id="task-007-review")
    captured, inspected, _, submitted = _snapshot_and_claim(service)
    assert captured["reused"] is False
    cell = next(item for item in inspected["items"] if item["kind"] == "cell")
    assert cell["footnote_locators"] == ["footnote:1"]
    assert submitted["staged_count"] == 1
    result = submitted["results"][0]
    assert result["structured"] is True
    context_ids = result["context_candidate_ids"]
    assert len(context_ids) == 2
    candidates = {item["candidate_id"]: item for item in ingestion.list_candidates()}
    header_id = next(
        cid
        for cid in context_ids
        if ".header:" in candidates[cid]["payload"]["locator"]
    )
    footnote_id = next(
        cid
        for cid in context_ids
        if candidates[cid]["payload"]["locator"].startswith("footnote:")
    )

    # Captured/pending content remains outside published retrieval.
    with connect() as conn:
        assert repo.search(conn, "Device C") == []
    accepted = ingestion.accept_candidate(result["candidate_id"], "reviewer")
    assert accepted["status"] == "pending_review"
    with pytest.raises(repo.KnowledgeError) as pending:
        repo.publish(result["entity_id"], "reviewer", "context incomplete")
    assert pending.value.code == "CONTEXT_REQUIREMENT_PENDING"
    ingestion.accept_candidate(header_id, "reviewer")
    with pytest.raises(repo.KnowledgeError) as footnote_pending:
        repo.publish(result["entity_id"], "reviewer", "footnote pending")
    assert footnote_pending.value.code == "CONTEXT_REQUIREMENT_PENDING"
    ingestion.accept_candidate(footnote_id, "reviewer")
    published = repo.publish(result["entity_id"], "reviewer", "complete context")
    assert published["status"] == "published"
    with connect() as conn:
        evidence = repo.evidence(
            conn,
            next(
                attr["evidence_ids"][0]
                for attr in published["attributes"]
                if attr["key"] == "memory_capacity_gb"
            ),
        )
    assert evidence is not None
    assert "Evaluation engine" in evidence["quote"]


def test_collection_retry_deduplication_and_operation_conflict(db: Path) -> None:
    scope, _ = _scope_with_single_source()
    service = CollectionService(scope, task_id="task-007-idempotent")
    captured = service.capture_material("offline-spec-c")
    inspected = service.inspect_material(captured["snapshot_ref"])
    cell = next(item for item in inspected["items"] if item["kind"] == "cell")
    claim = {
        "entity_name": "Device C",
        "entity_type": "product",
        "metric_id": "device_memory",
        "attribute_key": "memory_capacity_gb",
        "value": 64,
        "unit": "GB",
        "scope": "single_device",
        "primary_locator": cell["locator"],
        "context_locators": cell["footnote_locators"],
    }
    first = service.submit_candidate(
        captured["snapshot_ref"], [claim], operation_id="operation-1"
    )
    second = service.submit_candidate(
        captured["snapshot_ref"], [claim], operation_id="operation-1"
    )
    assert first["staged_count"] == 1
    assert second["duplicate"] is True
    changed = copy.deepcopy(claim)
    changed["entity_name"] = "Different Payload"
    with pytest.raises(CollectionError) as conflict:
        service.submit_candidate(
            captured["snapshot_ref"], [changed], operation_id="operation-1"
        )
    assert conflict.value.code == "OPERATION_CONFLICT"

    concurrent_claim = copy.deepcopy(claim)
    concurrent_claim["entity_name"] = "Concurrent Device"

    def submit():
        return CollectionService(scope, task_id="task-007-concurrent").submit_candidate(
            captured["snapshot_ref"],
            [concurrent_claim],
            operation_id="operation-concurrent",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))
    # A duplicate returns the original receipt; the write itself occurs once.
    assert [int(item["staged_count"]) for item in results] == [1, 1]
    assert sum(1 for item in results if item.get("duplicate")) == 1
    with connect() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM knowledge_candidates "
            "WHERE candidate_type='entity' AND target_entity_id='product-concurrent-device'"
        ).fetchone()[0]
    assert count == 1


class _ResearchAndCollectorModel:
    def __init__(self) -> None:
        self.tool_calls = 0
        self.synthesis_prompts: list[str] = []
        self.collector_prompts: list[str] = []

    @staticmethod
    def is_configured() -> bool:
        return True

    def complete_json(self, *, system_prompt: str, user_prompt: str, **_kwargs):
        payload = json.loads(user_prompt)
        if system_prompt == PLANNER_SYSTEM_PROMPT:
            return {
                "task_type": "general_research",
                "target_queries": ["existing knowledge"],
                "target_entity_types": ["product"],
                "dimensions": [],
                "plan": [{"step_id": "plan-1", "description": "核实缺口并交付"}],
            }
        if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
            self.tool_calls += 1
            if self.tool_calls == 1:
                return {
                    "action": "call_tool",
                    "tool_name": "get_entity",
                    "arguments": {"entity_id": "product-demo-a"},
                    "input_summary": "核实已有资料",
                }
            if self.tool_calls == 2:
                return {
                    "action": "request_material",
                    "need": "缺少公开的单设备容量规范，决定能否比较",
                }
            return {"action": "finish", "reason": "补证需求已交宿主"}
        if system_prompt == COLLECTOR_SYSTEM_PROMPT:
            self.collector_prompts.append(user_prompt)
            observations = payload["observations"]
            if not observations:
                return {"action": "find_material", "query": "capacity"}
            if len(observations) == 1:
                return {
                    "action": "capture_material",
                    "source_ref": payload["authorized_sources"][0]["source_ref"],
                }
            if len(observations) == 2:
                return {
                    "action": "inspect_material",
                    "snapshot_ref": observations[-1]["result"]["snapshot_ref"],
                }
            if len(observations) == 3:
                blocks = observations[-1]["result"]["items"]
                cell = next(item for item in blocks if item["kind"] == "cell")
                return {
                    "action": "submit_candidate",
                    "snapshot_ref": observations[-1]["result"]["snapshot_ref"],
                    "claims": [
                        {
                            "entity_name": "Collected Device C",
                            "entity_type": "product",
                            "metric_id": "device_memory",
                            "attribute_key": "memory_capacity_gb",
                            "value": 64,
                            "unit": "GB",
                            "scope": "single_device",
                            "primary_locator": cell["locator"],
                            "context_locators": cell["footnote_locators"],
                        }
                    ],
                }
            return {"action": "finish", "reason": "已形成待审候选"}
        if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
            self.synthesis_prompts.append(user_prompt)
            return {
                "summary": "当前已发布资料已核实；公开补证仅形成待审办理状态。",
                "sections": [],
                "additional_missing_information": [],
                "additional_warnings": [],
            }
        raise AssertionError("Unexpected role")


def test_agent_and_collector_share_budget_but_isolate_content(db: Path) -> None:
    scope, _ = _scope_with_single_source()
    model = _ResearchAndCollectorModel()
    service = AgentService(
        registry=build_default_registry(use_mock=True),
        model_client=model,
        config=AgentConfig(),
        collector_factory=lambda **kwargs: MaterialCollectorRuntime(
            scope=scope,
            model_client=kwargs["model_client"],
            task_id=kwargs["task_id"],
            deadline_monotonic=kwargs["deadline_monotonic"],
            registry=kwargs["registry"],
        ),
    )
    response = service.run({"query": "还缺什么材料才能作出判断？"})
    assert response.status == "completed"
    assert any("待审候选" in warning for warning in response.warnings)
    assert model.collector_prompts
    assert all("collector_reference_excerpts" in prompt for prompt in model.collector_prompts)
    assert model.synthesis_prompts
    synthesis_prompt = json.loads(model.synthesis_prompts[0])
    assert synthesis_prompt["material_collection_status"]["state"] == "candidate_pending_review"
    assert "Collected Device C" not in model.synthesis_prompts[0]
    assert "64" not in model.synthesis_prompts[0]
    assert service.last_task_record is not None
    logs = service.last_task_record["tool_calls"]
    assert len(logs) <= 8
    names = [item["tool_name"] for item in logs]
    assert "internal:request_material" in names
    assert "internal:collector:find_material" in names
    assert "internal:collector:submit_candidate" in names
    with connect() as conn:
        pending = conn.execute(
            "SELECT COUNT(*) FROM knowledge_candidates WHERE review_status='pending'"
        ).fetchone()[0]
        published = conn.execute(
            "SELECT COUNT(*) FROM entities WHERE entity_id='product-collected-device-c' "
            "AND status='published'"
        ).fetchone()[0]
    assert pending >= 1
    assert published == 0


def test_v33_catalog_and_v32_acquisition_resources_are_verified() -> None:
    from app.services.research_methods import ResearchMethodLibrary
    from app.services.skill_resources import (
        get_acquisition_skill_library,
        get_research_skill_library,
    )

    methods = ResearchMethodLibrary()
    assert len(methods._rows) == 32
    assert sum(1 for row in methods._rows.values() if row["kind"] == "example") == 4
    assert methods.shortlist("如何识别混合诉求与归因混杂", limit=3)
    for method_id in ("scope", "pivot", "causality", "answer"):
        record = methods.read(method_id)
        assert record["kind"] == "method"
        assert record["text"].startswith("#")

    research_core = get_research_skill_library().core_prompt()
    acquisition_core = get_acquisition_skill_library().core_prompt()
    assert "尊重原话里的否定、范围、最新修正" in research_core
    assert "优先选择离该观察最近的原始记录" in acquisition_core
    excerpts = get_acquisition_skill_library().relevant_excerpts(
        "只找到转载，寻找原始来源并核对独立性"
    )
    assert 0 <= len(excerpts) <= 2
    assert all("text" in item and "file" not in item for item in excerpts)


def test_skill_manifests_reject_changed_core_files(tmp_path: Path) -> None:
    from app.services.skill_resources import (
        get_acquisition_skill_library,
        get_research_skill_library,
    )

    research = tmp_path / "research"
    shutil.copytree(get_research_skill_library().root, research)
    (research / "SKILL.md").write_text(
        (research / "SKILL.md").read_text(encoding="utf-8") + "\nchanged",
        encoding="utf-8",
    )
    with pytest.raises(SkillResourceError) as changed_research:
        ResearchSkillLibrary(research)
    assert changed_research.value.code == "SKILL_INTEGRITY_ERROR"

    acquisition = tmp_path / "acquisition"
    shutil.copytree(get_acquisition_skill_library().root, acquisition)
    seek = acquisition / "references" / "seek.md"
    seek.write_text(
        seek.read_text(encoding="utf-8") + "\nchanged",
        encoding="utf-8",
    )
    with pytest.raises(SkillResourceError) as changed_acquisition:
        AcquisitionSkillLibrary(acquisition)
    assert changed_acquisition.value.code == "SKILL_INTEGRITY_ERROR"


def test_source_revision_rejection_and_unavailable_capture_stay_isolated(
    db: Path,
) -> None:
    scope, _ = _scope_with_single_source()
    service = CollectionService(scope, task_id="task-008-revision")
    captured, _, claim, submitted = _snapshot_and_claim(service)
    candidate_id = submitted["results"][0]["candidate_id"]
    ingestion.reject_candidate(candidate_id, "reviewer", "insufficient context")
    retried = service.submit_candidate(
        captured["snapshot_ref"],
        [claim],
        operation_id=f"retry-after-reject-{captured['snapshot_ref']}",
    )
    assert retried["results"][0]["status"] == "duplicate"
    assert ingestion.get_candidate(candidate_id)["review_status"] == "rejected"

    revised_html = _scope_with_single_source()[0].sources[0].raw_html + (
        b"<p>Revision adds a note; the value is unchanged.</p>"
    )
    revised_source = AuthorizedSource(
        source_ref="offline-spec-c",
        title="Device C specification",
        version="offline-v2",
        raw_html=revised_html,
        url="https://example.invalid/device-c",
        accessed_at="2026-12-27T01:00:00Z",
    )
    revised_scope = CollectionScope(
        scope_id="task007-scope",
        sources=(revised_source,),
    )
    revised = CollectionService(revised_scope, task_id="task-008-revision").capture_material(
        "offline-spec-c"
    )
    assert revised["changed"] is True
    assert revised["snapshot_ref"] != captured["snapshot_ref"]

    unavailable = CollectionScope(
        scope_id="unavailable-scope",
        sources=(
            AuthorizedSource(
                source_ref="missing-source",
                title="Unavailable source",
                version="v1",
                raw_html=None,
            ),
        ),
    )
    with pytest.raises(CollectionError) as error:
        CollectionService(unavailable, task_id="task-008").capture_material(
            "missing-source"
        )
    assert error.value.code == "MATERIAL_UNAVAILABLE"
