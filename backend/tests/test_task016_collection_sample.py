"""TASK-016 distributable collector sample and closed-by-default probes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.db.database import initialize
from app.services import ingestion
from app.services.collector_config import build_deployment_collector_factory


ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CONFIG = ROOT / "examples" / "task016" / "collector.config.example.json"
SAMPLE_SOURCE = ROOT / "examples" / "task016" / "sample-source.html"


def test_distributable_collector_sample_is_synthetic_and_default_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "sample.db"
    monkeypatch.setenv("G02_DB_PATH", str(db_path))
    monkeypatch.delenv("RESEARCH_COLLECTION_ENABLED", raising=False)
    monkeypatch.delenv("RESEARCH_COLLECTION_CONFIG", raising=False)
    initialize(db_path)

    assert "TASK016_SYNTHETIC_SOURCE_MARKER" in SAMPLE_SOURCE.read_text(
        encoding="utf-8"
    )
    assert "not a real product" in SAMPLE_SOURCE.read_text(encoding="utf-8")
    config = json.loads(SAMPLE_CONFIG.read_text(encoding="utf-8"))
    assert config["offline_files"]["task016-local-sample"] == (
        "../examples/task016/sample-source.html"
    )
    assert build_deployment_collector_factory() is None

    ingestion.upsert_watch(
        {
            "watch_id": "task016-local-sample",
            "name": "G02 Synthetic Collector Sample",
            "source_type": "manual_upload",
            "access_mode": "manual",
            "enabled": True,
            "candidate_entity_type": "product",
        }
    )
    monkeypatch.chdir(_BACKEND_ROOT)
    monkeypatch.setenv("RESEARCH_COLLECTION_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_COLLECTION_CONFIG", str(SAMPLE_CONFIG))
    assert callable(build_deployment_collector_factory())

    monkeypatch.setenv("RESEARCH_COLLECTION_ENABLED", "false")
    assert build_deployment_collector_factory() is None

    unregistered = tmp_path / "unregistered.json"
    unregistered.write_text(
        json.dumps(
            {
                **config,
                "allowed_source_refs": ["not-registered"],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("RESEARCH_COLLECTION_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_COLLECTION_CONFIG", str(unregistered))
    assert build_deployment_collector_factory() is None
