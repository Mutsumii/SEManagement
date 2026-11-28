#!/usr/bin/env python3
"""Export human-readable source and dataset summaries from the reviewed Dataset."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data" / "seed" / "poc" / "midterm-poc-dataset.json"
SOURCES_MD = ROOT / "docs" / "data" / "source-register.md"
SUMMARY_MD = ROOT / "docs" / "data" / "dataset-summary.md"


def main() -> None:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    sources = {item["source_id"]: item for item in data["sources"]}
    evidence_by_entity: dict[str, list[dict]] = {}
    for item in data["evidence"]:
        evidence_by_entity.setdefault(item["entity_id"], []).append(item)

    rows = [
        "| 实体 ID | 类型 | 名称 | 来源 | 来源类型 | Evidence | Locator |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for entity in data["entities"]:
        for evidence in evidence_by_entity.get(entity["entity_id"], []):
            source = sources[evidence["source_id"]]
            url = source.get("url")
            source_label = f"[{source['title']}]({url})" if url else source["title"]
            rows.append(
                f"| `{entity['entity_id']}` | {entity['entity_type']} | "
                f"{entity['name']} | {source_label} | {source['source_type']} | "
                f"`{evidence['evidence_id']}` | {evidence['locator']} |"
            )
    SOURCES_MD.write_text(
        "# 数据来源登记表\n\n"
        "本文件由 `scripts/export_dataset_docs.py` 从正式 Dataset 生成。"
        "每条记录都指向可追溯的 Source 与 Evidence；官方页面访问时间为 2026-11-28。\n\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )

    type_counts = {
        kind: sum(1 for item in data["entities"] if item["entity_type"] == kind)
        for kind in ("industry", "product", "technology")
    }
    attribute_entities = [
        item for item in data["entities"] if item.get("attributes")
    ]
    SUMMARY_MD.write_text(
        "# Dataset 汇总\n\n"
        f"- 实体：{len(data['entities'])} 条\n"
        f"- 产业：{type_counts['industry']} 条\n"
        f"- 产品：{type_counts['product']} 条\n"
        f"- 技术：{type_counts['technology']} 条\n"
        f"- 来源：{len(data['sources'])} 个\n"
        f"- 证据：{len(data['evidence'])} 条\n"
        f"- 属性：{sum(len(item['attributes']) for item in data['entities'])} 项\n"
        f"- 带比较属性的实体：{', '.join(item['name'] for item in attribute_entities)}\n"
        "- 全部实体初始状态：`pending_review`\n\n"
        "新增产品和技术的属性为空，只表示当前已登记实体及来源，"
        "不表示这些产品具备六项统一比较数据。需要比较时，必须补齐标准属性与属性级证据。\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
