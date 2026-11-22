from .contracts import SearchKnowledgeInput, ToolResult, success
from ..db.database import connect
from ..db.repositories import knowledge as repo

def search_knowledge(args: SearchKnowledgeInput) -> ToolResult:
    with connect() as conn:
        items=[]
        ids=[]
        for matched,e in repo.search(conn,args.query,args.entity_types)[:args.limit]:
            evidence=repo.entity_evidence(conn,e["entity_id"])
            ids.extend(evidence)
            items.append({**{k:e[k] for k in ("entity_id","entity_type","name","version")},
                          "aliases":e.get("aliases",[]),"category":e.get("category"),"description":e.get("description"),
                          "matched_by":matched,"evidence_ids":evidence})
        return success("search_knowledge",{"items":items},ids)
