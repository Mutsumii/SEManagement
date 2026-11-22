from .contracts import GetEvidenceInput, ToolResult, success
from ..db.database import connect
from ..db.repositories import knowledge as repo

def get_evidence(args: GetEvidenceInput) -> ToolResult:
    with connect() as conn:
        items=[repo.evidence(conn,i) for i in args.evidence_ids]
        missing=[i for i,v in zip(args.evidence_ids,items) if v is None]
        found=[v for v in items if v is not None]
        warnings=["Some evidence IDs were unavailable"] if missing else []
        versions={}
        for v in found:
            versions.setdefault(v["source_id"],set()).add(v["source_version"] or v["source"]["source_version"])
        if any(len(v)>1 for v in versions.values()):
            warnings.append("Evidence includes different source versions; retain and review differences")
        return success("get_evidence",{"items":found},[v["evidence_id"] for v in found],missing,warnings)
