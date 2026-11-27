"""Tests for repository-root .env loading."""

from __future__ import annotations

import os

from app.core.config import load_project_env


def test_load_project_env_does_not_override_process_values(tmp_path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "LLM_BASE_URL=https://example.invalid/v1\n"
        "LLM_API_KEY=local-test-key\n"
        "LLM_MODEL=test-model\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_MODEL", "process-model")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    assert load_project_env(env_path) is True
    assert os.environ["LLM_BASE_URL"] == "https://example.invalid/v1"
    assert os.environ["LLM_API_KEY"] == "local-test-key"
    assert os.environ["LLM_MODEL"] == "process-model"


def test_missing_project_env_is_not_an_error(tmp_path) -> None:
    assert load_project_env(tmp_path / "missing.env") is False
