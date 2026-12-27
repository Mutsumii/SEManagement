"""TASK-018 R1/R2 unit tests: unified ActionBoundary & upgraded industry/perf Skill cards."""
from __future__ import annotations

import sys
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.agent.action_boundary import ActionBoundary
from app.agent.executor import ExecutionState
from app.agent.registry import build_default_registry
from app.services.research_methods import ResearchMethodLibrary


def test_action_boundary_blocks_consecutive_protocol_errors_and_tracks_budget() -> None:
    registry = build_default_registry(use_mock=True, max_calls=2)
    boundary = ActionBoundary(max_tool_calls=2)
    state = ExecutionState()

    # 1st malformed action -> rejected, correction allowed, not dispatched
    v1 = boundary.evaluate_decision(
        {"action": "get_entity", "entity_id": "product-demo-a"},
        scoped_registry=registry,
        available_internal_actions=[{"action": "read_method"}],
        state=state,
        method_candidates=[{"id": "reuse", "kind": "method", "description": "d", "version": "1"}],
    )
    assert v1.accepted is False
    assert v1.stop_loop is False
    assert state.protocol_errors == 1
    assert registry.call_count == 0

    # 2nd consecutive malformed action -> stops loop cleanly
    v2 = boundary.evaluate_decision(
        {"action": "read_method", "id": "reuse", "extra": "bad"},
        scoped_registry=registry,
        available_internal_actions=[{"action": "read_method"}],
        state=state,
        method_candidates=[{"id": "reuse", "kind": "method", "description": "d", "version": "1"}],
    )
    assert v2.accepted is False
    assert v2.stop_loop is True
    assert state.protocol_stopped is True
    assert any(e["stage"] == "rejected" for e in state.method_events)

    # Budget exhaustion check works uniformly
    assert boundary.check_budget_exhausted(scoped_registry=registry, state=state, context_label="工具") is False
    registry.consume_internal_call("internal:read_method", {"id": "reuse"}, ok=True)
    registry.consume_internal_call("internal:read_method", {"id": "tail"}, ok=True)
    assert boundary.check_budget_exhausted(scoped_registry=registry, state=state, context_label="方法与工具") is True
    assert state.budget_exhausted is True


def test_upgraded_v3_industry_and_performance_method_cards_integrity() -> None:
    lib = ResearchMethodLibrary()
    for mid, required_phrase in (
        ("market", "证伪条件"),
        ("reuse", "内存带宽/解码受限"),
        ("tail", "主导瓶颈"),
        ("deployment", "每千次合格请求成本"),
    ):
        card = lib.read(mid)
        assert card["version"] == "2026.12.27-3"
        assert required_phrase in card["text"]
