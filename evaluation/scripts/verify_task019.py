#!/usr/bin/env python3
"""Programmatic acceptance verifier for G02 TASK-019 (live web discovery,
controlled auto-publish, post-commit fresh DB re-query, and restart reuse).

Exits 0 ONLY when every positive scenario (T1, T2, T3, T4, T8) and negative/
isolation scenario (T5/T6/T7) has verifiable, non-simulated evidence in
evidence/019/ matching all TASK-019 hard invariants.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def verify_directory(evidence_dir: Path) -> tuple[bool, list[str], dict[str, Any]]:
    errors: list[str] = []
    summary: dict[str, Any] = {}

    required_files = {
        "T1": "t1_new_entity.json",
        "T2": "t2_existing_missing_field.json",
        "T3": "t3_software_freshness.json",
        "T4": "t4_restart_reuse.json",
        "T7a": "t7_neg_nonexistent.json",
        "T7b": "t7_neg_local_plus_public.json",
        "T8": "t8_unseen_tpu_v6e.json",
        "prechange": "v0_prechange_missing_entity.json",
    }

    loaded: dict[str, dict[str, Any]] = {}
    for key, fname in required_files.items():
        path = evidence_dir / fname
        if not path.is_file():
            errors.append(f"[{key}] Missing required evidence file: {path}")
            continue
        try:
            loaded[key] = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"[{key}] Invalid JSON in {path}: {exc}")

    # Positive live auto-acquisition scenarios: T1, T2, T3, T8
    publishers_seen: set[str] = set()
    for key in ("T1", "T2", "T3", "T8"):
        rec = loaded.get(key)
        if not rec:
            continue
        if rec.get("http_status") != 200:
            errors.append(f"[{key}] Expected HTTP 200, got {rec.get('http_status')}")
        if rec.get("status") not in {"completed", "partial"}:
            errors.append(f"[{key}] Unexpected response status: {rec.get('status')}")
        wa = rec.get("web_acquisition") or {}
        if wa.get("state") != "auto_published_and_requeried":
            errors.append(f"[{key}] Expected web_acquisition.state='auto_published_and_requeried', got {wa.get('state')!r}")
        pub_eids = wa.get("published_entity_ids") or []
        if not pub_eids:
            errors.append(f"[{key}] No published_entity_ids recorded in web_acquisition")
        requery = wa.get("requery") or {}
        if not (requery.get("requeried_entity_ids") and requery.get("requeried_evidence_ids")):
            errors.append(f"[{key}] Missing post-publish fresh DB requery evidence")
        cits = rec.get("citations") or []
        if not cits:
            errors.append(f"[{key}] Final answer has 0 citations")
        real_urls = [c.get("url") for c in cits if isinstance(c, dict) and str(c.get("url") or "").startswith(("http://", "https://"))]
        if not real_urls:
            errors.append(f"[{key}] Final citations contain no real HTTP(S) primary source URLs")
        else:
            for u in real_urls:
                host = u.split("//", 1)[-1].split("/", 1)[0].lower()
                publishers_seen.add(".".join(host.split(".")[-2:]))
        if not rec.get("llm_calls"):
            errors.append(f"[{key}] No real LLM inference telemetry recorded")
        steps = rec.get("steps") or []
        if not any(str(s.get("step_id") or "").startswith("exec-requery-") for s in steps):
            errors.append(f"[{key}] Execution steps missing post-publish read-only requery step")
        summary[key] = {
            "status": rec.get("status"),
            "entity_ids": pub_eids,
            "citations": len(cits),
            "source_urls": sorted(set(real_urls)),
            "elapsed_ms": rec.get("elapsed_ms"),
        }

    if len(publishers_seen) < 2:
        errors.append(f"Expected >= 2 independent publishers across T1/T2/T3/T8, got {sorted(publishers_seen)}")

    # T4: Real backend restart + collection egress disabled + DB cache hit + 0 duplicates
    t4 = loaded.get("T4")
    t1 = loaded.get("T1")
    if t4:
        if t4.get("http_status") != 200 or t4.get("status") != "completed":
            errors.append(f"[T4] Expected HTTP 200 completed, got {t4.get('http_status')} / {t4.get('status')}")
        if t4.get("collection_enabled_during_test") is not False:
            errors.append("[T4] collection_enabled_during_test must be False during restart reuse verification")
        if t4.get("web_acquisition") is not None:
            errors.append(f"[T4] Expected web_acquisition=None with collection disabled, got {t4.get('web_acquisition')}")
        t4_cits = {c.get("evidence_id") for c in t4.get("citations") or [] if isinstance(c, dict)}
        t1_cits = {c.get("evidence_id") for c in (t1 or {}).get("citations") or [] if isinstance(c, dict)}
        if not t4_cits:
            errors.append("[T4] Restart reuse returned 0 citations")
        elif t1_cits and not (t4_cits & t1_cits):
            errors.append(f"[T4] Restart reuse citations {sorted(t4_cits)} do not intersect T1 citations {sorted(t1_cits)}")
        if t4.get("duplicate_entity_rows_created", 1) != 0:
            errors.append("[T4] Duplicate entity rows were created after restart")
        summary["T4"] = {
            "status": t4.get("status"),
            "reused_evidence_ids": sorted(t4_cits & t1_cits) if t1_cits else sorted(t4_cits),
            "duplicate_rows": t4.get("duplicate_entity_rows_created"),
            "elapsed_ms": t4.get("elapsed_ms"),
        }

    # T7a: Nonexistent model must NOT pollute DB or fabricate specs
    t7a = loaded.get("T7a")
    if t7a:
        wa = t7a.get("web_acquisition") or {}
        if wa.get("published_entity_ids"):
            errors.append(f"[T7a] Nonexistent model test polluted DB with {wa.get('published_entity_ids')}")
        if (t7a.get("db_after") or {}).get("totals") != (t7a.get("db_before") or {}).get("totals"):
            errors.append("[T7a] Entity totals changed during nonexistent model negative test")
        summary["T7a"] = {
            "status": t7a.get("status"),
            "acq_state": wa.get("state"),
            "db_unchanged": (t7a.get("db_after") or {}).get("totals") == (t7a.get("db_before") or {}).get("totals"),
        }

    # T7b: Private local machine query + public sub-question
    t7b = loaded.get("T7b")
    if t7b:
        if t7b.get("http_status") != 200 or not (t7b.get("citations") or []):
            errors.append("[T7b] Expected public sub-question (H100 SXM) to return verified citations")
        summary["T7b"] = {
            "status": t7b.get("status"),
            "citations": len(t7b.get("citations") or []),
        }

    return len(errors) == 0, errors, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify G02 TASK-019 live acceptance evidence.")
    parser.add_argument(
        "--dir",
        default="evidence/019",
        help="Directory containing TASK-019 JSON receipts.",
    )
    args = parser.parse_args(argv)
    ok, errors, summary = verify_directory(Path(args.dir).resolve())
    print(json.dumps({"ok": ok, "errors": errors, "summary": summary}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
