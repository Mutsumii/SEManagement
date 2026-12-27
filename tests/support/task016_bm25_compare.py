"""Fair entity-ranking comparison: G02 search_knowledge vs rank_bm25 BM25Okapi."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import tempfile
import time
import unicodedata
from importlib import metadata
from pathlib import Path
from typing import Any

import jieba
from rank_bm25 import BM25Okapi

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.agent.registry import build_default_registry
from app.db.database import initialize


_TOKEN_RE = re.compile(r"[0-9a-z]+|[\u3400-\u9fff]+")


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text or "")).casefold()


def _tokens(text: str) -> list[str]:
    normalized = _normalize(text)
    return [
        token
        for token in jieba.lcut_for_search(normalized)
        if token.strip() and _TOKEN_RE.search(token)
    ]


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * percentile) - 1))
    return ordered[index]


def _snapshot_copy(source: Path, target: Path) -> None:
    with sqlite3.connect(source.as_posix()) as source_conn, sqlite3.connect(
        target.as_posix()
    ) as target_conn:
        source_conn.backup(target_conn)


def _corpus(db_path: Path) -> list[dict[str, Any]]:
    connection = sqlite3.connect(
        f"file:{db_path.as_posix()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    rows = []
    for row in connection.execute(
        """SELECT p.entity_id,p.payload
           FROM published_snapshots p
           JOIN entities e ON e.entity_id=p.entity_id
           WHERE e.status='published'
           ORDER BY p.entity_id"""
    ):
        entity = json.loads(row["payload"])
        visible_text = " ".join(
            str(item or "")
            for item in [
                entity.get("name"),
                entity.get("normalized_name"),
                " ".join(entity.get("aliases") or []),
                entity.get("category"),
                entity.get("description"),
                entity.get("entity_type"),
            ]
        )
        rows.append(
            {
                "entity_id": str(row["entity_id"]),
                "entity_type": entity.get("entity_type"),
                "name": entity.get("name"),
                "visible_text": visible_text,
            }
        )
    connection.close()
    return rows


def _g02_top5(query: str) -> list[str]:
    registry = build_default_registry(use_mock=False, max_calls=8)
    result = registry.call(
        "search_knowledge",
        {"query": query, "limit": 5},
    )
    if not result.ok:
        raise RuntimeError(
            f"G02 search failed: {(result.error.model_dump() if result.error else None)}"
        )
    return [
        str(item["entity_id"])
        for item in (result.data or {}).get("items") or []
    ][:5]


def _bm25_top5(
    query: str,
    corpus: list[dict[str, Any]],
    index: BM25Okapi,
) -> list[str]:
    scores = index.get_scores(_tokens(query))
    ranked = sorted(
        zip(scores, (item["entity_id"] for item in corpus)),
        key=lambda item: (-float(item[0]), item[1]),
    )
    return [entity_id for score, entity_id in ranked[:5] if score > 0]


def run_benchmark(
    *,
    snapshot: Path,
    query_path: Path,
    repeats: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    query_payload = json.loads(query_path.read_text(encoding="utf-8"))
    queries = query_payload["queries"]
    with tempfile.TemporaryDirectory(
        prefix=".task016-bm25-",
        dir=ROOT,
    ) as temp:
        db_copy = Path(temp) / "snapshot.db"
        _snapshot_copy(snapshot, db_copy)
        initialize(db_copy)
        os.environ["G02_DB_PATH"] = str(db_copy)
        corpus = _corpus(db_copy)
        tokenized_corpus = [_tokens(item["visible_text"]) for item in corpus]
        index_started = time.perf_counter()
        index = BM25Okapi(
            tokenized_corpus,
            k1=1.5,
            b=0.75,
        )
        index_build_ms = (time.perf_counter() - index_started) * 1000

        forms = ("original", "rewrite")
        rank_cache: dict[tuple[str, str, str], list[str]] = {}
        latencies: dict[tuple[str, str, str], list[float]] = {}

        # Warmup outside reported values.
        for query in queries:
            for form in forms:
                text = query[form]
                _g02_top5(text)
                _bm25_top5(text, corpus, index)

        for repeat_index in range(repeats):
            for query in queries:
                task_id = query["task_id"]
                for form in forms:
                    text = query[form]
                    order = (
                        ("g02", "bm25")
                        if repeat_index % 2 == 0
                        else ("bm25", "g02")
                    )
                    for system in order:
                        started = time.perf_counter()
                        if system == "g02":
                            ranked = _g02_top5(text)
                        else:
                            ranked = _bm25_top5(text, corpus, index)
                        elapsed_ms = (time.perf_counter() - started) * 1000
                        key = (task_id, form, system)
                        latencies.setdefault(key, []).append(elapsed_ms)
                        rank_cache.setdefault(key, ranked)

        rows: list[dict[str, Any]] = []
        for query in queries:
            task_id = query["task_id"]
            targets = list(query.get("target_entity_ids") or [])
            for form in forms:
                for system in ("g02", "bm25"):
                    key = (task_id, form, system)
                    top5 = rank_cache[key]
                    elapsed = latencies[key]
                    if query["eligible_for_recall"] and targets:
                        hits = len(set(top5) & set(targets))
                        recall = hits / len(targets)
                        all_top3 = set(targets).issubset(set(top5[:3]))
                        all_top5 = set(targets).issubset(set(top5))
                    else:
                        hits = None
                        recall = None
                        all_top3 = None
                        all_top5 = None
                    rows.append(
                        {
                            "task_id": task_id,
                            "eligibility": (
                                "included"
                                if query["eligible_for_recall"]
                                else "excluded"
                            ),
                            "exclusion_reason": (
                                ""
                                if query["eligible_for_recall"]
                                else query["inclusion_reason"]
                            ),
                            "query_form": form,
                            "system": system,
                            "query": query[form],
                            "target_entity_ids": ";".join(targets),
                            "top5_entity_ids": ";".join(top5),
                            "hits": "" if hits is None else hits,
                            "recall_at5": (
                                "" if recall is None else f"{recall:.6f}"
                            ),
                            "all_targets_top3": (
                                ""
                                if all_top3 is None
                                else str(all_top3).lower()
                            ),
                            "all_targets_top5": (
                                ""
                                if all_top5 is None
                                else str(all_top5).lower()
                            ),
                            "repeats": len(elapsed),
                            "p50_ms": round(statistics.median(elapsed), 4),
                            "p95_ms": round(_percentile(elapsed, 0.95), 4),
                        }
                    )

        eligible_rows = [
            row
            for row in rows
            if row["eligibility"] == "included"
        ]
        summary: dict[str, Any] = {
            "system": "G02 search_knowledge vs rank_bm25.BM25Okapi",
            "versions": {
                "rank-bm25": metadata.version("rank-bm25"),
                "jieba": metadata.version("jieba"),
                "numpy": metadata.version("numpy"),
            },
            "sources": {
                "rank_bm25": "https://pypi.org/project/rank-bm25/0.2.2/",
                "implementation": (
                    "rank_bm25 0.2.2 BM25Okapi(k1=1.5,b=0.75); "
                    "no same-name reimplementation"
                ),
            },
            "snapshot": {
                "path": snapshot.as_posix(),
                "sha256": _sha(snapshot),
                "published_entities": len(corpus),
            },
            "query_set": {
                "path": query_path.as_posix(),
                "sha256": _sha(query_path),
                "all_tasks": len(queries),
                "included_for_recall": sum(
                    bool(item["eligible_for_recall"]) for item in queries
                ),
                "excluded": sum(
                    not item["eligible_for_recall"] for item in queries
                ),
            },
            "scope": {
                "granularity": "entity",
                "visible_fields": (
                    "name, normalized_name, aliases, category, description, entity_type"
                ),
                "http_included": False,
                "g02_index_build_ms": None,
                "g02_index_note": (
                    "search_knowledge scans current published entities; "
                    "there is no separate persistent retrieval index"
                ),
                "bm25_index_build_ms": round(index_build_ms, 4),
            },
            "macro": {},
            "per_query_rows": len(rows),
        }
        for form in forms:
            for system in ("g02", "bm25"):
                subset = [
                    row
                    for row in eligible_rows
                    if row["query_form"] == form and row["system"] == system
                ]
                recalls = [float(row["recall_at5"]) for row in subset]
                all_latency = [
                    elapsed
                    for query in queries
                    for elapsed in latencies[(query["task_id"], form, system)]
                ]
                summary["macro"][f"{form}_{system}"] = {
                    "eligible_tasks": len(subset),
                    "macro_recall_at5": (
                        round(statistics.mean(recalls), 6)
                        if recalls
                        else None
                    ),
                    "all_targets_top3_tasks": sum(
                        row["all_targets_top3"] == "true" for row in subset
                    ),
                    "all_targets_top5_tasks": sum(
                        row["all_targets_top5"] == "true" for row in subset
                    ),
                    "latency_samples_all_24": len(all_latency),
                    "latency_p50_ms": round(
                        statistics.median(all_latency), 4
                    ),
                    "latency_p95_ms": round(
                        _percentile(all_latency, 0.95), 4
                    ),
                    "failures": 0,
                }
        return summary, rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--queries", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-tsv", required=True)
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args()
    summary, rows = run_benchmark(
        snapshot=Path(args.snapshot).resolve(),
        query_path=Path(args.queries).resolve(),
        repeats=args.repeats,
    )
    json_path = Path(args.output_json).resolve()
    tsv_path = Path(args.output_tsv).resolve()
    json_path.parent.mkdir(parents=True, exist_ok=True)
    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with tsv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(rows[0]),
            delimiter="\t",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)
    print(
        json.dumps(
            {
                "json": str(json_path),
                "tsv": str(tsv_path),
                "rows": len(rows),
                "macro": summary["macro"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
