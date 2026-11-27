"""Semantic rules for Dataset JSON that JSON Schema alone does not enforce."""

from __future__ import annotations


def semantic_errors(dataset: dict) -> list[str]:
    errors: list[str] = []
    entities = dataset.get("entities") or []
    sources = dataset.get("sources") or []
    evidence = dataset.get("evidence") or []

    entity_ids = [item.get("entity_id") for item in entities]
    source_ids = [item.get("source_id") for item in sources]
    evidence_ids = [item.get("evidence_id") for item in evidence]
    attribute_ids: list[str] = []

    for label, values in (
        ("entity_id", entity_ids),
        ("source_id", source_ids),
        ("evidence_id", evidence_ids),
    ):
        present = [value for value in values if value]
        if len(present) != len(set(present)):
            errors.append(f"重复的 {label}")

    entity_set = set(entity_ids)
    source_set = set(source_ids)
    evidence_set = set(evidence_ids)
    attributes: dict[str, dict] = {}

    for entity in entities:
        for attribute in entity.get("attributes") or []:
            attribute_id = attribute.get("attribute_id")
            if attribute_id in attributes:
                errors.append(f"重复的 attribute_id {attribute_id}")
            if attribute_id:
                attribute_ids.append(attribute_id)
                attributes[attribute_id] = attribute
            if attribute.get("entity_id") != entity.get("entity_id"):
                errors.append(f"{attribute_id} 的 entity_id 与所属实体不一致")
            if attribute.get("comparison_key") != attribute.get("key"):
                errors.append(f"{attribute_id} 的 comparison_key 必须等于 key")
            for evidence_id in attribute.get("evidence_ids") or []:
                if evidence_id not in evidence_set:
                    errors.append(f"{attribute_id} 引用了不存在的证据 {evidence_id}")

    for item in evidence:
        evidence_id = item.get("evidence_id")
        if item.get("source_id") not in source_set:
            errors.append(f"{evidence_id} 引用了不存在的来源")
        if item.get("entity_id") not in entity_set:
            errors.append(f"{evidence_id} 引用了不存在的实体")
        attribute_id = item.get("attribute_id")
        if attribute_id is not None and attribute_id not in attributes:
            errors.append(f"{evidence_id} 引用了不存在的属性 {attribute_id}")

    if len(attribute_ids) != len(set(attribute_ids)):
        errors.append("重复的 attribute_id")
    return errors


def unverified_attribute_ids(dataset: dict) -> list[str]:
    found: list[str] = []
    for entity in dataset.get("entities") or []:
        for attribute in entity.get("attributes") or []:
            if not attribute.get("evidence_ids"):
                found.append(str(attribute.get("attribute_id")))
    return found


def import_policy_errors(dataset: dict) -> list[str]:
    """New import samples must not present themselves as already published."""
    errors: list[str] = []
    for entity in dataset.get("entities") or []:
        if entity.get("status") == "published":
            errors.append(
                f"{entity.get('entity_id')} 出现在新导入样本中且 status=published；确认导入不得自动发布"
            )
    return errors
