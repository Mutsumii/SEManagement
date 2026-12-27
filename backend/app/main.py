"""G02 backend entry point. No mock research results."""
from contextlib import asynccontextmanager
import os
import logging
import sqlite3
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from .core.config import load_project_env
from .agent.config import AgentConfig
from .db.database import initialize,connect
from .db.repositories.knowledge import KnowledgeError
from .core.errors import envelope,api_error
from .api.v1 import (
    knowledge,
    evidence,
    admin,
    research,
    recommendation,
    data_sources,
    upgrade_extras,
)
from .services.recommendation import RecommendationError
from .services.ingestion import IngestionError
from .services.relations import RelationError

load_project_env()

@asynccontextmanager
async def lifespan(app):
    initialize()
    yield

app=FastAPI(title="G02 Research API",version="1.0",lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=["http://127.0.0.1:5173","http://localhost:5173"],allow_methods=["GET","POST"],allow_headers=["Content-Type"])

@app.exception_handler(KnowledgeError)
async def handle_knowledge(request:Request,exc:KnowledgeError):
    return api_error(exc.code,str(exc),exc.status)

@app.exception_handler(RecommendationError)
async def handle_recommendation(request:Request,exc:RecommendationError):
    return api_error(exc.code,str(exc),exc.status)

@app.exception_handler(IngestionError)
async def handle_ingestion(request:Request,exc:IngestionError):
    return api_error(exc.code,str(exc),exc.status)

@app.exception_handler(RelationError)
async def handle_relation(request:Request,exc:RelationError):
    return api_error(exc.code,str(exc),exc.status)

@app.exception_handler(RequestValidationError)
async def handle_validation(request:Request,exc:RequestValidationError):
    return api_error("VALIDATION_ERROR","Invalid request",422,[{"path":list(e["loc"]),"message":e["msg"]} for e in exc.errors()])

@app.exception_handler(sqlite3.IntegrityError)
async def handle_integrity(request:Request,exc):
    return api_error("VALIDATION_ERROR","Database constraint violation",422)

@app.exception_handler(sqlite3.Error)
async def handle_db(request:Request,exc):
    logging.exception("Database failure",exc_info=exc)
    return api_error("DATABASE_ERROR","Database operation failed",500)

@app.exception_handler(Exception)
async def handle_internal(request:Request,exc):
    logging.exception("Internal error",exc_info=exc)
    return api_error("INTERNAL_ERROR","Unexpected server error",500)

@app.get("/api/v1/health",operation_id="getHealth")
def health():
    with connect() as conn:
        conn.execute("SELECT 1").fetchone()
    return envelope({"status":"ok","database":"ok","llm_configured":AgentConfig.from_env().llm_configured})

for router in (
    knowledge.router,
    evidence.router,
    admin.router,
    recommendation.router,
    data_sources.router,
    upgrade_extras.router,
    research.router,
):
    app.include_router(router,prefix="/api/v1")
