from .contracts import GetEntityInput, ToolResult, success, failure
from ..db.database import connect
from ..db.repositories import knowledge as repo

def get_entity(args: GetEntityInput) -> ToolResult:
    with connect() as conn:
        e=repo.entity(conn,args.entity_id)
        if not e:
            return failure("get_entity","ENTITY_NOT_FOUND","Published entity not found")
        data={k:e[k] for k in ("entity_id","entity_type","name","normalized_name","status","version")}
        data.update(aliases=e.get("aliases",[]),category=e.get("category"),description=e.get("description"),
                    attributes=[{**a,"normalized_value":a.get("normalized_value"),"unit":a.get("unit"),"notes":a.get("notes")} for a in e["attributes"]])
        return success("get_entity",data,repo.entity_evidence(conn,e["entity_id"]))
