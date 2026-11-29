#!/usr/bin/env python3
"""Add the v1.1 intelligent-upgrade API surface to the static OpenAPI contract."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPENAPI = ROOT / "contracts" / "openapi.json"


def envelope(schema: dict) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["ok", "data", "request_id"],
        "properties": {
            "ok": {"const": True},
            "data": schema,
            "request_id": {"type": "string"},
        },
    }


def main() -> None:
    document = json.loads(OPENAPI.read_text(encoding="utf-8"))
    error_response = {"$ref": "#/components/responses/ApiError"}
    document["paths"].update(
        {
            "/api/v1/recommendations/run": {
                "post": {
                    "operationId": "runRecommendation",
                    "summary": "运行需求导向推荐",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["query"],
                                    "properties": {
                                        "query": {"type": "string"},
                                        "recommendation_context": {
                                            "type": "object"
                                        },
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "AgentResponse 增量推荐结果",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "$ref": "./agent-response.schema.json"
                                    }
                                }
                            },
                        },
                        "422": error_response,
                        "500": error_response,
                    },
                }
            },
            "/api/v1/research/feedback": {
                "post": {
                    "operationId": "submitRecommendationFeedback",
                    "summary": "保存会话级接受/拒绝反馈",
                    "responses": {
                        "200": {"description": "反馈已保存"},
                        "404": error_response,
                        "422": error_response,
                    },
                }
            },
            "/api/v1/research/session-preferences/{session_id}": {
                "get": {
                    "operationId": "getSessionPreferences",
                    "summary": "查询会话偏好",
                    "parameters": [
                        {
                            "name": "session_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "会话偏好"},
                        "404": error_response,
                    },
                }
            },
            "/api/v1/admin/data-sources": {
                "get": {
                    "operationId": "listDataSourceWatches",
                    "summary": "查询已登记数据源",
                    "responses": {"200": {"description": "数据源列表"}},
                },
                "post": {
                    "operationId": "upsertDataSourceWatch",
                    "summary": "登记或更新数据源",
                    "responses": {
                        "200": {"description": "数据源"},
                        "422": error_response,
                    },
                },
            },
            "/api/v1/admin/data-sources/{watch_id}/sync": {
                "post": {
                    "operationId": "syncDataSourceWatch",
                    "summary": "手动同步一个受控数据源",
                    "parameters": [
                        {
                            "name": "watch_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "IngestionRun"},
                        "404": error_response,
                    },
                }
            },
            "/api/v1/admin/ingestion-runs": {
                "get": {
                    "operationId": "listIngestionRuns",
                    "summary": "查询同步历史",
                    "responses": {"200": {"description": "同步运行列表"}},
                }
            },
            "/api/v1/admin/ingestion-runs/{run_id}": {
                "get": {
                    "operationId": "getIngestionRun",
                    "summary": "查询单次同步结果",
                    "parameters": [
                        {
                            "name": "run_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "IngestionRun"},
                        "404": error_response,
                    },
                }
            },
            "/api/v1/admin/knowledge-candidates": {
                "get": {
                    "operationId": "listKnowledgeCandidates",
                    "summary": "查询知识候选",
                    "responses": {"200": {"description": "候选列表"}},
                }
            },
            "/api/v1/admin/knowledge-candidates/{candidate_id}": {
                "get": {
                    "operationId": "getKnowledgeCandidate",
                    "summary": "查看知识候选和原文证据",
                    "parameters": [
                        {
                            "name": "candidate_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "KnowledgeCandidate"},
                        "404": error_response,
                    },
                }
            },
            "/api/v1/admin/knowledge-candidates/{candidate_id}/accept": {
                "post": {
                    "operationId": "acceptKnowledgeCandidate",
                    "summary": "接受候选为待审核知识",
                    "parameters": [
                        {
                            "name": "candidate_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "待审核实体"},
                        "404": error_response,
                        "409": error_response,
                    },
                }
            },
            "/api/v1/admin/knowledge-candidates/{candidate_id}/reject": {
                "post": {
                    "operationId": "rejectKnowledgeCandidate",
                    "summary": "拒绝知识候选",
                    "parameters": [
                        {
                            "name": "candidate_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "拒绝结果"},
                        "404": error_response,
                        "409": error_response,
                    },
                }
            },
            "/api/v1/knowledge/entities/{entity_id}/relations": {
                "get": {
                    "operationId": "listEntityRelations",
                    "summary": "查询已发布实体关系",
                    "parameters": [
                        {
                            "name": "entity_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {"200": {"description": "已发布关系列表"}},
                }
            },
            "/api/v1/admin/relations": {
                "get": {
                    "operationId": "listRelations",
                    "summary": "查询关系审核状态",
                    "responses": {"200": {"description": "关系列表"}},
                },
                "post": {
                    "operationId": "createRelation",
                    "summary": "创建待审核关系",
                    "responses": {
                        "200": {"description": "关系"},
                        "404": error_response,
                        "422": error_response,
                    },
                },
            },
            "/api/v1/admin/relations/{relation_id}/publish": {
                "post": {
                    "operationId": "publishRelation",
                    "summary": "人工发布关系",
                    "parameters": [
                        {
                            "name": "relation_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {"description": "已发布关系"},
                        "404": error_response,
                        "409": error_response,
                    },
                }
            },
            "/api/v1/knowledge/chunks": {
                "get": {
                    "operationId": "searchDocumentChunks",
                    "summary": "检索已批准文档片段",
                    "parameters": [
                        {
                            "name": "query",
                            "in": "query",
                            "required": True,
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "limit",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "integer", "minimum": 1, "maximum": 50},
                        },
                    ],
                    "responses": {"200": {"description": "文档片段列表"}},
                }
            },
        }
    )
    OPENAPI.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
