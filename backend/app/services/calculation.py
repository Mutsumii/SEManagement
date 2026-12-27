"""Bounded, traceable calculations over request-local verified observations."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from ..db.database import connect
from ..db.repositories import knowledge as repo
from .ontology import OntologyRegistry, convert_unit, unit_family


FORMULA_VERSION = "g02-calc-v1"


class CalculationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ObservationBinding:
    ref: str
    entity_id: str
    entity_name: str
    attribute_id: str
    attribute_key: str
    metric_id: str | None
    value: str
    unit: str | None
    scope: str | None
    definition: str | None
    evidence_ids: tuple[str, ...]
    version: int | None
    context: dict[str, str] = field(default_factory=dict)

    def prompt_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "entity_id": self.entity_id,
            "entity_name": self.entity_name,
            "attribute_key": self.attribute_key,
            "metric_id": self.metric_id,
            "value": self.value,
            "unit": self.unit,
            "scope": self.scope,
            "definition": self.definition,
            "evidence_ids": list(self.evidence_ids),
            "version": self.version,
            "context": dict(self.context),
        }


def _decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise CalculationError("NOT_CALCULABLE", "Operand is not numeric.")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise CalculationError("NOT_CALCULABLE", "Operand is not numeric.") from exc
    if not result.is_finite():
        raise CalculationError("NOT_CALCULABLE", "Operand is not finite.")
    return result


def _formatted(number: Decimal) -> str:
    rendered = format(number.normalize(), "f")
    if rendered == "-0":
        return "0"
    return rendered


class CalculationEngine:
    def __init__(self, ontology: OntologyRegistry) -> None:
        self.ontology = ontology

    def calculate(
        self,
        action: dict[str, Any],
        bindings: dict[str, ObservationBinding],
    ) -> dict[str, Any]:
        operation = str(action.get("operation") or "").strip()
        operands = action.get("operands")
        if operation not in {
            "convert",
            "difference",
            "relative_change",
            "kv_payload_v1",
            "device_headroom_v1",
            "goodput_v1",
        }:
            raise CalculationError(
                "UNKNOWN_OPERATION", "Only registered calculation operations are allowed."
            )
        if not isinstance(operands, dict):
            raise CalculationError("VALIDATION_ERROR", "Calculation operands must be an object.")
        if operation == "convert":
            return self._convert(operands, bindings, action.get("target_unit"))
        if operation == "difference":
            return self._difference(operands, bindings)
        if operation == "relative_change":
            return self._relative_change(operands, bindings)
        if operation == "kv_payload_v1":
            return self._kv_payload(operands, bindings)
        if operation == "device_headroom_v1":
            return self._device_headroom(operands, bindings)
        return self._goodput(operands, bindings)

    @staticmethod
    def current_bindings(
        bindings: dict[str, ObservationBinding],
    ) -> dict[str, ObservationBinding]:
        """Return only bindings whose exact published fact and Evidence remain valid."""

        current: dict[str, ObservationBinding] = {}
        with connect() as conn:
            for ref, binding in bindings.items():
                entity = repo.entity(conn, binding.entity_id)
                if not entity:
                    continue
                if (
                    binding.version is not None
                    and entity.get("version") != binding.version
                ):
                    continue
                attribute = next(
                    (
                        item
                        for item in entity.get("attributes") or []
                        if item.get("attribute_id") == binding.attribute_id
                    ),
                    None,
                )
                if not attribute or attribute.get("unit") != binding.unit:
                    continue
                actual = attribute.get("normalized_value")
                if actual is None:
                    actual = attribute.get("value")
                try:
                    if Decimal(str(actual)) != Decimal(str(binding.value)):
                        continue
                except (InvalidOperation, ValueError):
                    continue
                if set(attribute.get("evidence_ids") or []) != set(binding.evidence_ids):
                    continue
                valid_evidence = True
                for evidence_id in binding.evidence_ids:
                    evidence = repo.evidence(conn, evidence_id)
                    if (
                        not evidence
                        or evidence.get("entity_id") != binding.entity_id
                        or evidence.get("attribute_id") != binding.attribute_id
                    ):
                        valid_evidence = False
                        break
                if valid_evidence:
                    current[ref] = binding
        return current

    @classmethod
    def refresh_results(
        cls,
        results: list[dict[str, Any]],
        bindings: dict[str, ObservationBinding],
    ) -> list[dict[str, Any]]:
        current = cls.current_bindings(bindings)
        refreshed: list[dict[str, Any]] = []
        for result in results:
            refs = [
                str((operand or {}).get("ref") or "")
                for operand in result.get("operands") or []
            ]
            if refs and all(ref in current for ref in refs):
                refreshed.append(result)
        return refreshed

    @staticmethod
    def _binding(
        operands: dict[str, Any],
        key: str,
        bindings: dict[str, ObservationBinding],
    ) -> ObservationBinding:
        ref = operands.get(key)
        if not isinstance(ref, str) or ref not in bindings:
            raise CalculationError(
                "UNKNOWN_REFERENCE",
                f"Operand '{key}' must reference a verified observation in this request.",
            )
        return bindings[ref]

    def _convert(
        self,
        operands: dict[str, Any],
        bindings: dict[str, ObservationBinding],
        target_unit: Any,
    ) -> dict[str, Any]:
        if set(operands) != {"value"}:
            raise CalculationError("VALIDATION_ERROR", "convert requires only operands.value.")
        if not isinstance(target_unit, str) or not target_unit.strip():
            raise CalculationError("VALIDATION_ERROR", "target_unit is required.")
        source = self._binding(operands, "value", bindings)
        target = target_unit.strip()
        source_unit = source.unit
        if (
            source_unit != target
            and source_unit in {"GB", "GiB"}
            and target in {"GB", "GiB"}
            and not source.definition
        ):
            raise CalculationError(
                "DEFINITION_REQUIRED",
                "GB/GiB conversion requires an approved decimal/binary definition.",
            )
        converted = convert_unit(source.value, source_unit, target)
        if converted is None:
            raise CalculationError(
                "UNIT_INCOMPATIBLE", "Units are not convertible under approved definitions."
            )
        number, unit = converted
        return self._result(
            operation="convert",
            formula="value * source_factor / target_factor",
            bindings=[source],
            exact_decimal=number,
            unit=unit,
            display_value=f"{_formatted(number)} {unit}",
            assumptions=False,
        )

    def _compatible_pair(
        self,
        left: ObservationBinding,
        right: ObservationBinding,
        *,
        target_unit: str | None,
    ) -> tuple[Decimal, Decimal, str | None]:
        if left.metric_id is None or left.metric_id != right.metric_id:
            raise CalculationError(
                "NOT_COMPARABLE", "Operands must measure the same registered metric."
            )
        if left.scope and right.scope and left.scope != right.scope:
            raise CalculationError(
                "NOT_COMPARABLE", "Operands use different measurement scopes."
            )
        left_value = _decimal(left.value)
        right_value = _decimal(right.value)
        if left.unit == right.unit:
            return left_value, right_value, target_unit or left.unit
        if (
            {left.unit, right.unit} <= {"GB", "GiB"}
            and left.definition
            and right.definition
            and target_unit in {"GB", "GiB"}
        ):
            left_converted = convert_unit(left_value, left.unit, target_unit)
            right_converted = convert_unit(right_value, right.unit, target_unit)
            if left_converted is not None and right_converted is not None:
                return left_converted[0], right_converted[0], target_unit
        raise CalculationError(
            "NOT_COMPARABLE", "Operands have incompatible units or definitions."
        )

    def _difference(
        self,
        operands: dict[str, Any],
        bindings: dict[str, ObservationBinding],
    ) -> dict[str, Any]:
        if set(operands) != {"left", "right"}:
            raise CalculationError(
                "VALIDATION_ERROR", "difference requires operands.left and operands.right."
            )
        left = self._binding(operands, "left", bindings)
        right = self._binding(operands, "right", bindings)
        left_value, right_value, unit = self._compatible_pair(
            left, right, target_unit=left.unit
        )
        result = left_value - right_value
        return self._result(
            operation="difference",
            formula="left - right",
            bindings=[left, right],
            exact_decimal=result,
            unit=unit,
            display_value=f"{_formatted(result)}{(' ' + unit) if unit else ''}",
            assumptions=False,
        )

    def _relative_change(
        self,
        operands: dict[str, Any],
        bindings: dict[str, ObservationBinding],
    ) -> dict[str, Any]:
        if set(operands) != {"before", "after"}:
            raise CalculationError(
                "VALIDATION_ERROR",
                "relative_change requires operands.before and operands.after.",
            )
        before = self._binding(operands, "before", bindings)
        after = self._binding(operands, "after", bindings)
        before_value, after_value, unit = self._compatible_pair(
            before, after, target_unit=before.unit
        )
        if before_value == 0:
            raise CalculationError(
                "ZERO_BASELINE",
                "relative_change cannot use a zero baseline.",
            )
        ratio = (after_value - before_value) / before_value
        percent = ratio * Decimal(100)
        sign = "+" if percent > 0 else ""
        return self._result(
            operation="relative_change",
            formula="(after - before) / before",
            bindings=[before, after],
            exact_decimal=ratio,
            unit="ratio",
            display_value=f"{sign}{_formatted(percent)}%",
            assumptions=False,
            extra={"baseline_unit": unit, "percent": _formatted(percent)},
        )

    @staticmethod
    def _role(
        operands: dict[str, Any],
        role: str,
        bindings: dict[str, ObservationBinding],
    ) -> ObservationBinding:
        return CalculationEngine._binding(operands, role, bindings)

    @staticmethod
    def _integer(binding: ObservationBinding, *, minimum: int = 0) -> int:
        value = _decimal(binding.value)
        if value != value.to_integral_value() or value < minimum:
            raise CalculationError(
                "NOT_CALCULABLE",
                f"Operand {binding.ref} must be an integer >= {minimum}.",
            )
        return int(value)

    @staticmethod
    def _key_matches(binding: ObservationBinding, roles: tuple[str, ...]) -> bool:
        key = binding.attribute_key.casefold()
        return any(
            re.search(rf"(^|[_-]){re.escape(role)}($|[_-])", key)
            for role in roles
        )

    def _kv_payload(
        self,
        operands: dict[str, Any],
        bindings: dict[str, ObservationBinding],
    ) -> dict[str, Any]:
        expected = {
            "layers",
            "kv_heads",
            "head_dimension",
            "bytes_per_element",
            "sequence_lengths",
        }
        if set(operands) != expected or not isinstance(
            operands.get("sequence_lengths"), list
        ):
            raise CalculationError(
                "MISSING_OPERAND",
                "kv_payload_v1 requires layers, kv_heads, head_dimension, "
                "bytes_per_element and sequence_lengths.",
            )
        layers = self._role(operands, "layers", bindings)
        heads = self._role(operands, "kv_heads", bindings)
        head_dimension = self._role(operands, "head_dimension", bindings)
        element_bytes = self._role(operands, "bytes_per_element", bindings)
        roles = (
            (layers, ("layers", "layer_count", "num_hidden_layers"), 1),
            (heads, ("kv_heads", "key_value_heads", "num_key_value_heads"), 1),
            (head_dimension, ("head_dimension", "head_dim", "kv_head_dim"), 1),
            (element_bytes, ("bytes_per_element", "cache_element_bytes", "element_bytes"), 1),
        )
        standard_layout = {
            "kv_layout": "standard_kv",
            "compressed": "false",
            "shared": "false",
            "sharded": "false",
        }
        for binding in (layers, heads, head_dimension, element_bytes):
            if any(binding.context.get(key) != value for key, value in standard_layout.items()):
                raise CalculationError(
                    "CONDITION_UNKNOWN",
                    f"Operand {binding.ref} lacks explicit standard-KV layout conditions.",
                )
        parsed: dict[str, int] = {}
        for binding, key_roles, minimum in roles:
            if not self._key_matches(binding, key_roles):
                raise CalculationError(
                    "INVALID_ROLE",
                    f"Operand {binding.ref} does not match its KV layout role.",
                )
            parsed[binding.ref] = self._integer(binding, minimum=minimum)
        refs = operands["sequence_lengths"]
        if not refs or len(refs) > 256:
            raise CalculationError(
                "VALIDATION_ERROR", "sequence_lengths must contain 1–256 refs."
            )
        total_tokens = 0
        length_bindings: list[ObservationBinding] = []
        for ref in refs:
            if not isinstance(ref, str) or ref not in bindings:
                raise CalculationError(
                    "UNKNOWN_REFERENCE", "Sequence length ref is not bound."
                )
            binding = bindings[ref]
            if (
                binding.context.get("kv_layout") != "standard_kv"
                or binding.context.get("compressed") != "false"
                or binding.context.get("shared") != "false"
            ):
                raise CalculationError(
                    "CONDITION_UNKNOWN",
                    "Sequence length layout/compression/sharing is not established.",
                )
            if not self._key_matches(
                binding,
                ("sequence_length", "active_tokens", "surviving_tokens", "active_cache_tokens"),
            ):
                raise CalculationError(
                    "INVALID_ROLE", "Sequence ref does not identify effective cache tokens."
                )
            total_tokens += self._integer(binding, minimum=0)
            length_bindings.append(binding)
        layout_value = 2
        for binding, _roles, _minimum in roles:
            layout_value *= parsed[binding.ref]
        exact = Decimal(layout_value * total_tokens)
        display = f"{_formatted(exact)} byte"
        if exact % Decimal(1024) == 0:
            display += f"（{_formatted(exact / Decimal(1024))} KiB）"
        return self._result(
            operation="kv_payload_v1",
            formula="2 * layers * kv_heads * head_dimension * bytes_per_element * sum(sequence_lengths)",
            bindings=[layers, heads, head_dimension, element_bytes, *length_bindings],
            exact_decimal=exact,
            unit="byte",
            display_value=display,
            assumptions=False,
            result_kind="theoretical_estimate",
            limits=[
                "仅常规 K/V 布局的逻辑有效载荷，不含权重、运行时、预留、碎片或物理分片。",
                "sequence_lengths 必须是实际保留的缓存 token 数，不可再次乘批量。",
            ],
        )

    def _converted_to_unit(
        self,
        binding: ObservationBinding,
        target: str,
    ) -> Decimal:
        value = _decimal(binding.value)
        if binding.unit == target:
            return value
        if (
            {binding.unit, target} <= {"GB", "GiB"}
            and not binding.definition
        ):
            raise CalculationError(
                "DEFINITION_REQUIRED",
                "GB/GiB headroom subtraction requires explicit unit definitions.",
            )
        converted = convert_unit(value, binding.unit, target)
        if converted is None:
            raise CalculationError(
                "UNIT_INCOMPATIBLE", "Headroom inputs must use compatible byte units."
            )
        return converted[0]

    def _device_headroom(
        self,
        operands: dict[str, Any],
        bindings: dict[str, ObservationBinding],
    ) -> dict[str, Any]:
        expected = {
            "budget_capacity",
            "resident_weights",
            "runtime_workspace",
            "reserved",
            "cache_occupancy",
        }
        if set(operands) != expected:
            raise CalculationError(
                "MISSING_OPERAND",
                "device_headroom_v1 requires all five non-overlapping byte observations.",
            )
        roles = {role: self._role(operands, role, bindings) for role in expected}
        role_keys = {
            "budget_capacity": ("budget_capacity", "available_capacity", "capacity"),
            "resident_weights": ("resident_weights", "weights"),
            "runtime_workspace": ("runtime_workspace", "runtime", "workspace"),
            "reserved": ("reserved", "reserve"),
            "cache_occupancy": ("cache_occupancy", "cache_physical", "cache_occupancy_bytes"),
        }
        for role, binding in roles.items():
            if not self._key_matches(binding, role_keys[role]):
                raise CalculationError(
                    "INVALID_ROLE", f"Operand {binding.ref} does not match {role}."
                )
            for key in ("measurement_time", "device_id", "allocation_boundary", "deduction_slot"):
                if not binding.context.get(key):
                    raise CalculationError(
                        "CONDITION_UNKNOWN",
                        f"Headroom operand {binding.ref} is missing {key}.",
                    )
        for key in ("measurement_time", "device_id", "allocation_boundary"):
            if len({binding.context.get(key) for binding in roles.values()}) != 1:
                raise CalculationError(
                    "CONDITION_MISMATCH",
                    f"Headroom operands do not share {key}.",
                )
        slots = [binding.context.get("deduction_slot") for binding in roles.values()]
        if len(set(slots)) != len(slots) or roles["budget_capacity"].context.get(
            "deduction_slot"
        ) == "deducted":
            raise CalculationError(
                "OVERLAP",
                "Headroom capacity and deduction slots must be explicit and distinct.",
            )
        if len({binding.ref for binding in roles.values()}) != len(roles):
            raise CalculationError(
                "DUPLICATE_INPUT", "Headroom inputs must be distinct observations."
            )
        if len({binding.entity_id for binding in roles.values()}) != 1 or len(
            {binding.version for binding in roles.values()}
        ) != 1:
            raise CalculationError(
                "NOT_COMPARABLE", "Headroom inputs must share one device and version."
            )
        target = roles["budget_capacity"].unit
        if not target or unit_family(target) != "byte":
            raise CalculationError(
                "UNIT_INCOMPATIBLE", "Headroom capacity must use a byte unit."
            )
        values = {
            role: self._converted_to_unit(binding, target)
            for role, binding in roles.items()
        }
        result = (
            values["budget_capacity"]
            - values["resident_weights"]
            - values["runtime_workspace"]
            - values["reserved"]
            - values["cache_occupancy"]
        )
        display = f"{_formatted(result)} {target}"
        extra: dict[str, Any] = {
            "input_unit": target,
        }
        if result < 0:
            extra["shortfall"] = f"{_formatted(-result)} {target}"
            display += f"（超额 {extra['shortfall']}）"
        return self._result(
            operation="device_headroom_v1",
            formula="budget_capacity - resident_weights - runtime_workspace - reserved - cache_occupancy",
            bindings=list(roles.values()),
            exact_decimal=result,
            unit=target,
            display_value=display,
            assumptions=False,
            result_kind="exact_arithmetic",
            limits=[
                "输入必须互斥且属于同一设备同一版本；不作峰值可用、并发或延迟保证。",
                "负值保留为超额，不截断为零；缺失字段不能当作零。",
            ],
            extra=extra,
        )

    def _goodput(
        self,
        operands: dict[str, Any],
        bindings: dict[str, ObservationBinding],
    ) -> dict[str, Any]:
        if "duration_seconds" not in operands:
            raise CalculationError("MISSING_OPERAND", "duration_seconds is required.")
        duration_binding = self._role(operands, "duration_seconds", bindings)
        required_context = (
            "run_id",
            "population_id",
            "window_id",
            "success_definition",
            "dedup_rule",
        )
        def require_context(binding: ObservationBinding) -> None:
            missing = [
                key for key in required_context if not binding.context.get(key)
            ]
            if missing:
                raise CalculationError(
                    "CONDITION_UNKNOWN",
                    f"Goodput operand {binding.ref} is missing structured context: {', '.join(missing)}.",
                )

        require_context(duration_binding)
        duration = _decimal(duration_binding.value)
        if duration <= 0:
            raise CalculationError(
                "UNDEFINED", "The observation window must be greater than zero."
            )
        if "joint_successes" in operands and set(operands) == {
            "joint_successes",
            "duration_seconds",
        }:
            if set(operands) != {"joint_successes", "duration_seconds"}:
                raise CalculationError(
                    "VALIDATION_ERROR",
                    "joint goodput needs only joint_successes and duration_seconds.",
                )
            joint_binding = self._role(operands, "joint_successes", bindings)
            require_context(joint_binding)
            if not self._key_matches(
                joint_binding,
                ("joint_successes", "joint_good", "both_passed"),
            ):
                raise CalculationError(
                    "INVALID_ROLE", "joint_successes does not identify a joint count."
                )
            for key in required_context:
                if joint_binding.context.get(key) != duration_binding.context.get(key):
                    raise CalculationError(
                        "CONDITION_MISMATCH",
                        f"Joint goodput operands disagree on {key}.",
                    )
            if not joint_binding.context.get("thresholds"):
                raise CalculationError(
                    "CONDITION_UNKNOWN", "Joint goodput thresholds are not established."
                )
            joint = self._integer(joint_binding, minimum=0)
            rate = Decimal(joint) / duration
            return self._result(
                operation="goodput_v1",
                formula="joint_successes / duration_seconds",
                bindings=[joint_binding, duration_binding],
                exact_decimal=rate,
                unit="request/s",
                display_value=f"{_formatted(rate)} request/s",
                assumptions=False,
                result_kind="observed_rate",
                limits=["本结果只适用于同一窗口，不代表最大可承载到达率。"],
            )

        marginal_set = {"a", "b", "population", "duration_seconds"}
        combined_joint = "joint_successes" in operands
        if set(operands) not in (
            marginal_set,
            marginal_set | {"joint_successes"},
        ):
            raise CalculationError(
                "MISSING_OPERAND",
                "Marginal goodput requires a, b, population and duration_seconds.",
            )
        a_binding = self._role(operands, "a", bindings)
        b_binding = self._role(operands, "b", bindings)
        population_binding = self._role(operands, "population", bindings)
        for binding in (a_binding, b_binding, population_binding):
            require_context(binding)
        if not self._key_matches(
            a_binding,
            ("successes_a", "success_count_a", "margin_a", "a_successes"),
        ):
            raise CalculationError("INVALID_ROLE", "a is not a verified marginal success count.")
        if not self._key_matches(
            b_binding,
            ("successes_b", "success_count_b", "margin_b", "b_successes"),
        ):
            raise CalculationError("INVALID_ROLE", "b is not a verified marginal success count.")
        if not self._key_matches(population_binding, ("population", "total_requests")):
            raise CalculationError("INVALID_ROLE", "population is not a verified common denominator.")
        a = self._integer(a_binding, minimum=0)
        b = self._integer(b_binding, minimum=0)
        population = self._integer(population_binding, minimum=1)
        if a > population or b > population:
            raise CalculationError(
                "NOT_CALCULABLE", "Marginal successes cannot exceed the common population."
            )
        if len(
            {
                a_binding.entity_id,
                b_binding.entity_id,
                population_binding.entity_id,
                duration_binding.entity_id,
            }
        ) != 1:
            raise CalculationError(
                "NOT_COMPARABLE", "Marginal counts and window must share one verified run."
            )
        for key in required_context:
            if len(
                {
                    binding.context.get(key)
                    for binding in (
                        a_binding,
                        b_binding,
                        population_binding,
                        duration_binding,
                    )
                }
            ) != 1:
                raise CalculationError(
                    "CONDITION_MISMATCH",
                    f"Marginal goodput operands disagree on {key}.",
                )
        if not a_binding.context.get("threshold_id") or not b_binding.context.get(
            "threshold_id"
        ):
            raise CalculationError(
                "CONDITION_UNKNOWN", "Marginal threshold identities are not established."
            )
        if a_binding.context.get("threshold_id") == b_binding.context.get("threshold_id"):
            raise CalculationError(
                "CONDITION_MISMATCH",
                "Marginal conditions must identify different thresholds.",
            )
        lower_count = max(0, a + b - population)
        upper_count = min(a, b)
        lower = Decimal(lower_count) / duration
        upper = Decimal(upper_count) / duration
        thresholds = [
            {
                "threshold_id": binding.context.get("threshold_id"),
                "meaning": binding.context.get("threshold_meaning"),
            }
            for binding in (a_binding, b_binding)
        ]
        if combined_joint:
            joint_binding = self._role(operands, "joint_successes", bindings)
            require_context(joint_binding)
            if not self._key_matches(
                joint_binding,
                ("joint_successes", "joint_good", "both_passed"),
            ):
                raise CalculationError(
                    "INVALID_ROLE",
                    "joint_successes does not identify a joint count.",
                )
            for key in required_context:
                if joint_binding.context.get(key) != duration_binding.context.get(key):
                    raise CalculationError(
                        "CONDITION_MISMATCH",
                        f"Joint and marginal goodput operands disagree on {key}.",
                    )
            declared_thresholds = {
                item.strip()
                for item in str(
                    joint_binding.context.get("thresholds") or ""
                ).split(",")
                if item.strip()
            }
            expected_thresholds = {
                str(a_binding.context.get("threshold_id")),
                str(b_binding.context.get("threshold_id")),
            }
            if declared_thresholds != expected_thresholds:
                raise CalculationError(
                    "CONDITION_MISMATCH",
                    "Joint count thresholds do not match the two marginal thresholds.",
                )
            joint = self._integer(joint_binding, minimum=0)
            if joint < lower_count or joint > upper_count:
                raise CalculationError(
                    "INPUT_CONFLICT",
                    "Joint success count lies outside the provable marginal bounds.",
                )
            lower_display = _formatted(lower)
            upper_display = _formatted(upper)
            return self._result(
                operation="goodput_v1",
                formula=(
                    "joint_successes / duration_seconds; "
                    "bounds=max(0,a+b-N)/dt..min(a,b)/dt"
                ),
                bindings=[
                    joint_binding,
                    a_binding,
                    b_binding,
                    population_binding,
                    duration_binding,
                ],
                exact_decimal=Decimal(joint) / duration,
                unit="request/s",
                display_value=f"{_formatted(Decimal(joint) / duration)} request/s",
                assumptions=False,
                result_kind="observed_joint_point_with_bounds",
                limits=[
                    "主结论使用同一窗口的联合计数。",
                    f"仅凭边际计数可推得的界限为 {lower_display}–{upper_display} request/s，不作为第二个主结论。",
                    "观测点值不能证明最大可承载到达率。",
                ],
                extra={
                    "marginal_range": {
                        "display_value": f"{lower_display}–{upper_display} request/s",
                        "exact_range": [lower_display, upper_display],
                        "joint_count_range": [lower_count, upper_count],
                        "formula": "max(0, a+b-N)/dt .. min(a,b)/dt",
                        "formula_version": FORMULA_VERSION,
                        "thresholds": thresholds,
                    }
                },
            )
        base = self._result(
            operation="goodput_v1",
            formula="max(0, a+b-N)/dt .. min(a,b)/dt",
            bindings=[
                a_binding,
                b_binding,
                population_binding,
                duration_binding,
            ],
            exact_decimal=upper,
            unit="request/s",
            display_value=f"{_formatted(lower)}–{_formatted(upper)} request/s",
            assumptions=False,
            result_kind="joint_interval",
            limits=[
                "区间只在同一 N 个请求及相同窗口下成立。",
                "观测好吞吐区间不能证明最大可承载到达率。",
            ],
            extra={
                "value": None,
                "range_low": float(lower),
                "range_high": float(upper),
                "exact_range": [_formatted(lower), _formatted(upper)],
                "joint_count_range": [lower_count, upper_count],
                "thresholds": thresholds,
            },
        )
        return base

    @staticmethod
    def _result(
        *,
        operation: str,
        formula: str,
        bindings: list[ObservationBinding],
        exact_decimal: Decimal,
        unit: str | None,
        display_value: str,
        assumptions: bool,
        extra: dict[str, Any] | None = None,
        result_kind: str | None = None,
        limits: list[str] | None = None,
    ) -> dict[str, Any]:
        result = {
            "status": "calculated",
            "operation": operation,
            "formula": formula,
            "formula_version": FORMULA_VERSION,
            "operands": [
                {
                    "ref": binding.ref,
                    "entity_id": binding.entity_id,
                    "attribute_id": binding.attribute_id,
                    "value": binding.value,
                    "unit": binding.unit,
                    "scope": binding.scope,
                    "definition": binding.definition,
                    "context": dict(binding.context),
                }
                for binding in bindings
            ],
            "exact_decimal": _formatted(exact_decimal),
            "value": float(exact_decimal),
            "unit": unit,
            "display_value": display_value,
            "assumptions": assumptions,
            "result_kind": result_kind or "exact_arithmetic",
            "limits": list(limits or []),
            "dependencies": list(
                dict.fromkeys(
                    evidence_id
                    for binding in bindings
                    for evidence_id in binding.evidence_ids
                )
            ),
        }
        if extra:
            result.update(extra)
        return result
