import re

from .contracts import SearchKnowledgeInput, ToolResult, success
from ..db.database import connect
from ..db.repositories import knowledge as repo


_SPECIFIC_TARGET_RE = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+")


def search_knowledge(args: SearchKnowledgeInput) -> ToolResult:
    with connect() as conn:
        items=[]
        ids=[]
        warnings=[]
        for matched,e in repo.search(conn,args.query,args.entity_types)[:args.limit]:
            evidence=repo.entity_evidence(conn,e["entity_id"])
            ids.extend(evidence)
            items.append({**{k:e[k] for k in ("entity_id","entity_type","name","version")},
                          "aliases":e.get("aliases",[]),"category":e.get("category"),"description":e.get("description"),
                          "matched_by":matched,"evidence_ids":evidence})
        if (
            not items
            and args.entity_types
            and not _SPECIFIC_TARGET_RE.search(args.query)
        ):
            for matched,e in repo.search(conn,"",args.entity_types)[:args.limit]:
                evidence=repo.entity_evidence(conn,e["entity_id"])
                ids.extend(evidence)
                items.append({**{k:e[k] for k in ("entity_id","entity_type","name","version")},
                              "aliases":e.get("aliases",[]),"category":e.get("category"),"description":e.get("description"),
                              "matched_by":"keyword","evidence_ids":evidence})
            if items:
                warnings.append(
                    "原始需求关键词未直接命中名称或描述；已返回指定实体类型下的已发布候选，"
                    "需继续核对候选是否满足用户约束。"
                )
        return success("search_knowledge",{"items":items},ids,warnings=warnings)
