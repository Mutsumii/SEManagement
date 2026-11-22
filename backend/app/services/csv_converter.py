"""Offline converter for Member 5's frozen CSV format (record_type,data)."""
from __future__ import annotations
import argparse
import csv
import io
import json
from pathlib import Path
from ..db.repositories.knowledge import validate_dataset

class DatasetCSVError(ValueError):
    pass

def parse_dataset_csv(text: str) -> dict:
    result = {"dataset_version": "1.0", "entities": [], "sources": [], "evidence": []}
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    if reader.fieldnames is None or not {"record_type", "data"}.issubset(reader.fieldnames):
        raise DatasetCSVError("CSV must have record_type and data headers")
    keys = {"entity": "entities", "source": "sources", "evidence": "evidence"}
    for line, row in enumerate(reader, 2):
        if None in row:
            raise DatasetCSVError(f"CSV record {line} has unexpected extra columns")
        kind = (row.get("record_type") or "").strip()
        if kind not in keys:
            raise DatasetCSVError(f"CSV record {line}: unknown record_type {kind!r}")
        try:
            obj = json.loads(row.get("data") or "")
        except json.JSONDecodeError as exc:
            raise DatasetCSVError(f"CSV record {line}: invalid JSON: {exc}") from exc
        if not isinstance(obj, dict):
            raise DatasetCSVError(f"CSV record {line}: data must be a JSON object")
        result[keys[kind]].append(obj)
    errors = validate_dataset(result)
    if errors:
        raise DatasetCSVError("Dataset validation failed: " + json.dumps(errors, ensure_ascii=False))
    return result

def convert_file(source: str | Path, destination: str | Path) -> dict:
    data = parse_dataset_csv(Path(source).read_text(encoding="utf-8-sig"))
    Path(destination).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Convert record_type,data CSV to frozen Dataset JSON (offline, no DB writes)")
    p.add_argument("source", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    dataset = convert_file(args.source, args.destination)
    print("Converted:", len(dataset["entities"]), "entities,", len(dataset["sources"]), "sources,", len(dataset["evidence"]), "evidence")
