from fastapi import APIRouter
from ...db.database import connect
from ...db.repositories import knowledge as repo
from ...core.errors import envelope

router=APIRouter()
@router.get("/evidence/{evidence_id}",operation_id="getEvidence")
def get_evidence(evidence_id:str):
    with connect() as conn:
        v=repo.evidence(conn,evidence_id)
    if v is None:
        raise repo.KnowledgeError("EVIDENCE_NOT_FOUND","Published evidence not found",404)
    return envelope(v)
