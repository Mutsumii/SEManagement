from .contracts import CompareEntitiesInput, ToolResult, success, failure
from ..db.database import connect
from ..db.repositories import knowledge as repo
from ..services.ontology import get_ontology_registry


def _legacy_row(
    key: str,
    entities: list[dict],
    groups: list[list[dict]],
) -> tuple[dict, list[str], list[str], list[str]]:
    """Preserve the previous comparison behavior for unregistered dimensions."""

    attrs = [attribute for group in groups for attribute in group]
    units = {attribute.get("unit") for attribute in attrs}
    types = {attribute["value_type"] for attribute in attrs}
    incompatible = len(units) > 1 or len(types) > 1
    warnings: list[str] = []
    missing: list[str] = []
    citations: list[str] = []
    if incompatible:
        warnings.append(key + ": inconsistent units or value types")
    row = {
        "dimension": key,
        "display_name": attrs[0]["display_name"] if attrs else key,
        "unit": next(iter(units)) if len(units) == 1 else None,
        "values": [],
    }
    for entity, group in zip(entities, groups):
        ids = list(
            dict.fromkeys(
                evidence_id
                for attribute in group
                for evidence_id in attribute["evidence_ids"]
            )
        )
        value = None
        status = "missing"
        display = "Unknown"
        if not group or not ids:
            missing.append(entity["entity_id"] + ":" + key)
        elif (
            incompatible
            or len(group) > 1
            or any(
                attribute["value_type"] == "number"
                and attribute.get("normalized_value") is None
                for attribute in group
            )
        ):
            status = "not_comparable"
            display = "; ".join(
                str(attribute["value"])
                + (" " + attribute["unit"] if attribute.get("unit") else "")
                for attribute in group
            )
            warnings.append(
                entity["entity_id"] + ":" + key + ": conflicting or non-normalized data"
            )
        else:
            attribute = group[0]
            value = (
                attribute.get("normalized_value")
                if attribute.get("normalized_value") is not None
                else attribute["value"]
            )
            status = "available"
            display = str(value) + (
                " " + attribute["unit"] if attribute.get("unit") else ""
            )
        citations.extend(ids)
        row["values"].append(
            {
                "entity_id": entity["entity_id"],
                "value": value,
                "display_value": display,
                "status": status,
                "evidence_ids": ids,
            }
        )
    return row, citations, missing, warnings


def compare_entities(args: CompareEntitiesInput) -> ToolResult:
    with connect() as conn:
        entities = [repo.entity(conn, entity_id) for entity_id in args.entity_ids]
        if any(entity is None for entity in entities):
            return failure(
                "compare_entities",
                "ENTITY_NOT_FOUND",
                "One or more published entities not found",
            )
        ontology = get_ontology_registry()
        rows = []
        missing: list[str] = []
        warnings: list[str] = []
        citations: list[str] = []
        for key in args.dimensions:
            groups = [
                [
                    attribute
                    for attribute in entity["attributes"]
                    if attribute["key"] == key
                ]
                for entity in entities
            ]
            metric_id = ontology.metric_for_attribute(
                {"key": key, "display_name": key}
            )
            if metric_id is None:
                row, row_citations, row_missing, row_warnings = _legacy_row(
                    key, entities, groups
                )
            else:
                compared = ontology.compare_attributes(
                    metric_id,
                    list(zip(entities, groups)),
                    field_name=key,
                )
                first_attrs = [group[0] for group in groups if group]
                display_name = (
                    first_attrs[0].get("display_name") if first_attrs else key
                )
                row = {
                    "dimension": key,
                    "display_name": display_name or key,
                    "unit": compared["unit"],
                    "values": compared["cells"],
                }
                row_citations = list(
                    dict.fromkeys(
                        evidence_id
                        for cell in compared["cells"]
                        for evidence_id in cell["evidence_ids"]
                    )
                )
                row_missing = compared["missing"]
                row_warnings = compared["warnings"]
            rows.append(row)
            citations.extend(row_citations)
            missing.extend(row_missing)
            warnings.extend(row_warnings)
        return success(
            "compare_entities",
            {
                "entities": [
                    {"entity_id": entity["entity_id"], "name": entity["name"]}
                    for entity in entities
                ],
                "rows": rows,
            },
            citations,
            missing,
            warnings,
        )
