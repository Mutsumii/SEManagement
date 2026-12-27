"""TASK-012 goodput version, conflict and bound semantics."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_TESTS_ROOT = Path(__file__).resolve().parent
for _path in (_BACKEND_ROOT, _TESTS_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.services.calculation import CalculationError
from test_task010_integration import _binding, _engine


def _goodput_bindings(joint: int = 82, *, threshold_b: str = "b") -> dict:
    common = {
        "run_id": "run-task012",
        "population_id": "population-1",
        "window_id": "window-1",
        "success_definition": "all-thresholds",
        "dedup_rule": "request-id",
    }
    return {
        "a": _binding(
            "a", "success_count_a", "90",
            context={**common, "threshold_id": "a", "threshold_meaning": "A含义"},
        ),
        "b": _binding(
            "b", "success_count_b", "85",
            context={**common, "threshold_id": threshold_b, "threshold_meaning": "B含义"},
        ),
        "population": _binding(
            "population", "total_requests", "100", context=common
        ),
        "duration": _binding(
            "duration", "window_duration_seconds", "10", unit="s", context=common
        ),
        "joint": _binding(
            "joint", "joint_successes", str(joint),
            context={**common, "thresholds": "a,b"},
        ),
    }


def test_goodput_marginal_interval_joint_point_and_version_update() -> None:
    engine = _engine()
    bindings = _goodput_bindings(82)
    interval = engine.calculate(
        {
            "operation": "goodput_v1",
            "operands": {
                "a": "a",
                "b": "b",
                "population": "population",
                "duration_seconds": "duration",
            },
        },
        bindings,
    )
    assert interval["display_value"] == "7.5–8.5 request/s"
    assert interval["value"] is None

    combined = engine.calculate(
        {
            "operation": "goodput_v1",
            "operands": {
                "joint_successes": "joint",
                "a": "a",
                "b": "b",
                "population": "population",
                "duration_seconds": "duration",
            },
        },
        bindings,
    )
    assert combined["display_value"] == "8.2 request/s"
    assert combined["result_kind"] == "observed_joint_point_with_bounds"
    assert combined["marginal_range"]["display_value"] == "7.5–8.5 request/s"
    assert combined["marginal_range"]["thresholds"] == [
        {"threshold_id": "a", "meaning": "A含义"},
        {"threshold_id": "b", "meaning": "B含义"},
    ]
    assert any("不作为第二个主结论" in item for item in combined["limits"])

    updated = engine.calculate(
        {
            "operation": "goodput_v1",
            "operands": {
                "joint_successes": "joint",
                "a": "a",
                "b": "b",
                "population": "population",
                "duration_seconds": "duration",
            },
        },
        _goodput_bindings(80),
    )
    assert updated["display_value"] == "8 request/s"
    assert updated["exact_decimal"] == "8"


@pytest.mark.parametrize("joint", [86, 74])
def test_joint_count_outside_marginal_bounds_is_rejected(joint: int) -> None:
    with pytest.raises(CalculationError) as conflict:
        _engine().calculate(
            {
                "operation": "goodput_v1",
                "operands": {
                    "joint_successes": "joint",
                    "a": "a",
                    "b": "b",
                    "population": "population",
                    "duration_seconds": "duration",
                },
            },
            _goodput_bindings(joint),
        )
    assert conflict.value.code == "INPUT_CONFLICT"


def test_goodput_requires_same_threshold_window_and_dedup_context() -> None:
    engine = _engine()
    mismatched_threshold = _goodput_bindings(82, threshold_b="a")
    with pytest.raises(CalculationError) as threshold:
        engine.calculate(
            {
                "operation": "goodput_v1",
                "operands": {
                    "joint_successes": "joint",
                    "a": "a",
                    "b": "b",
                    "population": "population",
                    "duration_seconds": "duration",
                },
            },
            mismatched_threshold,
        )
    assert threshold.value.code == "CONDITION_MISMATCH"

    bindings = _goodput_bindings(82)
    bindings["b"] = _binding(
        "b",
        "success_count_b",
        "85",
        context={
            "run_id": "run-task012",
            "population_id": "population-1",
            "window_id": "different-window",
            "success_definition": "all-thresholds",
            "dedup_rule": "request-id",
            "threshold_id": "b",
        },
    )
    with pytest.raises(CalculationError) as window:
        engine.calculate(
            {
                "operation": "goodput_v1",
                "operands": {
                    "a": "a",
                    "b": "b",
                    "population": "population",
                    "duration_seconds": "duration",
                },
            },
            bindings,
        )
    assert window.value.code == "CONDITION_MISMATCH"

    missing_dedup = _goodput_bindings(82)
    missing_dedup["duration"].context.pop("dedup_rule")
    with pytest.raises(CalculationError) as unknown:
        engine.calculate(
            {
                "operation": "goodput_v1",
                "operands": {
                    "joint_successes": "joint",
                    "duration_seconds": "duration",
                },
            },
            missing_dedup,
        )
    assert unknown.value.code == "CONDITION_UNKNOWN"


def test_goodput_dependency_fallback_is_bound_to_independent_observations() -> None:
    engine = _engine()
    bindings = _goodput_bindings(82)
    interval = engine.calculate(
        {
            "operation": "goodput_v1",
            "operands": {
                "a": "a",
                "b": "b",
                "population": "population",
                "duration_seconds": "duration",
            },
        },
        bindings,
    )
    combined = engine.calculate(
        {
            "operation": "goodput_v1",
            "operands": {
                "joint_successes": "joint",
                "a": "a",
                "b": "b",
                "population": "population",
                "duration_seconds": "duration",
            },
        },
        bindings,
    )
    available_refs = set(bindings) - {"joint"}
    surviving = [
        item
        for item in (interval, combined)
        if all(
            operand["ref"] in available_refs
            for operand in item["operands"]
        )
    ]
    # This is engine dependency behavior, not a claim that public governance
    # currently supports field-level withdrawal.
    assert surviving == [interval]
    assert surviving[0]["display_value"] == "7.5–8.5 request/s"
    independently_available: set[str] = set()
    after_full_withdrawal = [
        item
        for item in (interval, combined)
        if all(
            operand["ref"] in independently_available
            for operand in item["operands"]
        )
    ]
    assert after_full_withdrawal == []
