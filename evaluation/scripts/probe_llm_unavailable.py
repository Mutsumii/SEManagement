#!/usr/bin/env python3
"""Record the D-06 behavior against an in-process API with no LLM configuration."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BACKEND_ROOT = ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient

from tests.support.tasks import agent_request_for, load_tasks
from tests.support.paths import RESULTS_DIR


def main() -> int:
    task = next(item for item in load_tasks() if item["case_id"] == "D-06")
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        os.environ[key] = ""
    with TemporaryDirectory() as tmp:
        os.environ["G02_DB_PATH"] = str(Path(tmp) / "llm-unavailable.db")
        from app.main import app

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/research/run", json=agent_request_for(task)
            )
            body = response.json()
            passed = (
                response.status_code == 200
                and body.get("status") == "failed"
                and (body.get("error") or {}).get("code") == "LLM_UNAVAILABLE"
                and body.get("steps") == []
            )
            payload = {
                "generated_at": datetime.now(timezone.utc).isoformat().replace(
                    "+00:00", "Z"
                ),
                "tasks": [
                    {
                        "case_id": "D-06",
                        "status": "PASS" if passed else "FAIL",
                        "http_status": response.status_code,
                        "errors": [] if passed else ["未返回预期 LLM_UNAVAILABLE"],
                        "body": body,
                    }
                ],
            }
    output = RESULTS_DIR / "llm-unavailable.json"
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(output), "status": payload["tasks"][0]["status"]}))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
