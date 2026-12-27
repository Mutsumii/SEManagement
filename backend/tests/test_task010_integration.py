"""TASK-010 controlled domain calculations over verified observations."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.services.calculation import (
    CalculationEngine,
    CalculationError,
    ObservationBinding,
)
from app.services.ontology import get_ontology_registry


def _binding(
    ref: str,
    key: str,
    value: str,
    *,
    unit: str | None = None,
    entity_id: str = "device-1",
    version: int = 1,
    context: dict[str, str] | None = None,
) -> ObservationBinding:
    return ObservationBinding(
        ref=ref,
        entity_id=entity_id,
        entity_name=entity_id,
        attribute_id=f"attr-{ref}",
        attribute_key=key,
        metric_id=None,
        value=str(value),
        unit=unit,
        scope="single_device",
        definition=None,
        evidence_ids=(f"ev-{ref}",),
        version=version,
        context=dict(context or {}),
    )


def _engine() -> CalculationEngine:
    return CalculationEngine(get_ontology_registry())


def test_kv_payload_reference_and_missing_kv_heads():
    engine = _engine()
    layout = {
        "kv_layout": "standard_kv",
        "compressed": "false",
        "shared": "false",
        "sharded": "false",
    }
    bindings = {
        "layers": _binding("layers", "num_hidden_layers", "2", context=layout),
        "heads": _binding("heads", "num_key_value_heads", "4", context=layout),
        "dim": _binding("dim", "head_dimension", "8", context=layout),
        "bytes": _binding("bytes", "cache_element_bytes", "2", unit="byte", context=layout),
        "len1": _binding("len1", "sequence_length", "3", context=layout),
        "len2": _binding("len2", "sequence_length", "5", context=layout),
    }
    result = engine.calculate(
        {
            "operation": "kv_payload_v1",
            "operands": {
                "layers": "layers",
                "kv_heads": "heads",
                "head_dimension": "dim",
                "bytes_per_element": "bytes",
                "sequence_lengths": ["len1", "len2"],
            },
        },
        bindings,
    )
    assert result["exact_decimal"] == "2048"
    assert result["display_value"] == "2048 byte（2 KiB）"
    assert result["result_kind"] == "theoretical_estimate"
    assert any("不含权重" in item for item in result["limits"])
    assert result["dependencies"] == [
        "ev-layers",
        "ev-heads",
        "ev-dim",
        "ev-bytes",
        "ev-len1",
        "ev-len2",
    ]

    wrong_head = dict(bindings)
    wrong_head["heads"] = _binding(
        "heads", "num_attention_heads", "4", context=layout
    )
    with pytest.raises(CalculationError) as invalid:
        engine.calculate(
            {
                "operation": "kv_payload_v1",
                "operands": {
                    "layers": "layers",
                    "kv_heads": "heads",
                    "head_dimension": "dim",
                    "bytes_per_element": "bytes",
                    "sequence_lengths": ["len1"],
                },
            },
            wrong_head,
        )
    assert invalid.value.code == "INVALID_ROLE"

    no_layout = dict(bindings)
    no_layout["layers"] = _binding("layers", "num_hidden_layers", "2")
    with pytest.raises(CalculationError) as unknown:
        engine.calculate(
            {
                "operation": "kv_payload_v1",
                "operands": {
                    "layers": "layers",
                    "kv_heads": "heads",
                    "head_dimension": "dim",
                    "bytes_per_element": "bytes",
                    "sequence_lengths": ["len1"],
                },
            },
            no_layout,
        )
    assert unknown.value.code == "CONDITION_UNKNOWN"


def test_device_headroom_preserves_shortfall_and_rejects_duplicate_deduction():
    engine = _engine()
    base_context = {
        "measurement_time": "2026-12-27T00:00:00Z",
        "device_id": "device-1",
        "allocation_boundary": "device-exclusive",
    }
    def headroom_binding(ref: str, key: str, value: str, slot: str):
        return _binding(
            ref,
            key,
            value,
            unit="GiB",
            context={**base_context, "deduction_slot": slot},
        )
    role_bindings = [
        headroom_binding("cap", "budget_capacity", "20", "capacity"),
        headroom_binding("weights", "resident_weights", "12", "weights"),
        headroom_binding("runtime", "runtime_workspace", "3", "runtime"),
        headroom_binding("reserved", "reserved", "1", "reserved"),
        headroom_binding("cache", "cache_occupancy", "5", "cache"),
    ]
    roles = {item.ref: item for item in role_bindings}
    operands = {
        "budget_capacity": "cap",
        "resident_weights": "weights",
        "runtime_workspace": "runtime",
        "reserved": "reserved",
        "cache_occupancy": "cache",
    }
    result = engine.calculate(
        {"operation": "device_headroom_v1", "operands": operands},
        roles,
    )
    assert result["exact_decimal"] == "-1"
    assert result["display_value"] == "-1 GiB（超额 1 GiB）"
    assert result["shortfall"] == "1 GiB"

    duplicated = dict(operands)
    duplicated["reserved"] = "cap"
    with pytest.raises(CalculationError) as duplicate:
        engine.calculate(
            {"operation": "device_headroom_v1", "operands": duplicated},
            roles,
        )
    assert duplicate.value.code in {"DUPLICATE_INPUT", "INVALID_ROLE"}


def test_goodput_point_interval_zero_and_withdrawal_fallback():
    engine = _engine()
    common = {
        "run_id": "run-1",
        "population_id": "population-1",
        "window_id": "window-1",
        "success_definition": "all-thresholds",
        "dedup_rule": "request-id",
    }
    bindings = {
        "a": _binding("a", "success_count_a", "90", context={**common, "threshold_id": "a"}),
        "b": _binding("b", "success_count_b", "85", context={**common, "threshold_id": "b"}),
        "population": _binding("population", "total_requests", "100", context=common),
        "duration": _binding("duration", "window_duration_seconds", "10", unit="s", context=common),
        "joint": _binding("joint", "joint_successes", "82", context={**common, "thresholds": "a,b"}),
        "zero_joint": _binding("zero_joint", "joint_successes", "0", context={**common, "thresholds": "a,b"}),
        "zero_duration": _binding(
            "zero_duration", "window_duration_seconds", "0", unit="s", context=common
        ),
    }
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
    assert interval["value"] is None
    assert interval["exact_range"] == ["7.5", "8.5"]
    assert interval["display_value"] == "7.5–8.5 request/s"
    assert interval["joint_count_range"] == [75, 85]

    point = engine.calculate(
        {
            "operation": "goodput_v1",
            "operands": {
                "joint_successes": "joint",
                "duration_seconds": "duration",
            },
        },
        bindings,
    )
    assert point["value"] == 8.2
    assert point["display_value"] == "8.2 request/s"
    assert point["result_kind"] == "observed_rate"

    zero = engine.calculate(
        {
            "operation": "goodput_v1",
            "operands": {
                "joint_successes": "zero_joint",
                "duration_seconds": "duration",
            },
        },
        bindings,
    )
    assert zero["value"] == 0.0
    assert zero["display_value"] == "0 request/s"
    with pytest.raises(CalculationError) as undefined:
        engine.calculate(
            {
                "operation": "goodput_v1",
                "operands": {
                    "joint_successes": "joint",
                    "duration_seconds": "zero_duration",
                },
            },
            bindings,
        )
    assert undefined.value.code == "UNDEFINED"

    without_joint = {key: value for key, value in bindings.items() if key != "joint"}
    available_refs = set(without_joint)
    surviving = [
        result
        for result in (interval, point)
        if all(
            operand["ref"] in available_refs
            for operand in result["operands"]
        )
    ]
    assert surviving == [interval]

    rounded = dict(bindings)
    rounded["a"] = _binding(
        "a", "rounded_percentage", "90", context={**common, "threshold_id": "a"}
    )
    with pytest.raises(CalculationError) as incomplete:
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
            rounded,
        )
    assert incomplete.value.code == "INVALID_ROLE"

    missing_window = dict(bindings)
    missing_window["duration"] = _binding(
        "duration", "window_duration_seconds", "10", unit="s"
    )
    with pytest.raises(CalculationError) as unknown_context:
        engine.calculate(
            {
                "operation": "goodput_v1",
                "operands": {
                    "joint_successes": "joint",
                    "duration_seconds": "duration",
                },
            },
            missing_window,
        )
    assert unknown_context.value.code == "CONDITION_UNKNOWN"
