"""Versioned internal ontology mapping and shared comparability checks.

The ontology is an internal semantic aid. It does not change public tool
schemas, approval boundaries, or turn definitions into world facts.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from ..db.database import connect


RESOURCE_ROOT = (
    Path(__file__).resolve().parents[1] / "resources" / "ontology" / "v3.0"
)


class OntologyError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class OntologyType:
    id: str
    label: str
    identity: str
    boundary: str


@dataclass(frozen=True)
class RelationDefinition:
    id: str
    source: str
    target: str
    label: str
    qualifiers: str
    no_inference: str


@dataclass(frozen=True)
class MetricDefinition:
    id: str
    label: str
    subject: str
    unit: str
    required_context: str
    block: str


@dataclass
class MetricEvaluation:
    status: str
    value: Any
    unit: str | None
    display_value: str
    original_value: Any
    original_unit: str | None
    metric_id: str | None
    subject_type: str | None
    scope: str | None
    definition: str | None
    evidence_ids: list[str]
    reason: str | None = None
    value_state: str | None = None

    def to_public(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "value": self.value,
            "unit": self.unit,
            "display_value": self.display_value,
            "evidence_ids": list(self.evidence_ids),
        }


_BYTE_FACTORS = {
    "B": Decimal(1),
    "byte": Decimal(1),
    "bytes": Decimal(1),
    "KB": Decimal(1000),
    "MB": Decimal(1000) ** 2,
    "GB": Decimal(1000) ** 3,
    "TB": Decimal(1000) ** 4,
    "KiB": Decimal(1024),
    "MiB": Decimal(1024) ** 2,
    "GiB": Decimal(1024) ** 3,
    "TiB": Decimal(1024) ** 4,
}
_POWER_FACTORS = {"W": Decimal(1), "kW": Decimal(1000)}
_UNIT_FAMILIES = {
    **{unit: "byte" for unit in _BYTE_FACTORS},
    **{unit: "power" for unit in _POWER_FACTORS},
    "token/s": "token/s",
    "request/s": "request/s",
    "position": "position",
    "token": "token",
    "ratio": "ratio",
    "score": "score",
}

_SINGLE_DEVICE_MARKERS = (
    "single_device",
    "single-device",
    "single device",
    "单设备",
    "单卡",
    "single card",
)
_MULTI_DEVICE_MARKERS = (
    "multi_device_total",
    "multi-device",
    "multi device",
    "多设备合计",
    "多卡合计",
    "两台合计",
    "two devices",
    "整机合计",
    "system_total",
)
_DECIMAL_GB_MARKERS = ("decimal", "十进制", "10^9", "1000000000")
_BINARY_GIB_MARKERS = ("binary", "二进制", "2^30", "1073741824")


def _strict_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _decimal_number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _unit_family(unit: str | None) -> str | None:
    if not unit:
        return None
    return _UNIT_FAMILIES.get(unit.strip())


def unit_family(unit: str | None) -> str | None:
    return _unit_family(unit)


def scope_supported_by_text(scope: str | None, text: str) -> bool:
    normalized_scope = str(scope or "").strip().casefold().replace("-", "_")
    normalized_text = str(text or "").casefold()
    if normalized_scope in {"single_device", "single_card"}:
        return any(marker in normalized_text for marker in _SINGLE_DEVICE_MARKERS)
    if normalized_scope in {"multi_device_total", "multi_device", "system_total"}:
        return any(marker in normalized_text for marker in _MULTI_DEVICE_MARKERS)
    return False


def convert_unit(
    value: Any,
    from_unit: str | None,
    to_unit: str | None,
) -> tuple[Decimal, str] | None:
    """Convert an explicit value; unknown or ambiguous units return None."""

    number = _decimal_number(value)
    if number is None or not from_unit or not to_unit:
        return None
    source = from_unit.strip()
    target = to_unit.strip()
    if source == target:
        return number, target
    family = _unit_family(source)
    if family is None or family != _unit_family(target):
        return None
    factors = _BYTE_FACTORS if family == "byte" else _POWER_FACTORS
    if source not in factors or target not in factors:
        return None
    converted = number * factors[source] / factors[target]
    return converted, target


def _parse_tab_file(path: Path, required: set[str]) -> list[dict[str, str]]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise OntologyError("ONTOLOGY_UNAVAILABLE", f"Cannot read {path.name}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise OntologyError("ONTOLOGY_INVALID", f"{path.name} is not UTF-8") from exc
    reader = csv.DictReader(text.splitlines(), delimiter="\t")
    if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
        raise OntologyError(
            "ONTOLOGY_INVALID", f"{path.name} is missing required columns"
        )
    rows: list[dict[str, str]] = []
    for line_number, row in enumerate(reader, start=2):
        if None in row or any(value is None for value in row.values()):
            raise OntologyError(
                "ONTOLOGY_INVALID", f"{path.name}:{line_number} has a ragged row"
            )
        cleaned = {key: str(value).strip() for key, value in row.items()}
        if not cleaned.get("id"):
            raise OntologyError(
                "ONTOLOGY_INVALID", f"{path.name}:{line_number} has an empty id"
            )
        if any(not value for value in cleaned.values()):
            raise OntologyError(
                "ONTOLOGY_INVALID",
                f"{path.name}:{line_number} has an empty required value",
            )
        rows.append(cleaned)
    return rows


class OntologyRegistry:
    """Read-only validated registry for the project-local ontology resources."""

    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root if root is not None else RESOURCE_ROOT).resolve()
        manifest_path = self.root / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise OntologyError("ONTOLOGY_UNAVAILABLE", "Ontology manifest unavailable") from exc
        if (
            not isinstance(manifest, dict)
            or manifest.get("namespace") != "g02"
            or not isinstance(manifest.get("version"), str)
            or not isinstance(manifest.get("files"), dict)
        ):
            raise OntologyError("ONTOLOGY_INVALID", "Ontology manifest shape is invalid")
        self.namespace = manifest["namespace"]
        self.version = manifest["version"]
        required_files = {"types.tsv", "relations.tsv", "metrics.tsv"}
        if set(manifest["files"]) != required_files:
            raise OntologyError("ONTOLOGY_INVALID", "Ontology manifest file set is invalid")
        for filename, expected in manifest["files"].items():
            path = (self.root / filename).resolve()
            try:
                path.relative_to(self.root)
            except ValueError as exc:
                raise OntologyError("ONTOLOGY_INVALID", "Ontology path escaped root") from exc
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != expected:
                raise OntologyError(
                    "ONTOLOGY_INTEGRITY_ERROR",
                    f"Checksum mismatch for {filename}",
                )

        type_rows = _parse_tab_file(
            self.root / "types.tsv", {"id", "label", "identity", "boundary"}
        )
        criteria = {"id", "from", "to", "label", "qualifiers", "no_inference"}
        relation_rows = _parse_tab_file(self.root / "relations.tsv", criteria)
        criterion_rows = _parse_tab_file(
            self.root / "metrics.tsv",
            {"id", "label", "subject", "unit", "required_context", "block"},
        )

        self.types = {row["id"]: OntologyType(**row) for row in type_rows}
        if len(self.types) != len(type_rows):
            raise OntologyError("ONTOLOGY_INVALID", "Duplicate ontology type id")
        self.relations = {
            row["id"]: RelationDefinition(
                id=row["id"],
                source=row["from"],
                target=row["to"],
                label=row["label"],
                qualifiers=row["qualifiers"],
                no_inference=row["no_inference"],
            )
            for row in relation_rows
        }
        if len(self.relations) != len(relation_rows):
            raise OntologyError("ONTOLOGY_INVALID", "Duplicate relation id")
        self.metrics = {
            row["id"]: MetricDefinition(**row) for row in criterion_rows
        }
        if len(self.metrics) != len(criterion_rows):
            raise OntologyError("ONTOLOGY_INVALID", "Duplicate metric id")

        for relation in self.relations.values():
            if relation.source not in self.types or relation.target not in self.types:
                raise OntologyError(
                    "ONTOLOGY_INVALID",
                    f"Relation {relation.id} has an unknown endpoint",
                )
        for metric in self.metrics.values():
            if metric.subject not in self.types:
                raise OntologyError(
                    "ONTOLOGY_INVALID",
                    f"Metric {metric.id} has an unknown subject",
                )

    def _terms(self) -> Iterable[dict[str, str]]:
        for item in self.types.values():
            yield {
                "kind": "type",
                "id": item.id,
                "label": item.label,
                "description": item.identity,
                "boundary": item.boundary,
                "keywords": f"{item.id} {item.label} {item.identity}",
            }
        for item in self.metrics.values():
            yield {
                "kind": "metric",
                "id": item.id,
                "label": item.label,
                "description": item.required_context,
                "boundary": item.block,
                "keywords": f"{item.id} {item.label} {item.required_context}",
            }
        for item in self.relations.values():
            yield {
                "kind": "relation",
                "id": item.id,
                "label": item.label,
                "description": f"{item.source} -> {item.target}",
                "boundary": item.no_inference,
                "keywords": f"{item.id} {item.label} {item.qualifiers}",
            }

    @staticmethod
    def _grams(text: str) -> set[str]:
        normalized = unicodedata.normalize("NFKC", text).casefold()
        result: set[str] = set()
        for token in re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", normalized):
            if token.isascii() or len(token) == 1:
                result.add(token)
            else:
                result.update(
                    token[index : index + 2] for index in range(len(token) - 1)
                )
        return result

    def relevant_terms(
        self,
        text: str,
        *,
        limit: int = 3,
    ) -> list[dict[str, str]]:
        """Return a small, relevant selection; never the complete glossary."""

        query = self._grams(text or "")
        if not query:
            return []
        scored: list[tuple[int, str, dict[str, str]]] = []
        for term in self._terms():
            haystack = self._grams(
                f"{term['id']} {term['label']} {term['keywords']} {term['boundary']}"
            )
            overlap = len(query & haystack)
            if overlap:
                scored.append(
                    (
                        overlap,
                        term["id"],
                        {
                            "kind": term["kind"],
                            "id": term["id"],
                            "label": term["label"],
                            "description": term["description"],
                            "boundary": term["boundary"],
                        },
                    )
                )
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in scored[: max(1, min(int(limit), 3))]]

    def guidance(
        self,
        text: str,
        *,
        context_text: str = "",
        limit: int = 3,
    ) -> dict[str, Any]:
        terms = self.relevant_terms(f"{text} {context_text}", limit=limit)
        return {
            "version": f"{self.namespace}-{self.version}",
            "terms": terms,
            "rules": [
                "术语定义不是现实产品事实，也不能作为 Evidence 引用。",
                "未登记概念保留原词与原意，不强制并入已有词条。",
                "缺少操作所需条件时保留原值并说明不可比，不自动推导或归因。",
            ],
        }

    def annotation_for_text(self, text: str, *, limit: int = 3) -> dict[str, Any]:
        """Store raw wording and related terms without automatically mapping it."""

        return {
            "version": f"{self.namespace}-{self.version}",
            "auto_mapped": False,
            "original_text": (text or "")[:4000],
            "related_terms": self.relevant_terms(text, limit=limit),
        }

    def entity_type(self, entity: dict[str, Any]) -> str:
        name = " ".join(
            str(entity.get(key) or "")
            for key in ("name", "category", "description")
        ).casefold()
        keys = {
            str(attribute.get("key") or "").casefold()
            for attribute in entity.get("attributes") or []
        }
        if any("speed" in key or "throughput" in key for key in keys) or any(
            marker in name
            for marker in ("benchmark", "评测运行", "评测集", " run ", " run")
        ):
            return "Run"
        if any(marker in name for marker in ("产品系列", "product family", "family ")):
            return "ProductFamily"
        if any(
            marker in name
            for marker in (
                "模型卡",
                "大语言模型",
                "model release",
                "checkpoint",
                "instruct",
            )
        ):
            return "ModelRelease"
        if any(
            marker in name
            for marker in (
                "gpu",
                "加速卡",
                "加速器",
                "设备",
                "device",
                "accelerator",
                "推理芯片",
            )
        ) or keys & {
            "memory_capacity_gb",
            "memory_bandwidth_tb_s",
            "power_consumption_w",
        }:
            return "Device"
        entity_type = str(entity.get("entity_type") or "")
        return {
            "industry": "Industry",
            "technology": "Technique",
        }.get(entity_type, "ProductFamily")

    def metric_for_attribute(self, attribute: dict[str, Any]) -> str | None:
        key = str(attribute.get("key") or "").casefold()
        exact = {
            "memory_capacity_gb": "device_memory",
            "memory_bandwidth_tb_s": "memory_bandwidth",
            "power_consumption_w": "device_power",
            "reported_speed": "reported_speed",
        }
        if key in exact:
            return exact[key]
        if "position" in key or key == "default_config_context_statement":
            return "position_setting"
        if "context" in key and any(marker in key for marker in ("length", "window", "claim")):
            return "context_claim"
        if "speed" in key or "throughput" in key:
            return "reported_speed"
        if key in self.metrics:
            return key
        return None

    @staticmethod
    def _internal_context(attribute: dict[str, Any]) -> dict[str, str]:
        notes = str(attribute.get("notes") or "").strip()
        context: dict[str, str] = {}
        if notes.startswith("{"):
            try:
                parsed = json.loads(notes)
                if isinstance(parsed, dict):
                    context.update(
                        {
                            str(key): str(value)
                            for key, value in parsed.items()
                            if value is not None
                        }
                    )
            except json.JSONDecodeError:
                pass
        for key, value in re.findall(
            r"(?:^|[;|]\s*)([a-z][a-z0-9_]*)\s*=\s*([^;|]+)",
            notes,
            flags=re.IGNORECASE,
        ):
            context[key.casefold()] = value.strip()
        return context

    def attribute_context(self, attribute: dict[str, Any]) -> dict[str, str]:
        """Expose only explicitly encoded key/value context for host binding."""

        return self._internal_context(attribute)

    def _attribute_scope(
        self,
        attribute: dict[str, Any],
        *,
        subject_type: str,
    ) -> str | None:
        context = self._internal_context(attribute)
        explicit = str(context.get("scope") or "").casefold().replace("-", "_")
        if explicit:
            if explicit in {"single_device", "single_card"}:
                return "single_device"
            if explicit in {"multi_device_total", "multi_device", "system_total"}:
                return "multi_device_total"
        text = " ".join(
            str(attribute.get(key) or "")
            for key in ("notes", "display_name")
        ).casefold()
        if any(marker in text for marker in _MULTI_DEVICE_MARKERS):
            return "multi_device_total"
        if any(marker in text for marker in _SINGLE_DEVICE_MARKERS):
            return "single_device"
        if subject_type == "Device":
            return "single_device"
        return None

    def _definition(self, attribute: dict[str, Any]) -> str | None:
        context = self._internal_context(attribute)
        explicit = str(context.get("definition") or "").casefold()
        if explicit in {"decimal", "decimal_gb", "decimal_byte", "base10"}:
            return "decimal"
        if explicit in {"binary", "binary_gib", "binary_byte", "base2"}:
            return "binary"
        text = str(attribute.get("notes") or "").casefold()
        if any(marker in text for marker in _DECIMAL_GB_MARKERS):
            return "decimal"
        if any(marker in text for marker in _BINARY_GIB_MARKERS):
            return "binary"
        return None

    @staticmethod
    def _requirements_satisfied(attribute: dict[str, Any]) -> bool:
        attribute_id = str(attribute.get("attribute_id") or "")
        if not attribute_id:
            return True
        try:
            with connect() as conn:
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' "
                    "AND name='claim_context_requirements'"
                ).fetchone()
                if not exists:
                    return True
                evidence_ids = {
                    str(item) for item in attribute.get("evidence_ids") or []
                }
                entity_id = str(attribute.get("entity_id") or "")
                snapshot_ids: set[str] = set()
                if entity_id and evidence_ids:
                    for candidate in conn.execute(
                        "SELECT document_id,evidence_ids FROM knowledge_candidates "
                        "WHERE candidate_type='entity' AND target_entity_id=?",
                        (entity_id,),
                    ):
                        try:
                            candidate_evidence = set(
                                json.loads(candidate["evidence_ids"])
                            )
                        except (TypeError, json.JSONDecodeError):
                            continue
                        if candidate_evidence & evidence_ids:
                            snapshot_ids.add(str(candidate["document_id"]))
                if snapshot_ids:
                    placeholders = ",".join("?" for _ in snapshot_ids)
                    rows = conn.execute(
                        """SELECT c.review_status
                           FROM claim_context_requirements r
                           JOIN knowledge_candidates c
                             ON c.candidate_id=r.required_candidate_id
                           WHERE r.attribute_id=?
                             AND c.document_id IN ("""
                        + placeholders
                        + ")",
                        (attribute_id, *sorted(snapshot_ids)),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """SELECT c.review_status
                           FROM claim_context_requirements r
                           JOIN knowledge_candidates c
                             ON c.candidate_id=r.required_candidate_id
                           WHERE r.attribute_id=?""",
                        (attribute_id,),
                    ).fetchall()
        except Exception:
            return False
        return all(row["review_status"] == "accepted" for row in rows)

    def evaluate_attributes(
        self,
        metric_id: str | None,
        attributes: list[dict[str, Any]],
        *,
        entity: dict[str, Any] | None = None,
    ) -> MetricEvaluation:
        metric = self.metrics.get(metric_id or "")
        subject_type = self.entity_type(entity or {})
        if not attributes:
            return MetricEvaluation(
                status="missing",
                value=None,
                unit=None,
                display_value="Unknown",
                original_value=None,
                original_unit=None,
                metric_id=metric_id,
                subject_type=subject_type,
                scope=None,
                definition=None,
                evidence_ids=[],
                reason="no_attribute",
                value_state="missing",
            )
        evidence_ids = list(
            dict.fromkeys(
                str(evidence_id)
                for attribute in attributes
                for evidence_id in attribute.get("evidence_ids") or []
            )
        )
        if not evidence_ids:
            return MetricEvaluation(
                status="missing",
                value=None,
                unit=None,
                display_value="Unknown",
                original_value=None,
                original_unit=None,
                metric_id=metric_id,
                subject_type=subject_type,
                scope=None,
                definition=None,
                evidence_ids=[],
                reason="no_evidence",
                value_state="missing",
            )
        if metric is None:
            rendered = "; ".join(
                f"{attribute.get('value')}"
                f"{(' ' + str(attribute['unit'])) if attribute.get('unit') else ''}"
                for attribute in attributes
            )
            return MetricEvaluation(
                status="unsupported",
                value=None,
                unit=None,
                display_value=rendered,
                original_value=attributes[0].get("value"),
                original_unit=attributes[0].get("unit"),
                metric_id=metric_id,
                subject_type=subject_type,
                scope=None,
                definition=None,
                evidence_ids=evidence_ids,
                reason="metric_unregistered",
                value_state="unknown",
            )
        if len(attributes) > 1:
            rendered = "; ".join(
                f"{attribute.get('value')}"
                f"{(' ' + str(attribute['unit'])) if attribute.get('unit') else ''}"
                for attribute in attributes
            )
            return MetricEvaluation(
                status="not_comparable",
                value=None,
                unit=attributes[0].get("unit"),
                display_value=rendered,
                original_value=attributes[0].get("value"),
                original_unit=attributes[0].get("unit"),
                metric_id=metric.id,
                subject_type=subject_type,
                scope=None,
                definition=None,
                evidence_ids=evidence_ids,
                reason="multiple_attribute_values",
                value_state="blocked",
            )
        if not all(
            self._requirements_satisfied(attribute)
            for attribute in attributes
        ):
            return MetricEvaluation(
                status="not_comparable",
                value=None,
                unit=attributes[0].get("unit"),
                display_value="必要上下文待审核",
                original_value=attributes[0].get("value"),
                original_unit=attributes[0].get("unit"),
                metric_id=metric.id,
                subject_type=subject_type,
                scope=None,
                definition=None,
                evidence_ids=evidence_ids,
                reason="context_requirement_pending",
                value_state="blocked",
            )
        if metric.subject != subject_type:
            rendered = "; ".join(
                f"{attribute.get('value')}"
                f"{(' ' + str(attribute['unit'])) if attribute.get('unit') else ''}"
                for attribute in attributes
            )
            return MetricEvaluation(
                status="not_comparable",
                value=None,
                unit=attributes[0].get("unit"),
                display_value=f"原值 {rendered}（对象类型不等于 {metric.subject}）",
                original_value=attributes[0].get("value"),
                original_unit=attributes[0].get("unit"),
                metric_id=metric.id,
                subject_type=subject_type,
                scope=None,
                definition=None,
                evidence_ids=evidence_ids,
                reason="subject_mismatch",
                value_state="blocked",
            )
        attribute = attributes[0]
        value = attribute.get("normalized_value")
        if value is None:
            value = attribute.get("value")
        unit = attribute.get("unit")
        scope = self._attribute_scope(attribute, subject_type=subject_type)
        definition = self._definition(attribute)
        rendered = f"{value}{(' ' + str(unit)) if unit else ''}"
        if metric.id == "device_memory" and scope == "multi_device_total":
            return MetricEvaluation(
                status="not_comparable",
                value=None,
                unit=unit,
                display_value=f"原值 {rendered}（多设备合计，不能当作单设备容量）",
                original_value=value,
                original_unit=unit,
                metric_id=metric.id,
                subject_type=subject_type,
                scope=scope,
                definition=definition,
                evidence_ids=evidence_ids,
                reason="multi_device_scope",
                value_state="blocked",
            )
        if metric.id == "position_setting":
            return MetricEvaluation(
                status="not_comparable",
                value=None,
                unit=unit,
                display_value=f"原值 {rendered}（配置位置参数，不代表可用输入长度）",
                original_value=value,
                original_unit=unit,
                metric_id=metric.id,
                subject_type=subject_type,
                scope=scope,
                definition=definition,
                evidence_ids=evidence_ids,
                reason="position_not_effective_context",
                value_state="display_only",
            )
        if metric.id == "reported_speed":
            return MetricEvaluation(
                status="not_comparable",
                value=None,
                unit=unit,
                display_value=f"原值 {rendered}（来源报告速度，不升级为生产吞吐）",
                original_value=value,
                original_unit=unit,
                metric_id=metric.id,
                subject_type=subject_type,
                scope=scope,
                definition=definition,
                evidence_ids=evidence_ids,
                reason="reported_speed_boundary",
                value_state="display_only",
            )
        if value is None:
            return MetricEvaluation(
                status="unknown",
                value=None,
                unit=unit,
                display_value="未知",
                original_value=None,
                original_unit=unit,
                metric_id=metric.id,
                subject_type=subject_type,
                scope=scope,
                definition=definition,
                evidence_ids=evidence_ids,
                reason="value_missing",
                value_state="unknown",
            )
        if attribute.get("value_type") == "number":
            number = _decimal_number(value)
            if number is None:
                return MetricEvaluation(
                    status="unknown",
                    value=None,
                    unit=unit,
                    display_value="未知",
                    original_value=value,
                    original_unit=unit,
                    metric_id=metric.id,
                    subject_type=subject_type,
                    scope=scope,
                    definition=definition,
                    evidence_ids=evidence_ids,
                    reason="not_numeric",
                    value_state="unknown",
                )
            original_numeric: int | float = (
                int(number)
                if number == number.to_integral_value()
                else float(number)
            )
            zero = number == 0
            return MetricEvaluation(
                status="available",
                value=float(number),
                unit=unit,
                display_value=rendered,
                original_value=original_numeric,
                original_unit=unit,
                metric_id=metric.id,
                subject_type=subject_type,
                scope=scope,
                definition=definition,
                evidence_ids=evidence_ids,
                value_state="known_zero" if zero else "known",
            )
        return MetricEvaluation(
            status="available",
            value=value,
            unit=unit,
            display_value=rendered,
            original_value=value,
            original_unit=unit,
            metric_id=metric.id,
            subject_type=subject_type,
            scope=scope,
            definition=definition,
            evidence_ids=evidence_ids,
            value_state="known",
        )

    def compare_attributes(
        self,
        metric_id: str | None,
        entity_attributes: list[tuple[dict[str, Any], list[dict[str, Any]]]],
        *,
        field_name: str | None = None,
    ) -> dict[str, Any]:
        """Create public comparison cells plus internal comparability metadata."""

        evaluations = [
            self.evaluate_attributes(metric_id, attributes, entity=entity)
            for entity, attributes in entity_attributes
        ]
        warnings: list[str] = []
        missing: list[str] = []
        cells: list[dict[str, Any]] = []
        metric = self.metrics.get(metric_id or "")
        row_unit: str | None = None

        for (entity, _attributes), evaluation in zip(entity_attributes, evaluations):
            if evaluation.status in {"missing", "unknown"}:
                missing.append(
                    f"{entity['entity_id']}:{field_name or metric_id or ''}"
                )
            if evaluation.status == "available":
                continue
            if evaluation.status == "not_comparable" and evaluation.reason != "context_requirement_pending":
                warnings.append(
                    f"{entity['entity_id']}:{metric_id}:{evaluation.reason}"
                )

        available = [item for item in evaluations if item.status == "available"]
        units = {item.unit for item in available if item.unit}
        canonical_gib = False
        if len(units) > 1:
            if (
                metrics_is_device_memory(metric)
                and units == {"GB", "GiB"}
                and all(item.definition for item in available)
            ):
                canonical_gib = True
                row_unit = "GiB"
                warnings.append(
                    "GB/GiB 已按显式十进制/二进制定义换算，cell 保留原值与换算值。"
                )
            else:
                warnings.append(
                    f"{metric_id or 'dimension'}: 单位或口径不一致，不可直接比较"
                )
                for index, evaluation in enumerate(evaluations):
                    if evaluation.status == "available":
                        evaluations[index].status = "not_comparable"
                        evaluations[index].reason = "unit_mismatch"
                        evaluations[index].value = None
                        evaluations[index].display_value += "（单位口径不一致）"
                available = []
        elif len(units) == 1:
            row_unit = next(iter(units))
        elif canonical_gib:
            row_unit = "GiB"

        for evaluation in evaluations:
            value = evaluation.value
            display = evaluation.display_value
            if canonical_gib and evaluation.status == "available":
                converted = convert_unit(value, evaluation.original_unit, "GiB")
                if converted is None:
                    evaluation.status = "not_comparable"
                    evaluation.reason = "unit_conversion_unavailable"
                    value = None
                    display += "（无法换算到 GiB）"
                else:
                    decimal_value, _unit = converted
                    value = float(decimal_value.quantize(Decimal("0.000001")))
                    display = (
                        f"{evaluation.original_value} {evaluation.original_unit}"
                        f"（原值；换算约 {format(decimal_value.quantize(Decimal('0.000001')), 'f')} GiB）"
                    )
            cells.append(
                {
                    "entity_id": entity_attributes[len(cells)][0]["entity_id"],
                    "value": value,
                    "display_value": display,
                    "status": evaluation.status,
                    "evidence_ids": list(evaluation.evidence_ids),
                }
            )
        return {
            "unit": row_unit,
            "cells": cells,
            "warnings": warnings,
            "missing": missing,
            "evaluations": evaluations,
        }

    def evaluation_for_constraint(
        self,
        attribute_key: str,
        attributes: list[dict[str, Any]],
        *,
        entity: dict[str, Any],
        target_unit: str | None,
    ) -> MetricEvaluation:
        metric_id = self.metric_for_attribute(
            {"key": attribute_key, "display_name": attribute_key}
        )
        evaluation = self.evaluate_attributes(metric_id, attributes, entity=entity)
        if (
            evaluation.status != "available"
            or not target_unit
            or evaluation.unit == target_unit
        ):
            return evaluation
        if (
            metric_id == "device_memory"
            and {evaluation.unit, target_unit} <= {"GB", "GiB"}
            and evaluation.definition
        ):
            converted = convert_unit(evaluation.value, evaluation.unit, target_unit)
            if converted is not None:
                value, unit = converted
                evaluation.value = float(value)
                evaluation.unit = unit
                evaluation.display_value = f"{value} {unit}"
                return evaluation
        evaluation.status = "not_comparable"
        evaluation.reason = "unit_conversion_unavailable"
        evaluation.value = None
        evaluation.value_state = "blocked"
        return evaluation


def metrics_is_device_memory(metric: MetricDefinition | None) -> bool:
    return metric is not None and metric.id == "device_memory"


@lru_cache(maxsize=1)
def get_ontology_registry() -> OntologyRegistry:
    return OntologyRegistry()


def preserve_unknown_term(
    raw_term: str,
    context: str,
    *,
    registry: OntologyRegistry | None = None,
) -> dict[str, Any]:
    """Build an auditable mention without inventing an ontology mapping."""

    active = registry or get_ontology_registry()
    return {
        "version": f"{active.namespace}-{active.version}",
        "raw_term": raw_term,
        "context": context,
        "closest_terms": active.relevant_terms(f"{raw_term} {context}", limit=3),
        "mapped": False,
        "status": "unregistered",
    }
