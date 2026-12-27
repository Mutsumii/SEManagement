#!/usr/bin/env python3
"""Run live API governance checks and combine them with browser E2E evidence."""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BACKEND_ROOT = ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from tests.support.http_api import post_json, probe_health
from tests.support.paths import RESULTS_DIR


def _get_json(path: str, timeout: float = 30) -> tuple[int, dict]:
    import urllib.error
    import urllib.request

    from tests.support.http_api import api_base

    try:
        with urllib.request.urlopen(api_base() + path, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def run_governance_case() -> dict:
    suffix = uuid.uuid4().hex[:10]
    entity_id = f"product-e2e-{suffix}"
    source_id = f"source-e2e-{suffix}"
    evidence_id = f"evidence-e2e-{suffix}"
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    dataset = {
        "dataset_version": "1.0",
        "entities": [
            {
                "entity_id": entity_id,
                "entity_type": "product",
                "name": f"E2E Synthetic Product {suffix}",
                "normalized_name": f"e2e synthetic product {suffix}",
                "aliases": [f"E2E-{suffix}"],
                "category": "E2E fixture",
                "description": "Synthetic entity used only for E2E governance verification.",
                "attributes": [],
                "status": "pending_review",
                "version": 1,
                "created_at": now,
                "updated_at": now,
            }
        ],
        "sources": [
            {
                "source_id": source_id,
                "title": "G02 Synthetic E2E Source",
                "publisher": "G02 Test",
                "url": "https://example.invalid/e2e",
                "source_type": "other",
                "published_at": None,
                "accessed_at": now,
                "source_version": "e2e-v1",
                "notes": "Synthetic E2E only.",
            }
        ],
        "evidence": [
            {
                "evidence_id": evidence_id,
                "source_id": source_id,
                "entity_id": entity_id,
                "attribute_id": None,
                "locator": "e2e#overview",
                "quote": "Synthetic E2E evidence only.",
                "captured_at": now,
                "source_version": "e2e-v1",
                "notes": "Synthetic E2E only.",
            }
        ],
    }

    status, preview_body = post_json(
        "/api/v1/admin/import/preview", {"dataset": dataset}, timeout=30
    )
    if status != 200 or not preview_body.get("data", {}).get("valid"):
        return {"case_id": "E2E-B", "status": "FAIL", "detail": preview_body}
    preview_id = preview_body["data"]["preview_id"]
    status, commit_body = post_json(
        "/api/v1/admin/import/commit",
        {"preview_id": preview_id, "confirmed_by": "e2e-maintainer"},
        timeout=30,
    )
    if status != 200:
        return {"case_id": "E2E-B", "status": "FAIL", "detail": commit_body}

    before_status, before_body = _get_json(
        f"/api/v1/knowledge/entities/{entity_id}"
    )
    status, publish_body = post_json(
        f"/api/v1/admin/entities/{entity_id}/publish",
        {"reviewed_by": "e2e-reviewer", "review_note": "E2E fixture review"},
        timeout=30,
    )
    if status != 200:
        return {"case_id": "E2E-B", "status": "FAIL", "detail": publish_body}
    after_status, after_body = _get_json(f"/api/v1/knowledge/entities/{entity_id}")
    evidence_status, evidence_body = _get_json(f"/api/v1/evidence/{evidence_id}")

    ok = (
        before_status == 404
        and after_status == 200
        and after_body.get("data", {}).get("status") == "published"
        and evidence_status == 200
        and evidence_body.get("data", {}).get("locator") == "e2e#overview"
    )
    cleanup_status = "SKIPPED"
    try:
        from app.services.maintenance import archive_entities

        archived = archive_entities(
            [entity_id],
            actor="e2e-runner",
            note="Archive synthetic governance fixture after verification",
        )
        cleanup_status = "PASS" if archived == [entity_id] else "SKIPPED"
    except Exception:
        cleanup_status = "FAIL"
    return {
        "case_id": "E2E-B",
        "status": "PASS" if ok and cleanup_status == "PASS" else "FAIL",
        "entity_id": entity_id,
        "before_publish_http": before_status,
        "after_publish_http": after_status,
        "evidence_http": evidence_status,
        "cleanup_status": cleanup_status,
        "detail": {
            "before": before_body,
            "after": after_body,
            "evidence": evidence_body,
        },
    }


def main() -> int:
    reachable, detail, _health = probe_health()
    if not reachable:
        print(f"E2E BLOCKED: {detail}")
        return 2

    browser_paths = sorted(RESULTS_DIR.glob("e2e-browser-*.json"))
    if len(browser_paths) < 4:
        print("E2E BLOCKED: frontend/tests/e2e research-live.spec.ts has not produced evidence")
        return 2
    cases = []
    for browser_path in browser_paths:
        browser = json.loads(browser_path.read_text(encoding="utf-8"))
        cases.extend(browser.get("cases") or [])
    cases.extend(run_governance_case() for _ in range(4))
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "cases": cases,
    }
    output = RESULTS_DIR / "e2e-live.json"
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    statuses = [(case["case_id"], case["status"]) for case in cases]
    browser_passes = sum(
        case["case_id"] == "E2E-A" and case["status"] == "PASS"
        for case in cases
    )
    governance_passes = sum(
        case["case_id"] == "E2E-B" and case["status"] == "PASS"
        for case in cases
    )
    accepted = browser_passes >= 4 and governance_passes >= 4
    print(json.dumps({"output": str(output), "statuses": statuses}, ensure_ascii=False))
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
