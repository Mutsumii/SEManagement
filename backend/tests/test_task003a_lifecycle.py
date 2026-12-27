"""TASK-003A session lifecycle and late-response counterexamples."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.database import connect
from app.main import app
from app.services.research_history import SESSION_COOKIE


def _base_response(query: str, *, recommendation: bool = False) -> dict[str, Any]:
    body: dict[str, Any] = {
        "task_id": "task_lifecycle",
        "status": "completed",
        "query": query,
        "summary": "lifecycle probe",
        "plan": [],
        "steps": [],
        "sections": [],
        "comparison": {"columns": [], "rows": []},
        "citations": [],
        "missing_information": [],
        "warnings": [],
        "error": None,
        "result_ref": None,
        "recommendation": None,
    }
    if recommendation:
        body["recommendation"] = {
            "status": "no_match",
            "target_entity_type": "product",
            "normalized_requirements": {
                "goal": "lifecycle probe",
                "hard_constraints": [],
                "soft_preferences": [],
                "unknowns": [],
            },
            "ranking_method": "none",
            "candidates": [],
            "excluded_candidates": [],
            "explanation": "probe",
            "evidence_ids": [],
        }
    return body


class _QuickAgent:
    def run(self, body: dict[str, Any], *, verified_history=None):
        return _base_response(body["query"])


class _BlockingAgent:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def run(self, body: dict[str, Any], *, verified_history=None):
        self.started.set()
        if not self.release.wait(timeout=5):
            raise AssertionError("blocking agent was not released")
        return _base_response(body["query"], recommendation=True)


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "task003a.db"))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    with TestClient(app) as client:
        try:
            yield client
        finally:
            if hasattr(app.state, "research_service"):
                del app.state.research_service


def test_late_recommendation_response_cannot_rebind_after_session_reset(
    isolated_client,
):
    app.state.research_service = _QuickAgent()
    seed = isolated_client.post(
        "/api/v1/research/run",
        json={"query": "先建立一个研究会话", "conversation_history": []},
    )
    assert seed.status_code == 200
    token = isolated_client.cookies.get(SESSION_COOKIE)
    assert token
    with connect(write=True) as conn:
        conn.execute(
            "INSERT INTO recommendation_tasks(task_id,session_id,query,response,created_at) "
            "VALUES (?,?,?,?,?)",
            ("task_survives_reset", "client-rec-session", "q", "{}", "2026-12-23T00:00:00Z"),
        )
        conn.execute(
            "INSERT INTO session_preferences(session_id,preferences,source,confirmed,updated_at) "
            "VALUES (?,?,?,?,?)",
            ("client-rec-session", "{}", "explicit_user_input", 1, "2026-12-23T00:00:00Z"),
        )

    blocking = _BlockingAgent()
    app.state.research_service = blocking
    with TestClient(app) as old_client, TestClient(app) as reset_client:
        old_client.cookies.set(SESSION_COOKIE, token, path="/api/v1")
        reset_client.cookies.set(SESSION_COOKIE, token, path="/api/v1")
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                old_client.post,
                "/api/v1/research/run",
                json={"query": "延迟返回的推荐", "conversation_history": []},
            )
            assert blocking.started.wait(timeout=3)
            reset = reset_client.post("/api/v1/research/session/reset")
            assert reset.status_code == 200
            blocking.release.set()
            stale_response = future.result(timeout=10)

    assert stale_response.status_code == 200
    stale_body = stale_response.json()
    assert stale_body["result_ref"] is None
    with connect() as conn:
        session_count = conn.execute(
            "SELECT COUNT(*) FROM research_sessions"
        ).fetchone()[0]
        binding_count = conn.execute(
            "SELECT COUNT(*) FROM research_result_bindings"
        ).fetchone()[0]
    assert session_count == 0
    assert binding_count == 0
    with connect() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM recommendation_tasks WHERE task_id='task_survives_reset'"
        ).fetchone()[0] == 1
        assert conn.execute(
            "SELECT COUNT(*) FROM session_preferences WHERE session_id='client-rec-session'"
        ).fetchone()[0] == 1
