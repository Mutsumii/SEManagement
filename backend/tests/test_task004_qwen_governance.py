"""TASK-004 isolated governance rehearsal for the two Qwen context candidates."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.db.database import connect
from app.main import app
from app.services.maintenance import archive_entities


CONFIG_ENTITY = "product-qwen2.5-7b-instruct-config-context"
CARD_ENTITY = "product-qwen2.5-7b-instruct-card-context"
CONFIG_EVIDENCE = "ev-qwen2.5-qconfig-context"
CARD_EVIDENCE = "ev-qwen2.5-qcard-context"


def _fixture(name: str) -> dict[str, Any]:
    path = _REPO_ROOT / "tests" / "fixtures" / "task004" / name
    return json.loads(path.read_text(encoding="utf-8"))


def _ok_data(response) -> Any:
    body = response.json()
    assert response.status_code == 200, body
    assert body["ok"] is True
    return body["data"]


@pytest.fixture
def isolated_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("G02_DB_PATH", str(tmp_path / "task004-qwen.db"))
    for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "")
    with TestClient(app) as client:
        yield client


def test_qwen_candidates_publish_in_order_and_model_card_withdrawal_keeps_config(
    isolated_client: TestClient,
) -> None:
    dataset = _fixture("qwen_governance_dataset.json")
    mapping = _fixture("qwen_statement_mapping.json")
    assert {record["entity_id"] for record in mapping["records"]} == {
        CONFIG_ENTITY,
        CARD_ENTITY,
    }

    preview = _ok_data(
        isolated_client.post(
            "/api/v1/admin/import/preview",
            json={"dataset": dataset},
        )
    )
    assert preview["valid"] is True
    assert preview["entity_count"] == 2
    assert preview["duplicate_candidates"] == []
    commit = _ok_data(
        isolated_client.post(
            "/api/v1/admin/import/commit",
            json={
                "preview_id": preview["preview_id"],
                "confirmed_by": "task004-review-requester",
            },
        )
    )
    assert commit["created_count"] == 2

    # Imported but unreviewed statements are not publicly retrievable.
    for entity_id in (CONFIG_ENTITY, CARD_ENTITY):
        assert (
            isolated_client.get(
                f"/api/v1/knowledge/entities/{entity_id}"
            ).status_code
            == 404
        )
    for evidence_id in (CONFIG_EVIDENCE, CARD_EVIDENCE):
        assert (
            isolated_client.get(f"/api/v1/evidence/{evidence_id}").status_code
            == 404
        )

    config_publish = _ok_data(
        isolated_client.post(
            f"/api/v1/admin/entities/{CONFIG_ENTITY}/publish",
            json={
                "reviewed_by": "task004-local-reviewer",
                "review_note": "审核 qconfig.context 中文转述、定位与限制",
            },
        )
    )
    assert config_publish["status"] == "published"

    config_entity = _ok_data(
        isolated_client.get(f"/api/v1/knowledge/entities/{CONFIG_ENTITY}")
    )
    config_evidence = _ok_data(
        isolated_client.get(f"/api/v1/evidence/{CONFIG_EVIDENCE}")
    )
    assert isolated_client.get(
        f"/api/v1/knowledge/entities/{CARD_ENTITY}"
    ).status_code == 404
    assert isolated_client.get(f"/api/v1/evidence/{CARD_EVIDENCE}").status_code == 404

    assert "32768" in config_entity["attributes"][0]["value"]
    assert "中文转述（非逐字原文" in config_entity["attributes"][0]["value"]
    assert "也不代表任意服务端部署" in config_entity["attributes"][0]["value"]
    assert config_evidence["locator"] == (
        "config.json · max_position_embeddings, use_sliding_window"
    )
    assert config_evidence["source_version"] == "main · 2026-12-23"
    assert config_evidence["captured_at"] == "2026-12-23T21:23:45+08:00"
    assert config_evidence["source"]["url"] == (
        "https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/config.json"
    )
    assert config_evidence["source"]["accessed_at"] == "2026-12-23T21:23:45+08:00"
    assert "中文转述（非逐字原文" in config_evidence["quote"]
    assert "原站：" in config_evidence["quote"]
    assert "限制：" in config_evidence["quote"]
    assert "131072" not in config_evidence["quote"]

    card_publish = _ok_data(
        isolated_client.post(
            f"/api/v1/admin/entities/{CARD_ENTITY}/publish",
            json={
                "reviewed_by": "task004-local-reviewer",
                "review_note": "审核 qcard.context 条件性长上下文说明与限制",
            },
        )
    )
    assert card_publish["status"] == "published"
    card_evidence = _ok_data(
        isolated_client.get(f"/api/v1/evidence/{CARD_EVIDENCE}")
    )
    assert card_evidence["locator"] == (
        "Introduction · Context Length 与 Processing Long Texts"
    )
    assert card_evidence["source"]["url"] == (
        "https://huggingface.co/Qwen/Qwen2.5-7B-Instruct"
    )
    assert "131072" in card_evidence["quote"]
    assert "当前配置为 32768" in card_evidence["quote"]
    assert "未验证具体服务端是否启用扩展" in card_evidence["quote"]
    assert "不能由此推出当前服务默认支持 131072" in card_evidence["quote"]

    search = _ok_data(
        isolated_client.get(
            "/api/v1/knowledge/entities",
            params={"query": "Qwen2.5-7B-Instruct", "limit": 20},
        )
    )
    assert {item["entity_id"] for item in search["items"]} == {
        CONFIG_ENTITY,
        CARD_ENTITY,
    }

    # The old contract cannot append a new reviewed statement onto the same
    # published entity: revise carries no new Evidence and rejects new facts.
    replacement = copy.deepcopy(config_entity)
    replacement["attributes"].append(
        {
            "attribute_id": "attr-qwen2.5-qcard-context-unsupported",
            "entity_id": CONFIG_ENTITY,
            "key": "model_card_context_conditions",
            "display_name": "模型卡中的长上下文条件陈述",
            "value": "不可无损追加的模型卡上下文条件",
            "normalized_value": None,
            "unit": "token",
            "comparison_key": "model_card_context_conditions",
            "value_type": "string",
            "evidence_ids": [CARD_EVIDENCE],
            "notes": "现有修订接口不携带新的来源与证据对象。",
        }
    )
    rejected_revision = isolated_client.post(
        f"/api/v1/admin/entities/{CONFIG_ENTITY}/revise",
        json={
            "revised_by": "task004-local-reviewer",
            "reason": "记录旧契约无法追加模型卡依据的失败样例",
            "entity": replacement,
        },
    )
    assert rejected_revision.status_code == 422
    assert rejected_revision.json()["error"]["code"] == "VALIDATION_ERROR"
    assert (
        _ok_data(
            isolated_client.get(f"/api/v1/knowledge/entities/{CONFIG_ENTITY}")
        )["version"]
        == 1
    )

    # Withdrawal removes the model-card basis from public retrieval while the
    # independently published configuration statement remains available.
    archived = archive_entities(
        [CARD_ENTITY],
        actor="task004-local-reviewer",
        note="撤回 qcard.context 依据；保留配置字段结论与审计记录",
    )
    assert archived == [CARD_ENTITY]
    assert (
        isolated_client.get(f"/api/v1/knowledge/entities/{CARD_ENTITY}").status_code
        == 404
    )
    assert isolated_client.get(f"/api/v1/evidence/{CARD_EVIDENCE}").status_code == 404

    final_config = _ok_data(
        isolated_client.get(f"/api/v1/knowledge/entities/{CONFIG_ENTITY}")
    )
    final_config_evidence = _ok_data(
        isolated_client.get(f"/api/v1/evidence/{CONFIG_EVIDENCE}")
    )
    assert "32768" in final_config["attributes"][0]["value"]
    assert "32768" in final_config_evidence["quote"]
    assert "131072" not in final_config_evidence["quote"]
    final_search = _ok_data(
        isolated_client.get(
            "/api/v1/knowledge/entities",
            params={"query": "Qwen2.5-7B-Instruct", "limit": 20},
        )
    )
    assert [item["entity_id"] for item in final_search["items"]] == [CONFIG_ENTITY]

    # Archiving hides public reads but keeps the evidence row and review log
    # available for audit.
    with connect() as conn:
        stored_card = conn.execute(
            "SELECT status FROM entities WHERE entity_id=?", (CARD_ENTITY,)
        ).fetchone()
        stored_evidence = conn.execute(
            "SELECT evidence_id FROM evidence WHERE evidence_id=?",
            (CARD_EVIDENCE,),
        ).fetchone()
        card_actions = [
            row["action"]
            for row in conn.execute(
                "SELECT action FROM review_log WHERE entity_id=? ORDER BY id",
                (CARD_ENTITY,),
            )
        ]
    assert stored_card["status"] == "archived"
    assert stored_evidence["evidence_id"] == CARD_EVIDENCE
    assert card_actions == ["import", "publish", "archive"]


def test_qwen_repository_fixtures_record_contract_limitation_explicitly() -> None:
    failure = _fixture("qwen_entity_expansion_failure.json")
    mapping = _fixture("qwen_statement_mapping.json")
    assert failure["observed_error"]["code"] == "VALIDATION_ERROR"
    assert mapping["adaptation"]["mode"] == "two_independent_reviewed_statements"
    assert "不是两个独立模型" in mapping["adaptation"]["entity_semantics"]
    assert "Fact changes require new evidence" in failure["observed_error"]["message"]
